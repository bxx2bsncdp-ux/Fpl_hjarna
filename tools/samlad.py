#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Vikter för den samlade prognosen: egen modell + Core-prognos + pl-catalogue (bara standardbiblioteket och git).

  python3 tools/samlad.py          mäter och skriver data/processed/samlad.json

Alla prognoser är sådana de såg ut FÖRE deadline:
  - egen modell: körs om med bara data från omgångarna före (samma som tools/backtest.py, nyheter från fplcache)
  - Core-prognos: predictions/archive/{säsong}/GWnn.csv, används bara om forecast_created_at är före deadline
  - pl-catalogue: den senaste git-versionen av gws/xP1.csv som publicerades före deadline
Vikterna väljs på de första omgångarna och prövas på de senare, som inte får påverka valet.
De öppna prognoserna finns bara för 2026-27, så valideringssäsongen 2025-26 kan inte användas.
"""
import csv, io, json, math, os, re, subprocess, sys
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import backtest as B  # noqa: E402

m = B.m
RAW = os.path.join(B.ROOT, "data", "raw", "prognoshistorik")
OUT = os.path.join(B.ROOT, "data", "processed", "samlad.json")
REPOS = {"core": "https://github.com/cooperoliver-py/FPL-Core-Insights", "plcat": "https://github.com/oladeeayo/pl-catalogue"}
SPLIT = 0.55            # andel av omgångarna (de första) som vikterna väljs på
STEPS = (1, 2, 3, 5)    # omgångar framåt som mäts
MODELS = ("egen", "core", "plcat")


def git(repo, *a):
    return subprocess.run(["git", "-C", os.path.join(RAW, repo), *a], check=True, capture_output=True, text=True, timeout=300).stdout


def update_repos():
    os.makedirs(RAW, exist_ok=True)
    for k, url in REPOS.items():
        if os.path.isdir(os.path.join(RAW, k, ".git")):
            git(k, "fetch", "-q", "--filter=blob:none", "origin", "main")
            git(k, "update-ref", "HEAD", "FETCH_HEAD")
        else:
            depth = ["--depth", "1"] if k == "core" else []
            subprocess.run(["git", "clone", "-q", "--filter=blob:none", "--no-checkout", *depth, url, os.path.join(RAW, k)], check=True, timeout=300)


def when(s):
    d = datetime.fromisoformat(s.replace("Z", "+00:00"))
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def core_forecasts(deadlines):
    """{deadline-omgång: {målomgång: {spelare: xP}}}"""
    out = {}
    for path in git("core", "ls-tree", "-r", "--name-only", "HEAD", "predictions/archive/2026-2027").split():
        mt = re.search(r"GW(\d+)\.csv$", path)
        if not mt or int(mt.group(1)) not in deadlines:
            continue
        g, rows = int(mt.group(1)), list(csv.DictReader(io.StringIO(git("core", "show", "HEAD:" + path))))
        if not rows or not rows[0].get("forecast_created_at") or when(rows[0]["forecast_created_at"]) >= deadlines[g]:
            print(f"  Core GW{g}: tidpunkt saknas eller är efter deadline, används inte")
            continue
        for r in rows:
            for k, v in r.items():
                t = re.match(r"GW(\d+)_predicted_points$", k or "")
                if t and m._num(v) is not None:
                    out.setdefault(g, {}).setdefault(int(t.group(1)), {})[int(r["player_id"])] = m._num(v)
    return out


def plcat_forecasts(deadlines):
    path = "data/2026-27/gws/xP1.csv"
    vers = [(when(x.split()[1]), x.split()[0]) for x in git("plcat", "log", "--format=%h %cI", "--", path).splitlines()]
    out, cache = {}, {}
    for g, dl in deadlines.items():
        old = [v for v in vers if v[0] < dl]
        if not old:
            continue
        sha = max(old)[1]
        if sha not in cache:
            c = cache[sha] = {}
            for r in csv.DictReader(io.StringIO(git("plcat", "show", f"{sha}:{path}"))):
                x = m._num(r.get("xp"))
                if x is not None:
                    d = c.setdefault(int(r["gw"]), {})
                    d[int(r["element"])] = d.get(int(r["element"]), 0.0) + x
        out[g] = {t: v for t, v in cache[sha].items() if t >= g}
    return out


def own_forecast(S, g, t):
    """Egen modell inför omgång g för målomgång t (t >= g). Samma steg som backtest.predict."""
    D = B.build_D(S, g)
    if t != g:
        D.gws = [t]
        D.fix = {x: {t: []} for x in D.teams}
        for fx in S.fx:
            if fx["event"] == t:
                dh, da = S.fdr.get(fx["id"], (3, 3))
                D.fix[fx["team_h"]][t].append((fx["team_a"], True, dh))
                D.fix[fx["team_a"]][t].append((fx["team_h"], False, da))
    with B.contextlib.redirect_stdout(io.StringIO()):
        m.team_ratings(D)
        m.player_features(D)
    av = {i: (m.availability(D, p, t, t - g) if D.snap else 1.0) for i, p in D.players.items()}
    if B.TEAM_NORM:
        for i, v in m.team_starts(D, {i: a for i, a in av.items() if D.fix[D.club[i]][t]}).items():
            D.feat[i]["pstart"] = v
    out = {}
    for i, p in D.players.items():
        fx = D.fix[D.club[i]][t]
        if not fx or (p["minutes"] <= 0 and i not in D.join):
            continue
        xp = av[i] * sum(m.fixture_points(D, i, o, h, df, {}) for o, h, df in fx)
        out[i] = (1 - m.EP_BLEND) * xp + m.EP_BLEND * p["ep_next"] if D.snap and t == g else xp
    return out


def extend_current(S):
    """Lägger till de omgångar som vaastav saknar, från FPL:s egna event/{gw}/live och fixtures. Klubb och pris per omgång
    tas ur kopian före deadline (fplcache), så byten mitt i säsongen hamnar rätt."""
    live = B.live_stats_current() or {}
    fxs = m.fetch("fixtures/", max_age=3600)
    have = {fx["id"] for fx in S.fx}
    for g in sorted(live):
        if g in S.stats or g not in S.news:
            continue
        el = S.news[g]["elements"]
        S.stats[g] = {}
        for i, st in live[g].items():
            e = el.get(str(i))
            if not e or not e.get("element_type"):
                continue
            S.stats[g][i] = {k: m.f(st.get(k)) for k in B.STATS}
            mt = S.meta.setdefault(i, {"pos": e["element_type"], "name": e["web_name"], "team": {}, "value": {}, "sel": {}})
            mt["team"][g], mt["value"][g], mt["sel"][g] = e["team"], e["now_cost"], 0
    for x in fxs:
        S.fdr.setdefault(x["id"], (x["team_h_difficulty"], x["team_a_difficulty"]))
        if x["id"] not in have and x.get("event") in S.stats and x.get("team_h_score") is not None:
            S.fx.append({k: x[k] for k in ("id", "event", "team_h", "team_a", "team_h_score", "team_a_score")})
    S.gws = sorted(S.stats)


def score(rows, w):
    e = [sum(w[k] * r[k] for k in w) - r["act"] for r in rows]
    top = []
    for g in sorted({r["gw"] for r in rows}):        # rangordning bland de 100 med högst snittprognos
        rs = sorted((r for r in rows if r["gw"] == g), key=lambda r: -sum(r[k] for k in MODELS))[:100]
        rho = m.spearman([sum(w[k] * r[k] for k in w) for r in rs], [r["act"] for r in rs])
        if rho is not None:
            top.append(rho)
    return {"mse": round(sum(x * x for x in e) / len(e), 4), "mae": round(sum(map(abs, e)) / len(e), 4),
            "rho100": round(sum(top) / len(top), 4) if top else None, "n": len(e)}


def best_w(rows, keys):
    grid = [x / 20 for x in range(21)]
    if len(keys) == 2:
        cand = [{keys[0]: a, keys[1]: 1 - a} for a in grid]
    else:
        cand = [{keys[0]: a, keys[1]: b, keys[2]: 1 - a - b} for a in grid for b in grid if a + b <= 1.0001]
    return min(cand, key=lambda w: sum((sum(w[k] * r[k] for k in w) - r["act"]) ** 2 for r in rows))


def main():
    m.load_calibration()
    for s in (B.VALID, B.CURRENT):          # förra säsongen behövs för nyförvärven
        B._SEASONS[s] = B.Season(s, B.K.fetch(s, current=(s == B.CURRENT)))
    S = B._SEASONS[B.CURRENT]
    B.FC.fetch_season(B.CURRENT, B.FC.file_list(refresh=True))
    S.news = B.FC.load_season(B.CURRENT)
    extend_current(S)
    print(f"{B.CURRENT}: GW{S.gws[0]}-{S.gws[-1]}")
    if not S.news:
        print("  ! inga nyheter från fplcache")
    dls = {g: datetime.fromisoformat(v["deadline"]) for g, v in S.news.items() if v}
    dls = {g: (d if d.tzinfo else d.replace(tzinfo=timezone.utc)) for g, d in dls.items()}
    update_repos()
    core, pl = core_forecasts(dls), plcat_forecasts(dls)
    gws = [g for g in S.gws if g >= B.FIRST_TARGET]
    res = {}
    for h in STEPS:
        rows = []
        for g in gws:
            t = g + h - 1
            if t not in S.stats or g not in dls:
                continue
            a, b = core.get(g, {}).get(t), pl.get(g, {}).get(t)
            if not a or not b:
                print(f"  steg {h}, GW{t}: saknar prognos (Core {bool(a)}, pl-catalogue {bool(b)})")
                continue
            for i, x in own_forecast(S, g, t).items():
                s = S.stats[t].get(i)
                if s and i in a and i in b:
                    rows.append({"id": i, "gw": t, "egen": x, "core": a[i], "plcat": b[i], "act": s["total_points"]})
        ts = sorted({r["gw"] for r in rows})
        cut = ts[max(0, math.ceil(SPLIT * len(ts)) - 1)]
        tr, va = [r for r in rows if r["gw"] <= cut], [r for r in rows if r["gw"] > cut]
        w3 = best_w(tr, MODELS)
        r = {"omgangar_val": [ts[0], cut], "omgangar_prov": [cut + 1, ts[-1]], "vikter": {k: round(v, 2) for k, v in w3.items()},
             "prov": {**{k: score(va, {k: 1.0}) for k in MODELS}, "samlad": score(va, w3), "lika": score(va, {k: 1 / 3 for k in MODELS})},
             "vikter_alla": {k: round(v, 2) for k, v in best_w(rows, MODELS).items()}, "par": {}}
        for o in ("core", "plcat"):
            w = best_w(tr, ("egen", o))
            r["par"][o] = {"vikter": {k: round(v, 2) for k, v in w.items()}, "prov": score(va, w)}
        # hur säker är vinsten: skillnad i kvadratfel per omgång
        d = []
        for g in sorted({x["gw"] for x in va}):
            rs = [x for x in va if x["gw"] == g]
            d.append(1 - score(rs, w3)["mse"] / score(rs, {"egen": 1.0})["mse"])
        r["vinst_per_omgang"] = [round(x, 4) for x in d]
        r["vinst"] = round(1 - r["prov"]["samlad"]["mse"] / r["prov"]["egen"]["mse"], 4)
        res[str(h)] = r
        print(f"\nSteg {h}: val GW{ts[0]}-{cut}, prov GW{cut + 1}-{ts[-1]}, vikter {r['vikter']} (alla omg. {r['vikter_alla']})")
        for k, v in r["prov"].items():
            print(f"   {k:7} MSE {v['mse']}  MAE {v['mae']}  rang topp 100 {v['rho100']}  n {v['n']}")
        print("   par:", r["par"]["core"], r["par"]["plcat"])
        print(f"   vinst mot egen {100 * r['vinst']:.1f} %, per omgång {r['vinst_per_omgang']}")
    # FPL Cat finns bara för nästa omgång (deras egen prognoshistorik, sparad av tools/backtest.py)
    rows = []
    for g in gws:
        fp = os.path.join(B.FC_REC, f"gw{g}.json")
        a, b = core.get(g, {}).get(g), None
        if a and os.path.exists(fp):
            with open(fp, encoding="utf-8") as fh:
                b = {int(i): m._num(v.get("xp")) for i, v in json.load(fh).items()}
        for i, x in (own_forecast(S, g, g) if a and b else {}).items():
            st = S.stats[g].get(i)
            if st and i in a and b.get(i) is not None:
                rows.append({"id": i, "gw": g, "egen": x, "core": a[i], "plcat": 0.0, "fplcat": b[i], "act": st["total_points"]})
    if rows:
        ts = sorted({r["gw"] for r in rows})
        cut = ts[max(0, math.ceil(SPLIT * len(ts)) - 1)]
        tr, va = [r for r in rows if r["gw"] <= cut], [r for r in rows if r["gw"] > cut]
        w3, w2 = best_w(tr, ("egen", "core", "fplcat")), best_w(tr, ("egen", "core"))
        wp = best_w(tr, ("egen", "fplcat"))
        r = {"omgangar_val": [ts[0], cut], "omgangar_prov": [cut + 1, ts[-1]], "vikter": {k: round(v, 2) for k, v in w3.items()},
             "prov": {"egen": score(va, {"egen": 1.0}), "core": score(va, {"core": 1.0}), "fplcat": score(va, {"fplcat": 1.0}),
                      "egen+core": score(va, w2), "samlad": score(va, w3), "egen+fplcat": score(va, wp)},
             "par": {"fplcat": {k: round(v, 2) for k, v in wp.items()}, "core": {k: round(v, 2) for k, v in w2.items()}}}
        res["1_fplcat"] = r
        print(f"\nSteg 1 med FPL Cat: val GW{ts[0]}-{cut}, prov GW{cut + 1}-{ts[-1]}, vikter {r['vikter']}, par {r['par']}")
        for k, v in r["prov"].items():
            print(f"   {k:12} MSE {v['mse']}  MAE {v['mae']}  rang {v['rho100']}  n {v['n']}")
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump({"skapad": datetime.now(timezone.utc).isoformat(timespec="minutes"), "sasong": B.CURRENT, "steg": res}, fh, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
