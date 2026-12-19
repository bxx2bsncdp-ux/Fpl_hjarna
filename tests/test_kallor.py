"""Tester för datakällor och statistikdatabasen (4.1). Körs utan nätverk:
    python3 -m unittest discover -s tests -v
"""
import importlib.util
import json
import os
import tempfile
import types
import unittest
import urllib.request
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("fpl_planer_k", os.path.join(HERE, "..", "fpl_planer.py"))
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


def stats_D(core_fill=None, core_rows=0):
    D = types.SimpleNamespace()
    D.players, D.pos, D.club, D.teams, D.short = {1: {}}, {1: 3}, {1: 1}, {1: {}}, {1: "AAA"}
    D.team_fx_count = {(1, g): 1 for g in (1, 2)}
    D.team_home = {(1, 1): True, (1, 2): False}
    D.live_all = {g: {1: {"minutes": 90, "starts": 1, "assists": 1, "expected_goals": 0.4}} for g in (1, 2)}
    c = {k: 0.0 for k in m.CORE_GW}
    c.update({"minutes_played": 90.0, "xg": 0.5, "xa": 0.2, "assists": 2.0, "tackles": 0.0})
    D.core_gw = {1: {1: dict(c)}, 2: {1: dict(c)}}
    D.last_done = 2
    if core_fill is not None:
        D.core_fill, D.core_rows = core_fill, core_rows
    return D


class StatDatabase(unittest.TestCase):
    """Statistikdatabasen: källorna hålls isär, tomma fält visas inte som 0, och varje fält har källa och typ."""

    def build(self, D):
        with tempfile.TemporaryDirectory() as tmp:
            m.STAT_FILE = os.path.join(tmp, "statistik.json")
            m.build_stats(D)
            with open(m.STAT_FILE, encoding="utf-8") as fh:
                return json.load(fh)

    def test_same_name_in_two_sources_is_kept_apart(self):
        D = stats_D()
        self.build(D)
        tot = D.stats[1]["säsong"]["tot"]
        self.assertEqual(tot["assists"], 2)          # FPL
        self.assertEqual(tot["core_assists"], 4)     # FPL-Core-Insights, eget fält
        self.assertAlmostEqual(tot["expected_goals"], 0.8)
        self.assertAlmostEqual(tot["xg"], 1.0)       # Core-xG slås inte ihop med FPL:s
        self.assertAlmostEqual(tot["core_xgi"], 1.4)

    def test_empty_field_in_source_is_left_out(self):
        fill = {k: 10 for k in m.CORE_GW}
        fill.pop("tackles")
        D = stats_D(fill, 10)
        self.build(D)
        self.assertNotIn("core_tackles", D.stats[1]["säsong"]["tot"])
        self.assertIn("core_tackles", D.core_empty)

    def test_every_field_has_source_and_type(self):
        D = stats_D({k: 5 for k in m.CORE_GW}, 10)
        db = self.build(D)
        self.assertEqual(db["falt"]["xg"]["kalla"], "FPL-Core-Insights")
        self.assertEqual(db["falt"]["xg"]["tackning"], 0.5)
        self.assertEqual(db["falt"]["expected_goals"]["kalla"], "FPL")
        self.assertEqual(db["falt"]["npxg"]["typ"], "beräknad")
        self.assertEqual(db["falt"]["us_xg"]["kalla"], "Understat")
        self.assertIn("1", db["per_omgang"]["1"])     # värden per omgång sparas (historik)

    def test_understat_only_when_current(self):
        D = stats_D()
        D.us = {1: {"time": 180, "xG": 0.9, "npxG": 0.9, "xA": 0.3, "shots": 4, "key_passes": 2, "xGChain": 1, "xGBuildup": 0.5}}
        D.us_ok = False
        self.build(D)
        self.assertNotIn("us_xg", D.stats[1]["säsong"]["tot"])
        D.us_ok = True
        self.build(D)
        self.assertAlmostEqual(D.stats[1]["säsong"]["p90"]["us_xg"], 0.45)


class TeamStats(unittest.TestCase):
    """Lagstatistik: mål och nollor från FPL, xG och skott från Core, och fält som saknas räknas inte som 0."""

    def test_windows_and_missing_values(self):
        D = types.SimpleNamespace(teams={1: {}, 2: {}})
        D.finished_fx = [{"event": g, "team_h": 1 if g % 2 else 2, "team_a": 2 if g % 2 else 1,
                          "team_h_score": 1, "team_a_score": 0, "kickoff_time": f"2026-08-{10 + g}T15:00:00Z"} for g in range(1, 8)]
        D.core_team = {1: {}}
        for g in range(1, 8):
            home = bool(g % 2)
            D.core_team[1][g] = [{"home": home, "for_expected_goals_xg": float(g), "mot_expected_goals_xg": 1.0,
                                  "for_big_chances": None if g == 7 else 2.0}]
        ts = m.build_team_stats(D)
        a = ts[1]
        self.assertEqual(a["säsong"]["matcher"], 7)
        self.assertEqual(a["4"]["matcher"], 4)
        self.assertAlmostEqual(a["4"]["snitt"]["for_expected_goals_xg"], (4 + 5 + 6 + 7) / 4)
        self.assertAlmostEqual(a["4"]["snitt"]["for_big_chances"], 2.0)       # matchen utan värde räknas inte
        self.assertEqual(a["4"]["n"]["for_big_chances"], 3)
        self.assertEqual(a["hemma"]["matcher"], 4)                            # udda omgångar hemma
        self.assertAlmostEqual(a["hemma"]["snitt"]["nolla"], 1.0)             # vann 1-0 hemma
        self.assertAlmostEqual(a["borta"]["snitt"]["nolla"], 0.0)             # förlorade 0-1 borta
        self.assertNotIn("for_expected_goals_xg", ts[2]["säsong"]["snitt"])   # Core saknas för lag 2


class UnderstatStale(unittest.TestCase):
    """En gammal Understat-kopia från en tidigare omgång används inte som aktuell data."""

    def test_old_copy_not_used(self):
        D = types.SimpleNamespace(use_us=True, last_done=16, teams={}, players={})
        D.deadlines = {1: datetime(2026, 8, 15, tzinfo=timezone.utc)}
        old_env = os.environ.pop("FPL_MOCK", None)
        real = urllib.request.urlopen
        try:
            with tempfile.TemporaryDirectory() as tmp:
                m.CACHE = tmp
                with open(os.path.join(tmp, "understat_2026_GW14.csv"), "w") as fh:
                    fh.write("id,player_name,team_title,position,time,games,xG,npxG,xA,xGChain,xGBuildup,shots,key_passes\n"
                             "1,A B,Arsenal,F,900,10,5,4,2,6,3,30,12\n")

                def down(*a, **k):
                    raise OSError("nere")
                urllib.request.urlopen = down
                m.SOURCES.clear()
                m.load_understat(D)
        finally:
            urllib.request.urlopen = real
            if old_env is not None:
                os.environ["FPL_MOCK"] = old_env
        self.assertEqual(D.us, {})
        self.assertFalse(D.us_ok)
        self.assertTrue(D.us_last)                          # datum för senaste lyckade hämtning finns kvar
        self.assertEqual(m.src_status("Understat"), "fel")
        self.assertIn("senast lyckad", m.SOURCES["Understat"]["note"])


class AccuracyIncludesZeroMinutes(unittest.TestCase):
    """Träffsäkerheten räknar också spelare som hade en prognos men fick 0 minuter."""

    def test_zero_minute_player_counts(self):
        with tempfile.TemporaryDirectory() as tmp:
            m.HISTORY = tmp
            with open(os.path.join(tmp, "xp_gw5.json"), "w") as fh:
                json.dump({"gw": 5, "ours": {"1": 4.0, "2": 5.0}, "blend": {"1": 4.0, "2": 5.0}, "p0": {"2": 0.1}}, fh)
            D = types.SimpleNamespace(hist={"current": []}, last_done=5, events={5: {"data_checked": True}})
            D.live = {5: {1: {"minutes": 90, "total_points": 6}, 2: {"minutes": 0, "total_points": 0}}}
            acc = m.model_accuracy(D)
        r = acc[0]
        self.assertEqual(r["n"], 2)
        self.assertEqual(r["n_spelade"], 1)
        self.assertAlmostEqual(r["mae"]["ours"], (2 + 5) / 2)        # missen för spelaren med 0 minuter syns
        self.assertAlmostEqual(r["mae_spelade"]["ours"], 2.0)
        self.assertAlmostEqual(r["brier_0min"], ((0 - 0) ** 2 + (0.1 - 1) ** 2) / 2)


class SourceStats(unittest.TestCase):
    """Statistik per källa i spelardetaljen: bara fält som finns och passar positionen."""

    def test_position_filter(self):
        D = types.SimpleNamespace(pos={1: 1, 2: 4})
        D.stats = {1: {"säsong": {"p90": {"saves": 3.0, "xg": 0.1}}}, 2: {"6": {"p90": {"xg": 0.5}}, "säsong": {"p90": {"xg": 0.4}}}}
        keys = [k for k, _, _ in m.SS_KEYS]
        gk = {keys[n] for n, _, _ in m.source_stats(D, 1)}
        self.assertEqual(gk, {"saves"})                    # xG visas inte för målvakter här
        fw = m.source_stats(D, 2)
        self.assertEqual([(keys[n], a, b) for n, a, b in fw], [("xg", 0.5, 0.4)])


if __name__ == "__main__":
    unittest.main()


def striker_D():
    D = types.SimpleNamespace(use_st=True, last_done=16)
    D.deadlines = {1: datetime(2026, 8, 15, tzinfo=timezone.utc)}
    D.players = {1: {"first_name": "Erling", "second_name": "Haaland", "web_name": "Haaland"},
                 2: {"first_name": "Bukayo", "second_name": "Saka", "web_name": "Saka"},
                 3: {"first_name": "Ben", "second_name": "White", "web_name": "White"},
                 4: {"first_name": "Ben", "second_name": "White", "web_name": "B.White"},
                 5: {"first_name": "Phil", "second_name": "Foden", "web_name": "Foden"}}
    D.club = {1: 13, 2: 1, 3: 1, 4: 7, 5: 13}
    return D


LEADERS = {"xg": [{"player_id": 10, "name": "Erling Haaland", "team": "MNC", "games": 16, "minutes": 1400, "value": 9.99},
                  {"player_id": 11, "name": "Bukayo Saka", "team": "ARS", "games": 15, "minutes": 1200, "value": 4.1},
                  {"player_id": 12, "name": "Ben White", "team": "ZZZ", "games": 10, "minutes": 800, "value": 1.0}],
           "xa": [{"player_id": 13, "name": "Phil Foden", "team": "MNC", "games": 14, "minutes": 1100, "value": 3.2},
                  {"player_id": 11, "name": "Bukayo Saka", "team": "ARS", "games": 15, "minutes": 1200, "value": 3.9}]}


class StrikerApi(unittest.TestCase):
    """StrikerAPI: valfri, nyckeln aldrig i koden, ingen gammal kopia som aktuell och hellre ingen koppling än fel spelare."""

    def run_load(self, files=None, key="", down=False, calls=None):
        D = striker_D()
        old_env = {k: os.environ.pop(k, None) for k in ("FPL_MOCK", "STRIKER_API_KEY")}
        if key:
            os.environ["STRIKER_API_KEY"] = key
        real, real_file = urllib.request.urlopen, m.ST_KEY_FILE
        try:
            with tempfile.TemporaryDirectory() as tmp:
                m.CACHE, m.ST_KEY_FILE = tmp, os.path.join(tmp, ".striker_nyckel")
                for name, body in (files or {}).items():
                    with open(os.path.join(tmp, name), "w") as fh:
                        json.dump(body, fh)

                def fake(req, *a, **k):
                    if calls is not None:
                        calls.append(req)
                    if down:
                        raise OSError("nere")
                    st = json.loads(req.data.decode())["stat"]

                    class R:
                        headers = {"X-Credits-Remaining": "480"}

                        def read(self):
                            return json.dumps({"data": {"leaders": LEADERS[st]}}).encode()

                        def __enter__(self):
                            return self

                        def __exit__(self, *a):
                            return False
                    return R()
                urllib.request.urlopen = fake
                m.SOURCES.clear()
                m.load_striker(D)
        finally:
            urllib.request.urlopen, m.ST_KEY_FILE = real, real_file
            os.environ.pop("STRIKER_API_KEY", None)
            for k, v in old_env.items():
                if v is not None:
                    os.environ[k] = v
        return D

    def test_match_learns_team_codes_and_skips_ambiguous(self):
        D = striker_D()
        out = m.striker_match(D, LEADERS)
        self.assertEqual(out[1]["xg"], 9.99)              # MNC lärs in som FPL-lag 13
        self.assertIsNone(out[1]["xa"])                   # utanför topp 100 i xA: saknas, inte 0
        self.assertEqual(out[2]["xa"], 3.9)
        self.assertEqual(out[5]["xa"], 3.2)
        self.assertNotIn(3, out)                          # två Ben White och okänt lag: ingen koppling
        self.assertNotIn(4, out)
        self.assertTrue(any("Ben White" in u for u in D.st_unmatched))

    def test_no_key_is_error_not_crash(self):
        calls = []
        D = self.run_load(calls=calls)
        self.assertEqual(calls, [])
        self.assertFalse(D.st_ok)
        self.assertEqual(m.src_status("StrikerAPI"), "fel")
        self.assertIn("ingen nyckel", m.SOURCES["StrikerAPI"]["note"])

    def test_off_by_default(self):
        D = striker_D()
        D.use_st = False
        m.SOURCES.clear()
        m.load_striker(D)
        self.assertEqual(m.src_status("StrikerAPI"), "av")

    def test_old_copy_not_used_when_down(self):
        D = self.run_load(files={"striker_2026_GW14.json": dict(LEADERS, season=2026, gw=14)}, key="k", down=True)
        self.assertEqual(D.st, {})
        self.assertTrue(D.st_last)
        self.assertEqual(m.src_status("StrikerAPI"), "fel")
        self.assertIn("senast lyckad", m.SOURCES["StrikerAPI"]["note"])

    def test_fetch_and_cache_this_round(self):
        calls = []
        D = self.run_load(key="hemlig-nyckel", calls=calls)
        self.assertEqual(len(calls), 2)                   # xG och xA: 2 anrop
        self.assertEqual(calls[0].get_header("X-api-key"), "hemlig-nyckel")
        self.assertTrue(D.st_ok)
        self.assertEqual(D.st_credits, 480)
        calls2 = []
        D2 = self.run_load(files={"striker_2026_GW16.json": dict(LEADERS, season=2026, gw=16)}, key="k", calls=calls2)
        self.assertEqual(calls2, [])                      # samma omgång: inga nya krediter
        self.assertTrue(D2.st_ok)

    def test_stats_db_keeps_striker_separate(self):
        D = stats_D()
        D.st_ok, D.st = True, {1: {"minutes": 900.0, "xg": 3.0, "xa": None}}
        with tempfile.TemporaryDirectory() as tmp:
            m.STAT_FILE = os.path.join(tmp, "statistik.json")
            m.build_stats(D)
        w = D.stats[1]["säsong"]
        self.assertEqual(w["tot"]["st_xg"], 3.0)
        self.assertEqual(w["p90"]["st_xg"], 0.3)
        self.assertNotIn("st_xa", w["tot"])
        self.assertNotEqual(w["tot"]["st_xg"], w["tot"].get("xg"))   # ingen sammanslagning med Core-xG
        self.assertEqual(m.field_info(D)["st_xg"]["kalla"], "StrikerAPI")
