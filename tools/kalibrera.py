#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Kalibrering av FPL-planerarens konstanter på tidigare säsonger (bara standardbiblioteket).

  python3 tools/kalibrera.py           hämtar data, kalibrerar och skriver kalibrering.json
  python3 tools/kalibrera.py --test    kör bara läckagetestet

Data: vaastav/Fantasy-Premier-League (MIT-licens), merged_gw.csv per säsong.

Varje prognos för omgång g byggs bara av data från omgångar före g, precis som planeraren gör
inför en deadline. Läckagetestet byter ut all data från omgång g och framåt mot slumptal och
kontrollerar att prognoserna för g blir exakt desamma.

Vad som kalibreras (samma formler som i fpl_planer.py):
  DECAY_PLAYER, OLDER_WEIGHT, PRIOR_MIN  takt för xG+xA per 90 minuter (form, äldre data, krympning mot positionen)
  DECAY_START                            startchans (andel starter senaste omgångarna)
  DECAY_TEAM                             lagens anfall och försvar (xG för och emot)
  SIM_SCALE                              spridningen i ligasimuleringen (varians / medel för en spelares poäng per match)

FPL:s xP-kolumn i datan används inte: den sparas efter omgången (korrelerar 0,66 med samma omgångs poäng
men 0,29 med nästa), så den skulle läcka facit.

Parametrarna väljs på alla säsonger utom den senaste avslutade, och prövas sedan på den.
Ett nytt värde används bara om det minskar felet med minst 0,5 % jämfört med planerarens nuvarande värde.
Till sist anpassas de valda parametrarna på all data och skrivs till kalibrering.json.
"""
import csv, io, json, math, os, random, sys, urllib.request
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OUT = os.path.join(ROOT, "data", "processed", "kalibrering.json")   # beräknat resultat (läses av planeraren)
CACHE = os.path.join(ROOT, "data", "raw", "vaastav")                 # rådata, sparas inte i repot
URL = "https://raw.githubusercontent.com/vaastav/Fantasy-Premier-League/master/data/{season}/gws/merged_gw.csv"


def url_from_config():
    """Adressen kan ändras under urls.vaastav i fpl_installningar.json."""
    try:
        with open(os.path.join(ROOT, "fpl_installningar.json"), encoding="utf-8") as fh:
            v = (json.load(fh).get("urls") or {}).get("vaastav")
        if isinstance(v, str) and v.startswith("https://") and "{season}" in v:
            return v
    except Exception:
        pass
    return URL
UA = "FPL-planeraren-kalibrering"

LIVE_GWS = 10          # samma fönster som planeraren
MIN_GAIN = 0.005       # ett nytt värde måste minska felet på provsäsongen med minst 0,5 %
FIRST_TARGET = 6       # första omgången som prognostiseras (innan dess finns för lite data)
POS = {"GK": 1, "GKP": 1, "DEF": 2, "MID": 3, "FWD": 4}

# planerarens nuvarande värden (jämförelsen görs mot dem)
DEFAULTS = {"DECAY_PLAYER": 0.85, "OLDER_WEIGHT": 0.35, "PRIOR_MIN": 270, "DECAY_START": 0.85,
            "DECAY_TEAM": 0.93, "SIM_SCALE": 2.3}
# tillåtna intervall: planeraren använder bara värden inom dessa
BOUNDS = {"DECAY_PLAYER": (0.6, 1.0), "OLDER_WEIGHT": (0.0, 1.0), "PRIOR_MIN": (60, 1200), "DECAY_START": (0.5, 1.0),
          "DECAY_TEAM": (0.7, 1.0), "SIM_SCALE": (1.2, 4.0)}

GRID_DECAY = [0.60, 0.65, 0.70, 0.75, 0.80, 0.85, 0.90, 0.95, 1.00]
GRID_OLDER = [0.0, 0.1, 0.2, 0.35, 0.5, 0.75, 1.0]
GRID_PRIOR = [90, 180, 270, 360, 450, 600, 900]
GRID_TEAM = [0.80, 0.84, 0.87, 0.90, 0.93, 0.95, 0.97, 0.99, 1.00]


def f(x, d=0.0):
    try:
        v = float(x)
        return v if v == v else d
    except (TypeError, ValueError):
        return d


def clamp(x, lo, hi):
    return lo if x < lo else hi if x > hi else x

# ======================================================================= data


def seasons_to_use(now=None):
    """De tre senaste avslutade säsongerna plus den pågående (FPL-säsongen startar i augusti)."""
    now = now or datetime.now(timezone.utc)
    start = now.year if now.month >= 8 else now.year - 1
    done = [f"{y}-{str(y + 1)[2:]}" for y in range(start - 3, start)]
    return done, f"{start}-{str(start + 1)[2:]}"


def fetch(season, current=False):
    """Hämtar merged_gw.csv (sparas; avslutade säsonger hämtas en gång). None om den saknas."""
    os.makedirs(CACHE, exist_ok=True)
    fp = os.path.join(CACHE, f"merged_gw_{season}.csv")
    if os.path.exists(fp) and os.path.getsize(fp) > 0 and not current:
        with open(fp, encoding="utf-8") as fh:
            return fh.read()
    try:
        req = urllib.request.Request(url_from_config().format(season=season), headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=60) as r:
            text = r.read().decode("utf-8")
        with open(fp, "w", encoding="utf-8") as fh:
            fh.write(text)
        return text
    except Exception as e:
        print(f"  ! kunde inte hämta {season} ({e})")
        if os.path.exists(fp):
            with open(fp, encoding="utf-8") as fh:
                return fh.read()
        return None


class Season:
    """En säsong uppdelad per spelare och omgång (dubbelomgångar summeras)."""

    def __init__(self, name, text):
        self.name = name
        rows = list(csv.DictReader(io.StringIO(text)))
        # lagens id: motståndarens id i en match ger namnet på det andra laget
        fx_names = {}
        for r in rows:
            fx_names.setdefault(r["fixture"], {})[r["was_home"] == "True"] = r["team"]
        name_id = {}
        for r in rows:
            other = fx_names.get(r["fixture"], {}).get(r["was_home"] != "True")
            if other:
                name_id[other] = int(f(r["opponent_team"]))
        self.P = {}            # spelare -> omgång -> summor
        self.fixtures = {}     # match -> {"gw", "home", "away", "xg_home", "xg_away"}
        self.team_fx = {}      # (lag, omgång) -> antal matcher
        for r in rows:
            pos = POS.get(r.get("position", ""))
            gw = int(f(r.get("GW") or r.get("round")))
            team = name_id.get(r["team"])
            if not pos or not gw or team is None:
                continue
            el = int(f(r["element"]))
            g = self.P.setdefault(el, {}).setdefault(gw, {"team": team, "pos": pos, "mins": 0.0, "starts": 0.0,
                                                          "xgi": 0.0, "pts": 0.0, "bps": 0.0, "bonus": 0.0})
            mins = f(r["minutes"])
            g["mins"] += mins
            g["starts"] += f(r.get("starts"), 1.0 if mins >= 60 else 0.0)
            g["xgi"] += f(r.get("expected_goals")) + f(r.get("expected_assists"))
            g["pts"] += f(r["total_points"])
            g["bps"] += f(r.get("bps"))
            g["bonus"] += f(r.get("bonus"))
            fx = self.fixtures.setdefault(r["fixture"], {"gw": gw, "home": None, "away": None, "xg_home": 0.0, "xg_away": 0.0})
            side = "home" if r["was_home"] == "True" else "away"
            fx[side] = team
            fx["xg_" + side] += f(r.get("expected_goals"))
        for fx in self.fixtures.values():
            for side in ("home", "away"):
                if fx[side] is not None:
                    k = (fx[side], fx["gw"])
                    self.team_fx[k] = self.team_fx.get(k, 0) + 1
        self.fixtures = {k: v for k, v in self.fixtures.items() if v["home"] is not None and v["away"] is not None}
        self.gws = sorted({gw for p in self.P.values() for gw in p})
        self.last = max(self.gws) if self.gws else 0
        self.compute_prior()

    def compute_prior(self):
        # positionernas takt (xG+xA per 90) före varje omgång - bara tidigare omgångar
        tot = {}
        for p in self.P.values():
            for gw, g in p.items():
                t = tot.setdefault(gw, {}).setdefault(g["pos"], [0.0, 0.0])
                t[0] += g["xgi"]
                t[1] += g["mins"]
        self.prior = {}
        run = {pos: [0.0, 0.0] for pos in (1, 2, 3, 4)}
        for gw in range(1, self.last + 2):
            self.prior[gw] = {pos: (90 * x / m if m > 0 else 0.0) for pos, (x, m) in run.items()}
            for pos, (x, m) in tot.get(gw, {}).items():
                run[pos][0] += x
                run[pos][1] += m

# ======================================================================= särdrag (bara data före omgång g)


def rate_feats(S, g):
    """För varje spelare som är registrerad i omgång g: (spelare, laggar, äldre xgi, äldre min, positionens takt).
    Laggar = [(l, xgi, min)] för de LIVE_GWS omgångarna före g där laget spelade."""
    out = []
    for el, p in S.P.items():
        cur = p.get(g)
        if cur is None:
            continue
        lags, old_x, old_m = [], 0.0, 0.0
        for gw, h in p.items():
            if gw >= g:
                continue
            if gw >= g - LIVE_GWS:
                if S.team_fx.get((h["team"], gw), 0) > 0:
                    lags.append((g - gw, h["xgi"], h["mins"]))
            else:
                old_x += h["xgi"]
                old_m += h["mins"]
        lags.sort()
        out.append((el, tuple(lags), round(old_x, 6), round(old_m, 6), round(S.prior[g][cur["pos"]], 9)))
    return out


def start_feats(S, g):
    """Startchans: (spelare, [(l, starter, lagets matcher)], starter före g, lagets matcher före g)."""
    out = []
    for el, p in S.P.items():
        cur = p.get(g)
        if cur is None or S.team_fx.get((cur["team"], g), 0) == 0:
            continue
        lags, st_all, tm_all, played = [], 0.0, 0, False
        for gw in range(1, g):
            h = p.get(gw)
            team = h["team"] if h else cur["team"]
            tm = S.team_fx.get((team, gw), 0)
            st = h["starts"] if h else 0.0
            st_all += st
            tm_all += tm
            if gw >= g - LIVE_GWS and tm > 0:
                lags.append((g - gw, st, tm))
                played = played or (h is not None and h["mins"] > 0)
        if played:
            out.append((el, tuple(lags), st_all, tm_all))
    return out


def team_feats(S, g):
    """För varje match i omgång g: (match, hemma, borta, lagens tidigare matcher [(l, xg för, xg emot, hemma)])."""
    past = {}
    for fid, fx in S.fixtures.items():
        if fx["gw"] < g:
            past.setdefault(fx["home"], []).append((g - fx["gw"], fx["xg_home"], fx["xg_away"], True))
            past.setdefault(fx["away"], []).append((g - fx["gw"], fx["xg_away"], fx["xg_home"], False))
    out = []
    for fid, fx in sorted(S.fixtures.items()):
        if fx["gw"] == g:
            out.append((fid, fx["home"], fx["away"], tuple(sorted(past.get(fx["home"], []))),
                        tuple(sorted(past.get(fx["away"], [])))))
    return out


def poisoned(S, g, seed=1):
    """Kopia av säsongen där allt från omgång g och framåt är slumptal (för läckagetestet)."""
    import copy
    rng = random.Random(seed)
    T = copy.deepcopy(S)
    for p in T.P.values():
        for gw, h in p.items():
            if gw >= g:
                for k in ("mins", "starts", "xgi", "pts"):
                    h[k] = rng.random() * 90
    for fx in T.fixtures.values():
        if fx["gw"] >= g:
            fx["xg_home"], fx["xg_away"] = rng.random() * 5, rng.random() * 5
    return T


def leakage_test(S):
    """Prognoserna för omgång g får inte ändras när framtida data byts mot slumptal."""
    gws = [g for g in (FIRST_TARGET, (FIRST_TARGET + S.last) // 2, S.last) if FIRST_TARGET <= g <= S.last]
    for g in gws:
        T = poisoned(S, g)
        T.compute_prior()                 # positionstakten räknas om från den förgiftade datan
        for name, fn in (("takt", rate_feats), ("start", start_feats), ("lag", team_feats)):
            if fn(S, g) != fn(T, g):
                raise AssertionError(f"Läckage i {name}-särdragen för {S.name} GW{g}")
        # kontroll av själva testet: data från omgång g ändrar prognosen för g + 1
        if g + 1 <= S.last and rate_feats(S, g + 1) == rate_feats(T, g + 1):
            raise AssertionError("Läckagetestet upptäcker inte ändringar - testet är trasigt")
    return len(gws)

# ======================================================================= mål (det som prognostiseras)


def targets(S):
    """Samlar alla prognosfall för säsongen (särdrag + utfall)."""
    R, ST, TM = [], [], []
    for g in range(FIRST_TARGET, S.last + 1):
        for el, lags, ox, om, pr in rate_feats(S, g):
            y = S.P[el][g]
            if y["mins"] >= 1:
                R.append((lags, ox, om, pr, y["xgi"], y["mins"]))
        for el, lags, sa, ta in start_feats(S, g):
            y = S.P[el][g]
            ST.append((lags, sa, ta, 1.0 if y["starts"] >= 1 else 0.0))
        for fid, h, a, ph, pa in team_feats(S, g):
            fx = S.fixtures[fid]
            TM.append((ph, pa, fx["xg_home"], fx["xg_away"], g))
    return R, ST, TM

# ======================================================================= förlustfunktioner


def rate_loss(R, decay, older, prior_min):
    """Kvadratfel för xG+xA i matchen: planerarens takt × spelade minuter."""
    s = 0.0
    for lags, ox, om, pr, y, mins in R:
        sx = sm = 0.0
        for l, x, m in lags:
            w = decay ** (l - 1)
            sx += w * x
            sm += w * m
        rate = (sx + older * ox + pr * prior_min / 90) / ((sm + older * om + prior_min) / 90)
        s += (rate * mins / 90 - y) ** 2
    return s / max(1, len(R))


def rate_sums(R, decay):
    out = []
    for lags, ox, om, pr, y, mins in R:
        sx = sm = 0.0
        for l, x, m in lags:
            w = decay ** (l - 1)
            sx += w * x
            sm += w * m
        out.append((sx, sm, ox, om, pr, y, mins))
    return out


def rate_loss_pre(pre, older, prior_min):
    s = 0.0
    for sx, sm, ox, om, pr, y, mins in pre:
        rate = (sx + older * ox + pr * prior_min / 90) / ((sm + older * om + prior_min) / 90)
        s += (rate * mins / 90 - y) ** 2
    return s / max(1, len(pre))


def start_loss(ST, decay):
    """Log-förlust för startchansen: 0.75 × senaste omgångarna + 0.25 × säsongen, som i planeraren."""
    s = 0.0
    for lags, sa, ta, y in ST:
        ws = wt = 0.0
        for l, st, tm in lags:
            w = decay ** (l - 1)
            ws += w * st
            wt += w * tm
        season = clamp(sa / ta, 0, 1) if ta else 0.0
        recent = ws / wt if wt > 0 else season
        p = clamp(0.75 * recent + 0.25 * season, 0.02, 0.97)
        s -= y * math.log(p) + (1 - y) * math.log(1 - p)
    return s / max(1, len(ST))


def team_predict(ph, pa, decay, mu, home):
    def rates(past):
        wf = wa = w_ = 0.0
        for l, xf, xa, _ in past:
            w = decay ** (l - 1)
            wf += w * xf
            wa += w * xa
            w_ += w
        n = len(past)
        att = (wf / w_) / mu if w_ > 0 else 1.0
        dfn = (wa / w_) / mu if w_ > 0 else 1.0
        return (n * att + 3.0) / (n + 3.0), (n * dfn + 3.0) / (n + 3.0)    # krymp mot snittet som planeraren
    ah, dh = rates(ph)
    aa, da = rates(pa)
    hm = math.sqrt(home)
    return mu * ah * da * hm, mu * aa * dh / hm


def team_loss(TM, decay):
    """Kvadratfel för lagens xG i matchen. Liga-snitt och hemmafördel räknas bara från tidigare matcher."""
    s = 0.0
    for ph, pa, yh, ya, g in TM:
        allp = [x for x in ph + pa]
        hs = [xf for _, xf, _, h in allp if h]
        aw = [xf for _, xf, _, h in allp if not h]
        mu = (sum(hs) + sum(aw)) / max(1, len(hs) + len(aw)) or 1.3
        home = (sum(hs) / len(hs)) / (sum(aw) / len(aw)) if hs and aw and sum(aw) > 0 else 1.2
        eh, ea = team_predict(ph, pa, decay, mu, clamp(home, 1.0, 1.5))
        s += (eh - yh) ** 2 + (ea - ya) ** 2
    return s / max(1, 2 * len(TM))


def sim_scale(S):
    """Varians / medel för en spelares poäng per match runt hans eget säsongssnitt (enkelomgångar,
    spelare med minst 10 lagmatcher och minst 1 poäng i snitt). Nollor när han inte spelar räknas med,
    precis som i simuleringen där xP redan väger in startchansen."""
    num = den = 0.0
    for p in S.P.values():
        ys = [h["pts"] for gw, h in p.items() if S.team_fx.get((h["team"], gw), 0) == 1]
        if len(ys) < 10:
            continue
        m = sum(ys) / len(ys)
        if m < 1:
            continue
        num += sum((y - m) ** 2 for y in ys) * len(ys) / (len(ys) - 1)
        den += m * len(ys)
    return num / den if den else None


BPS_EDGES = [0, 6, 9, 12, 15, 18, 21, 24, 27, 30, 34, 38, 45]   # klasser för BPS per 90 (tidigare matcher)
BPS_MIN_PRIOR = 270    # minsta antal tidigare minuter för att räkna en spelares BPS-takt


def bps_cases(S):
    """(BPS per 90 före omgången, bonus per 90 före, bonus i omgången, minuter i omgången) - bara tidigare data."""
    out = []
    for el, gws in S.P.items():
        cb = cbo = cm = 0.0
        for gw in sorted(gws):
            g = gws[gw]
            if cm >= BPS_MIN_PRIOR and g["mins"] > 0:
                out.append((90 * cb / cm, 90 * cbo / cm, g["bonus"], g["mins"]))
            cb += g["bps"]
            cbo += g["bonus"]
            cm += g["mins"]
    return out


def bps_table(cases):
    """Förväntad bonus per 90 för varje BPS-klass, tvingad att stiga med BPS (pool-adjacent)."""
    k = len(BPS_EDGES)
    sb, sm, sx = [0.0] * k, [0.0] * k, [0.0] * k
    for x, _, b, m in cases:
        j = max([0] + [i for i, e in enumerate(BPS_EDGES) if x >= e])
        sb[j] += b
        sm[j] += m / 90
        sx[j] += x * m / 90
    blocks = [[sb[j], sm[j], sx[j]] for j in range(k) if sm[j] > 0]
    out = []
    for b in blocks:
        out.append(b)
        while len(out) > 1 and out[-2][0] / out[-2][1] > out[-1][0] / out[-1][1]:
            b2 = out.pop()
            out[-1] = [out[-1][i] + b2[i] for i in range(3)]
    return {"x": [round(b[2] / b[1], 2) for b in out], "y": [round(b[0] / b[1], 4) for b in out]}


def bps_predict(tab, x):
    xs, ys = tab["x"], tab["y"]
    if x <= xs[0]:
        return ys[0] * x / xs[0] if xs[0] > 0 else ys[0]
    for j in range(1, len(xs)):
        if x <= xs[j]:
            t = (x - xs[j - 1]) / (xs[j] - xs[j - 1])
            return ys[j - 1] + t * (ys[j] - ys[j - 1])
    return ys[-1]


def bps_loss(cases, tab, w):
    """Kvadratfel per match: bonus i omgången mot w * BPS-bonus + (1 - w) * egen bonustakt, skalat med minuter."""
    e = n = 0.0
    for x, bo, b, m in cases:
        pred = (w * bps_predict(tab, x) + (1 - w) * bo) * m / 90
        e += (b - pred) ** 2
        n += 1
    return e / n if n else 0.0


def best(grid, fn):
    scores = {v: fn(v) for v in grid}
    return min(scores, key=scores.get), scores

# ======================================================================= körning


def fit(data):
    """Väljer parametrar som ger lägst fel på datan."""
    R = [r for d in data for r in d[0]]
    ST = [r for d in data for r in d[1]]
    TM = [r for d in data for r in d[2]]
    res, best_s = {}, None
    for dcy in GRID_DECAY:
        pre = rate_sums(R, dcy)
        for ow in GRID_OLDER:
            for pm in GRID_PRIOR:
                s = rate_loss_pre(pre, ow, pm)
                if best_s is None or s < best_s:
                    best_s, res["DECAY_PLAYER"], res["OLDER_WEIGHT"], res["PRIOR_MIN"] = s, dcy, ow, pm
    res["DECAY_START"], _ = best(GRID_DECAY, lambda d: start_loss(ST, d))
    res["DECAY_TEAM"], _ = best(GRID_TEAM, lambda d: team_loss(TM, d))
    return res


def losses(data, p):
    R = [r for d in data for r in d[0]]
    ST = [r for d in data for r in d[1]]
    TM = [r for d in data for r in d[2]]
    return {"takt": rate_loss(R, p["DECAY_PLAYER"], p["OLDER_WEIGHT"], p["PRIOR_MIN"]),
            "start": start_loss(ST, p["DECAY_START"]), "lag": team_loss(TM, p["DECAY_TEAM"])}


def main():
    only_test = "--test" in sys.argv
    done, current = seasons_to_use()
    print(f"Säsonger: {', '.join(done)} (avslutade) + {current} (pågående)")
    S = {}
    for s in done + [current]:
        text = fetch(s, current=(s == current))
        if text:
            S[s] = Season(s, text)
            print(f"  {s}: {len(S[s].P)} spelare, {len(S[s].fixtures)} matcher, GW1-{S[s].last}")
    if not [s for s in done if s in S]:
        sys.exit("Ingen avslutad säsong gick att hämta - kalibreringen avbryts.")
    print("Läckagetest ...")
    n = sum(leakage_test(S[s]) for s in S)
    print(f"  OK: {n} omgångar provade, framtida data påverkar inte prognoserna")
    if only_test:
        return
    print("Bygger prognosfall ...")
    T = {s: targets(S[s]) for s in S}
    for s, (R, ST, TM) in T.items():
        print(f"  {s}: {len(R)} spelarmatcher (takt), {len(ST)} (start), {len(TM)} lagmatcher")
    hold = [s for s in done if s in S][-1]
    train = [T[s] for s in S if s != hold]
    print(f"Väljer parametrar på {', '.join(s for s in S if s != hold)} och prövar på {hold} ...")
    cand = fit(train) if train else dict(DEFAULTS)
    lc, ld = losses([T[hold]], cand), losses([T[hold]], DEFAULTS)
    use = {k: lc[k] < ld[k] * (1 - MIN_GAIN) for k in ("takt", "start", "lag")}
    for k in ("takt", "start", "lag"):
        print(f"  {k:5}: nuvarande {ld[k]:.5f}  kalibrerat {lc[k]:.5f}  -> {'byt' if use[k] else 'behåll'}")
    print("Anpassar på all data ...")
    full = fit([T[s] for s in S])
    params = dict(DEFAULTS)
    if use["takt"]:
        params.update({k: full[k] for k in ("DECAY_PLAYER", "OLDER_WEIGHT", "PRIOR_MIN")})
    if use["start"]:
        params["DECAY_START"] = full["DECAY_START"]
    if use["lag"]:
        params["DECAY_TEAM"] = full["DECAY_TEAM"]
    sc = [sim_scale(S[s]) for s in done if s in S]
    sc = [v for v in sc if v]
    if sc:
        params["SIM_SCALE"] = round(sum(sc) / len(sc), 2)
    for k, (lo, hi) in BOUNDS.items():
        params[k] = clamp(params[k], lo, hi)
    print("BPS -> bonus ...")
    bc = {s: bps_cases(S[s]) for s in S}
    tab_train = bps_table([c for s in S if s != hold for c in bc[s]] or bc[hold])
    bps_hold = {str(w): round(bps_loss(bc[hold], tab_train, w), 5) for w in (0.0, 0.4, 0.6, 0.8, 1.0)}
    for w, v in bps_hold.items():
        print(f"  vikt BPS {w}: fel {v}")
    tab = bps_table([c for s in S for c in bc[s]])
    print("  tabell (BPS/90 -> bonus/90):", ", ".join(f"{x}->{y}" for x, y in zip(tab["x"], tab["y"])))
    n_matches = sum(len(S[s].fixtures) for s in S)
    n_player = sum(len(T[s][0]) for s in S)
    out = {"version": 1, "created": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
           "source": "vaastav/Fantasy-Premier-League (MIT)", "seasons": list(S), "holdout": hold,
           "n_matches": n_matches, "n_player_matches": n_player, "params": params, "fitted_all_data": full,
           "holdout_loss": {"current": ld, "calibrated": lc}, "used": use,
           "bps_bonus": tab, "bps_holdout_loss": bps_hold, "sim_scale_per_season": [round(v, 2) for v in sc],
           "leakage_test": f"OK ({n} omgångar)"}
    try:                                   # tools/backtest.py:s resultat ligger kvar
        with open(OUT, encoding="utf-8") as fh:
            prev = json.load(fh)
        if isinstance(prev.get("backtest"), dict):
            out["backtest"] = prev["backtest"]
    except Exception:
        pass
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=2, ensure_ascii=False)
    print("\nParametrar:")
    for k, v in params.items():
        print(f"  {k:13} {DEFAULTS[k]:>6} -> {v}")
    print(f"\nSparat: {OUT}  ({n_matches} matcher, {n_player} spelarmatcher)")


if __name__ == "__main__":
    main()
