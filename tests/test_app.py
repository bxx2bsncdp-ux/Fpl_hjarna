# -*- coding: utf-8 -*-
"""Appen från 5.0: byt nu mot spara, underlaget till coachen, säsongen, råden och coachens svar i JavaScript."""
import json
import os
import subprocess
import sys
import tempfile
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import fpl_planer as m  # noqa: E402

SRC = open(os.path.join(HERE, "..", "fpl_planer.py"), encoding="utf-8").read()


def liten():
    """15 egna spelare och en bättre försvarare (16) att köpa, två omgångar."""
    pos = dict(zip(range(1, 17), [1, 1] + [2] * 5 + [3] * 5 + [4] * 3 + [2]))
    D = types.SimpleNamespace()
    m.POS = D.pos = pos
    m.CLUB = D.club = {i: i for i in pos}
    D.gws, D.max_ft, D.team_limit = [5, 6], 5, 3
    D.xp = {g: {i: 3.0 for i in pos} for g in D.gws}
    for g in D.gws:
        D.xp[g][7], D.xp[g][16] = 1.0, 6.0
    D.val, D.p0 = D.xp, {g: {i: 0.0 for i in pos} for g in D.gws}
    D.xp_h = {i: sum(D.xp[g][i] for g in D.gws) for i in pos}
    D.cost = {i: 50 for i in pos}
    D.squad, D.sell = list(range(1, 16)), {i: 50 for i in range(1, 16)}
    return D


class BytNuEllerSpara(unittest.TestCase):
    def setUp(self):
        self.sm, self.pc, self.mc = m.search_moves, m.pick_captain, m.move_cost
        m.search_moves = lambda D, sq, bank, sell, k, avoid=(): ((8.0, 7, 16, 8.0, 0.0), None) if 7 in sq else (None, None)
        m.pick_captain = lambda D, xi, sel, safe=False: tuple(sorted(xi, key=lambda i: -sel[i])[:2])
        m.move_cost = lambda D, ft, used: 0.0
        self.hv, m.horizon_value = m.horizon_value, lambda sq, D, k, **kw: sum(D.xp[g][i] for g in D.gws[k:] for i in sq)

    def tearDown(self):
        m.search_moves, m.pick_captain, m.move_cost, m.horizon_value = self.sm, self.pc, self.mc, self.hv

    def test_hold_sparar_bara_forsta_omgangen(self):
        D = liten()
        nu = m.simulate(D, 1, 0, {}, ())
        spara = m.simulate(D, 1, 0, {}, (), hold=True)
        self.assertEqual([list(map(tuple, s["moves"])) for s in nu], [[(7, 16)], []])
        self.assertEqual([list(map(tuple, s["moves"])) for s in spara], [[], [(7, 16)]])
        self.assertEqual(spara[0]["ft_after"], 2)
        self.assertGreater(sum(s["pts"] for s in nu), sum(s["pts"] for s in spara))

    def test_valt_forsta_byte_anvands_och_kostar_ratt(self):
        D = liten()
        vald = m.simulate(D, 1, 0, {}, (), first=[(6, 16)])
        self.assertEqual([tuple(x) for x in vald[0]["moves"]], [(6, 16)])
        self.assertEqual(vald[0]["hits"], 0)
        self.assertEqual(m.simulate(D, 0, 0, {}, (), first=[(6, 16)])[0]["hits"], 1)

    def test_strategier_huvudforslag_forst(self):
        D, old = liten(), m.top_moves
        m.top_moves = lambda *a, **k: [(8, 7, 16), (2, 6, 17)]
        D.pos[17], D.club[17], D.cost[17], D.sell[17] = 2, 17, 50, 50
        for g in D.gws:
            D.xp[g][17], D.p0[g][17] = 4.0, 0.0
        try:
            r = m.strategies(D, 1, 0, {}, (), m.simulate(D, 1, 0, {}, ()))
        finally:
            m.top_moves = old
        self.assertEqual([(x["typ"], x["mv"]) for x in r], [("huvud", [[7, 16]]), ("byte", [[6, 17]]), ("spara", [])])
        self.assertEqual(m.strategies(D, 1, 0, {}, (), [{"chip": "wildcard", "moves": []}]), [])


class SasongOchRad(unittest.TestCase):
    def D(self):
        D = types.SimpleNamespace(last_done=3, players={i: {"web_name": f"S{i}"} for i in range(1, 14)})
        D.events = {3: {"finished": True, "average_entry_score": 40}}
        D.live_all = {3: {i: {"total_points": i} for i in range(1, 14)}}
        D.hist = {"current": [{"event": 3, "points": 60, "event_transfers_cost": 8, "points_on_bench": 5}]}
        D.entry = {"leagues": {"classic": [{"league_type": "x", "name": "A<b>", "entry_rank": 2, "entry_last_rank": 5, "rank_count": 9},
                                            {"league_type": "s", "name": "Sweden", "entry_rank": 7}]}}
        return D

    def test_minuspoang_dras_av(self):
        h = m.season_html(self.D())
        self.assertIn(">52<", h)
        self.assertIn("slagit snittet 1 av 1", h)

    def test_bara_privata_ligor_och_escapat(self):
        h = m.leagues_html(self.D())
        self.assertIn("A&lt;b&gt;", h)
        self.assertIn("2 av 9", h)
        self.assertNotIn("Sweden", h)

    def test_rad_mot_utfall(self):
        D, old = self.D(), m.HISTORY
        with tempfile.TemporaryDirectory() as t:
            m.HISTORY = t
            try:
                self.assertEqual(m.advice_track(D), [])
                self.assertIn("sparas från och med nu", m.advice_html(D))
                with open(os.path.join(t, "xp_gw3.json"), "w") as fh:
                    json.dump({"xi": list(range(1, 12)), "cap": 10, "blend": {str(i): 2 for i in range(1, 12)},
                               "rad": {"A": {"byten": [[1, 12]]}}}, fh)
                r = m.advice_track(D)[0]
            finally:
                m.HISTORY = old
        self.assertEqual((r["xp"], r["p"], r["cp"], r["best"], r["byten"]), (24, 76, 10, 11, 11))


class EgenLogg(unittest.TestCase):
    def test_kapten_bank_och_chip(self):
        D = SasongOchRad().D()
        D.players.update({14: {"web_name": "S14"}, 15: {"web_name": "S15"}})
        D.live_all[3].update({14: {"total_points": 14}, 15: {"total_points": 15}})
        D.entry["id"] = 1
        D.hist["chips"] = [{"name": "bboost", "event": 3}]
        picks = [{"element": i, "position": i, "multiplier": 2 if i == 9 else 1, "is_captain": i == 9} for i in range(1, 16)]
        old, m.fetch = m.fetch, lambda *a, **k: {"picks": picks, "active_chip": "bboost"}
        try:
            r = m.load_own_log(D)[0]
        finally:
            m.fetch = old
        self.assertEqual((r["cap"], r["cp"], r["bp"], r["bank"]), (9, 9, 15, 54))
        self.assertIn("<em>+54</em>", m.chip_results(D))
        self.assertIn("bäst i elvan 0 av 1", m.captain_html(D))

    def test_saknade_lag_stoppar_inte_sidan(self):
        D = SasongOchRad().D()
        D.entry["id"] = 1
        def fel(*a, **k):
            raise OSError("nere")
        old, m.fetch = m.fetch, fel
        try:
            self.assertEqual(m.load_own_log(D), [])
        finally:
            m.fetch = old
        self.assertEqual((m.captain_html(D), m.chip_results(D)), ("", ""))

    def test_tecken(self):
        self.assertEqual([m.heltal(x) for x in (4, -4, 0)], ["+4", "−4", "0"])


class Coachen(unittest.TestCase):
    """Kör sidans riktiga JavaScript i node med påhittade testspelare."""

    def kor(self, uttryck):
        del1 = SRC[SRC.index("/* ------------------------------------------------------------------ lag:"):
                   SRC.index("/* ------------------------------------------------------------------ små diagram")]
        del2 = SRC[SRC.index("/* ------------------------------------------------------------------ Mitt lag:"):
                   SRC.index("/* ------------------------------------------------------------------ Transfers */")]
        hj = "\n".join(l for l in SRC.splitlines() if l.startswith(("function h(", "function sum(", "function mny(", "function f1(", "function sg(", "function fxAvg(")))
        pos = [1, 1] + [2] * 5 + [3] * 5 + [4] * 3 + [2]
        pl = [{"i": i, "n": n, "t": 1, "p": pos[i - 1], "c": 50, "o": 5, "x": [x, x], "z": [0, 0], "m": [90, 90], "xh": 2 * x, "ps": .9, "g": .3, "fo": 3, "mi": 900,
               "st": "a", "pr": 0, "ax": [[x, x]]}
              for i, (n, x) in enumerate([("Ett", 3), ("Två", 2), ("Tre", 4), ("Fyra", 4.1), ("Fem", 4.2), ("Sex", 1), ("Såld", 1.1), ("Groß", 5),
                                         ("Ødegaard", 5.1), ("Tio", 5.2), ("Elva", 5.3), ("Tolv", 1.5), ("Haaland", 9), ("Fjorton", 4.5),
                                         ("Femton", 1.6), ("Köpt", 6)], 1)]
        xi, bn = [1, 3, 4, 5, 16, 8, 9, 10, 11, 13, 14], [2, 15, 12, 6]
        gw = [{"gw": 5, "mv": [[7, 16]], "ch": None, "c": 13, "v": 16, "pts": 60, "hits": 0, "g": 9.8, "bk": 0, "xi": xi, "bn": bn},
              {"gw": 6, "mv": [[9, 7]], "ch": None}]
        P = {"gws": [5, 6], "sq": list(range(1, 16)), "pl": pl, "bank": 0, "ft": 1, "hit": 4, "lim": 3, "axn": ["Egen"], "maxft": 5, "brk": ["speltid"], "im": [], "tc": {},
             "league": "L", "teams": {"1": "AAA"}, "tname": {"1": "Aaa"}, "fx": {"1": [[["BBB", 1, 2]], [["CCC", 0, 4]]]},
             "plans": {"A": {"gw": gw}},
             "as": {"kap": {"A": ["9 xP", "x"]}, "byt": {"A": [[7, 16, ["a", "b"], ["Nu", "Nu"]]]}, "strat": {"A": [
                 {"typ": "huvud", "mv": [[7, 16]], "pts": [60, 60], "hits": 0, "bk": 0, "ft": 1, "sen": [], "why": [["b"]], "nar": None},
                 {"typ": "byte", "mv": [[6, 16]], "pts": [59, 60], "hits": 0, "bk": 0, "ft": 1, "sen": [], "why": [["c"]], "nar": None},
                 {"typ": "spara", "mv": [], "pts": [55, 60], "hits": 0, "bk": 0, "ft": 2, "sen": [], "why": [], "nar": None}]},
                    "alt": [], "fel": [], "chips": [], "lig": None, "lv": {}}}
        prog = ("var P=" + json.dumps(P) + ",G=P.gws,NG=2,PL={},APP={},inited={},RISK='A',POSN=['','MV','FÖR','MIT','ANF'],"
                "ls={},localStorage={getItem:function(k){return ls[k]||null},setItem:function(k,v){ls[k]=v}},"
                "d={getElementById:function(){return null},addEventListener:function(){},querySelector:function(){return null}},root={classList:{add:function(){},remove:function(){}}};"
                "P.pl.forEach(function(p){PL[p.i]=p;});" + hj + SRC[SRC.index("var PGR="):SRC.index("function openP(id)")] + del1 + del2 + "M={m:'xp'};loadM();console.log(JSON.stringify(" + uttryck + "));")
        r = subprocess.run(["node", "-e", prog], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        return json.loads(r.stdout)

    def test_ratt_svar_for_ratt_fraga(self):
        r = self.kor("['Vem ska vara kapten?','Ska jag göra ett byte?','odegaard','ska jag sälja gross','Haaland eller Tio','Vad blir vädret?'].map(function(q){return answer(q).h;})")
        self.assertEqual(r, ["Kapten: Haaland", "Såld ut, Köpt in", "Ødegaard: behåll nu, sälj i GW6", "Groß: behåll", "Haaland före Tio",
                             "Det kan jag inte svara på"])

    def test_egen_version_ror_inte_forslaget(self):
        r = self.kor("(function(){var fore=JSON.stringify(P.plans);var n=swapM(12,8);M.cur=n;return [changedM(),ptsM()<M.rec.pts,n.xi.indexOf(12)>=0,fore===JSON.stringify(P.plans)];})()")
        self.assertEqual(r, [True, True, True, True])

    def test_otillaten_uppstallning_stoppas(self):
        self.assertEqual(self.kor("[swapM(2,3),swapM(15,14)!==null]"), [None, True])

    def test_avvisat_byte_ger_laget_utan_bytet(self):
        r = self.kor("(function(){setDec('byte',-1);loadM();var a=[M.rec.xi.concat(M.rec.bn).sort(function(x,y){return x-y;}),dec('byte')];setDec('byte',0);loadM();return a.concat([M.rec.xi.indexOf(16)>=0]);})()")
        self.assertEqual(r, [list(range(1, 16)), -1, True])

    def test_eget_val_av_byte_ger_ratt_lag_och_gar_att_angra(self):
        r = self.kor("(function(){renderD=renderM=function(){};pickMv([[6,16]]);var a=[dec('byte'),curMv(),M.rec.xi.concat(M.rec.bn).indexOf(6)<0,M.rec.xi.concat(M.rec.bn).indexOf(7)>=0];"
                     "pickMv(planG().mv);a.push(dec('byte'),curMv());pickMv([]);a.push(dec('byte'),curMv());return a;})()")
        self.assertEqual(r, [-1, [[6, 16]], True, True, 1, [[7, 16]], -1, []])

    def test_skillnaden_mot_forslaget_visas(self):
        r = self.kor("(function(){M.cur=swapM(12,8);return [diffM().map(function(x){return x[0];}),verM(-1).indexOf('Återställ')>0];})()")
        self.assertEqual(r, [["Elvan"], True])

    def test_foljdfragor_gar_pa_samma_spelare(self):
        r = self.kor("['Vem ska vara kapten?','Varför?','Vad är risken?','Vem är näst bäst?'].map(function(q){var a=answer(q);LOG=[a].concat(LOG);return a.h;})")
        self.assertEqual(r, ["Kapten: Haaland", "Därför Haaland", "Risken med Haaland", "Köpt som kapten?"])

    def test_andrat_forslag_kraver_nytt_godkannande(self):
        r = self.kor("(function(){setDec('byte',1);var a=dec('byte');P.plans.A.gw[0].mv=[[6,16]];return [a,dec('byte')];})()")
        self.assertEqual(r, [1, 0])


if __name__ == "__main__":
    unittest.main()
