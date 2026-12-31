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
        self.assertIn("2 av 2 modeller håller med", m.opinion_html(D, 1, 2))
        self.assertIn("0 av 2 modeller håller med", m.opinion_html(D, 2, 1))
        self.assertIn("+1,0", m.opinion_text(D, 1, 2)[0])
        self.assertEqual(m.opinion_html(data(alt={}), 1, 2), "")

    def test_kallhanvisning(self):
        D = self.load(core(), PLCAT, fcat_ok=True, fcat={1: {19: {"xp": 4.0}}})
        for x in ("cooperoliver-py/FPL-Core-Insights", "oladeeayo/pl-catalogue", 'href="https://fplcat.com"'):
            self.assertIn(x, m.alt_credits(D))


class Samlad(unittest.TestCase):
    def data(self, **kw):
        D = data(gws=[19, 20], club={1: 1, 2: 1, 3: 2}, fix={1: {19: [1], 20: [1]}, 2: {19: [], 20: [1]}},
                 players={1: {}, 2: {}, 3: {}}, xp={19: {1: 4.0, 2: 2.0, 3: 0.0}, 20: {1: 4.0, 2: 2.0, 3: 3.0}},
                 parts={19: {1: {"_avail": 1.0}, 2: {"_avail": 0.0}}, 20: {}},
                 alt={"core": {1: {19: 6.0, 20: 6.0}, 2: {19: 5.0}, 3: {19: 5.0}}})
        D.__dict__.update(kw)
        m.SOURCES.clear()
        return D

    def test_vikterna_ar_rimliga(self):
        for step, tab in m.BLEND.items():
            for have, w in tab.items():
                self.assertEqual(set(have), set(w))
                self.assertTrue(0 < sum(w.values()) < 1, step)       # egen modell finns alltid med
        self.assertEqual(m.blend_w(9, ["core"]), m.BLEND[5][("core",)])
        self.assertEqual(m.blend_w(1, []), {})
        self.assertEqual(m.blend_w(1, ["core", "plcat"]), m.BLEND[1][("core",)])

    def test_vags_ihop_men_aldrig_for_den_som_inte_kan_spela(self):
        D = self.data()
        m.blend_models(D)
        self.assertAlmostEqual(D.xp[19][1], 0.45 * 4 + 0.55 * 6)
        self.assertAlmostEqual(D.xp[20][1], 0.55 * 4 + 0.45 * 6)
        self.assertEqual(D.xp[19][2], 2.0)      # tillgänglighet 0: de andra modellerna används inte
        self.assertEqual(D.xp[19][3], 0.0)      # ingen match
        self.assertEqual(D.xp[20][3], 3.0)      # ingen annan prognos: egen modell
        self.assertEqual(D.xp_ours[19][1], 4.0)
        self.assertAlmostEqual(D.xp_h[1], D.xp[19][1] + D.xp[20][1])

    def test_gammal_kalla_vags_inte_in(self):
        D = self.data()
        m.src_log("Core-prognos", "gammal", 1)
        m.blend_models(D)
        self.assertEqual(D.xp[19][1], 4.0)
        m.SOURCES.clear()


class Risk(unittest.TestCase):
    def res(self, a, c, runs=1000):
        mk = lambda n: {"v": [i < n for i in range(runs)], "t": [i < 3 * n for i in range(runs)], "p": 0}
        return {"A": mk(a), "C": mk(c)}

    def test_tydlig_skillnad(self):
        self.assertEqual(m.risk_call(self.res(50, 90), 1000)["val"], "C")
        self.assertEqual(m.risk_call(self.res(90, 50), 1000)["val"], "A")
        r = self.res(50, 50)
        r["B"] = self.res(90, 0)["A"]
        self.assertEqual(m.risk_call(r, 1000)["val"], "B")

    def test_slump_ger_inget_rad(self):
        self.assertEqual(m.risk_call(self.res(50, 52), 1000)["val"], "A")
        self.assertEqual(m.risk_call(self.res(50, 50), 1000)["val"], "A")

    def test_topp3_nar_vinst_ar_for_osannolik(self):
        self.assertEqual(m.risk_call(self.res(2, 5), 1000)["mal"], "sluta topp 3")
        self.assertIsNone(m.risk_call({"A": {}}, 1000))

    def test_bara_vald_niva_visas_utan_javascript(self):
        self.assertEqual(m.by_level({"A": "x", "C": "y"}), '<div class="rk rk-A">x</div><div class="rk rk-C">y</div>')
        self.assertIn(".rk{display:none}.risk-A .rk-A", m.CSS)
        self.assertEqual(set(m.LEVELS), set(m.PLAN_INFO))


if __name__ == "__main__":
    unittest.main()
