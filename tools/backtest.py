#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Backtest av FPL-planerarens xP-modell (bara standardbiblioteket).

  python3 tools/backtest.py            hela körningen: mätning, viktprov, BPS-tabell, sparade prognoser
  python3 tools/backtest.py --snabb    bara mätning med nuvarande vikter (ingen viktsökning), skrivs till backtest_snabb.json

Två sorters prov:

1. Sanna prognoser: data/processed/prognoser/xp_gw*.json sparas av planeraren före deadline.
   De jämförs med utfallet från FPL:s event/{gw}/live. Här kan egen modell, FPL:s ep_next och SquadPilot
   jämföras rättvist, eftersom alla tre gjordes före matcherna.

2. Tidigare säsonger (vaastav/Fantasy-Premier-League, MIT): planerarens egna funktioner (team_ratings,
   player_features, fixture_points, fixture_dist) körs omgång för omgång, med bara data från omgångar före
   den som prognostiseras.

Vad som INTE fanns historiskt (och därför saknas i prov 2):
  - skadenyheter, status och chance_of_playing (alla spelare räknas som tillgängliga)
  - FPL:s ep_next före deadline (vaastavs xP-kolumn sparas efter omgången och läcker facit, så den används inte)
  - FPL-Core-Insights (straffordning, touches i boxen), Understat, förra säsongen per spelare,
    cup- och Europamatcher (vila), FPL:s lagstyrka (utgångsläget blir ligasnittet)
  - SquadPilot
Det gör att prov 2 underskattar hur bra modellen är på spelare som inte spelar (skadade och avstängda),
och att jämförelsen med FPL bara kan göras i prov 1.

Viktprov: vikterna väljs på 2023-24 och 2024-25 och prövas på 2025-26. Ett nytt värde föreslås bara om
felet (MSE) på 2025-26 blir minst 0,5 % lägre. 2026-27 (pågående) rapporteras separat.
"""
import contextlib, csv, importlib.util, io, json, math, os, re, sys, time, types, urllib.error, urllib.request
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import kalibrera as K  # noqa: E402  (hämtning och cache av vaastav)
import fplcache as FC  # noqa: E402  (FPL:s läge före deadline, valfritt)

spec = importlib.util.spec_from_file_location("planer", os.path.join(ROOT, "fpl_planer.py"))
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

OUT_JSON = os.path.join(ROOT, "data", "processed", "backtest.json")
OUT_MD = os.path.join(ROOT, "BACKTEST.md")
PROG = os.path.join(ROOT, "data", "processed", "prognoser")
FIRST_TARGET = 6          # samma som kalibreringen: innan dess finns för lite data
MIN_GAIN = 0.005          # ny vikt bara om valideringsfelet minskar minst 0,5 %
TRAIN = ("2023-24", "2024-25")
VALID = "2025-26"
CURRENT = "2026-27"
PRICE_BANDS = ((0, 50, "< £5,0"), (50, 75, "£5,0–7,4"), (75, 100, "£7,5–9,9"), (100, 999, "£10,0+"))
CAPTAIN_POOL = 20         # kaptensprov: välj bland de 20 mest valda spelarna i omgången
STATS = ("minutes", "starts", "goals_scored", "assists", "expected_goals", "expected_assists",
         "expected_goals_conceded", "goals_conceded", "clean_sheets", "saves", "bonus", "bps", "yellow_cards",
         "red_cards", "defensive_contribution", "total_points", "own_goals", "penalties_missed", "penalties_saved")
GRID = {"SUB_MINUTES": [18.0, 22.0], "START_RECENT_W": [0.5, 0.6, 0.75, 0.9], "XG_SHARE": [0.7, 0.85, 1.0], "XA_SHARE": [0.7, 0.85, 1.0],
        "TEAM_XG_W": [0.5, 0.65, 0.8, 1.0], "PRIOR_SCALE": [0.6, 0.75, 0.9, 1.0]}


def scoring_for(season):
    """Poängregler per säsong. Dagens regler från FPL:s API (testfixturen), men defensiva bidrag
    fanns först 2025-26: äldre säsonger får DC = 0."""
    with open(os.path.join(ROOT, "tests", "fixtures", "game_config_2026-27.json"), encoding="utf-8") as fh:
        S = m.scoring_table(json.load(fh)["scoring"])
    if season < "2025-26":
        S = dict(S)
        S["dc"] = {k: 0 for k in S["dc"]}
    return S

# ======================================================================= data


def fetch_fixtures(season):
    """vaastavs fixtures.csv (FPL:s svårighet per match). Sparas i samma cache som merged_gw."""
    fp = os.path.join(K.CACHE, f"fixtures_{season}.csv")
    if os.path.exists(fp) and os.path.getsize(fp) > 0:
        with open(fp, encoding="utf-8") as fh:
            return fh.read()
    url = K.url_from_config().format(season=season).replace("gws/merged_gw.csv", "fixtures.csv")
    try:
        import urllib.request
        req = urllib.request.Request(url, headers={"User-Agent": K.UA})
        with urllib.request.urlopen(req, timeout=60) as r:
            text = r.read().decode("utf-8")
        os.makedirs(K.CACHE, exist_ok=True)
        with open(fp, "w", encoding="utf-8") as fh:
            fh.write(text)
        return text
    except Exception as e:
        print(f"  ! kunde inte hämta fixtures.csv för {season} ({e})")
        return None


class Season:
    """En säsong ur vaastav: statistik per omgång och spelare (dubbelomgångar summeras), matcher och lag."""

    def __init__(self, name, text):
        self.name = name
        rows = list(csv.DictReader(io.StringIO(text)))
        fx_names = {}
        for r in rows:
            fx_names.setdefault(r["fixture"], {})[r["was_home"] == "True"] = r["team"]
        name_id = {}
        for r in rows:
            other = fx_names.get(r["fixture"], {}).get(r["was_home"] != "True")
            if other:
                name_id[other] = int(m.f(r["opponent_team"]))
        self.stats, self.meta, self.fx = {}, {}, {}
        self.has_dc = "defensive_contribution" in (rows[0] if rows else {})
        for r in rows:
            pos = K.POS.get(r.get("position", ""))
            gw = int(m.f(r.get("GW") or r.get("round")))
            team = name_id.get(r["team"])
            if not pos or not gw or team is None:
                continue
            el = int(m.f(r["element"]))
            s = self.stats.setdefault(gw, {}).setdefault(el, {k: 0.0 for k in STATS})
            for k in STATS:
                s[k] += m.f(r.get(k))
            mt = self.meta.setdefault(el, {"pos": pos, "name": r["name"], "team": {}, "value": {}, "sel": {}})
            mt["team"][gw] = team
            mt["value"][gw] = int(m.f(r.get("value")))
            mt["sel"][gw] = int(m.f(r.get("selected")))
            home = r["was_home"] == "True"
            fx = self.fx.setdefault(r["fixture"], {"id": int(m.f(r["fixture"])), "event": gw, "team_h": None, "team_a": None,
                                                   "team_h_score": m.f(r.get("team_h_score")),
                                                   "team_a_score": m.f(r.get("team_a_score"))})
            fx["team_h" if home else "team_a"] = team
        self.fx = [v for v in self.fx.values() if v["team_h"] is not None and v["team_a"] is not None]
        self.teams = sorted({t for fx in self.fx for t in (fx["team_h"], fx["team_a"])})
        self.fdr = {}          # match-id -> (svårighet för hemmalaget, för bortalaget), från vaastavs fixtures.csv
        ft = fetch_fixtures(name)
        for r in csv.DictReader(io.StringIO(ft or "")):
            try:
                self.fdr[int(r["id"])] = (int(r["team_h_difficulty"]), int(r["team_a_difficulty"]))
            except (KeyError, ValueError):
                pass
        self.gws = sorted(self.stats)
        self.tname = {v: k for k, v in name_id.items()}      # lag-id (säsongens) -> namn (samma mellan säsonger)
        self.news = FC.load_season(name)   # {omgång: FPL före deadline} om tools/fplcache.py har hämtat det

    def team_fx_count(self, gw):
        c = {}
        for fx in self.fx:
            if fx["event"] == gw:
                for t in (fx["team_h"], fx["team_a"]):
                    c[t] = c.get(t, 0) + 1
        return c


# Vad backtesten tar från FPL:s läge före deadline (fplcache). Tomt = som 4.0 (inga nyheter, ingen lagstyrka).
#   "nyheter":   status, chance_of_playing och skadenyheten -> planerarens availability()
#   "ep":        FPL:s ep_next vägs in med EP_BLEND, som live
#   "lagstyrka": FPL:s lagstyrka som utgångsläge (strength_prior), som live
NEWS = {"nyheter", "lagstyrka", "ep"}   # som live; tom mängd = som backtesten i 4.0
TEAM_NORM = m.TEAM_NORM   # startchanserna i varje lag villkoras på exakt 1 målvakt och 10 utespelare (m.fixed_places)


EVAL_NEW = True   # 4.1.1: nyförvärv ingår i utvärderingen även med 0 minuter (samma fall med och utan m.NEW_PLAYERS)
_SEASONS = {}


def prev_name(season):
    y = int(season[:4]) - 1
    return f"{y}-{str(y + 1)[2:]}"


def player_codes(season):
    """vaastavs players_raw.csv: spelar-id (säsongens) -> FPL:s spelarkod (samma mellan säsonger)."""
    fp = os.path.join(K.CACHE, f"players_raw_{season}.csv")
    if not (os.path.exists(fp) and os.path.getsize(fp) > 0):
        url = K.url_from_config().format(season=season).replace("gws/merged_gw.csv", "players_raw.csv")
        try:
            import urllib.request
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": K.UA}), timeout=60) as r:
                text = r.read().decode("utf-8")
            with open(fp, "w", encoding="utf-8") as fh:
                fh.write(text)
        except Exception as e:
            print(f"  ! kunde inte hämta players_raw.csv för {season} ({e})")
            return {}
    with open(fp, encoding="utf-8") as fh:
        return {int(m.f(r["id"])): int(m.f(r["code"])) for r in csv.DictReader(fh) if r.get("code")}


def prev_info(S):
    """Förra säsongen för säsong S, som FPL:s history_past: totaler per spelarkod, klubb (namn) vid säsongens slut
    och lagens anfallsstyrka (mål per match mot ligasnittet). Tomt om förra säsongen saknas."""
    if hasattr(S, "_prev"):
        return S._prev
    S._prev = None
    pn = prev_name(S.name)
    P = _SEASONS.get(pn)
    if P is None:
        text = K.fetch(pn)
        P = _SEASONS[pn] = Season(pn, text) if text else False
    if not P:
        return None
    codes = player_codes(pn)
    tot, team = {}, {}
    for gw in P.gws:
        for el, st in P.stats[gw].items():
            c = codes.get(el)
            if c is None:
                continue
            t = tot.setdefault(c, {k: 0.0 for k in STATS})
            for k in STATS:
                t[k] += st[k]
            team[c] = P.tname.get(P.meta[el]["team"].get(gw))
    gf, n = {}, {}
    for fx in P.fx:
        for t, g in ((fx["team_h"], fx["team_h_score"]), (fx["team_a"], fx["team_a_score"])):
            nm = P.tname.get(t)
            gf[nm] = gf.get(nm, 0.0) + g
            n[nm] = n.get(nm, 0) + 1
    mu = sum(gf.values()) / max(1, sum(n.values()))
    S._prev = {"tot": tot, "team": team, "rel": {t: (gf[t] / n[t]) / mu for t in n if mu > 0}, "games": len(P.gws)}
    S._codes = player_codes(S.name)
    return S._prev


def add_newcomers(D, S, g):
    """Nyförvärv som live (m.join_gws/m.load_history): första omgången i nuvarande klubben om den är efter säsongens
    första, förra säsongen (history_past) och gamla klubben i år."""
    D.join, D.hist_start, D.mover_old, D.last_gw = {}, {}, {}, 38
    g0 = S.gws[0]
    for el in D.players:
        tm = S.meta[el]["team"]
        gws = sorted(x for x in tm if x <= g)
        jg = g
        for x in reversed(gws):
            if tm[x] != tm[g]:
                D.mover_old[el] = tm[x]
                break
            jg = x
        if jg > g0:
            D.join[el] = jg
        else:
            D.mover_old.pop(el, None)
    pv = prev_info(S)
    if not pv:
        return
    for t in D.teams:
        D.teams[t]["code"] = S.tname.get(t)
    D.prev_team, D.prev_rel = pv["team"], pv["rel"]
    for el in D.join:
        c = S._codes.get(el)
        tot = pv["tot"].get(c)
        if not tot or tot["minutes"] <= 0:
            continue
        row = {src: tot.get(src, 0.0) for src in m.HIST_KEYS.values()}
        row.update(starts=tot["starts"], minutes=tot["minutes"], element_code=c)
        if m.NEW_PLAYERS:
            D.hist_start[el] = m.hist_entry(row, pv["games"])
        elif tot["minutes"] >= 900 and D.players[el]["minutes"] < m.HIST_MIN and D.cost[el] >= 55:
            D.hist_prior[el] = {k: 90 * row[src] / tot["minutes"] for k, src in m.HIST_KEYS.items()}   # som live i 4.1


def build_D(S, g):
    """Planerarens datastruktur inför omgång g, byggd bara av omgångar före g."""
    D = types.SimpleNamespace()
    D.S = scoring_for(S.name)
    snap = S.news.get(g) if NEWS else None
    D.snap = snap
    D.teams = {t: {"id": t} for t in S.teams}          # utan fplcache: ingen FPL-lagstyrka, utgångsläge = snittet
    if snap and "lagstyrka" in NEWS:
        for t in S.teams:
            D.teams[t].update(snap["teams"].get(str(t), {}))
    D.deadlines = {g: datetime.fromisoformat(snap["deadline"])} if snap else {}
    done = [gw for gw in S.gws if gw < g]
    D.live_all = {gw: S.stats[gw] for gw in done}
    D.live_gws = done[-m.LIVE_GWS:]
    D.live = {gw: D.live_all[gw] for gw in D.live_gws}
    D.last_done = done[-1] if done else 0
    D.finished_fx = [fx for fx in S.fx if fx["event"] < g]
    D.team_fx_count = {}
    for fx in D.finished_fx:
        for t in (fx["team_h"], fx["team_a"]):
            D.team_fx_count[(t, fx["event"])] = D.team_fx_count.get((t, fx["event"]), 0) + 1
    D.team_played = {t: sum(v for (tt, _), v in D.team_fx_count.items() if tt == t) for t in D.teams}
    D.players, D.pos, D.club, D.cost = {}, {}, {}, {}
    for el, mt in S.meta.items():
        if g not in mt["team"]:
            continue
        tot = {k: 0.0 for k in STATS}
        for gw in done:
            s = S.stats[gw].get(el)
            if s:
                for k in STATS:
                    tot[k] += s[k]
        p = {"id": el, "element_type": mt["pos"], "team": mt["team"][g], "now_cost": mt["value"][g],
             "status": "a", "penalties_order": None, "ep_next": 0.0, "web_name": mt["name"]}
        e = snap["elements"].get(str(el)) if snap else None
        if e and e.get("team") == mt["team"][g]:        # samma spelare och lag som i FPL före deadline
            p["ep_next"] = m.f(e.get("ep_next"))
            if "nyheter" in NEWS:
                p.update(status=e.get("status") or "a", chance_of_playing_next_round=e.get("chance_of_playing_next_round"),
                         news=e.get("news") or "")
        p.update(tot)
        D.players[el] = p
        D.pos[el], D.club[el], D.cost[el] = mt["pos"], mt["team"][g], mt["value"][g]
    D.gws = [g]
    D.fix = {t: {g: []} for t in D.teams}
    for fx in S.fx:
        if fx["event"] == g:
            dh, da = S.fdr.get(fx["id"], (3, 3))
            D.fix[fx["team_h"]][g].append((fx["team_a"], True, dh))
            D.fix[fx["team_a"]][g].append((fx["team_h"], False, da))
    D.core, D.core_ok, D.us_ok, D.us, D.hist_prior, D.fx_id = {}, False, False, {}, {}, {}
    add_newcomers(D, S, g)
    return D


def predict(S, g, dist=False):
    """Prognos för omgång g: {spelare: {...}} för spelare med minuter tidigare i säsongen och
    nyförvärv (även med 0 minuter, om EVAL_NEW), med match i g."""
    D = build_D(S, g)
    with contextlib.redirect_stdout(io.StringIO()):
        m.team_ratings(D)
        m.player_features(D)
    avail = {i: (m.availability(D, p, g, 0) if "nyheter" in NEWS and D.snap else 1.0) for i, p in D.players.items()}
    if TEAM_NORM:                     # som live (m.TEAM_NORM): en omgång i taget, så startchansen kan ändras direkt
        for i, v in m.team_starts(D, {i: a for i, a in avail.items() if D.fix[D.club[i]][g]}).items():
            D.feat[i]["pstart"] = v
    out = {}
    for i, p in D.players.items():
        if p["minutes"] <= 0 and not (EVAL_NEW and i in D.join):
            continue
        fx = D.fix[D.club[i]][g]
        if not fx:
            continue
        det, xp, d = {}, 0.0, {0: 1.0}
        ps1 = None
        for o, h, df in fx:
            xp += m.fixture_points(D, i, o, h, df, det)
            if dist:
                d = m._conv(d, m.fixture_dist(D, i, m.fixture_params(D, i, o, h, df)))
            if ps1 is None:
                P = m.fixture_params(D, i, o, h, df)
                ps1, psub = P["ps"], P["psub"]
        a = avail[i]
        xp *= a
        if dist and a < 1.0:              # spelar inte alls med chansen 1 - a
            d = {k: v * a for k, v in d.items()}
            d[0] = d.get(0, 0.0) + 1 - a
        if "ep" in NEWS and D.snap:
            xp = (1 - m.EP_BLEND) * xp + m.EP_BLEND * p["ep_next"]
        r = {"xp": xp, "em": det["_em"] * a, "ps": ps1 * a, "p0": 1 - a * (ps1 + (1 - ps1) * psub), "n": len(fx),
             "pos": D.pos[i], "cost": D.cost[i], "fpl": p["ep_next"] if D.snap else None, "new": i in D.join,
             "new_min": sum(D.live_all[x].get(i, {}).get("minutes", 0.0) for x in D.live_all if x >= D.join[i])
             if i in D.join else None}
        if dist:
            q = m.dist_summary(d)
            r.update({"p10": q["p10"], "p90": q["p90"], "p10plus": q["p10plus"],
                      "e_lo": sum(v for k, v in d.items() if k < q["p10"]),     # modellens egen chans under P10
                      "e_hi": sum(v for k, v in d.items() if k > q["p90"])})    # och över P90 (heltal: under 10 %)
        out[i] = r
    return out


def baseline_form(S, g, i, n=5):
    """Enkel jämförelse: snittpoäng i lagets senaste n omgångar före g (0 när spelaren inte spelade)."""
    team = S.meta[i]["team"].get(g)
    gws = [gw for gw in S.gws if gw < g and S.meta[i]["team"].get(gw, team) == team][-n:]
    if not gws:
        return 0.0
    return sum(S.stats[gw].get(i, {}).get("total_points", 0.0) for gw in gws) / len(gws)

# ======================================================================= mått


def spearman(a, b):
    return m.spearman(a, b)


def metrics(rows, key="xp"):
    """MAE, RMSE, bias (utfall − prognos) och rangkorrelation."""
    if not rows:
        return None
    e = [r["act"] - r[key] for r in rows]
    n = len(e)
    return {"n": n, "mae": sum(abs(x) for x in e) / n, "rmse": math.sqrt(sum(x * x for x in e) / n),
            "bias": sum(e) / n, "rho": spearman([r[key] for r in rows], [r["act"] for r in rows])}


def brier(pairs):
    return sum((p - y) ** 2 for p, y in pairs) / len(pairs) if pairs else None


def collect(S, gws=None, dist=False):
    """Alla prognosfall för en säsong: prognos plus utfall."""
    rows, by_gw = [], {}
    for g in gws or [gw for gw in S.gws if gw >= FIRST_TARGET]:
        pr = predict(S, g, dist)
        for i, r in pr.items():
            s = S.stats[g].get(i)
            if not s:
                continue
            r = dict(r, id=i, gw=g, act=s["total_points"], mins=s["minutes"], starts=s["starts"],
                     sel=S.meta[i]["sel"].get(g, 0), form=baseline_form(S, g, i))
            rows.append(r)
            by_gw.setdefault(g, []).append(r)
    return rows, by_gw


def summarize(rows, by_gw, dist=False):
    """Alla mått för en mängd prognosfall."""
    out = {"alla": metrics(rows), "form5": metrics(rows, "form"),
           "startade": metrics([r for r in rows if r["starts"] > 0])}
    out["per_position"] = {m.POS_NAME[p]: metrics([r for r in rows if r["pos"] == p]) for p in (1, 2, 3, 4)}
    out["per_pris"] = {lab: metrics([r for r in rows if lo <= r["cost"] < hi]) for lo, hi, lab in PRICE_BANDS}
    one = [r for r in rows if r["n"] == 1]
    out["minuter"] = {"mae": sum(abs(r["em"] - r["mins"]) for r in rows) / len(rows),
                      "bias": sum(r["mins"] - r["em"] for r in rows) / len(rows)}
    out["brier_start"] = brier([(r["ps"], 1.0 if r["starts"] > 0 else 0.0) for r in one])
    out["brier_0min"] = brier([(r["p0"], 1.0 if r["mins"] == 0 else 0.0) for r in one])
    base = sum(1.0 for r in one if r["starts"] > 0) / len(one) if one else 0
    out["brier_start_ref"] = brier([(base, 1.0 if r["starts"] > 0 else 0.0) for r in one])   # samma chans för alla
    if dist:
        dr = [r for r in rows if "p10" in r]
        out["tackning"] = {"under_p10": sum(r["act"] < r["p10"] for r in dr) / len(dr),
                           "over_p90": sum(r["act"] > r["p90"] for r in dr) / len(dr),
                           "inom": sum(r["p10"] <= r["act"] <= r["p90"] for r in dr) / len(dr),
                           "vantat_under": sum(r["e_lo"] for r in dr) / len(dr),
                           "vantat_over": sum(r["e_hi"] for r in dr) / len(dr)}
        out["brier_10plus"] = brier([(r["p10plus"], 1.0 if r["act"] >= 10 else 0.0) for r in dr])
        f10 = sum(r["act"] >= 10 for r in dr) / len(dr)
        out["brier_10plus_ref"] = brier([(f10, 1.0 if r["act"] >= 10 else 0.0) for r in dr])
        out["andel_10plus"] = {"prognos": sum(r["p10plus"] for r in dr) / len(dr), "utfall": f10}
    cap = {"egen": [], "form5": [], "mest_vald": [], "bast": []}
    for g, rs in by_gw.items():
        pool = sorted(rs, key=lambda r: -r["sel"])[:CAPTAIN_POOL]
        if len(pool) < 5:
            continue
        cap["egen"].append(max(pool, key=lambda r: r["xp"])["act"])
        cap["form5"].append(max(pool, key=lambda r: r["form"])["act"])
        cap["mest_vald"].append(pool[0]["act"])
        cap["bast"].append(max(r["act"] for r in pool))
    out["kapten"] = {k: (sum(v) / len(v) if v else None) for k, v in cap.items()}
    out["kapten"]["omgangar"] = len(cap["egen"])
    return out


def mse(rows):
    return sum((r["act"] - r["xp"]) ** 2 for r in rows) / len(rows)


def sub_minutes(seasons):
    """Uppmätta minuter per inhopp (spelade men startade inte, enkelomgångar)."""
    tot = n = 0.0
    for S in seasons:
        for gw in S.gws:
            c = S.team_fx_count(gw)
            for el, s in S.stats[gw].items():
                if s["starts"] == 0 and s["minutes"] > 0 and c.get(S.meta[el]["team"].get(gw)) == 1:
                    tot += s["minutes"]
                    n += 1
    return tot / n if n else None

# ======================================================================= viktprov


def bonus_table(season_list, prior=20.0):
    """P(bonus 0/1/2/3 | position, mål+assist 0-3, nolla) från matcher med 60+ minuter (enkelomgångar).
    Krymps mot positionens fördelning för samma antal mål+assist (prior = antal låtsasmatcher)."""
    cnt = {}
    for S in season_list:
        for gw in S.gws:
            c = S.team_fx_count(gw)
            for el, s in S.stats[gw].items():
                mt = S.meta[el]
                if s["minutes"] < 60 or c.get(mt["team"].get(gw)) != 1:
                    continue
                r = min(3, int(s["goals_scored"] + s["assists"]))
                key = (mt["pos"], r, 1 if s["clean_sheets"] > 0 else 0)
                b = min(3, int(s["bonus"]))
                cnt.setdefault(key, [0.0] * 4)[b] += 1
    tab = {}
    for pos in (1, 2, 3, 4):
        tab[pos] = {}
        for r in range(4):
            both = [sum(cnt.get((pos, r, c), [0] * 4)[b] for c in (0, 1)) for b in range(4)]
            nb = sum(both)
            base = [x / nb for x in both] if nb else [1.0, 0.0, 0.0, 0.0]
            for c in (0, 1):
                q = cnt.get((pos, r, c), [0.0] * 4)
                n = sum(q)
                tab[pos][f"{r},{c}"] = [round((q[b] + prior * base[b]) / (n + prior), 5) for b in range(4)]
            for c in (0, 1):                       # avrundning: summan exakt 1
                q = tab[pos][f"{r},{c}"]
                q[0] = round(1 - sum(q[1:]), 5)
    return tab


def tail_eval(S_list):
    rs = [r for S in S_list for r in collect(S, dist=True)[0]]
    return (brier([(r["p10plus"], 1.0 if r["act"] >= 10 else 0.0) for r in rs]),
            sum(r["p10plus"] for r in rs) / len(rs), sum(r["act"] >= 10 for r in rs) / len(rs),
            sum(r["act"] < r["p10"] for r in rs) / len(rs), sum(r["act"] > r["p90"] for r in rs) / len(rs))


def bonus_search(seasons):
    """Bonus som hänger ihop med mål, assist och nolla: tabell från träningssäsongerna, prövas på valideringen."""
    train = [seasons[s] for s in TRAIN if s in seasons]
    valid = seasons.get(VALID)
    if not train or not valid:
        return None
    cur = m.BONUS_COND
    tab = bonus_table(train)
    m.BONUS_COND = None
    v0 = tail_eval([valid])
    m.BONUS_COND = tab
    v1 = tail_eval([valid])
    m.BONUS_COND = cur
    gain = (v0[0] - v1[0]) / v0[0]
    lab = ("Brier 10+", "prognos 10+", "utfall 10+", "under P10", "över P90")
    print("  oberoende bonus: " + ", ".join(f"{a} {b:.4f}" for a, b in zip(lab, v0)))
    print("  kopplad bonus:   " + ", ".join(f"{a} {b:.4f}" for a, b in zip(lab, v1)))
    res = {"utan": [round(x, 5) for x in v0], "med": [round(x, 5) for x in v1], "vinst": round(gain, 4),
           "byt": gain >= MIN_GAIN, "tabell_trana": tab}
    print(f"  validering {VALID}: Brier 10+ {v0[0]:.5f} -> {v1[0]:.5f} ({gain * 100:+.2f} %)  {'BYT' if res['byt'] else 'behåll'}")
    return res


def tail_search(seasons, grid=(0.0, 8.0, 4.0, 3.0, 2.0, 1.5)):
    """MATCH_K (spridningen i taket): välj på träningssäsongerna efter Brier för 10+, pröva på valideringssäsongen.
    Påverkar inte xP, bara fördelningen (P10, P90, chans till 10+)."""
    train = [seasons[s] for s in TRAIN if s in seasons]
    valid = seasons.get(VALID)
    if not train or not valid:
        return None
    cur = m.MATCH_K

    def score(S_list, v):
        m.MATCH_K = v
        rs = [r for S in S_list for r in collect(S, dist=True)[0]]
        m.MATCH_K = cur
        return (brier([(r["p10plus"], 1.0 if r["act"] >= 10 else 0.0) for r in rs]),
                sum(r["p10plus"] for r in rs) / len(rs), sum(r["act"] >= 10 for r in rs) / len(rs))
    tr = {v: score(train, v) for v in grid}
    best = min(tr, key=lambda v: tr[v][0])
    vc, vn = score([valid], cur), score([valid], best)
    gain = (vc[0] - vn[0]) / vc[0]
    res = {"nu": cur, "bast_trana": best, "trana": {str(k): [round(x, 5) for x in v] for k, v in tr.items()},
           "valid_nu": [round(x, 5) for x in vc], "valid_ny": [round(x, 5) for x in vn], "vinst": round(gain, 4),
           "byt": best != cur and gain >= MIN_GAIN}
    for v, (b, pr, ut) in tr.items():
        print(f"  MATCH_K {v:>4}: Brier 10+ {b:.5f}  prognos 10+ {pr * 100:.2f} %  utfall {ut * 100:.2f} %")
    print(f"  validering {VALID}: {vc[0]:.5f} -> {vn[0]:.5f} ({gain * 100:+.2f} %)  {'BYT' if res['byt'] else 'behåll'}")
    return res


def fdr_search(seasons, slopes=(0.06, 0.12, 0.2, 0.25, 0.3)):
    """SquadPilots iakttagelse (README): FPL:s egen svårighet slog deras lagstyrka när hela säsonger spelades om.
    Prövas här: egen lagstyrka mot FPL:s svårighet (med lutning vald på träningssäsongerna). xP-felet (MSE) och
    kaptensvalet jämförs. OBS: vaastavs svårighet är värdet i slutet av säsongen (FPL ändrar den ibland under säsongen)."""
    train = [seasons[s] for s in TRAIN if s in seasons]
    valid = seasons.get(VALID)
    if not train or not valid or not valid.fdr:
        return None
    cur_src, cur_slope = m.TEAM_SOURCE, m.FDR_SLOPE

    def run(S_list, src, slope):
        m.TEAM_SOURCE, m.FDR_SLOPE = src, slope
        out = [collect(S) for S in S_list]
        m.TEAM_SOURCE, m.FDR_SLOPE = cur_src, cur_slope
        rows = [r for o in out for r in o[0]]
        caps = summarize(rows, {g: rs for o in out for g, rs in o[1].items()})["kapten"]["egen"] if len(S_list) == 1 else None
        return mse(rows), spearman([r["xp"] for r in rows], [r["act"] for r in rows]), caps
    tr = {sl: run(train, "fdr", sl)[0] for sl in slopes}
    best = min(tr, key=tr.get)
    tr_own = run(train, "egen", cur_slope)[0]
    v_own, v_fdr = run([valid], "egen", cur_slope), run([valid], "fdr", best)
    gain = (v_own[0] - v_fdr[0]) / v_own[0]
    res = {"trana_mse_egen": round(tr_own, 4), "trana_mse_fdr": {str(k): round(v, 4) for k, v in tr.items()},
           "bast_lutning": best, "valid_egen": [round(v_own[0], 4), round(v_own[1], 4), v_own[2]],
           "valid_fdr": [round(v_fdr[0], 4), round(v_fdr[1], 4), v_fdr[2]], "vinst": round(gain, 4),
           "byt": gain >= MIN_GAIN and tr[best] < tr_own}
    print(f"  träning: egen {tr_own:.4f}, FPL-svårighet " + ", ".join(f"{k}: {v:.4f}" for k, v in tr.items()))
    print(f"  validering {VALID}: egen MSE {v_own[0]:.4f} ρ {v_own[1]:.3f} kapten {v_own[2]:.2f}  |  "
          f"FPL-svårighet ({best}) MSE {v_fdr[0]:.4f} ρ {v_fdr[1]:.3f} kapten {v_fdr[2]:.2f}  ->  {'BYT' if res['byt'] else 'behåll egen'}")
    return res


def weight_search(seasons):
    """En vikt i taget: välj på träningssäsongerna, pröva på valideringssäsongen."""
    train = [seasons[s] for s in TRAIN if s in seasons]
    valid = seasons.get(VALID)
    res = {}
    if not train or not valid:
        return res
    for name, grid in GRID.items():
        cur = getattr(m, name)
        tr = {}
        for v in grid:
            setattr(m, name, v)
            tr[v] = sum(mse(collect(S)[0]) for S in train) / len(train)
        best = min(tr, key=tr.get)
        setattr(m, name, cur)
        v_cur = mse(collect(valid)[0])
        v_new = v_cur
        if best != cur:
            setattr(m, name, best)
            v_new = mse(collect(valid)[0])
            setattr(m, name, cur)
        gain = (v_cur - v_new) / v_cur
        res[name] = {"nu": cur, "bast_trana": best, "trana_mse": {str(k): round(x, 4) for k, x in tr.items()},
                     "valid_mse_nu": round(v_cur, 4), "valid_mse_ny": round(v_new, 4), "vinst": round(gain, 4),
                     "byt": best != cur and gain >= MIN_GAIN}
        print(f"  {name:15} nu {cur}  bäst på träning {best}  validering {v_cur:.4f} -> {v_new:.4f}"
              f"  ({gain * 100:+.2f} %)  {'BYT' if res[name]['byt'] else 'behåll'}")
    return res

# ======================================================================= BPS 2026-27


def live_stats_current():
    """Pågående säsong från FPL:s event/{gw}/live (alla avslutade omgångar). None om det inte går."""
    try:
        boot = m.fetch("bootstrap-static/", max_age=3600)
        gws = sorted(e["id"] for e in boot.get("events", []) if e.get("finished"))
        out = {}
        for gw in gws:
            d = m.fetch(f"event/{gw}/live/", permanent=True)
            out[gw] = {e["id"]: e["stats"] for e in d.get("elements", [])}
        return out
    except Exception as e:
        print(f"  ! kunde inte hämta FPL:s matchdata ({e})")
        return None


def bps_current(stats):
    """BPS ändrades 2026-27: tabellen BPS/90 -> bonus/90 anpassas på GW1-10 och prövas på GW11+.
    Jämförs med tabellen i kalibrering.json (anpassad på äldre säsonger). stats = {omgång: {spelare: fält}}."""
    cases = []
    gws = sorted(stats)
    els = {el for st in stats.values() for el in st}
    for el in els:
        cb = cbo = cm = 0.0
        for gw in gws:
            s = stats[gw].get(el)
            if not s:
                continue
            mins, bps, bon = m.f(s.get("minutes")), m.f(s.get("bps")), m.f(s.get("bonus"))
            if cm >= K.BPS_MIN_PRIOR and mins > 0:
                cases.append((gw, (90 * cb / cm, 90 * cbo / cm, bon, mins)))
            cb += bps
            cbo += bon
            cm += mins
    tr = [c for gw, c in cases if gw <= 10]
    va = [c for gw, c in cases if gw > 10]
    if len(tr) < 500 or len(va) < 200:
        return None
    try:
        with open(K.OUT, encoding="utf-8") as fh:
            old = json.load(fh).get("bps_bonus")
    except Exception:
        old = None
    new = K.bps_table(tr)
    out = {"fall_trana": len(tr), "fall_valid": len(va), "omgangar": f"GW{gws[0]}-{gws[-1]}", "ny_tabell_gw1_10": new, "fel": {}}
    for w in (0.0, 0.4, 0.6, 0.8, 1.0):
        out["fel"][str(w)] = {"gammal": round(K.bps_loss(va, old, w), 5) if old else None,
                              "ny": round(K.bps_loss(va, new, w), 5)}
    out["hela_sasongen"] = K.bps_table(tr + va)
    return out

# ======================================================================= sanna prognoser


FC_REC = os.path.join(ROOT, "data", "raw", "fplcat_record")


def fplcat_record(gw=None):
    """FPL Cats prediction record (/record): deras prognos som den frystes före deadline, FPL:s ep_next vid samma tid
    och utfallet. Utan gw: listan med betygsatta omgångar. En betygsatt omgång ändras inte, så den sparas för gott.
    Kräver nyckel (FPLCAT_API_KEY). Returnerar {spelare: rad} eller None."""
    key = m.fplcat_key()
    if not key:
        return None
    os.makedirs(FC_REC, exist_ok=True)
    fp = os.path.join(FC_REC, f"gw{gw}.json" if gw else "lista.json")
    if gw and os.path.exists(fp):
        with open(fp, encoding="utf-8") as fh:
            return {int(k): v for k, v in json.load(fh).items()}
    url = "https://fplcat.com/api/v1/partner/record" + (f"?gw={gw}" if gw else "")
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {key}", "User-Agent": m.UA})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            d = json.loads(r.read().decode("utf-8"))
    except Exception as e:  # noqa: BLE001
        if not (isinstance(e, urllib.error.HTTPError) and e.code == 404):
            print(f"  ! FPL Cat record{f' GW{gw}' if gw else ''}: {e}")
        return None
    if not gw:
        return {g["gameweek"]: g for g in d.get("gameweeks", [])}
    rows = {int(p["id"]): {k: p.get(k) for k in ("xp", "fpl_ep_next", "minutes", "points", "expected_minutes", "p_haul")}
            for p in d.get("players", []) if p.get("id") is not None}
    with open(fp, "w", encoding="utf-8") as fh:
        json.dump(rows, fh)
    time.sleep(1)
    return rows


def fplcat_track():
    """FPL Cat mot FPL:s ep_next, omgång för omgång, alla spelare med utfall (även 0 minuter)."""
    lst = fplcat_record()
    if not lst:
        return None
    out = []
    for gw in sorted(lst):
        rec = fplcat_record(gw) or {}
        rows = [r for r in rec.values() if r.get("points") is not None and r.get("xp") is not None
                and r.get("fpl_ep_next") is not None]
        if not rows:
            continue
        fc = [{"xp": r["xp"], "act": r["points"]} for r in rows]
        ep = [{"xp": r["fpl_ep_next"], "act": r["points"]} for r in rows]
        out.append({"gw": gw, "n": len(rows), "fpl_cat": dict(metrics(fc), mse=mse(fc)), "fpl_ep_next": dict(metrics(ep), mse=mse(ep))})
    return out


def saved_forecasts():
    """Sparade prognoser (före deadline) mot utfallet i event/{gw}/live."""
    res = []
    if not os.path.isdir(PROG):
        return res
    try:
        boot = m.fetch("bootstrap-static/", max_age=3600)
        finished = {e["id"] for e in boot.get("events", []) if e.get("finished")}
    except Exception as e:
        print(f"  ! kunde inte läsa omgångarnas status ({e})")
        finished = set()
    for name in sorted(os.listdir(PROG)):
        mm = re.match(r"xp_gw(\d+)\.json$", name)
        if not mm:
            continue
        gw = int(mm.group(1))
        if gw not in finished:
            continue
        try:
            d = m.fetch(f"event/{gw}/live/")
        except Exception as e:
            print(f"  ! kunde inte hämta utfallet för GW{gw} ({e})")
            continue
        live = {e["id"]: e["stats"] for e in d.get("elements", [])}
        with open(os.path.join(PROG, name)) as fh:
            h = json.load(fh)
        played = [i for i, s in live.items() if m.f(s.get("minutes")) >= 1]
        if len(played) < 100:
            continue
        row = {"gw": gw, "version": h.get("version"), "taken_at": h.get("taken_at"), "n": len(played), "kallor": {}}
        fc_rec = fplcat_record(gw)
        if fc_rec and not h.get("fplcat"):   # äldre filer: FPL Cats egen prognos före deadline, ur deras record
            h["fplcat"] = {str(i): r["xp"] for i, r in fc_rec.items() if r.get("xp") is not None}
        for k, lab in (("ours", "egen"), ("fpl_ep", "fpl_ep_next"), ("blend", "blandning"), ("squadpilot", "squadpilot"),
                       ("fplcat", "fpl_cat")):
            pr = {int(i): v for i, v in (h.get(k) or {}).items()}
            if not pr:
                row["kallor"][lab] = None
                continue
            rs = [{"xp": pr.get(i, 0.0), "act": m.f(live[i].get("total_points"))} for i in played]
            row["kallor"][lab] = metrics(rs)
        # sparas från 3.4: startchans, 0 minuter, minuter, golv/tak och 10+ (alla spelare med prognos)
        ps, p0, em, unc = (h.get(k) or {} for k in ("pstart", "p0", "em", "unc"))
        if ps:
            ids = [int(i) for i in ps if int(i) in live]
            st = lambda i: m.f(live[i].get("starts")) > 0
            row["brier_start"] = brier([(ps[str(i)], 1.0 if st(i) else 0.0) for i in ids])
            row["brier_0min"] = brier([(p0.get(str(i), 1.0), 1.0 if m.f(live[i].get("minutes")) == 0 else 0.0) for i in ids])
            row["minuter_mae"] = sum(abs(em.get(str(i), 0.0) - m.f(live[i].get("minutes"))) for i in ids) / len(ids)
        if unc:
            ids = [int(i) for i in unc if int(i) in live]
            act = {i: m.f(live[i].get("total_points")) for i in ids}
            row["under_p10"] = sum(act[i] < unc[str(i)][0] for i in ids) / len(ids)
            row["over_p90"] = sum(act[i] > unc[str(i)][2] for i in ids) / len(ids)
            row["brier_10plus"] = brier([(unc[str(i)][3], 1.0 if act[i] >= 10 else 0.0) for i in ids])
        res.append(row)
    return res

# ======================================================================= rapport


def fmt(x, d=2):
    return "–" if x is None else f"{x:.{d}f}"


def write_md(R):
    L = ["# Backtest av xP-modellen", "",
         f"Körd {R['created']} med planeraren {R['version']} (`python3 tools/backtest.py`). Rådata: `data/processed/backtest.json`.", "",
         "## 1. Sanna prognoser (sparade före deadline)", ""]
    if R["sanna"]:
        L += ["Spelare som spelade minst 1 minut. MAE = snittfel i poäng, ρ = rangkorrelation.", "",
              "| Omgång | Version | Spelare | Egen MAE | FPL ep_next MAE | FPL Cat MAE | Blandning MAE | SquadPilot | Egen ρ | FPL ρ | FPL Cat ρ |",
              "|---|---|---|---|---|---|---|---|---|---|---|"]
        for r in R["sanna"]:
            k = r["kallor"]
            g = lambda s, f: fmt((k.get(s) or {}).get(f))
            L.append(f"| GW{r['gw']} | {r['version']} | {r['n']} | {g('egen', 'mae')} | {g('fpl_ep_next', 'mae')} | "
                     f"{g('fpl_cat', 'mae')} | {g('blandning', 'mae')} | {'saknas' if not k.get('squadpilot') else g('squadpilot', 'mae')} | "
                     f"{g('egen', 'rho')} | {g('fpl_ep_next', 'rho')} | {g('fpl_cat', 'rho')} |")
        L += ["", f"Bara {len(R['sanna'])} omgång(ar) med utfall: för lite för att dra slutsatser om vilken källa som är bäst. "
              "Från 3.4 sparas även startchans, chans till 0 minuter, förväntade minuter, P10, P90 och chans till 10+, "
              "så att Brier-poäng och täckning kan mätas på sanna prognoser framöver.", ""]
    else:
        L += ["Inga sparade prognoser med utfall ännu.", ""]
    T = R.get("fplcat_track")
    if T:
        L += ["### FPL Cats egen prediction record (privat jämförelse)", "",
              "Ur FPL Cats `/record`: deras prognos frystes strax före deadline, med FPL:s ep_next från samma tid. Alla spelare "
              "med utfall, även de som fick 0 minuter. Lägre MSE/MAE är bättre.", "",
              "| Omgång | Spelare | FPL Cat MAE | FPL ep_next MAE | FPL Cat MSE | FPL ep_next MSE | FPL Cat ρ | FPL ep_next ρ |",
              "|---|---|---|---|---|---|---|---|"]
        for x in T:
            a, b = x["fpl_cat"], x["fpl_ep_next"]
            L.append(f"| GW{x['gw']} | {x['n']} | {fmt(a['mae'])} | {fmt(b['mae'])} | {fmt(a['mse'])} | {fmt(b['mse'])} | "
                     f"{fmt(a['rho'])} | {fmt(b['rho'])} |")
        L += ["", "Projections: [FPL Cat model](https://fplcat.com)", ""]
    L += ["## 2. Tidigare säsonger (planerarens egen modell, omgång för omgång)", "",
          f"Prognoser från GW{FIRST_TARGET}, för spelare med minuter tidigare i säsongen och nyförvärv (även med 0 minuter), med match i omgången. "
          "Inga skadenyheter fanns historiskt: alla räknas som tillgängliga.", "",
          "| Säsong | Fall | MAE | RMSE | Bias | ρ | MAE form5 | ρ form5 | MAE startade | Minuter MAE |", "|---|---|---|---|---|---|---|---|---|---|"]
    for s, x in R["sasonger"].items():
        a, b, st = x["alla"], x["form5"], x["startade"]
        L.append(f"| {s} | {a['n']} | {fmt(a['mae'])} | {fmt(a['rmse'])} | {fmt(a['bias'])} | {fmt(a['rho'])} | "
                 f"{fmt(b['mae'])} | {fmt(b['rho'])} | {fmt(st['mae'])} | {fmt(x['minuter']['mae'], 1)} |")
    L += ["", "*form5* = snittpoäng i lagets fem senaste omgångar, en enkel jämförelse.", "",
          "### Start och 0 minuter (Brier, lägre är bättre)", "",
          "| Säsong | Start | Start, samma chans för alla | 0 minuter | 10+ | 10+, samma chans för alla |", "|---|---|---|---|---|---|"]
    for s, x in R["sasonger"].items():
        L.append(f"| {s} | {fmt(x['brier_start'], 3)} | {fmt(x['brier_start_ref'], 3)} | {fmt(x['brier_0min'], 3)} | "
                 f"{fmt(x.get('brier_10plus'), 4)} | {fmt(x.get('brier_10plus_ref'), 4)} |")
    L += ["", "### Golv och tak (P10–P90)", "",
          "Poäng är heltal, så andelen under P10 och över P90 blir under 10 % även när fördelningen stämmer. "
          "Därför jämförs utfallet med andelen modellen själv väntar sig.", "",
          "| Säsong | Under P10 (väntat) | Över P90 (väntat) | Inom | Prognos 10+ | Utfall 10+ |", "|---|---|---|---|---|---|"]
    for s, x in R["sasonger"].items():
        t = x.get("tackning")
        if t:
            L.append(f"| {s} | {t['under_p10'] * 100:.1f} % ({t['vantat_under'] * 100:.1f} %) | "
                     f"{t['over_p90'] * 100:.1f} % ({t['vantat_over'] * 100:.1f} %) | {t['inom'] * 100:.1f} % | "
                     f"{x['andel_10plus']['prognos'] * 100:.2f} % | {x['andel_10plus']['utfall'] * 100:.2f} % |")
    L += ["", "### Per position (MAE / bias / ρ)", "", "| Säsong | MV | FÖR | MIT | ANF |", "|---|---|---|---|---|"]
    for s, x in R["sasonger"].items():
        c = [f"{fmt(v['mae'])} / {fmt(v['bias'])} / {fmt(v['rho'])}" for v in x["per_position"].values()]
        L.append(f"| {s} | " + " | ".join(c) + " |")
    L += ["", "### Per prisklass (MAE / bias / ρ)", "", "| Säsong | " + " | ".join(lab for _, _, lab in PRICE_BANDS) + " |", "|---|---|---|---|---|"]
    for s, x in R["sasonger"].items():
        c = [f"{fmt(v['mae'])} / {fmt(v['bias'])} / {fmt(v['rho'])}" if v else "–" for v in x["per_pris"].values()]
        L.append(f"| {s} | " + " | ".join(c) + " |")
    L += ["", f"### Kaptensval (snittpoäng för kaptenen, utan dubbling, bland de {CAPTAIN_POOL} mest valda)", "",
          "| Säsong | Omgångar | Egen modell | form5 | Mest vald | Bästa i efterhand |", "|---|---|---|---|---|---|"]
    for s, x in R["sasonger"].items():
        k = x["kapten"]
        L.append(f"| {s} | {k['omgangar']} | {fmt(k['egen'])} | {fmt(k['form5'])} | {fmt(k['mest_vald'])} | {fmt(k['bast'])} |")
    if R.get("fore") and R.get("vikter") is not None:
        L += ["", "### Före (inställningarna när körningen startade) och efter godkända ändringar", "",
              "| Säsong | MAE före | MAE efter | ρ före | ρ efter | Brier 10+ före | Brier 10+ efter | 10+ prognos före | 10+ prognos efter | 10+ utfall |",
              "|---|---|---|---|---|---|---|---|---|---|"]
        for s_, x in R["sasonger"].items():
            b = R["fore"][s_]
            L.append(f"| {s_} | {fmt(b['alla']['mae'], 3)} | {fmt(x['alla']['mae'], 3)} | {fmt(b['alla']['rho'], 3)} | "
                     f"{fmt(x['alla']['rho'], 3)} | {fmt(b['brier_10plus'], 5)} | {fmt(x['brier_10plus'], 5)} | "
                     f"{b['andel_10plus']['prognos'] * 100:.2f} % | {x['andel_10plus']['prognos'] * 100:.2f} % | "
                     f"{x['andel_10plus']['utfall'] * 100:.2f} % |")
    if R.get("vikter"):
        L += ["", "## 3. Viktprov", "",
              f"Vald på {' och '.join(TRAIN)}, prövad på {VALID}. Byte bara om felet (MSE) på {VALID} minskar minst {MIN_GAIN * 100:.1f} %.", "",
              "| Vikt | Nu | Bäst på träning | MSE validering nu | MSE validering ny | Vinst | Beslut |", "|---|---|---|---|---|---|---|"]
        for k, v in R["vikter"].items():
            L.append(f"| {k} | {v['nu']} | {v['bast_trana']} | {v['valid_mse_nu']} | {v['valid_mse_ny']} | "
                     f"{v['vinst'] * 100:+.2f} % | {'byt' if v['byt'] else 'behåll'} |")
    fd = R.get("fdr")
    if fd:
        L += ["", "### FPL:s svårighet mot egen lagstyrka", "",
              "SquadPilot skriver i sitt repo att FPL:s egen svårighet (1–5) slog deras egna lagstyrkor när hela säsonger "
              "spelades om. Prövat här på xP-felet. vaastavs svårighet är värdet i slutet av säsongen, vilket ger FPL:s "
              "svårighet en liten fördel.", "",
              "| | MSE träning | MSE " + VALID + " | ρ " + VALID + " | Kapten " + VALID + " |", "|---|---|---|---|---|",
              f"| Egen lagstyrka | {fd['trana_mse_egen']} | {fd['valid_egen'][0]} | {fd['valid_egen'][1]} | {fmt(fd['valid_egen'][2])} |",
              f"| FPL:s svårighet (lutning {fd['bast_lutning']}) | {fd['trana_mse_fdr'][str(fd['bast_lutning'])]} | "
              f"{fd['valid_fdr'][0]} | {fd['valid_fdr'][1]} | {fmt(fd['valid_fdr'][2])} |",
              "", f"Beslut: {'FPL:s svårighet används' if fd['byt'] else 'egen lagstyrka behålls'} "
              f"({fd['vinst'] * 100:+.2f} % på {VALID}; kravet är minst {MIN_GAIN * 100:.1f} % och bättre även på träningen)."]
    bo = R.get("bonus")
    if bo:
        L += ["", "### Bonus kopplad till mål, assist och nolla", "",
              "Tidigare räknades bonus oberoende av mål. Nu kommer bonus oftare när spelaren gör mål eller assist, eller "
              "(för MV och FÖR) håller nollan, enligt en tabell från tidigare säsonger. Snittet är oförändrat, så xP påverkas inte; "
              "bara golv, tak och chans till 10+.", "",
              "| | Brier 10+ | Prognos 10+ | Utfall 10+ | Under P10 | Över P90 |", "|---|---|---|---|---|---|",
              f"| Oberoende bonus ({VALID}) | {bo['utan'][0]:.5f} | {bo['utan'][1] * 100:.2f} % | {bo['utan'][2] * 100:.2f} % | {bo['utan'][3] * 100:.1f} % | {bo['utan'][4] * 100:.1f} % |",
              f"| Kopplad bonus ({VALID}) | {bo['med'][0]:.5f} | {bo['med'][1] * 100:.2f} % | {bo['med'][2] * 100:.2f} % | {bo['med'][3] * 100:.1f} % | {bo['med'][4] * 100:.1f} % |",
              "", f"Beslut: {'används (' + format(bo['vinst'] * 100, '+.2f') + ' %)' if bo['byt'] else 'används inte'}."]
    mk = R.get("match_k")
    if mk:
        L += ["", "### Spridning mellan matcher (MATCH_K)", "",
              "| MATCH_K | Brier 10+ (träning) | Prognos 10+ | Utfall 10+ |", "|---|---|---|---|"]
        for k, v in mk["trana"].items():
            L.append(f"| {k} | {v[0]:.5f} | {v[1] * 100:.2f} % | {v[2] * 100:.2f} % |")
        L += ["", f"Validering {VALID}: {mk['valid_nu'][0]:.5f} → {mk['valid_ny'][0]:.5f} ({mk['vinst'] * 100:+.2f} %). "
              f"Beslut: {'MATCH_K = ' + str(mk['bast_trana']) if mk['byt'] else 'behålls (' + str(mk['nu']) + ')'}."]
    if R.get("inhopp_minuter"):
        L += ["", f"Uppmätta minuter per inhopp ({', '.join(R['sasonger'])}): **{R['inhopp_minuter']:.1f}** "
              f"(planeraren antog {m.SUB_MINUTES:.0f})."]
    b = R.get("bps")
    if b:
        L += ["", "## 4. BPS → bonus 2026-27", "",
              f"BPS ändrades inför 2026-27. Ny tabell anpassad på GW1–10 ({b['fall_trana']} fall), prövad på GW11+ "
              f"({b['fall_valid']} fall), källa {b['omgangar']} från FPL:s matchdata. Kvadratfel per match (lägre är bättre):", "",
              "| Vikt BPS | Gammal tabell (äldre säsonger) | Ny tabell (2026-27) |", "|---|---|---|"]
        for w, v in b["fel"].items():
            L.append(f"| {w} | {fmt(v['gammal'], 5)} | {fmt(v['ny'], 5)} |")
        L.append("")
        L.append(f"Beslut: {R.get('bps_beslut', '')}")
    A = R.get("ablation")
    if A:
        ss = [s for s in A["steg"][0]["sasonger"]]
        L += ["", "## 5. Varje del för sig (4.1)", "",
              "Samma omgångar, spelare (även de som fick 0 minuter) och regler i alla rader. FPL:s läge före varje deadline "
              "kommer från fplcache (senaste kopian före deadline, högst 3 dygn gammal): status, chance_of_playing, "
              f"skadenyheten, lagstyrka och ep_next. MSE, lägre är bättre. Validering: {VALID}.", "",
              "| Steg | " + " | ".join(f"MSE {s}" for s in ss) + f" | ρ {VALID} | 0 min Brier {VALID} | Minuter MAE {VALID} |",
              "|---|" + "---|" * (len(ss) + 3)]
        for r in A["steg"]:
            v = r["sasonger"].get(VALID, {})
            L.append(f"| {r['namn']} | " + " | ".join(fmt(r["sasonger"].get(s, {}).get("mse"), 3) for s in ss) +
                     f" | {fmt(v.get('rho'), 3)} | {fmt(v.get('brier_0min'), 4)} | {fmt(v.get('minuter_mae'), 1)} |")
        if A["fpl_ep_next"]:
            L.append("| FPL:s ep_next ensam (jämförelse) | " + " | ".join(fmt(A["fpl_ep_next"].get(s, {}).get("mse"), 3) for s in ss)
                     + f" | {fmt(A['fpl_ep_next'].get(VALID, {}).get('rho'), 3)} | – | – |")
        L.append("")
    N = R.get("nyforvarv")
    if N:
        ss = list(N["sasonger"])
        L += ["", "## 6. Nyförvärv (4.1.1)", "",
              "Spelare som kom till klubben efter säsongens första omgång (vaastav: ny klubb eller ny i spelet). I 4.1 fick "
              "en spelare med 0 minuter startchans 0, och matcherna innan han kom räknades som missade starter. I 4.1.1 "
              "räknas bara klubbens matcher sedan han kom, med en förhandsbedömning: förra säsongens startandel (krympt "
              "mot positionens och prisklassens nivå) och takt (justerad för lagstyrka), annars halva nivån för "
              "positionen och prisklassen (från £5,0). Samma fall i båda raderna, även nyförvärv med 0 minuter. MSE, lägre är bättre.", "",
              "| Säsong | Fall | MSE 4.1 | MSE 4.1.1 | Nyförvärv | MSE 4.1 | MSE 4.1.1 | Bias 4.1 | Bias 4.1.1 | 0 min Brier 4.1 | 0 min Brier 4.1.1 |",
              "|---|---|---|---|---|---|---|---|---|---|---|"]
        for s in ss:
            a, b = N["sasonger"][s]["4.1"], N["sasonger"][s]["4.1.1"]
            L.append(f"| {s}{' (validering)' if s == VALID else ''} | {a['n']} | {fmt(a['mse'], 4)} | {fmt(b['mse'], 4)} | "
                     f"{a['ny']['n']} | {fmt(a['ny']['mse'], 3)} | {fmt(b['ny']['mse'], 3)} | {fmt(a['ny']['bias'], 3)} | "
                     f"{fmt(b['ny']['bias'], 3)} | {fmt(a['ny']['brier0'], 4)} | {fmt(b['ny']['brier0'], 4)} |")
        L += ["", "Nyförvärv per underlag i nya klubben (alla säsonger ihop):", "",
              "| Grupp | Fall | MSE 4.1 | MSE 4.1.1 | Bias 4.1 | Bias 4.1.1 |", "|---|---|---|---|---|---|"]
        for g, v in N["grupper"].items():
            L.append(f"| {g} | {v['4.1']['n']} | {fmt(v['4.1']['mse'], 3)} | {fmt(v['4.1.1']['mse'], 3)} | "
                     f"{fmt(v['4.1']['bias'], 3)} | {fmt(v['4.1.1']['bias'], 3)} |")
        v = N["sasonger"].get(VALID)
        if v:
            d = v["4.1.1"]["mse"] / v["4.1"]["mse"] - 1
            L += ["", f"Valideringsfelet {VALID} ändras {d * 100:+.2f} %. Regeln för 4.1.1: nyförvärvslogiken används bara om "
                  f"valideringsfelet inte blir sämre. **{'Används' if N['anvands'] else 'Används inte'}.** Parametrarna "
                  "(NEW_K 3, NEW_LOW 0,5, NEW_SHRINK 10, NEW_TEAM_EXP 0,5) är antaganden; NEW_LOW_COST (£5,0) valdes på "
                  "träningssäsongerna. Lagjusteringen (0, 0,5 eller 1) gav under 0,01 % skillnad."]
        L.append("")
    L += ["", "## Vad som inte fanns historiskt", "",
          "- Utan fplcache-kopior: skadenyheter, status, chance_of_playing, ep_next och FPL:s lagstyrka (då räknas alla som "
          "tillgängliga). Med kopiorna (del 3 och del 2 från 4.1) finns de, som de såg ut före deadline.",
          "- FPL-Core-Insights (straffordning), Understat och cup- och Europamatcher. Förra säsongen per spelare finns bara för nyförvärv (del 6), som live.",
          "- Poängreglerna är dagens, men defensiva bidrag räknas bara från 2025-26 (då de infördes).",
          "- 2026-27 pågår. BPS ändrades, så bonus i den säsongen jämförs mot en tabell från äldre säsonger.", ""]
    with open(OUT_MD, "w", encoding="utf-8") as fh:
        fh.write("\n".join(L))


ABLATION = (("4.0: inga nyheter, ingen lagnormering", set(), False),
            ("+ nyheter före deadline", {"nyheter"}, False),
            ("+ FPL:s lagstyrka", {"nyheter", "lagstyrka"}, False),
            ("+ lagnormerad startchans (FPL Forecast)", {"nyheter", "lagstyrka"}, True),
            ("+ ep_next (EP_BLEND), som live", {"nyheter", "lagstyrka", "ep"}, True))


def ablation(seasons):
    """Varje del för sig, med samma omgångar, spelare och regler. Kräver fplcache-kopior (tools/fplcache.py)."""
    global NEWS, TEAM_NORM
    old = (NEWS, TEAM_NORM)
    out = {"steg": [], "fpl_ep_next": {}}
    try:
        for label, news, tn in ABLATION:
            NEWS, TEAM_NORM = set(news), tn
            row = {"namn": label, "sasonger": {}}
            for s, S in seasons.items():
                if news and not S.news:
                    continue
                rows, _ = collect(S)
                one = [r for r in rows if r["n"] == 1]
                row["sasonger"][s] = dict(metrics(rows), mse=mse(rows),
                                          brier_start=brier([(r["ps"], 1.0 if r["starts"] > 0 else 0.0) for r in one]),
                                          brier_0min=brier([(r["p0"], 1.0 if r["mins"] == 0 else 0.0) for r in one]),
                                          minuter_mae=sum(abs(r["em"] - r["mins"]) for r in rows) / len(rows))
                if label.startswith("+ nyheter"):
                    fr = [dict(r, xp=r["fpl"]) for r in rows if r.get("fpl") is not None]
                    if fr:
                        out["fpl_ep_next"][s] = dict(metrics(fr), mse=mse(fr))
                print(f"  {label[:40]:40s} {s}: MSE {row['sasonger'][s]['mse']:.4f}  ρ {row['sasonger'][s]['rho']:.3f}"
                      f"  0 min {row['sasonger'][s]['brier_0min']:.4f}")
            out["steg"].append(row)
    finally:
        NEWS, TEAM_NORM = old
    return out


def newcomer_test(seasons):
    """4.1 mot 4.1.1 för nyförvärv: samma fall (även nyförvärv med 0 minuter), med och utan m.NEW_PLAYERS."""
    old = m.NEW_PLAYERS
    out = {"sasonger": {}, "grupper": {}}
    def part(rows):
        one = [r for r in rows if r["n"] == 1]
        return {"n": len(rows), "mse": mse(rows) if rows else None, "bias": metrics(rows)["bias"] if rows else None,
                "brier0": brier([(r["p0"], 1.0 if r["mins"] == 0 else 0.0) for r in one])}
    def grp(r):
        if r["new_min"] == 0:
            return "0 min i nya klubben"
        return "1–449 min i nya klubben" if r["new_min"] < m.HIST_MIN else "450+ min i nya klubben"
    try:
        for s, S in seasons.items():
            if s == CURRENT:
                continue
            out["sasonger"][s] = {}
            for label, flag in (("4.1", False), ("4.1.1", True)):
                m.NEW_PLAYERS = flag
                rows, _ = collect(S)
                ny = [r for r in rows if r["new"]]
                out["sasonger"][s][label] = dict(part(rows), ny=part(ny))
                for r in ny:
                    out["grupper"].setdefault(grp(r), {}).setdefault(label, []).append(r)
                print(f"  {label:6s} {s}: MSE {mse(rows):.4f} | nyförvärv {len(ny)} fall, MSE {mse(ny):.3f}")
    finally:
        m.NEW_PLAYERS = old
    order = ("0 min i nya klubben", "1–449 min i nya klubben", "450+ min i nya klubben")
    out["grupper"] = {g: {k: part(v) for k, v in out["grupper"][g].items()} for g in order if g in out["grupper"]}
    v = out["sasonger"].get(VALID)
    out["anvands"] = bool(v and v["4.1.1"]["mse"] <= v["4.1"]["mse"])
    return out


def season_summaries(seasons, label):
    out = {}
    for s, S in seasons.items():
        rows, by_gw = collect(S, dist=True)
        out[s] = x = summarize(rows, by_gw, dist=True)
        a, t = x["alla"], x["tackning"]
        print(f"  {label} {s}: {a['n']} fall  MAE {a['mae']:.3f}  RMSE {a['rmse']:.3f}  bias {a['bias']:+.3f}  ρ {a['rho']:.3f}"
              f"  | form5 MAE {x['form5']['mae']:.3f}  | Brier start {x['brier_start']:.3f}  0 min {x['brier_0min']:.3f}"
              f"  | 10+ {x['andel_10plus']['prognos'] * 100:.2f}/{x['andel_10plus']['utfall'] * 100:.2f} %"
              f"  | under P10 {t['under_p10'] * 100:.1f} (väntat {t['vantat_under'] * 100:.1f}) %"
              f"  över P90 {t['over_p90'] * 100:.1f} (väntat {t['vantat_over'] * 100:.1f}) %")
    return out


def main():
    quick = "--snabb" in sys.argv
    t0 = time.time()
    m.load_calibration()
    done, current = K.seasons_to_use()
    seasons = {}
    for s in done + [current]:
        text = K.fetch(s, current=(s == current))
        if text:
            seasons[s] = _SEASONS[s] = Season(s, text)
            print(f"{s}: {len(seasons[s].meta)} spelare, GW{seasons[s].gws[0]}-{seasons[s].gws[-1]}")
    R = {"created": datetime.now(timezone.utc).strftime("%Y-%m-%d"), "version": m.VERSION,
         "train": TRAIN, "valid": VALID, "sasonger": {}}
    print("Sanna prognoser ...")
    R["sanna"] = saved_forecasts()
    R["fplcat_track"] = fplcat_track()
    if R["fplcat_track"]:
        t = R["fplcat_track"]
        fm = sum(x["fpl_cat"]["mse"] * x["n"] for x in t) / sum(x["n"] for x in t)
        em = sum(x["fpl_ep_next"]["mse"] * x["n"] for x in t) / sum(x["n"] for x in t)
        print(f"  FPL Cat record GW{t[0]['gw']}-{t[-1]['gw']}: MSE FPL Cat {fm:.3f}, FPL ep_next {em:.3f}")
    for r in R["sanna"]:
        k = r["kallor"]
        print(f"  GW{r['gw']}: egen MAE {fmt((k['egen'] or {}).get('mae'))}, FPL ep_next {fmt((k['fpl_ep_next'] or {}).get('mae'))}")
    if any(S.news for S in seasons.values()):
        print("Varje del för sig (fplcache: FPL före deadline) ...")
        R["ablation"] = ablation(seasons)
    else:
        print("  ! inga fplcache-kopior: kör python3 tools/fplcache.py för nyheter före deadline (annars som 4.0)")
    print("Nyförvärv: 4.1 mot 4.1.1 ...")
    R["nyforvarv"] = newcomer_test(seasons)
    if not R["nyforvarv"]["anvands"]:
        m.NEW_PLAYERS = False
        print("  ! nyförvärvslogiken gör valideringsfelet sämre: används inte (NEW_PLAYERS = False)")
    print("Backtest med nuvarande inställningar ...")
    before = season_summaries(seasons, "före")
    R["fore"] = {s: {"alla": x["alla"], "tackning": x["tackning"], "andel_10plus": x["andel_10plus"],
                     "brier_10plus": x["brier_10plus"], "minuter": x["minuter"]} for s, x in before.items()}
    R["inhopp_minuter"] = sub_minutes([seasons[s] for s in seasons if s != current])
    try:                       # tidigare godkända värden ligger kvar (de är redan inlästa som nuvarande värden)
        with open(K.OUT, encoding="utf-8") as fh:
            accepted = dict(((json.load(fh).get("backtest") or {}).get("params")) or {})
    except Exception:
        accepted = {}
    if not quick:
        print("Viktprov (xP) ...")
        R["vikter"] = weight_search(seasons)
        for k, v in R["vikter"].items():
            if v["byt"]:
                setattr(m, k, v["bast_trana"])
                accepted[k] = v["bast_trana"]
        print("FPL:s svårighet mot egen lagstyrka (SquadPilots iakttagelse) ...")
        R["fdr"] = fdr_search(seasons)
        if R["fdr"] and R["fdr"]["byt"]:
            m.TEAM_SOURCE, m.FDR_SLOPE = "fdr", R["fdr"]["bast_lutning"]
            accepted.update({"TEAM_SOURCE": "fdr", "FDR_SLOPE": m.FDR_SLOPE})
        print("Bonus kopplad till mål, assist och nolla ...")
        R["bonus"] = bonus_search(seasons)
        if R["bonus"] and R["bonus"]["byt"]:
            m.BONUS_COND = bonus_table([seasons[s] for s in done if s in seasons])   # anpassad på alla avslutade
            R["bonus"]["tabell"] = m.BONUS_COND
        print("Spridning mellan matcher (MATCH_K) ...")
        R["match_k"] = tail_search(seasons)
        if R["match_k"] and R["match_k"]["byt"]:
            m.MATCH_K = R["match_k"]["bast_trana"]
            accepted["MATCH_K"] = m.MATCH_K
        print("Backtest efter godkända ändringar ...")
        R["sasonger"] = season_summaries(seasons, "efter")
    else:
        R["sasonger"] = before
    live = live_stats_current()
    src = live if live else (seasons[current].stats if current in seasons else None)
    if src:
        print(f"BPS {current} ({'FPL:s matchdata' if live else 'vaastav'}, GW{min(src)}-{max(src)}) ...")
        R["bps"] = bps_current(src)
        if R["bps"]:
            v = R["bps"]["fel"][str(m.W_BPS)]
            R["bps_byt"] = v["gammal"] is not None and v["ny"] < v["gammal"] * (1 - MIN_GAIN)
            R["bps_beslut"] = ("ny tabell (anpassad på hela 2026-27) används" if R["bps_byt"]
                               else "gammal tabell behålls (den nya var inte bättre på GW11+)")
            print(f"  vikt {m.W_BPS}: gammal {v['gammal']}  ny {v['ny']}  -> {R['bps_beslut']}")
        else:
            R["bps_beslut"] = "för lite data i 2026-27 (minst 500 fall för GW1-10 och 200 för GW11+)"
            print("  " + R["bps_beslut"])
    if not quick:
        bt = {"created": R["created"], "params": accepted,
              "bonus_cond": m.BONUS_COND if R.get("bonus", {}) and R["bonus"]["byt"] else None,
              "bps_bonus": R["bps"]["hela_sasongen"] if R.get("bps_byt") else None,
              "regel": f"vald på {', '.join(TRAIN)}, prövad på {VALID}, minst {MIN_GAIN * 100:.1f} % bättre"}
        try:
            with open(K.OUT, encoding="utf-8") as fh:
                cal = json.load(fh)
        except Exception:
            cal = {"version": 1}
        cal["backtest"] = {k: v for k, v in bt.items() if v not in (None, {})}
        with open(K.OUT, "w", encoding="utf-8") as fh:
            json.dump(cal, fh, indent=2, ensure_ascii=False)
        R["sparat"] = cal["backtest"]
    os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)
    if quick:      # bara mätning: den fullständiga rapporten (med viktprov) skrivs inte över
        out = OUT_JSON.replace(".json", "_snabb.json")
        with open(out, "w", encoding="utf-8") as fh:
            json.dump(R, fh, indent=1, ensure_ascii=False)
        print(f"\nKlart på {time.time() - t0:.0f} s. {out} (BACKTEST.md oförändrad)")
        return
    with open(OUT_JSON, "w", encoding="utf-8") as fh:
        json.dump(R, fh, indent=1, ensure_ascii=False)
    write_md(R)
    print(f"\nKlart på {time.time() - t0:.0f} s. {OUT_MD}")


if __name__ == "__main__":
    main()
