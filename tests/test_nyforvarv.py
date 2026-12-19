"""Tester för nyförvärv (4.1.1, M1 i GRANSKNING_4.1.md). Körs utan nätverk:  python3 -m unittest discover -s tests -v"""
import importlib.util
import os
import types
import unittest
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("fpl_planer_ny", os.path.join(HERE, "..", "fpl_planer.py"))
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

KEYS = ("expected_goals", "expected_assists", "goals_scored", "assists", "bonus", "saves", "yellow_cards", "red_cards",
        "defensive_contribution", "minutes", "bps", "expected_goals_conceded", "starts")
NEW, MOVER, YOUTH = 100, 101, 102


def stat(mins, start, xg=0.0, xa=0.0):
    s = {k: 0.0 for k in KEYS}
    s.update(minutes=mins, starts=start, expected_goals=xg, expected_assists=xa)
    return s


def make_D(new_cost=60, done=10, new_join=8):
    """Två lag som spelat omgång 1-done. Lag 1: tio ordinarie mittfältare som startat allt (£6,0) och tre
    nyförvärv: NEW (kom inför new_join, 0 minuter), MOVER (kom inför GW6 från lag 2, där han startade) och YOUTH (£4,5)."""
    D = types.SimpleNamespace()
    D.teams = {1: {"id": 1, "code": 11}, 2: {"id": 2, "code": 22}}
    D.players, D.pos, D.club, D.cost = {}, {}, {}, {}
    gws = list(range(1, done + 1))
    D.live_all = {gw: {} for gw in gws}

    def add(i, team, cost, per_gw):
        tot = {k: 0.0 for k in KEYS}
        for gw, s in per_gw.items():
            if s:
                D.live_all[gw][i] = s
                for k in KEYS:
                    tot[k] += s[k]
        D.players[i] = dict(tot, id=i, element_type=3, team=team, now_cost=cost, status="a", web_name=f"p{i}")
        D.pos[i], D.club[i], D.cost[i] = 3, team, cost

    for i in range(1, 11):
        add(i, 1, 60, {gw: stat(90, 1, 0.2, 0.1) for gw in gws})
    for i in range(11, 21):
        add(i, 2, 60, {gw: stat(90, 1, 0.2, 0.1) for gw in gws})
    add(NEW, 1, new_cost, {gw: stat(0, 0) for gw in gws if gw >= new_join})
    add(MOVER, 1, 60, {gw: (stat(90, 1, 0.3, 0.1) if gw < 6 else stat(90, 1, 0.3, 0.1)) for gw in gws})
    add(YOUTH, 1, 45, {gw: stat(0, 0) for gw in gws if gw >= new_join})
    D.live_gws = gws[-m.LIVE_GWS:]
    D.live = {gw: D.live_all[gw] for gw in D.live_gws}
    D.last_done = done
    D.team_fx_count = {(t, gw): 1 for t in (1, 2) for gw in gws}
    D.team_played = {1: done, 2: done}
    D.join = {NEW: new_join, MOVER: 6, YOUTH: new_join}
    D.hist_start, D.mover_old, D.hist_prior = {}, {MOVER: 2}, {}
    D.att = {1: 1.2, 2: 0.8}
    D.has_ratings, D.core, D.us = False, {}, {}
    return D


class JoinFromFpl(unittest.TestCase):
    def test_join_gw_from_team_join_date(self):
        t0 = datetime(2026, 8, 21, 17, 30, tzinfo=timezone.utc)
        D = types.SimpleNamespace(deadlines={gw: t0 + timedelta(days=7 * (gw - 1)) for gw in range(1, 39)},
                                  players={1: {"team_join_date": "2026-07-01"}, 2: {"team_join_date": "2026-08-28"},
                                           3: {"team_join_date": "2027-01-15"}, 4: {"team_join_date": None}})
        m.join_gws(D)
        self.assertNotIn(1, D.join)                # före säsongsstarten: inget nyförvärv
        self.assertEqual(D.join[2], 2)             # samma dag som deadline i GW2 (17.30): kan spela i GW2
        self.assertEqual(D.join[3], 22)
        self.assertNotIn(4, D.join)

    def test_off_switch(self):
        old = m.NEW_PLAYERS
        try:
            m.NEW_PLAYERS = False
            D = types.SimpleNamespace(deadlines={1: datetime(2026, 8, 21, tzinfo=timezone.utc)},
                                      players={2: {"team_join_date": "2026-12-01"}})
            m.join_gws(D)
            self.assertEqual(D.join, {})
        finally:
            m.NEW_PLAYERS = old

    def test_prev_season_name(self):
        D = types.SimpleNamespace(deadlines={1: datetime(2026, 8, 21, tzinfo=timezone.utc)})
        self.assertEqual(m.prev_season_name(D), "2025/26")


class NewcomerFeatures(unittest.TestCase):
    def setUp(self):
        self.old = m.NEW_PLAYERS
        m.NEW_PLAYERS = True

    def tearDown(self):
        m.NEW_PLAYERS = self.old

    def feat(self, D):
        import contextlib, io
        with contextlib.redirect_stdout(io.StringIO()):
            m.player_features(D)
        return D.feat

    def test_new_signing_gets_start_chance(self):
        D = make_D(new_join=11)                    # kom precis: inga matcher i nya klubben än
        ft = self.feat(D)
        self.assertGreater(ft[NEW]["pstart"], 0.2)          # inte 0 som i 4.1
        self.assertLess(ft[NEW]["pstart"], ft[1]["pstart"])  # men lägre än de ordinarie
        self.assertIn(NEW, D.newbie)
        self.assertFalse(D.newbie[NEW]["forra"])

    def test_off_gives_old_behaviour(self):
        m.NEW_PLAYERS = False
        ft = self.feat(make_D(new_join=11))
        self.assertEqual(ft[NEW]["pstart"], 0.0)

    def test_cheap_youth_without_history_gets_no_prior(self):
        D = make_D(new_join=11)
        self.assertEqual(self.feat(D)[YOUTH]["pstart"], 0.0)   # under £5,0 utan förra säsongen: ingen bedömning

    def test_evidence_beats_prior(self):
        fresh = self.feat(make_D(new_join=11))[NEW]["pstart"]
        ps = self.feat(make_D(new_join=3))[NEW]["pstart"]     # åtta matcher utan minuter i nya klubben
        self.assertAlmostEqual(ps, m.NEW_K * fresh / (8 + m.NEW_K))   # bedömningen väger NEW_K matcher
        self.assertLess(ps, 0.15)

    def test_last_season_raises_prior(self):
        base = self.feat(make_D(new_join=11))[NEW]["pstart"]
        D = make_D(new_join=11)
        D.hist_start = {NEW: m.hist_entry({"starts": 34, "minutes": 2900, "element_code": 5, "expected_goals": 6,
                                           "expected_assists": 4}, 38)}
        ft = self.feat(D)
        self.assertGreater(ft[NEW]["pstart"], base)
        self.assertTrue(D.newbie[NEW]["forra"])
        self.assertAlmostEqual(ft[NEW]["asm"], 2900 / 34, delta=0.01)    # minuter per start från förra säsongen

    def test_mover_starts_only_count_at_new_club(self):
        D = make_D()
        ft = self.feat(D)
        self.assertGreater(ft[MOVER]["pstart"], 0.8)        # startade i båda klubbarna
        self.assertNotIn(MOVER, D.newbie)                    # 450+ min i nya klubben: ingen märkning

    def test_wider_uncertainty(self):
        D = make_D(new_join=11)
        D.hist_start = {NEW: m.hist_entry({"starts": 34, "minutes": 2900, "element_code": 5, "expected_goals": 6}, 38)}
        ft = self.feat(D)
        m.NEW_N90, old = 1.0, m.NEW_N90
        try:
            n_full = self.feat(D)[NEW]["n90"]
        finally:
            m.NEW_N90 = old
        self.assertLess(ft[NEW]["n90"], n_full)


class TeamFactor(unittest.TestCase):
    def test_last_season_team_strength(self):
        D = make_D()
        D.hist_start = {NEW: {"code": 5}}
        D.prev_team, D.prev_rel = {5: 33}, {33: 0.8, 11: 1.25}        # från ett svagt lag till ett starkt
        tf_prev, tf_now = m.new_team_factors(D, NEW)
        self.assertAlmostEqual(tf_prev, (1.25 / 0.8) ** m.NEW_TEAM_EXP)
        self.assertEqual(tf_now, 1.0)

    def test_promoted_new_team_uses_this_season(self):
        D = make_D()
        D.hist_start = {NEW: {"code": 5}}
        D.prev_team, D.prev_rel = {5: 33}, {33: 1.0}                  # nya laget (kod 11) fanns inte förra säsongen
        self.assertAlmostEqual(m.new_team_factors(D, NEW)[0], 1.2 ** m.NEW_TEAM_EXP)

    def test_mover_this_season_and_limits(self):
        D = make_D()
        self.assertAlmostEqual(m.new_team_factors(D, MOVER)[1], (1.2 / 0.8) ** m.NEW_TEAM_EXP)
        D.att = {1: 3.0, 2: 0.5}
        self.assertEqual(m.new_team_factors(D, MOVER)[1], 1.5)

    def test_unknown_old_team(self):
        D = make_D()
        D.hist_start = {NEW: {"code": 9}}
        D.prev_team, D.prev_rel = {}, {}
        self.assertEqual(m.new_team_factors(D, NEW), (1.0, 1.0))


class PageLabel(unittest.TestCase):
    def test_label_in_js(self):
        self.assertIn("function nfNote", m.JS)
        self.assertIn("p.nf", m.JS)
        self.assertEqual(m.NEW_LABEL, "Nyförvärv / lite underlag")


if __name__ == "__main__":
    unittest.main()
