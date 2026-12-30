"""Tester för de öppna prognoserna, andra åsikten om byten och riskrådet. Körs utan nätverk."""
import importlib.util
import os
import types
import unittest
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("fpl_planer_p", os.path.join(HERE, "..", "fpl_planer.py"))
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


def data(**kw):
    D = types.SimpleNamespace(gws=[19, 20, 21], deadlines={1: datetime(2026, 8, 14, tzinfo=timezone.utc)}, fcat_ok=False, fcat={},
                              players={1: {"code": 11, "web_name": "A"}, 2: {"code": 22, "web_name": "B"}}, use_alt=True)
    D.__dict__.update(kw)
    return D


def core(age_days=0, first=19, codes=("11", "22")):
    ts = (datetime.now(timezone.utc) - timedelta(days=age_days)).isoformat()
    return [{"player_id": str(n + 1), "player_code": c, "forecast_created_at": ts,
             f"GW{first}_predicted_points": str(2.0 + n), f"GW{first + 1}_predicted_points": "nan" if n else "4"}
            for n, c in enumerate(codes)]


PLCAT = [{"gw": "19", "element": "1", "name": "A", "xp": "1.5"}, {"gw": "19", "element": "1", "name": "A", "xp": "2.0"},
         {"gw": "20", "element": "2", "name": "B", "xp": "3"}, {"gw": "20", "element": "1", "name": "A", "xp": "1"},
         {"gw": "5", "element": "2", "name": "B", "xp": "9"}]


class Prognoser(unittest.TestCase):
    def setUp(self):
        self.keep = m.fetch_csv, m._alt_manifest_time
        m.SOURCES.clear()
        m._alt_manifest_time = lambda url: datetime.now(timezone.utc).isoformat()

    def tearDown(self):
        m.fetch_csv, m._alt_manifest_time = self.keep
        m.SOURCES.clear()

    def load(self, c, p, **kw):
        def fake(url, name, permanent=False):
            rows = c if "core" in name else p
            if rows:
                m.src_log(m._src_of(name), "ok", 1)
            return rows
        m.fetch_csv = fake
        D = data(**kw)
        m.load_alt(D)
        return D

    def test_bada(self):
        D = self.load(core(), PLCAT)
        self.assertEqual(D.alt["core"], {1: {19: 2.0, 20: 4.0}, 2: {19: 3.0}})      # nan = okänt, inte 0
        self.assertEqual(D.alt["plcat"][1][19], 3.5)                                # dubbelomgång summeras
        self.assertNotIn(5, D.alt["plcat"][2])
        self.assertEqual(m.src_status("Core-prognos"), "ok")
        self.assertEqual(m.src_status("pl-catalogue"), "ok")

    def test_en_nere_stoppar_inte_den_andra(self):
        D = self.load(None, PLCAT)
        self.assertEqual(list(D.alt), ["plcat"])
        self.assertEqual(m.src_status("Core-prognos"), "fel")

    def test_fel_spelare_eller_gammal_omgang_anvands_inte(self):
        D = self.load(core(codes=("99", "98")), None)
        self.assertEqual(D.alt, {})
        self.assertIn("stämmer", m.SOURCES["Core-prognos"]["note"])
        D = self.load(core(first=17), None)
        self.assertEqual(D.alt, {})
        self.assertIn("GW19", m.SOURCES["Core-prognos"]["note"])

    def test_gammal_prognos_marks(self):
        self.load(core(age_days=9), PLCAT)
        self.assertEqual(m.src_status("Core-prognos"), "gammal")

    def test_avstangd(self):
        D = self.load(core(), PLCAT, use_alt=False)
        self.assertEqual(D.alt, {})
        self.assertEqual(m.src_status("pl-catalogue"), "av")

    def test_andra_asikt_bara_gemensamma_omgangar(self):
        D = self.load(core(), PLCAT)
        ops = {n: (round(d, 2), a, b) for n, d, a, b in m.second_opinion(D, 1, 2)}
        self.assertEqual(ops, {"Core-prognos": (1.0, 19, 19), "pl-catalogue": (2.0, 20, 20)})
        self.assertIn("håller med", m.opinion_html(D, 1, 2))
        self.assertIn("håller inte med", m.opinion_html(D, 2, 1))
        self.assertEqual(m.opinion_html(data(alt={}), 1, 2), "")

    def test_kallhanvisning(self):
        D = self.load(core(), PLCAT, fcat_ok=True, fcat={1: {19: {"xp": 4.0}}})
        for x in ("cooperoliver-py/FPL-Core-Insights", "oladeeayo/pl-catalogue", 'href="https://fplcat.com"'):
            self.assertIn(x, m.alt_credits(D))


class Risk(unittest.TestCase):
    def res(self, a, c, runs=1000):
        mk = lambda n: {"v": [i < n for i in range(runs)], "t": [i < 3 * n for i in range(runs)], "p": 0}
        return {"A": mk(a), "C": mk(c)}

    def test_tydlig_skillnad(self):
        self.assertEqual(m.risk_call(self.res(50, 90), 1000)["val"], "risk")
        self.assertEqual(m.risk_call(self.res(90, 50), 1000)["val"], "lugn")

    def test_slump_ger_inget_rad(self):
        self.assertEqual(m.risk_call(self.res(50, 52), 1000)["val"], "lika")
        self.assertEqual(m.risk_call(self.res(50, 50), 1000)["val"], "lika")

    def test_topp3_nar_vinst_ar_for_osannolik(self):
        self.assertEqual(m.risk_call(self.res(2, 5), 1000)["mal"], "sluta topp 3")
        self.assertIsNone(m.risk_call({"A": {}}, 1000))


if __name__ == "__main__":
    unittest.main()
