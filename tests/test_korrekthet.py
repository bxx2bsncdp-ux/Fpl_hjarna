"""Tester för korrekthetsfelen F1-F11 i GRANSKNING_4.1.md. Körs utan nätverk:  python3 -m unittest discover -s tests -v"""
import importlib.util
import math
import os
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("fpl_planer_k2", os.path.join(HERE, "..", "fpl_planer.py"))
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


class F5SellFee(unittest.TestCase):
    def test_fee_from_api(self):
        self.assertEqual(m.sell_price(50, 53), 51)
        self.assertEqual(m.sell_price(50, 54, fee=0.0), 54)        # ingen avgift
        self.assertEqual(m.sell_price(50, 54, fee=1.0), 50)        # hela ökningen behålls av FPL
        self.assertEqual(m.sell_price(50, 48, fee=0.25), 48)

    def test_load_rules(self):
        old = (m.SQUAD_SHAPE, m.XI_LIM, m.SELL_FEE)
        try:
            boot = {"game_settings": {"transfers_sell_on_fee": 0.25},
                    "element_types": [{"id": 1, "squad_select": 2, "squad_min_play": 1, "squad_max_play": 1},
                                      {"id": 2, "squad_select": 5, "squad_min_play": 4, "squad_max_play": 5},
                                      {"id": 3, "squad_select": 5, "squad_min_play": 2, "squad_max_play": 5},
                                      {"id": 4, "squad_select": 3, "squad_min_play": 1, "squad_max_play": 3}]}
            m.load_rules(boot)
            self.assertEqual(m.SELL_FEE, 0.25)
            self.assertEqual(m.XI_LIM[2], (4, 5))
            self.assertEqual(m.sell_price(50, 54), 53)
        finally:
            m.SQUAD_SHAPE, m.XI_LIM, m.SELL_FEE = old

    def test_missing_fields_keep_defaults(self):
        old = (m.SQUAD_SHAPE, m.XI_LIM, m.SELL_FEE)
        try:
            m.load_rules({})
            self.assertEqual((m.SQUAD_SHAPE, m.XI_LIM, m.SELL_FEE), old)
        finally:
            m.SQUAD_SHAPE, m.XI_LIM, m.SELL_FEE = old


class F11FormationFromApi(unittest.TestCase):
    def setUp(self):
        self.old = (getattr(m, "POS", None), m.XI_LIM)
        m.POS = {1: 1, 2: 1, **{i: 2 for i in range(3, 8)}, **{i: 3 for i in range(8, 13)}, **{i: 4 for i in range(13, 16)}}

    def tearDown(self):
        m.POS, m.XI_LIM = self.old

    def test_best_xi_respects_min_from_api(self):
        tab = {i: 1.0 for i in range(1, 16)}
        tab.update({i: 10.0 for i in range(8, 16)})              # alla MIT och ANF är bäst
        m.XI_LIM = {1: (1, 1), 2: (4, 5), 3: (2, 5), 4: (1, 3)}  # en regel med minst 4 försvarare
        xi, bench, _, _ = m.best_xi(list(range(1, 16)), tab)
        self.assertEqual(len(xi), 11)
        self.assertEqual(sum(1 for i in xi if m.POS[i] == 2), 4)
        self.assertTrue(m.formation_ok(xi))
        self.assertEqual(len(bench), 4)

    def test_formation_ok_follows_rules(self):
        xi = [1, 3, 4, 5, 8, 9, 10, 11, 12, 13, 14]              # 1-3-5-2
        self.assertTrue(m.formation_ok(xi))
        m.XI_LIM = {1: (1, 1), 2: (4, 5), 3: (2, 5), 4: (1, 3)}
        self.assertFalse(m.formation_ok(xi))


class F7BanSkipsBlank(unittest.TestCase):
    def make_D(self, fixtures, ban_n=5):
        team, gws = 1, sorted(fixtures)
        D = types.SimpleNamespace(players={1: {"yellow_cards": 4}}, club={1: team}, team_played={team: 15}, gws=gws)
        D.fix = {team: {g: [("x", True, 3)] * n for g, n in fixtures.items()}}
        D.feat = {1: {"pstart": 1.0, "asm": 90.0, "psub": 0.0, "yc90": 0.5}}
        D.xp = {g: {1: 5.0} for g in gws}
        return D

    def test_blank_gameweek_not_banned(self):
        D = self.make_D({17: 1, 18: 0, 19: 1, 20: 1})
        m.card_bans(D)
        p17 = 1 - math.exp(-0.5)
        self.assertNotIn(18, D.ban_ok.get(1, {}))                 # blank: ingen match att stå över
        self.assertAlmostEqual(1 - D.ban_ok[1][19], p17, places=6)   # kort i GW17 -> avstängd i lagets nästa match (GW19)

    def test_double_gameweek_half(self):
        D = self.make_D({17: 1, 18: 2, 19: 1})
        m.card_bans(D)
        p17 = 1 - math.exp(-0.5)
        self.assertAlmostEqual(1 - D.ban_ok[1][18], p17 / 2 + (1 - p17) * 0.0, places=6)


class F3SubMinutes(unittest.TestCase):
    def test_expected_minutes_uses_constant(self):
        D = types.SimpleNamespace(feat={1: {"pstart": 0.0, "asm": 80.0, "psub": 1.0}}, fix={1: {5: [("x", True, 3)]}},
                                  club={1: 1}, players={1: {"status": "a"}}, ban_ok={})
        old = m.SUB_MINUTES
        try:
            m.SUB_MINUTES = 18.0
            self.assertAlmostEqual(m.expected_minutes(D, 1, 5, 0), 18.0)
        finally:
            m.SUB_MINUTES = old


class F9SameObjective(unittest.TestCase):
    def test_solver_objective_matches_quick_search(self):
        D = types.SimpleNamespace(max_ft=5)
        o = m.solver_objective(D)
        self.assertEqual(o["decay_base"], m.DISCOUNT)
        self.assertEqual(o["hit_cost"], m.HIT_COST + m.HIT_BUFFER)
        self.assertIsNone(o["ft_use_penalty"])
        for ft in (1, 2, 3, 4):              # värdet av att spara ett byte när man har ft fria
            self.assertAlmostEqual(o["ft_value_list"][str(ft + 1)], m.move_cost(D, ft, 0), places=4)


class F1BankFollowsSolverPlan(unittest.TestCase):
    def test_bank_changes_with_moves_and_resets_after_free_hit(self):
        old_pos, old_club = getattr(m, "POS", None), getattr(m, "CLUB", None)
        try:
            ids = list(range(1, 16)) + [20, 21]
            m.POS = {1: 1, 2: 1, **{i: 2 for i in range(3, 8)}, **{i: 3 for i in range(8, 13)},
                     **{i: 4 for i in range(13, 16)}, 20: 3, 21: 3}
            m.CLUB = {i: i for i in ids}
            D = types.SimpleNamespace(squad=list(range(1, 16)), sell={i: 50 for i in range(1, 16)},
                                      cost={**{i: 55 for i in range(1, 16)}, 20: 45, 21: 40}, max_ft=5, tol_cap=0)
            D.gws = [17, 18, 19]
            D.xp = {g: {i: 2.0 for i in ids} for g in D.gws}
            D.p0 = {g: {i: 0.0 for i in ids} for g in D.gws}
            D.players = {i: {} for i in ids}
            m_h = m.horizon_value
            m.horizon_value = lambda *a, **k: 0.0
            sq1 = [i for i in D.squad if i != 8] + [20]          # 8 (säljs 5,0) -> 20 (4,5): +0,5
            sq_fh = [i for i in sq1 if i != 9] + [21]            # Free Hit: 9 -> 21
            weeks = [(17, {"chip": None, "squad": sq1, "xi": [], "bench": [], "cap": None, "vice": None}),
                     (18, {"chip": "freehit", "squad": sq_fh, "xi": [], "bench": [], "cap": None, "vice": None}),
                     (19, {"chip": None, "squad": sq1, "xi": [], "bench": [], "cap": None, "vice": None})]
            plan = m.plan_from_squads(D, 1, 10, weeks)
            m.horizon_value = m_h
            self.assertEqual(plan[0]["bank"], 15)
            self.assertEqual(plan[1]["bank"], 25)                # Free Hit-veckan: 9 (5,0) -> 21 (4,0)
            self.assertEqual(plan[2]["bank"], 15)                # återställt efter Free Hit
        finally:
            m.POS, m.CLUB = old_pos, old_club


if __name__ == "__main__":
    unittest.main()
