"""Tester för sidans tabeller och felrapportering (4.1.1, fas 2). Körs utan nätverk:  python3 -m unittest discover -s tests -v"""
import importlib.util
import itertools
import os
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("fpl_planer_sida", os.path.join(HERE, "..", "fpl_planer.py"))
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


def make_D(sp, core, us):
    """Två spelare per position. Valfria källor av eller på: SquadPilot (sp), FPL-Core-Insights (core), Understat (us)."""
    D = types.SimpleNamespace()
    D.players, D.feat, D.xp_h, D.cost, D.glob_own = {}, {}, {}, {}, {}
    pos = {}
    for i in range(1, 9):
        ps = (i + 1) // 2
        pos[i] = ps
        D.players[i] = {"id": i, "status": "a", "transfers_in_event": 3000, "transfers_out_event": 1000,
                        "penalties_order": 1 if i == 7 else None}
        D.feat[i] = {"pstart": 0.9, "xg90": 0.1 * i, "xa90": 0.05 * i, "dc_hit": 0.3, "saves90": 2.5, "recent_min": [90, 90]}
        D.xp_h[i], D.cost[i], D.glob_own[i] = 10.0 + i, 50 + i, 0.123
    D.unc, D.ptype, D.squad = {}, {}, set()
    D.core_ok, D.us_ok = core, us
    D.core = {i: {"minutes_played": 900, "penalties_scored": 0, "penalties_missed": 0, "xg": 1.0, "xgot": 1.2,
                  "touches_opposition_box": 30} for i in range(1, 9)} if core else {}
    D.us = {i: {"time": 900, "xGChain": 2.0, "xGBuildup": 1.0, "npxG": 1.0, "xG": 1.1} for i in range(1, 9)} if us else {}
    sp0 = {i: {"start": 0.8} for i in range(1, 9)} if sp else {}
    return D, pos, sp0


class StatTableColumns(unittest.TestCase):
    def setUp(self):
        self.old = (getattr(m, "POS", None), m.player_cell, m.price_cell, m.unc_range, m.core_rates, m.us_rates)
        m.player_cell = lambda D, i, extra="": f"P{i}"
        m.price_cell = lambda D, i: "£"
        m.unc_range = lambda D, i, gw=None: ""
        m.core_rates = lambda D, i: {"npxg90": 0.11, "xgot90": 0.12, "box90": 3.0} if D.core_ok else None
        m.us_rates = lambda D, i: {"chain90": 0.2, "build90": 0.1}

    def tearDown(self):
        m.POS, m.player_cell, m.price_cell, m.unc_range, m.core_rates, m.us_rates = self.old

    def test_heads_match_rows_for_all_sources(self):
        for sp, core, us in itertools.product((False, True), repeat=3):
            D, pos, sp0 = make_D(sp, core, us)
            m.POS = pos
            for p in (1, 2, 3, 4):
                heads, rows = m.stat_rows(D, p, 17, {i: 1.0 for i in D.players}, sp0)
                with self.subTest(sp=sp, core=core, us=us, pos=p):
                    self.assertEqual(len(rows), 2)
                    self.assertTrue(all(len(r) == len(heads) for r in rows))
                    self.assertEqual(heads[4], "Ägd")
                    for r in rows:                       # rätt värde under rätt rubrik
                        i = int(r[0][1:])
                        self.assertEqual(r[heads.index("Ägd")], "12.3%")
                        self.assertEqual(r[heads.index("xG/90")], f"{0.1 * i:.2f}")
                        self.assertEqual(r[heads.index("xP/£")], f"{D.xp_h[i] / (D.cost[i] / 10):.2f}")
                        self.assertRegex(r[heads.index("Netto")], r"\+2(</span>)?k$")
                        if sp:
                            self.assertEqual(r[heads.index("Start (SP)")], "80%")
                        if core:
                            self.assertEqual(r[heads.index("Box/90")], "3.0")
                        if us:
                            self.assertEqual(r[heads.index("xGBuild/90")], "0.10")
                        if p == 1:
                            self.assertEqual(r[heads.index("Rädd/90")], "2.5")
                    self.assertEqual(heads[-2:], ["Minuter", "Fasta"])


class LeagueSimErrorsShown(unittest.TestCase):
    def test_failed_simulation_goes_to_step_errors(self):
        def simulate_league(D, plan):
            raise ZeroDivisionError("inga rivaler")
        m.STEP_ERRORS.clear()
        self.assertIsNone(m.safe(simulate_league, None, None))
        self.assertEqual(m.STEP_ERRORS[0][0], "simulate_league")
        D = types.SimpleNamespace()
        self.assertIn("steget simulate_league misslyckades", m.source_problems(D))
        m.STEP_ERRORS.clear()

    def test_main_uses_safe_for_league(self):
        import inspect
        self.assertIn("safe(simulate_league", inspect.getsource(m.main))


class Settings(unittest.TestCase):
    def test_config_utf8(self):
        import inspect
        self.assertIn('encoding="utf-8"', inspect.getsource(m.load_cfg))
        self.assertIn('encoding="utf-8"', inspect.getsource(m.save_cfg))

    def test_start_recent_w_matches_calibration(self):
        import json
        with open(os.path.join(HERE, "..", "data", "processed", "kalibrering.json"), encoding="utf-8") as fh:
            k = json.load(fh)
        self.assertEqual(m.START_RECENT_W, k["backtest"]["params"]["START_RECENT_W"])


if __name__ == "__main__":
    unittest.main()
