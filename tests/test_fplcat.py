"""Tester för FPL Cat (fplcat.com). Körs utan nätverk:  python3 -m unittest discover -s tests -v"""
import importlib.util
import json
import os
import tempfile
import time
import types
import unittest
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("fpl_planer_c", os.path.join(HERE, "..", "fpl_planer.py"))
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

KEYED = {"gameweeks": [17, 18], "computed_at": "2026-12-19T19:40:09.373Z", "players": [
    {"id": 1, "name": "A", "gameweeks": [{"gameweek": 17, "xp": 5.9, "expected_minutes": 82, "start_chance": 0.92,
                                          "xp_q10": 1.0, "xp_q90": 13.4, "fixtures": 1},
                                         {"gameweek": 18, "xp": 5.8, "expected_minutes": 81, "start_chance": None,
                                          "xp_q10": None, "xp_q90": None, "fixtures": 1}]},
    {"id": 99, "name": "Okänd", "gameweeks": [{"gameweek": 17, "xp": 1.0}]}]}
FREE = {"gameweek": 17, "computed_at": "2026-12-19T19:40:09Z", "players": [{"id": 1, "xp": 5.9, "start_chance": 0.9}]}


class FplCat(unittest.TestCase):
    def run_load(self, key="", cached=None, cached_age=0, resp=None, err=None, mock=False):
        D = types.SimpleNamespace(use_fcat=True, gws=[17, 18, 19], players={1: {}, 2: {}})
        calls = []
        saved = {k: os.environ.pop(k, None) for k in ("FPL_MOCK", "FPLCAT_API_KEY")}
        if key:
            os.environ["FPLCAT_API_KEY"] = key
        if mock:
            os.environ["FPL_MOCK"] = "x"
        real_open, real_here, real_cache = urllib.request.urlopen, m.HERE, m.CACHE
        try:
            with tempfile.TemporaryDirectory() as tmp:
                m.CACHE, m.HERE = tmp, tmp
                if cached is not None:
                    fp = os.path.join(tmp, "fplcat_projections.json")
                    with open(fp, "w") as fh:
                        json.dump(cached, fh)
                    t = time.time() - cached_age
                    os.utime(fp, (t, t))

                def fake(req, *a, **k):
                    calls.append(req)
                    if err:
                        raise err

                    class R:
                        def read(self):
                            return json.dumps(resp).encode()

                        def __enter__(self):
                            return self

                        def __exit__(self, *a):
                            return False
                    return R()
                urllib.request.urlopen = fake
                m.SOURCES.clear()
                m.load_fplcat(D)
        finally:
            urllib.request.urlopen, m.HERE, m.CACHE = real_open, real_here, real_cache
            os.environ.pop("FPLCAT_API_KEY", None)
            os.environ.pop("FPL_MOCK", None)
            for k, v in saved.items():
                if v is not None:
                    os.environ[k] = v
        return D, calls

    def test_keyed_fetch_parses_and_keeps_none(self):
        D, calls = self.run_load(key="hemlig", resp=KEYED)
        self.assertEqual(calls[0].full_url, m.FC_URL)
        self.assertEqual(calls[0].get_header("Authorization"), "Bearer hemlig")
        self.assertTrue(D.fcat_ok)
        self.assertEqual(D.fcat[1][17]["xp"], 5.9)
        self.assertIsNone(D.fcat[1][18]["start_chance"])       # null = okänt, inte 0
        self.assertNotIn(99, D.fcat)                            # bara spelare som finns i FPL
        self.assertEqual(D.fcat_meta["gws"], [17, 18])

    def test_free_endpoint_without_key(self):
        D, calls = self.run_load(resp=FREE)
        self.assertEqual(calls[0].full_url, m.FC_FREE)
        self.assertIsNone(calls[0].get_header("Authorization"))
        self.assertEqual(D.fcat[1][17]["xp"], 5.9)
        self.assertIsNone(D.fcat[1][17]["xp_q90"])
        self.assertFalse(D.fcat_meta["keyed"])

    def test_cache_younger_than_15_min_is_reused(self):
        D, calls = self.run_load(key="k", cached=dict(KEYED, _keyed=True), cached_age=60)
        self.assertEqual(calls, [])
        self.assertTrue(D.fcat_ok)
        self.assertEqual(m.src_status("FPL Cat"), "ok")

    def test_old_cache_refetched(self):
        D, calls = self.run_load(key="k", cached=dict(KEYED, _keyed=True), cached_age=20 * 60, resp=KEYED)
        self.assertEqual(len(calls), 1)

    def test_error_without_cache_is_visible(self):
        e = urllib.error.HTTPError(m.FC_URL, 401, "x", {}, None)
        D, _ = self.run_load(key="fel", err=e)
        self.assertFalse(D.fcat_ok)
        self.assertEqual(m.src_status("FPL Cat"), "fel")
        self.assertIn("401", m.SOURCES["FPL Cat"]["note"])

    def test_error_with_cache_shows_stale(self):
        D, _ = self.run_load(key="k", cached=dict(KEYED, _keyed=True), cached_age=3600, err=OSError("nere"))
        self.assertTrue(D.fcat_ok)
        self.assertTrue(D.fcat_meta["stale"])
        self.assertEqual(m.src_status("FPL Cat"), "gammal")

    def test_copy_for_other_gameweek_not_used(self):
        old = dict(KEYED, _keyed=True, players=[{"id": 1, "gameweeks": [{"gameweek": 16, "xp": 3.0}]}])
        D, _ = self.run_load(key="k", cached=old, cached_age=3600, err=OSError("nere"))
        self.assertFalse(D.fcat_ok)
        self.assertEqual(m.src_status("FPL Cat"), "fel")

    def test_key_from_env_local_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, ".env.local"), "w") as fh:
                fh.write("ANNAT=1\nFPLCAT_API_KEY=fil-nyckel\n")
            old, m.HERE = m.HERE, tmp
            saved = os.environ.pop("FPLCAT_API_KEY", None)
            try:
                self.assertEqual(m.fplcat_key(), "fil-nyckel")
            finally:
                m.HERE = old
                if saved is not None:
                    os.environ["FPLCAT_API_KEY"] = saved

    def test_credit_text(self):
        self.assertIn('href="https://fplcat.com"', m.FC_CREDIT)
        self.assertIn("Projections:", m.FC_CREDIT)
        self.assertIn("FPL Cat model", m.FC_CREDIT)
        self.assertNotIn("nofollow", m.FC_CREDIT)


if __name__ == "__main__":
    unittest.main()
