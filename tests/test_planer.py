"""Enhetstester för regler i fpl_planer.py. Körs utan nätverk:
    python3 -m unittest discover -s tests -v
"""
import importlib.util
import math
import os
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("fpl_planer", os.path.join(HERE, "..", "fpl_planer.py"))
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


class SellPrice(unittest.TestCase):
    """Säljpris = inköp + hälften av prisökningen, avrundat nedåt. Vid prissänkning säljs till nuvarande pris."""

    def test_no_change(self):
        self.assertEqual(m.sell_price(50, 50), 50)

    def test_rise_half_rounded_down(self):
        self.assertEqual(m.sell_price(50, 53), 51)   # +0,3 -> 0,1 (floor av 0,3/2 i tiondelar)
        self.assertEqual(m.sell_price(50, 60), 55)

    def test_fall_sells_at_current_price(self):
        self.assertEqual(m.sell_price(50, 48), 48)


class FreeTransfers(unittest.TestCase):
    """Fria byten: +1 per vecka, max 5 (1 + 4 sparade), chipvecka oförändrat, minuspoäng = exakt läge."""

    def row(self, ev, made=0, cost=0):
        return {"event": ev, "event_transfers": made, "event_transfers_cost": cost}

    def test_accumulates_one_per_week(self):
        rows = [self.row(1), self.row(2), self.row(3, made=1)]
        # GW1 ger 1 inför GW2, GW2 utan byten ger 2 inför GW3, GW3 med ett byte förbrukar det och får +1
        self.assertEqual(m.free_transfers_now(rows, {}, 5), 2)

    def test_chip_week_keeps_count_no_plus_one(self):
        rows = [self.row(1), self.row(2), self.row(3, made=3), self.row(4)]
        chips = {3: "wildcard"}
        # GW2: 2 inför GW3. GW3 är Wildcard: oförändrat 2 (inget +1). GW4 utan byte: 3 inför GW5
        self.assertEqual(m.free_transfers_now(rows, chips, 5), 3)

    def test_capped_at_max(self):
        rows = [self.row(ev) for ev in range(1, 10)]
        self.assertEqual(m.free_transfers_now(rows, {}, 5), 5)

    def test_hits_reveal_exact_count(self):
        rows = [self.row(1), self.row(2), self.row(3), self.row(4), self.row(5, made=6, cost=2 * m.HIT_COST)]
        # Fyra fria byten gick åt och två byten kostade 2 x HIT_COST. Efter det finns inga kvar: 0 + 1 = 1
        self.assertEqual(m.free_transfers_now(rows, {}, 5), 1)

    def test_empty_history_gives_one(self):
        self.assertEqual(m.free_transfers_now([], {}, 5), 1)


class HitCost(unittest.TestCase):
    def setUp(self):
        self.D = types.SimpleNamespace(max_ft=5)

    def test_hit_when_no_free_transfers_left(self):
        self.assertEqual(m.move_cost(self.D, ft=1, used=1), m.HIT_COST + m.HIT_BUFFER)
        self.assertEqual(m.move_cost(self.D, ft=0, used=0), m.HIT_COST + m.HIT_BUFFER)

    def test_free_transfer_costs_roll_value(self):
        self.assertEqual(m.move_cost(self.D, ft=1, used=0), m.ROLL_VALUE)

    def test_no_value_when_bank_would_overflow(self):
        self.assertEqual(m.move_cost(self.D, ft=5, used=0), 0.0)

    def test_hit_cost_is_four(self):
        self.assertEqual(m.HIT_COST, 4)


class Chips(unittest.TestCase):
    WINDOWS = [("wildcard", 2, 19), ("wildcard", 20, 38), ("freehit", 2, 19), ("freehit", 20, 38),
               ("bboost", 1, 19), ("bboost", 20, 38)]

    def test_used_chip_in_its_window_is_removed(self):
        left = m.chips_remaining(self.WINDOWS, [("wildcard", 5)], 6)
        self.assertNotIn(("wildcard", 2, 19), left)
        self.assertIn(("wildcard", 20, 38), left)

    def test_window_passed_is_dropped(self):
        left = m.chips_remaining(self.WINDOWS, [], 25)
        self.assertFalse(any(b < 25 for _, _, b in left))

    def test_chip_in_other_window_still_available(self):
        left = m.chips_remaining(self.WINDOWS, [("freehit", 3)], 6)
        self.assertIn(("freehit", 20, 38), left)
        self.assertNotIn(("freehit", 2, 19), left)


class ScoringRules(unittest.TestCase):
    """Poängregler från FPL:s API (tests/fixtures/game_config_2026-27.json, kopia av game_config.scoring)."""

    @classmethod
    def setUpClass(cls):
        import json
        with open(os.path.join(HERE, "fixtures", "game_config_2026-27.json"), encoding="utf-8") as fh:
            cls.api = json.load(fh)["scoring"]
        cls.S = m.scoring_table(cls.api)

    def test_goals_per_position(self):
        self.assertEqual(self.S["goal"], {1: 10.0, 2: 6.0, 3: 5.0, 4: 4.0})

    def test_clean_sheets_per_position(self):
        self.assertEqual(self.S["cs"], {1: 4.0, 2: 4.0, 3: 1.0, 4: 0.0})

    def test_goals_conceded_per_position(self):
        self.assertEqual(self.S["gc"], {1: -1.0, 2: -1.0, 3: 0.0, 4: 0.0})

    def test_defensive_contribution_points(self):
        self.assertEqual(self.S["dc"], {1: 0.0, 2: 2.0, 3: 2.0, 4: 2.0})

    def test_minutes_assists_saves_cards(self):
        self.assertEqual((self.S["long"], self.S["short"]), (2.0, 1.0))
        self.assertEqual(self.S["assist"], 3.0)
        self.assertEqual(self.S["save"], 1.0)
        self.assertEqual((self.S["yc"], self.S["rc"]), (-1.0, -3.0))

    def test_missing_values_use_default(self):
        S = m.scoring_table({})
        self.assertEqual(S["goal"], {1: 10.0, 2: 6.0, 3: 5.0, 4: 4.0})


class Budget(unittest.TestCase):
    def test_bank_after_move(self):
        D = types.SimpleNamespace(cost={3: 55})
        squad, bank, sell = m.apply_moves([1, 2], 10, {1: 50, 2: 60}, [(1, 3)], D)
        self.assertEqual(sorted(squad), [2, 3])
        self.assertEqual(bank, 10 + 50 - 55)              # banken + säljpris - köppris
        self.assertEqual(sell[3], 55)


class ClubLimit(unittest.TestCase):
    def test_max_three_per_club(self):
        m.CLUB = {1: 7, 2: 7, 3: 7, 4: 7, 5: 8}
        self.assertTrue(m.club_ok([1, 2, 3, 5], 3))
        self.assertFalse(m.club_ok([1, 2, 3, 4], 3))


class BestXI(unittest.TestCase):
    """Elvan ska alltid vara laglig: 1 MV, 3-5 FÖR, 2-5 MIT, 1-3 ANF. Bänkens första MV är reserv."""

    def setUp(self):
        self.pos = {}
        i = 0
        for p, n in ((1, 2), (2, 5), (3, 5), (4, 3)):
            for _ in range(n):
                i += 1
                self.pos[i] = p
        m.POS = self.pos                    # sätts i main() i planeraren; best_xi läser den globala

    def test_legal_formation_and_bench(self):
        ids = list(self.pos)
        tab = {i: (100 - i if self.pos[i] in (2, 3) else 50 - i) for i in ids}
        xi, bench, cap, vice = m.best_xi(ids, tab)
        counts = {p: sum(1 for i in xi if self.pos[i] == p) for p in (1, 2, 3, 4)}
        self.assertEqual(len(xi), 11)
        self.assertEqual(counts[1], 1)
        self.assertTrue(3 <= counts[2] <= 5)
        self.assertTrue(2 <= counts[3] <= 5)
        self.assertTrue(1 <= counts[4] <= 3)
        self.assertEqual(self.pos[bench[0]], 1)           # reservmålvakten först
        self.assertIn(cap, xi)
        self.assertIn(vice, xi)
        self.assertNotEqual(cap, vice)


class AutoSubs(unittest.TestCase):
    """Automatiska byten: samma ordning som FPL. Bänkspelaren byts in bara om elvan blir laglig."""

    def setUp(self):
        # Elva: 1 MV, 3 FÖR (1, 2, 3), 4 MIT (4-7), 2 ANF (8, 9). Bänk: 10 MV, 11 ANF, 12 FÖR, 13 MIT
        self.pos = {1: 1, 2: 2, 3: 2, 4: 2, 5: 3, 6: 3, 7: 3, 8: 4, 9: 4, 10: 1, 11: 4, 12: 2, 13: 3, 14: 3}
        m.POS = self.pos

    def test_skips_bench_player_that_breaks_formation(self):
        xi = [1, 2, 3, 4, 5, 6, 7, 8, 9]
        bench = [10, 11, 12, 13]
        # Försvarare 2 spelar inte. Ersättaren 11 (ANF) ger 2 FÖR, ogiltigt. Då tas 12 (FÖR).
        pts = {i: 10.0 for i in range(1, 15)}
        pts[11], pts[12] = 4.0, 6.0
        p0 = {2: 1.0}
        self.assertAlmostEqual(m.bench_cover(xi, bench, pts, p0), 6.0)

    def test_goalkeeper_only_for_goalkeeper(self):
        xi = [1, 2, 3, 4, 5, 6, 7, 8, 9]
        bench = [11, 12, 10]
        pts = {i: 5.0 for i in range(1, 15)}
        pts[10] = 8.0
        p0 = {1: 1.0}
        self.assertAlmostEqual(m.bench_cover(xi, bench, pts, p0), 8.0)

    def test_no_risk_no_points(self):
        self.assertEqual(m.bench_cover([1, 2, 3], [10], {i: 5.0 for i in range(1, 15)}, {}), 0.0)


class CardBans(unittest.TestCase):
    """Gula kort: gränsen 19 gäller lagets 19:e ligamatch, inte omgång 19. Blanka omgångar räknas inte."""

    def make_D(self, played, fixtures):
        team = 1
        gws = sorted(fixtures)
        D = types.SimpleNamespace()
        D.players = {1: {"yellow_cards": 4}}
        D.club = {1: team}
        D.team_played = {team: played}
        D.gws = gws
        D.fix = {team: {g: [("x", True, 3)] * n for g, n in fixtures.items()}}
        D.feat = {1: {"pstart": 1.0, "asm": 90.0, "psub": 0.0, "yc90": 0.5}}
        D.xp = {g: {1: 5.0} for g in gws}
        return D

    def test_counts_team_matches_not_gameweeks(self):
        # Lag med 17 spelade matcher. GW19 har 1 match (lagets 18:e), GW20 blank, GW21 1 match (19:e), GW22 1 match (20:e, utanför).
        D = self.make_D(17, {19: 1, 20: 0, 21: 1, 22: 1})
        m.card_bans(D)
        y = 0.5 * 90 / 90                     # yc90 * förväntade minuter / 90, per match
        expected = 1 - math.exp(-2 * y)       # två matcher inom gränsen
        self.assertAlmostEqual(D.yc_risk[1]["p"], expected, places=6)

    def test_no_rule_after_cut(self):
        D = self.make_D(19, {20: 1, 21: 1})
        m.card_bans(D)
        self.assertNotIn(1, D.yc_risk)


if __name__ == "__main__":
    unittest.main()
