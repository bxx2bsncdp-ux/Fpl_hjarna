"""Tester för det som 4.1 tar från FPL Forecast: lagnormerad startchans och FPL:s läge före deadline i backtesten.
Körs utan nätverk:  python3 -m unittest discover -s tests -v
"""
import importlib.util
import json
import os
import sys
import tempfile
import types
import unittest
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("fpl_planer_f", os.path.join(HERE, "..", "fpl_planer.py"))
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
sys.path.insert(0, os.path.join(HERE, "..", "tools"))
import fplcache as FC  # noqa: E402


def brute(prob, count):
    """Villkorad startchans genom att gå igenom alla utfall (för små lag)."""
    from itertools import product
    n, tot, num = len(prob), 0.0, [0.0] * len(prob)
    for bits in product((0, 1), repeat=n):
        if sum(bits) != count:
            continue
        w = 1.0
        for b, q in zip(bits, prob):
            w *= q if b else 1 - q
        tot += w
        for k, b in enumerate(bits):
            if b:
                num[k] += w
    return [x / tot for x in num]


class FixedPlaces(unittest.TestCase):
    def test_matches_brute_force(self):
        p = [0.95, 0.9, 0.7, 0.5, 0.4, 0.2, 0.05]
        for c in (1, 3, 5):
            for a, b in zip(m.fixed_places(p, c), brute(p, c)):
                self.assertAlmostEqual(a, b, places=9)

    def test_sum_is_count(self):
        p = [0.95] * 9 + [0.6, 0.6, 0.5, 0.3, 0.1]
        self.assertAlmostEqual(sum(m.fixed_places(p, 10)), 10.0, places=9)

    def test_edge_cases(self):
        self.assertEqual(m.fixed_places([0.5, 0.0], 2), [0.5, 0.0])      # för få möjliga: oförändrat
        self.assertEqual(m.fixed_places([0.3, 0.0, 0.8], 2), [1.0, 0.0, 1.0])
        self.assertEqual(m.fixed_places([0.0, 0.0], 1), [0.0, 0.0])


def team_D():
    D = types.SimpleNamespace()
    ids = range(1, 16)
    D.players = {i: {} for i in ids}
    D.club = {i: 1 for i in ids}
    D.pos = {i: (1 if i <= 2 else 3) for i in ids}
    D.feat = {i: {"pstart": 0.5} for i in ids}
    D.feat[1]["pstart"], D.feat[2]["pstart"] = 0.9, 0.3
    return D


class TeamStarts(unittest.TestCase):
    def test_one_keeper_and_ten_outfield(self):
        D = team_D()
        ps = m.team_starts(D, {i: 1.0 for i in D.players})
        self.assertAlmostEqual(ps[1] + ps[2], 1.0, places=6)
        self.assertAlmostEqual(sum(ps[i] for i in range(3, 16)), 10.0, delta=0.05)

    def test_injured_player_keeps_zero_and_frees_place(self):
        D = team_D()
        avail = {i: 1.0 for i in D.players}
        avail[1] = 0.0                                   # förste målvakten skadad
        ps = m.team_starts(D, avail)
        self.assertNotIn(1, ps)                          # oförändrad, availability() står för skadan
        self.assertGreater(ps[2], 0.95)                  # reserven tar platsen (tak 0,97)

    def test_ps_for_falls_back(self):
        D = team_D()
        D.ps_gw = {5: {3: 0.8}}
        self.assertEqual(m.ps_for(D, 3, 5), 0.8)
        self.assertEqual(m.ps_for(D, 4, 5), 0.5)
        self.assertEqual(m.ps_for(D, 3, 6), 0.5)


class FplCacheSnapshots(unittest.TestCase):
    """Backtesten använder bara kopian före deadline, högst 3 dygn gammal."""

    def test_pick_last_before_deadline(self):
        dl = datetime(2025, 9, 13, 10, 0, tzinfo=timezone.utc)
        files = [(dl - timedelta(days=4), "a"), (dl - timedelta(hours=9), "b"), (dl - timedelta(hours=3), "c"),
                 (dl + timedelta(hours=1), "efter")]
        got = []
        with tempfile.TemporaryDirectory() as tmp:
            old = FC.DIR, FC._get, FC.deadlines, FC.time.sleep
            FC.DIR = tmp
            FC.deadlines = lambda season, files: {4: dl, 5: dl + timedelta(days=30)}
            FC._get = lambda path: got.append(path) or {"elements": [{"id": 7, "status": "i", "team": 1}], "teams": []}
            FC.time.sleep = lambda s: None
            try:
                out = FC.fetch_season("2025-26", files, quiet=True)
            finally:
                FC.DIR, FC._get, FC.deadlines, FC.time.sleep = old
            self.assertEqual(got, ["c"])                 # inte kopian efter deadline, inte den 4 dygn gamla
            self.assertEqual(list(out), [4])             # GW5 har ingen kopia inom 3 dygn
            with open(out[4], encoding="utf-8") as fh:
                d = json.load(fh)
        self.assertEqual(d["elements"]["7"]["status"], "i")
        self.assertLess(datetime.fromisoformat(d["kopia"]), datetime.fromisoformat(d["deadline"]))

    def test_file_pattern(self):
        mt = FC.FILE.match("cache/2025/9/12/1248.json.xz")
        self.assertEqual(mt.groups(), ("2025", "9", "12", "12", "48"))


if __name__ == "__main__":
    unittest.main()
