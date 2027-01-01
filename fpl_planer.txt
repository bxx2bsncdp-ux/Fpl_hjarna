#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
FPL-planeraren - körs i GitHub Actions och visas på GitHub Pages (bara standardbiblioteket, inga installationer)

  python3 fpl_planer.py          frågar om lag-ID, liga, spelstil, bank och fria byten
  python3 fpl_planer.py snabb    kör direkt med sparade inställningar

Skriver fpl_rapport.html i samma mapp (i GitHub Actions: site/index.html).

Vad som räknas fram:
  * Förväntade poäng (xP) per spelare och omgång från FPL:s egna poängregler:
    speltid (startchans, minuter, inhopp), mål och assist (xG/xA viktat mot senaste
    matcherna), nollor och insläppta mål (Poisson), räddningar, defensiva bidrag
    (andel matcher över tröskeln), bonus och kort. Motståndet räknas från lagens
    egen xG för och emot, med hemmaplansfördel.
  * Skador och avstängningar med återkomstdatum från FPL:s nyheter.
  * Byten över flera omgångar med riktiga säljpriser, fria byten, minuspoäng och
    max tre per klubb. Chipplan för Wildcard, Free Hit, Bench Boost och Triple Captain.
  * Difs: spelare som få äger, både globalt och i din liga, och "relativa poäng"
    jämfört med motståndarna. Spelstilen Chans väger in det när den väljer byten.
"""
import json, random, os, sys, math, html, re, time, itertools, urllib.request, urllib.error, socket
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor

VERSION = "5.1"
HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG = os.path.join(HERE, "fpl_installningar.json")
DATA_RAW = os.path.join(HERE, "data", "raw")             # rådata från källorna (sparas inte i repot)
DATA_PROC = os.path.join(HERE, "data", "processed")      # beräknade resultat (prognoser, kalibrering)
CACHE = DATA_RAW
REPORT = os.path.join(HERE, "fpl_rapport.html")
SITE = os.path.join(HERE, "site")                       # GitHub Pages: site/index.html + site/img
CI = os.environ.get("CI", "").lower() == "true"         # GitHub Actions: inga frågor, utdata till site/
API = "https://fantasy.premierleague.com/api/"
UA = "Mozilla/5.0 (iPhone; FPL-planeraren)"

POS_NAME = {1: "MV", 2: "FÖR", 3: "MIT", 4: "ANF"}
POS_LONG = {1: "Målvakter", 2: "Försvarare", 3: "Mittfältare", 4: "Anfallare"}
POS_KEY = {1: "GKP", 2: "DEF", 3: "MID", 4: "FWD"}
DC_THRESHOLD = {2: 10, 3: 12, 4: 12}         # defensiva bidrag som krävs för +2
CHIP_NAME = {"wildcard": "Wildcard", "freehit": "Free Hit", "bboost": "Bench Boost", "3xc": "Triple Captain"}
# Spelstil: (namn, max xP över perioden att ge upp per byte för en dif, max xP per omgång för en dif-kapten)
HUVUDLIGA = "ÅsaFPL"   # standard för "huvudliga" i fpl_installningar.json (namnet som det står i FPL)
STYLES = {"0": ("Säker", 0.0, 0.0), "1": ("Balans", 1.0, 0.3), "2": ("Chans", 2.5, 0.8)}

GRUND_MAX_AGE = 3600   # bootstrap-static och fixtures hämtas högst en gång i timmen
LIVE_GWS = 10          # antal spelade omgångar som hämtas i detalj
DECAY_PLAYER = 0.85    # vikt per omgång bakåt för spelarform/speltid. Kalibrerad (tools/kalibrera.py)
DECAY_START = 0.85     # vikt per omgång bakåt för startchansen. Kalibrerad (tools/kalibrera.py)
DECAY_TEAM = 0.93      # vikt per omgång bakåt för lagstyrka. Kalibrerad (tools/kalibrera.py)
OLDER_WEIGHT = 0.35    # vikt för säsongsdata äldre än LIVE_GWS. Kalibrerad (tools/kalibrera.py)
PRIOR_MIN = 270        # minuter "låtsasdata" mot positionssnittet (krymper små urval). Kalibrerad (tools/kalibrera.py)
SQUAD_SHAPE = {1: 2, 2: 5, 3: 5, 4: 3}                # skrivs över från bootstrap-static (element_types.squad_select)
XI_LIM = {1: (1, 1), 2: (3, 5), 3: (2, 5), 4: (1, 3)}  # min/max i elvan, skrivs över (squad_min_play/squad_max_play)
SELL_FEE = 0.5                                        # andel av prisökningen som FPL behåller, skrivs över (transfers_sell_on_fee)
DISCOUNT = 0.92        # framtida omgångar är osäkrare (skador, form, byten). Antagande: backtesten mäter bara nästa omgång
EP_BLEND = 0.15        # andel av FPL:s ep_next nästa omgång: fångar skadenyheter modellen missar. Antagande: kan bara prövas på sparade prognoser (ep_next före deadline finns inte historiskt)
# Modellvikter som backtestas i tools/backtest.py (fas 4). Ändras bara om en separat valideringssäsong blir bättre.
PRIOR_SCALE = 0.75     # positionssnittet för ordinarie (minst 450 min) gånger detta = utgångsläge för okända spelare
START_RECENT_W = 0.5   # startchans: vikt för senaste omgångarna (resten: hela säsongen). Samma som kalibrering.json
# Nyförvärv (4.1.1): spelare som kom till klubben efter säsongsstarten (team_join_date i FPL:s spelardata).
# Startchansen räknas bara på klubbens matcher sedan han kom, med en förhandsbedömning som väger NEW_K matcher.
NEW_PLAYERS = True     # av = som 4.1 (0 minuter i år ger startchans 0)
NEW_K = 3.0            # förhandsbedömningen av startchansen väger som så många lagmatcher. Antagande, prövad i backtest
NEW_SHRINK = 10.0      # förra säsongens startandel krymps mot nivån för positionen och prisklassen. Antagande
NEW_LOW = 0.5          # utan förra säsongen i PL: så stor del av nivån för positionen och prisklassen. Antagande
NEW_LOW_COST = 50      # NEW_LOW gäller från £5,0 (billigare: ingen förhandsbedömning, oftast unga spelare). Vald på träningssäsongerna i backtesten
NEW_TEAM_EXP = 0.5     # xG/xA-takten följer lagets anfallsstyrka med den här exponenten (gamla laget -> nya). Antagande
NEW_N90 = 0.5          # osäkerheten: förhandsdata räknas som så stor del av underlaget (bredare fördelning). Antagande
NEW_LABEL = "Nyförvärv / lite underlag"
PRICE_BANDS = ((0, 50), (50, 75), (75, 100), (100, 9999))   # prisklasser för nivån per position (samma som backtesten)
XG_SHARE = 0.85        # mål-takt: andel xG (resten: faktiska mål, fångar avslutsförmåga)
TEAM_SOURCE = "egen"   # matchsvårighet: "egen" (lagstyrka från xG och mål) eller "fdr" (FPL:s svårighet 1-5). Backtestas
FDR_SLOPE = 0.12       # förväntade mål ändras så här mycket per steg i FPL:s svårighet. Backtestas
XA_SHARE = 0.85        # assist-takt: andel xA (resten: faktiska assist)
TEAM_XG_W = 0.65       # lagstyrka: andel xG (resten: faktiska mål)
ROLL_VALUE = 1.3       # värdet av att spara det första fria bytet (från 1 till 2). Antagande: kan inte backtestas utan
                       # att spela om hela säsonger med byten
ROLL_DECAY = 0.7       # varje ytterligare sparat byte är värt så här mycket av det förra (1,3 → 0,91 → 0,64 → 0,45).
                       # Antagande: ju fler sparade, desto troligare att de inte behövs eller går förlorade
HIT_BUFFER = 1.5       # extra marginal innan ett minuspoängsbyte föreslås
HIT_COST = 4           # minuspoäng per extra byte (FPL-regel, inte i API:t)
MIN_GAIN = 0.6         # minsta vinst (xP över perioden) för ett byte
RESERVE = {"wildcard": 16.0, "freehit": 10.0, "bboost": 9.0, "3xc": 7.0}  # värde av att spara chip
DIF_GLOBAL = 10.0      # "dif" = ägs av färre än så här många procent globalt
DIF_LEAGUE = 0.15      # ... och har lägre effektivt ägande än så här i din liga

# ======================================================================= hjälp


def f(x, d=0.0):
    try:
        v = float(x)
        return v if v == v else d
    except (TypeError, ValueError):
        return d


def clamp(x, lo, hi):
    return lo if x < lo else hi if x > hi else x


def ask(prompt, default=""):
    if CI:
        return str(default)
    try:
        s = input(f"{prompt} [{default}]: ").strip()
    except (EOFError, KeyboardInterrupt):
        s = ""
    return s or str(default)


def parse_team_id(text):
    text = str(text).strip()
    m = re.search(r"entry/(\d+)", text)
    if m:
        return m.group(1)
    return text if text.isdigit() else ""


def pois(lam, k):
    return math.exp(-lam) * lam ** k / math.factorial(k)


def e_floor_div(lam, n, kmax=25):
    """Väntevärdet av floor(K/n) där K ~ Poisson(lam), t.ex. -1 per 2 insläppta."""
    if lam <= 0:
        return 0.0
    return sum((k // n) * pois(lam, k) for k in range(n, kmax))


# ----------------------------------------------------------------------- datakällornas status (visas på sidan)
NET = {"down": False}   # sätts när FPL inte går att nå alls (t.ex. flygplansläge)
SOURCES = {}     # källa -> antal lyckade, sparade, gamla och misslyckade hämtningar + senaste tid


def src_log(key, kind, ts=None, note=""):
    """kind: ok (hämtad nu), cache (färsk sparad kopia), gammal (hämtning misslyckades, äldre kopia),
    fel (ingen data), av (avstängd), mock (testdata). ts = när datan hämtades (epoch)."""
    r = SOURCES.setdefault(key, {"ok": 0, "cache": 0, "gammal": 0, "fel": 0, "av": 0, "mock": 0, "ts": None, "note": ""})
    r[kind] = r.get(kind, 0) + 1
    if ts and (r["ts"] is None or ts > r["ts"]):
        r["ts"] = ts
    if note:
        r["note"] = note


def src_status(key):
    """Sammanfattad status för en källa: ok, gammal, fel, av, mock eller None (inte använd)."""
    r = SOURCES.get(key)
    if not r:
        return None
    for k in ("mock", "av"):
        if r[k] and not (r["ok"] or r["cache"] or r["gammal"]):
            return k
    if r["gammal"]:
        return "gammal"
    if r["ok"] or r["cache"]:
        return "ok"
    return "fel"


def _err_txt(e):
    """Kort felorsak för sidan: 'inget nät', 'HTTP 503', 'tidsgräns' ..."""
    if isinstance(e, urllib.error.HTTPError):
        return f"HTTP {e.code}"
    if NET["down"] or isinstance(e, urllib.error.URLError):
        return "inget nät"
    if isinstance(e, (TimeoutError, socket.timeout)):
        return "tidsgräns"
    return type(e).__name__


def _src_of(name):
    if name.startswith("prog_"):
        return ALT_NAME.get(name[5:].split(".")[0].split("_")[0], "Övrigt")
    return "FPL-Core-Insights" if name.startswith("core") else "SquadPilot" if name.startswith("sp_") else "Övrigt"


def _cache_path(path):
    name = path.strip("/").replace("/", "_").replace("?", "_").replace("=", "-").replace("&", "_")
    return os.path.join(CACHE, name + ".json")


def fetch(path, permanent=False, max_age=None):
    """Hämtar från FPL. permanent=True: data som aldrig ändras läses från cachen om den finns.
    max_age (sekunder): cachen används om den är yngre än så."""
    mock = os.environ.get("FPL_MOCK")
    if mock:
        src_log("FPL API", "mock", note="testdata (FPL_MOCK)")
        with open(os.path.join(mock, os.path.basename(_cache_path(path)))) as fh:
            return json.load(fh)
    os.makedirs(CACHE, exist_ok=True)
    fp = _cache_path(path)
    if os.path.exists(fp) and (permanent or (max_age and time.time() - os.path.getmtime(fp) < max_age)):
        src_log("FPL API", "cache", None if permanent else os.path.getmtime(fp))
        with open(fp) as fh:
            return json.load(fh)
    last = None
    for attempt in range(0 if NET["down"] and os.path.exists(fp) else 3):
        try:
            req = urllib.request.Request(API + path, headers={"User-Agent": UA, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=30) as r:
                data = json.loads(r.read().decode("utf-8"))
            with open(fp, "w") as fh:
                json.dump(data, fh)
            src_log("FPL API", "ok", time.time())
            return data
        except urllib.error.HTTPError as e:
            last = e
            if e.code == 404:
                break
            time.sleep(1.5 * (attempt + 1))
        except Exception as e:  # nätverksfel
            last = e
            if attempt == 2 and isinstance(e, urllib.error.URLError):
                NET["down"] = True       # inget nät: resten läses direkt från cachen utan nya försök
            else:
                time.sleep(1.5 * (attempt + 1))
    if last is None and NET["down"]:
        last = RuntimeError("inget nät")
    if os.path.exists(fp):
        print(f"  ! kunde inte hämta {path} ({last}), använder sparad kopia")
        src_log("FPL API", "gammal", os.path.getmtime(fp), _err_txt(last))
        with open(fp) as fh:
            return json.load(fh)
    if not (isinstance(last, urllib.error.HTTPError) and last.code == 404):
        src_log("FPL API", "fel", note=f"{path}: {_err_txt(last)}")
    raise RuntimeError(f"Kunde inte hämta {path}: {last}")


def fetch_many(paths, permanent=False, workers=8, max_age=None):
    out = {}

    def one(p):
        try:
            return p, fetch(p, permanent, max_age)
        except Exception:
            return p, None

    with ThreadPoolExecutor(max_workers=workers) as ex:
        for p, d in ex.map(one, paths):
            out[p] = d
    return out


# Alla adresser kan ändras under "urls" i fpl_installningar.json; de här gäller om något saknas där.
DEFAULT_URLS = {
    "fpl_api": "https://fantasy.premierleague.com/api/",
    "core_fixtures": "https://raw.githubusercontent.com/olbauday/FPL-Core-Insights/main/data/{season}/By%20Gameweek/GW{gw}/fixtures.csv",
    "core_tournament": "https://raw.githubusercontent.com/olbauday/FPL-Core-Insights/main/data/{season}/By%20Tournament/{tour}/GW{gw}/{file}",
    "squadpilot": "https://raw.githubusercontent.com/baliddeki/squadpilot-models/main/{file}",
    "shirt": "https://fantasy.premierleague.com/dist/img/shirts/standard/shirt_{code}{gk}-66.webp",
    "badge": "https://resources.premierleague.com/premierleague/badges/70/t{code}.png",
    "font_css": "https://fonts.googleapis.com/css2?family=Archivo:wdth,wght@75..125,400..800&display=swap",
    "understat_api": "https://understat.com/getLeagueData/EPL/{season}",
    "understat_league": "https://understat.com/league/EPL/{season}",
    "prog_core": "https://raw.githubusercontent.com/cooperoliver-py/FPL-Core-Insights/main/predictions/latest.csv",
    "prog_plcat": "https://raw.githubusercontent.com/oladeeayo/pl-catalogue/main/data/{season}/gws/xP1.csv",
    "prog_plcat_manifest": "https://raw.githubusercontent.com/oladeeayo/pl-catalogue/main/data/{season}/manifest.json",
    "vaastav": "https://raw.githubusercontent.com/vaastav/Fantasy-Premier-League/master/data/{season}/gws/merged_gw.csv",
}
URL_GLOBALS = {"fpl_api": "API", "core_fixtures": "CORE_URL", "core_tournament": "CORE_BASE", "squadpilot": "SP_URL",
               "shirt": "SHIRT_URL", "badge": "BADGE_URL", "font_css": "FONT_CSS_URL",
               "understat_api": "US_API_URL", "understat_league": "US_LEAGUE_URL",
               "prog_core": "ALT_CORE_URL", "prog_plcat": "ALT_PLCAT_URL", "prog_plcat_manifest": "ALT_PLCAT_MANIFEST"}


def apply_urls(c):
    """Sätter adresserna från inställningarna (bara https-adresser godtas)."""
    urls = dict(DEFAULT_URLS)
    for k, v in (c.get("urls") or {}).items():
        if k in urls and isinstance(v, str) and v.startswith("https://"):
            urls[k] = v
    g = globals()
    for k, name in URL_GLOBALS.items():
        g[name] = urls[k]
    return urls


DEFAULT_WEIGHTS = {
    "bps_bonus": 0.6,      # andel av bonus som räknas från BPS (resten från egen bonus per 90)
    "xgc_spelare": 0.5,    # MV/FÖR: andel av insläppta mål från spelarens egen xGC per 90 (resten lagets försvar)
    "xgc_krymp_min": 450,  # under så här många minuter krymps spelarens xGC mot lagets värde
    "understat_xg": 0.5,   # andel av mål-takten från Understat (npxG), resten FPL:s expected_goals
}
W_BPS, W_XGC, XGC_SHRINK_MIN, W_US = 0.6, 0.5, 450, 0.5
# BPS per 90 -> förväntad bonus per 90. Kalibrerad med tools/kalibrera.py på vaastav merged_gw.csv (2023-24 - 2026-27);
# kalibrering.json skriver över den här tabellen när den finns.
BPS_BONUS = {"x": [6.75, 10.71, 13.59, 16.45, 19.36, 22.23, 25.25, 28.34, 31.77, 38.51],
             "y": [0.1665, 0.2101, 0.2348, 0.2817, 0.3585, 0.4272, 0.4835, 0.6463, 0.7466, 0.7832]}


def apply_weights(c):
    """Vikterna för BPS, xGC och Understat från inställningarna (värden utanför 0-1 ignoreras)."""
    w = dict(DEFAULT_WEIGHTS)
    for k, v in (c.get("vikter") or {}).items():
        if k in w and isinstance(v, (int, float)) and not isinstance(v, bool):
            if k == "xgc_krymp_min" and 0 <= v <= 3420:
                w[k] = int(v)
            elif k != "xgc_krymp_min" and 0 <= v <= 1:
                w[k] = float(v)
            else:
                print(f"  ! vikten {k}={v} är utanför tillåtet intervall, använder {w[k]}")
    c["vikter"] = w
    g = globals()
    g["W_BPS"], g["W_XGC"], g["XGC_SHRINK_MIN"], g["W_US"] = w["bps_bonus"], w["xgc_spelare"], w["xgc_krymp_min"], w["understat_xg"]
    return w


def bps_bonus(x):
    """Förväntad bonus per 90 för en BPS-takt (linjär mellan tabellens punkter)."""
    xs, ys = BPS_BONUS["x"], BPS_BONUS["y"]
    if x <= xs[0]:
        return ys[0] * max(0.0, x) / xs[0]
    for j in range(1, len(xs)):
        if x <= xs[j]:
            return ys[j - 1] + (x - xs[j - 1]) / (xs[j] - xs[j - 1]) * (ys[j] - ys[j - 1])
    return ys[-1]


def migrate_dirs():
    """Flyttar sparade prognoser från den gamla mappen history/ till data/processed/prognoser/."""
    old = os.path.join(HERE, "history")
    if not os.path.isdir(old):
        return
    os.makedirs(HISTORY, exist_ok=True)
    for name in os.listdir(old):
        src, dst = os.path.join(old, name), os.path.join(HISTORY, name)
        if name.endswith(".json") and not os.path.exists(dst):
            try:
                os.replace(src, dst)
            except OSError:
                pass
    try:
        os.rmdir(old)                     # tas bort om den är tom
    except OSError:
        pass
    old_cal = os.path.join(HERE, "kalibrering.json")
    if os.path.exists(old_cal) and not os.path.exists(CALIB):
        os.makedirs(DATA_PROC, exist_ok=True)
        try:
            os.replace(old_cal, CALIB)
        except OSError:
            pass


def load_cfg():
    try:
        with open(CONFIG, encoding="utf-8") as fh:
            c = json.load(fh)
    except Exception:
        c = {}
    c.setdefault("huvudliga", HUVUDLIGA)
    c.setdefault("bank", None)           # null = från FPL, annars miljoner (t.ex. 0.5)
    c.setdefault("fria_byten", None)     # null = beräknat, annars antal ...
    c.setdefault("fria_byten_gw", None)  # ... som bara gäller för den här omgången
    c.setdefault("gjorda_byten", "")       # byten du redan gjort inför nästa omgång, t.ex. "Szoboszlai > Ødegaard"
    c.setdefault("gjorda_byten_tid", None) # när de angavs (gäller fram till nästa deadline)
    c.setdefault("understat", True)      # Understat: xGChain och xGBuildup (skrapas, hämtas högst en gång per omgång)
    c.setdefault("squadpilot", False)    # SquadPilot saknar licens: används bara om du slår på det själv
    c.setdefault("striker", False)       # StrikerAPI: egen xG/xA, kräver gratisnyckel (STRIKER_API_KEY eller .striker_nyckel)
    c.setdefault("fplcat", True)         # FPL Cat: nyckel i FPLCAT_API_KEY eller .env.local, annars gratisversionen (1 omgång)
    c.setdefault("prognoser", True)      # öppna prognoser från GitHub (Core-prognos och pl-catalogue), vägs in i samlad xP
    if os.environ.get("FPL_TEAM_ID"):
        c["team_id"] = parse_team_id(os.environ["FPL_TEAM_ID"]) or c.get("team_id")
    if os.environ.get("FPL_LEAGUE_ID", "").isdigit():
        c["league"] = int(os.environ["FPL_LEAGUE_ID"])
    apply_urls(c)
    apply_weights(c)
    return c


def save_cfg(c):
    with open(CONFIG, "w", encoding="utf-8") as fh:
        json.dump(c, fh, indent=2, ensure_ascii=False)


try:
    from zoneinfo import ZoneInfo
    TZ = ZoneInfo("Europe/Stockholm")
except Exception:          # äldre Python eller saknad tidszonsdata: använd telefonens/datorns tid
    TZ = None
DAGAR = ["mån", "tis", "ons", "tor", "fre", "lör", "sön"]
MANADER = ["jan", "feb", "mar", "apr", "maj", "jun", "jul", "aug", "sep", "okt", "nov", "dec"]


def sv_dag(t, med_tid=False):
    """Svensk datumtext i lokal tid, t.ex. 'tor 17/12' eller 'lör 19 dec 12:00'."""
    t = t.astimezone(TZ) if TZ else t.astimezone()
    if med_tid:
        return f"{DAGAR[t.weekday()]} {t.day} {MANADER[t.month - 1]} {t:%H:%M}"
    return f"{DAGAR[t.weekday()]} {t.day}/{t.month}"


def parse_time(s):
    try:
        return datetime.strptime(s[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)
    except Exception:
        return None


MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


def return_date(news, ref):
    """Plockar ut 'Expected back 27 Dec' / 'Suspended until 03 Jan' ur FPL:s nyhetstext."""
    m = re.search(r"(?:back|until)\s+(\d{1,2})\s+([A-Za-z]{3})", news or "")
    if not m:
        return None
    mon = MONTHS.get(m.group(2).lower())
    if not mon:
        return None
    year = ref.year + (1 if mon < ref.month - 3 else 0)
    try:
        return datetime(year, mon, int(m.group(1)), tzinfo=timezone.utc)
    except ValueError:
        return None

# ======================================================================= data


class Data:
    pass


def sell_price(buy, now, fee=None):
    """Säljpris: inköpspris + prisökningen minus FPL:s avgift (transfers_sell_on_fee, i dag hälften), avrundat nedåt
    till hela tiondelar. Vid prissänkning säljs till nuvarande pris."""
    fee = SELL_FEE if fee is None else fee
    return buy + int(math.floor((now - buy) * (1 - fee) + 1e-9)) if now > buy else now


def load_rules(boot):
    """Trupp, elva och säljavgift från bootstrap-static (F5, F11). Saknas ett fält behålls dagens värde."""
    global SQUAD_SHAPE, XI_LIM, SELL_FEE
    et = {e.get("id"): e for e in boot.get("element_types", []) if e.get("id") in (1, 2, 3, 4)}
    if len(et) == 4 and all(e.get("squad_select") for e in et.values()):
        SQUAD_SHAPE = {k: int(e["squad_select"]) for k, e in et.items()}
        if all(e.get("squad_min_play") is not None and e.get("squad_max_play") for e in et.values()):
            XI_LIM = {k: (int(e["squad_min_play"]), int(e["squad_max_play"])) for k, e in et.items()}
    fee = (boot.get("game_settings") or {}).get("transfers_sell_on_fee")
    if isinstance(fee, (int, float)) and 0 <= fee <= 1:
        SELL_FEE = float(fee)


def free_transfers_now(rows, chips_by_ev, max_ft):
    """Fria byten inför nästa omgång, från historiken. Chipveckor (Wildcard/Free Hit) behåller antalet oförändrat.
    Minuspoäng i en omgång visar exakt hur många fria byten som gick åt. Största antal = max_ft (1 + 4 sparade)."""
    ft = None
    for row in sorted(rows, key=lambda r: r["event"]):
        ev = row["event"]
        if ft is None:
            ft = 1
            continue
        if chips_by_ev.get(ev) in ("wildcard", "freehit"):
            continue
        made = row.get("event_transfers", 0)
        hits = row.get("event_transfers_cost", 0) // HIT_COST
        before = made - hits if hits else ft
        ft = min(max_ft, max(0, before - made) + 1)
    return 1 if ft is None else ft


def chips_remaining(windows, used, next_gw):
    """Chip som ännu kan användas: finns i sitt fönster och har inte använts i det fönstret."""
    out = []
    for ch, a, b in windows:
        if b < next_gw:
            continue
        if any(n == ch and a <= ev <= b for n, ev in used):
            continue
        out.append((ch, a, b))
    return out


def scoring_table(sc):
    """Poängregler per position från bootstrap-static → game_config.scoring. Saknas ett värde används FPL:s
    standardvärde (så som reglerna var när planeraren skrevs)."""
    def per_pos(key, default):
        v = sc.get(key, default)
        if isinstance(v, dict):
            return {p: f(v.get(POS_KEY[p]), f(default.get(p) if isinstance(default, dict) else default)) for p in POS_NAME}
        return {p: f(v) for p in POS_NAME}

    return {
        "long": f(sc.get("long_play", 2)), "short": f(sc.get("short_play", 1)),
        "goal": per_pos("goals_scored", {1: 10, 2: 6, 3: 5, 4: 4}),
        "cs": per_pos("clean_sheets", {1: 4, 2: 4, 3: 1, 4: 0}),
        "gc": per_pos("goals_conceded", {1: -1, 2: -1, 3: 0, 4: 0}),
        "dc": per_pos("defensive_contribution", {1: 0, 2: 2, 3: 2, 4: 2}),
        "assist": f(sc.get("assists", 3)), "save": f(sc.get("saves", 1)),
        "yc": f(sc.get("yellow_cards", -1)), "rc": f(sc.get("red_cards", -3)),
    }


def load_all(cfg, horizon):
    D = Data()
    print("Hämtar spelare och lag ...")
    boot = fetch("bootstrap-static/", max_age=GRUND_MAX_AGE)
    print("Hämtar matchschema ...")
    nx = next((e for e in boot.get("events", []) if e.get("is_next")), None)
    if nx and parse_time(nx.get("deadline_time") or "") and parse_time(nx["deadline_time"]) <= datetime.now(timezone.utc):
        boot = fetch("bootstrap-static/")                 # sparad kopia från före deadline: hämta ny direkt
    fixtures = fetch("fixtures/", max_age=GRUND_MAX_AGE)
    events = boot["events"]
    nxt = next((e for e in events if e.get("is_next")), None)
    cur = next((e for e in events if e.get("is_current")), None)
    if nxt is None:
        sys.exit("Säsongen verkar vara slut - ingen kommande omgång hittades.")
    D.next_gw = nxt["id"]
    D.deadline = nxt.get("deadline_time", "")
    D.deadlines = {e["id"]: parse_time(e.get("deadline_time", "")) for e in events}
    D.events = {e["id"]: e for e in events}
    D.last_gw = max(e["id"] for e in events)
    D.gws = list(range(D.next_gw, min(D.last_gw, D.next_gw + horizon - 1) + 1))
    D.future = list(range(D.next_gw, D.last_gw + 1))
    D.players = {p["id"]: p for p in boot["elements"] if p["element_type"] in POS_NAME}
    D.teams = {t["id"]: t for t in boot["teams"]}
    D.pos = {i: p["element_type"] for i, p in D.players.items()}
    D.club = {i: p["team"] for i, p in D.players.items()}
    D.cost = {i: p["now_cost"] for i, p in D.players.items()}
    D.short = {t: D.teams[t]["short_name"] for t in D.teams}
    D.total_players = boot.get("total_players", 0)

    # poängregler direkt från FPL
    D.S = scoring_table(boot.get("game_config", {}).get("scoring", {}))
    gs = boot.get("game_settings", {})
    D.team_limit = gs.get("squad_team_limit", 3)
    D.max_ft = 1 + gs.get("max_extra_free_transfers", 4)
    load_rules(boot)

    # chipfönster (två uppsättningar per säsong)
    D.chip_windows = []
    for c in boot.get("chips", []):
        if c.get("name") in CHIP_NAME:
            D.chip_windows.append((c["name"], c.get("start_event", 1), c.get("stop_event", 38)))
    if not D.chip_windows:
        for ch in CHIP_NAME:
            D.chip_windows += [(ch, 1, 19), (ch, 20, 38)]

    # matcher per lag och omgång (hela resten av säsongen)
    D.fix = {t: {gw: [] for gw in D.future} for t in D.teams}
    D.fx_id = {}
    D.kick = {t: {gw: [] for gw in D.future} for t in D.teams}     # avspark, parallellt med D.fix
    D.played_kicks = {t: [] for t in D.teams}                       # spelade ligamatcher
    D.unscheduled = {t: 0 for t in D.teams}
    D.finished_fx = []
    for fx in fixtures:
        ev = fx.get("event")
        ko = parse_time(fx.get("kickoff_time") or "")
        if fx.get("finished") or fx.get("finished_provisional"):
            if ev is not None and fx.get("team_h_score") is not None:
                D.finished_fx.append(fx)
                if ko:
                    D.played_kicks[fx["team_h"]].append(ko)
                    D.played_kicks[fx["team_a"]].append(ko)
            continue
        if ev is None:
            D.unscheduled[fx["team_h"]] += 1
            D.unscheduled[fx["team_a"]] += 1
        elif ev in D.fix[fx["team_h"]]:
            D.fx_id[(fx["team_h"], fx["team_a"])] = fx["id"]
            D.fix[fx["team_h"]][ev].append((fx["team_a"], True, fx.get("team_h_difficulty", 3)))
            D.fix[fx["team_a"]][ev].append((fx["team_h"], False, fx.get("team_a_difficulty", 3)))
            D.kick[fx["team_h"]][ev].append(ko)
            D.kick[fx["team_a"]][ev].append(ko)

    # detaljerad matchdata för de senaste spelade omgångarna
    done = sorted({fx["event"] for fx in D.finished_fx})
    D.live_gws = done[-LIVE_GWS:]
    D.last_done = done[-1] if done else 0
    if done:
        print(f"Hämtar matchdata GW{done[0]}-{done[-1]} (sparas, går snabbt nästa gång) ...")
    paths = {gw: f"event/{gw}/live/" for gw in done}       # hela säsongen: statistikdatabasen
    perm = {gw: bool(D.events.get(gw, {}).get("data_checked")) for gw in done}
    got = fetch_many([p for gw, p in paths.items() if perm[gw]], permanent=True)
    got.update(fetch_many([p for gw, p in paths.items() if not perm[gw]], permanent=False))
    D.live_all = {}
    for gw, p in paths.items():
        d = got.get(p)
        if d:
            D.live_all[gw] = {e["id"]: e["stats"] for e in d.get("elements", [])}
    D.live = {gw: D.live_all[gw] for gw in D.live_gws if gw in D.live_all}   # modellens fönster
    D.team_fx_count = {}  # (lag, omgång) -> antal spelade matcher
    for fx in D.finished_fx:
        for t in (fx["team_h"], fx["team_a"]):
            D.team_fx_count[(t, fx["event"])] = D.team_fx_count.get((t, fx["event"]), 0) + 1
    D.team_played = {t: sum(v for (tt, _), v in D.team_fx_count.items() if tt == t) for t in D.teams}
    D.team_home = {}      # (lag, omgång) -> hemma? Bara omgångar med en match (dubbelomgångar delas inte upp)
    for fx in D.finished_fx:
        for t, h in ((fx["team_h"], True), (fx["team_a"], False)):
            if D.team_fx_count.get((t, fx["event"])) == 1:
                D.team_home[(t, fx["event"])] = h

    load_manager(D, cfg, cur)
    return D


TRANSFER_SEP = re.compile(r"\s*(?:->|→|>|\bin\b|\btill\b)\s*", re.I)


def find_player(D, text, pool=None):
    """Spelare från ett namn som 'Szoboszlai', 'Silva (BOU)' eller 'Bernardo Silva'. None om det är oklart."""
    import unicodedata
    def nm(x):
        x = unicodedata.normalize("NFKD", str(x)).encode("ascii", "ignore").decode().lower()
        return re.sub(r"[^a-z ]+", " ", x).split()
    words = nm(text)
    if not words:
        return None
    pool = list(pool if pool is not None else D.players)
    shorts = {nm(t["short_name"])[0]: tid for tid, t in D.teams.items() if nm(t["short_name"])}
    team = next((shorts[w] for w in words if w in shorts), None)
    name = [w for w in words if w not in shorts] or words
    def full(i):
        p = D.players[i]
        return nm(f'{p.get("first_name", "")} {p.get("second_name", "")}')
    tiers = ([i for i in pool if nm(D.players[i]["web_name"]) == name],
             [i for i in pool if full(i) == name],
             [i for i in pool if all(w in full(i) + nm(D.players[i]["web_name"]) for w in name)])
    for t in tiers:
        if team is not None:
            t = [i for i in t if D.club[i] == team]
        if len(t) == 1:
            return t[0]
        if len(t) > 1:                       # flera med samma namn: den med flest minuter, om lag inte angetts
            t.sort(key=lambda i: -f(D.players[i].get("minutes")))
            if f(D.players[t[0]].get("minutes")) > 3 * f(D.players[t[1]].get("minutes")) + 90:
                return t[0]
            return None
    return None


def parse_transfers(text):
    """'Szoboszlai > Ødegaard, Van Hecke > Muharemović' -> [('Szoboszlai', 'Ødegaard'), ...]"""
    if isinstance(text, list):
        text = ",".join(x if isinstance(x, str) else " > ".join(x) for x in text)
    out = []
    for part in re.split(r"[,;\n]+", str(text or "")):
        bits = [b.strip() for b in TRANSFER_SEP.split(part.strip(), maxsplit=1)]
        if len(bits) == 2 and bits[0] and bits[1]:
            out.append((bits[0], bits[1]))
    return out


def in_window(D, stamp):
    """Sant om tidpunkten ligger mellan förra deadline och nästa (det du angett gäller bara den omgången)."""
    try:
        ts = datetime.fromisoformat(str(stamp).replace("Z", "+00:00"))
        ts = ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return False
    prev = D.deadlines.get(D.next_gw - 1)
    nxt = parse_time(D.deadline)
    return (prev is None or ts > prev) and (nxt is None or ts < nxt)


def manual_transfers_valid(D, cfg):
    """Angivna byten gäller bara mellan förra deadline och nästa (sedan syns de i FPL:s API)."""
    return bool(cfg.get("gjorda_byten")) and in_window(D, cfg.get("gjorda_byten_tid"))


def apply_manual_transfers(D, cfg):
    """Byten du redan gjort i appen inför nästa omgång (FPL:s öppna API visar dem först efter deadline)."""
    D.manual_errors = []
    if not manual_transfers_valid(D, cfg):
        return
    ft_before = D.ft_est
    n0 = len(D.pending)
    for out_txt, in_txt in parse_transfers(cfg.get("gjorda_byten")):
        o = find_player(D, out_txt, D.squad)
        i = find_player(D, in_txt, [x for x in D.players if x not in D.squad and D.pos[x] == D.pos.get(o, 0)] if o else None)
        if o is None or i is None:
            D.manual_errors.append(f"{out_txt} > {in_txt}: hittade inte {'spelaren i din trupp' if o is None else in_txt}")
            continue
        sell = D.sell.pop(o, D.cost[o])
        D.squad[D.squad.index(o)] = i
        D.bank_api += sell - D.cost[i]
        D.sell[i] = D.cost[i]
        D.buy[i] = D.cost[i]
        D.buy.pop(o, None)
        D.pending.append({"element_out": o, "element_in": i, "element_out_cost": sell, "element_in_cost": D.cost[i],
                          "manual": True})
    made = len(D.pending) - n0
    D.pending_hits = max(0, made - ft_before)
    D.ft_est = max(0, ft_before - made)
    D.value = sum(D.sell[x] for x in D.squad) + D.bank_api
    for e in D.manual_errors:
        print(f"  ! gjorda byten: {e}")
    if made:
        print(f"  {made} byte(n) du redan gjort räknas in" + (f" (−{HIT_COST * D.pending_hits} redan taget)" if D.pending_hits else ""))


def load_manager(D, cfg, cur):
    team_id = int(cfg["team_id"])
    D.team_id = team_id
    print("Hämtar ditt lag ...")
    D.entry = fetch(f"entry/{team_id}/")
    D.hist = fetch(f"entry/{team_id}/history/")
    D.transfers = fetch(f"entry/{team_id}/transfers/")
    pick_gw = cur["id"] if cur else None
    if not pick_gw:
        sys.exit("Ingen omgång har spelats än - API:t visar inget lag före GW1.")
    D.pick_gw = pick_gw
    picks = fetch(f"entry/{team_id}/event/{pick_gw}/picks/", permanent=True)   # ändras inte efter deadline
    D.active_chip = picks.get("active_chip")
    fh_weeks = {c["event"] for c in D.hist.get("chips", []) if c["name"] == "freehit"}
    if D.active_chip == "freehit" and pick_gw > 1:
        prev = fetch(f"entry/{team_id}/event/{pick_gw - 1}/picks/", permanent=True)  # laget återställs efter Free Hit
        squad = [p["element"] for p in prev["picks"]]
        bank = prev["entry_history"]["bank"]                         # banken från samma omgång som truppen
    else:
        squad = [p["element"] for p in picks["picks"]]
        bank = picks["entry_history"]["bank"]

    # byten som redan är gjorda inför nästa omgång
    D.pending = []
    for t in sorted(D.transfers, key=lambda t: t.get("time", "")):
        if t.get("event") == D.next_gw and t["element_out"] in squad:
            squad.remove(t["element_out"])
            squad.append(t["element_in"])
            bank += t["element_out_cost"] - t["element_in_cost"]
            D.pending.append(t)

    # säljpriser: inköpspris + halva prisökningen (avrundat nedåt)
    buy = {}
    for t in sorted(D.transfers, key=lambda t: t.get("time", "")):
        if t.get("event") in fh_weeks:
            continue
        buy[t["element_in"]] = t["element_in_cost"]
    start_ev = int(f((getattr(D, "entry", None) or {}).get("started_event"))) or 1
    missing = [i for i in squad if i not in buy]
    if start_ev > 1 and missing:           # F6: laget startade efter GW1: priset den omgången, inte säsongens startpris
        try:
            got = fetch_many([f"element-summary/{i}/" for i in missing], max_age=86400)
            for i in missing:
                rows = [r for r in (got.get(f"element-summary/{i}/") or {}).get("history", []) if r.get("round") == start_ev]
                if rows and rows[0].get("value"):
                    buy[i] = int(rows[0]["value"])
        except Exception as e:  # noqa: BLE001
            print(f"  ! inköpspris för startlaget (GW{start_ev}) kunde inte läsas ({_err_txt(e)}) - startpriset används")
    D.sell = {}
    for i in squad:
        now = D.cost[i]
        b = buy.get(i, now - D.players[i].get("cost_change_start", 0))
        D.sell[i] = sell_price(b, now)
    D.buy = {i: buy.get(i, D.cost[i] - D.players[i].get("cost_change_start", 0)) for i in squad}
    D.squad = squad
    D.bank_api = bank
    D.value = sum(D.sell[i] for i in squad) + bank

    # fria byten: räknas från historiken (se free_transfers_now)
    chips_by_ev = {c["event"]: c["name"] for c in D.hist.get("chips", [])}
    ft = free_transfers_now(D.hist.get("current", []), chips_by_ev, D.max_ft)
    D.ft_est = max(0, ft - len(D.pending))

    # chips kvar (per fönster)
    used = [(c["name"], c["event"]) for c in D.hist.get("chips", [])]
    D.chips_left = chips_remaining(D.chip_windows, used, D.next_gw)
    D.chips_used = sorted(D.hist.get("chips", []), key=lambda c: c["event"])

# ======================================================================= lagstyrka


# ======================================================================= kalibrering

CALIB = os.path.join(DATA_PROC, "kalibrering.json")
CALIB_BOUNDS = {"DECAY_PLAYER": (0.6, 1.0), "OLDER_WEIGHT": (0.0, 1.0), "PRIOR_MIN": (60, 1200),
                "DECAY_START": (0.5, 1.0), "DECAY_TEAM": (0.7, 1.0), "SIM_SCALE": (1.2, 4.0)}
# vikter som tools/backtest.py får ändra (bara efter godkänt prov på en separat valideringssäsong)
BT_BOUNDS = {"START_RECENT_W": (0.3, 1.0), "XG_SHARE": (0.5, 1.0), "XA_SHARE": (0.5, 1.0), "TEAM_XG_W": (0.3, 1.0),
             "PRIOR_SCALE": (0.4, 1.2), "SUB_MINUTES": (10.0, 35.0), "MATCH_K": (0.0, 50.0),
             "FDR_SLOPE": (0.0, 0.3)}


def _bps_ok(t):
    xs, ys = (t or {}).get("x"), (t or {}).get("y")
    return (isinstance(xs, list) and isinstance(ys, list) and len(xs) == len(ys) >= 3
            and all(isinstance(v, (int, float)) for v in xs + ys) and all(a < b for a, b in zip(xs, xs[1:]))
            and xs[0] > 0 and all(0 <= v <= 3 for v in ys))


def load_calibration():
    """Läser kalibrering.json (från tools/kalibrera.py) och sätter konstanterna. Bara värden inom rimliga gränser."""
    try:
        with open(CALIB, encoding="utf-8") as fh:
            c = json.load(fh)
    except Exception:
        return None
    if c.get("version") != 1:
        return None
    g = globals()
    for k, (lo, hi) in CALIB_BOUNDS.items():
        v = (c.get("params") or {}).get(k)
        if isinstance(v, (int, float)) and lo <= v <= hi:
            g[k] = type(g[k])(v) if isinstance(g[k], int) else float(v)
    bt = c.get("backtest") or {}                    # från tools/backtest.py: går före kalibreringens värden
    for t in (c.get("bps_bonus"), bt.get("bps_bonus")):
        if _bps_ok(t):
            g["BPS_BONUS"] = {"x": [float(v) for v in t["x"]], "y": [float(v) for v in t["y"]]}
    for k, (lo, hi) in BT_BOUNDS.items():
        v = (bt.get("params") or {}).get(k)
        if isinstance(v, (int, float)) and not isinstance(v, bool) and lo <= v <= hi:
            g[k] = float(v)
    if (bt.get("params") or {}).get("TEAM_SOURCE") in ("egen", "fdr"):
        g["TEAM_SOURCE"] = bt["params"]["TEAM_SOURCE"]
    bc = bt.get("bonus_cond")
    try:
        tab = {int(pos): {key: [float(x) for x in q] for key, q in t.items()} for pos, t in (bc or {}).items()}
        ok = tab and all(len(q) == 4 and abs(sum(q) - 1) < 1e-3 and min(q) >= 0 for t in tab.values() for q in t.values()) \
            and all(f"{r},{c_}" in t for t in tab.values() for r in range(4) for c_ in (0, 1))
        if ok:
            g["BONUS_COND"] = tab
    except (TypeError, ValueError, AttributeError):
        pass
    return c


# ======================================================================= andra modellen (SquadPilot)

SP_URL = "https://raw.githubusercontent.com/baliddeki/squadpilot-models/main/{file}"
SP_W = 0.4             # vikt för SquadPilots xP i blandningen (resten egen modell)
SP_ODDS_W = 0.5        # vikt för SquadPilots matchodds i förväntade mål
SP_DISAGREE = 0.30     # skillnad som räknas som att modellerna är oeniga


def fetch_json_url(url, name):
    """Hämtar JSON från en adress (sparas i cachen). None om den inte går att få tag på."""
    os.makedirs(CACHE, exist_ok=True)
    fp = os.path.join(CACHE, name)
    try:
        if NET["down"]:
            raise OSError("inget nät")
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=25) as r:
            data = json.loads(r.read().decode("utf-8"))
        with open(fp, "w") as fh:
            json.dump(data, fh)
        src_log(_src_of(name), "ok", time.time())
        return data
    except Exception as e:
        try:
            with open(fp) as fh:
                data = json.load(fh)
            src_log(_src_of(name), "gammal", os.path.getmtime(fp), _err_txt(e))
            return data
        except Exception:
            src_log(_src_of(name), "fel", note=_err_txt(e))
            return None


def load_squadpilot(D):
    """SquadPilot-models: en andra, oberoende xP-modell (golv/tak, startchans), matchodds,
    chipstatistik och EO i toppen. Allt är valfritt - saknas eller passar inte filerna används bara egen modell."""
    D.sp, D.sp_odds, D.sp_eo, D.sp_priors, D.sp_gen, D.sp_eo_gen = {}, {}, {}, {}, "", ""
    if os.environ.get("FPL_MOCK") or os.environ.get("FPL_NO_SP") or not getattr(D, "use_sp", False):
        src_log("SquadPilot", "av", note="saknar licens: används inte i GitHub Actions" if CI else "avstängt i inställningarna")
        return
    first = D.deadlines.get(1)
    season = f"{first.year}-{str(first.year + 1)[2:]}" if first else ""
    print("Hämtar andra modellen (SquadPilot) ...")
    with ThreadPoolExecutor(3) as ex:
        b, c, o = ex.map(lambda fl: fetch_json_url(SP_URL.format(file=fl), "sp_" + fl),
                         ["model_bundle.json", "calibrated_parameters.json", "ownership.json"])
    if b and b.get("schema_version") == 2 and b.get("season") == season:
        D.sp_gen = str(b.get("generated_at", ""))[:10]
        for pid, pl in (b.get("players") or {}).items():
            try:
                i = int(pid)
            except ValueError:
                continue
            if i not in D.players:
                continue
            for g, r in (pl.get("gameweeks") or {}).items():
                try:
                    gw = int(g)
                except ValueError:
                    continue
                if gw in D.gws and isinstance(r, dict) and r.get("mean") is not None:
                    D.sp.setdefault(gw, {})[i] = {"mean": f(r.get("mean")), "floor": f(r.get("floor")),
                                                   "ceil": f(r.get("ceiling")), "emin": f(r.get("expected_minutes")),
                                                   "start": f(r.get("start_probability"), None)}
    elif b:
        print(f"  ! SquadPilot har annat format/säsong ({b.get('schema_version')}, {b.get('season')}) - används inte")
    if c and c.get("schema_version") == 2 and c.get("season", season) == season:
        for fid, v in ((c.get("fixture_odds") or {}).get("goals") or {}).items():
            try:
                D.sp_odds[int(fid)] = (float(v[0]), float(v[1]))
            except (ValueError, TypeError, IndexError):
                pass
        D.sp_priors = c.get("chip_priors") or {}
    if o and o.get("schema_version") == 1 and o.get("season") == season:
        try:
            age = (datetime.now(timezone.utc) - datetime.fromisoformat(str(o["generated_at"]).replace("Z", "+00:00"))).days
        except Exception:
            age = 99
        if age <= 7:
            D.sp_eo = {int(k): f(v) for k, v in (o.get("effective_ownership") or {}).items() if str(k).isdigit()}
            D.sp_eo_gen = str(o.get("generated_at", ""))[:10]
    if D.sp:
        print(f"  {sum(len(v) for v in D.sp.values())} spelar-omgångar, {len(D.sp_odds)} matchodds")


def blend_squadpilot(D):
    """Blandar egen xP med SquadPilots (bara omgångar och spelare som båda har). Egen xP sparas i D.xp_ours."""
    D.xp_ours = {gw: dict(v) for gw, v in D.xp.items()}
    D.xp_sp = {}
    if not D.sp:
        return
    w = getattr(D, "sp_weight", SP_W)
    for gw in D.gws:
        sp = D.sp.get(gw)
        if not sp:
            continue
        for i, r in sp.items():
            if i in D.xp[gw]:
                D.xp_sp.setdefault(gw, {})[i] = r["mean"]
                D.xp[gw][i] = round((1 - w) * D.xp[gw][i] + w * r["mean"], 3)
    D.xp_h = {i: sum(D.xp[gw][i] for gw in D.gws) for i in D.players}


def sp_disagree(D, i, gw):
    """Text om modellerna skiljer sig mer än 30 % för spelaren i omgången, annars tom."""
    a, b = D.xp_ours.get(gw, {}).get(i), (getattr(D, "xp_sp", {}).get(gw) or {}).get(i)
    if a is None or b is None or max(a, b) < 1.0:
        return ""
    if abs(a - b) / max(a, b) > SP_DISAGREE:
        return f"Modellerna är oeniga: egen {a:.1f}, SquadPilot {b:.1f} xP"
    return ""


# ======================================================================= cup- och Europamatcher (FPL Core Insights)

CORE_URL = "https://raw.githubusercontent.com/olbauday/FPL-Core-Insights/main/data/{season}/By%20Gameweek/GW{gw}/fixtures.csv"
CUP_NAME = {"efl-cup": "Ligacupen", "fa-cup": "FA-cupen", "champions-league": "Champions League",
            "europa-league": "Europa League", "conference-league": "Conference League"}
CUP_DAYS = 4           # cupmatch högst så här många dagar före en ligamatch = rotationsrisk


def fetch_csv(url, name, permanent=False):
    """Hämtar en CSV-fil (sparas i cachen). Returnerar rader eller None - får aldrig stoppa programmet.
    permanent=True: en sparad kopia används utan ny hämtning (avslutade omgångar ändras inte)."""
    import csv, io
    os.makedirs(CACHE, exist_ok=True)
    fp = os.path.join(CACHE, name)
    text = None
    if permanent and os.path.exists(fp) and os.path.getsize(fp) > 0:
        src_log(_src_of(name), "cache")
        with open(fp, encoding="utf-8") as fh:
            return list(csv.DictReader(io.StringIO(fh.read())))
    try:
        if NET["down"]:
            raise OSError("inget nät")
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=20) as r:
            text = r.read().decode("utf-8")
        with open(fp, "w", encoding="utf-8") as fh:
            fh.write(text)
        src_log(_src_of(name), "ok", time.time())
    except Exception as e:
        if os.path.exists(fp):
            with open(fp, encoding="utf-8") as fh:
                text = fh.read()
            if text:
                src_log(_src_of(name), "gammal", os.path.getmtime(fp), _err_txt(e))
        elif not (isinstance(e, urllib.error.HTTPError) and e.code == 404):   # 404 = omgången finns inte än (normalt)
            src_log(_src_of(name), "fel", note=_err_txt(e))
    if not text:
        return None
    return list(csv.DictReader(io.StringIO(text)))


def load_cups(D):
    """Cup- och Europamatcher från FPL Core Insights (finns inte i FPL:s API). D.cups[lag][gw] = [(datum, tävling)]
    för cupmatcher högst CUP_DAYS dagar före lagets ligamatch i omgången."""
    D.cups = {t: {} for t in D.teams}
    D.other_games = {t: [] for t in D.teams}
    first = D.deadlines.get(1)
    if not first:
        return
    season = f"{first.year}-{first.year + 1}"
    by_code = {t["code"]: tid for tid, t in D.teams.items()}
    print("Hämtar cup- och Europamatcher ...")
    got = {}
    with ThreadPoolExecutor(max_workers=6) as ex:
        for gw, rows in zip(D.gws, ex.map(lambda g: fetch_csv(CORE_URL.format(season=season, gw=g), f"core_{season}_GW{g}.csv"), D.gws)):
            got[gw] = rows
    if not any(got.values()):
        print("  ! kunde inte hämta cupmatcher, fortsätter utan")
        return

    def team(x):
        try:
            return by_code.get(int(float(x)))
        except (TypeError, ValueError):
            return None
    games = {t: [] for t in D.teams}       # (tid, tävling, gw)
    for gw, rows in got.items():
        for r in rows or []:
            when = parse_time(r.get("kickoff_time", ""))
            if not when:
                continue
            for side in ("home_team", "away_team"):
                t = team(r.get(side))
                if t:
                    games[t].append((when, r.get("tournament", ""), gw))
    D.other_games = {t: sorted(w for w, c, _ in lst if c != "prem") for t, lst in games.items()}
    for t, lst in games.items():
        lst.sort()
        for when, comp, gw in lst:
            if comp != "prem":
                continue
            before = [(w, c) for w, c, _ in lst if c != "prem" and 0 < (when - w).total_seconds() <= CUP_DAYS * 86400]
            if before:
                D.cups[t].setdefault(gw, []).extend(before)


CORE_BASE = "https://raw.githubusercontent.com/olbauday/FPL-Core-Insights/main/data/{season}/By%20Tournament/{tour}/GW{gw}/{file}"
EURO_TOURS = ("Champions%20League", "Europa%20League", "Conference%20League")
PEN_XG = 0.76          # xG för en straff (vanligt värde i xG-modeller; ungefär andelen mål på straff i PL)
CORE_SUM = ("minutes_played", "xg", "xgot", "touches_opposition_box", "big_chances_missed", "total_shots",
            "penalties_scored", "penalties_missed", "saves", "xgot_faced", "goals_prevented", "defensive_contributions")
CORE_GW = CORE_SUM + ("shots_on_target", "chances_created", "tackles_won", "interceptions", "recoveries",
                      "blocks", "clearances",         # sparas per omgång för statistikdatabasen
                      # 4.1: fält som fanns i källan men inte lästes (xA, mål och assist hålls skilda från FPL:s)
                      "xa", "goals", "assists", "touches", "final_third_passes", "accurate_crosses",
                      "aerial_duels_won", "duels_won", "headed_clearances", "dribbled_past", "goals_conceded",
                      "saves_inside_box", "high_claim", "sweeper_actions", "tackles")
# lagfält per match i matches.csv (home_/away_ + namnet): skott, xG, stora chanser och touches i boxen
CORE_TEAM = ("expected_goals_xg", "non_penalty_xg", "xg_open_play", "xg_set_play", "xg_on_target_xgot", "total_shots",
             "shots_on_target", "shots_inside_box", "shots_outside_box", "big_chances", "big_chances_missed",
             "touches_in_opposition_box")


def load_core(D):
    """Matchdata per spelare från FPL-Core-Insights: straffar, avslut, målvakter, fasta situationer och
    Europaminuter. Frivilligt: misslyckas något fortsätter planeraren utan."""
    D.core, D.core_ok, D.euro, D.team_pen, D.team_setxg = {}, False, {}, {}, {}
    D.core_gw, D.core_team, D.core_fill, D.core_rows = {}, {}, {}, 0
    first = D.deadlines.get(1)
    if not first:
        return
    season = f"{first.year}-{first.year + 1}"
    done = list(range(1, D.last_done + 1))
    jobs = [(g, "pms", CORE_BASE.format(season=season, tour="Premier%20League", gw=g, file="playermatchstats.csv"))
            for g in done]
    jobs += [(g, "m", CORE_BASE.format(season=season, tour="Premier%20League", gw=g, file="matches.csv")) for g in done]
    euro_gws = sorted({D.last_done, D.next_gw} - {0})
    for t in EURO_TOURS:
        for g in euro_gws:
            for fl in ("playermatchstats.csv", "matches.csv"):
                jobs.append((g, ("e" if fl.startswith("p") else "em") + t[:2], CORE_BASE.format(season=season, tour=t, gw=g, file=fl)))
    print("Hämtar matchdata (FPL-Core-Insights) ...")

    def get(j):
        g, kind, url = j
        perm = kind in ("pms", "m") and g < D.last_done          # senaste omgången kan få rättelser
        return fetch_csv(url, f"core_{season}_{kind}_GW{g}.csv", permanent=perm)
    with ThreadPoolExecutor(max_workers=8) as ex:
        res = list(ex.map(get, jobs))
    by_code = {t["code"]: tid for tid, t in D.teams.items()}
    num = lambda x: f(x) if x not in (None, "") else 0.0
    pen_att = {t: 0.0 for t in D.teams}
    games = {t: 0 for t in D.teams}
    setxg = {t: 0.0 for t in D.teams}
    euro_kick = {}
    euro_rows = []
    for (g, kind, _), rows in zip(jobs, res):
        if not rows:
            continue
        if kind == "pms":
            D.core_ok = True
            for r in rows:
                try:
                    i = int(float(r["player_id"]))
                except (KeyError, ValueError):
                    continue
                if i not in D.players:
                    continue
                if num(r.get("minutes_played")) > 0:           # täckning: andel rader med värde i fältet
                    D.core_rows += 1
                    for k in CORE_GW:
                        if r.get(k) not in (None, ""):
                            D.core_fill[k] = D.core_fill.get(k, 0) + 1
                c = D.core.setdefault(i, {k: 0.0 for k in CORE_SUM})
                for k in CORE_SUM:
                    c[k] += num(r.get(k))
                cg = D.core_gw.setdefault(g, {}).setdefault(i, {k: 0.0 for k in CORE_GW})
                for k in CORE_GW:
                    cg[k] += num(r.get(k))
                pen_att[D.club[i]] += num(r.get("penalties_scored")) + num(r.get("penalties_missed"))
        elif kind == "m":
            for r in rows:
                if str(r.get("finished")).lower() != "true":
                    continue
                for side in ("home", "away"):
                    try:
                        t = by_code.get(int(float(r.get(f"{side}_team") or "nan")))
                    except ValueError:
                        t = None
                    if t:
                        games[t] += 1
                        setxg[t] += num(r.get(f"{side}_xg_set_play"))
                        other = "away" if side == "home" else "home"
                        row = {"home": side == "home"}
                        for k in CORE_TEAM:              # tomt fält = saknas (inte 0): sparas som None
                            for pre, sd in (("for_", side), ("mot_", other)):
                                v = r.get(f"{sd}_{k}")
                                row[pre + k] = num(v) if v not in (None, "") else None
                        D.core_team.setdefault(t, {}).setdefault(g, []).append(row)
        elif kind.startswith("em"):
            for r in rows:
                ko = parse_time(r.get("kickoff_time", ""))
                if ko and r.get("match_id"):
                    euro_kick[r["match_id"]] = ko
        elif kind.startswith("e"):
            euro_rows += rows
    for t in D.teams:
        D.team_pen[t] = (pen_att[t] + 0.12 * 5) / (games[t] + 5)        # krymps mot ligasnittet ~0,12 per match
        D.team_setxg[t] = setxg[t] / games[t] if games[t] else 0.0
    gw0 = D.gws[0]
    for r in euro_rows:
        try:
            i = int(float(r["player_id"]))
        except (KeyError, ValueError):
            continue
        ko, mins = euro_kick.get(r.get("match_id")), num(r.get("minutes_played"))
        if i not in D.players or not ko or mins <= 0:
            continue
        nxt = [k for k in D.kick[D.club[i]].get(gw0, []) if k]
        if nxt and 0 < (min(nxt) - ko).total_seconds() <= 3.2 * 86400:
            D.euro[i] = max(D.euro.get(i, 0), int(mins))
    if not D.core_ok:
        print("  ! kunde inte hämta matchdata, fortsätter utan")
        if src_status("FPL-Core-Insights") in (None, "ok"):     # bara 404 (fel adress eller flyttad data) syns annars inte
            src_log("FPL-Core-Insights", "fel", note="ingen spelardata hittades för spelade omgångar")


def core_rates(D, i):
    """npxG, xGOT och touches i straffområdet per 90 från FPL-Core-Insights (None om data saknas)."""
    c = getattr(D, "core", {}).get(i)
    if not c or c["minutes_played"] < 90:
        return None
    m90 = c["minutes_played"] / 90
    pens = c["penalties_scored"] + c["penalties_missed"]
    return {"npxg90": max(0.0, c["xg"] - PEN_XG * pens) / m90, "xgot90": c["xgot"] / m90,
            "box90": c["touches_opposition_box"] / m90, "pens": pens, "gp": c["goals_prevented"],
            "gp90": c["goals_prevented"] / m90, "min": c["minutes_played"]}


# ======================================================================= Understat

US_API_URL = DEFAULT_URLS["understat_api"]
US_LEAGUE_URL = DEFAULT_URLS["understat_league"]
US_FIELDS = ("time", "games", "xG", "npxG", "xA", "xGChain", "xGBuildup", "shots", "key_passes")
US_TEAM_ALIAS = {"manchester city": "man city", "manchester united": "man utd", "newcastle united": "newcastle",
                 "nottingham forest": "nott'm forest", "tottenham": "spurs", "wolverhampton wanderers": "wolves",
                 "west ham": "west ham", "brighton": "brighton", "leeds": "leeds", "sunderland": "sunderland"}


def _norm(x):
    import unicodedata
    x = unicodedata.normalize("NFKD", str(x)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z' ]+", " ", x).strip()


def _us_parse(text):
    """Spelarlistan ur Understats svar: JSON från deras dataadress, eller JSON.parse('...') i ligasidan."""
    try:
        d = json.loads(text)
        pl = d.get("players") if isinstance(d, dict) else d
        if isinstance(pl, list) and pl and "player_name" in pl[0]:
            return pl
    except ValueError:
        pass
    m = re.search(r"playersData\s*=\s*JSON\.parse\('(.*?)'\)", text, re.S)
    if m:
        try:
            return json.loads(m.group(1).encode("utf-8").decode("unicode_escape"))
        except ValueError:
            return None
    return None


def load_understat(D):
    """Understat (understat.com): xG, npxG, xA, xGChain och xGBuildup per spelare för säsongen.
    Inget officiellt API: sidan läses som en webbläsare skulle göra, högst en gång per omgång, och sparas som CSV
    i data/raw. Spelare kopplas via namn och lag; de som inte går att koppla loggas i data/raw/understat_omatchade.txt."""
    import csv
    D.us, D.us_ok, D.us_last = {}, False, None
    if not getattr(D, "use_us", False) or os.environ.get("FPL_MOCK"):
        src_log("Understat", "av", note="avstängt i inställningarna" if not getattr(D, "use_us", False) else "testläge")
        return
    first = D.deadlines.get(1)
    if not first:
        return
    season = str(first.year)
    os.makedirs(CACHE, exist_ok=True)
    fp = os.path.join(CACHE, f"understat_{season}_GW{D.last_done}.csv")
    rows = None
    if os.path.exists(fp) and os.path.getsize(fp) > 0:
        with open(fp, encoding="utf-8") as fh:
            rows = list(csv.DictReader(fh))
        src_log("Understat", "cache", os.path.getmtime(fp))
    if rows is None:
        print("Hämtar Understat ...")
        for url in (US_API_URL, US_LEAGUE_URL):
            try:
                req = urllib.request.Request(url.format(season=season), headers={"User-Agent": UA})
                with urllib.request.urlopen(req, timeout=25) as r:
                    text = r.read().decode("utf-8", "replace")
            except Exception as e:
                text = ""
                print(f"  ! Understat svarade inte ({type(e).__name__})")
            pl = _us_parse(text) if text else None
            if pl:
                rows = [{k: p.get(k, "") for k in ("id", "player_name", "team_title", "position") + US_FIELDS} for p in pl]
                with open(fp, "w", encoding="utf-8", newline="") as fh:
                    w = csv.DictWriter(fh, fieldnames=list(rows[0]))
                    w.writeheader()
                    w.writerows(rows)
                src_log("Understat", "ok", time.time())
                break
            if "come back soon" in text:
                print("  ! Understat är nere just nu (\"We will come back soon\") - fortsätter utan")
                break
    old = sorted((x for x in os.listdir(CACHE) if re.fullmatch(rf"understat_{season}_GW\d+\.csv", x)),
                 key=lambda x: os.path.getmtime(os.path.join(CACHE, x)))
    if old:                                               # senaste lyckade hämtningen (visas på sidan)
        D.us_last = datetime.fromtimestamp(os.path.getmtime(os.path.join(CACHE, old[-1])), timezone.utc).isoformat(timespec="seconds")
    if not rows:
        # 4.1: en äldre sparad kopia (från en tidigare omgång) används inte som om den vore aktuell
        last = f"senast lyckad {D.us_last[:10]}" if D.us_last else "aldrig hämtad"
        src_log("Understat", "fel", note=f"svarade inte, {last}. Används inte i modellen")
        if D.us_last:
            print(f"  ! Understat används inte: sparad kopia från {D.us_last[:10]} är inte aktuell")
        return
    # lag: Understats namn -> FPL-lag
    fpl_team = {}
    for tid, t in D.teams.items():
        fpl_team[_norm(t["name"])] = tid
        fpl_team[_norm(t.get("short_name", ""))] = tid
    def team_of(title):
        out = []
        for part in str(title).split(","):         # spelare som bytt lag: "Lag A,Lag B" - senaste sist
            n = _norm(part)
            tid = fpl_team.get(US_TEAM_ALIAS.get(n, n)) or fpl_team.get(n)
            if not tid and n:                       # "Ipswich" mot "Ipswich Town": första ordet om det är unikt
                hits = {v for k, v in fpl_team.items() if k and k.split()[0] == n.split()[0]}
                tid = hits.pop() if len(hits) == 1 else None
            if tid:
                out.append(tid)
        return out
    by_team = {}
    for i, p in D.players.items():
        by_team.setdefault(D.club[i], []).append(i)
    unmatched = []
    for r in rows:
        teams = team_of(r.get("team_title", ""))
        name = _norm(r.get("player_name", ""))
        toks = name.split()
        hit = None
        for tid in reversed(teams):
            cands = by_team.get(tid, [])
            exact = [i for i in cands if _norm(f'{D.players[i].get("first_name", "")} {D.players[i].get("second_name", "")}') == name]
            if len(exact) == 1:
                hit = exact[0]
                break
            tiers = ([i for i in cands if _norm(D.players[i]["web_name"]) == name],          # samma visningsnamn
                     [i for i in cands if toks and _norm(D.players[i].get("first_name", "")).split()[:1] == toks[:1]
                      and _norm(D.players[i].get("second_name", "")).split()[-1:] == toks[-1:]],  # förnamn + efternamn
                     [i for i in cands if toks and (_norm(D.players[i]["web_name"]).split()[-1:] == toks[-1:]
                      or _norm(D.players[i].get("second_name", "")).split()[-1:] == toks[-1:])])  # bara efternamn
            for t in tiers:
                if len(t) == 1:
                    hit = t[0]
                    break
                if len(t) > 1:
                    break                           # flera möjliga: hellre ingen koppling än fel spelare
            if hit is not None:
                break
        if hit is None or hit in D.us:
            unmatched.append(f'{r.get("player_name")} ({r.get("team_title")})')
            continue
        D.us[hit] = {k: f(r.get(k)) for k in US_FIELDS}
    D.us_ok = bool(D.us)
    try:
        with open(os.path.join(CACHE, "understat_omatchade.txt"), "w", encoding="utf-8") as fh:
            fh.write("\n".join(sorted(unmatched)) + "\n")
    except OSError:
        pass
    print(f"  Understat: {len(D.us)} spelare kopplade, {len(unmatched)} utan träff (se data/raw/understat_omatchade.txt)")


# ======================================================================= StrikerAPI (valfri, gratisnyckel)

ST_URL = "https://mcp.strikerapi.com/v1/{call}"
ST_KEY_FILE = os.path.join(HERE, ".striker_nyckel")     # lokal fil med nyckeln (står i .gitignore), annars miljövariabeln
ST_STATS = ("xg", "xa")        # get_leaders: StrikerAPI:s egen xG och xA, säsong, topp 100 per fält (API:ts gräns)
ST_MIN_CREDITS = 25            # hämta inte om färre krediter än så finns kvar (gratis: 500 per månad)


def striker_key():
    """Nyckeln från STRIKER_API_KEY eller filen .striker_nyckel. Skrivs aldrig i koden, inställningarna eller på sidan."""
    k = os.environ.get("STRIKER_API_KEY", "").strip()
    if not k and os.path.isfile(ST_KEY_FILE):
        try:
            with open(ST_KEY_FILE, encoding="utf-8") as fh:
                k = fh.read().strip()
        except OSError:
            k = ""
    return k


def _st_call(call, params, key):
    """Ett anrop till StrikerAPI. Returnerar (data, krediter kvar) eller kastar ett fel."""
    body = json.dumps(dict(params, league="soccer")).encode("utf-8")
    req = urllib.request.Request(ST_URL.format(call=call), data=body, method="POST",
                                 headers={"Content-Type": "application/json", "x-api-key": key, "User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        left = r.headers.get("X-Credits-Remaining")
        d = json.loads(r.read().decode("utf-8"))
    return d.get("data", d), (int(left) if left and str(left).isdigit() else None)


def load_striker(D):
    """StrikerAPI (strikerapi.com): egen xG och xA per spelare för säsongen, från skottpositioner. Valfri och gratis
    (500 krediter per månad). Hämtas högst en gång per spelad omgång (2 anrop à 5 krediter) och sparas i data/raw.
    Bara de 100 bästa per fält finns (API:ts gräns): övriga spelare saknar värde, de har inte 0.
    En äldre kopia används aldrig som aktuell. Påverkar inte xP (inte prövat i backtest)."""
    D.st, D.st_ok, D.st_last, D.st_credits = {}, False, None, None
    if not getattr(D, "use_st", False) or os.environ.get("FPL_MOCK"):
        src_log("StrikerAPI", "av", note="avstängt i inställningarna" if not getattr(D, "use_st", False) else "testläge")
        return
    key = striker_key()
    first = D.deadlines.get(1)
    if not first:
        return
    season = first.year
    os.makedirs(CACHE, exist_ok=True)
    fp = os.path.join(CACHE, f"striker_{season}_GW{D.last_done}.json")
    old = sorted((x for x in os.listdir(CACHE) if re.fullmatch(rf"striker_{season}_GW\d+\.json", x)),
                 key=lambda x: os.path.getmtime(os.path.join(CACHE, x)))
    if old:
        D.st_last = datetime.fromtimestamp(os.path.getmtime(os.path.join(CACHE, old[-1])), timezone.utc).isoformat(timespec="minutes")
    data = None
    if os.path.exists(fp) and os.path.getsize(fp) > 0:
        try:
            with open(fp, encoding="utf-8") as fh:
                data = json.load(fh)
            src_log("StrikerAPI", "cache", os.path.getmtime(fp))
        except ValueError:
            data = None
    if data is None:
        last = f"senast lyckad {D.st_last[:10]}" if D.st_last else "aldrig hämtad"
        if not key:
            src_log("StrikerAPI", "fel", note=f"ingen nyckel (STRIKER_API_KEY eller .striker_nyckel), {last}")
            return
        print("Hämtar StrikerAPI (xG och xA) ...")
        data = {"season": season, "gw": D.last_done}
        try:
            for st in ST_STATS:
                d, left = _st_call("get_leaders", {"stat": st, "season": season, "stage": "league", "min_games": 1, "limit": 100}, key)
                D.st_credits = left if left is not None else D.st_credits
                data[st] = d.get("leaders") or []
                data[st + "_label"] = d.get("label", "")
                if left is not None and left < ST_MIN_CREDITS:
                    print(f"  ! StrikerAPI: bara {left} krediter kvar den här månaden")
            data["credits_left"] = D.st_credits
            with open(fp, "w", encoding="utf-8") as fh:
                json.dump(data, fh)
            D.st_last = datetime.now(timezone.utc).isoformat(timespec="minutes")
            src_log("StrikerAPI", "ok", time.time())
        except Exception as e:
            note = _err_txt(e)
            if isinstance(e, urllib.error.HTTPError) and e.code in (401, 403):
                note = f"nyckeln godtogs inte (HTTP {e.code})"
            elif isinstance(e, urllib.error.HTTPError) and e.code == 402:
                note = "krediterna är slut den här månaden"
            print(f"  ! StrikerAPI svarade inte ({note}) - fortsätter utan")
            src_log("StrikerAPI", "fel", note=f"{note}, {last}. Används inte")
            return
    D.st_credits = data.get("credits_left", D.st_credits)
    D.st = striker_match(D, data)
    D.st_ok = bool(D.st)
    print(f"  StrikerAPI: {len(D.st)} spelare kopplade" + (f", {D.st_credits} krediter kvar" if D.st_credits is not None else ""))


def striker_match(D, data):
    """Kopplar StrikerAPI:s spelare till FPL:s ID via namn och lag. Lagets förkortning skiljer sig från FPL:s
    (MNC mot MCI), så den lärs in från spelare med ett unikt namn i hela ligan. Vid flera möjliga träffar: ingen
    koppling hellre än fel spelare."""
    def full(i):
        p = D.players[i]
        return _norm(f'{p.get("first_name", "")} {p.get("second_name", "")}')
    by_full, by_web = {}, {}
    for i, p in D.players.items():
        by_full.setdefault(full(i), []).append(i)
        by_web.setdefault(_norm(p["web_name"]), []).append(i)
    rows = {}
    for st in ST_STATS:
        for r in data.get(st) or []:
            pid = str(r.get("player_id"))
            row = rows.setdefault(pid, {"name": r.get("name", ""), "team": r.get("team", ""), "minutes": f(r.get("minutes")),
                                        "games": f(r.get("games"))})
            row[st] = f(r.get("value"))
            row["minutes"] = max(row["minutes"], f(r.get("minutes")))
    votes = {}                                       # StrikerAPI-lag -> FPL-lag, från unika namn
    for r in rows.values():
        hit = by_full.get(_norm(r["name"]), [])
        if len(hit) == 1:
            votes.setdefault(r["team"], {}).setdefault(D.club[hit[0]], 0)
            votes[r["team"]][D.club[hit[0]]] += 1
    team_map = {t: max(v, key=v.get) for t, v in votes.items()}
    out, unmatched = {}, []
    for pid, r in rows.items():
        t = team_map.get(r["team"])
        n = _norm(r["name"])
        toks = n.split()
        cands = [i for i in D.players if t is None or D.club[i] == t]
        tiers = ([i for i in cands if full(i) == n], [i for i in cands if _norm(D.players[i]["web_name"]) == n],
                 [i for i in cands if toks and full(i).split()[-1:] == toks[-1:] and full(i).split()[:1] == toks[:1]],
                 [i for i in cands if toks and t is not None and (full(i).split()[-1:] == toks[-1:]
                                                                   or _norm(D.players[i]["web_name"]).split()[-1:] == toks[-1:])])
        hit = None
        for tier in tiers:
            if len(tier) == 1:
                hit = tier[0]
                break
            if len(tier) > 1:
                break
        if hit is None or hit in out:
            unmatched.append(f'{r["name"]} ({r["team"]})')
            continue
        out[hit] = {"st_id": pid, "minutes": r["minutes"], "games": r["games"],
                    "xg": r.get("xg"), "xa": r.get("xa")}      # None = utanför topp 100 för fältet
    D.st_unmatched = unmatched
    return out


# ----------------------------------------------------------------------- FPL Cat (fplcat.com)
FC_URL = "https://fplcat.com/api/v1/partner/projections"     # med nyckel: 6 omgångar
FC_FREE = "https://fplcat.com/api/v1/projections"            # utan nyckel: nästa omgång
FC_MIN_AGE = 15 * 60      # villkor 3: hämta högst var 5:e-15:e minut och visa vår kopia. Vi väntar 15 min
FC_CREDIT = 'Projections: <a href="https://fplcat.com">FPL Cat model</a>'   # villkor 1: krävs där siffrorna publiceras


def fplcat_key():
    """FPLCAT_API_KEY från miljön (GitHub-hemlighet) eller .env.local bredvid skriptet. Skrivs aldrig på sidan."""
    k = os.environ.get("FPLCAT_API_KEY", "").strip()
    fp = os.path.join(HERE, ".env.local")
    if not k and os.path.isfile(fp):
        try:
            with open(fp, encoding="utf-8") as fh:
                for line in fh:
                    name, _, val = line.strip().partition("=")
                    if name.strip() == "FPLCAT_API_KEY":
                        k = val.strip().strip('"').strip("'")
        except OSError:
            k = ""
    return k


def _fc_parse(d, keyed):
    """{spelare: {omgång: {...}}} ur API-svaret. Null betyder okänt, inte 0 (dokumentationen)."""
    out = {}
    for p in d.get("players") or []:
        try:
            i = int(p["id"])
        except (KeyError, TypeError, ValueError):
            continue
        gws = p.get("gameweeks") if keyed else [dict(p, gameweek=d.get("gameweek"))]
        for g in gws or []:
            if g.get("gameweek") is None:
                continue
            out.setdefault(i, {})[int(g["gameweek"])] = {
                k: g.get(k) for k in ("xp", "expected_minutes", "play_chance", "start_chance", "p_haul", "p_blank",
                                      "xp_q10", "xp_q90", "fixtures")}
    return out


def load_fplcat(D):
    """FPL Cat-modellens prognoser (fplcat.com): xP, minuter, startchans och P10-P90 per spelare och omgång.
    Hämtas bara här i Python (API:t tillåter inga anrop från webbläsare) och sparas i data/raw i minst 15 minuter.
    Spelarna har FPL:s element-id. Visas bredvid vår modell och vägs INTE in i xP (inte prövat i backtest)."""
    D.fcat, D.fcat_ok, D.fcat_meta = {}, False, {}
    if not getattr(D, "use_fcat", True):
        src_log("FPL Cat", "av", note="avstängt i inställningarna")
        return
    key = fplcat_key()
    keyed = bool(key)
    os.makedirs(CACHE, exist_ok=True)
    fp = os.path.join(CACHE, "fplcat_projections.json")
    data, ts, stale = None, None, False
    if os.path.exists(fp):
        try:
            with open(fp, encoding="utf-8") as fh:
                data = json.load(fh)
            ts = os.path.getmtime(fp)
        except ValueError:
            data = None
    fresh = data is not None and ts and time.time() - ts < FC_MIN_AGE and data.get("_keyed") == keyed
    if os.environ.get("FPL_MOCK"):
        if data is None:
            src_log("FPL Cat", "av", note="testläge utan sparad kopia")
            return
        src_log("FPL Cat", "mock", ts)
    elif fresh:
        src_log("FPL Cat", "cache", ts)
    else:
        print("Hämtar FPL Cat ...")
        fb_note = ""

        def _fc_get(url, auth):
            req = urllib.request.Request(url, headers=dict(
                {"User-Agent": UA, "Accept": "application/json"}, **({"Authorization": f"Bearer {key}"} if auth else {})))
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read().decode("utf-8"))
        try:
            try:
                new = _fc_get(FC_URL if keyed else FC_FREE, keyed)
            except urllib.error.HTTPError as e0:
                if not (keyed and e0.code == 403):      # 403 med nyckel = Pro/provperiod slut: visa gratisversionen i stället
                    raise
                new = _fc_get(FC_FREE, False)
                keyed = False
                fb_note = "Pro-provperioden har tagit slut, visar gratisversionen (en omgång)"
            new["_keyed"] = keyed
            with open(fp, "w", encoding="utf-8") as fh:
                json.dump(new, fh)
            data, ts = new, time.time()
            src_log("FPL Cat", "ok", ts, note=fb_note or None)
        except Exception as e:  # noqa: BLE001 - källan får aldrig stoppa körningen
            note = _err_txt(e)
            if isinstance(e, urllib.error.HTTPError):
                note = {401: "nyckeln saknas eller är okänd (HTTP 401)", 403: "nyckeln är spärrad eller Pro har gått ut (HTTP 403)",
                        429: "över dagens gräns (HTTP 429)", 503: "tillfälligt fel hos FPL Cat (HTTP 503)"}.get(e.code, note)
            print(f"  ! FPL Cat svarade inte ({note}) - fortsätter utan")
            first = min((g for v in _fc_parse(data, data.get("_keyed", keyed)).values() for g in v), default=None) \
                if data is not None else None
            if data is None or (D.gws and first != D.gws[0]):
                src_log("FPL Cat", "fel", note=note + (f"; sparad kopia gäller GW{first}, används inte" if data else ""))
                return
            stale = True
            src_log("FPL Cat", "gammal", ts, note=f"{note}; visar kopian från {sv_dag(datetime.fromtimestamp(ts, timezone.utc), True)}")
    fc = _fc_parse(data, data.get("_keyed", keyed))
    first = min((g for v in fc.values() for g in v), default=None)
    if first is not None and D.gws and first != D.gws[0]:        # kopian gäller en annan omgång: används inte
        src_log("FPL Cat", "fel", note=f"kopian gäller GW{first}, nästa omgång är GW{D.gws[0]}")
        return
    D.fcat = {i: v for i, v in fc.items() if i in D.players}
    D.fcat_ok = bool(D.fcat)
    D.fcat_meta = {"computed_at": data.get("computed_at"), "keyed": bool(data.get("_keyed")), "stale": stale,
                   "gws": sorted({g for v in D.fcat.values() for g in v})}
    print(f"  FPL Cat: {len(D.fcat)} spelare, GW{', GW'.join(str(g) for g in D.fcat_meta['gws'])}"
          + ("" if D.fcat_meta["keyed"] else " (utan nyckel: bara nästa omgång)"))


# ----------------------------------------------------------------------- öppna prognoser från GitHub
# Två andra modeller som ger flera omgångar framåt. De vägs ihop med egen xP i blend_models och visas var för sig.

ALT_CORE_URL = DEFAULT_URLS["prog_core"]
ALT_PLCAT_URL = DEFAULT_URLS["prog_plcat"]
ALT_PLCAT_MANIFEST = DEFAULT_URLS["prog_plcat_manifest"]
ALT_NAME = {"core": "Core-prognos", "plcat": "pl-catalogue"}
ALT_CREDIT = {"core": 'Core-prognos: <a href="https://github.com/cooperoliver-py/FPL-Core-Insights">cooperoliver-py/FPL-Core-Insights</a>',
              "plcat": 'pl-catalogue: <a href="https://github.com/oladeeayo/pl-catalogue">oladeeayo/pl-catalogue</a>'}
ALT_MAX_DAYS = {"core": 4, "plcat": 10}      # äldre än så = "gammal kopia" (uppdateras dagligen resp. varje vecka)
ALT_MIN_MATCH = 0.8                          # minst så stor andel av raderna måste stämma med FPL:s spelare


def _num(x):
    """Tal eller None (tomt, text, nan och oändligt = okänt, aldrig 0)."""
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def _alt_parse_core(D, rows):
    """Core-prognos: en rad per spelare, kolumner GW{n}_predicted_points. Spelaren kontrolleras mot FPL:s code."""
    out, ok, n = {}, 0, 0
    for r in rows:
        pid = _num(r.get("player_id"))
        if pid is None:
            continue
        n += 1
        p = D.players.get(int(pid))
        if not p or _num(r.get("player_code")) != p.get("code"):
            continue
        ok += 1
        v = {}
        for k, x in r.items():
            m = re.match(r"GW(\d+)_predicted_points$", k or "")
            if m and _num(x) is not None:
                v[int(m.group(1))] = _num(x)
        if v:
            out[int(pid)] = v
    return out, (ok / n if n else 0.0), (rows[0].get("forecast_created_at") if rows else None)


def _alt_parse_plcat(D, rows):
    """pl-catalogue: en rad per spelare och match (dubbelomgång = två rader som summeras).
    Id:t kontrolleras mot namnet i FPL. Rader för omgångar utanför planperioden hoppas över."""
    out, ok, n, gws = {}, 0, 0, set(D.gws)
    for r in rows:
        g, pid, x = _num(r.get("gw")), _num(r.get("element")), _num(r.get("xp"))
        if g is None or pid is None or x is None or int(g) not in gws:
            continue
        n += 1
        p = D.players.get(int(pid))
        if not p or (r.get("name") or "").strip() != (p.get("web_name") or "").strip():
            continue
        ok += 1
        v = out.setdefault(int(pid), {})
        v[int(g)] = v.get(int(g), 0.0) + x
    return out, (ok / n if n else 0.0), None


def load_alt(D):
    """Hämtar de öppna prognoserna. Varje källa för sig: faller den ena bort visas den andra ändå."""
    D.alt, D.alt_meta = {}, {}
    if not getattr(D, "use_alt", True):
        for nm in ALT_NAME.values():
            src_log(nm, "av")
        return
    first = D.deadlines.get(1)
    season = f"{first.year}-{(first.year + 1) % 100:02d}" if first else ""
    now = datetime.now(timezone.utc)
    for key, url, parse in (("core", ALT_CORE_URL, _alt_parse_core), ("plcat", ALT_PLCAT_URL, _alt_parse_plcat)):
        nm = ALT_NAME[key]
        try:
            rows = fetch_csv(url.format(season=season), f"prog_{key}.csv")
            if not rows:
                if src_status(nm) != "fel":
                    src_log(nm, "fel", note="filen saknas eller är tom")
                continue
            vals, share, created = parse(D, rows)
            if share < ALT_MIN_MATCH:
                raise ValueError(f"bara {100 * share:.0f} % av raderna stämmer med FPL:s spelare, används inte")
            if key == "plcat":
                created = _alt_manifest_time(ALT_PLCAT_MANIFEST.format(season=season))
            vals = {i: {g: x for g, x in v.items() if g in D.gws} for i, v in vals.items()}
            vals = {i: v for i, v in vals.items() if v}
            gws = sorted({g for v in vals.values() for g in v})
            if not gws or gws[0] != D.gws[0]:
                raise ValueError(f"saknar prognos för GW{D.gws[0]}, används inte")
            ct = parse_time(created or "")
            if ct and (now - ct).total_seconds() > ALT_MAX_DAYS[key] * 86400:
                src_log(nm, "gammal", note=f"prognosen gjordes {sv_dag(ct, True)}")
            D.alt[key] = vals
            D.alt_meta[key] = {"gws": gws, "created": created}
            print(f"  {nm}: {len(vals)} spelare, GW{gws[0]}–{gws[-1]}")
        except Exception as e:
            SOURCES.pop(nm, None)
            src_log(nm, "fel", note=str(e)[:140] if isinstance(e, ValueError) else _err_txt(e))


def _alt_manifest_time(url):
    """När pl-catalogue byggdes senast (manifest.json). None om det inte går att läsa: tiden är då okänd."""
    fp = os.path.join(CACHE, "prog_plcat_manifest.json")
    try:
        if NET["down"]:
            raise OSError("inget nät")
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=20) as r:
            txt = r.read().decode("utf-8")
        json.loads(txt)
        with open(fp, "w", encoding="utf-8") as fh:
            fh.write(txt)
    except Exception:
        if not os.path.exists(fp):
            return None
    try:
        with open(fp, encoding="utf-8") as fh:
            d = json.load(fh)
        return next((str(d[k]) for k in ("exported_at", "generated_at", "export_timestamp", "created_at", "timestamp") if d.get(k)), None)
    except Exception:
        return None


# Vikter för den samlade prognosen per steg framåt (1 = nästa omgång) och vilka andra modeller som finns.
# Mätta med tools/samlad.py på 2026-27: valda på de tidiga omgångarna, prövade på de senare (data/processed/samlad.json).
# Resten upp till 1 är egen modell. Steg 4 är mitt emellan 3 och 5, steg 6 och framåt är som 5 (antaganden, inte mätta).
BLEND = {
    1: {("core", "fplcat"): {"core": 0.20, "fplcat": 0.50}, ("core",): {"core": 0.55}, ("fplcat",): {"fplcat": 0.60},
        ("plcat",): {"plcat": 0.10}},
    2: {("core",): {"core": 0.45}, ("plcat",): {"plcat": 0.10}},
    3: {("core", "plcat"): {"core": 0.25, "plcat": 0.20}, ("core",): {"core": 0.30}, ("plcat",): {"plcat": 0.25}},
    4: {("core", "plcat"): {"core": 0.20, "plcat": 0.30}, ("core",): {"core": 0.30}, ("plcat",): {"plcat": 0.35}},
    5: {("core", "plcat"): {"core": 0.20, "plcat": 0.35}, ("core",): {"core": 0.30}, ("plcat",): {"plcat": 0.40}},
}


def blend_w(step, have):
    """Vikterna för de andra modellerna i steget, utifrån vilka som har en prognos för spelaren. Tomt = bara egen modell."""
    tab = BLEND[min(step, max(BLEND))]
    fit = [k for k in tab if set(k) <= set(have)]
    return tab[max(fit, key=len)] if fit else {}


def blend_models(D):
    """Samlad xP: egen modell vägd med de andra modellerna. Egen xP finns kvar i D.xp_ours.
    En gammal kopia vägs inte in. Spelare utan match eller som inte kan spela behåller 0: de andra modellerna kan
    vara gjorda före den senaste skadenyheten."""
    if not hasattr(D, "xp_ours"):
        D.xp_ours = {gw: dict(v) for gw, v in D.xp.items()}
    D.blend_n = {}
    mods = {k: v for k, nm, v in alt_models(D, own=False) if src_status(nm) != "gammal"}
    if not mods:
        return
    for step, gw in enumerate(D.gws, 1):
        for i, x in D.xp[gw].items():
            if not D.fix[D.club[i]][gw] or D.parts[gw].get(i, {}).get("_avail", 1.0) <= 0:
                continue
            w = blend_w(step, [k for k, v in mods.items() if gw in v.get(i, {})])
            if w:
                D.xp[gw][i] = round((1 - sum(w.values())) * x + sum(wk * mods[k][i][gw] for k, wk in w.items()), 3)
                D.blend_n[gw] = D.blend_n.get(gw, 0) + 1
    D.xp_h = {i: sum(D.xp[gw][i] for gw in D.gws) for i in D.players}
    print("  Samlad prognos: egen modell + " + ", ".join(nm for k, nm, _ in alt_models(D, own=False) if k in mods))


def alt_models(D, own=True):
    """Modellerna i körningen var för sig: [(nyckel, namn, {spelare: {omgång: xP}})]. own: ta med vår egen först."""
    out = []
    if own and getattr(D, "xp_ours", None):
        v = {}
        for g, t in D.xp_ours.items():
            for i, x in t.items():
                v.setdefault(i, {})[g] = x
        out.append(("egen", "Egen", v))
    out += [(k, ALT_NAME[k], D.alt[k]) for k in ALT_NAME if (getattr(D, "alt", None) or {}).get(k)]
    if getattr(D, "fcat_ok", False):
        out.append(("fplcat", "FPL Cat", {i: {g: x["xp"] for g, x in v.items() if x.get("xp") is not None}
                                          for i, v in D.fcat.items()}))
    return out


def alt_credits(D):
    """Källhänvisningar för de modeller som visas (FPL Cat:s är ett villkor)."""
    c = [ALT_CREDIT[k] for k in ALT_NAME if (getattr(D, "alt", None) or {}).get(k)]
    return " · ".join(c + ([FC_CREDIT] if getattr(D, "fcat_ok", False) else []))


def second_opinion(D, o, i):
    """Vad varje modell säger om ett byte: [(namn, skillnad i xP in − ut, första omg., sista omg.)].
    Bara omgångar där modellen har båda spelarna räknas."""
    out = []
    for _, nm, v in alt_models(D):
        a, b = v.get(o) or {}, v.get(i) or {}
        gws = [g for g in D.gws if g in a and g in b]
        if gws:
            out.append((nm, sum(b[g] - a[g] for g in gws), gws[0], gws[-1]))
    return out


def opinion_html(D, o, i):
    """En rad: hur många av modellerna som tycker att bytet är bra."""
    ops = second_opinion(D, o, i)
    if len(ops) < 2:
        return ""
    yes = sum(1 for x in ops if x[1] > 0)
    cls = "t-ok" if yes == len(ops) else "t-bad" if 2 * yes < len(ops) else "t-warn"
    return f'<span class="tag {cls}">{yes} av {len(ops)} modeller håller med</span>'


def opinion_text(D, o, i):
    """Samma sak med siffror, till listan under Därför."""
    ops = second_opinion(D, o, i)
    if len(ops) < 2:
        return []
    return ["xP för bytet per modell: " + ", ".join(f"{nm} {d:+.1f}".replace(".", ",") + f" (GW{a}{f'–{b}' if b != a else ''})" for nm, d, a, b in ops)]


def us_rates(D, i):
    """xGChain och xGBuildup per 90 från Understat (None om data saknas eller under 90 min)."""
    u = getattr(D, "us", {}).get(i)
    if not u or u["time"] < 90:
        return None
    m90 = u["time"] / 90
    return {"chain90": u["xGChain"] / m90, "build90": u["xGBuildup"] / m90, "npxg90": u["npxG"] / m90,
            "xa90": u["xA"] / m90, "kp90": u["key_passes"] / m90}


def strength_prior(D):
    """FPL:s egna lagstyrka som utgångsläge (hjälper uppflyttade lag tidigt). Anfall/försvar används om de finns,
    annars den samlade styrkan (1-5). Normaliserat mot ligasnittet."""
    T = D.teams.values()
    att = {t["id"]: f(t.get("strength_attack_home")) + f(t.get("strength_attack_away")) for t in T}
    dfn = {t["id"]: f(t.get("strength_defence_home")) + f(t.get("strength_defence_away")) for t in T}
    if all(v > 0 for v in att.values()) and all(v > 0 for v in dfn.values()):
        ma, md = sum(att.values()) / len(att), sum(dfn.values()) / len(dfn)
        return {t: ((att[t] / ma) ** 1.5, (md / dfn[t]) ** 1.5) for t in att}   # ^1,5 sprider ut FPL:s skala. Antagande
    ov = {t["id"]: (f(t.get("strength_overall_home")) + f(t.get("strength_overall_away"))) / 2 for t in T}
    if not any(ov.values()):
        return {t: (1.0, 1.0) for t in ov}
    m = sum(ov.values()) / len(ov)
    # 12 % per steg i FPL:s samlade styrka (1-5). Antagande, bara utgångsläge som krymps bort när matcher spelas
    return {t: (clamp(1 + 0.12 * (v - m), 0.6, 1.5), clamp(1 - 0.12 * (v - m), 0.6, 1.5)) for t, v in ov.items()}


def team_ratings(D):
    """Anfall/försvar per lag från egen xG (senaste omgångarna) och mål (hela säsongen)."""
    team_xg = {}
    for gw, stats in D.live.items():
        tx = {}
        for i, s in stats.items():
            if i in D.club:
                tx[D.club[i]] = tx.get(D.club[i], 0.0) + f(s.get("expected_goals"))
        team_xg[gw] = tx
    acc = {t: {"gf": 0.0, "ga": 0.0, "n": 0.0, "xf": 0.0, "xa": 0.0, "nx": 0.0} for t in D.teams}
    home_g = away_g = 0.0
    for fx in D.finished_fx:
        ev = fx["event"]
        w = DECAY_TEAM ** max(0, D.last_done - ev)
        h, a = fx["team_h"], fx["team_a"]
        hs, as_ = f(fx.get("team_h_score")), f(fx.get("team_a_score"))
        home_g += hs
        away_g += as_
        for t, o, gf, ga in ((h, a, hs, as_), (a, h, as_, hs)):
            acc[t]["gf"] += w * gf
            acc[t]["ga"] += w * ga
            acc[t]["n"] += w
            if ev in team_xg:
                ct = D.team_fx_count.get((t, ev), 1)
                co = D.team_fx_count.get((o, ev), 1)
                acc[t]["xf"] += w * team_xg[ev].get(t, 0.0) / ct
                acc[t]["xa"] += w * team_xg[ev].get(o, 0.0) / co
                acc[t]["nx"] += w
    n = sum(a["n"] for a in acc.values())
    nx = sum(a["nx"] for a in acc.values())
    D.has_ratings = n > 0
    if not D.has_ratings:
        D.mu, D.home = 1.4, 1.1
        pr = strength_prior(D)
        D.att = {t: pr[t][0] for t in D.teams}
        D.dfn = {t: pr[t][1] for t in D.teams}
        D.has_ratings = any(v != (1.0, 1.0) for v in pr.values())
        return
    mu_g = sum(a["gf"] for a in acc.values()) / n
    mu_x = sum(a["xf"] for a in acc.values()) / nx if nx else mu_g
    D.mu = mu_g
    D.mu_x = mu_x
    ratio = home_g / away_g if away_g else 1.2
    D.home = clamp(math.sqrt(ratio), 1.0, 1.2)   # hemmafördel från säsongens mål (roten delas på för och emot)
    D.att, D.dfn = {}, {}
    prior = strength_prior(D)
    for t, a in acc.items():
        if a["n"] == 0:
            D.att[t], D.dfn[t] = prior[t]
            continue
        att_g = (a["gf"] / a["n"]) / mu_g
        def_g = (a["ga"] / a["n"]) / mu_g
        if a["nx"] > 0 and mu_x > 0:
            # TEAM_XG_W (65 % xG): prövad i backtest 2025-26 (0,5/0,8/1,0 inte bättre), se BACKTEST.md
            att = TEAM_XG_W * (a["xf"] / a["nx"]) / mu_x + (1 - TEAM_XG_W) * att_g
            dfn = TEAM_XG_W * (a["xa"] / a["nx"]) / mu_x + (1 - TEAM_XG_W) * def_g
        else:
            att, dfn = att_g, def_g
        k = 3.0  # krymp mot FPL:s egen bedömning av laget (1-5), eller mot snittet om den saknas
        pa, pd = prior[t]
        D.att[t] = (a["n"] * att + k * pa) / (a["n"] + k)
        D.dfn[t] = (a["n"] * dfn + k * pd) / (a["n"] + k)


def fixture_lambdas(D, team, opp, home, diff):
    """(förväntade mål för, emot, anfallsfaktor mot lagets snitt, försvarsfaktor mot lagets snitt)."""
    if D.has_ratings and TEAM_SOURCE != "fdr":
        hm = D.home if home else 1 / D.home
        lam_for = D.mu * D.att[team] * D.dfn[opp] * hm
        lam_ag = D.mu * D.att[opp] * D.dfn[team] / hm
        am, dm = D.dfn[opp] * hm, D.att[opp] / hm
    else:
        # FPL:s svårighet 1-5 (reserv när lagstyrka saknas, eller TEAM_SOURCE = "fdr"). Lutning prövad i tools/backtest.py
        m = 1 + FDR_SLOPE * (3 - diff)
        hm = 1.08 if home else 0.93
        mu = getattr(D, "mu", 1.4) if D.has_ratings else 1.4
        lam_for, lam_ag, am, dm = mu * m * hm, mu / (m * hm), m * hm, 1 / (m * hm)
    odds = getattr(D, "sp_odds", None)
    if odds:
        fid = D.fx_id.get((team, opp) if home else (opp, team))
        o = odds.get(fid)
        if o and o[0] > 0 and o[1] > 0:
            of, oa = (o[0], o[1]) if home else (o[1], o[0])
            nf = (1 - SP_ODDS_W) * lam_for + SP_ODDS_W * of
            na = (1 - SP_ODDS_W) * lam_ag + SP_ODDS_W * oa
            am, dm = am * nf / lam_for, dm * na / lam_ag
            lam_for, lam_ag = nf, na
    return lam_for, lam_ag, am, dm

# ======================================================================= spelarstatistik


HIST_MIN = 450        # under så många minuter i år: använd förra säsongen som utgångsläge
HIST_KEYS = {"expected_goals": "expected_goals", "expected_assists": "expected_assists", "goals_scored": "goals_scored",
             "assists": "assists", "bonus": "bonus", "saves": "saves", "yellow_cards": "yellow_cards",
             "defensive_contribution": "defensive_contribution", "bps": "bps"}


def load_history(D):
    """Förra säsongen (element-summary) för spelare med lite speltid i år och för nyförvärv (sparas 24 h).
    Nyförvärv: startandel, minuter och takt per 90 från förra säsongen, gamla klubben i år och lagstyrkan."""
    D.hist_prior, D.hist_start, D.mover_old = {}, {}, {}
    join_gws(D)
    ids = [i for i, p in D.players.items() if (f(p.get("minutes")) < HIST_MIN
           and (i in D.squad or p["now_cost"] >= 55 or f(p.get("selected_by_percent")) >= 1.0)) or i in D.join]
    if not ids:
        return
    print(f"Hämtar förra säsongen för {len(ids)} spelare med lite speltid eller ny klubb ...")
    got = fetch_many([f"element-summary/{i}/" for i in ids], max_age=86400)
    prev = prev_season_name(D)
    fx_by_id = {fx["id"]: fx for fx in D.finished_fx if "id" in fx}
    for i in ids:
        d = got.get(f"element-summary/{i}/")
        past = (d or {}).get("history_past") or []
        if i in D.join:
            for r in (d or {}).get("history") or []:         # gamla klubben i år: matcher före bytet
                fx = fx_by_id.get(r.get("fixture"))
                if fx and r.get("round", 99) < D.join[i] and f(r.get("minutes")) > 0:
                    D.mover_old[i] = fx["team_h"] if r.get("was_home") else fx["team_a"]
            last = past[-1] if past else None
            if last and last.get("season_name") == prev:    # bara förra säsongen räknas (äldre = saknas)
                D.hist_start[i] = hist_entry(last, n_games(D))
            continue
        if not past:
            continue
        last = past[-1]
        mins = f(last.get("minutes"))
        if mins < 900:
            continue
        D.hist_prior[i] = {k: 90 * f(last.get(src)) / mins for k, src in HIST_KEYS.items()}
    if D.join:
        safe(load_prev_teams, D)
        nh = sum(1 for i in D.join if i in D.hist_start)
        print(f"  Nyförvärv: {len(D.join)} spelare har kommit efter säsongsstarten, {nh} med förra säsongen i PL")


def hist_entry(row, games):
    """Förra säsongen för ett nyförvärv: starter, minuter, takt per 90 (från 450 min) och spelarkoden."""
    mins = f(row.get("minutes"))
    return {"starts": f(row.get("starts")), "minutes": mins, "games": games, "code": row.get("element_code"),
            "r90": {k: 90 * f(row.get(src)) / mins for k, src in HIST_KEYS.items()} if mins >= 450 else None}


def n_games(D):
    """Ligamatcher per lag och säsong: en per omgång i FPL (38 i Premier League)."""
    return getattr(D, "last_gw", None) or 38


def prev_season_name(D):
    """Förra säsongens namn som i FPL:s history_past, t.ex. '2025/26'."""
    first = (getattr(D, "deadlines", None) or {}).get(1)
    return f"{first.year - 1}/{str(first.year)[2:]}" if first else ""


def price_band(cost):
    return next((k for k, (lo, hi) in enumerate(PRICE_BANDS) if lo <= cost < hi), len(PRICE_BANDS) - 1)


def join_gws(D):
    """D.join: {spelare: första omgången för den nuvarande klubben} för spelare som kom efter säsongsstarten,
    enligt FPL:s team_join_date (efter deadline i GW1). Övriga saknas i D.join."""
    D.join = {}
    if not NEW_PLAYERS:
        return
    dl = sorted((gw, t) for gw, t in (getattr(D, "deadlines", None) or {}).items() if t)
    if not dl:
        return
    for i, p in D.players.items():
        jd = parse_time(str(p.get("team_join_date") or "")[:10] + "T00:00:00")
        if not jd or jd <= dl[0][1]:
            continue
        gw = next((g for g, t in dl if t > jd), None)
        if gw:
            D.join[i] = gw


VAASTAV_BASE = "https://raw.githubusercontent.com/vaastav/Fantasy-Premier-League/master/data/{season}/{file}"


def load_prev_teams(D):
    """Förra säsongens klubb per spelarkod och lagens anfallsstyrka (mål per match mot ligasnittet), ur vaastav
    (MIT). Bara för nyförvärvens lagjustering: saknas källan räknas xG/xA-takten utan justering."""
    D.prev_team, D.prev_rel = {}, {}
    first = D.deadlines.get(1)
    if not first:
        return
    season = f"{first.year - 1}-{str(first.year)[2:]}"
    rows = {k: fetch_csv(VAASTAV_BASE.format(season=season, file=f"{k}.csv"), f"vaastav_{k}_{season}.csv", permanent=True)
            for k in ("teams", "players_raw", "fixtures")}
    if not all(rows.values()):
        src_log("vaastav", "fel", note=f"förra säsongen ({season}) saknas: nyförvärvens takt justeras inte för lagstyrka")
        return
    code = {r["id"]: r.get("code") for r in rows["teams"]}
    for r in rows["players_raw"]:
        if r.get("code") and code.get(r.get("team")):
            D.prev_team[int(f(r["code"]))] = int(f(code[r["team"]]))
    gf, n = {}, {}
    for r in rows["fixtures"]:
        if str(r.get("finished")) != "True" or r.get("team_h_score") in (None, ""):
            continue
        for t, g in ((r["team_h"], r["team_h_score"]), (r["team_a"], r["team_a_score"])):
            c = code.get(t)
            if c:
                gf[c] = gf.get(c, 0.0) + f(g)
                n[c] = n.get(c, 0) + 1
    if n:
        mu = sum(gf.values()) / sum(n.values())
        D.prev_rel = {int(f(c)): (gf[c] / n[c]) / mu for c in n if mu > 0}
    src_log("vaastav", "ok", time.time(), note=f"förra säsongen {season}")


ATT_KEYS = ("expected_goals", "expected_assists", "goals_scored", "assists")


def new_team_factors(D, i):
    """(faktor för förra säsongens takt, faktor för årets matcher i gamla klubben): nya lagets anfallsstyrka
    mot gamla lagets, upphöjt till NEW_TEAM_EXP och begränsat till 0,67-1,5. 1 när gamla laget är okänt."""
    team = D.club[i]
    lim = lambda x: clamp(x ** NEW_TEAM_EXP, 0.67, 1.5) if x > 0 else 1.0
    att = getattr(D, "att", {}) or {}
    tf_prev = tf_now = 1.0
    hs = getattr(D, "hist_start", {}).get(i)
    rel = getattr(D, "prev_rel", {}) or {}
    if hs and hs.get("code") is not None:
        old = (getattr(D, "prev_team", {}) or {}).get(hs["code"])
        new = D.teams.get(team, {}).get("code")
        if old is not None and old != new and rel.get(old):
            r_new = rel.get(new) or att.get(team)          # uppflyttat lag: årets styrka (samma skala, snitt 1)
            if r_new:
                tf_prev = lim(r_new / rel[old])
    old_now = getattr(D, "mover_old", {}).get(i)
    if old_now is not None and old_now != team and att.get(old_now) and att.get(team):
        tf_now = lim(att[team] / att[old_now])
    return tf_prev, tf_now


def player_features(D):
    """Speltid och takt per 90 min, viktat mot senaste matcherna och krympt mot positionssnittet."""
    keys = ["expected_goals", "expected_assists", "goals_scored", "assists", "bonus", "saves",
            "yellow_cards", "red_cards", "defensive_contribution", "minutes", "bps", "expected_goals_conceded"]
    # fälten finns de i API-svaret? annars dagens beräkning
    live_rows = [s for st in D.live.values() for s in st.values()][:200]
    has = {k: any(k in p for p in D.players.values()) and (not live_rows or any(k in s for s in live_rows))
           for k in ("bps", "expected_goals_conceded")}
    if not has["bps"]:
        print("  ! fältet bps saknas i FPL:s data - bonus räknas som tidigare (bonus per 90)")
    if not has["expected_goals_conceded"]:
        print("  ! fältet expected_goals_conceded saknas - nollchans räknas bara från lagets försvar")
    use_us = bool(getattr(D, "us_ok", False))
    if not use_us and W_US > 0:
        print("  ! Understat saknas - mål-takten bygger på 100 % FPL:s expected_goals")
    D.us_missing = []
    D.xgc_note = has
    # positionssnitt (för krympning) från säsongens totaler
    prior = {}
    for pos in POS_NAME:
        ps = [p for i, p in D.players.items() if D.pos[i] == pos and f(p.get("minutes")) >= 450]
        mins = sum(f(p.get("minutes")) for p in ps) or 1.0
        # PRIOR_SCALE (0,75): snittet för ordinarie överskattar en okänd spelare. Prövad i backtest: 1,0 bara 0,13 % bättre, behålls
        prior[pos] = {k: PRIOR_SCALE * 90 * sum(f(p.get(k)) for p in ps) / mins for k in keys if k != "minutes"}
    dc_prior = {}
    for pos in POS_NAME:
        hit = tot = 0
        for gw, stats in D.live.items():
            for i, s in stats.items():
                if D.pos.get(i) == pos and s.get("starts", 0) == 1 and D.team_fx_count.get((D.club[i], gw)) == 1:
                    tot += 1
                    hit += f(s.get("defensive_contribution")) >= DC_THRESHOLD.get(pos, 99)
        dc_prior[pos] = hit / tot if tot else 0.0
    D.prior = prior
    box = {pos: [] for pos in POS_NAME}
    for i in D.players:
        cr = core_rates(D, i)
        if cr and cr["min"] >= 450:
            box[D.pos[i]].append(cr["box90"])
    box_mean = {pos: (sum(v) / len(v) if v else 0.0) for pos, v in box.items()}
    join = getattr(D, "join", {}) if NEW_PLAYERS else {}
    # nyförvärv: nivån per position och prisklass (startandel för alla som varit i klubben hela säsongen,
    # takt per 90 för dem med minst 450 min)
    lvl, band_rates = {}, {}
    for i, p in D.players.items():
        if i in join:
            continue
        key = (D.pos[i], price_band(D.cost[i]))
        tp = D.team_played.get(D.club[i], 0)
        if tp > 0:
            lvl.setdefault(key, []).append(clamp(f(p.get("starts")) / tp, 0, 1))
        if f(p.get("minutes")) >= 450:
            br = band_rates.setdefault(key, {k: 0.0 for k in keys})
            for k in keys:
                br[k] += f(p.get(k))
    lvl = {k: sum(v) / len(v) for k, v in lvl.items()}
    band_rates = {k: {kk: 90 * vv / v["minutes"] for kk, vv in v.items() if kk != "minutes"}
                  for k, v in band_rates.items() if v["minutes"] > 0}
    D.newbie = {}
    D.feat = {}
    for i, p in D.players.items():
        pos, team = D.pos[i], D.club[i]
        W = {k: 0.0 for k in keys}
        raw = {k: 0.0 for k in keys}
        w_tm = w_st = w_sub = w_subopp = 0.0
        sm = sn = 0.0        # minuter per start
        s60 = s60n = 0.0     # andel starter med 60+ min
        dch = dcn = 0.0      # defensiva bidrag över tröskeln, per start
        recent_min = []
        jg = join.get(i)
        tf_prev, tf_now = new_team_factors(D, i) if jg else (1.0, 1.0)
        for gw in D.live_gws:
            tm = D.team_fx_count.get((team, gw), 0)
            s = D.live.get(gw, {}).get(i)
            if jg and gw < jg:       # nyförvärv före bytet: takten räknas (gamla klubben, lagjusterad), inte startchansen
                if s:
                    w = DECAY_PLAYER ** max(0, D.last_done - gw)
                    for k in keys:
                        W[k] += w * f(s.get(k)) * (tf_now if k in ATT_KEYS else 1.0)
                        raw[k] += f(s.get(k))
                continue
            if tm == 0:
                continue
            w = DECAY_PLAYER ** max(0, D.last_done - gw)
            ws = DECAY_START ** max(0, D.last_done - gw)
            st = f(s.get("starts")) if s else 0.0
            mins = f(s.get("minutes")) if s else 0.0
            recent_min.append(int(mins))
            w_tm += ws * tm
            w_st += ws * st
            if s:
                for k in keys:
                    W[k] += w * f(s.get(k))
                    raw[k] += f(s.get(k))
            if tm - st > 0:
                w_subopp += w * (tm - st)
                if mins > 0 and st == 0:
                    w_sub += w
            if tm == 1 and st == 1:
                sm += w * mins
                sn += w
                s60 += w * (mins >= 60)
                s60n += w
                dch += w * (f(s.get("defensive_contribution")) >= DC_THRESHOLD.get(pos, 99))
                dcn += w
        # säsongsdata äldre än fönstret
        old = {k: max(0.0, f(p.get(k)) - raw[k]) * OLDER_WEIGHT * (tf_now if jg and k in ATT_KEYS else 1.0) for k in keys}
        tp = max(1, D.team_played.get(team, 0))
        season_start = clamp(f(p.get("starts")) / tp, 0, 1)
        recent_start = w_st / w_tm if w_tm > 0 else season_start
        # START_RECENT_W (50 % senaste omgångarna): prövad i backtest 4.1 (0,75 -> 0,5 gav 0,56 % lägre valideringsfel). Tak 97 %: antagande
        pstart = clamp(START_RECENT_W * recent_start + (1 - START_RECENT_W) * season_start, 0.0, 0.97)
        hs = getattr(D, "hist_start", {}).get(i) if jg else None
        asm0 = 80.0
        if jg:
            # nyförvärv: bara klubbens matcher sedan han kom, plus en förhandsbedömning som väger NEW_K matcher:
            # förra säsongens startandel krympt mot nivån för positionen och prisklassen, annars en låg andel av nivån
            n_new = sum(c for (t, g_), c in D.team_fx_count.items() if t == team and g_ >= jg)
            since = [D.live_all[g_].get(i) or {} for g_ in getattr(D, "live_all", {}) if g_ >= jg]
            st_new = sum(f(x.get("starts")) for x in since)
            mins_new = sum(f(x.get("minutes")) for x in since)
            lv = lvl.get((pos, price_band(D.cost[i])), 0.0)
            if hs:
                prior_s = (hs["starts"] + NEW_SHRINK * lv) / (hs["games"] + NEW_SHRINK)
                if hs["starts"] > 0:
                    asm0 = clamp(hs["minutes"] / hs["starts"], 45.0, 90.0)
            else:                          # billigaste prisklassen: oftast unga spelare som flyttats upp, inte värvningar
                prior_s = NEW_LOW * lv if D.cost[i] >= NEW_LOW_COST else 0.0
            # samma vägning som för andra (senaste omgångarna mot hela tiden i klubben), sedan krympt mot bedömningen
            base = START_RECENT_W * recent_start + (1 - START_RECENT_W) * (st_new / n_new) if n_new else 0.0
            pstart = clamp((n_new * base + NEW_K * prior_s) / (n_new + NEW_K), 0.0, 0.97)
            if mins_new < HIST_MIN:
                D.newbie[i] = {"gw": jg, "matcher": n_new, "starter": int(st_new), "minuter": int(mins_new),
                               "forra": bool(hs), "prior": round(prior_s, 3)}
        elif f(p.get("minutes")) == 0:
            pstart = 0.0
        # krympning med låtsasdata (antaganden, inte prövade separat): inhopp mot 20 %, minuter per start mot 80,
        # andel starter med 60+ min mot 85 % (1,7 av 2)
        psub = (w_sub + 0.2) / (w_subopp + 1.0)
        asm = clamp((sm + asm0) / (sn + 1.0), 45.0, 90.0)
        p60 = clamp((s60 + 1.7) / (s60n + 2.0), 0.3, 0.98)
        pr = dict(prior[pos])
        cr = core_rates(D, i)
        if cr and f(p.get("minutes")) < 450 and box_mean.get(pos):   # få minuter: touches i straffområdet styr xG-priorn
            pr["expected_goals"] *= clamp(math.sqrt(cr["box90"] / box_mean[pos]), 0.6, 1.8)   # dämpat och begränsat. Antagande
        hp = getattr(D, "hist_prior", {}).get(i)
        if jg:                                   # nyförvärv: förra säsongen (lagjusterad), annars prisklassens nivå
            hp = (hs or {}).get("r90")
            if hp:
                hp = {k: v * (tf_prev if k in ATT_KEYS else 1.0) for k, v in hp.items()}
            elif band_rates.get((pos, price_band(D.cost[i]))):
                pr = dict(band_rates[(pos, price_band(D.cost[i]))])
        if hp:                                   # förra säsongen väger mer än positionssnittet
            pr.update({k: 0.85 * v for k, v in hp.items()})   # 0,85: spelare tappar ofta lite mellan säsonger. Antagande
        prior_min = PRIOR_MIN * (2 if hp else 1)
        mins90 = (W["minutes"] + old["minutes"] + prior_min) / 90.0

        def rate(k):
            return (W[k] + old[k] + pr.get(k, 0.0) * prior_min / 90.0) / mins90

        pen90 = own = 0.0
        core_ok = getattr(D, "core_ok", False)
        c = getattr(D, "core", {}).get(i)
        if c and c["minutes_played"] >= 90:                # straffar flyttas till den som tar dem nu
            own = PEN_XG * (c["penalties_scored"] + c["penalties_missed"]) / (c["minutes_played"] / 90)
        if p.get("penalties_order") == 1 and core_ok:      # bara när egna straffar dragits bort
            pen90 = PEN_XG * getattr(D, "team_pen", {}).get(team, 0.0)
        xg_fpl = max(0.0, rate("expected_goals") - own)    # FPL:s xG utan spelarens egna straffar
        xg_mix = xg_fpl
        u = getattr(D, "us", {}).get(i) if use_us else None
        if u and u.get("time", 0) >= 90:
            # Understat: npxG när straffarna läggs till separat, annars xG (som FPL:s, med straffar)
            us90 = (u["npxG"] if core_ok else u["xG"]) / (u["time"] / 90)
            wu = W_US * u["time"] / (u["time"] + PRIOR_MIN)        # få minuter: Understat väger mindre
            xg_mix = (1 - wu) * xg_fpl + wu * us90
        elif use_us and i not in D.us and f(p.get("minutes")) > 0:
            D.us_missing.append(i)
        # XG_SHARE (85 % xG): prövad i backtest, 0,7 och 1,0 inte bättre på 2025-26
        xg90 = max(0.0, XG_SHARE * (xg_mix + pen90) + (1 - XG_SHARE) * rate("goals_scored"))
        bonus90 = rate("bonus")
        if has["bps"] and W_BPS > 0:
            bonus90 = W_BPS * bps_bonus(rate("bps")) + (1 - W_BPS) * bonus90
        xgc_rel = 1.0
        if pos <= 2 and has["expected_goals_conceded"] and D.has_ratings and getattr(D, "mu_x", 0) > 0:
            on_min = W["minutes"] + old["minutes"]
            team_v = D.mu_x * D.dfn.get(team, 1.0)          # lagets förväntade insläppta xG per 90
            if on_min >= 90 and team_v > 0:
                own_v = 90 * (W["expected_goals_conceded"] + old["expected_goals_conceded"]) / on_min
                sh = min(1.0, f(p.get("minutes")) / XGC_SHRINK_MIN) if XGC_SHRINK_MIN else 1.0
                xgc_rel = clamp((sh * own_v + (1 - sh) * team_v) / team_v, 0.6, 1.5)
        xa90 = XA_SHARE * rate("expected_assists") + (1 - XA_SHARE) * rate("assists")
        D.feat[i] = {
            "pstart": pstart, "psub": psub, "asm": asm, "p60": p60,
            "xg90": xg90, "xa90": xa90, "pen90": pen90, "bonus90": bonus90, "xgc_rel": xgc_rel, "saves90": rate("saves") if pos == 1 else 0.0,
            "yc90": rate("yellow_cards"), "rc90": rate("red_cards"),
            "dc_hit": (dch + 2.0 * dc_prior.get(pos, 0.0)) / (dcn + 2.0) if pos in DC_THRESHOLD else 0.0,
            "dc90": rate("defensive_contribution"),
            # underlag i 90-minutersmatcher (egna + krympningens), för osäkerheten. Nyförvärv: förhandsdata räknas
            # bara till NEW_N90, så att fördelningen blir bredare
            "n90": (mins90 if i not in D.newbie else (D.newbie[i]["minuter"] + NEW_N90 * (90 * mins90 - D.newbie[i]["minuter"])) / 90),
            "recent_min": recent_min[-5:],
        }
    if D.us_missing:
        names = sorted(D.players[i]["web_name"] for i in D.us_missing)
        print(f"  Understat: {len(names)} spelare med speltid saknar koppling, 100 % FPL-xG för dem: "
              + ", ".join(names[:12]) + (" ..." if len(names) > 12 else ""))
        try:
            os.makedirs(CACHE, exist_ok=True)
            with open(os.path.join(CACHE, "understat_utan_xg.txt"), "w", encoding="utf-8") as fh:
                fh.write("\n".join(names) + "\n")
        except OSError:
            pass


STAT_WINDOWS = (3, 4, 5, 6)    # senaste N omgångar som laget spelat (blanka omgångar räknas inte)
STAT_FPL = ("minutes", "starts", "goals_scored", "assists", "expected_goals", "expected_assists",
            "expected_goal_involvements", "expected_goals_conceded", "goals_conceded", "clean_sheets", "saves",
            "bonus", "bps", "defensive_contribution", "tackles", "clearances_blocks_interceptions", "recoveries",
            "yellow_cards", "red_cards", "total_points")
STAT_CORE = ("total_shots", "shots_on_target", "big_chances_missed", "chances_created", "touches_opposition_box",
             "xgot", "xgot_faced", "goals_prevented", "tackles_won", "interceptions", "blocks", "clearances",
             # 4.1: fält som redan fanns i FPL-Core-Insights men inte lästes
             "xg", "xa", "core_goals", "core_assists", "touches", "final_third_passes", "accurate_crosses",
             "aerial_duels_won", "duels_won", "headed_clearances", "dribbled_past", "core_goals_conceded",
             "saves_inside_box", "high_claim", "sweeper_actions", "core_tackles")
# samma namn i FPL och FPL-Core-Insights: Core-värdet får prefix så att källorna aldrig blandas ihop
CORE_KEY = {"goals": "core_goals", "assists": "core_assists", "goals_conceded": "core_goals_conceded",
            "tackles": "core_tackles"}
ST_STAT = {"xg": "st_xg", "xa": "st_xa"}
US_STAT = {"xG": "us_xg", "npxG": "us_npxg", "xA": "us_xa", "shots": "us_shots", "key_passes": "us_key_passes",
           "xGChain": "us_xgchain", "xGBuildup": "us_xgbuildup"}
# beräknade fält: (källa de räknas från, hur)
STAT_CALC = {"npxg": ("FPL-Core-Insights", "xg − 0,76 × straffar (egna straffar dras bort)"),
             "core_xgi": ("FPL-Core-Insights", "xg + xa")}
STAT_FILE = os.path.join(CACHE, "statistik.json")
STAT_DB_VERSION = 2


def core_field(k):
    """Namnet i FPL-Core-Insights för ett statistikfält (utan prefix)."""
    rev = {v: k2 for k2, v in CORE_KEY.items()}
    return rev.get(k, k)


def field_info(D):
    """Källa, typ (observerad/beräknad) och täckning för varje fält i statistikdatabasen."""
    out = {}
    for k in STAT_FPL:
        out[k] = {"kalla": "FPL", "typ": "observerad"}
    rows = max(1, getattr(D, "core_rows", 0))
    for k in STAT_CORE:
        fill = getattr(D, "core_fill", {}).get(core_field(k), 0)
        out[k] = {"kalla": "FPL-Core-Insights", "typ": "observerad", "tackning": round(fill / rows, 3)}
    for k, (src, how) in STAT_CALC.items():
        out[k] = {"kalla": src, "typ": "beräknad", "hur": how}
    for k in US_STAT.values():
        out[k] = {"kalla": "Understat", "typ": "observerad", "obs": "bara säsongssumma (Understat har inte per omgång här)"}
    for k in ST_STAT.values():
        out[k] = {"kalla": "StrikerAPI", "typ": "observerad",
                  "obs": "säsongssumma, egen xG-modell; bara de 100 bästa per fält (API:ts gräns), övriga saknar värde"}
    return out


def build_stats(D):
    """Statistik per spelare: totalt och per 90 för senaste 3/4/5/6 omgångar, hela säsongen, hemma och borta.
    Källor: FPL event/{gw}/live (alla fält i STAT_FPL) och FPL-Core-Insights per match (STAT_CORE, npxG).
    Per 90 för Core-fält räknas på minuterna i matcher där Core har data. Påverkar inte xP."""
    team_gws = {t: sorted(g for (tt, g) in D.team_fx_count if tt == t) for t in D.teams}
    D.stats = {}
    D.stats_gw = {}
    # fält som är helt tomma i källan den här säsongen tas inte med (annars skulle de se ut som 0)
    fill = getattr(D, "core_fill", None)          # None = täckningen mättes inte (t.ex. i tester): ta med allt
    core_ok = set(STAT_CORE) if fill is None or not getattr(D, "core_rows", 0) else \
        {k for k in STAT_CORE if fill.get(core_field(k), 0) > 0}
    D.core_empty = sorted(k for k in STAT_CORE if k not in core_ok)
    us_ok = bool(getattr(D, "us_ok", False))
    st_ok = bool(getattr(D, "st_ok", False))
    for i in D.players:
        t, pos = D.club[i], D.pos[i]
        gws = team_gws.get(t, [])
        rows = {}
        for g in gws:
            s_ = D.live_all.get(g, {}).get(i)
            c = D.core_gw.get(g, {}).get(i)
            r = {k: f(s_.get(k)) for k in STAT_FPL} if s_ else {}
            if c:
                for k in STAT_CORE:
                    if k in core_ok:
                        r[k] = c.get(core_field(k), 0.0)
                r["npxg"] = max(0.0, c["xg"] - PEN_XG * (c["penalties_scored"] + c["penalties_missed"]))
                r["core_xgi"] = c["xg"] + c.get("xa", 0.0)
                r["_cmin"] = c["minutes_played"]
            if s_ and f(s_.get("starts")) >= 1 and D.team_fx_count.get((t, g)) == 1 and pos in DC_THRESHOLD:
                r["_dcs"] = 1.0
                r["_dch"] = 1.0 if f(s_.get("defensive_contribution")) >= DC_THRESHOLD[pos] else 0.0
            rows[g] = r
        if not any(r.get("minutes") for r in rows.values()):
            continue
        D.stats_gw[i] = {g: {k: round(v, 3) for k, v in r.items() if v and not k.startswith("_")} for g, r in rows.items()}
        wins = {str(n): gws[-n:] for n in STAT_WINDOWS}
        wins["säsong"] = gws
        wins["hemma"] = [g for g in gws if D.team_home.get((t, g)) is True]
        wins["borta"] = [g for g in gws if D.team_home.get((t, g)) is False]
        out = {}
        for name, gl in wins.items():
            tot = {}
            for g in gl:
                for k, v in rows[g].items():
                    tot[k] = tot.get(k, 0.0) + v
            mins, cmin = tot.get("minutes", 0.0), tot.get("_cmin", 0.0)
            w = {"omg": len(gl), "min": int(mins), "tot": {}, "p90": {}}
            for k, v in tot.items():
                if k.startswith("_"):
                    continue
                w["tot"][k] = round(v, 2)
                den = cmin if k in STAT_CORE or k in STAT_CALC else mins
                if den >= 90 and k not in ("minutes", "starts"):
                    w["p90"][k] = round(v * 90 / den, 2)
            if tot.get("_dcs"):
                w["dc_chans"] = round(tot.get("_dch", 0.0) / tot["_dcs"], 3)
            out[name] = w
        u = getattr(D, "us", {}).get(i) if us_ok else None
        if u and u.get("time", 0) > 0:            # Understat: säsongssumma, egen modell, hålls skild från FPL och Core
            w = out["säsong"]
            w["us_min"] = int(u["time"])
            for src, k in US_STAT.items():
                w["tot"][k] = round(u.get(src, 0.0), 2)
                if u["time"] >= 90:
                    w["p90"][k] = round(u.get(src, 0.0) * 90 / u["time"], 2)
        sa = getattr(D, "st", {}).get(i) if st_ok else None
        if sa and sa.get("minutes", 0) > 0:       # StrikerAPI: säsongssumma, egen modell, bara topp 100 per fält
            w = out["säsong"]
            w["st_min"] = int(sa["minutes"])
            for src, k in ST_STAT.items():
                if sa.get(src) is None:
                    continue
                w["tot"][k] = round(sa[src], 2)
                if sa["minutes"] >= 90:
                    w["p90"][k] = round(sa[src] * 90 / sa["minutes"], 2)
        D.stats[i] = out
    D.team_stats = build_team_stats(D)
    save_stat_db(D)
    core_on = bool(getattr(D, "core_ok", False) or getattr(D, "core_gw", None))
    n_f = len(STAT_FPL) + ((len(core_ok) + len(STAT_CALC)) if core_on else 0) + (len(US_STAT) if us_ok else 0) \
        + (len(ST_STAT) if st_ok else 0)
    print(f"  Statistik: {len(D.stats)} spelare, {n_f} fält med data, fönster 3/4/5/6/säsong/hemma/borta"
          + (f" (tomma i FPL-Core-Insights: {', '.join(D.core_empty)})" if D.core_empty else ""))


TEAM_WINDOWS = (4, 6)


def build_team_stats(D):
    """Lagstatistik per match: mål och nollor från FPL:s matcher, skott, xG, stora chanser och touches i boxen från
    FPL-Core-Insights (för och emot). Fönster: senaste 4 och 6 matcher, säsong, hemma, borta. Snitt per match, och
    fält som saknas i en match räknas inte in (n per fält). Påverkar inte xP."""
    out = {}
    for t in D.teams:
        games = []
        for fx in sorted(getattr(D, "finished_fx", []), key=lambda x: (x["event"], x.get("kickoff_time") or "")):
            if t not in (fx["team_h"], fx["team_a"]):
                continue
            home = fx["team_h"] == t
            gf, ga = f(fx.get("team_h_score" if home else "team_a_score")), f(fx.get("team_a_score" if home else "team_h_score"))
            row = {"home": home, "mal_for": gf, "mal_mot": ga, "nolla": 1.0 if ga == 0 else 0.0}
            core = [c for c in getattr(D, "core_team", {}).get(t, {}).get(fx["event"], []) if c["home"] == home]
            if len(core) == 1:
                row.update({k: v for k, v in core[0].items() if k != "home"})
            games.append(row)
        if not games:
            continue
        wins = {str(n): games[-n:] for n in TEAM_WINDOWS}
        wins["säsong"] = games
        wins["hemma"] = [g for g in games if g["home"]]
        wins["borta"] = [g for g in games if not g["home"]]
        res = {}
        for name, gl in wins.items():
            agg, cnt = {}, {}
            for g in gl:
                for k, v in g.items():
                    if k == "home" or v is None:
                        continue
                    agg[k] = agg.get(k, 0.0) + v
                    cnt[k] = cnt.get(k, 0) + 1
            res[name] = {"matcher": len(gl), "snitt": {k: round(agg[k] / cnt[k], 2) for k in agg},
                         "n": {k: cnt[k] for k in cnt if cnt[k] < len(gl)}}     # bara fält som saknas i någon match
        out[t] = res
    return out


def save_stat_db(D):
    """Statistikdatabasen (data/raw/statistik.json): värden per spelare och omgång, fönster, lagstatistik, och för
    varje fält källa, typ (observerad/beräknad) och täckning. Varje källas status och senaste lyckade hämtning.
    xG och xA från olika leverantörer sparas i egna fält och slås aldrig ihop här."""
    try:
        os.makedirs(CACHE, exist_ok=True)
        kallor = {}
        for key in ("FPL API", "FPL-Core-Insights", "Understat", "StrikerAPI"):
            r = SOURCES.get(key, {})
            kallor[key] = {"status": src_status(key), "hamtad": (datetime.fromtimestamp(r["ts"], timezone.utc).isoformat(timespec="minutes")
                                                               if r.get("ts") else None), "obs": r.get("note", "")}
        if getattr(D, "us_last", None):
            kallor["Understat"]["senast_lyckad"] = D.us_last
        if getattr(D, "st_last", None):
            kallor["StrikerAPI"]["senast_lyckad"] = D.st_last
        if getattr(D, "st_credits", None) is not None:
            kallor["StrikerAPI"]["krediter_kvar"] = D.st_credits
        with open(STAT_FILE, "w", encoding="utf-8") as fh:
            json.dump({"version": STAT_DB_VERSION, "skapad": datetime.now(timezone.utc).isoformat(timespec="minutes"),
                       "senast_spelad": getattr(D, "last_done", 0), "id": "FPL:s spelar-ID och lag-ID",
                       "fonster": [str(n) for n in STAT_WINDOWS] + ["säsong", "hemma", "borta"],
                       "falt": field_info(D), "tomma_falt": getattr(D, "core_empty", []), "kallor": kallor,
                       "spelare": {str(i): v for i, v in D.stats.items()},
                       "per_omgang": {str(i): {str(g): r for g, r in v.items() if r} for i, v in getattr(D, "stats_gw", {}).items()},
                       "lag": {getattr(D, "short", {}).get(t, str(t)): v for t, v in getattr(D, "team_stats", {}).items()}},
                      fh, ensure_ascii=False, separators=(",", ":"))
    except OSError:
        pass


def availability(D, p, gw, k):
    st = p.get("status", "a")
    if st == "a":
        return 1.0
    if st in ("u", "n"):
        return 0.0
    ch = p.get("chance_of_playing_next_round")
    dl = D.deadlines.get(gw)
    back = return_date(p.get("news", ""), dl or datetime.now(timezone.utc))
    if back and dl:
        if dl < back:
            return 0.0
        return 0.9 if st in ("i", "s") else 1.0       # första matchen tillbaka: lite osäkert
    if st == "d":
        base = (ch if ch is not None else 75) / 100
        return clamp(base + 0.25 * k, 0, 1)            # tveksam: +25 %-enheter per omgång framåt. Antagande
    if st == "s":
        return 0.0 if k == 0 else 1.0
    if st == "i":
        if ch:
            return clamp(ch / 100 + 0.2 * k, 0, 1)      # skadad med angiven chans: +20 %-enheter per omgång. Antagande
        return [0.0, 0.15, 0.4, 0.6, 0.75, 0.85][min(k, 5)]   # skadad utan datum: gradvis tillbaka. Antagande
    return 1.0


REST_DAYS = 3.2       # så här kort vila (dagar) = rotationsrisk
REST_FACTOR = 0.88    # startchansen gånger detta för spelare som roteras ibland (startar 50-90 %). Antagande: cupmatcher saknas i historisk data


def rest_days(D, team):
    """Dagar sedan lagets förra match (liga eller cup) för varje kommande ligamatch: D.rest[lag][gw] = [dagar]."""
    past = sorted(D.played_kicks.get(team, []) + list(getattr(D, "other_games", {}).get(team, [])))
    out = {}
    future = sorted(k for g in D.future for k in D.kick[team][g] if k)
    allk = sorted(set(past + future))
    for g in D.future:
        out[g] = []
        for k in D.kick[team][g]:
            prev = [x for x in allk if k and x < k]
            out[g].append((k - prev[-1]).total_seconds() / 86400 if prev else 7.0)
    return out


SUB_MINUTES = 22.0     # förväntade minuter för en inhoppare. Uppmätt 18 min per inhopp 2023-26, men 22 gav lika lågt fel i backtest (inhopp ger oftare poäng än minuterna säger)


def fixed_places(prob, count):
    """Startchanser villkorade på att exakt `count` av spelarna startar (Poisson-binomial, exakt).
    Metoden kommer från FPL Forecast (github.com/zaki2993/fpl-forecast, MIT-licens, (c) 2026 zakaryae),
    omskriven till rent Python. Oberoende chanser som summerar till 12 i ett lag med 10 platser dras ned,
    mest för de osäkra; säkra startare (nära 1) påverkas knappt."""
    pos = [x > 0 for x in prob]
    npos = sum(pos)
    if npos == 0 or npos < count:
        return list(prob)
    if npos == count:
        return [1.0 if q else 0.0 for q in pos]
    p = [min(max(x, 0.0), 0.99999) for x in prob]
    odds = [x / (1 - x) for x in p]
    n = len(p)
    before = [[0.0] * (count + 1) for _ in range(n + 1)]
    after = [[0.0] * (count + 1) for _ in range(n + 1)]
    before[0][0] = after[n][0] = 1.0
    for i in range(n):
        b0, b1 = before[i], before[i + 1]
        b1[0] = b0[0]
        for c in range(1, count + 1):
            b1[c] = b0[c] + odds[i] * b0[c - 1]
        j = n - 1 - i
        a0, a1 = after[j + 1], after[j]
        a1[0] = a0[0]
        for c in range(1, count + 1):
            a1[c] = a0[c] + odds[j] * a0[c - 1]
    denom = before[n][count]
    if denom <= 0:
        return list(prob)
    out = []
    for i in range(n):
        t = sum(before[i][c] * after[i + 1][count - 1 - c] for c in range(count))
        out.append(min(max(odds[i] * t / denom, 0.0), 1.0))
    return out


TEAM_NORM = True     # startchanserna villkoras per lag på 1 målvakt och 10 utespelare. Backtest 4.1: MSE -1,06 % på 2025-26


def team_starts(D, avail):
    """Startchans per spelare när varje lag startar exakt 1 målvakt och 10 utespelare.
    avail = {spelare: chans att vara tillgänglig} för spelarna med match. Startchansen gånger tillgängligheten
    villkoras i laget (fixed_places) och delas sedan med tillgängligheten igen, så att availability() fortfarande
    står för skadorna. Returnerar {spelare: startchans}; spelare som inte är tillgängliga behåller sin."""
    groups = {}
    for i in avail:
        if i in D.feat:
            groups.setdefault((D.club[i], D.pos[i] == 1), []).append(i)
    out = {}
    for (team, gk), ids in groups.items():
        eff = [D.feat[i]["pstart"] * avail[i] for i in ids]
        new = fixed_places(eff, 1 if gk else 10)
        for i, e0, e1 in zip(ids, eff, new):
            if avail[i] > 0 and e0 > 0:
                out[i] = clamp(e1 / avail[i], 0.0, 0.97)
    return out


def ps_for(D, i, gw):
    """Spelarens startchans i omgången: lagnormerad om den finns, annars den egna."""
    return (getattr(D, "ps_gw", None) or {}).get(gw, {}).get(i, D.feat[i]["pstart"])


def fixture_params(D, i, opp, home, diff, rest=7.0, gw=None):
    """Modellens parametrar för en spelare i en match. Används av både xP (fixture_points) och poängfördelningen
    (fixture_dist), så att de alltid bygger på samma tal."""
    ft, pos, team = D.feat[i], D.pos[i], D.club[i]
    lam_for, lam_ag, att_mult, def_mult = fixture_lambdas(D, team, opp, home, diff)
    ps, p60, asm, psub = (ps_for(D, i, gw) if gw else ft["pstart"]), ft["p60"], ft["asm"], ft["psub"]
    if rest <= REST_DAYS and 0.5 <= ps <= 0.9:      # tätt mellan matcherna: rotationsspelare vilas oftare
        ps *= REST_FACTOR
    on = min(asm, 90) / 90
    if pos <= 2:              # MV/FÖR: spelarens egen xGC per 90 vägs in mot lagets försvar
        lam_ag *= (1 - W_XGC) + W_XGC * ft.get("xgc_rel", 1.0)
    pcs = math.exp(-lam_ag * on)
    if pos >= 3:
        bf = att_mult ** 0.5   # bonus följer anfallsläget, dämpat (kvadratrot): antagande, inte prövad i backtest (fas 4)
    else:
        base_cs = math.exp(-D.mu * D.dfn.get(team, 1.0) * on) if D.has_ratings else 0.3
        bf = clamp((pcs / max(base_cs, 0.05)) ** 0.5, 0.6, 1.6)   # MV/FÖR: bonus följer nollchansen, dämpat och begränsat
    return {"ps": ps, "p60": p60, "asm": asm, "psub": psub, "on": on, "lam_for": lam_for, "lam_ag": lam_ag,
            "pcs": pcs, "att": att_mult, "dfm": def_mult, "bf": bf}


def fixture_points(D, i, opp, home, diff, detail=None, rest=7.0, gw=None):
    ft, pos, S = D.feat[i], D.pos[i], D.S
    P = fixture_params(D, i, opp, home, diff, rest, gw)
    ps, p60, asm, psub, on = P["ps"], P["p60"], P["asm"], P["psub"], P["on"]
    em = ps * asm + (1 - ps) * psub * SUB_MINUTES                   # förväntade minuter
    app = ps * (p60 * S["long"] + (1 - p60) * S["short"]) + (1 - ps) * psub * S["short"]
    goals = ft["xg90"] * em / 90 * P["att"]
    assists = ft["xa90"] * em / 90 * P["att"]
    pcs = P["pcs"]
    play60 = ps * p60
    cs = play60 * pcs * S["cs"][pos]
    gc = ps * e_floor_div(P["lam_ag"] * on, 2) * S["gc"][pos] if S["gc"][pos] else 0.0
    saves = 0.0
    if pos == 1:
        saves = S["save"] * e_floor_div(ft["saves90"] * em / 90 * P["dfm"], 3)
    dc = 0.0
    if pos in DC_THRESHOLD and S["dc"][pos]:
        # defensiva bidrag: andel starter över gränsen, lite högre mot starka anfall (^0,25: antagande, inte prövad i backtest (fas 4))
        dc = ps * clamp(ft["dc_hit"] * P["dfm"] ** 0.25, 0, 0.95) * S["dc"][pos]
    bonus = ft["bonus90"] * em / 90 * P["bf"]
    cards = (ft["yc90"] * S["yc"] + ft["rc90"] * S["rc"]) * em / 90
    total = app + goals * S["goal"][pos] + assists * S["assist"] + cs + gc + saves + dc + bonus + cards
    if detail is not None:
        for k, v in (("speltid", app), ("mål", goals * S["goal"][pos]), ("assist", assists * S["assist"]),
                     ("nolla", cs), ("insläppta", gc), ("räddningar", saves), ("def. bidrag", dc),
                     ("bonus", bonus), ("kort", cards)):
            detail[k] = detail.get(k, 0.0) + v
        detail["_xg"] = detail.get("_xg", 0.0) + goals
        detail["_xa"] = detail.get("_xa", 0.0) + assists
        detail["_cs"] = max(detail.get("_cs", 0.0), pcs)
        detail["_em"] = detail.get("_em", 0.0) + em
        detail["_pstart"] = max(detail.get("_pstart", 0.0), ps)
        play = ps + (1 - ps) * psub
        detail["_pplay"] = 1 - (1 - detail.get("_pplay", 0.0)) * (1 - play)   # minst en match i omgången
        detail["_n"] = detail.get("_n", 0) + 1
    return total


# ======================================================================= poängfördelning (osäkerhet)

DIST_MIN_XP = 6.0      # fördelning räknas för truppen och spelare med minst så här mycket xP över perioden (körtid)
DIST_PRUNE = 1e-6      # sannolikheter under detta tas bort (påverkar inte P10/P90)
BONUS_SPLIT = (1 / 3, 1 / 3, 1 / 3)   # P(1, 2, 3 bonus | bonus > 0). Uppmätt i vaastav 2023-24 - 2025-26: 0,33/0,33/0,33
# Etiketter (beskrivande, påverkar inte xP). Gränserna valdes från fördelningen för spelare med minst 2 xP i GW16 2026/27:
SAFE_P2 = 0.85         # "Säker": minst 2 p med 85 % chans (ungefär de 15 % säkraste)
TOP_P10 = 0.06         # "Tak": chans till 10+ minst 6 % (ungefär de 10 % med högst tak)
GAMBLE_P2, GAMBLE_P10 = 0.75, 0.04    # "Chansning": under 75 % chans till 2+ men minst 4 % chans till 10+


def _conv(a, b):
    out = {}
    for x, p in a.items():
        for y, q in b.items():
            pq = p * q
            if pq >= DIST_PRUNE:
                out[x + y] = out.get(x + y, 0.0) + pq
    return out


def _mix(parts):
    """Blandning av fördelningar: [(vikt, fördelning), ...]."""
    out = {}
    for w, d in parts:
        if w <= 0:
            continue
        for x, p in d.items():
            out[x] = out.get(x, 0.0) + w * p
    return out


def _poisson_pts(lam, pts, kmax=4):
    """Poäng = pts per händelse, antal ~ Poisson(lam). Svansen samlas i kmax."""
    if lam <= 0 or pts == 0:
        return {0: 1.0}
    out, acc = {}, 0.0
    for k in range(kmax):
        q = pois(lam, k)
        out[k * pts] = out.get(k * pts, 0.0) + q
        acc += q
    out[kmax * pts] = out.get(kmax * pts, 0.0) + max(0.0, 1 - acc)
    return out


RATE_POINTS = 7        # antal punkter i fördelningen för osäkerhet i takten
RATE_K_STEPS = (1, 1.5, 2, 3, 4, 6, 8, 12, 16, 24, 32, 48, 64)   # formparametern avrundas till närmaste steg (sparar tid)
BONUS_COND = None      # P(bonus 0/1/2/3 | position, mål+assist (0-3), nolla) från kalibrering.json (tools/backtest.py).
                       # None = bonus oberoende av mål (som före 3.4). Skalas så att snittet blir modellens bonus.
MATCH_K = 0.0          # variation från match till match (t.ex. att laget gör 4 mål) som en extra Gamma-faktor med denna
                       # formparameter; 0 = av. Kalibreras i tools/backtest.py mot andelen 10+ (fas 4)


def rate_multipliers(k):
    """Punkter med lika vikt för en Gamma-fördelning med snitt 1 och formparameter k (Wilson-Hilferty),
    normerade så att snittet blir exakt 1. Ger osäkerhet i spelarens takt utan att ändra xP."""
    from statistics import NormalDist
    nd = NormalDist()
    pts = []
    for j in range(RATE_POINTS):
        z = nd.inv_cdf((j + 0.5) / RATE_POINTS)
        pts.append(max(0.0, 1 - 1 / (9 * k) + z / (3 * math.sqrt(k))) ** 3)
    m = sum(pts) / len(pts)
    return [x / m for x in pts]


def fixture_dist(D, i, P):
    """Poängfördelning för en match: samma delar som fixture_points, men som sannolikheter.
    Med BONUS_COND (kalibrerad) hänger bonus ihop med mål, assist och nolla; övriga delar antas oberoende."""
    ft, pos, S = D.feat[i], D.pos[i], D.S
    ps, p60, asm, psub, on = P["ps"], P["p60"], P["asm"], P["psub"], P["on"]

    G, A = int(S["goal"][pos]), int(S["assist"])
    T = (BONUS_COND or {}).get(pos)

    def ga_joint(mins, g):
        """Mål och assist som (poäng, antal mål+assist upp till 3)."""
        def pk(lam):
            q = [pois(lam, k) for k in range(4)]
            return q + [max(0.0, 1 - sum(q))]
        pg = pk(ft["xg90"] * mins / 90 * P["att"] * g)
        pa = pk(ft["xa90"] * mins / 90 * P["att"] * g)
        out = {}
        for kg, qg in enumerate(pg):
            for ka, qa in enumerate(pa):
                key = (kg * G + ka * A, min(kg + ka, 3))
                out[key] = out.get(key, 0.0) + qg * qa
        return out

    def attack_one(mins, g, pc):
        """Mål, assist och bonus. Med BONUS_COND hänger bonus ihop med mål, assist och nolla (pc = nollchans i
        scenariot); skalat så att snittet blir modellens bonus. Ger (fördelning utan nolla, fördelning med nolla)."""
        b = ft["bonus90"] * mins / 90 * P["bf"] * g
        J = ga_joint(mins, g)
        if not T:
            pany = min(1.0, b / 2)              # E[bonus | bonus > 0] = 2 med jämn fördelning 1/2/3
            bon = {0: 1 - pany, 1: pany * BONUS_SPLIT[0], 2: pany * BONUS_SPLIT[1], 3: pany * BONUS_SPLIT[2]}
            d = {}
            for (pt, _), q in J.items():
                d[pt] = d.get(pt, 0.0) + q
            d = _conv(d, bon)
            return d, d
        eb = lambda r, c: T[f"{r},{c}"][1] + 2 * T[f"{r},{c}"][2] + 3 * T[f"{r},{c}"][3]
        etab = sum(q * ((1 - pc) * eb(r, 0) + pc * eb(r, 1)) for (pt, r), q in J.items())
        scale = b / etab if etab > 0 else 0.0
        outs = []
        for c in (0, 1):
            d = {}
            for (pt, r), q in J.items():
                t = T[f"{r},{c}"]
                s_ = 1 - t[0]
                pany = min(1.0, scale * s_)
                d[pt] = d.get(pt, 0.0) + q * (1 - pany)
                if s_ > 0:
                    for bb in (1, 2, 3):
                        d[pt + bb] = d.get(pt + bb, 0.0) + q * pany * t[bb] / s_
            outs.append(d)
        return outs[0], outs[1]

    def attack(mins, pc=0.0):
        # osäker takt: samma faktor på mål, assist och bonus (de hänger ihop), snitt 1 så att xP inte ändras
        gs = rate_points(D, i)
        parts = [attack_one(mins, g, pc) for g in gs]
        d0 = _mix([(1 / len(gs), x[0]) for x in parts])
        d1 = _mix([(1 / len(gs), x[1]) for x in parts]) if T else d0
        yc = min(1.0, ft["yc90"] * mins / 90)
        rc = min(1.0, ft["rc90"] * mins / 90)
        cards = {0: (1 - yc) * (1 - rc)}
        cards[int(S["yc"])] = cards.get(int(S["yc"]), 0.0) + yc * (1 - rc)
        cards[int(S["rc"])] = cards.get(int(S["rc"]), 0.0) + rc
        return _conv(d0, cards), (_conv(d1, cards) if T else None)

    lam = P["lam_ag"] * on
    pc60 = pois(lam, 0)
    extra = {0: 1.0}                            # räddningar och defensiva bidrag (startspelare)
    if pos == 1 and S["save"]:
        n = _poisson_pts(ft["saves90"] * asm / 90 * P["dfm"], 1, kmax=12)
        sv = {}
        for k, q in n.items():
            sv[(k // 3) * int(S["save"])] = sv.get((k // 3) * int(S["save"]), 0.0) + q
        extra = _conv(extra, sv)
    if pos in DC_THRESHOLD and S["dc"][pos]:
        pd = clamp(ft["dc_hit"] * P["dfm"] ** 0.25, 0, 0.95)
        extra = _conv(extra, {0: 1 - pd, int(S["dc"][pos]): pd})
    b60_0, b60_1 = attack(asm, pc60)            # startspelare 60+: bonus beror på om nollan hölls
    blt = attack(asm, 0.0)[0]                   # startspelare under 60 min: ingen nolla
    b60_0, blt = _conv(b60_0, extra), _conv(blt, extra)
    b60_1 = _conv(b60_1, extra) if b60_1 is not None else b60_0
    cs_pts, gc_pts = int(S["cs"][pos]), int(S["gc"][pos])
    conc, short = {}, {}                        # insläppta mål: nolla bara med 60+ min, avdrag oavsett
    for k in range(1, 7):
        q = pois(lam, k) if k < 6 else max(0.0, 1 - sum(pois(lam, j) for j in range(6)))
        conc[gc_pts * (k // 2)] = conc.get(gc_pts * (k // 2), 0.0) + q
    short = dict(conc)
    short[0] = short.get(0, 0.0) + pc60
    d60 = {}
    for pt, q in _conv(b60_1, {cs_pts: pc60}).items():        # nolla hållen
        d60[pt] = d60.get(pt, 0.0) + q
    for pt, q in _conv(b60_0, conc).items():                  # minst ett insläppt
        d60[pt] = d60.get(pt, 0.0) + q
    d60 = _conv(d60, {int(S["long"]): 1.0})
    dlt = _conv(_conv(blt, short), {int(S["short"]): 1.0})
    dsub = _conv(attack(SUB_MINUTES)[0], {int(S["short"]): 1.0})
    q_sub = (1 - ps) * psub
    q0 = max(0.0, 1 - ps - q_sub)
    return _mix([(q0, {0: 1.0}), (q_sub, dsub), (ps * p60, d60), (ps * (1 - p60), dlt)])


def dist_summary(d):
    """Median, P10, P90, chans till 10+, chans till minst 2 p och snitt för en fördelning."""
    tot = sum(d.values()) or 1.0
    xs = sorted(d)
    acc, q = 0.0, {}
    for x in xs:
        acc += d[x] / tot
        for name, lvl in (("p10", 0.10), ("med", 0.50), ("p90", 0.90)):
            if name not in q and acc >= lvl - 1e-9:
                q[name] = x
    q["p10plus"] = sum(p for x, p in d.items() if x >= 10) / tot
    q["p2plus"] = sum(p for x, p in d.items() if x >= 2) / tot
    q["mean"] = sum(x * p for x, p in d.items()) / tot
    q["var"] = sum((x - q["mean"]) ** 2 * p for x, p in d.items()) / tot
    return q


def player_type(q):
    """Säker / Säker + tak / Tak / Chansning / tomt, från nästa omgångs fördelning (beskrivande, påverkar inte xP)."""
    safe_, top = q["p2plus"] >= SAFE_P2, q["p10plus"] >= TOP_P10
    if safe_ and top:
        return "Säker + tak"
    if safe_:
        return "Säker"
    if top:
        return "Tak"
    if q["p2plus"] < GAMBLE_P2 and q["p10plus"] >= GAMBLE_P10:
        return "Chansning"
    return ""


def rate_points(D, i):
    """Osäkerhet i spelarens takt som en Gamma-fördelning (snitt 1). Formparametern k = antal förväntade mål och
    assist i underlaget (egna minuter + krympningens låtsasminuter): så ser osäkerheten ut för en Poisson-takt som
    skattats från k händelser. Lite underlag = stor osäkerhet. Plus variationen mellan matcher (MATCH_K). Begränsad till 1-64."""
    ft = D.feat[i]
    k = max(1e-6, (ft["xg90"] + ft["xa90"]) * ft.get("n90", 0.0))
    if MATCH_K > 0:            # två oberoende faktorer med snitt 1: varianserna (1/k) läggs ihop
        k = 1 / (1 / k + 1 / MATCH_K)
    k = clamp(k, RATE_K_STEPS[0], RATE_K_STEPS[-1])
    k = min(RATE_K_STEPS, key=lambda x: abs(x - k))
    cache = D.__dict__.setdefault("_rate_cache", {})
    if k not in cache:
        cache[k] = rate_multipliers(k)
    return cache[k]


def uncertainty(D):
    """Poängfördelning per spelare och omgång (och för hela perioden) för truppen och spelare med minst
    DIST_MIN_XP xP. Tillgänglighet och avstängningsrisk blandas in som chans till 0 p.
    FPL:s ep_next (15 % av nästa omgångs xP) och SquadPilot ingår inte i fördelningen."""
    D.unc, D.unc_h = {gw: {} for gw in D.gws}, {}
    who = [i for i in D.players if i in D.squad or D.xp_h.get(i, 0) >= DIST_MIN_XP]
    for i in who:
        team, p = D.club[i], D.players[i]
        hd = {0: 1.0}
        for k, gw in enumerate(D.gws):
            rs = D.rest[team][gw]
            d = {0: 1.0}
            for n, (o, h, df) in enumerate(D.fix[team][gw]):
                P = fixture_params(D, i, o, h, df, rs[n] if n < len(rs) else 7.0, gw)
                d = _conv(d, fixture_dist(D, i, P))
            a = availability(D, p, gw, k) * D.ban_ok.get(i, {}).get(gw, 1.0)
            d = _mix([(a, d), (1 - a, {0: 1.0})])
            D.unc[gw][i] = dist_summary(d)
            hd = _conv(hd, d)
        D.unc_h[i] = dist_summary(hd)
    gw0 = D.gws[0]
    D.ptype = {i: player_type(D.unc[gw0][i]) for i in D.unc[gw0]}
    st = [q for i, q in D.unc[gw0].items() if q["mean"] >= 2]
    if st:
        D.unc_ratio = sum(q["var"] for q in st) / sum(q["mean"] for q in st)
        print(f"  Osäkerhet: {len(who)} spelare. Varians/xP = {D.unc_ratio:.2f} (övre gräns från FPL-utfall runt "
              f"säsongssnittet: {SIM_SCALE:.2f}; backtest av P10/P90 och 10+: BACKTEST.md)")


YC_RULES = ((19, 5, 1), (32, 10, 2))   # gula kort t.o.m. lagets matchnummer: antal -> avstängning i så många matcher


def price_trend(D, i):
    """+1 trolig prisökning, -1 trolig sänkning, 0 inget tydligt. Nettoköp i förhållande till antal ägare."""
    p = D.players[i]
    net = f(p.get("transfers_in_event")) - f(p.get("transfers_out_event"))
    owners = max(1.0, f(p.get("selected_by_percent")) / 100 * max(D.total_players, 1))
    pressure = net / owners
    if net >= 20000 and pressure >= 0.05:
        return 1
    if net <= -20000 and pressure <= -0.05:
        return -1
    return 0


def card_bans(D):
    """Spelare ett gult kort från avstängning: xP i omgångarna efter sänks med risken att kortet kommer.
    Gränsen (19 resp. 32) gäller lagets matchnummer i ligan, inte omgångsnumret. Blanka omgångar räknas inte."""
    D.yc_risk, D.ban_ok = {}, {}
    for i, p in D.players.items():
        yc = int(f(p.get("yellow_cards")))
        team = D.club[i]
        played = D.team_played.get(team, 0)              # lagets avslutade ligamatcher
        rule = next(((cut, n, ban) for cut, n, ban in YC_RULES if played < cut and yc == n - 1), None)
        if not rule:
            continue
        cut, n, ban = rule
        ft = D.feat[i]
        em = ft["pstart"] * ft["asm"] + (1 - ft["pstart"]) * ft["psub"] * SUB_MINUTES
        banned = {g: 0.0 for g in D.gws}
        notyet, total = 1.0, 0.0
        before = played                                   # matcher lagets spelat före omgången
        for k, gw in enumerate(D.gws):
            if before >= cut:
                break
            nfx = len(D.fix[team][gw])
            inside = min(nfx, cut - before)               # lagets matcher i omgången som ligger inom gränsen
            before += nfx
            if inside <= 0:
                continue
            pb = notyet * (1 - math.exp(-ft["yc90"] * em / 90 * inside))
            notyet -= pb
            total += pb
            left = ban                                    # F7: avstängningen gäller lagets nästa matcher, inte omgångar
            for g2 in D.gws[k + 1:]:
                n2 = len(D.fix[team][g2])
                if left <= 0:
                    break
                if n2 == 0:                               # blank omgång: ingen match att stå över
                    continue
                take = min(n2, left)
                banned[g2] += pb * take / n2              # dubbelomgång med en avstängd match: halva
                left -= take
        for g, b in banned.items():
            if b > 0:
                D.xp[g][i] = round(D.xp[g][i] * (1 - b), 3)
                D.ban_ok.setdefault(i, {})[g] = 1 - b
        D.yc_risk[i] = {"yc": yc, "cut": cut, "ban": ban, "p": total}


def cs_check(D):
    """Kontroll (påverkar inte xP): modellens förväntade nollor i spelade matcher mot faktiska clean_sheets per lag.
    Lagets värde = lagets försvar, MV = med målvaktens egen xGC invägd. Skrivs till data/processed/nollkontroll.json."""
    if not any("clean_sheets" in p for p in D.players.values()):
        print("  ! fältet clean_sheets saknas - ingen nollkontroll")
        return None
    rows = []
    for t in D.teams:
        fx = [x for x in D.finished_fx if t in (x["team_h"], x["team_a"])]
        if not fx:
            continue
        gks = [i for i in D.players if D.club[i] == t and D.pos[i] == 1]
        gk = max(gks, key=lambda i: f(D.players[i].get("minutes")), default=None)
        rel = D.feat[gk].get("xgc_rel", 1.0) if gk in D.feat else 1.0
        exp_t = exp_g = 0.0
        for x in fx:
            home = x["team_h"] == t
            opp = x["team_a"] if home else x["team_h"]
            diff = x.get("team_h_difficulty" if home else "team_a_difficulty", 3)
            lam = fixture_lambdas(D, t, opp, home, diff)[1]
            exp_t += math.exp(-lam)
            exp_g += math.exp(-lam * ((1 - W_XGC) + W_XGC * rel))
        actual = max((int(f(D.players[i].get("clean_sheets"))) for i in D.players if D.club[i] == t), default=0)
        rows.append({"lag": D.teams[t]["short_name"], "matcher": len(fx), "faktiska": actual,
                     "modell_lag": round(exp_t, 1), "modell_mv": round(exp_g, 1),
                     "mv": D.players[gk]["web_name"] if gk else None, "skillnad": round(exp_g - actual, 1)})
    rows.sort(key=lambda r: -abs(r["skillnad"]))
    D.cs_check = rows
    tot_a = sum(r["faktiska"] for r in rows)
    tot_t = sum(r["modell_lag"] for r in rows)
    tot_g = sum(r["modell_mv"] for r in rows)
    print(f"  Nollkontroll (spelade matcher): faktiska {tot_a}, modell lag {tot_t:.1f}, modell med MV-xGC {tot_g:.1f}. "
          "Störst skillnad: " + ", ".join(f'{r["lag"]} {r["modell_mv"]:.1f} mot {r["faktiska"]}' for r in rows[:4]))
    try:
        os.makedirs(DATA_PROC, exist_ok=True)
        with open(os.path.join(DATA_PROC, "nollkontroll.json"), "w", encoding="utf-8") as fh:
            json.dump({"gw": D.last_done, "obs": "Matcherna är redan spelade och ingår i lagens styrka: en kontroll, inte en prövning.",
                       "lag": rows}, fh, indent=1, ensure_ascii=False)
    except OSError:
        pass
    return rows


def project(D):
    team_ratings(D)
    player_features(D)
    sp0 = (getattr(D, "sp", {}) or {}).get(D.gws[0], {})
    for i, r in sp0.items():          # lite speltid i år: SquadPilots minutmodell väger lika mycket som vår
        if r.get("start") is not None and f(D.players[i].get("minutes")) < HIST_MIN and i in D.feat:
            D.feat[i]["pstart"] = clamp(0.5 * D.feat[i]["pstart"] + 0.5 * r["start"], 0.0, 0.97)
    D.rest = {t: rest_days(D, t) for t in D.teams}
    D.ps_gw = {}
    if TEAM_NORM:
        for k, gw in enumerate(D.gws):
            D.ps_gw[gw] = team_starts(D, {i: availability(D, p, gw, k) for i, p in D.players.items()
                                          if i in D.feat and D.fix[D.club[i]][gw]})
    D.xp = {gw: {} for gw in D.gws}
    D.detail = {}
    D.parts = {gw: {} for gw in D.gws}        # xP uppdelat per spelare och omgång (före tillgänglighet)
    D.team_lam = {t: {} for t in D.teams}
    for t in D.teams:
        for gw in D.gws:
            D.team_lam[t][gw] = [fixture_lambdas(D, t, o, h, d)[:2] for o, h, d in D.fix[t][gw]]
    for i, p in D.players.items():
        team = D.club[i]
        for k, gw in enumerate(D.gws):
            fx = D.fix[team][gw]
            det = {}
            rs = D.rest[team][gw]
            tot = sum(fixture_points(D, i, o, h, d, det, rs[n] if n < len(rs) else 7.0, gw) for n, (o, h, d) in enumerate(fx))
            a = availability(D, p, gw, k)
            tot *= a
            det["_avail"] = a
            D.parts[gw][i] = det
            if k == 0:
                if fx:
                    tot = (1 - EP_BLEND) * tot + EP_BLEND * f(p.get("ep_next"))
                D.detail[i] = det
            D.xp[gw][i] = round(tot, 3)
    card_bans(D)
    safe(cs_check, D)
    # sannolikhet att spelaren inte spelar alls (för inhopp från bänken)
    D.p0 = {gw: {} for gw in D.gws}
    for i, p in D.players.items():
        ft = D.feat[i]
        for k, gw in enumerate(D.gws):
            ps = ps_for(D, i, gw)
            plays = ps + (1 - ps) * ft["psub"]
            nfx = len(D.fix[D.club[i]][gw])
            if nfx > 1:                                   # F2: dubbelomgång: spelar i minst en av matcherna
                plays = 1 - (1 - plays) ** nfx
            if not nfx:
                D.p0[gw][i] = 1.0
            else:
                D.p0[gw][i] = clamp(1 - availability(D, p, gw, k) * plays * D.ban_ok.get(i, {}).get(gw, 1.0), 0, 1)
    D.xp_h = {i: sum(D.xp[gw][i] for gw in D.gws) for i in D.players}
    D.unc, D.unc_h, D.ptype = {gw: {} for gw in D.gws}, {}, {}
    safe(uncertainty, D)
    blend_squadpilot(D)
    blend_models(D)

# ======================================================================= ligan och difs


CAP_HIST_GWS = 5       # avslutade omgångar som läses för rivalernas kaptensvanor


def recent_template(D, n=3):
    """Mest kaptenade spelaren i världen de n senaste avslutade omgångarna."""
    done = sorted([e for e in D.events.values() if e.get("finished") and e.get("most_captained")], key=lambda e: e["id"])
    return {e["most_captained"] for e in done[-n:]}


def captain_probs(D, xi, xp, template, hist_share=None, tau=1.1):
    """Sannolikhet att en rival kaptenar varje spelare i sin elva: xP, popularitet, världens mallkapten
    och rivalens egen vana, via softmax (lägre tau = följer mängden mer)."""
    s = {}
    for i in xi:
        s[i] = (xp.get(i, 0.0)
                + 0.6 * math.log1p(100 * D.glob_own.get(i, 0.0))
                + (1.0 if i in template else 0.0)
                + 0.8 * (hist_share or {}).get(i, 0.0))
    if not s:
        return {}
    m = max(s.values())
    w = {i: math.exp((v - m) / tau) for i, v in s.items()}
    z = sum(w.values())
    return {i: w[i] / z for i in w}


def rival_habits(D, rivals):
    """Läser rivalernas kapten de senaste avslutade omgångarna (sparas för alltid, hämtas en gång)."""
    done = sorted([e for e in D.events.values() if e.get("finished") and e.get("data_checked")], key=lambda e: e["id"])
    done = done[-CAP_HIST_GWS:]
    if not done:
        return
    paths = {(r["entry"], e["id"]): f"entry/{r['entry']}/event/{e['id']}/picks/" for r in rivals for e in done}
    new = [p for p in paths.values() if not os.path.exists(_cache_path(p))]
    if new:
        print(f"Läser rivalernas kaptensval ({len(new)} lag-omgångar, bara första gången) ...")
    got = fetch_many(list(paths.values()), permanent=True)
    mc = {e["id"]: e.get("most_captained") for e in done}
    for r in rivals:
        caps = []
        for e in done:
            pk = got.get(paths[(r["entry"], e["id"])])
            if pk and pk.get("active_chip") != "freehit":
                c = next((x["element"] for x in pk.get("picks", []) if x.get("is_captain")), None)
                if c:
                    caps.append((e["id"], c))
        if not caps:
            continue
        follow = sum(1 for g, c in caps if c == mc.get(g)) / len(caps)
        r["_tau"] = 0.8 if follow >= 0.6 else 1.6 if follow <= 0.2 else 1.1
        r["_hist"] = {}
        for _, c in caps:
            r["_hist"][c] = r["_hist"].get(c, 0.0) + 1 / len(caps)
        r["_follow"] = follow


def load_rivals(D, cfg):
    """Effektivt ägande (EO) i jämförelsegruppen: 1 per startspelare, 2 för kapten, 3 för TC."""
    D.ref = None
    D.glob_own = {i: f(p.get("selected_by_percent")) / 100 for i, p in D.players.items()}
    lid = cfg.get("league")
    if not lid:
        return
    lid = int(lid)
    me = int(cfg["team_id"])
    try:
        info = next((l for l in D.entry["leagues"]["classic"] if l["id"] == lid), None)
        rank = (info or {}).get("entry_rank") or 1
        size = (info or {}).get("rank_count") or 50
        page = 1 if lid == 314 or size <= 50 else (rank - 1) // 50 + 1
        st = fetch(f"leagues-classic/{lid}/standings/?page_standings={page}")
    except Exception as e:
        print(f"  ! kunde inte hämta ligan ({e})")
        return
    rows = st.get("standings", {}).get("results", [])
    name = st.get("league", {}).get("name", "Ligan")
    rivals = [r for r in rows if r["entry"] != me][:50]
    if not rivals:
        return
    print(f"Hämtar {len(rivals)} lag i {name} ...")
    paths = [f"entry/{r['entry']}/event/{D.pick_gw}/picks/" for r in rivals]
    got = fetch_many(paths, permanent=True)
    eo, own, cap = {}, {}, {}
    n = 0
    chips = {}
    for r, path in zip(rivals, paths):
        pk = got.get(path)
        if not pk:
            continue
        n += 1
        ch = pk.get("active_chip")
        if ch:
            chips[ch] = chips.get(ch, 0) + 1
        for x in pk.get("picks", []):
            e = x["element"]
            own[e] = own.get(e, 0) + 1
            eo[e] = eo.get(e, 0) + x.get("multiplier", 1)
            if x.get("is_captain"):
                cap[e] = cap.get(e, 0) + 1
        r["_picks"] = {x["element"] for x in pk.get("picks", [])}
        r["_squad"] = [x["element"] for x in pk.get("picks", [])]
        r["_fh"] = ch == "freehit"
        r["_cap"] = next((x["element"] for x in pk.get("picks", []) if x.get("is_captain")), None)
    if n == 0:
        return
    fh = [r for r in rivals if r.get("_fh") and D.pick_gw > 1]
    if fh:
        fpaths = [f"entry/{r['entry']}/event/{D.pick_gw - 1}/picks/" for r in fh]
        fgot = fetch_many(fpaths, permanent=True)
        for r, path in zip(fh, fpaths):
            if fgot.get(path):
                r["_squad"] = [x["element"] for x in fgot[path].get("picks", [])]
    D.ref = {
        "id": lid, "name": name, "n": n, "page": page, "rows": rows, "rivals": rivals,
        "eo": {i: v / n for i, v in eo.items()}, "own": {i: v / n for i, v in own.items()},
        "cap": {i: v / n for i, v in cap.items()}, "chips": chips,
        "me": next((r for r in rows if r["entry"] == me), None),
        "has_next": bool(st.get("standings", {}).get("has_next")),
    }
    try:
        rival_habits(D, [r for r in rivals if r.get("_squad")])
    except Exception as e:                 # vanorna är ett tillägg - får aldrig stoppa körningen
        print(f"  ! kunde inte läsa kaptenshistorik ({e})")
    # framåtblickande EO och kaptenssannolikhet för nästa omgång
    g = D.gws[0]
    xp = D.xp[g]
    template = recent_template(D)
    eo_next, cap_next, m = {}, {}, 0
    for r in rivals:
        sq = [i for i in r.get("_squad", []) if i in D.players]
        if len(sq) < 11:
            continue
        xi = best_xi(sq, xp)[0]
        pr = captain_probs(D, xi, xp, template, r.get("_hist"), r.get("_tau", 1.1))
        r["_cap_next"] = pr
        m += 1
        for i in xi:
            eo_next[i] = eo_next.get(i, 0.0) + 1 + pr.get(i, 0.0)
            cap_next[i] = cap_next.get(i, 0.0) + pr.get(i, 0.0)
    if m:
        D.ref["eo_next"] = {i: v / m for i, v in eo_next.items()}
        D.ref["cap_next"] = {i: v / m for i, v in cap_next.items()}
    else:
        D.ref["eo_next"], D.ref["cap_next"] = D.ref["eo"], D.ref["cap"]
    D.ref["template"] = template


def eo_of(D, i):
    if D.ref:
        return D.ref["eo_next"].get(i, 0.0)
    return D.glob_own.get(i, 0.0)


def set_style(D, tol_move, tol_cap):
    """Spelstilen får välja difs bara när de ligger nära det bästa alternativet (begränsad risk).
    Minuspoäng, chips och Triple Captain avgörs alltid av förväntade poäng."""
    D.val = D.xp
    D.risk = tol_move
    D.tol_move = tol_move
    D.tol_cap = tol_cap


def dif_bonus(D, i):
    return D.tol_move * (1 - min(eo_of(D, i), 1.0))


def cap_share(D, i):
    if D.ref:
        return D.ref["cap_next"].get(i, 0.0)
    return D.glob_own.get(i, 0.0)


def pick_captain(D, xi, xp, safe=False):
    order = sorted(xi, key=lambda i: -xp[i])
    best = order[0]
    if safe or D.tol_cap <= 0:
        return best, order[1]
    near = [i for i in order if xp[i] >= xp[best] - D.tol_cap]
    cap = min(near, key=lambda i: (cap_share(D, i), -xp[i]))
    vice = next(i for i in order if i != cap)
    return cap, vice

# ======================================================================= lag och byten


def best_xi(ids, tab):
    by = {1: [], 2: [], 3: [], 4: []}
    for i in ids:
        by[POS[i]].append(i)
    for k in by:
        by[k].sort(key=lambda i: -tab[i])
    xi = [i for k in (1, 2, 3, 4) for i in by[k][:XI_LIM[k][0]]]
    n = {k: XI_LIM[k][0] for k in by}
    rest = sorted((i for k in (2, 3, 4) for i in by[k][XI_LIM[k][0]:]), key=lambda i: -tab[i])
    bench_out = []
    for i in rest:
        if len(xi) < 11 and n[POS[i]] < XI_LIM[POS[i]][1]:
            xi.append(i)
            n[POS[i]] += 1
        else:
            bench_out.append(i)
    bench = by[1][XI_LIM[1][0]:] + bench_out
    order = sorted(xi, key=lambda i: -tab[i])
    return xi, bench, order[0], order[1]


def formation_ok(ids):
    """Laglig elva enligt FPL (element_types: i dag 1 MV, 3-5 FÖR, 2-5 MIT, 1-3 ANF)."""
    c = {1: 0, 2: 0, 3: 0, 4: 0}
    for i in ids:
        c[POS[i]] += 1
    return all(XI_LIM[k][0] <= c[k] <= XI_LIM[k][1] for k in c)


def bench_cover(xi, bench, pts, p0):
    """Förväntade inhoppspoäng, som FPL:s automatiska byten: en startspelare som inte spelar byts mot första
    bänkspelaren i bänkordningen som ger en laglig elva (målvakt mot målvakt). Den mest osäkra startspelaren
    byts först."""
    if not p0:
        return 0.0
    field, left = list(xi), list(bench)
    v = 0.0
    risky = sorted((i for i in xi if p0.get(i, 0) > 0.02), key=lambda i: -p0[i])
    for o in risky:
        gk = POS[o] == 1
        for b in left:
            if (POS[b] == 1) != gk:
                continue
            new = [x for x in field if x != o] + [b]
            if gk or formation_ok(new):
                field = new
                left.remove(b)
                v += p0[o] * pts[b]
                break
    return v


AUTOSUB_MAX_UNC = 8    # så många osäkra spelare (av 15) räknas exakt, 2^8 = 256 scenarier; övriga räknas med sitt snitt


def autosub_exact(xi, bench, pts, p0):
    """Förväntade poäng för elvan med FPL:s automatiska byten, räknat exakt över scenarier (utan kapten):
    - flera startspelare kan utebli samtidigt, och bänkspelare kan också utebli (då tas nästa i bänkordningen)
    - målvakt byts bara mot bänkens målvakt; utespelare byts i bänkordning bara om elvan blir laglig
    - startspelare behandlas i ordningen MV, FÖR, MIT, ANF (som FPL)
    pts = xP (inklusive risken att inte spela), p0 = chans att inte spela alls. Spelarna antas oberoende."""
    p0 = p0 or {}
    players = list(xi) + list(bench)
    q = {i: clamp(p0.get(i, 0.0), 0.0, 1.0) for i in players}
    unc = sorted((i for i in players if 0.01 < q[i] < 0.999), key=lambda i: -q[i])[:AUTOSUB_MAX_UNC]
    out_always = {i for i in players if q[i] >= 0.999}
    cond = {i: (pts[i] / (1 - q[i]) if i in unc else pts[i]) for i in players}   # poäng givet att han spelar
    xi_order = sorted(xi, key=lambda i: POS[i])
    gk_bench = [b for b in bench if POS[b] == 1]
    out_bench = [b for b in bench if POS[b] != 1]
    total = 0.0
    n = len(unc)
    for mask in range(1 << n):
        pr = 1.0
        absent = set(out_always)
        for k, i in enumerate(unc):
            if mask >> k & 1:
                absent.add(i)
                pr *= q[i]
            else:
                pr *= 1 - q[i]
        if pr < 1e-9:
            continue
        field = [i for i in xi_order if i not in absent]
        used = set()
        for o in xi_order:
            if o not in absent:
                continue
            pool = gk_bench if POS[o] == 1 else out_bench
            for b in pool:
                if b in absent or b in used:
                    continue
                if POS[o] == 1 or _formation_possible(field + [b]):
                    field.append(b)
                    used.add(b)
                    break
        total += pr * sum(cond[i] for i in field)
    return total


def _formation_possible(field):
    """Ett inhopp godkänns om elvan kan bli laglig: inga positioner över max (5 FÖR, 5 MIT, 3 ANF) och
    minimikraven (3 FÖR, 2 MIT, 1 ANF) går fortfarande att nå med de platser som är kvar."""
    c = {1: 0, 2: 0, 3: 0, 4: 0}
    for i in field:
        c[POS[i]] += 1
    if c[2] > 5 or c[3] > 5 or c[4] > 3 or c[1] > 1:
        return False
    need = max(0, 3 - c[2]) + max(0, 2 - c[3]) + max(0, 1 - c[4])
    open_slots = 11 - len(field)
    return need <= open_slots


def captain_exact(cap, vice, pts, p0):
    """Kaptenens extra poäng: kaptenen om han spelar, annars vicekaptenen om han spelar (FPL:s regel)."""
    p0 = p0 or {}
    qc, qv = clamp(p0.get(cap, 0.0), 0, 1), clamp(p0.get(vice, 0.0), 0, 1)
    cc = pts[cap] / (1 - qc) if qc < 0.999 else 0.0
    cv = pts[vice] / (1 - qv) if qv < 0.999 else 0.0
    return (1 - qc) * cc + qc * (1 - qv) * cv


def gw_points(ids, sel, pts, chip=None, p0=None):
    xi, bench, cap, _ = best_xi(ids, sel)
    s = sum(pts[i] for i in xi) + pts[cap] * (2 if chip == "3xc" else 1)
    if chip == "bboost":
        s += sum(pts[i] for i in bench)
    else:
        s += bench_cover(xi, bench, pts, p0)
    return s


def horizon_value(ids, D, k0, only=None, true=False):
    gws = [D.gws[only]] if only is not None else D.gws[k0:]
    v = 0.0
    for j, gw in enumerate(gws):
        sel = D.val[gw]
        v += (DISCOUNT ** j) * gw_points(ids, sel, D.xp[gw] if true else sel, p0=D.p0[gw])
    return v


def club_ok(ids, limit=3):
    c = {}
    for i in ids:
        c[CLUB[i]] = c.get(CLUB[i], 0) + 1
        if c[CLUB[i]] > limit:
            return False
    return True


def candidates(D, k0, only, exclude, per_pos):
    gws = [D.gws[only]] if only is not None else D.gws[k0:]
    score = {}
    for i, p in D.players.items():
        if i in exclude or p.get("status") in ("u", "n"):
            continue
        score[i] = sum((DISCOUNT ** j) * D.val[gw][i] for j, gw in enumerate(gws))
    out = {}
    for pos in POS_NAME:
        lst = [i for i in score if POS[i] == pos]
        lst.sort(key=lambda i: -score[i])
        out[pos] = lst[:per_pos]
    return out


def search_moves(D, squad, bank, sell, k0, only=None, per_pos=35, pair_pool=45, avoid=()):
    base = horizon_value(squad, D, k0, only)
    cand = candidates(D, k0, only, set(squad) | set(avoid), per_pos)
    singles = []
    for o in squad:
        rest = [x for x in squad if x != o]
        for i in cand[POS[o]]:
            new = rest + [i]
            if not club_ok(new, D.team_limit):
                continue
            gain = horizon_value(new, D, k0, only) - base
            singles.append((gain, o, i, D.cost[i] - sell[o]))
    singles.sort(key=lambda s: -s[0])
    tie = only is None and getattr(D, "tol_move", 0) > 0
    best1 = None
    for s_ in singles:
        if s_[3] > bank:
            continue
        sc = s_[0] + (dif_bonus(D, s_[2]) if tie else 0.0)
        if best1 is None or sc > best1[4] + best1[0]:
            best1 = (s_[0], s_[1], s_[2], s_[3], sc - s_[0])
    best2 = None
    pool = singles[:pair_pool]
    for a, b in itertools.combinations(pool, 2):
        if a[1] == b[1] or a[2] == b[2] or a[3] + b[3] > bank:
            continue
        new = [x for x in squad if x not in (a[1], b[1])] + [a[2], b[2]]
        if not club_ok(new, D.team_limit):
            continue
        g = horizon_value(new, D, k0, only) - base
        bon = (dif_bonus(D, a[2]) + dif_bonus(D, b[2])) if tie else 0.0
        if best2 is None or g + bon > best2[0] + best2[3]:
            best2 = (g, [(a[1], a[2]), (b[1], b[2])], a[3] + b[3], bon)
    return best1, best2


def top_moves(D, squad, bank, sell, avoid=(), n=8):
    """De bästa enskilda bytena just nu (inom budget), med vinst i riktiga xP."""
    base_v = horizon_value(squad, D, 0)
    cand = candidates(D, 0, None, set(squad) | set(avoid), 30)
    out = []
    for o in squad:
        rest = [x for x in squad if x != o]
        for i in cand[POS[o]]:
            if D.cost[i] - sell[o] > bank:
                continue
            new = rest + [i]
            if not club_ok(new, D.team_limit):
                continue
            out.append((horizon_value(new, D, 0) - base_v, o, i))
    out.sort(key=lambda x: -x[0])
    res, seen = [], set()
    for g, o, i in out:
        if i in seen or g <= 0:
            continue
        seen.add(i)
        res.append((g, o, i))
        if len(res) == n:
            break
    return res


def apply_moves(squad, bank, sell, moves, D):
    squad = list(squad)
    sell = dict(sell)
    for o, i in moves:
        squad.remove(o)
        squad.append(i)
        bank += sell.pop(o) - D.cost[i]
        sell[i] = D.cost[i]
    return squad, bank, sell


try:
    import pulp                     # valfritt: exakt optimering av Wildcard/Free Hit om paketet finns
except Exception:
    pulp = None


def milp_squad(D, squad, bank, sell, k0, only=None, avoid=()):
    """Heltalsoptimering (pulp/CBC): bästa 15 med budget, 3 per klubb, elva och kapten per omgång.
    Returnerar None om pulp saknas eller lösningen inte hittas."""
    if pulp is None:
        return None
    gws = [D.gws[only]] if only is not None else D.gws[k0:]
    w = {gw: DISCOUNT ** j for j, gw in enumerate(gws)}
    pool = set(squad)
    for lst in candidates(D, k0, only, set(avoid), 45).values():
        pool.update(lst)
    pool = [i for i in pool if i not in avoid or i in squad]
    price = {i: (sell[i] if i in squad else D.cost[i]) for i in pool}
    budget = bank + sum(sell[i] for i in squad)
    m = pulp.LpProblem("fpl", pulp.LpMaximize)
    if hasattr(m, "add_variable"):            # PuLP 4
        def var(n):
            return m.add_variable(n, cat="Binary")
    else:                                     # PuLP 2
        def var(n):
            return pulp.LpVariable(n, cat="Binary")
    y = {i: var(f"y{i}") for i in pool}
    x = {(i, g): var(f"x{i}_{g}") for i in pool for g in gws}
    c = {(i, g): var(f"c{i}_{g}") for i in pool for g in gws}
    m += pulp.lpSum(w[g] * D.val[g][i] * (x[i, g] + c[i, g] + 0.1 * (y[i] - x[i, g])) for i in pool for g in gws)
    m += pulp.lpSum(y.values()) == 15
    m += pulp.lpSum(price[i] * y[i] for i in pool) <= budget
    for pos, n in SQUAD_SHAPE.items():
        m += pulp.lpSum(y[i] for i in pool if POS[i] == pos) == n
    for t in {CLUB[i] for i in pool}:
        m += pulp.lpSum(y[i] for i in pool if CLUB[i] == t) <= D.team_limit      # F4: från API:t
    lim = XI_LIM
    for g in gws:
        m += pulp.lpSum(x[i, g] for i in pool) == 11
        m += pulp.lpSum(c[i, g] for i in pool) == 1
        for pos, (lo, hi) in lim.items():
            s_ = pulp.lpSum(x[i, g] for i in pool if POS[i] == pos)
            m += s_ >= lo
            m += s_ <= hi
        for i in pool:
            m += x[i, g] <= y[i]
            m += c[i, g] <= x[i, g]
    try:
        cbc = getattr(pulp, "PULP_CBC_CMD", None)
        m.solve(cbc(msg=False, timeLimit=20) if cbc else None)
    except Exception:
        return None
    if pulp.LpStatus[m.status] != "Optimal":
        return None
    new = [i for i in pool if y[i].value() and y[i].value() > 0.5]
    if len(new) != 15:
        return None
    moves = pair_moves(D, squad, new)
    return apply_moves(squad, bank, sell, moves, D)


def optimize_squad(D, squad, bank, sell, k0, only=None, avoid=(), rounds=40):
    """Wildcard/Free Hit: lokal sökning (bästa enkel- eller dubbelbyte tills inget förbättrar).
    Finns pulp jämförs resultatet med heltalsoptimeringen och det bästa behålls."""
    exact = milp_squad(D, squad, bank, sell, k0, only, avoid)
    for _ in range(rounds):
        b1, b2 = search_moves(D, squad, bank, sell, k0, only, per_pos=25, pair_pool=35, avoid=avoid)
        opts = []
        if b1 and b1[0] > 0.05:
            opts.append((b1[0], [(b1[1], b1[2])]))
        if b2 and b2[0] > 0.05:
            opts.append((b2[0], b2[1]))
        if not opts:
            break
        _, mv = max(opts, key=lambda o: o[0])
        squad, bank, sell = apply_moves(squad, bank, sell, mv, D)
    if exact and exact[1] >= 0 and horizon_value(exact[0], D, k0, only) > horizon_value(squad, D, k0, only) + 0.01:
        return exact
    return squad, bank, sell


def pair_moves(D, before, after):
    """Parar ihop ut/in per position (dyrast mot dyrast) så att det aldrig står 'försvarare -> målvakt'."""
    outs = [x for x in before if x not in after]
    ins = [x for x in after if x not in before]
    pairs = []
    for pos in POS_NAME:
        o = sorted([x for x in outs if POS[x] == pos], key=lambda x: -D.cost[x])
        i = sorted([x for x in ins if POS[x] == pos], key=lambda x: -D.cost[x])
        pairs += list(zip(o, i))
    return pairs


def move_cost(D, ft, used):
    """Vad nästa byte kostar: minuspoäng om de fria är slut, annars värdet av att spara bytet. Värdet avtar med
    antalet sparade byten: att gå från 1 till 2 fria är värt mest, att gå från 4 till 5 minst."""
    if used >= ft:
        return HIT_COST + HIT_BUFFER
    n_next = ft - used + 1            # fria byten nästa omgång om det här bytet sparas
    if n_next > D.max_ft:             # byte som annars skulle gå förlorat
        return 0.0
    return ROLL_VALUE * ROLL_DECAY ** max(0, n_next - 2)


def simulate(D, ft, bank, chips_at, avoid, hold=False, first=None):
    """hold=True: inget byte i första omgången. first=[(ut, in)]: just de bytena i första omgången.
    Båda används bara för att jämföra strategier. Annars som vanligt."""
    squad, sell = list(D.squad), dict(D.sell)
    plan = []
    for k, gw in enumerate(D.gws):
        chip = chips_at.get(gw)
        step = {"gw": gw, "chip": chip, "ft_before": ft, "moves": [], "hits": 0, "gain": 0.0}
        start = list(squad)
        if chip == "wildcard":
            squad, bank, sell = optimize_squad(D, squad, bank, sell, k, avoid=avoid)
            step["moves"] = pair_moves(D, start, squad)
            step["gain"] = horizon_value(squad, D, k, true=True) - horizon_value(start, D, k, true=True)
            play = squad
        elif chip == "freehit":
            fh, _, _ = optimize_squad(D, squad, bank, sell, k, only=k, avoid=avoid)
            step["moves"] = pair_moves(D, squad, fh)
            step["gain"] = horizon_value(fh, D, k, only=k, true=True) - horizon_value(squad, D, k, only=k, true=True)
            play = fh
        else:
            used, moves = 0, []
            if first and k == 0:
                squad, bank, sell = apply_moves(squad, bank, sell, first, D)
                moves, used = list(first), len(first)
            while used < 15 and not ((hold or first) and k == 0):   # ingen godtycklig gräns: så länge nettovinsten är positiv (högst hela truppen)
                b1, b2 = search_moves(D, squad, bank, sell, k, avoid=avoid)
                c1 = move_cost(D, ft, used)
                c2 = c1 + move_cost(D, ft, used + 1)
                opts = []
                if b1 and b1[0] > MIN_GAIN:
                    bon = b1[4] if used + 1 <= ft else 0.0          # dif-bonus aldrig för minuspoäng
                    opts.append((b1[0] + bon - c1, [(b1[1], b1[2])]))
                if b2 and b2[0] > 2 * MIN_GAIN:
                    bon = b2[3] if used + 2 <= ft else 0.0
                    opts.append((b2[0] + bon - c2, b2[1]))
                cap = getattr(D, "hit_cap", None)                    # risknivån Chans: tak för minuspoäng
                opts = [o for o in opts if o[0] > 0 and (cap is None or used + len(o[1]) - ft <= cap)]
                if not opts:
                    break
                _, mv = max(opts, key=lambda o: o[0])                # total nettovinst
                squad, bank, sell = apply_moves(squad, bank, sell, mv, D)
                moves += mv
                used += len(mv)
            hits = max(0, used - ft)
            if moves:
                step["gain"] = horizon_value(squad, D, k, true=True) - horizon_value(start, D, k, true=True)
            step.update(moves=moves, hits=hits)
            ft = min(D.max_ft, max(0, ft - used) + 1)
            play = squad
        xp, sel = D.xp[gw], D.val[gw]
        xi, bench, _, _ = best_xi(play, sel)          # plan B/C väljer elva och kapten på sina egna värden
        cap, vice = pick_captain(D, xi, sel, safe=(chip == "3xc"))
        base = autosub_exact(xi, bench, xp, D.p0[gw])  # elvan + automatiska byten, exakt
        capb = captain_exact(cap, vice, xp, D.p0[gw])  # kaptenens extra poäng, vicekaptenen om han inte spelar
        all15 = sum(xp[i] for i in xi + bench)
        pts = (all15 if chip == "bboost" else base) + capb * (2 if chip == "3xc" else 1)
        order = sorted(xi, key=lambda i: -xp[i])
        safe_cap = captain_exact(order[0], order[1], xp, D.p0[gw])
        step.update(xi=xi, bench=bench, cap=cap, vice=vice, bank=bank, squad=list(play),
                    pts=pts - HIT_COST * step["hits"], bench_pts=sum(xp[i] for i in bench),
                    bb_extra=all15 - base,             # Bench Boost: bara det som inte redan kommer via automatiska byten
                    autosub_pts=base - sum(xp[i] for i in xi),
                    cap_pts=capb, safe_cap_pts=safe_cap)
        step["ft_after"] = ft
        plan.append(step)
    return plan


# ======================================================================= tre planer (A, B, C)

RISK_B = 0.06          # plan B: avdrag per poäng² varians (medel-varians). Ett val av hur försiktig planen ska vara,
                       # inte en skattning: kan inte kalibreras, bara visas tydligt
UP_C = 0.35            # plan C: andel av taket över snittet (P90 − xP) som räknas, gånger (1 − ägande i ligan)
HIT_CAP_C = 1          # nivån Chans får ta högst ett extra byte per omgång (−4): en gräns för hur dyr en chansning får bli
PLAN_INFO = {"A": ("Balans", "Flest förväntade poäng."),
             "B": ("Säker", "Undviker spelare med stor spridning (rotation, skaderisk, allt-eller-inget)."),
             "C": ("Chans", "Väljer spelare med högt tak som få i ligan har: för att klättra.")}
LEVELS = ("B", "A", "C")                          # i den ordning de visas: Säker, Balans, Chans
STYLE_LEVEL = {"0": "B", "1": "A", "2": "C"}      # spelstilen i inställningarna = nivån som är vald från början


def player_var(D, gw, i):
    """Varians för spelarens poäng i omgången: från poängfördelningen om den finns, annars varians/xP-kvoten."""
    q = D.unc.get(gw, {}).get(i)
    if q:
        return q["var"]
    return getattr(D, "unc_ratio", SIM_SCALE) * max(D.xp[gw].get(i, 0.0), 0.0)


def player_p90(D, gw, i):
    q = D.unc.get(gw, {}).get(i)
    if q:
        return float(q["p90"])
    return D.xp[gw].get(i, 0.0) + 1.2816 * math.sqrt(player_var(D, gw, i))


def variant_values(D, kind):
    """Urvalsvärden för plan B och C (planens poäng räknas alltid i vanlig xP)."""
    out = {}
    for gw in D.gws:
        xp = D.xp[gw]
        if kind == "B":
            out[gw] = {i: v - RISK_B * player_var(D, gw, i) for i, v in xp.items()}
        else:
            out[gw] = {i: v + UP_C * max(0.0, player_p90(D, gw, i) - v) * (1 - min(eo_of(D, i), 1.0))
                       for i, v in xp.items()}
    return out


def team_spread(D, step):
    """Spridning för lagets poäng i omgången (normalapproximation): sd, golv (P10), tak (P90) och snittägande i ligan."""
    gw = step["gw"]
    var = sum(player_var(D, gw, i) for i in step["xi"]) + 3 * player_var(D, gw, step["cap"])   # kaptenen räknas dubbelt
    if step["chip"] == "3xc":
        var += 5 * player_var(D, gw, step["cap"])
    if step["chip"] == "bboost":
        var += sum(player_var(D, gw, i) for i in step["bench"])
    sd = math.sqrt(max(var, 0.0))
    eo = sum(min(eo_of(D, i), 1.0) for i in step["xi"]) / 11
    return {"sd": sd, "p10": step["pts"] - 1.2816 * sd, "p90": step["pts"] + 1.2816 * sd, "eo": eo}


def strategies(D, ft, bank, chips_at, avoid, pl):
    """Huvudförslaget och två andra vägar för veckan: nästa bästa byte och att spara (eller två byten om planen sparar).
    Alla räknas med snabbsökningen och bästa byten efteråt, så att siffrorna går att jämföra även när solvern gjort plan A."""
    now = pl[0]
    if now["chip"] in ("wildcard", "freehit"):
        return []
    main = [tuple(m) for m in now["moves"]]
    tagna = {i for _, i in main}
    andra = [[(o, i)] for _, o, i in top_moves(D, D.squad, bank, D.sell, avoid) if i not in tagna]
    val = [("huvud", main)] + ([("byte", andra[0])] if andra else [])
    val += [("spara", [])] if main else ([("byte", andra[1])] if len(andra) > 1 else [])
    out = []
    for typ, mv in val:
        r = simulate(D, ft, bank, chips_at, avoid, hold=not mv, first=mv or None)
        out.append({"typ": typ, "mv": [list(m) for m in mv], "pts": [round(st["pts"], 2) for st in r], "hits": r[0]["hits"],
                    "bk": r[0]["bank"], "ft": r[0]["ft_after"], "sen": [[st["gw"], [list(m) for m in st["moves"]]] for st in r[1:3] if st["moves"] and st["chip"] != "freehit"]})
    return out


def plan_variants(D, ft, bank, chips_at, avoid, plan_a):
    """Plan B och C med samma chips som plan A. Snabbsökningen används (solvern bara för A)."""
    out = {"A": plan_a}
    D.strat = {}
    try:
        D.strat["A"] = strategies(D, ft, bank, chips_at, avoid, plan_a)
    except Exception as e:
        print(f"  ! kunde inte jämföra strategier ({e})")
    keep, tols = D.val, (D.tol_move, D.tol_cap)
    for kind, st in (("B", STYLES["0"]), ("C", STYLES["2"])):
        D.val = variant_values(D, kind)
        D.risk, D.tol_move, D.tol_cap = st[1], st[1], st[2]
        D.hit_cap = HIT_CAP_C if kind == "C" else None
        try:
            out[kind] = simulate(D, ft, bank, chips_at, avoid)
            D.strat[kind] = strategies(D, ft, bank, chips_at, avoid, out[kind])
        except Exception as e:
            print(f"  ! plan {kind} kunde inte räknas ({e})")
        finally:
            D.val, D.hit_cap = keep, None
            D.tol_move, D.tol_cap = tols
            D.risk = tols[0]
    return out


# ======================================================================= open-fpl-solver (valfri huvudmotor)

SOLVER_DIR = os.environ.get("FPL_SOLVER_DIR") or os.path.join(HERE, "solver")
SOLVER_NAME = "fplhjarna"
CHIP_SOLVER = {"wildcard": "wc", "freehit": "fh", "bboost": "bb", "3xc": "tc"}
SOLVER_CHIP = {"WC": "wildcard", "FH": "freehit", "BB": "bboost", "TC": "3xc"}


def expected_minutes(D, i, gw, k):
    ft = D.feat[i]
    nfx = len(D.fix[D.club[i]][gw])
    if not nfx:
        return 0.0
    ps = ps_for(D, i, gw)
    per = ps * ft["asm"] + (1 - ps) * ft["psub"] * SUB_MINUTES
    return per * nfx * availability(D, D.players[i], gw, k) * D.ban_ok.get(i, {}).get(gw, 1.0)


def solver_export(D, path, xp_tab=None):
    """Vår xP i solverns format: ID, Name, Pos, Value, Team, {gw}_Pts, {gw}_xMins."""
    import csv
    xp_tab = xp_tab or D.xp
    cols = ["ID", "Name", "Pos", "Value", "Team"]
    for gw in D.gws:
        cols += [f"{gw}_Pts", f"{gw}_xMins"]
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(cols)
        for i, p in D.players.items():
            row = [i, p["web_name"], "GDMF"[POS[i] - 1], D.cost[i] / 10, D.short[CLUB[i]]]
            for k, gw in enumerate(D.gws):
                m = expected_minutes(D, i, gw, k)
                row += [round(xp_tab[gw][i], 3) if m > 0 else 0, round(m, 1)]
            w.writerow(row)


def solver_objective(D):
    """Samma mål som snabbsökningen (F9): rabatt DISCOUNT per omgång, värdet av sparade byten från move_cost
    (ROLL_VALUE, ROLL_DECAY), minuspoäng HIT_COST + HIT_BUFFER, inget extra straff per byte och inget värde för pengar
    på banken. open-fpl-solver: ft_value_list[n] = värdet av det n:te fria bytet (dev/solver.py, ft_state_value)."""
    return {"objective": "decay", "decay_base": DISCOUNT,
            "ft_value_list": {str(n): round(ROLL_VALUE * ROLL_DECAY ** (n - 2), 4) for n in range(2, D.max_ft + 1)},
            "ft_use_penalty": None, "itb_value": 0.0, "hit_cost": HIT_COST + HIT_BUFFER}


def solver_settings(D, ft, bank, chips_at, avoid, vals=None):
    chip_limits = {"bb": 0, "wc": 0, "fh": 0, "tc": 0}
    allowed = {}
    for ch, a, b in D.chips_left:
        c = CHIP_SOLVER[ch]
        window = [g for g in D.gws if a <= g <= b]
        if not window:
            continue
        if b <= D.gws[-1]:                                   # chipet går ut inom perioden: solvern väljer omgång
            allowed[c] = window
        else:                                                # annars bara där chipplanen säger att det lönar sig
            gws = [g for g, ch2 in chips_at.items() if ch2 == ch and g in window]
            if gws:
                allowed[c] = gws
        if allowed.get(c):
            chip_limits[c] = 1
    picks = [{"element": i, "purchase_price": D.buy.get(i, D.cost[i]), "selling_price": D.sell[i],
              "element_type": POS[i]} for i in D.squad]
    team = {"chips": [c for c in D.hist.get("chips", [])], "picks": picks, "team_id": D.team_id,
            "transfers": {"bank": bank, "limit": ft, "made": 0}}
    return {
        "datasource": SOLVER_NAME, "team_data": "json_string", "team_json": json.dumps(team), "team_id": D.team_id,
        "horizon": len(D.gws), **solver_objective(D),
        # ingen godtycklig gräns för minuspoäng (fas 5): bara kostnaden per extra byte avgör
        "weekly_hit_limit": 15, "hit_limit": 15 * len(D.gws), "no_transfer_last_gws": 0, "xmin_lb": 200,
        "chip_limits": chip_limits, "allowed_chip_gws": allowed, "use_wc": [], "use_bb": [], "use_fh": [], "use_tc": [],
        "num_iterations": 3, "iteration_criteria": "this_gw_transfer_in_out", "secs": 90, "gap": 0.005,
        "banned": list(avoid), "locked": [], "keep_top_ev_percent": 10, "ev_per_price_cutoff": 20,
        "print_squads": False, "print_result_table": False, "print_transfer_chip_summary": False,
        "export_image": 0, "verbose": False, "solutions_file": "",
    }


def plan_from_squads(D, ft, bank, weeks):
    """Bygger samma planstruktur som simulate() från solverns trupper per omgång."""
    plan, prev, base = [], list(D.squad), list(D.squad)
    sell = dict(D.sell)
    base_bank, base_sell = bank, sell
    for k, (gw, w) in enumerate(weeks):
        chip = w["chip"]
        squad = w["squad"]
        xp = D.xp[gw]
        moves = pair_moves(D, prev, squad)
        if moves and all(o in sell for o, _ in moves):     # F1: banken följer bytena (som simulate/apply_moves)
            _, bank, sell = apply_moves(prev, bank, sell, moves, D)
        nt = len(moves)
        hits = 0 if chip in ("wildcard", "freehit") else max(0, nt - ft)
        step = {"gw": gw, "chip": chip, "ft_before": ft, "moves": moves, "hits": hits}
        step["gain"] = (horizon_value(squad, D, k, true=True) - horizon_value(prev, D, k, true=True)) if moves else 0.0
        xi = [i for i in w["xi"] if i in squad] or best_xi(squad, xp)[0]
        bench = [i for i in w["bench"] if i in squad]
        if len(xi) != 11 or len(bench) != 4:
            xi, bench, _, _ = best_xi(squad, xp)
        cap = w["cap"] if w["cap"] in xi else pick_captain(D, xi, xp)[0]
        vice = w["vice"] if w["vice"] in xi and w["vice"] != cap else max((i for i in xi if i != cap), key=lambda i: xp[i])
        base_p = autosub_exact(xi, bench, xp, D.p0[gw])
        capb = captain_exact(cap, vice, xp, D.p0[gw])
        all15 = sum(xp[i] for i in xi + bench)
        pts = (all15 if chip == "bboost" else base_p) + capb * (2 if chip == "3xc" else 1)
        order = sorted(xi, key=lambda i: -xp[i])
        if "bank" in w:                                    # solvern angav banken själv
            bank = w["bank"]
        step.update(xi=xi, bench=bench, cap=cap, vice=vice, bank=bank, squad=list(squad), pts=pts - HIT_COST * hits,
                    bench_pts=sum(xp[i] for i in bench), bb_extra=all15 - base_p, autosub_pts=base_p - sum(xp[i] for i in xi),
                    cap_pts=capb, safe_cap_pts=captain_exact(order[0], order[1], xp, D.p0[gw]))
        if chip in ("wildcard", "freehit"):
            ft_next = ft
        else:
            ft_next = min(D.max_ft, max(0, ft - nt) + 1)
        step["ft_after"] = ft = ft_next
        plan.append(step)
        prev = base if chip == "freehit" else squad
        if chip == "freehit":                              # truppen och banken återställs efter Free Hit
            bank, sell = base_bank, base_sell
        else:
            base = squad
            base_bank, base_sell = bank, sell
    return plan


def run_solver(D, ft, bank, chips_at, avoid):
    """Kör open-fpl-solver om den finns (GitHub Actions). Returnerar [plan för iter 0, 1, 2] eller None."""
    import csv, subprocess, shutil, glob
    run_dir = os.path.join(SOLVER_DIR, "run")
    if not os.path.isfile(os.path.join(run_dir, "solve.py")) or not shutil.which("uv"):
        return None
    data_dir = os.path.join(SOLVER_DIR, "data")
    res_dir = os.path.join(data_dir, "results")
    os.makedirs(res_dir, exist_ok=True)
    for old in glob.glob(os.path.join(res_dir, f"{SOLVER_NAME}_*.csv")):
        os.remove(old)
    solver_export(D, os.path.join(data_dir, f"{SOLVER_NAME}.csv"), getattr(D, "xp_mix", None))
    cfg_path = os.path.join(data_dir, f"{SOLVER_NAME}_settings.json")
    with open(cfg_path, "w", encoding="utf-8") as fh:
        json.dump(solver_settings(D, ft, bank, chips_at, avoid), fh, ensure_ascii=False, indent=1)
    try:
        r = subprocess.run(["uv", "run", "python", "solve.py", "--config", cfg_path], cwd=run_dir,
                           capture_output=True, text=True, timeout=420)
    except Exception as e:
        print(f"  ! solvern kunde inte köras ({e}), snabbsökning används")
        return None
    files = sorted(glob.glob(os.path.join(res_dir, f"{SOLVER_NAME}_*.csv")))
    if r.returncode != 0 or not files:
        print("  ! solvern misslyckades, snabbsökning används:", (r.stderr or r.stdout).strip().splitlines()[-1:])
        return None
    by_iter = {}
    for fp in files:
        it = int(os.path.splitext(fp)[0].rsplit("_", 1)[1])
        by_iter[it] = fp
    plans = []
    for it in sorted(by_iter):
        weeks = {}
        with open(by_iter[it], encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                gw, pid = int(float(row["week"])), int(float(row["id"]))
                if gw not in D.gws:
                    continue
                w = weeks.setdefault(gw, {"squad": [], "xi": [], "bench": [], "cap": None, "vice": None, "chip": None})
                if float(row["squad"]) > 0.5:
                    w["squad"].append(pid)
                if float(row["lineup"]) > 0.5:
                    w["xi"].append(pid)
                elif float(row["bench"]) >= 0 and float(row["squad"]) > 0.5:
                    w["bench"].append((float(row["bench"]), pid))
                if float(row["captain"]) > 0.5:
                    w["cap"] = pid
                if float(row["vicecaptain"]) > 0.5:
                    w["vice"] = pid
                if row.get("chip"):
                    w["chip"] = SOLVER_CHIP.get(row["chip"])
        ok = True
        for w in weeks.values():
            w["bench"] = [p for _, p in sorted(w["bench"])]
            if w["chip"] == "freehit" or len(w["squad"]) != 15:     # solvern markerar FH-laget i lineup/bench
                w["squad"] = w["xi"] + w["bench"]
            ok = ok and len(w["squad"]) == 15
        if not ok or sorted(weeks) != D.gws:
            continue
        try:
            plans.append(plan_from_squads(D, ft, bank, [(g, weeks[g]) for g in D.gws]))
        except Exception as e:
            print(f"  ! kunde inte läsa solverns plan {it} ({e})")
    return plans or None


def chip_values(D, plan, avoid):
    vals = {c: {} for c in CHIP_NAME}
    for k, st in enumerate(plan):
        gw = st["gw"]
        xp = D.xp[gw]
        vals["bboost"][gw] = st.get("bb_extra", st["bench_pts"])    # utöver normala automatiska byten
        vals["3xc"][gw] = st["safe_cap_pts"]
        base_pts = gw_points(st["squad"], D.val[gw], xp, p0=D.p0[gw])
        sell = {i: D.sell.get(i, D.cost[i]) for i in st["squad"]}
        fh, _, _ = optimize_squad(D, st["squad"], st["bank"], sell, k, only=k, avoid=avoid, rounds=25)
        vals["freehit"][gw] = gw_points(fh, D.val[gw], xp, p0=D.p0[gw]) - base_pts
        if k < len(plan) - 1:
            wc, _, _ = optimize_squad(D, st["squad"], st["bank"], sell, k, avoid=avoid, rounds=25)
            vals["wildcard"][gw] = (horizon_value(wc, D, k, true=True) - horizon_value(st["squad"], D, k, true=True)
                                    - 1.5 * (len(plan) - k - 1))
        else:
            vals["wildcard"][gw] = 0.0
    return vals


def far_chip_values(D, squad):
    """Uppskattat chipvärde för omgångar efter planperioden: snitt-xP per match × antal matcher (fångar dubbel-
    och blankomgångar). Free Hit räknas mot ett fritt valt lag (×0,7 för budgeten)."""
    rate = {}
    for i in D.players:
        n = sum(len(D.fix[D.club[i]][g]) for g in D.gws)
        rate[i] = D.xp_h[i] / n if n else 0.0
    out = {c: {} for c in CHIP_NAME}
    for g in D.future:
        if g in D.gws:
            continue
        est = {i: rate[i] * len(D.fix[D.club[i]][g]) for i in D.players}
        xi, bench, cap, _ = best_xi(squad, est)
        mine = sum(est[i] for i in xi) + est[cap]
        out["bboost"][g] = sum(est[i] for i in bench)
        out["3xc"][g] = est[cap]
        best, clubs = [], {}
        for pos, n in ((1, 1), (2, 4), (3, 4), (4, 2)):
            for i in sorted((i for i in D.players if POS[i] == pos), key=lambda i: -est[i]):
                if len([x for x in best if POS[x] == pos]) >= n:
                    break
                if clubs.get(D.club[i], 0) < D.team_limit:
                    best.append(i)
                    clubs[D.club[i]] = clubs.get(D.club[i], 0) + 1
        fh = sum(est[i] for i in best) + max(est[i] for i in best)
        out["freehit"][g] = max(0.0, 0.7 * (fh - mine))
    return out


def assign_chips(D, vals, far=None):
    items = []
    far = far or {c: {} for c in CHIP_NAME}
    for ch, a, b in D.chips_left:
        gws = [g for g in D.gws if a <= g <= b]
        expires = b <= D.gws[-1]
        later = [v for g, v in far.get(ch, {}).items() if a <= g <= b]
        if expires:
            reserve = 0.0
        elif ch == "wildcard" or not later:
            reserve = RESERVE[ch]
        else:
            # bästa kända värdet senare i fönstret (×0,8), men aldrig under golvet: blank- och dubbelomgångar
            # läggs in först när cupschemat är klart, så de kända värdena underskattar vad chipet blir värt
            reserve = max(0.8 * max(later), RESERVE[ch])
        items.append((ch, a, b, gws, reserve, expires))
    best, best_sc = {}, -1e9
    for choice in itertools.product(*[[None] + it[3] for it in items]):
        used = [g for g in choice if g is not None]
        if len(used) != len(set(used)):
            continue
        fh = sorted(g for it, g in zip(items, choice) if g is not None and it[0] == "freehit")
        if any(b - a == 1 for a, b in zip(fh, fh[1:])):          # FPL: inte Free Hit två omgångar i rad
            continue
        sc = sum(vals[it[0]].get(g, 0) - it[4] for it, g in zip(items, choice) if g is not None)
        if sc > best_sc:
            best_sc, best = sc, dict(zip([(it[0], it[1]) for it in items], choice))
    info = []
    for it in items:
        g = best.get((it[0], it[1]))
        allv = {x: vals[it[0]].get(x, 0) for x in it[3]}
        allv.update({x: v for x, v in far.get(it[0], {}).items() if it[1] <= x <= it[2]})
        ranked = sorted(allv, key=lambda x: -allv[x])
        top = ranked[0] if ranked else None
        second = ranked[1] if len(ranked) > 1 else None
        val = vals[it[0]].get(g, 0) if g else None
        info.append({"chip": it[0], "start": it[1], "stop": it[2], "gw": g,
                     "value": val,
                     "best_gw": top, "best_val": allv.get(top) if top else None,
                     "second_gw": second, "second_val": allv.get(second) if second else None,
                     # alternativkostnad: vad chipet väntas ge om det sparas (0 om det går ut inom planen)
                     "net": (val - it[4]) if g else None,
                     "expires": it[5], "reserve": it[4]})
    chips_at = {v: k[0] for k, v in best.items() if v is not None}
    return chips_at, info

# ======================================================================= träffsäkerhet

HISTORY = os.path.join(DATA_PROC, "prognoser")


def save_xp_history(D, plan):
    """Sparar nästa omgångs prognoser från alla källor: egen modell, SquadPilot, FPL:s ep_next och blandningen.
    Skrivs över vid varje körning fram till deadline, sedan rörs filen aldrig."""
    try:
        os.makedirs(HISTORY, exist_ok=True)
        gw = D.gws[0]
        fp = os.path.join(HISTORY, f"xp_gw{gw}.json")
        dl = parse_time(D.deadline)
        if dl and datetime.now(timezone.utc) >= dl and os.path.exists(fp):
            return
        st = plan[0]
        ours = getattr(D, "xp_ours", D.xp).get(gw, {})
        r2 = lambda d: {str(i): round(v, 2) for i, v in d.items() if v >= 0.05}
        data = {"gw": gw, "taken_at": datetime.now(timezone.utc).isoformat(timespec="minutes"), "version": VERSION,
                "ours": r2(ours), "squadpilot": r2((getattr(D, "xp_sp", {}) or {}).get(gw, {})),
                "fpl_ep": r2({i: f(p.get("ep_next")) for i, p in D.players.items()}),
                "fplcat": r2({i: f(v[gw].get("xp")) for i, v in (getattr(D, "fcat", {}) or {}).items()
                              if gw in v and v[gw].get("xp") is not None}),
                **{"prog_" + k: r2({i: v[gw] for i, v in (getattr(D, "alt", None) or {}).get(k, {}).items() if gw in v}) for k in ALT_NAME},
                "fpl_ep_this": r2({i: f(p.get("ep_this")) for i, p in D.players.items()}),
                "blend": r2(D.xp[gw]),
                # för backtest (fas 4): startchans, chans till 0 minuter, förväntade minuter, golv, tak och chans till 10+
                "pstart": {str(i): round(d.get("_pstart", 0.0) * d.get("_avail", 1.0), 3)
                           for i, d in getattr(D, "parts", {}).get(gw, {}).items() if d.get("_n")},
                "p0": {str(i): round(v, 3) for i, v in getattr(D, "p0", {}).get(gw, {}).items() if v < 0.999},
                "em": {str(i): round(d.get("_em", 0.0) * d.get("_avail", 1.0), 1)
                       for i, d in getattr(D, "parts", {}).get(gw, {}).items() if d.get("_n")},
                "unc": {str(i): [q["p10"], q["med"], q["p90"], round(q["p10plus"], 4)]
                        for i, q in getattr(D, "unc", {}).get(gw, {}).items()},
                "sp_weight": round(getattr(D, "sp_weight", SP_W), 2) if getattr(D, "sp", None) else 0,
                "team_xp": round(st["pts"], 1), "xi": st["xi"], "cap": st["cap"],
                # råden, för att kunna jämföra dem med utfallet (från 5.0)
                "rad": {k: {"byten": p[0]["moves"], "chip": p[0]["chip"], "xi": p[0]["xi"], "bank": p[0]["bench"], "cap": p[0]["cap"],
                            "vice": p[0]["vice"], "hits": p[0]["hits"]} for k, p in (getattr(D, "plans", None) or {"A": plan}).items() if p}}
        with open(fp, "w") as fh:
            json.dump(data, fh)
    except Exception as e:
        print(f"  ! kunde inte spara historik ({e})")


def spearman(a, b):
    """Rangkorrelation (Spearman) mellan två lika långa listor."""
    def ranks(v):
        o = sorted(range(len(v)), key=lambda k: v[k])
        r = [0.0] * len(v)
        k = 0
        while k < len(o):
            j = k
            while j + 1 < len(o) and v[o[j + 1]] == v[o[k]]:
                j += 1
            for m in range(k, j + 1):
                r[o[m]] = (k + j) / 2
            k = j + 1
        return r
    if len(a) < 3:
        return None
    ra, rb = ranks(a), ranks(b)
    ma, mb = sum(ra) / len(ra), sum(rb) / len(rb)
    num = sum((x - ma) * (y - mb) for x, y in zip(ra, rb))
    den = math.sqrt(sum((x - ma) ** 2 for x in ra) * sum((y - mb) ** 2 for y in rb))
    return num / den if den else None


ACC_SOURCES = (("blend", "Samlad"), ("ours", "Egen"), ("squadpilot", "SquadPilot"), ("fpl_ep", "FPL"),
               ("prog_core", "Core-prognos"), ("prog_plcat", "pl-catalogue"), ("fplcat", "FPL Cat"), ("base", "Förra omg."))


def model_accuracy(D, n=5):
    """Jämför sparade prognoser med faktiska poäng för spelade och kontrollerade omgångar (de senaste n).
    Per källa: snittfel (MAE) för alla med en prognos eller minuter (även 0 minuter), MAE för bara de som spelade,
    rangkorrelation för de 100 med högst xP och Brier för chansen till 0 minuter."""
    out = []
    if not os.path.isdir(HISTORY):
        return out
    actual_team = {r["event"]: r["points"] for r in D.hist.get("current", [])}
    for name in sorted(os.listdir(HISTORY)):
        m = re.match(r"xp_gw(\d+)\.json$", name)
        if not m:
            continue
        gw = int(m.group(1))
        live = D.live.get(gw)
        if not live or gw > D.last_done or not D.events.get(gw, {}).get("data_checked"):
            continue
        try:
            with open(os.path.join(HISTORY, name)) as fh:
                h = json.load(fh)
        except Exception:
            continue
        src = {k: {int(i): v for i, v in (h.get(k) or {}).items()} for k, _ in ACC_SOURCES if k != "base"}
        if not src["ours"] and h.get("xp"):                 # äldre filer: bara egen xP
            src["ours"] = {int(i): v for i, v in h["xp"].items()}
        if src["blend"] == src["ours"]:                    # före 4.3 fanns ingen samlad prognos
            src["blend"] = {}
        prev = D.live.get(gw - 1)
        if prev:
            src["base"] = {i: f(st.get("total_points")) for i, st in prev.items()}
        played = [i for i, st in live.items() if f(st.get("minutes")) >= 1]
        ref = src.get("blend") and {int(i): v for i, v in (h.get("blend") or {}).items()} or src["ours"]
        # 4.1: alla spelare med en prognos (minst 0,05 xP) räknas, även de som fick 0 minuter, plus alla som spelade.
        # Tidigare räknades bara de som spelade, och då syntes inte missar för skadade och petade spelare.
        pool = sorted(set(played) | {i for i, v in ref.items() if v >= 0.05 and i in live})
        act = {i: f(live[i].get("total_points")) for i in pool}
        row = {"gw": gw, "n": len(pool), "n_spelade": len(played), "team_xp": h.get("team_xp"),
               "team_act": actual_team.get(gw), "mae": {}, "mae_spelade": {}, "rho": {}, "bias": None}
        top = sorted(pool, key=lambda i: -ref.get(i, 0.0))[:100]
        for k, _ in ACC_SOURCES:
            pr = src.get(k)
            if not pr:
                continue
            row["mae"][k] = sum(abs(pr.get(i, 0.0) - act[i]) for i in pool) / len(pool) if pool else None
            row["mae_spelade"][k] = sum(abs(pr.get(i, 0.0) - act[i]) for i in played) / len(played) if played else None
            row["rho"][k] = spearman([pr.get(i, 0.0) for i in top], [act[i] for i in top])
            if k == "ours" and pool:
                row["bias"] = sum(act[i] - pr.get(i, 0.0) for i in pool) / len(pool)
        p0 = {int(i): v for i, v in (h.get("p0") or {}).items()}
        if p0:          # chans till 0 minuter mot utfallet (Brier, lägre är bättre). Saknas i filen = spelar säkert
            row["brier_0min"] = sum((p0.get(i, 0.0) - (1.0 if f(live[i].get("minutes")) == 0 else 0.0)) ** 2
                                    for i in pool) / len(pool)
        if pool and row["mae"]:
            out.append(row)
    return sorted(out, key=lambda r: r["gw"])[-n:]


def blend_weight(acc):
    """Vikt för SquadPilot ur uppmätt träffsäkerhet: 1/MAE² normaliserat, mellan 0.2 och 0.7. None utan data."""
    a = [r["mae"]["ours"] for r in acc if r["mae"].get("ours") and r["mae"].get("squadpilot")]
    b = [r["mae"]["squadpilot"] for r in acc if r["mae"].get("ours") and r["mae"].get("squadpilot")]
    if len(a) < 2:                    # en enda omgång är för mycket slump för att flytta vikten
        return None
    mo, ms = sum(a) / len(a), sum(b) / len(b)
    w = (1 / ms ** 2) / (1 / mo ** 2 + 1 / ms ** 2)
    return clamp(w, 0.2, 0.7)


# ======================================================================= ligasimulering

SIM_SCALE = 2.3        # spridning: varians ≈ SIM_SCALE × xP. Kalibrerad (tools/kalibrera.py, 3,44 i kalibrering.json)
SIM_RUNS = 2000
SIM_SHRINK = 0.6       # andel av skillnaden mot positionssnittet som modellen "vet" inom planperioden
SIM_SHRINK_LATE = 0.3  # efter planperioden: alla lag byter, skador läker - skillnaderna krymper mer
SIM_RATE_SD = 0.2      # osäkerhet i varje spelares verkliga nivå (lognormal, gemensam för alla lag som har honom)


def squad_weights(D, squad, plan=None, rival=None, template=()):
    """Effektiv multiplikator per spelare: laget ställer upp sin bästa elva varje omgång i planperioden.
    Ditt lag: planens kapten. Rival: 1 + sannolikheten att han kaptenar spelaren (xP, popularitet, vana)."""
    eff = {}
    for k, g in enumerate(D.gws):
        xp = D.xp[g]
        xi, _, top, _ = best_xi(squad, xp)
        if rival is not None:
            pr = captain_probs(D, xi, xp, template, rival.get("_hist"), rival.get("_tau", 1.1))
            for i in xi:
                eff[i] = eff.get(i, 0.0) + (1 + pr.get(i, 0.0)) * xp.get(i, 0.0)
        else:
            cap = plan[k]["cap"] if plan and plan[k]["cap"] in xi else top
            for i in xi:
                eff[i] = eff.get(i, 0.0) + (2 if i == cap else 1) * xp.get(i, 0.0)
    hsum = {i: sum(D.xp[g].get(i, 0.0) for g in D.gws) for i in eff}
    return {i: eff[i] / hsum[i] for i in eff if hsum[i] > 0}


RISK_MIN_PCT = 1.0     # under så här stor chans att vinna i alla planer jämförs i stället topp 3 (antagande)


def risk_call(res, runs):
    """Vilken risknivå ger störst chans? Jämför Chans (C) och Säker (B) med Balans (A) i samma simulerade utfall.
    Skillnaden räknas bara om den är större än två standardfel, annars är den slump."""
    if "A" not in res or "C" not in res:
        return None
    best = max(100 * sum(r["v"]) / runs for r in res.values())
    key, namn = ("v", "vinna ligan") if best >= RISK_MIN_PCT else ("t", "sluta topp 3")
    out = {"mal": namn, "val": "A", "diff": 0.0, "se": 0.0}
    for kind in ("C", "B"):
        if kind not in res:
            continue
        d = [int(c) - int(a) for a, c in zip(res["A"][key], res[kind][key])]
        m = sum(d) / runs
        se = math.sqrt(max(sum((x - m) ** 2 for x in d) / max(runs - 1, 1), 0.0) / runs)
        if m > 0 and m > 2 * se and 100 * m > out["diff"]:
            out.update(val=kind, diff=100 * m, se=100 * se)
    return out


def risk_bar(D, S, level):
    """Riskväljaren i toppen: tre nivåer, vad de ger i ligan och vilken som rekommenderas. Valet sparas i webbläsaren."""
    P = getattr(D, "plans", None) or {}
    kinds = [k for k in LEVELS if k in P]
    if len(kinds) < 2:
        return ""
    rc, pl = (S or {}).get("risk"), (S or {}).get("planer") or {}
    full = bool(S and S.get("full"))
    tip = rc["val"] if rc and full else None
    btn = "".join(f'<button type="button" data-risk="{k}" aria-pressed="{"true" if k == level else "false"}">{PLAN_INFO[k][0]}'
                  + ('<i class="tip">råd</i>' if k == tip else "") + '</button>' for k in kinds)
    txt = {}
    for k in kinds:
        t = PLAN_INFO[k][1]
        if full and k in pl:
            t = f'<b>{pl[k]["vinst"]:.0f}%</b> chans att vinna ligan med den planen · <b>{pl[k]["topp3"]:.0f}%</b> topp 3'
        txt[k] = t
    return (f'<div class="risk"><div class="risk-h">Hur mycket risk vill du ta?</div><div class="riskb" role="group" aria-label="Risknivå">{btn}</div>'
            + by_level({k: f'<div class="risk-t">{t}</div>' for k, t in txt.items()}) + '</div>')


def by_level(parts, tag="div"):
    """Samma del av sidan i flera risknivåer. Bara den valda visas (klassen risk-A/B/C på sidan)."""
    return "".join(f'<{tag} class="rk rk-{k}">{v}</{tag}>' for k, v in parts.items())


def lage_html(D, S):
    """Läget i ligan på Översikt: plats, avstånd och varför en viss risknivå rekommenderas."""
    R = D.ref
    if not S or not R or not R.get("me"):
        return ""
    me, left = R["me"], len(D.future)
    up = sorted((r for r in R["rows"] if r["rank"] < me["rank"]), key=lambda r: r["rank"])
    out = f'<h2>Läget i ligan <small>{esc(R["name"])}</small></h2><div class="card">'
    cells = [(str(me["rank"]), f"plats av {R['n'] + 1}" if S["full"] else "plats")]
    if up:
        cells.append((str(up[-1]["total"] - me["total"]), "poäng till nästa"))
        if S["full"] and len(up) > 1:
            cells.append((str(up[0]["total"] - me["total"]), "till ledaren"))
    out += (f'<div class="gainrow" style="grid-template-columns:repeat({len(cells)},minmax(0,1fr))">'
            + "".join(f'<div class="led"><b>{v}</b><span>{l}</span></div>' for v, l in cells) + '</div>')
    rc, pl = S.get("risk"), S.get("planer") or {}
    if rc and S["full"]:
        nm = PLAN_INFO[rc["val"]][0]
        why = (f'{nm} ger {rc["diff"]:+.1f} procentenheter större chans att {rc["mal"]} än Balans.'.replace("+", "") if rc["val"] != "A" else
               f'Ingen annan nivå ger säkert större chans att {rc["mal"]}.')
        out += f'<div class="s" style="margin-top:8px"><b>Råd: {nm}.</b> {why}</div>'
        rows = [[f"<b>{esc(PLAN_INFO[k][0])}</b>", f'{pl[k]["vinst"]:.1f}%', f'{pl[k]["topp3"]:.0f}%', f'{pl[k]["plats"]:.1f}'] for k in LEVELS if k in pl]
        need = (f'Du behöver ta in {(up[0]["total"] - me["total"]) / left:.1f} poäng per omgång på ledaren i {left} omgångar. ' if up and left else "")
        out += ('<details class="why"><summary>Jämför nivåerna</summary><div class="in">' + table(["Nivå", "Vinna", "Topp 3", "Snittplats"], rows, num=(1, 2, 3))
                + f'<div class="note">{need}{S["runs"]} simulerade säsonger med truppen varje plan slutar med, mot samma utfall. Rivalernas byten '
                  'och alla chips saknas, så jämför nivåerna med varandra och lita inte på de exakta procenten.</div></div></details>')
    return out + '</div>'


def simulate_league(D, plan=None, runs=SIM_RUNS, seed=16, plans=None):
    """Monte Carlo över resten av säsongen. Varje körning slumpar EN poängsumma per spelare (gammafördelning
    runt hans xP), så samma spelare ger samma poäng i alla lag som har honom - skillnaderna avgör.
    Alla lag behåller sin nuvarande trupp men ställer upp sin bästa elva. Chips och byten räknas inte."""
    R = D.ref
    if not R or not R.get("me"):
        return None
    me_id = R["me"]["entry"]
    template = recent_template(D)
    teams = []
    for r in R["rows"]:
        mine = r["entry"] == me_id
        squad = D.squad if mine else [i for i in r.get("_squad", []) if i in D.players]
        if squad and len(squad) >= 11:
            w = squad_weights(D, squad, plan=plan) if mine else squad_weights(D, squad, rival=r, template=template)
            teams.append({"entry": r["entry"], "lag": r["entry_name"], "manager": r["player_name"],
                          "poang": r["total"], "rank": r["rank"], "w": w, "du": mine})
    if len(teams) < 2 or not any(t["du"] for t in teams):
        return None
    rest = len(D.future) - len(D.gws)            # omgångar efter planperioden: periodens snitt per omgång

    players = sorted({i for t in teams for i in t["w"]})
    H = {i: sum(D.xp[g].get(i, 0.0) for g in D.gws) for i in players}
    # krymp mot snittet för spelare på samma position som lagen faktiskt ställer upp (modellen är inte exakt,
    # och ditt lag är valt med samma modell - utan krympning ser det bättre ut än det är)
    starters = {i for t in teams for i, m in t["w"].items() if m >= 0.5}
    mpos = {}
    for pos in POS_NAME:
        v = [H[i] for i in starters if POS[i] == pos]
        mpos[pos] = sum(v) / len(v) if v else 0.0
    per = rest / len(D.gws)
    T = {}
    for i in players:
        m = mpos[POS[i]]
        T[i] = max(0.0, m + SIM_SHRINK * (H[i] - m)) + per * max(0.0, m + SIM_SHRINK_LATE * (H[i] - m))
    # plan A, B och C prövas mot exakt samma slumpade utfall. Spelare som bara finns i en plan dras ur en egen
    # slumpserie, så siffrorna för ligan blir desamma med och utan planerna.
    alt_w = {}
    for kind, pl in (plans or {}).items():
        last = [st for st in pl if st["chip"] != "freehit"]
        if last:
            alt_w[kind] = (squad_weights(D, last[-1]["squad"]), HIT_COST * sum(st["hits"] for st in pl))
    extra = sorted({i for w, _ in alt_w.values() for i in w} - set(players))
    for i in extra:
        m = mpos[POS[i]]
        h_ = sum(D.xp[g].get(i, 0.0) for g in D.gws)
        T[i] = max(0.0, m + SIM_SHRINK * (h_ - m)) + per * max(0.0, m + SIM_SHRINK_LATE * (h_ - m))
    n_base = len(players)
    players = players + extra
    idx = {i: n for n, i in enumerate(players)}
    base = [T[i] / SIM_SCALE for i in players[:n_base]]
    xbase = [T[i] / SIM_SCALE for i in extra]
    aw = {k: ([(idx[i], m) for i, m in w.items()], hit) for k, (w, hit) in alt_w.items()}
    res = {k: {"v": [], "t": [], "p": 0} for k in aw}
    xrng = random.Random(seed + 1)
    tw = [[(idx[i], m) for i, m in t["w"].items()] for t in teams]
    me_k = next(k for k, t in enumerate(teams) if t["du"])
    rng = random.Random(seed)
    gam = rng.gammavariate
    nt = len(teams)
    wins, top3, place, above = [0.0] * nt, [0] * nt, [0] * nt, [0] * nt
    my_places = []
    for _ in range(runs):
        pts = [gam(a * math.exp(rng.gauss(0, SIM_RATE_SD) - SIM_RATE_SD ** 2 / 2), SIM_SCALE) if a > 0 else 0.0 for a in base]
        pts += [xrng.gammavariate(a * math.exp(xrng.gauss(0, SIM_RATE_SD) - SIM_RATE_SD ** 2 / 2), SIM_SCALE) if a > 0 else 0.0
                for a in xbase]
        fin = [teams[k]["poang"] + sum(pts[j] * m for j, m in tw[k]) for k in range(nt)]
        order = sorted(range(nt), key=lambda k: -fin[k])
        best = fin[order[0]]
        lead = [k for k in order if fin[k] == best]
        for k in lead:
            wins[k] += 1 / len(lead)
        for pos, k in enumerate(order, 1):
            place[k] += pos
            if pos <= 3:
                top3[k] += 1
        mine = fin[me_k]
        for k in range(nt):
            if fin[k] < mine:
                above[k] += 1
        my_places.append(1 + sum(1 for k in range(nt) if fin[k] > mine))
        for kind, (w, hit) in aw.items():
            x = teams[me_k]["poang"] - hit + sum(pts[j] * m for j, m in w)
            pl_ = 1 + sum(1 for k in range(nt) if k != me_k and fin[k] > x)
            res[kind]["v"].append(pl_ == 1)
            res[kind]["t"].append(pl_ <= 3)
            res[kind]["p"] += pl_
    for k, t in enumerate(teams):
        t["vinst"] = 100 * wins[k] / runs
        t["topp3"] = 100 * top3[k] / runs
        t["snittplats"] = place[k] / runs
        t["fore"] = 100 * above[k] / runs
        t["xp"] = sum(T[i] * m for i, m in t["w"].items())
    offset = min(t["rank"] for t in teams) - 1      # i stora ligor simuleras bara sidan runt dig
    my_places.sort()

    def q(p):
        return offset + my_places[min(runs - 1, int(p * runs))]
    me = teams[me_k]
    others = [t for t in teams if not t["du"]]
    full = not R["has_next"] and R["page"] == 1
    if full:   # rival = störst vinstchans bland de andra
        rival = max(others, key=lambda t: t["vinst"])
    else:      # rival = laget närmast ovanför
        ahead = [t for t in others if t["rank"] < me["rank"]]
        rival = max(ahead, key=lambda t: t["rank"]) if ahead else min(others, key=lambda t: t["rank"])
    diffs = []
    for i in set(me["w"]) | set(rival["w"]):
        d = me["w"].get(i, 0) - rival["w"].get(i, 0)
        if abs(d * T.get(i, 0)) >= 0.5:
            diffs.append((d * T[i], i, max(me["w"].get(i, 0), rival["w"].get(i, 0)) > 1.3))
    diffs.sort(key=lambda x: -abs(x[0]))
    planer = {k: {"vinst": 100 * sum(r["v"]) / runs, "topp3": 100 * sum(r["t"]) / runs, "plats": r["p"] / runs}
              for k, r in res.items()}
    return {"planer": planer, "risk": risk_call(res, runs), "teams": sorted(teams, key=lambda t: t["rank"]), "me": me, "rival": rival, "diffs": diffs[:10], "full": full,
            "runs": runs, "gw_from": D.next_gw, "gw_to": D.last_gw, "rank_now": me["rank"],
            "med": q(0.5), "lo": q(0.1), "hi": q(0.9), "offset": offset, "n": nt,
            "beat": nt - sum(my_places) / runs, "edge": me["xp"] - sum(t["xp"] for t in others) / len(others),
            "kaptener": sorted(R["cap_next"].items(), key=lambda x: -x[1])[:5],
            "liga_nu": {i: round(v * R["n"]) for i, v in R["cap"].items()}, "n_rivals": R["n"],
            "varlden": [D.players[i]["web_name"] for i in sorted(template, key=lambda i: -D.xp[D.gws[0]].get(i, 0)) if i in D.players],
            "varlden_gws": sorted(e["id"] for e in D.events.values() if e.get("finished") and e.get("most_captained"))[-3:]}


# ======================================================================= rapport

CSS = r"""
:root{--bg:#0e1312;--surface:#1a2220;--surface-2:#232d2a;--line:#2a3532;--line2:#1a2220;--chalk:#f3f6f3;--muted:#aab6b0;--turf:#13432d;
--acc:#8ccaff;--flood:#f3f6f3;--band:#ffd447;--neg:#ffb066;--r:16px;
--card:var(--surface);--card2:var(--surface-2);--txt:var(--chalk);--mut:var(--muted);--grn:var(--acc);--red:var(--neg);
--t-xl:30px;--t-l:20px;--t-m:15px;--t-s:13px;--t-num:22px;
--disp:"Archivo",-apple-system,BlinkMacSystemFont,"SF Pro Text",system-ui,sans-serif;--dig:var(--disp);--body:var(--disp);--tabh:60px}
*{box-sizing:border-box;-webkit-tap-highlight-color:transparent}
html{scroll-behavior:smooth;scroll-padding-top:12px;-webkit-text-size-adjust:100%}
body{margin:0;background:var(--bg);color:var(--txt);font:var(--t-m)/1.45 var(--body);
-webkit-font-smoothing:antialiased;padding-bottom:calc(var(--tabh) + env(safe-area-inset-bottom) + 16px)}
main{max-width:640px;margin:0 auto;padding:0 14px 24px}
a{color:inherit}
h1,h2,h3,.disp,.big,.lbl,.tag,.chip,.btn,.tabbar a,.seg label,.arm,.tile b{font-family:var(--disp)}
.led{background:var(--surface-2);border-radius:12px}.led.r b{color:var(--neg)}
b,.num,.tbl td.r{font-variant-numeric:tabular-nums}
[data-enter]{animation:enter .36s cubic-bezier(.2,.7,.2,1) both}
.now[data-enter]{animation-delay:.08s}.big3[data-enter]{animation-delay:.08s}
@keyframes enter{from{opacity:0;transform:translateY(10px)}to{opacity:1;transform:none}}
.btn{display:inline-flex;align-items:center;justify-content:center;font:700 15px/1 var(--disp);
min-height:46px;padding:0 18px;border-radius:10px;border:0;color:#08213a;background:var(--acc);text-decoration:none;cursor:pointer;
box-shadow:0 3px 0 #4c86b8;transform:translateY(0);transition:transform .12s,box-shadow .12s,filter .15s}
.btn:hover{filter:brightness(1.06)}.btn:active{transform:translateY(3px);box-shadow:0 0 0 #4c86b8}
.btn.ghost{background:transparent;color:var(--chalk);box-shadow:inset 0 0 0 1.5px var(--line)}
.btn.ghost:active{transform:scale(.97)}
.upd{min-height:36px;padding:0 14px;font-size:13px}
.kpis{display:grid;grid-template-columns:repeat(3,1fr);gap:8px;margin-top:12px}
.kpi{background:var(--surface-2);border:1px solid var(--line2);border-radius:10px;padding:8px 6px 6px;text-align:center}
.kpi b{display:inline-block;font-size:25px;line-height:1.05;white-space:nowrap;color:var(--flood)}
.kpi span{display:block;font-size:var(--t-s);color:var(--muted);margin-top:3px}
h2{font-size:var(--t-l);font-weight:800;margin:22px 2px 10px;display:flex;align-items:baseline;justify-content:space-between;gap:10px}
h2 small{font:500 var(--t-s)/1.3 var(--body);color:var(--muted);text-align:right}
h3{font-size:17px;font-weight:600;margin:18px 2px 8px}
h3 small{font:500 var(--t-s) var(--body);color:var(--muted)}
.tab{scroll-margin-top:0;padding-top:4px}
.js .tab{display:none}.js .tab.on{display:block;animation:tabin .22s ease-out both}
.js .tab.on.from-r{--dx:12px}.js .tab.on.from-l{--dx:-12px}
@keyframes tabin{from{opacity:0;transform:translateX(var(--dx,0))}to{opacity:1;transform:none}}
.chalk{position:relative;height:22px;margin:18px 0 4px;background:linear-gradient(var(--line),var(--line)) center/100% 1px no-repeat}
.chalk:after{content:"";position:absolute;left:50%;top:50%;width:30px;height:15px;margin-left:-15px;border:1px solid var(--line);border-top:0;border-radius:0 0 30px 30px;background:var(--bg)}
.card{background:var(--surface);border:1px solid var(--line2);border-radius:var(--r);padding:16px;margin:10px 0;transition:transform .15s,border-color .15s}
.mut{color:var(--muted)}.s{font-size:var(--t-s)}.note{color:var(--muted);font-size:var(--t-s);margin:8px 2px 0}
.now{border-color:rgba(140,202,255,.5);margin-top:14px}
.now .lbl{font-size:15px;font-weight:800;color:var(--acc)}
.now .big{font-size:26px;font-weight:800;margin:2px 0 6px;line-height:1.1}
.wl{font-size:var(--t-s);color:#ffd27a;margin-top:6px;padding-left:18px;position:relative}
.wl:before{content:"!";position:absolute;left:0;top:1px;width:13px;height:13px;border-radius:3px;background:var(--flood);color:#111;font-size:10px;font-weight:700;text-align:center;line-height:13px}
.tr{display:grid;grid-template-columns:1fr 26px 1fr;align-items:center;gap:6px;background:var(--surface-2);border:1px solid var(--line);border-radius:10px;padding:0 12px;min-height:56px;margin:6px 0}
.tr .o{color:var(--neg);font-weight:750;min-width:0;display:flex;gap:8px;align-items:center}.tr .i{color:var(--acc);font-weight:700;text-align:right;min-width:0;display:flex;gap:8px;align-items:center;justify-content:flex-end}
.tr small{display:block;font-weight:550;color:var(--muted);font-size:12px}.tr .ar{text-align:center;font-weight:700;color:var(--acc);font-size:18px;animation:nudge 3s ease-in-out .8s 3}
@keyframes nudge{0%,70%,100%{transform:none;opacity:.6}80%{transform:translateX(5px);opacity:1}}
.tr.done{opacity:.7}
.mini{width:26px;height:26px;flex:none;background-size:contain;background-repeat:no-repeat;background-position:center}
/* Bytesskylt: UT i rött, IN i grönt */
.board{display:grid;gap:5px;margin:8px 0 6px}
.brow{display:grid;grid-template-columns:40px 1fr auto;gap:10px;align-items:center;min-height:56px;padding:6px 12px 6px 8px}
.brow .bl{font:700 15px/1 var(--dig);text-align:center}
.brow.r .bl{color:var(--neg)}.brow.g .bl{color:var(--acc)}
.brow .bn{min-width:0;font:800 21px/1.05 var(--disp);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.brow .bn small{display:flex;align-items:center;font:500 12.5px/1.3 var(--body);color:var(--muted);margin-top:3px}
.brow .bx{text-align:right}.brow .bx b{display:block;font:700 22px/1 var(--dig)}.brow .bx small{font-size:12px;color:var(--muted)}
.gainrow{display:grid;grid-template-columns:repeat(auto-fit,minmax(120px,1fr));gap:6px;margin:8px 0 4px}
.gainrow>div{padding:8px 10px;text-align:center}.gainrow b{display:block;font:700 24px/1.1 var(--dig)}.gainrow span{font-size:var(--t-s);color:var(--muted)}
.gainrow b.mutd{color:var(--muted)}
/* Chips som rutor med färgad överkant */
.ctiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:8px}
.ctile{transition:transform .15s,border-color .15s;background:var(--surface);border:1px solid var(--line2);border-top:4px solid var(--line2);border-radius:10px;padding:10px 12px;min-height:76px}
.ctile b{display:block;font:800 18px/1.1 var(--disp)}.ctile span{display:block;font-size:var(--t-s);color:var(--muted);margin-top:2px}
.ctile i{display:block;font:700 20px/1.1 var(--dig);font-style:normal;color:var(--acc);margin-top:4px}.ctile i small{font:500 12px var(--body);color:var(--muted)}
.ctile.wc{border-top-color:#ff8a3d}.ctile.fh{border-top-color:#4cc3ff}.ctile.bb{border-top-color:#7ddba0}.ctile.tc{border-top-color:var(--band)}
/* Läkarrummet: chansen att spela i LED */
.odds{display:inline-block;padding:4px 9px;min-width:62px;text-align:center}.odds b{font:700 20px/1.1 var(--dig)}
.hit{display:inline-block;background:rgba(255,93,93,.14);color:var(--neg);font:800 15px/1 var(--disp);border-radius:6px;padding:6px 10px;margin-top:4px}
.when{font-size:var(--t-s);color:var(--muted);margin:2px 2px 2px}
.why{background:transparent;border:0;margin:0}.why summary{min-height:44px;padding:4px 2px;font:700 14px var(--disp);color:var(--acc)}
.why summary:after{font-size:18px}
.why ul{margin:0;padding:0 2px 8px 18px;font-size:13.5px}.why li{margin:3px 0}
.capcard .arms{display:grid;grid-template-columns:1fr 1fr;gap:8px}
.capcard .arms>div{background:var(--surface-2);border:1px solid var(--line2);border-radius:10px;padding:10px 12px 12px;min-width:0;position:relative}
.capcard .arms>div.c{border-color:rgba(255,212,71,.45)}
.capcard .arms .v i{color:var(--chalk)}
.capcard .arms b{display:block;font-size:17px;margin-top:6px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.capcard .arms i{font-style:normal;font-size:26px;color:var(--flood);position:absolute;right:12px;top:6px}
.capcard .arms small{display:block;color:var(--muted);font-size:12px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.arm{display:inline-block;background:var(--band);color:#111;font-weight:800;font-size:13px;line-height:20px;height:20px;padding:0 12px 0 7px;
clip-path:polygon(0 0,100% 0,82% 100%,0 100%);animation:blink .5s ease-in-out .5s 2 alternate}
.arm.v{background:var(--chalk);animation:none}
@keyframes blink{to{filter:brightness(1.5);transform:scale(1.08)}}
.next3{display:grid;grid-template-columns:repeat(3,1fr);gap:6px;margin-top:6px}
.next3 div{background:var(--surface-2);border-radius:8px;padding:6px 8px;min-width:0}.next3 b{display:block;font-size:13px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.next3 span{font-size:12px;color:var(--muted)}
.tl{display:flex;gap:6px;overflow-x:auto;scrollbar-width:none;margin:0 -14px 8px;padding:2px 14px}
.tl::-webkit-scrollbar{display:none}
/* Planen framåt: en LED-ruta per omgång, nästa omgång med gul ram */
.tile{flex:1 0 70px;min-height:78px;display:flex;flex-direction:column;justify-content:center;align-items:center;gap:3px;text-decoration:none;
background:var(--surface-2);border:1px solid var(--line2);border-top:3px solid var(--line2);border-radius:10px;padding:7px 4px;
;transition:transform .15s,border-color .15s}
.tile b{font-size:15px;font-weight:800;color:var(--muted)}.tile span{font-size:12px;color:var(--muted);white-space:nowrap}
.tile i{font-style:normal;font-size:22px;line-height:1;color:var(--acc)}.tile i small{font:500 12px var(--body);color:var(--muted)}
.tile.next{border-color:var(--flood)}.tile.next b{color:var(--flood)}
.tile.wc{border-top-color:#ff8a3d}.tile.fh{border-top-color:#4cc3ff}.tile.bb{border-top-color:#7ddba0}.tile.tc{border-top-color:var(--band)}
.gws{display:flex;gap:10px;overflow-x:auto;scroll-snap-type:x mandatory;scroll-padding-left:14px;margin:0 -14px;padding:4px 14px 10px;scrollbar-width:none}
.gws::-webkit-scrollbar{display:none}
.gw{flex:0 0 86%;scroll-snap-align:start;transition:transform .15s,border-color .15s;background:var(--surface);border:1px solid var(--line2);border-radius:var(--r);padding:14px;min-width:0;scroll-margin-top:12px}
.gw:target{border-color:var(--flood)}
.gw .h{display:flex;justify-content:space-between;align-items:flex-start}
.gw .h b{font:800 24px var(--disp)}.gw .xp{font-size:28px;color:var(--acc);text-align:right;line-height:1}
.gw .xp small{display:block;font:500 12px var(--body);color:var(--muted);margin-top:3px}
.gw ul{list-style:none;padding:0;margin:10px 0 0}.gw li{padding:8px 0;border-top:1px solid var(--line);font-size:14px}
.gw li .o{color:var(--neg);font-weight:650}.gw li .i{font-weight:800}
.gw details{background:var(--surface-2);margin:10px 0 0}.gw .pitch{margin-top:0}
.chip{display:inline-block;padding:3px 9px;border-radius:4px;font-size:13px;font-weight:800;white-space:nowrap}
.chip.wc{background:#ff8a3d;color:#1f0d00}.chip.fh{background:#4cc3ff;color:#031522}.chip.bb{background:#7ddba0;color:#04150c}.chip.tc{background:var(--band);color:#111}
.ch{display:flex;justify-content:space-between;align-items:center;gap:12px;min-height:52px;padding:10px 0;border-top:1px solid var(--line)}.ch:first-child{border-top:0;padding-top:2px}
.ch .r{text-align:right;flex:none}.ch .r b{font:800 20px var(--disp)}
.bar{height:6px;border-radius:2px;background:var(--line);margin-top:8px;overflow:hidden}
.bar i{display:block;height:100%;background:var(--acc);width:var(--w,0)}
.js .bar i{width:0;transition:width .7s cubic-bezier(.2,.7,.2,1)}.js .seen .bar i{width:var(--w,0)}
.warn{background:#241c06;border:1px solid #5c4610;color:#ffd27a;border-radius:10px;padding:10px 12px;margin:10px 0;font-size:14px}
.fxt{display:grid;grid-template-columns:minmax(84px,1.35fr) repeat(var(--n),minmax(0,1fr));gap:4px;align-items:center;font-size:12px}
.fxt .hd{color:var(--muted);font-weight:650;text-align:center;padding-bottom:4px;font-size:12px}
.fxt .nm{font-weight:750;font-size:13px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;min-width:0}
.fxt .nm small{display:block;color:var(--muted);font-weight:500;font-size:12px}
.fxt .sum{text-align:right;font-weight:800;font-size:12.5px}
.cell{display:flex;flex-direction:column;gap:2px;min-width:0}
.f{text-align:center;border-radius:4px;padding:4px 1px;font-weight:800;font-size:12px;line-height:1.2;white-space:nowrap;overflow:hidden}
.f small{display:block;font-weight:700;font-size:12px}
.f.busy{box-shadow:inset 0 4px 0 var(--flood)}
.d1{background:#8ccaff;color:#08213a}.d2{background:#c6e1f8;color:#08213a}.d3{background:#dfe5e1;color:#171d1a}.d4{background:#ffc48c;color:#2b1600}.d5{background:#a84a0c;color:#fff}.d0{background:#1a2220;color:var(--muted)}
.cap{display:grid;grid-template-columns:1fr auto;gap:2px 10px;padding:12px 0;border-top:1px solid var(--line)}.cap:first-child{border-top:0;padding-top:2px}
.cap .nm{font-weight:800;font-size:var(--t-m)}.cap .nm em{font-style:normal;background:var(--flood);color:#111;border-radius:3px;font-size:12px;padding:1px 6px;margin-left:6px;vertical-align:2px}
.cap .v{font-size:var(--t-num);font-weight:800;color:var(--acc);text-align:right;line-height:1}
.cap .meta{grid-column:1/-1;display:flex;gap:6px;flex-wrap:wrap;margin-top:6px}
.pill{background:var(--surface-2);border:1px solid var(--line);border-radius:4px;padding:3px 8px;font-size:12px;color:var(--muted);white-space:nowrap}
.pill b{color:var(--txt)}
.list .it{display:flex;justify-content:space-between;align-items:center;gap:10px;min-height:52px;padding:8px 0;border-top:1px solid var(--line)}
.list .it:first-child{border-top:0;padding-top:2px}.list .it>div:first-child{min-width:0}
.list .r{text-align:right;flex:none}.list .r b{font-size:16px}
.tag{display:inline-block;padding:1px 6px;border-radius:4px;font-size:12px;font-weight:700;margin-left:5px;vertical-align:1px;line-height:1.35}
.when .tag,.it .s .tag{margin-left:0}
.up{color:var(--acc);font-weight:800}.down{color:var(--neg);font-weight:800}
.t-dif{background:#4cc3ff;color:#031522}.t-hot{background:#ff8a3d;color:#1f0d00}.t-warn{background:#5c4610;color:#ffe3a3}.t-mut{background:var(--line);color:var(--chalk)}
.tag.src{background:var(--line);color:var(--chalk);margin-left:0}
.pos{color:var(--acc)}.neg{color:var(--neg)}
.big3 b.neg,.kpi b.neg,.led b.neg{color:var(--neg)}.big3 b.pos,.kpi b.pos,.led b.pos{color:var(--acc)}
.bd{display:inline-block;width:16px;height:16px;background-size:contain;background-repeat:no-repeat;background-position:center;vertical-align:-3px;margin-right:4px}
.tblw{overflow-x:auto;-webkit-overflow-scrolling:touch}
.tbl{width:100%;border-collapse:collapse;font-size:13px}
.tbl th{color:var(--muted);font-weight:650;text-align:left;font-size:12px;padding:6px 6px;white-space:nowrap}
.tbl td{padding:9px 6px;border-top:1px solid var(--line);white-space:nowrap;vertical-align:middle}
.tbl td.r,.tbl th.r{text-align:right}.tbl td .s{display:block}
.tbl tr.me td{background:rgba(140,202,255,.08)}.tbl tr.me td:first-child{box-shadow:inset 3px 0 var(--acc)}
.tbl.stick th:first-child,.tbl.stick td:first-child{position:sticky;left:0;background:var(--surface);z-index:1}
.tbl .x{display:none}
.cols{position:absolute;opacity:0;width:1px;height:1px;pointer-events:none}
.colbtn{min-height:44px;margin:0 0 6px;font-size:13px}
.colbtn .b{display:none}.cols:checked+.colbtn .a{display:none}.cols:checked+.colbtn .b{display:inline}
.cols:checked+.colbtn+.tblw .x{display:table-cell}
.cols:focus-visible+.colbtn{outline:2px solid var(--acc);outline-offset:2px}
.pc{display:block;margin-top:1px}
.wrapcell{white-space:normal !important;min-width:180px}
details{background:var(--surface);border:1px solid var(--line2);border-radius:var(--r);margin:8px 0}
summary{list-style:none;min-height:52px;padding:12px 16px;font-weight:750;display:flex;align-items:center;justify-content:space-between;gap:10px;cursor:pointer;transition:transform .12s,background .15s}
summary::-webkit-details-marker{display:none}
summary:after{content:"+";color:var(--muted);font-weight:400;font-size:22px;line-height:1;flex:none}details[open]>summary:after{content:"–"}
summary small{color:var(--muted);font-weight:500;font-size:var(--t-s);margin-left:auto}
details .in{padding:0 16px 14px}
details[open]>.in,details[open]>.lt-more{animation:open .24s ease-out}
@keyframes open{from{opacity:0;transform:translateY(-4px)}to{opacity:1;transform:none}}
.foot{color:var(--muted);font-size:12px;margin-top:32px;line-height:1.55}
.foot a{color:var(--chalk)}
.ltable{padding:6px 8px}
.lt-h{display:grid;grid-template-columns:30px 1fr 52px 74px;gap:8px;font-size:12px;color:var(--muted);padding:6px 8px 4px}
.lt-h span:nth-child(3),.lt-h span:nth-child(4){text-align:right}
.lt{border:0;border-top:1px solid var(--line);border-radius:0;margin:0;background:transparent}
.lt>summary{display:grid;grid-template-columns:30px 1fr 52px 74px;gap:8px;align-items:center;padding:8px;min-height:56px}
.lt>summary:after{display:none}
.lt.me{background:rgba(140,202,255,.08);border-radius:8px;border-top-color:transparent}
.lt-gap{text-align:center;color:var(--muted);padding:4px}
.lp{color:var(--muted);font:800 17px var(--disp);text-align:center}
.ln{min-width:0}.ln b{display:block;font-size:14.5px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.ln small{display:block;color:var(--muted);font-size:12px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.lpt{text-align:right}.lpt b{display:block;font-size:18px;font-weight:800}.lpt small{color:var(--muted);font-size:12px}
.lw{text-align:right}.lw b{font-size:18px;font-weight:800;color:var(--acc)}.lw .bar{margin-top:3px}
.lt-more{display:flex;flex-wrap:wrap;gap:6px 14px;padding:0 8px 10px 46px;font-size:13px;color:var(--muted)}.lt-more b{color:var(--chalk)}
.df{display:grid;grid-template-columns:86px 1fr auto;gap:8px;align-items:center;min-height:44px;padding:8px 0;border-top:1px solid var(--line);font-size:14px}
.df:first-of-type{border-top:0}.df span{font:700 12px var(--disp)}
.df em{font-style:normal;font-weight:800}
.big3{display:grid;grid-template-columns:repeat(3,1fr);gap:8px;text-align:center}.big3 div{background:var(--surface-2);border:1px solid var(--line2);border-radius:10px;padding:10px 4px;min-width:0}
.big3 b{display:inline-block;font-size:23px;line-height:1.1;white-space:nowrap;color:var(--flood)}.big3 span{display:block;font-size:var(--t-s);color:var(--muted);margin-top:4px}
.segin{position:absolute;opacity:0;width:1px;height:1px;pointer-events:none}
.seg{position:sticky;top:0;z-index:5;display:grid;grid-template-columns:repeat(4,1fr);gap:4px;padding:8px 0;background:var(--bg)}
.seg label{display:flex;align-items:center;justify-content:center;min-height:44px;border:1px solid var(--line);border-radius:8px;background:var(--surface);
font-size:16px;font-weight:700;cursor:pointer;transition:transform .12s,background .15s,color .15s}
#pos1:checked~.seg label[for=pos1],#pos2:checked~.seg label[for=pos2],#pos3:checked~.seg label[for=pos3],#pos4:checked~.seg label[for=pos4]{background:var(--flood);color:#140c00;border-color:var(--flood)}
.segin:focus-visible~.seg{outline:2px solid var(--acc);outline-offset:2px}
.pp{display:none}
#pos1:checked~.posw .pp1,#pos2:checked~.posw .pp2,#pos3:checked~.posw .pp3,#pos4:checked~.posw .pp4{display:block}
a.tile:active,.tabbar a:active,summary:active,.seg label:active,.list .it:active,.card:active{transform:scale(.97)}
.sbtn:active,.seg2 button:active,.cmp:active,.dlg .x:active,.colbtn:active{transform:translateY(2px) scale(.97)}
@media (hover:hover){a.tile:hover,.card:hover,.ctile:hover,.gw:hover{transform:translateY(-2px);border-color:#3a434a}a.tile.next:hover{border-color:var(--flood)}summary:hover{background:rgba(255,255,255,.03)}.tabbar a:hover{color:var(--chalk)}}
/* Toppraden: lagnamn, omgång och deadline på en rad */
.top{position:sticky;top:0;z-index:15;background:var(--bg);padding:calc(env(safe-area-inset-top) + 6px) 16px 6px}
.top-in{max-width:640px;margin:0 auto;display:flex;align-items:center;justify-content:space-between;gap:12px;min-height:44px}
.top h1{margin:0;font-size:17px;line-height:1.2;font-weight:700;overflow-wrap:anywhere}
.top .clock{font-size:13px;line-height:1.35;color:var(--muted)}.clock b{font-weight:600;color:var(--chalk)}.clock.crit b{color:var(--neg)}
.upd{min-height:44px;padding:0 14px;font-size:14px;background:var(--surface-2);color:var(--chalk);box-shadow:none;flex:none;border-radius:22px}.upd:active{box-shadow:none}
/* Mitt lag */
.mt{display:flex;align-items:flex-end;justify-content:space-between;gap:8px;margin:2px 2px 10px}
.mt-x b{font-size:40px;line-height:1;font-weight:700;font-stretch:88%}.mt-x span{display:block;font-size:13px;color:var(--muted);margin-top:4px}
.mseg{display:flex;background:var(--surface);border-radius:12px;padding:0 3px;flex:none}
.mseg button{height:44px;min-width:44px;padding:0;border:0;background:none;color:var(--muted);font:600 13px/1 var(--body);cursor:pointer}
.mseg span{display:flex;align-items:center;justify-content:center;height:34px;padding:0 7px;border-radius:9px}
.mseg [aria-pressed=true] span{background:var(--chalk);color:var(--bg)}
.own{display:flex;align-items:center;justify-content:space-between;gap:8px;background:#17324a;border-radius:12px;padding:2px 2px 2px 14px;margin:0 0 8px;font-size:14px}
.own button,.lnk{min-height:44px;padding:0 12px;border:0;background:none;color:#a9d7ff;font:700 14px var(--body);cursor:pointer}
.pitch{position:relative;border-radius:18px;background:var(--turf);overflow:hidden;padding:10px 4px 0}
.pitch>svg{position:absolute;left:0;top:0;width:100%;height:calc(100% - 78px)}
.row,.benchrow{position:relative;display:flex;justify-content:center;gap:2px}.row{margin-bottom:6px}
.benchrow{background:#0f3021;margin:0 -4px;padding:8px 4px}
.p{flex:0 1 84px;min-width:0;padding:0;border:0;background:none;color:inherit;font:inherit;text-align:center;cursor:pointer;display:flex;flex-direction:column;align-items:center;transition:transform .12s}
.p:active{transform:scale(.96)}
.shirt{width:32px;height:30px;margin:5px auto 5px;border-radius:7px 7px 5px 5px;background:var(--c,#ddd);position:relative}
.shirt.img{width:44px;height:40px;margin:0 auto;border-radius:0;background-color:transparent;background-size:contain;background-repeat:no-repeat;background-position:center}
.benchrow .shirt.img{width:32px;height:29px}
.p .n{max-width:100%;padding:0 5px;border-radius:4px;background:var(--chalk);color:var(--bg);font-size:13px;line-height:18px;font-weight:700;font-stretch:80%;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.benchrow .p .n{background:none;color:var(--chalk);line-height:17px}
.p.mine .n,.benchrow .p.mine .n{background:var(--acc);color:#08213a}
.p .o{font-size:12px;line-height:16px;color:#d2e3d9;white-space:nowrap}.p .x{font-size:17px;line-height:19px;font-weight:700}.benchrow .x{font-size:14px;line-height:17px}
.cb{position:absolute;top:5px;right:-10px;width:22px;height:17px;border-radius:3px;transform:rotate(-24deg);background:var(--band);color:#1c1600;font-size:13px;line-height:17px;font-weight:800;text-align:center}.cb.v{background:var(--chalk);color:#111}
.al{position:absolute;top:0;left:-9px;width:17px;height:17px;border-radius:50%;background:var(--neg);color:#2b1600;font-size:12px;line-height:17px;font-weight:800;text-align:center}
.wk{display:flex;align-items:center;justify-content:space-between;gap:10px;background:var(--surface);border-radius:var(--r);padding:12px 14px;margin:8px 0;text-decoration:none;min-height:44px}
.wk span{display:block;font-size:14px;color:var(--muted)}.wk i{font-style:normal;font-size:18px;font-weight:700;color:var(--acc);white-space:nowrap}
/* Panel nerifrån: ändra en spelare i laget */
.sheet{position:fixed;inset:0;z-index:40;background:rgba(4,8,7,.66);display:flex;align-items:flex-end;justify-content:center}.sheet[hidden]{display:none}
.sh-in{width:100%;max-width:640px;max-height:88vh;overflow-y:auto;background:var(--surface);border-radius:22px 22px 0 0;padding:16px 16px calc(env(safe-area-inset-bottom) + 18px);animation:shin .18s ease-out}
@keyframes shin{from{transform:translateY(24px)}to{transform:none}}
.sh-h{display:flex;justify-content:space-between;align-items:flex-start;gap:8px}.sh-h h2{margin:0;font-size:22px;font-stretch:90%}
.sh-x{width:44px;height:44px;flex:none;border:0;background:none;color:inherit;font-size:26px;line-height:1;cursor:pointer}
.fact{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:8px;margin:12px 0;font-size:13px;color:var(--muted)}.fact b{display:block;font-size:20px;color:var(--chalk)}
.acts{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;margin-bottom:12px}
.act{min-height:48px;border:0;border-radius:12px;background:var(--surface-2);color:var(--chalk);font:700 15px var(--body);cursor:pointer}.act.c{background:var(--band);color:#1c1600}.act.l{width:100%;background:none;box-shadow:inset 0 0 0 1px #44524d}.act:disabled{opacity:.55;cursor:default}
.sw{display:flex;justify-content:space-between;align-items:center;width:100%;min-height:48px;margin:0 0 6px;padding:0 14px;border:0;border-radius:12px;background:var(--surface-2);color:var(--chalk);font:inherit;cursor:pointer}.sh-in .s{margin:0 0 8px}
/* Risknivå */
.risk{margin:14px 0 4px}.risk-h{font-size:15px;font-weight:700;margin:0 2px 8px}
.riskb{display:none;grid-auto-flow:column;grid-auto-columns:1fr;gap:4px;padding:4px;border-radius:14px;background:var(--surface)}.js .riskb{display:grid}
.riskb button{min-height:46px;border:0;border-radius:11px;background:none;color:var(--chalk);font:700 15px/1 var(--body);cursor:pointer}
.riskb button[aria-pressed=true]{background:var(--chalk);color:var(--bg)}
.riskb .tip{font:700 12px/1 var(--body);margin-left:6px;padding:3px 6px;border-radius:9px;background:var(--acc);color:#08213a}
.risk-t{font-size:14px;margin:8px 2px 0}
button:focus-visible,a:focus-visible,summary:focus-visible,input:focus-visible,select:focus-visible,.p:focus-visible{outline:2px solid var(--acc);outline-offset:2px}
/* Menyn */
.tabbar{position:fixed;left:0;right:0;bottom:0;z-index:20;display:grid;grid-template-columns:repeat(4,minmax(0,1fr)) 68px;align-items:center;padding:0 max(8px,env(safe-area-inset-left)) env(safe-area-inset-bottom);background:#151c1a}
.tabbar a{display:flex;flex-direction:column;gap:3px;align-items:center;justify-content:center;height:var(--tabh);text-decoration:none;font-size:13px;font-weight:600;color:#96a39d;min-width:0}
.tabbar svg{width:24px;height:24px;fill:none;stroke:currentColor;stroke-width:1.9;stroke-linecap:round;stroke-linejoin:round}.tabbar a.on{color:var(--chalk)}
.rk{display:none}.risk-A .rk-A,.risk-B .rk-B,.risk-C .rk-C{display:block}.big3 b span.rk{display:none;font:inherit;color:inherit;margin:0}.risk-A span.rk-A,.risk-B span.rk-B,.risk-C span.rk-C,.risk-A .big3 b .rk-A,.risk-B .big3 b .rk-B,.risk-C .big3 b .rk-C{display:inline}
.kpi b span.rk{font:inherit;color:inherit;margin:0;display:none}.risk-A .kpi b .rk-A,.risk-B .kpi b .rk-B,.risk-C .kpi b .rk-C{display:inline}
.js #analys .an:not(.on){display:none}.subnav a.on{background:var(--flood);border-color:var(--flood);color:#140c00}
.jsonly{display:none}.js .jsonly{display:block}.js .nojs,.js .nojs-msg{display:none}.allpp .pp{display:block}
.pl,.p[data-id]{cursor:pointer}.p[data-id]:focus-visible{outline:2px solid var(--flood);outline-offset:2px;border-radius:6px}
@media (hover:hover){.pl:hover{text-decoration:underline}}
.jsonly .card:active,.jsonly .card:hover{transform:none}
.list .it>div:first-child{flex:1}
.list .it.sold>div:first-child>b{text-decoration:line-through;color:var(--muted)}.list .it.dim{opacity:.55}
.inp{display:block;width:100%;min-height:44px;background:var(--surface-2);border:1px solid var(--line);border-radius:10px;color:var(--chalk);font-size:16px;padding:0 12px;font-family:inherit}
select.inp{-webkit-appearance:none;appearance:none;background-image:linear-gradient(45deg,transparent 50%,var(--muted) 50%),linear-gradient(135deg,var(--muted) 50%,transparent 50%);background-position:calc(100% - 18px) 19px,calc(100% - 13px) 19px;background-size:5px 5px;background-repeat:no-repeat;padding-right:30px}
.inp:focus{outline:2px solid var(--acc);outline-offset:1px}
.lbl2{display:block;font-size:var(--t-s);color:var(--muted);margin:10px 2px 4px}.lbl2 b{color:var(--chalk)}
.ctl2{display:grid;grid-template-columns:1fr 1fr;gap:0 10px}.ctl2>div{min-width:0}
.rng{display:block;width:100%;height:44px;margin:0;accent-color:var(--acc)}
.seg2{display:grid;grid-auto-flow:column;grid-auto-columns:1fr;gap:4px;margin-top:10px}
.seg2 button,.sbtn,.cmp,.dlg .x{font-family:var(--disp);cursor:pointer;color:var(--chalk);border:1px solid var(--line);background:var(--surface-2);transition:transform .12s,background .15s}
.seg2 button{min-height:44px;border-radius:8px;font-size:15px;font-weight:700}
.seg2 button.on{background:var(--flood);color:#140c00;border-color:var(--flood)}
.sbtn{min-height:44px;min-width:66px;padding:0 12px;border-radius:10px;font-size:14px;font-weight:700}
.sbtn.buy{display:block;margin:4px 0 0 auto;background:var(--acc);color:#06140c;border-color:var(--acc)}.sbtn:disabled{opacity:.3;cursor:default}
.cmp{flex:none;width:44px;height:44px;border-radius:10px;font-size:20px;font-weight:800}.cmp.on{background:var(--flood);color:#140c00;border-color:var(--flood)}
.seg2 button:active,.sbtn:active,.cmp:active{transform:scale(.95)}
.btnrow{display:flex;gap:8px;margin-top:12px;flex-wrap:wrap}.btnrow .btn{flex:1 1 140px}
.netto{margin-top:8px;font-weight:700}.tbl tr.tot td{font-weight:800;border-top:2px solid var(--line)}.tbl tr.bn td{border-top:2px solid var(--muted)}
.wide{width:100%;margin-top:8px}.btn[hidden]{display:none}
.fxr{display:flex;gap:3px;margin-top:5px}.fxr .f{min-width:36px;padding:2px 4px}
.tbl td .f{display:inline-block;min-width:36px;margin-right:2px}
.dot{display:inline-block;width:9px;height:9px;border-radius:50%;margin-right:5px}
.cmph{display:flex;justify-content:space-between;align-items:center;gap:10px}.cmph h3{margin:0}
.subnav{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:6px;margin:6px 0 4px}
.subnav::-webkit-scrollbar{display:none}
.subnav a:focus-visible,.subnav a:active{border-color:var(--flood);color:var(--flood)}
.subnav a{min-height:44px;display:flex;align-items:center;justify-content:center;border-radius:12px;text-decoration:none;font-size:14px;font-weight:600;background:var(--surface);min-width:0}
#analys .seg{position:static}
#a-liga,#a-chips,#a-difs,#a-fx,#a-acc,#a-stat,#a-src{scroll-margin-top:64px}
.t-ok{background:#174a2c;color:#bff5d4}.t-bad{background:#5a1a1a;color:#ffd0d0}
.srct td{white-space:normal}.srct td .s{display:block}
[data-ago]:after{content:" (" attr(data-ago) ")";color:var(--muted)}
.dlg{position:fixed;inset:0;z-index:50;background:rgba(0,0,0,.62);display:flex;align-items:flex-end;justify-content:center}
.dlg[hidden]{display:none}
.dlg-in{background:var(--bg);border:1px solid var(--line);border-bottom:0;border-radius:18px 18px 0 0;width:100%;max-width:640px;max-height:90vh;overflow-y:auto;-webkit-overflow-scrolling:touch;
padding:16px 14px calc(18px + env(safe-area-inset-bottom));animation:sheet .24s cubic-bezier(.2,.7,.2,1)}
@keyframes sheet{from{transform:translateY(30px);opacity:0}to{transform:none;opacity:1}}
.modal body{overflow:hidden}
.dlg-h{display:flex;justify-content:space-between;gap:10px;align-items:flex-start}.dlg-h h2{margin:0;display:block}
.dlg .x{flex:none;width:44px;height:44px;border-radius:10px;font-size:26px;line-height:1}
.dlg .meta{display:flex;flex-wrap:wrap;gap:6px;margin-top:10px}
.chart{display:block;width:100%;height:auto;margin-top:6px}
.chart .ax,.chart .grid{stroke:var(--line);stroke-width:1}.chart .b0{fill:#3c454b}.chart .b1{fill:#4a9ff0}.chart .b2{fill:#6d7a75}.ln1{fill:none;stroke:#4a9ff0;stroke-width:2.5;stroke-linejoin:round}.pt{fill:#4a9ff0;stroke:var(--surface);stroke-width:2}.hit{fill:transparent;cursor:pointer}.hit.on{fill:rgba(255,255,255,.08)}
.chart text{fill:var(--muted);font-size:12px;text-anchor:middle;font-family:var(--body)}.chart .v{fill:var(--chalk)}
.chart .yl{text-anchor:end}.chart .wh{stroke:var(--flood);stroke-width:2}.chart .sep{stroke:var(--muted);stroke-dasharray:3 3}
@media (prefers-reduced-motion:reduce){html{scroll-behavior:auto}*,*:before,*:after{animation:none !important;transition:none !important}.js .bar i{width:var(--w,0)}}
.cbtn{justify-self:center;width:52px;height:52px;border:0;border-radius:26px;background:var(--acc);color:#08213a;display:none;align-items:center;justify-content:center;cursor:pointer}.js .cbtn{display:flex}.tabbar .cbtn svg{width:26px;height:26px}
main{overflow-x:clip}.tab,.an,.tab [id]{scroll-margin-top:calc(env(safe-area-inset-top) + 64px)}.capcard .arms i,.gw .xp{font-weight:700}
html:not(.js) .tabbar{grid-template-columns:repeat(4,1fr)}
.upd.jsonly{border:0;font-weight:600;font-family:var(--body);cursor:pointer;white-space:nowrap}.upd.ok{background:#17324a;color:#a9d7ff}
.btn2{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;margin:10px 0 0}
.act.g{background:var(--acc);color:#08213a}.act.on{box-shadow:inset 0 0 0 2px var(--acc)}
.kr{display:flex;align-items:center;justify-content:space-between;gap:10px;min-height:60px;padding:8px 0;border-top:1px solid var(--line)}.kr>div{min-width:0}.kr b{display:block;font-size:16px}.kr span{display:block;font-size:14px;color:var(--muted)}
.kr button{flex:none;min-height:44px;min-width:104px;padding:0 12px;border:0;border-radius:12px;background:var(--surface-2);color:var(--chalk);font:700 14px var(--body);cursor:pointer}.kr button[aria-pressed=true]{background:var(--acc);color:#08213a}
.kr.w span{color:var(--neg)}
.sv{background:var(--surface-2);border-radius:14px;padding:14px;margin:0 0 10px}.sv .q{font-size:13px;color:var(--muted)}.sv h3{margin:3px 0 4px;font-size:18px}.sv p{margin:0 0 6px;font-size:15px;line-height:1.45}
.sv .x0{margin:8px 0 0;display:grid;grid-template-columns:84px minmax(0,1fr);gap:6px 10px;font-size:14px;line-height:1.4}.sv dt{color:var(--muted)}.sv dd{margin:0}
.qs{display:flex;flex-wrap:wrap;gap:8px;margin:12px 0}.qs button{min-height:44px;padding:0 14px;border:0;border-radius:22px;background:#17324a;color:#cfe7ff;font:600 14px var(--body);cursor:pointer}
.ask{display:flex;gap:8px;margin:0 0 12px}.ask input{flex:1;min-width:0;height:48px}.ask button{flex:none;height:48px;padding:0 16px;border:0;border-radius:12px;background:var(--acc);color:#08213a;font:700 15px var(--body);cursor:pointer}
.db{display:grid;grid-auto-flow:column;grid-auto-columns:1fr;gap:6px;margin:10px 0 0;text-align:center;font-size:12px;color:var(--muted)}.db b{display:block;font-size:14px;color:var(--chalk)}.db i{display:block;height:34px;position:relative;margin:4px 0}.db i:after{content:"";position:absolute;left:15%;right:15%;bottom:0;height:var(--h);min-height:2px;border-radius:3px;background:var(--acc)}.db .m i:after{background:var(--neg)}
.vs{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;margin-top:8px}.vs div{background:var(--surface-2);border-radius:12px;padding:12px;font-size:13px;color:var(--muted)}.vs b{display:block;font-size:22px;color:var(--chalk)}.vs .on{box-shadow:inset 0 0 0 2px var(--acc)}
.cb-r{display:grid;grid-template-columns:52px minmax(0,1fr) 48px;gap:10px;align-items:center;min-height:30px;font-size:14px;color:var(--muted)}.cb-r b{text-align:right;color:var(--chalk)}.cb-r.on span{color:var(--acc);font-weight:700}.cb-r .bar{margin:0}.cb-r.sp .bar i{background:#6d7a75}.cb-r.on .bar i{background:var(--acc)}.cb-r .bar i{background:#4c86b8}
.dlg-in{max-height:100vh;height:100%;border-radius:0;border:0;padding-top:calc(env(safe-area-inset-top) + 12px)}
.mt{align-items:center}.mt-r{display:flex;align-items:center;gap:6px;flex:none}.mt-x em{font-style:normal;font-weight:700;color:var(--acc)}
.fbtn{min-height:44px;padding:0 10px;border:0;border-radius:12px;background:var(--surface);color:var(--chalk);font:700 14px var(--body);cursor:pointer;white-space:nowrap}.fbtn i{font-style:normal;color:var(--muted)}
.ver{background:#17324a;border-radius:14px;padding:6px 6px 2px;margin:0 0 8px}.vseg{display:grid;grid-template-columns:1fr 1fr;gap:4px}
.vseg button{min-height:44px;border:0;border-radius:10px;background:none;color:#cfe7ff;font:600 14px var(--body);cursor:pointer}.vseg [aria-pressed=true]{background:var(--acc);color:#08213a}
.vtx{display:flex;align-items:center;justify-content:space-between;gap:8px;padding:0 0 0 8px;font-size:14px}.vtx button{min-height:44px;padding:0 10px;border:0;background:none;color:#a9d7ff;font:700 14px var(--body);cursor:pointer}
.ver .why{border:0;background:none;margin:0;padding:0 8px}.ver .why summary{min-height:44px}.ver .tbl td,.ver .tbl th{border-color:#2b4c69;color:#dcebf8}.wrapcell2{white-space:normal!important}.ver .note{color:#b9d3e8}
.pitch.own-v{box-shadow:0 0 0 2px var(--acc)}
.p .x small{font-size:12px;font-weight:500;color:#c4d8cd;margin-left:3px}.p .x small.lo{color:var(--neg);font-weight:700}
.p .n.t1{font-size:12px;font-stretch:75%;padding:0 3px}.p .n.t2,.benchrow .p .n.t2{white-space:normal;overflow-wrap:anywhere;line-height:14px;padding:2px 3px}
.dd{display:inline-block;width:8px;height:8px;border-radius:50%;margin-right:4px;vertical-align:0}
.al{box-shadow:0 0 0 2px var(--turf)}.al.x{background:#ff8a5c}
.prio{padding:2px 14px}.pr{display:flex;align-items:center;gap:12px;width:100%;min-height:60px;padding:8px 0;border:0;border-top:1px solid var(--line);background:none;color:inherit;font:inherit;text-align:left;cursor:pointer}.pr:first-child{border-top:0}
.pr>i{flex:none;width:30px;height:30px;border-radius:9px;display:flex;align-items:center;justify-content:center;font-style:normal;font-weight:800;font-size:15px;background:var(--surface-2);color:var(--chalk)}.pr.w>i{background:var(--neg);color:#2b1600}.pr.b>i{background:var(--acc);color:#08213a}.pr.c>i{background:var(--band);color:#1c1600}
.pr>span{flex:1;min-width:0}.pr b{display:block;font-size:16px}.pr small{display:block;font-size:13px;color:var(--muted);line-height:1.35}.pr em{font-style:normal;font-weight:700;font-size:17px}.pr.w em{color:var(--neg)}.pr.b em{color:var(--acc)}
.kap .in>.rk>h2{display:none}.kap .capcard{border:0;padding:0;margin:0}.sw.on{box-shadow:inset 0 0 0 2px var(--acc)}
.huv{border:1px solid rgba(140,202,255,.55)}.hl{display:flex;justify-content:space-between;align-items:center;gap:8px}.tag2{background:var(--acc);color:#08213a;font-weight:700;font-size:13px;border-radius:8px;padding:4px 9px}.huv>h2{display:block;margin:12px 0 2px;font-size:22px;line-height:1.2}
.hx{display:flex;align-items:baseline;gap:8px;margin-bottom:10px;flex-wrap:wrap}.hx b{font-size:28px;color:var(--acc)}.hx span{font-size:14px;color:var(--muted)}
.mv{display:flex;align-items:center;gap:10px;width:100%;min-height:58px;padding:8px 12px;margin:0 0 6px;border:0;border-radius:12px;background:var(--surface-2);color:inherit;font:inherit;text-align:left;cursor:pointer}.mv>i{font-style:normal;font-weight:800;font-size:13px;width:26px}.mv.o>i{color:var(--neg)}.mv.i>i{color:var(--acc)}.mv>span{flex:1;min-width:0}.mv b{font-size:17px}.mv small{display:block;font-size:13px;color:var(--muted)}.mv small b{font-size:13px}.mv em{font-style:normal;font-weight:700;font-size:18px;text-align:right}.mv em small{font-weight:500;font-size:12px}
.cmp2 td{padding:7px 6px}.yl2{margin:6px 0 0;padding:0 0 0 18px;font-size:14px;line-height:1.5}.yl2 li{margin:0 0 3px}.fact.f3{grid-template-columns:repeat(3,minmax(0,1fr))}.fact.f3 b{font-size:17px;white-space:nowrap}
.sk{display:inline-flex;gap:3px;margin-right:6px;vertical-align:1px}.sk i{width:6px;height:12px;border-radius:2px;background:#44524d}.sk1 i:nth-child(-n+1){background:var(--neg)}.sk2 i:nth-child(-n+2){background:var(--chalk)}.sk3 i{background:var(--acc)}
.alt summary>span{flex:1;min-width:0}.alt summary b{font-size:16px}.alt summary small{display:block;margin:2px 0 0;font-size:13px}.alt summary small b{font-size:13px}.alt summary em{font-style:normal;font-weight:700;font-size:17px}.alt.on{border-color:var(--acc)}.btn2.one{grid-template-columns:1fr}
.cb-r.w{grid-template-columns:104px minmax(0,1fr) 46px}.cb-r.w>b:nth-child(2){grid-column:2/-1}.cb-r.w>span{line-height:1.25}#dec .cb-r.w{grid-template-columns:minmax(0,1fr) auto}#dec .cb-r.w>b:nth-child(2){grid-column:auto}.cb-r.mi .bar i{background:var(--neg)}
.fig .chart{max-width:560px}.fig .rd{font-size:14px;font-weight:600;min-height:21px;margin-top:4px}.lg{display:flex;gap:16px;font-size:13px;color:var(--muted)}.lg i{display:inline-block;width:12px;height:12px;border-radius:3px;margin-right:6px;vertical-align:-1px}.k1{background:#4a9ff0}.k3{background:#6d7a75}.lg .k2{height:3px;border-radius:0;background:var(--chalk);vertical-align:4px}
.dv{display:grid;grid-template-columns:44px minmax(0,1fr) 38px;gap:8px;align-items:center;padding:7px 0;border-top:1px solid var(--line);font-size:13px;color:var(--muted)}.dv:first-child{border-top:0}.dv b{display:block;font-size:14px;color:var(--chalk);font-weight:600}.dv div{position:relative;padding-bottom:10px}.dv i{position:absolute;bottom:0;left:50%;width:var(--w);height:6px;border-radius:0 3px 3px 0;background:#4a9ff0}.dv.m i{left:auto;right:50%;background:var(--neg);border-radius:3px 0 0 3px}.dv div:after{content:"";position:absolute;left:50%;bottom:-2px;height:10px;width:1px;background:#6d7a75}.dv em{font-style:normal;font-weight:700;font-size:15px;text-align:right;color:var(--chalk)}
.kv2{display:flex;justify-content:space-between;align-items:center;gap:10px;min-height:48px;padding:6px 0;border-top:1px solid var(--line)}.kv2:first-child{border-top:0}.kv2 span{display:block;font-size:13px;color:var(--muted)}.kv2 em{font-style:normal;font-weight:700;font-size:18px}
.sq{display:grid;grid-template-columns:104px minmax(0,1fr) 44px;gap:8px;align-items:end;width:100%;min-height:48px;padding:6px 0;border:0;border-top:1px solid var(--line);background:none;color:inherit;font:inherit;text-align:left;cursor:pointer}.sq.hd{min-height:0;border:0;font-size:12px;color:var(--muted);cursor:default}.sq b{font-size:14px;overflow:hidden;text-overflow:ellipsis}.sq em{font-style:normal;font-weight:700;text-align:right}.sq.hd em{font-weight:500}
.spk{display:grid;grid-auto-flow:column;grid-auto-columns:1fr;gap:3px;height:36px;align-items:end}.spk i{height:var(--h);min-height:2px;background:#4a9ff0;border-radius:2px 2px 0 0;position:relative;max-height:22px}.spk i.z{background:#55625d}.spk u{position:absolute;bottom:100%;left:-4px;right:-4px;text-align:center;text-decoration:none;font-style:normal;font-size:12px;line-height:13px;color:var(--muted)}
.sv .mx{display:grid;grid-auto-flow:column;grid-auto-columns:minmax(0,1fr);gap:8px;margin:10px 0}.mx div{background:var(--surface);border-radius:12px;padding:10px 12px;font-size:13px;line-height:1.3;color:var(--muted)}.mx b{display:block;font-size:22px;color:var(--chalk);margin-bottom:2px}.mx b.neg{color:var(--neg)}
.ln{display:flex;align-items:flex-start;gap:8px;font-size:14px;line-height:1.4;margin:8px 0}.ln b{display:inline}.ln .sk{margin:3px 0 0;flex:none}.rk1>i{flex:none;width:18px;height:18px;margin-top:1px;border-radius:50%;background:var(--neg);color:#2b1600;font-style:normal;font-weight:800;font-size:12px;line-height:18px;text-align:center}
.als{display:flex;flex-wrap:wrap;gap:8px}.als>*{min-height:48px;padding:7px 12px;border:0;border-radius:12px;background:var(--surface);color:inherit;font:inherit;text-align:left}.als button{cursor:pointer;box-shadow:inset 0 0 0 1px #44524d}.als b{display:block;font-size:14px}.als small{display:block;font-size:13px;color:var(--muted)}
.bs{display:flex;flex-wrap:wrap;gap:8px;margin-top:12px}.bs .act{min-height:44px;padding:0 14px;background:#17324a;color:#cfe7ff;font-size:14px}.qs.f{margin:0 0 12px}.qs.f button{background:none;box-shadow:inset 0 0 0 1px #3c668a}.sv0{background:var(--surface-2);border:0}.sv0 summary small{display:block;margin:0}
.ph{display:flex;align-items:center;gap:12px;min-width:0}.ph .shirt{margin:0;flex:none}.pf{margin:14px 0 10px}.pf>div{background:var(--surface);border-radius:12px;padding:10px 6px;text-align:center}.pf b{font-size:22px}.pf>div:first-child b{color:var(--acc)}
.nx{display:grid;grid-auto-flow:column;grid-auto-columns:minmax(0,1fr);gap:6px;text-align:center}.nx small{display:block;font-size:12px;color:var(--muted);margin-bottom:3px}.nx b{display:block;margin-top:3px;font-size:15px}
.wy{list-style:none;margin:0;padding:0;font-size:15px;line-height:1.35}.wy li{display:flex;gap:10px;align-items:flex-start;padding:5px 0}.wy i{flex:none;width:20px;height:20px;border-radius:50%;font-style:normal;font-weight:800;font-size:14px;line-height:20px;text-align:center}.wy .u{background:var(--acc);color:#08213a}.wy .n{background:var(--neg);color:#2b1600}.wy .q{box-shadow:inset 0 0 0 2px #8b9892;color:var(--chalk)}
.tl{display:grid!important;grid-template-columns:repeat(auto-fit,minmax(96px,1fr));gap:6px;margin-left:0!important;margin-right:0!important;padding-left:0!important;padding-right:0!important;overflow:visible!important}.tl .tile{min-width:0;width:auto}
@media (max-width:360px){.p .n{font-size:12px;padding:0 3px;font-stretch:75%}.gw{flex-basis:92%}.lt>summary,.lt-h{grid-template-columns:26px 1fr 46px 64px}.mt-x b{font-size:34px}.mseg span{padding:0 4px}.mt-x span{font-size:12px}}
@media (min-width:700px){.p{flex-basis:104px}.dlg{align-items:center}.dlg-in{height:auto;max-height:92vh;border-radius:18px}.sheet{align-items:center}.sh-in{border-radius:22px}main{padding-left:24px;padding-right:24px}.top{padding-left:24px;padding-right:24px}}
@media (min-width:1000px){main{max-width:1080px;margin-left:max(200px,calc(50% - 440px));margin-right:24px}.top{padding-left:max(224px,calc(50% - 416px))}.top-in{max-width:1032px;margin:0}
.duo{display:grid;grid-template-columns:minmax(0,1.3fr) minmax(0,1fr);gap:24px;align-items:start}.duo>div>h2:first-child,.duo>div>.rk>h2:first-child{margin-top:4px}
.tabbar{top:0;bottom:0;right:auto;width:176px;display:flex;flex-direction:column;align-items:stretch;gap:4px;padding:76px 12px 24px}.tabbar a{flex-direction:row;justify-content:flex-start;gap:12px;height:48px;padding:0 14px;border-radius:12px;font-size:15px}.tabbar a.on{background:var(--surface-2)}.cbtn{margin-top:auto;align-self:flex-start}}
"""

JS = r"""
(function(){
var d=document,root=d.documentElement;root.classList.add('js');
var tabs=['lag','byten','spelare','analys'],cur=null,inited={};
var links=[].slice.call(d.querySelectorAll('.tabbar a'));
function countUp(el){var to=parseFloat(el.getAttribute('data-count'));if(isNaN(to))return;var suf=el.getAttribute('data-suffix')||'';
 var dec=(el.getAttribute('data-count').split('.')[1]||'').length,t0=null;
 if(matchMedia('(prefers-reduced-motion: reduce)').matches)return;
 function step(t){if(!t0)t0=t;var p=Math.min(1,(t-t0)/600),e=1-Math.pow(1-p,3);el.textContent=(to*e).toFixed(dec)+suf;if(p<1)requestAnimationFrame(step);}
 requestAnimationFrame(step);}
function show(id,anchor){
 if(tabs.indexOf(id)<0)id='lag';
 var old=cur;cur=id;
 if(!inited[id]&&APP[id]){inited[id]=1;try{APP[id]();}catch(e){var c=d.getElementById(id);if(c)c.insertAdjacentHTML('afterbegin','<div class="warn">Kunde inte visa den här delen ('+String(e).slice(0,80)+').</div>');}}
 tabs.forEach(function(t,k){var s=d.getElementById(t);if(!s)return;s.classList.remove('from-l','from-r');
  if(t===id){s.classList.add('on');if(old){s.classList.add(tabs.indexOf(old)<k?'from-r':'from-l');}
   if(!s.classList.contains('seen')){[].forEach.call(s.querySelectorAll('[data-count]'),countUp);setTimeout(function(){s.classList.add('seen');},30);}}
  else s.classList.remove('on');});
 links.forEach(function(a,k){var on=a.getAttribute('data-t')===id;a.classList.toggle('on',on);if(on)a.setAttribute('aria-current','page');else a.removeAttribute('aria-current');});
 var sc=d.getElementById(id);if(sc&&typeof fitN==='function')setTimeout(function(){fitN(sc);},0);
 if(id==='analys'){var el0=anchor&&d.getElementById(anchor),an=el0&&el0.closest('.an');if(!an&&!d.querySelector('#analys .an.on'))an=d.querySelector('#analys .an');
  if(an){[].forEach.call(d.querySelectorAll('#analys .an'),function(x){x.classList.toggle('on',x===an);});
   [].forEach.call(d.querySelectorAll('#analys .subnav a'),function(a){var on=a.getAttribute('href')==='#'+an.id;a.classList.toggle('on',on);if(on){a.setAttribute('aria-current','true');a.parentNode.scrollLeft=a.offsetLeft-60;}else a.removeAttribute('aria-current');});
   if(anchor===an.id){setTimeout(function(){d.querySelector('#analys').scrollIntoView({block:'start',behavior:'instant'});},10);return;}}}
 if(anchor){var el=d.getElementById(anchor);if(el){setTimeout(function(){el.scrollIntoView({block:'start'});},10);}}
 else setTimeout(function(){window.scrollTo({top:0,left:0,behavior:'instant'});},0);
}
/* risknivån: väljs i toppen, gäller hela sidan och kommer ihåg till nästa gång */
var RISK=(root.className.match(/risk-([ABC])/)||[0,'A'])[1];
function setRisk(k,save){if(!d.querySelector('[data-risk="'+k+'"]'))return;RISK=k;
 ['A','B','C'].forEach(function(x){root.classList.toggle('risk-'+x,x===k);});
 [].forEach.call(d.querySelectorAll('[data-risk]'),function(b){b.setAttribute('aria-pressed',b.getAttribute('data-risk')===k?'true':'false');});
 if(save)try{localStorage.setItem('fpl-risk',k);}catch(e){}
 if(T){T.model=modelMoves();renderT();}if(M)redrawAll();}
[].forEach.call(d.querySelectorAll('[data-risk]'),function(b){b.addEventListener('click',function(){setRisk(b.getAttribute('data-risk'),true);});});
function modelMoves(){var A=(P.plans[RISK]||P.plans.A||{}).gw;return A&&A[0]?A[0].mv:[];}
function route(){var h=(location.hash||'#lag').slice(1),el=h?d.getElementById(h):null;
 if(tabs.indexOf(h)>=0)show(h);else if(el){var t=el.closest('.tab');show(t?t.id:'lag',h);}else show('lag');}
function rel(ms){var m=Math.round(ms/60000);if(m<1)return'nyss';if(m<60)return'för '+m+' min sedan';
 var h=Math.round(m/60);if(h<48)return'för '+h+' h sedan';return'för '+Math.round(h/24)+' dagar sedan';}
function tick(){
 var t=d.querySelector('[data-ts]');if(t)t.textContent='uppdaterad '+rel(Date.now()-Date.parse(t.getAttribute('data-ts')));
 [].forEach.call(d.querySelectorAll('[data-rel]'),function(e){var ms=Date.now()-Date.parse(e.getAttribute('data-rel'));if(!isNaN(ms))e.title=rel(ms);e.setAttribute('data-ago',rel(ms));});
 var dl=d.querySelector('[data-dl]'),c=d.querySelector('[data-cd]');
 if(dl&&c){var s=(Date.parse(dl.getAttribute('data-dl'))-Date.now())/1000;
  dl.classList.toggle('soon',s>0&&s<86400);dl.classList.toggle('crit',s>0&&s<7200);
  var dd=Math.floor(s/86400),hh=Math.floor(s%86400/3600),mm=Math.floor(s%3600/60);
  c.textContent=s<=0?'deadline har passerat':dd?dd+' d '+hh+' h kvar':hh+' h '+mm+' min kvar';}
}

/* ------------------------------------------------------------------ data och hjälp */
var P=null,PL={},G=[],NG=0,APP={};
try{P=JSON.parse(d.getElementById('pdata').textContent);}catch(e){P=null;}
if(P){G=P.gws;NG=G.length;P.pl.forEach(function(p){p.xh=sum(p.x);
 p.z=p.z?p.z.map(function(v){return v/100;}):p.x.map(function(){return 0;});
 var hh=p.h;p.h=[];if(hh)P.hg.forEach(function(g,k){if(hh[0][k]!=null)p.h.push([g,hh[0][k],hh[1][k]]);});
 var ww=p.w;p.w={};if(ww)P.wk.forEach(function(k,n){if(ww[n])p.w[k]=ww[n];});
 PL[p.i]=p;});}
var POSN=['','MV','FÖR','MIT','ANF'],STN={d:'osäker',i:'skadad',s:'avstängd',u:'borta',n:'ej spelbar'};
function h(s){return String(s==null?'':s).replace(/[&<>"']/g,function(c){return{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c];});}
function sum(a){var s=0;for(var k=0;k<a.length;k++)s+=a[k];return s;}
function mny(v){return '£'+(v/10).toFixed(1);}
function f1(v){return (Math.round(v*10)/10).toFixed(1);}
function sg(v,dec){dec=dec==null?1:dec;var c=v>0.05?'pos':v<-0.05?'neg':'mut';return '<span class="'+c+'">'+(v>0?'+':v<0?'−':'')+Math.abs(v).toFixed(dec)+'</span>';}
function tsh(i){return P.teams[PL[i].t];}
function stag(p){return (p.st&&p.st!=='a'?'<span class="tag t-warn">'+h(STN[p.st]||p.st)+'</span>':'')+(p.nf?'<span class="tag t-mut" title="'+h(P.nfl)+'">Ny</span>':'');}
function nfNote(p){var n=p.nf;if(!n)return '';
 return '<div class="note"><b>'+h(P.nfl)+'.</b> Kom till klubben inför GW'+n[0]+': '+n[1]+' ligamatcher sedan dess, '+n[2]+' starter och '+n[3]+' minuter. '+
  'Startchansen bygger på '+(n[4]?'förra säsongen i PL (krympt mot nivån för positionen och prisklassen)':'nivån för positionen och prisklassen (ingen förra säsong i PL)')+
  ' tills han har spelat mer. Golv och tak är bredare än för andra spelare.</div>';}
function fxt(t,k){var a=(P.fx[t]||[])[k]||[];if(!a.length)return '<span class="f d0">–</span>';
 return a.map(function(f){return '<span class="f d'+f[2]+'">'+h(f[1]?f[0]:f[0].toLowerCase())+'</span>';}).join('');}
function fxAvg(t){var s=0,n=0;for(var k=0;k<NG;k++){(P.fx[t][k]||[]).forEach(function(f){s+=f[2];n++;});}return n?s/n:9;}

/* ------------------------------------------------------------------ lag: samma regler som Python (best_xi, automatiska byten, kapten) */
function bestXI(ids,k){var by={1:[],2:[],3:[],4:[]};ids.forEach(function(i){by[PL[i].p].push(i);});
 function ord(a,b){return PL[b].x[k]-PL[a].x[k];}
 for(var q=1;q<=4;q++)by[q].sort(ord);
 var xi=by[1].slice(0,1).concat(by[2].slice(0,3),by[3].slice(0,2),by[4].slice(0,1));
 var rest=by[2].slice(3).concat(by[3].slice(2),by[4].slice(1)).sort(ord);
 xi=xi.concat(rest.slice(0,4));var o=xi.slice().sort(ord);
 return {xi:xi,bench:by[1].slice(1).concat(rest.slice(4)),cap:o[0],vice:o[1]};}
function formOK(field){var c={1:0,2:0,3:0,4:0};field.forEach(function(i){c[PL[i].p]++;});
 if(c[2]>5||c[3]>5||c[4]>3||c[1]>1)return false;
 return Math.max(0,3-c[2])+Math.max(0,2-c[3])+Math.max(0,1-c[4])<=11-field.length;}
function autosub(xi,bench,k){var all=xi.concat(bench),q={},cond={},inU={};
 all.forEach(function(i){q[i]=Math.min(1,Math.max(0,PL[i].z[k]));});
 var unc=all.filter(function(i){return q[i]>0.01&&q[i]<0.999;}).sort(function(a,b){return q[b]-q[a];}).slice(0,8);
 unc.forEach(function(i){inU[i]=1;});
 all.forEach(function(i){cond[i]=inU[i]?PL[i].x[k]/(1-q[i]):PL[i].x[k];});
 var order=xi.slice().sort(function(a,b){return PL[a].p-PL[b].p;});
 var gkb=bench.filter(function(b){return PL[b].p==1;}),ob=bench.filter(function(b){return PL[b].p!=1;});
 var tot=0,n=unc.length;
 for(var mask=0;mask<(1<<n);mask++){var pr=1,ab={};
  all.forEach(function(i){if(q[i]>=0.999)ab[i]=1;});
  for(var j=0;j<n;j++){if(mask>>j&1){ab[unc[j]]=1;pr*=q[unc[j]];}else pr*=1-q[unc[j]];}
  if(pr<1e-9)continue;
  var field=order.filter(function(i){return !ab[i];}),used={};
  order.forEach(function(o){if(!ab[o])return;var pool=PL[o].p==1?gkb:ob;
   for(var t=0;t<pool.length;t++){var b=pool[t];if(ab[b]||used[b])continue;
    if(PL[o].p==1||formOK(field.concat([b]))){field.push(b);used[b]=1;break;}}});
  var s=0;field.forEach(function(i){s+=cond[i];});tot+=pr*s;}
 return tot;}
function capx(c,v,k){var qc=PL[c].z[k],qv=PL[v].z[k],cc=qc<0.999?PL[c].x[k]/(1-qc):0,cv=qv<0.999?PL[v].x[k]/(1-qv):0;
 return (1-qc)*cc+qc*(1-qv)*cv;}
function teamRow(ids){var r=[];for(var k=0;k<NG;k++){var L=bestXI(ids,k);r.push(autosub(L.xi,L.bench,k)+capx(L.cap,L.vice,k));}return r;}

/* ------------------------------------------------------------------ små diagram (inline-SVG) */
function svgBars(p){var hist=p.h||[],W=340,H=120,pad=18,n=hist.length+NG,bw=(W-8)/Math.max(n,1);
 var mx=4;hist.forEach(function(r){mx=Math.max(mx,r[1]);});p.x.forEach(function(v){mx=Math.max(mx,v);});
 if(p.q)mx=Math.max(mx,p.q[2]);mx=Math.ceil(mx);
 function y(v){return H-pad-(H-pad-16)*Math.max(v,0)/mx;}
 var s='<svg class="chart" viewBox="0 0 '+W+' '+H+'" role="img" aria-label="Poäng senaste omgångarna och xP framåt">';
 s+='<line x1="0" x2="'+W+'" y1="'+(H-pad)+'" y2="'+(H-pad)+'" class="ax"/>';
 hist.forEach(function(r,k){var x=4+k*bw;s+='<rect x="'+(x+2)+'" y="'+y(r[1])+'" width="'+(bw-4)+'" height="'+(H-pad-y(r[1]))+'" class="b0"/>'+
  '<text x="'+(x+bw/2)+'" y="'+(y(r[1])-3)+'" class="v">'+r[1]+'</text><text x="'+(x+bw/2)+'" y="'+(H-4)+'" class="l">'+r[0]+'</text>';});
 p.x.forEach(function(v,k){var x=4+(hist.length+k)*bw;s+='<rect x="'+(x+2)+'" y="'+y(v)+'" width="'+(bw-4)+'" height="'+(H-pad-y(v))+'" class="b1"/>'+
  '<text x="'+(x+bw/2)+'" y="'+(y(v)-3)+'" class="v">'+f1(v)+'</text><text x="'+(x+bw/2)+'" y="'+(H-4)+'" class="l">'+G[k]+'</text>';
  if(k===0&&p.q){var cx=x+bw/2;s+='<line x1="'+cx+'" x2="'+cx+'" y1="'+y(p.q[2])+'" y2="'+y(p.q[0])+'" class="wh"/>'+
   '<line x1="'+(cx-5)+'" x2="'+(cx+5)+'" y1="'+y(p.q[2])+'" y2="'+y(p.q[2])+'" class="wh"/><line x1="'+(cx-5)+'" x2="'+(cx+5)+'" y1="'+y(p.q[0])+'" y2="'+y(p.q[0])+'" class="wh"/>';}});
 if(hist.length){var xs=4+hist.length*bw;s+='<line x1="'+xs+'" x2="'+xs+'" y1="6" y2="'+(H-pad)+'" class="sep"/>';}
 return s+'</svg>';}
var COLS=['#8ccaff','#f3f6f3','#ffb066','#7ddba0'];
function svgLines(ids){var W=340,H=140,pl=26,pb=18,mx=2;ids.forEach(function(i){PL[i].x.forEach(function(v){mx=Math.max(mx,v);});});mx=Math.ceil(mx);
 function X(k){return pl+(W-pl-10)*(NG>1?k/(NG-1):0.5);}function Y(v){return H-pb-(H-pb-8)*v/mx;}
 var s='<svg class="chart" viewBox="0 0 '+W+' '+H+'" role="img" aria-label="xP per omgång för valda spelare">';
 [0,mx/2,mx].forEach(function(v){s+='<line x1="'+pl+'" x2="'+W+'" y1="'+Y(v)+'" y2="'+Y(v)+'" class="grid"/><text x="'+(pl-4)+'" y="'+(Y(v)+4)+'" class="yl">'+f1(v)+'</text>';});
 G.forEach(function(g,k){s+='<text x="'+X(k)+'" y="'+(H-4)+'" class="l">'+g+'</text>';});
 ids.forEach(function(i,n){var pts=PL[i].x.map(function(v,k){return X(k).toFixed(1)+','+Y(v).toFixed(1);}).join(' ');
  s+='<polyline points="'+pts+'" fill="none" stroke="'+COLS[n]+'" stroke-width="2.5" stroke-linejoin="round"/>';
  PL[i].x.forEach(function(v,k){s+='<circle cx="'+X(k)+'" cy="'+Y(v)+'" r="3" fill="'+COLS[n]+'"/>';});});
 return s+'</svg>';}

/* ------------------------------------------------------------------ spelardetalj */
var dlg=d.getElementById('dlg'),lastFocus=null;
var PGR=['','målvakter','försvarare','mittfältare','anfallare'];
function peers(p){return P.pl.filter(function(x){return x.p===p.p&&x.ps>=.5;});}
function placP(p){var a=peers(p);if(a.indexOf(p)<0)a.push(p);return [a.filter(function(x){return x.xh>p.xh;}).length+1,a.length];}
function sprP(p){var a=(p.ax||[]).map(function(x){return x[0];}).filter(function(v){return v!=null;});return a.length>1?[Math.min.apply(null,a),Math.max.apply(null,a)]:null;}
/* Varför högt eller lågt: jämför med ordinarie spelare på samma position. '+' drar upp, '-' drar ner, '?' osäkert */
function whyP(p){var o=[],a=peers(p),andel=function(f){return a.length?a.filter(function(x){return f(x)<f(p);}).length/a.length:0;},fx=fxAvg(p.t),br=p.br;
 if(p.ps>=.85)o.push(['+','Startar nästan alltid ('+pctn(p.ps)+')']);else if(p.ps<.6)o.push(['-','Osäker startplats ('+pctn(p.ps)+' startchans)']);
 if(p.z[0]>=.25)o.push(['-',pctn(p.z[0])+' risk att han inte spelar nästa omgång']);
 if(p.p>1){var g=andel(function(x){return x.g;});if(g>=.75)o.push(['+','Bland de bästa '+Math.max(1,Math.round((1-g)*100))+' % av '+PGR[p.p]+' i väntade mål och assist ('+p.g.toFixed(2)+' per 90)']);else if(g<=.25)o.push(['-','Få väntade mål och assist ('+p.g.toFixed(2)+' per 90)']);}
 if(br&&p.p<3&&br[3]>=1.2)o.push(['+','Bra chans till hållen nolla (ger '+br[3].toFixed(1)+' xP)']);if(br&&br[6]>=.7)o.push(['+','Tar ofta poäng för defensiva bidrag ('+br[6].toFixed(1)+' xP)']);
 if(fx<=2.6)o.push(['+','Lätta matcher framöver (snittsvårighet '+fx.toFixed(1)+' av 5)']);else if(fx>=3.4&&fx<9)o.push(['-','Svåra matcher framöver (snittsvårighet '+fx.toFixed(1)+' av 5)']);
 for(var k=0;k<NG;k++){var n=(P.fx[p.t][k]||[]).length;if(n===0)o.push(['-','Ingen match i GW'+G[k]]);else if(n>1)o.push(['+','Två matcher i GW'+G[k]]);}
 var s=sprP(p);if(s&&s[1]-s[0]>=1.5)o.push(['?','Modellerna är oense: '+f1(s[0])+' till '+f1(s[1])+' xP nästa omgång']);if(p.nf)o.push(['?','Ny i klubben, lite underlag']);
 return o.length?o:[['?','Nära snittet på alla punkter']];}
function openP(id){var p=PL[id];if(!p||!dlg)return;lastFocus=d.activeElement;
 var q=p.q,rows='',pl=placP(p),br=p.br,tot=br?sum(br.map(Math.abs)):0;
 for(var k=0;k<NG;k++){rows+='<tr><td>GW'+G[k]+'</td><td>'+fxt(p.t,k)+'</td><td class="r"><b>'+f1(p.x[k])+'</b></td><td class="r">'+p.m[k]+'</td><td class="r">'+Math.round(p.z[k]*100)+'%</td></tr>';}
 var wn={'3':'Senaste 3','6':'Senaste 6','säsong':'Säsong','hemma':'Hemma','borta':'Borta'},wr='';
 ['3','6','säsong','hemma','borta'].forEach(function(k){var w=p.w&&p.w[k];if(!w)return;
  wr+='<tr><td>'+wn[k]+'</td><td class="r">'+w[0]+'</td><td class="r">'+w[1]+'</td><td class="r">'+w[2]+'</td><td class="r">'+w[3].toFixed(2)+'</td><td class="r">'+w[4].toFixed(2)+'</td>'+(p.p<4?'<td class="r">'+(w[5]||0).toFixed(1)+'</td>':'')+'</tr>';});
 var pills=(q?'<span class="pill">Golv–tak <b>'+q[0]+'–'+q[2]+'</b></span><span class="pill">10+ <b>'+Math.round(q[3]*100)+'%</b></span>':'')+
  (p.ty?'<span class="pill">Typ <b>'+h(p.ty)+'</b></span>':'')+'<span class="pill">Ägd <b>'+p.o+'%</b></span>'+
  (p.e!=null?'<span class="pill">EO '+h(P.league)+' <b>'+p.e+'%</b></span>':'')+
  '<span class="pill">Säsong <b>'+p.pt+' p · '+p.mi+' min</b></span>'+(p.pr?'<span class="pill">Pris <b class="'+(p.pr>0?'up':'down')+'">'+(p.pr>0?'↑':'↓')+' trolig</b></span>':'');
 var de=function(t,s,b){return b?'<details><summary>'+t+(s?' <small>'+s+'</small>':'')+'</summary><div class="in">'+b.replace(/^<h3>.*?<\/h3>/,'')+'</div></details>':'';},ic={'+':['u','+'],'-':['n','−'],'?':['q','?']};
 dlg.innerHTML='<div class="dlg-in" role="dialog" aria-modal="true" aria-labelledby="dlgt"><div class="dlg-h"><div class="ph"><span class="shirt'+(P.im.indexOf(p.t)>=0?' img '+(p.p===1?'g-':'s-')+p.t:'')+'" style="--c:'+P.tc[p.t]+'"></span><div><h2 id="dlgt">'+h(p.n)+stag(p)+'</h2>'+
  '<div class="s mut">'+h(P.tname[p.t])+' · '+POSN[p.p]+' · '+mny(p.c)+(p.s!=null&&p.s!==p.c?' (säljpris '+mny(p.s)+')':'')+'</div></div></div>'+
  '<button class="x" type="button" aria-label="Stäng">×</button></div>'+(p.nw?'<div class="warn">'+h(p.nw)+'</div>':'')+
  '<div class="fact pf"><div><b>'+f1(p.x[0])+'</b>xP GW'+G[0]+'</div><div><b class="'+(p.m[0]<60?'neg':'')+'">'+p.m[0]+'</b>minuter</div><div><b class="'+(p.ps<.6?'neg':'')+'">'+pctn(p.ps)+'</b>startchans</div><div><b>'+p.fo.toFixed(1)+'</b>form</div></div>'+
  '<div class="nx">'+G.slice(0,N5).map(function(g,k){return '<div><small>GW'+g+'</small>'+fxt(p.t,k)+'<b>'+f1(p.x[k])+'</b></div>';}).join('')+'</div>'+
  '<h3>Varför det här värdet <small>plats '+pl[0]+' av '+pl[1]+' '+PGR[p.p]+'</small></h3><div class="card"><ul class="wy">'+whyP(p).map(function(x){return '<li><i class="'+ic[x[0]][0]+'" aria-hidden="true">'+ic[x[0]][1]+'</i>'+h(x[1])+'</li>';}).join('')+'</ul>'+
  (tot?'<div class="s mut" style="margin-top:10px">Så byggs xP för GW'+G[0]+' i egen modell</div>'+br.map(function(v,k){return [P.brk[k],v];}).filter(function(x){return Math.abs(x[1])>=.05;}).sort(function(a,b){return Math.abs(b[1])-Math.abs(a[1]);}).map(function(x){return '<div class="cb-r w'+(x[1]<0?' mi':'')+'"><span>'+h(x[0].charAt(0).toUpperCase()+x[0].slice(1))+'</span><div class="bar"><i style="--w:'+Math.round(100*Math.abs(x[1])/tot)+'%"></i></div><b>'+sgT(x[1])+'</b></div>';}).join('')+(p.ax?'<div class="note">Egen modell är en av '+P.axn.length+' modeller i xP-talet överst, så summan kan skilja.</div>':''):'')+'</div>'+
  '<h3>Poäng och prognos</h3><div class="card">'+svgBars(p)+'<div class="note">Grå = poäng de senaste omgångarna. Blå = xP framåt. Strecket visar var 8 av 10 utfall väntas hamna.</div></div>'+nfNote(p)+
  '<div class="meta">'+pills+'</div>'+
  de('Alla omgångar','xP, minuter, risk','<div class="tblw"><table class="tbl"><tr><th>Omg.</th><th>Match</th><th class="r">xP</th><th class="r">Min</th><th class="r">Spelar ej</th></tr>'+rows+'</table></div>')+
  de('Statistik','form och säsong',wr?'<div class="tblw"><table class="tbl"><tr><th>Fönster</th><th class="r">Omg.</th><th class="r">Min</th><th class="r">Poäng</th><th class="r">xG/90</th><th class="r">xA/90</th>'+(p.p<4?'<th class="r">DC/90</th>':'')+'</tr>'+wr+'</table></div><div class="note">Från FPL:s data per omgång. Hemma och borta gäller hela säsongen.</div>':'')+
  de('Modellerna','vad varje prognos säger',axTable(p))+de('Statistik per källa','per 90 min',ssTable(p))+de('FPL Cat','minuter och spridning',fcTable(p))+
  '</div>';
 dlg.hidden=false;root.classList.add('modal');var b=dlg.querySelector('.x');if(b)b.focus();}
function ssTable(p){if(!p.ss||!P.sk)return '';var r='',v=function(x){return x==null?'–':(+x).toFixed(2);};
 p.ss.forEach(function(e){var k=P.sk[e[0]];if(!k)return;
  r+='<tr><td>'+h(k[0])+'</td><td><span class="tag src">'+h(k[1])+(k[2]?' · ber.':'')+'</span></td><td class="r">'+v(e[1])+'</td><td class="r"><b>'+v(e[2])+'</b></td></tr>';});
 if(!r)return '';
 return '<h3>Statistik per källa <small>per 90 min</small></h3><div class="tblw"><table class="tbl"><tr><th>Fält</th><th>Källa</th><th class="r">Senaste 6</th><th class="r">Säsong</th></tr>'+r+'</table></div>'+
  '<div class="note">Varje leverantör har sin egen xG-modell. Värdena visas sida vid sida och slås inte ihop. FPL = FPL:s officiella data, Core = FPL-Core-Insights, Understat = understat.com, Striker = StrikerAPI (de två sista bara säsong; Striker bara för de 100 bästa). ber. = beräknat från källans värden. Per 90 räknas på minuterna i källans egna matcher.</div>';}
function axTable(p){if(!p.ax||!P.axn)return '';var r='';
 for(var k=0;k<NG;k++){r+='<tr><td>GW'+G[k]+'</td><td class="r"><b>'+f1(p.x[k])+'</b></td>'+p.ax.map(function(a){var x=a[k];return '<td class="r">'+(x==null?'–':f1(x))+'</td>';}).join('')+'</tr>';}
 return '<h3>Modellerna <small>xP</small></h3><div class="tblw"><table class="tbl"><tr><th>Omg.</th><th class="r">Samlad</th>'+P.axn.map(function(x){return '<th class="r">'+h(x)+'</th>';}).join('')+'</tr>'+r+'</table></div>'+
  '<div class="note">Samlad = alla modeller vägda efter hur rätt de haft. Den styr planen. – = modellen har ingen prognos för omgången. '+P.axc+'.</div>';}
function fcTable(p){if(!p.fc||!P.fccr)return '';var r='',v=function(x,d){return x==null?'–':(+x).toFixed(d);};
 for(var k=0;k<NG;k++){var e=p.fc[k];if(!e)continue;
  r+='<tr><td>GW'+G[k]+'</td><td class="r"><b>'+v(e[0],1)+'</b></td><td class="r">'+(e[1]==null?'–':Math.round(e[1]))+'</td><td class="r">'+(e[2]==null?'–':Math.round(e[2]*100)+'%')+'</td><td class="r">'+(e[3]==null?'–':v(e[3],0)+'–'+v(e[4],0))+'</td></tr>';}
 if(!r)return '';
 return '<h3>FPL Cat <small>minuter och spridning</small></h3><div class="tblw"><table class="tbl"><tr><th>Omg.</th><th class="r">xP</th><th class="r">Min</th><th class="r">Start</th><th class="r">P10–P90</th></tr>'+r+'</table></div>'+
  '<div class="note">'+P.fccr+'. '+h(P.fcat||'')+'</div>';}
function closeP(){if(!dlg||dlg.hidden)return;dlg.hidden=true;dlg.innerHTML='';if(!cs||cs.hidden)root.classList.remove('modal');if(lastFocus&&lastFocus.focus)lastFocus.focus();}
d.addEventListener('click',function(e){var t=e.target;
 if(dlg&&!dlg.hidden){if(t===dlg||t.closest('.x')){closeP();}return;}
 var a=t.closest('[data-id]');if(a&&PL[a.getAttribute('data-id')]&&(!t.closest('button')||t.closest('button.p,button.mv,button.p-lnk'))){e.preventDefault();openP(a.getAttribute('data-id'));}});
d.addEventListener('keydown',function(e){if(e.key==='Escape'){if(dlg&&!dlg.hidden)closeP();else if(sheet&&!sheet.hidden)closeS();else closeC();}});

/* ------------------------------------------------------------------ Mitt lag: förslaget och dina egna ändringar */
var M=null,METR=[['xp','xP'],['min','Min'],['pris','Pris']];
function planG(){return ((P.plans[RISK]||P.plans.A||{}).gw||[])[0];}
/* Beslut (godkänt eller avvisat) sparas i webbläsaren per omgång, risknivå och innehåll: ändras förslaget gäller beslutet inte längre */
function store(k,v){try{if(v===undefined)return JSON.parse(localStorage.getItem(k)||'{}')||{};localStorage.setItem(k,JSON.stringify(v));}catch(e){}return {};}
function sigK(what){var g=planG(),L=M&&M.cur||{};return G[0]+RISK+what+JSON.stringify(what==='byte'?[g.mv,g.ch]:what==='chip'?g.ch:what==='kap'?[L.cap,L.vice]:what==='bank'?L.bn:(L.xi||[]).slice().sort());}
function dec(what){return store('fpl-ok')[sigK(what)]||0;}
function setDec(what,v){var a=store('fpl-ok'),b={};Object.keys(a).forEach(function(k){if(k.indexOf(G[0]+'')===0)b[k]=a[k];});if(v)b[sigK(what)]=v;else delete b[sigK(what)];store('fpl-ok',b);}
function squadChip(g){return g.ch==='wildcard'||g.ch==='freehit';}
/* Valt första drag: huvudförslaget, en annan strategi eller att spara */
function strat(){return P.as.strat[RISK]||[];}
function altMv(){var a=dec('byte')<0?store('fpl-alt')[sigK('byte')]:null;return Array.isArray(a)&&a.length&&a.every(function(m){return P.sq.indexOf(m[0])>=0&&PL[m[1]];})?a:null;}
function curMv(){return dec('byte')<0?altMv()||[]:planG().mv;}
function pickMv(mv){var g=planG(),same=JSON.stringify(mv)===JSON.stringify(g.mv),a=store('fpl-alt'),b={},k=sigK('byte');Object.keys(a).forEach(function(x){if(x.indexOf(G[0]+'')===0)b[x]=a[x];});
 if(same||!mv.length)delete b[k];else b[k]=mv;store('fpl-alt',b);setDec('byte',same?1:-1);redrawAll();}
function squadWith(mv){var s=P.sq.slice();mv.forEach(function(m){s[s.indexOf(m[0])]=m[1];});return s;}
function recM(){var g=planG();
 if(g&&M&&dec('byte')<0){var B=bestXI(squadWith(curMv()),0),R0={xi:B.xi,bn:B.bench,cap:B.cap,vice:B.vice,ch:squadChip(g)?null:g.ch,nya:[]};R0.pts=scoreM(R0,R0.ch)-Math.max(0,curMv().length-P.ft)*P.hit;return R0;}
 return g?{xi:g.xi.slice(),bn:g.bn.slice(),cap:g.c,vice:g.v,pts:g.pts,ch:g.ch,nya:g.mv.map(function(m){return m[1];})}:null;}
function redrawAll(){loadM();M.view='';renderM();renderD();}
/* Lagets poäng med samma regler som planen: automatiska byten, vicekapten och chip */
function scoreM(L,ch){var c=capx(L.cap,L.vice,0)*(ch==='3xc'?2:1);
 return c+(ch==='bboost'?sum(L.xi.concat(L.bn).map(function(i){return PL[i].x[0];})):autosub(L.xi,L.bn,0));}
function ptsM(){return M.rec.pts+scoreM(M.cur,M.rec.ch)-scoreM(M.rec,M.rec.ch);}
function storeM(v){try{if(v===undefined)return JSON.parse(localStorage.getItem('fpl-lag')||'{}')||{};localStorage.setItem('fpl-lag',JSON.stringify(v));}catch(e){return {};}}
function sameSet(a,b){return a.length===b.length&&a.every(function(i){return b.indexOf(i)>=0;});}
function loadM(){M.cur=null;var r=recM(),o=storeM()[RISK],all=r.xi.concat(r.bn);M.rec=r;M.info='';
 var ok=o&&Array.isArray(o.xi)&&Array.isArray(o.bn)&&o.gw===G[0]&&sameSet(o.xi.concat(o.bn),all)&&validM(o.xi)&&o.xi.indexOf(o.cap)>=0&&o.xi.indexOf(o.vice)>=0&&o.cap!==o.vice;
 if(o&&!ok){if(o.gw===G[0])M.info='Förslaget har fått andra spelare sedan du gjorde dina ändringar, så de togs bort.';var a=storeM();delete a[RISK];storeM(a);}
 M.cur=ok?{xi:o.xi,bn:o.bn,cap:o.cap,vice:o.vice}:{xi:r.xi.slice(),bn:r.bn.slice(),cap:r.cap,vice:r.vice};}
function validM(xi){var c={1:0,2:0,3:0,4:0};xi.forEach(function(i){c[PL[i].p]++;});return xi.length===11&&c[1]===1&&c[2]>=3&&c[3]>=2&&c[4]>=1;}
function changedM(){var r=M.rec,c=M.cur;return c.cap!==r.cap||c.vice!==r.vice||!sameSet(c.xi,r.xi)||c.bn.join()!==r.bn.join();}
function setM(L){M.cur=L;M.view='';var a=storeM();if(changedM())a[RISK]={gw:G[0],xi:L.xi,bn:L.bn,cap:L.cap,vice:L.vice};else delete a[RISK];storeM(a);M.info='';closeS();renderM();}
function oppM(p,k){var a=(P.fx[p.t]||[])[k]||[];return a.length?a.map(function(f){return h(f[0])+(f[1]?' (H)':' (B)');}).join(', '):'ingen match';}
function warnM(p){return p.st!=='a'||p.z[0]>=0.25;}
function valM(p){return M.m==='min'?p.m[0]+'′':M.m==='pris'?mny(p.c):f1(p.x[0]);}
function dotM(t,k){var a=(P.fx[t]||[])[k]||[];return a.length?'<i class="dd d'+Math.max.apply(null,a.map(function(f){return f[2];}))+'"></i>':'';}
function cardM(i,bench){var p=PL[i],L=shown(),img=P.im.indexOf(p.t)>=0,ny=!bench&&M.rec.xi.indexOf(i)<0;
 return '<button type="button" class="p'+(ny?' mine':'')+'" data-m="'+i+'" aria-label="'+h(p.n)+', '+oppM(p,0)+', '+f1(p.x[0])+' xP'+(i===L.cap?', kapten':i===L.vice?', vicekapten':'')+(warnM(p)?', osäker':'')+'">'+
  '<span class="shirt'+(img?' img '+(p.p===1?'g-':'s-')+p.t:'')+'" style="--c:'+P.tc[p.t]+'">'+(i===L.cap?'<span class="cb">C</span>':i===L.vice?'<span class="cb v">V</span>':'')+(warnM(p)?'<span class="al'+(p.z[0]>=.75?' x':'')+'">'+(p.z[0]>=.75?'×':'!')+'</span>':'')+'</span>'+
  '<span class="n">'+h(p.n)+'</span><span class="o">'+dotM(p.t,0)+oppM(p,0)+'</span><span class="x">'+valM(p)+(M.m==='xp'?'<small'+(p.m[0]<60?' class="lo"':'')+'>'+p.m[0]+'′</small>':'')+'</span></button>';}
/* den version som visas: din, eller förslaget om du valt att titta på det */
function shown(){return M.view==='rec'?M.rec:M.cur;}
function riskM(L){return 1-L.xi.reduce(function(a,i){return a*(1-PL[i].z[0]);},1);}
function formM(L){return [2,3,4].map(function(q){return L.xi.filter(function(i){return PL[i].p===q;}).length;}).join('-');}
APP.lag=function(){var box=d.getElementById('ml');if(!box||!P||!recM())return;
 M={m:'xp',view:''};loadM();setTimeout(renderD,0);
 box.addEventListener('click',function(e){var b=e.target.closest('button');if(!b)return;
  if(b.hasAttribute('data-m')){if(M.view==='rec'&&changedM())openP(+b.getAttribute('data-m'));else openS(+b.getAttribute('data-m'));}
  else if(b.hasAttribute('data-vw')){M.view=b.getAttribute('data-vw');renderM();}
  else if(b.hasAttribute('data-fm'))openF();
  else if(b.hasAttribute('data-mm')){M.m=b.getAttribute('data-mm');renderM();}
  else if(b.hasAttribute('data-mr')){var r=M.rec;setM({xi:r.xi.slice(),bn:r.bn.slice(),cap:r.cap,vice:r.vice});}});
 renderM();};
function diffM(){var r=M.rec,c=M.cur,o=[],In=c.xi.filter(function(i){return r.xi.indexOf(i)<0;}),Ut=r.xi.filter(function(i){return c.xi.indexOf(i)<0;});
 if(formM(r)!==formM(c))o.push(['Formation',formM(r),formM(c)]);
 if(In.length)o.push(['Elvan',Ut.map(nm).join(', '),In.map(nm).join(', ')]);
 if(r.cap!==c.cap)o.push(['Kapten',nm(r.cap),nm(c.cap)]);if(r.vice!==c.vice)o.push(['Vice',nm(r.vice),nm(c.vice)]);
 if(!In.length&&r.bn.join()!==c.bn.join())o.push(['Bänk',r.bn.map(nm).join(', '),c.bn.map(nm).join(', ')]);return o;}
function verM(diff){if(!changedM())return '';var a=riskM(M.rec),b=riskM(M.cur),v=M.view==='rec',up=b-a>=.005;
 return '<div class="ver"><div class="vseg" role="group" aria-label="Vilken version visas"><button type="button" data-vw="rec" aria-pressed="'+v+'">Förslaget <b>'+f1(M.rec.pts)+'</b></button><button type="button" data-vw="" aria-pressed="'+!v+'">Din version <b>'+f1(M.rec.pts+diff)+'</b></button></div>'+
  '<div class="vtx"><span><b class="'+(diff<-.05?'neg':diff>.05?'pos':'')+'">'+(diff<0?'−':'+')+Math.abs(diff).toFixed(1)+' xP</b> mot förslaget · '+(Math.abs(b-a)<.005?'samma risk':'<b class="'+(up?'neg':'pos')+'">'+(up?'högre':'lägre')+' risk</b>')+'</span><button type="button" data-mr="1">Återställ</button></div>'+
  '<details class="why"'+(M.open?' open':'')+'><summary>Se ändringarna</summary><table class="tbl"><tr><th></th><th>Förslaget</th><th>Din version</th></tr>'+diffM().map(function(x){return '<tr><td>'+x[0]+'</td><td class="wrapcell2">'+h(x[1])+'</td><td class="wrapcell2"><b>'+h(x[2])+'</b></td></tr>';}).join('')+
  '<tr><td>Risk</td><td>'+Math.round(a*100)+'%</td><td><b>'+Math.round(b*100)+'%</b></td></tr></table><div class="note">Risk = chansen att minst en i elvan inte spelar.</div></details></div>';}
function renderM(){var box=d.getElementById('ml');if(!box)return;var r=M.rec,diff=scoreM(M.cur,r.ch)-scoreM(r,r.ch),L=shown(),rows='',rec=M.view==='rec'||!changedM(),od=box.querySelector('.ver details');M.open=od&&od.open;
 [1,2,3,4].forEach(function(q){rows+='<div class="row">'+L.xi.filter(function(i){return PL[i].p===q;}).sort(function(a,b){return PL[b].x[0]-PL[a].x[0];}).map(function(i){return cardM(i);}).join('')+'</div>';});
 updK();
 box.innerHTML='<div class="mt"><div class="mt-x"><b>'+f1(rec?r.pts:r.pts+diff)+'</b><span>xP · '+(rec?(dec('byte')<0?'med ditt val':'förslaget'):'<em>din version</em>')+'</span></div><div class="mt-r"><button type="button" class="fbtn" data-fm="1" aria-label="Formation '+formM(L)+', ändra">'+formM(L)+' <i>▾</i></button><div class="mseg" role="group" aria-label="Visa under spelarna">'+
  METR.map(function(m){return '<button type="button" data-mm="'+m[0]+'" aria-pressed="'+(M.m===m[0])+'"><span>'+m[1]+'</span></button>';}).join('')+'</div></div></div>'+
  (M.info?'<div class="note">'+M.info+'</div>':'')+verM(diff)+
  '<div class="pitch'+(rec?'':' own-v')+'">'+LINES+rows+'<div class="benchrow" aria-label="Bänken i inbytesordning">'+L.bn.map(function(i){return cardM(i,1);}).join('')+'</div></div>';
 fitN(box);renderP();}
/* långa namn: först smalare bokstäver, sedan två rader. Inget kapas. */
function fitN(box){[].forEach.call(box.querySelectorAll('.p .n'),function(e){['t1','t2'].forEach(function(c){if(e.scrollWidth>e.clientWidth+1)e.classList.add(c);});});}
d.addEventListener('toggle',function(e){if(e.target.open)fitN(e.target);},true);
/* det viktigaste inför deadline: varningar först, sedan byte, kapten och chip */
function renderP(){var b=d.getElementById('prio');if(!b)return;var g=planG(),L=M.cur,W=L.xi.concat(L.bn).filter(function(i){return warnM(PL[i]);}).sort(function(a,c){return PL[c].z[0]-PL[a].z[0];}),r=[],mv=curMv(),no=dec('byte')<0,q=PL[L.cap].q;
 W.slice(0,3).forEach(function(i){r.push(['w','!',PL[i].n+(L.xi.indexOf(i)>=0?'':' (bänk)'),PL[i].nw||Math.round(PL[i].z[0]*100)+'% risk att inte spela','data-go="'+i+'"',Math.round(PL[i].z[0]*100)+'%']);});
 if(W.length>3)r.push(['w','!',(W.length-3)+' till att hålla koll på','Se Deadlinekollen','data-koll="1"','']);
 r.push(['b','⇄',mv.length?mv.map(function(m){return nm(m[0])+' → '+nm(m[1]);}).join(', '):'Spara bytet',no?(mv.length?'Ditt val i stället för förslaget':'Du har avvisat förslaget'):dec('byte')>0?'Godkänt. Gör bytet hos FPL':mv.length?'Coachens förslag, på 5 omgångar':'Inget byte ger tillräckligt just nu','data-href="#byten"',mv.length&&g.ch!=='freehit'?sgT(gain5(mv)):'']);
 r.push(['c','C',nm(L.cap)+' kapten','Vice '+nm(L.vice)+(q?' · '+q[0]+'–'+q[2]+' p i 8 av 10 fall':''),'data-ask="Vem ska vara kapten?"',f1(PL[L.cap].x[0])]);
 var ex=P.as.chips.filter(function(c){return c.till<=G[NG-1];})[0];
 if(g.ch)r.push(['k','★','Spela '+chipN(g.ch),'Den här omgången','data-href="#a-chips"','']);else if(ex)r.push(['k','★',ex.n+' går ut','Senast GW'+ex.till,'data-href="#a-chips"','']);
 b.innerHTML='<h2>Viktigast nu</h2><div class="card prio">'+r.map(function(x){return '<button type="button" class="pr '+x[0]+'" '+x[4]+'><i aria-hidden="true">'+x[1]+'</i><span><b>'+h(x[2])+'</b><small>'+h(x[3])+'</small></span><em>'+x[5]+'</em></button>';}).join('')+'</div>';}
function sgT(v,n){return (v<-.049?'−':'+')+Math.abs(v).toFixed(n==null?1:n);}
d.addEventListener('click',function(e){var b=e.target.closest&&e.target.closest('#prio button');if(!b)return;var i=b.getAttribute('data-go'),a=b.getAttribute('data-ask'),x=b.getAttribute('data-href');
 if(i)openS(+i);else if(x)location.hash=x;else if(a){ask0(a);}else openC('koll',kollH());});
function nm(i){return PL[i]?PL[i].n:'?';}
function chipN(c){var a=P.as.chips.filter(function(x){return x.c===c;})[0];return a?a.n:c;}
function mvTxt(g){return g.mv.map(function(m){return nm(m[0])+' ut, '+nm(m[1])+' in';}).join(', ');}
/* Transfers: godkänn eller avvisa, vinst per omgång och byt nu mot spara */
var N5=Math.min(5,NG);
function gains(mv){var a=teamRow(P.sq),b=teamRow(squadWith(mv));return b.map(function(v,k){return v-a[k];});}
/* Lagets extra xP på fem omgångar om inget mer ändras, före minuspoäng. Samma tal överallt i appen. */
function gain5(mv){return mv.length?sum(gains(mv).slice(0,N5)):0;}
function agree(mv){var ok=0,n=0;(P.axn||[]).forEach(function(_,m){var s=0,c=0;mv.forEach(function(x){for(var k=0;k<N5;k++){var a=PL[x[1]].ax&&PL[x[1]].ax[m][k],b=PL[x[0]].ax&&PL[x[0]].ax[m][k];if(a!=null&&b!=null){s+=a-b;c++;}}});if(c){n++;if(s>0)ok++;}});return [ok,n];}
function sakB(mv){var a=agree(mv),g=gain5(mv);return [a[1]&&a[0]===a[1]&&g>=2?3:a[1]&&a[0]*2<=a[1]||g<.5?1:2,a];}
var SN=['','Låg','Medel','Hög'];
function dots(n){return '<span class="sk sk'+n+'" aria-hidden="true"><i></i><i></i><i></i></span>';}
function plus5(x){return sum(x.pts.slice(0,N5));}
function bankAf(mv){return mv.reduce(function(b,m){return b+(PL[m[0]].s!=null?PL[m[0]].s:PL[m[0]].c)-PL[m[1]].c;},P.bank);}
function trend(p){return p.pr?'<b class="'+(p.pr>0?'up':'down')+'">'+(p.pr>0?'↑ stiger troligen':'↓ sjunker troligen')+'</b>':'';}
function stratBody(x,main){var mv=x.mv,g=gains(mv).slice(0,N5),mx=Math.max.apply(null,g.map(Math.abs).concat([.5])),sk=sakB(mv);
 if(!mv.length)return '<ul class="yl2"><li>'+(P.ft<P.maxft?'Du får ett fritt byte till nästa omgång':'Du har redan flest möjliga fria byten, så det nya går förlorat')+'</li>'+(x.sen.length?'<li>Bästa bytet därefter: '+x.sen[0][1].map(function(m){return h(nm(m[0])+' → '+nm(m[1]));}).join(', ')+' i GW'+x.sen[0][0]+'</li>':'')+'<li>Du hinner se skador och presskonferenser innan du bestämmer dig</li></ul>';
 return mv.map(function(m,k){var o=PL[m[0]],n=PL[m[1]];return '<div class="mvx">'+[[o,'UT','o'],[n,'IN','i']].map(function(y){var p=y[0];return '<button type="button" class="mv '+y[2]+'" data-id="'+p.i+'"><i>'+y[1]+'</i><span><b>'+h(p.n)+'</b><small>'+h(tsh(p.i))+' · '+mny(y[2]==='o'&&p.s!=null?p.s:p.c)+' '+trend(p)+'</small></span><em>'+f1(sum(p.x.slice(0,N5)))+'<small>xP</small></em></button>';}).join('')+
   '<table class="tbl cmp2"><tr><th></th><th class="r">'+h(o.n)+'</th><th class="r">'+h(n.n)+'</th></tr><tr><td>Minuter</td><td class="r">'+o.m[0]+'</td><td class="r"><b>'+n.m[0]+'</b></td></tr><tr><td>Startchans</td><td class="r">'+pctn(o.ps)+'</td><td class="r"><b>'+pctn(n.ps)+'</b></td></tr><tr><td>Risk att inte spela</td><td class="r">'+pctn(o.z[0])+'</td><td class="r"><b>'+pctn(n.z[0])+'</b></td></tr></table>'+
   (x.why[k]&&x.why[k].length?'<div class="s" style="margin-top:10px"><b>Därför</b></div><ul class="yl2">'+x.why[k].map(function(t){return '<li>'+h(t)+'</li>';}).join('')+'</ul>':'')+'</div>';}).join('')+
  '<div class="s" style="margin-top:10px"><b>Skillnad för laget per omgång</b></div><div class="db">'+g.map(function(v,k){return '<div'+(v<0?' class="m"':'')+'><b>'+sgT(v)+'</b><i style="--h:'+Math.round(100*Math.abs(v)/mx)+'%"></i>GW'+G[k]+'</div>';}).join('')+'</div>'+
  '<div class="fact f3"><div><b>'+mny(bankAf(mv))+'m</b>bank efter</div><div><b class="'+(x.hits?'neg':'')+'">'+(x.hits?'−'+x.hits*P.hit:'0')+'</b>minuspoäng</div><div><b>'+dots(sk[0])+SN[sk[0]]+'</b>säkerhet'+(sk[1][1]?', '+sk[1][0]+' av '+sk[1][1]+' modeller':'')+'</div></div>'+(x.nar?'<div class="note">'+h(x.nar[1])+'.</div>':'');}
function mvN(mv){return mv.length?mv.map(function(m){return nm(m[0])+' → '+nm(m[1]);}).join(', '):'Spara bytet';}
function renderD(){var b=d.getElementById('dec');if(!b||!P||!M)return;var g=planG(),S0=strat(),v=dec('byte'),cur=JSON.stringify(curMv());if(!g)return;
 var m=S0[0]||{typ:'huvud',mv:g.mv,hits:g.hits,why:((P.as.byt[RISK]||[]).map(function(x){return x[2].slice(1);})),pts:[],sen:[]},big=g.ch==='wildcard'||g.ch==='freehit',top=S0.length?Math.max.apply(null,S0.map(plus5)):0;
 var open={};[].forEach.call(b.querySelectorAll('details[data-ix]'),function(e){if(e.open)open[e.getAttribute('data-ix')]=1;});
 b.innerHTML='<div class="card huv"><div class="hl"><span class="tag2">Coachens förslag</span><span class="s mut">GW'+G[0]+' · '+h((P.plans[RISK]||{}).lbl||'')+'</span></div><h2>'+h((g.ch?'Spela '+chipN(g.ch)+(g.mv.length&&!big?': ':''):'')+(big?'':g.mv.length||!g.ch?mvN(g.mv):''))+'</h2>'+
  (g.mv.length&&!big?'<div class="hx"><b>'+sgT(gain5(g.mv)-m.hits*P.hit)+' xP</b><span>för laget på '+N5+' omgångar'+(m.hits?', efter minuspoäng':'')+'</span></div>':'')+
  (big?'<div class="s">'+g.mv.length+' byten. Vinst: '+sgT(g.g)+' xP.</div>'+g.mv.map(function(x){return '<div class="kv2"><div><b>'+h(nm(x[0])+' → '+nm(x[1]))+'</b></div><em>'+mny(PL[x[1]].c)+'</em></div>';}).join(''):stratBody(m,1))+
  '<div class="btn2"><button type="button" class="act'+(v>0?' on':' g')+'" data-dec="1" aria-pressed="'+(v>0)+'">'+(v>0?'Godkänt ✓':'Godkänn')+'</button><button type="button" class="act'+(v<0?' on':'')+'" data-dec="-1" aria-pressed="'+(v<0)+'">'+(v<0?'Avvisat · ångra':'Avvisa')+'</button></div>'+
  '<div class="note">Bara ett förslag. Du gör själv bytet på FPL:s egen sida, och valet här sparas i den här webbläsaren.</div></div>'+
  (S0.length>1?'<h2>Två andra vägar</h2>'+S0.slice(1).map(function(x,k){var on=v<0&&cur===JSON.stringify(x.mv),df=plus5(x)-plus5(m);
   return '<details class="alt'+(on?' on':'')+'" data-ix="'+k+'"'+(open[k]?' open':'')+'><summary><span><b>'+h(mvN(x.mv))+'</b><small>'+(on?'<b class="pos">Ditt val</b> · ':'')+(x.mv.length?sgT(gain5(x.mv)-x.hits*P.hit)+' xP för laget':'behåll laget som det är')+'</small></span><em class="'+(df<-.05?'neg':df>.05?'pos':'mut')+'">'+(Math.abs(df)<.05?'lika':sgT(df))+'</em></summary><div class="in">'+stratBody(x)+
    '<div class="btn2 one"><button type="button" class="act'+(on?' on':'')+'" data-alt="'+(k+1)+'">'+(on?'Valt · ångra':x.mv.length?'Välj det här i stället':'Spara i stället')+'</button></div></div></details>';}).join('')+
   '<div class="card"><div class="s"><b>Hela planen, GW'+G[0]+'–'+G[N5-1]+'</b> <span class="mut">med bästa byten efteråt</span></div>'+S0.map(function(x,k){var y=plus5(x);return '<div class="cb-r w'+(k?'':' on')+'"><span>'+(k?h(mvN(x.mv)):'Förslaget')+'</span><b>'+f1(y)+' xP</b></div>';}).join('')+'<div class="note">Talet till höger på varje alternativ är skillnaden mot förslaget här. Allt räknas med samma snabbsökning, efter minuspoäng. Prognoser: små skillnader betyder i praktiken lika bra.</div></div>':'');}
d.addEventListener('click',function(e){var b=e.target.closest&&e.target.closest('[data-dec],[data-alt]');if(!b||!M)return;
 if(b.hasAttribute('data-alt')){var x=strat()[+b.getAttribute('data-alt')];if(dec('byte')<0&&JSON.stringify(curMv())===JSON.stringify(x.mv)){setDec('byte',0);redrawAll();}else pickMv(x.mv);return;}
 var v=+b.getAttribute('data-dec');if(dec('byte')===v){setDec('byte',0);redrawAll();}else if(v>0)pickMv(planG().mv);else pickMv([]);});

var LINES='<svg aria-hidden="true" viewBox="0 0 374 420" preserveAspectRatio="none"><g fill="none" stroke="#fff" stroke-opacity=".13" stroke-width="1.5"><path d="M92 0V62H282V0M142 0V24H232V0M152 62a40 30 0 0 0 70 0M0 419H374M127 420a60 52 0 0 1 120 0"/></g></svg>';
/* panelen för en spelare: kapten, byt med bänken, bänkordning, detaljer */
var sheet=d.getElementById('sheet'),sFocus=null;
function swapM(i,o){var L=M.cur,inn=L.xi.indexOf(i)>=0?o:i,ut=inn===i?o:i,xi=L.xi.map(function(x){return x===ut?inn:x;});if(!validM(xi))return null;
 var cap=L.cap,vice=L.vice,best=function(not){return xi.filter(function(x){return x!==not;}).sort(function(a,b){return PL[b].x[0]-PL[a].x[0];})[0];};
 if(cap===ut){cap=vice;vice=best(cap);}else if(vice===ut)vice=best(cap);
 return {xi:xi,bn:L.bn.map(function(x){return x===inn?ut:x;}),cap:cap,vice:vice};}
function bestForm(a,b,c){var L=M.cur,by={1:[],2:[],3:[],4:[]};L.xi.concat(L.bn).forEach(function(i){by[PL[i].p].push(i);});if(by[2].length<a||by[3].length<b||by[4].length<c)return null;
 for(var q=1;q<=4;q++)by[q].sort(function(x,y){return PL[y].x[0]-PL[x].x[0];});
 var xi=by[1].slice(0,1).concat(by[2].slice(0,a),by[3].slice(0,b),by[4].slice(0,c)),o=xi.slice().sort(function(x,y){return PL[y].x[0]-PL[x].x[0];});
 var cap=xi.indexOf(L.cap)>=0?L.cap:o[0],vice=xi.indexOf(L.vice)>=0&&L.vice!==cap?L.vice:o.filter(function(i){return i!==cap;})[0];
 return {xi:xi,bn:by[1].slice(1).concat(by[2].slice(a).concat(by[3].slice(b),by[4].slice(c)).sort(function(x,y){return PL[y].x[0]-PL[x].x[0];})),cap:cap,vice:vice};}
function openF(){M.view='';var now=scoreM(M.cur,M.rec.ch),L=[];[3,4,5].forEach(function(a){[2,3,4,5].forEach(function(b){var c=10-a-b;if(c<1||c>3)return;var n=bestForm(a,b,c);if(n)L.push([a+'-'+b+'-'+c,n,scoreM(n,M.rec.ch)-now]);});});L.sort(function(x,y){return y[2]-x[2];});M.forms=L;sFocus=null;
 sheet.innerHTML='<div class="sh-in" role="dialog" aria-modal="true" aria-labelledby="sht"><div class="sh-h"><div><h2 id="sht">Formation</h2><div class="s mut">Bästa elvan i varje uppställning, mot laget du har nu</div></div><button type="button" class="sh-x" data-s="x" aria-label="Stäng">×</button></div><div style="margin-top:12px">'+
  L.map(function(x,k){var on=x[0]===formM(M.cur);return '<button type="button" class="sw'+(on?' on':'')+'" data-f="'+k+'"><span>'+x[0]+(on?' · nu':'')+(x[0]===formM(M.rec)?' · förslaget':'')+'</span><b>'+sg(x[2])+' xP</b></button>';}).join('')+'</div></div>';
 sheet.hidden=false;root.classList.add('modal');sheet.querySelector('.sh-x').focus();}
function openS(i){var p=PL[i],L=M.cur,ch=M.rec.ch,now=scoreM(L,ch),inXi=L.xi.indexOf(i)>=0;sFocus=i;
 var sw=(inXi?L.bn:L.xi).map(function(o){var n=swapM(i,o);return n&&{o:o,d:scoreM(n,ch)-now};}).filter(Boolean).sort(function(a,b){return b.d-a.d;}).slice(0,5);
 var cd=function(c,v){return sg(scoreM({xi:L.xi,bn:L.bn,cap:c,vice:v},ch)-now);},k=L.bn.indexOf(i),up=!inXi&&p.p!==1&&k>0&&PL[L.bn[k-1]].p!==1;
 sheet.innerHTML='<div class="sh-in" role="dialog" aria-modal="true" aria-labelledby="sht"><div class="sh-h"><div><h2 id="sht">'+h(p.n)+stag(p)+'</h2><div class="s mut">'+h(P.tname[p.t])+' · '+POSN[p.p]+' · '+mny(p.c)+' · '+oppM(p,0)+'</div></div><button type="button" class="sh-x" data-s="x" aria-label="Stäng">×</button></div>'+
  (p.nw?'<div class="warn">'+h(p.nw)+'</div>':'')+
  '<div class="fact"><div><b>'+f1(p.x[0])+'</b>xP</div><div><b>'+p.m[0]+'</b>minuter</div><div><b>'+Math.round(p.ps*100)+'%</b>startchans</div><div><b>'+(p.q?p.q[0]+'–'+p.q[2]:'–')+'</b>8 av 10 utfall</div></div>'+
  (inXi?'<div class="acts"><button type="button" class="act c" data-s="c"'+(i===L.cap?' disabled':'')+'>'+(i===L.cap?'Är kapten':'Kapten '+cd(i,i===L.vice?L.cap:L.vice).replace(/<[^>]+>/g,''))+'</button><button type="button" class="act" data-s="v"'+(i===L.vice?' disabled':'')+'>'+(i===L.vice?'Är vicekapten':'Vicekapten')+'</button></div>':'')+
  (up?'<button type="button" class="sw" data-s="up"><span>Flytta fram på bänken</span><span>↑</span></button>':'')+
  '<div class="s mut">'+(sw.length?(inXi?'Byt mot någon på bänken':'Sätt in i elvan i stället för'):'Inget byte ger en tillåten uppställning.')+'</div>'+
  sw.map(function(w){return '<button type="button" class="sw" data-sw="'+w.o+'"><span>'+h(PL[w.o].n)+'</span><b>'+sg(w.d)+' xP</b></button>';}).join('')+
  '<button type="button" class="act l" data-s="p">Öppna spelarprofilen</button></div>';
 sheet.hidden=false;root.classList.add('modal');sheet.querySelector('.sh-x').focus();}
function closeS(){if(!sheet||sheet.hidden)return;sheet.hidden=true;sheet.innerHTML='';root.classList.remove('modal');
 var b=d.querySelector('#ml [data-m="'+sFocus+'"]');if(b)b.focus({preventScroll:true});}
if(sheet)sheet.addEventListener('click',function(e){if(e.target===sheet){closeS();return;}var b=e.target.closest('button');if(!b)return;
 var a=b.getAttribute('data-s'),L=M.cur,i=sFocus,n={xi:L.xi,bn:L.bn,cap:L.cap,vice:L.vice};e.stopPropagation();
 if(b.hasAttribute('data-f')){setM(M.forms[+b.getAttribute('data-f')][1]);return;}
 if(b.hasAttribute('data-sw')){setM(swapM(i,+b.getAttribute('data-sw')));return;}
 if(a==='x')closeS();
 else if(a==='p'){closeS();openP(i);}
 else if(a==='c'){if(L.vice===i)n.vice=L.cap;n.cap=i;setM(n);}
 else if(a==='v'){if(L.cap===i)n.cap=L.vice;n.vice=i;setM(n);}
 else if(a==='up'){var k=L.bn.indexOf(i);n.bn=L.bn.slice();n.bn[k]=n.bn[k-1];n.bn[k-1]=i;setM(n);}});

/* ------------------------------------------------------------------ Deadlinekollen */
var cs=d.getElementById('cs'),csK=null,csF=null,KP=[['elva','Startelva'],['kap','Kapten och vice'],['byte','Byte'],['chip','Chip'],['bank','Bänkordning']];
function openC(k,html){csK=k;csF=d.activeElement;cs.innerHTML='<div class="sh-in'+(k==='koll'?'':' chat')+'" role="dialog" aria-modal="true" aria-label="'+(k==='koll'?'Deadlinekoll':'Coachen')+'">'+html+'</div>';cs.hidden=false;root.classList.add('modal');cs.querySelector('.sh-x').focus();}
function closeC(){if(!cs||cs.hidden)return;cs.hidden=true;cs.innerHTML='';root.classList.remove('modal');if(csF&&csF.isConnected)csF.focus({preventScroll:true});}
function nOk(){return KP.filter(function(x){return dec(x[0])!==0;}).length;}
function updK(){var b=d.getElementById('dlk'),n=nOk();if(b){b.textContent='Deadlinekoll '+n+'/'+KP.length;b.classList.toggle('ok',n===KP.length);}}
function kollH(){var g=planG(),L=M.cur,all=L.xi.concat(L.bn),bad=all.filter(function(i){return warnM(PL[i]);}),alla=nOk()===KP.length;
 var no=dec('byte')<0,form=formM(L),mv=curMv();
 var tx={elva:form+' · '+f1(ptsM())+' xP'+(changedM()?' · din version':''),kap:nm(L.cap)+', vice '+nm(L.vice),byte:no?(mv.length?'Ditt val: '+mvN(mv):'Avvisat, du sparar bytet'):g.mv.length?mvTxt(g)+(g.hits?' (−'+g.hits*P.hit+' poäng)':''):'Spara bytet',
  chip:g.ch?'Spela '+chipN(g.ch):'Spela inget chip',bank:L.bn.map(nm).join(', ')};
 var st=P.as.tid?(Date.now()-Date.parse(P.as.tid))/36e5:0;
 return '<div class="sh-h"><div><h2>'+(alla?'Allt klart':'Inför omgång '+G[0])+'</h2><div class="s mut">'+(alla?'Gör ändringarna på FPL:s egen sida före deadline.':'Gå igenom punkterna och godkänn dem.')+'</div></div><button type="button" class="sh-x" data-c="x" aria-label="Stäng">×</button></div>'+
  KP.map(function(x){var v=dec(x[0]);return '<div class="kr"><div><b>'+x[1]+'</b><span>'+h(tx[x[0]])+'</span></div><button type="button" data-k="'+x[0]+'" aria-pressed="'+(v>0)+'">'+(v>0?'Godkänt ✓':v<0?(mv.length?'Eget val':'Avvisat'):'Godkänn')+'</button></div>';}).join('')+
  '<div class="kr'+(bad.length?' w':'')+'"><div><b>Skador och speltid</b>'+(bad.length?bad.map(function(i){return '<span>'+h(nm(i))+': '+(PL[i].nw?h(PL[i].nw):Math.round(PL[i].z[0]*100)+'% risk att inte spela')+'</span>';}).join(''):'<span>Inga varningar för laget</span>')+'</div></div>'+
  '<div class="kr"><div><b>Bank och fria byten</b><span>'+mny(no?bankAf(mv):g.bk!=null?g.bk:P.bank)+'m efter bytet · '+P.ft+' fria byten före</span></div></div>'+
  '<div class="kr'+(st>12||P.as.fel.length?' w':'')+'"><div><b>Data</b><span>Hämtad '+(P.as.tid?rel(Date.now()-Date.parse(P.as.tid)):'–')+(st>12?' · uppdatera före deadline':'')+'</span>'+P.as.fel.map(function(x){return '<span>'+h(x)+'</span>';}).join('')+'</div></div>'+
  '<div class="btn2"><button type="button" class="act'+(alla?'':' g')+'" data-c="alla">'+(alla?'Börja om':'Godkänn allt')+'</button>'+(P.as.upd?'<a class="act" style="display:flex;align-items:center;justify-content:center;text-decoration:none" href="'+h(P.as.upd)+'">Uppdatera data</a>':'<button type="button" class="act" data-c="x">Stäng</button>')+'</div><div class="note">Godkännanden sparas bara i den här webbläsaren. Ändras förslaget behöver du godkänna det igen.</div>';}
function redrawK(){var s=cs.querySelector('.sh-in'),y=s.scrollTop;s.innerHTML=kollH();s.scrollTop=y;}

/* ------------------------------------------------------------------ Coachen: svarar från sidans egna siffror, bara när du frågar */
var LOG=[];
function norm(s){return String(s).toLowerCase().replace(/ß/g,'ss').replace(/ø/g,'o').replace(/æ/g,'ae').normalize('NFD').replace(/[\u0300-\u036f]/g,'').replace(/[^a-z0-9]+/g,' ').trim();}
function pctn(v){return Math.round(v*100)+'%';}
function models(k,ids,top){var n=0,ok=0;(P.axn||[]).forEach(function(_,m){var best=null,bv=-1;ids.forEach(function(i){var x=PL[i].ax&&PL[i].ax[m]&&PL[i].ax[m][k];if(x!=null&&x>bv){bv=x;best=i;}});if(best!=null&&PL[top].ax&&PL[top].ax[m]&&PL[top].ax[m][k]!=null){n++;if(best===top||PL[top].ax[m][k]>=bv)ok++;}});return [ok,n];}
function sakH(d0,a){return d0>=.7&&a[0]===a[1]?3:d0<.2||a[0]*2<a[1]?1:2;}
/* Svar: q fråga, h råd, m [[tal, text, klass]], s säkerhet 1–3, st text, k risk, w varför[], a alternativ [[text, värde, id]], b knappar [[text, typ, värde]], f följdfrågor, c sammanhang */
function capA(c,q){var L=M.cur,o=L.xi.slice().sort(function(a,b){return PL[b].x[0]-PL[a].x[0];}),b=o.filter(function(i){return i!==c;}),d0=PL[c].x[0]-PL[b[0]].x[0],a=models(0,L.xi,c),p=PL[c],rek=c===M.rec.cap;
 return {q:q,h:(rek?'Kapten: ':'')+p.n+(rek?'':' som kapten?'),t:rek?'':d0<0?'Han går bra att välja, men '+PL[b[0]].n+' väntas ge mer.':'Han väntas ge mest i laget.',m:[[f1(p.x[0]),'xP, dubblas'],[sgT(d0),'xP mot '+PL[b[0]].n,d0<-.05?'neg':'']],s:sakH(d0,a),st:a[1]?a[0]+' av '+a[1]+' modeller har honom högst i laget':'',
  k:pctn(p.z[0])+' risk att han inte spelar'+(p.q?'. 8 av 10 utfall: '+p.q[0]+'–'+p.q[2]+' poäng':''),w:rek&&dec('byte')>=0&&P.as.kap[RISK]?P.as.kap[RISK]:[oppM(p,0)+' nästa omgång',p.g.toFixed(2)+' väntade mål och assist per 90 minuter'],
  a:b.slice(0,3).map(function(i){return [nm(i),f1(PL[i].x[0])+' xP',i];}),b:[['Öppna '+p.n,'p',c]].concat(L.cap===c?[]:[['Gör till kapten i din version','c',c]]),f:['Varför?','Vad är risken?','Vem är näst bäst?'],c:{t:'kap',ids:[c].concat(b.slice(0,2))}};}
function aKap(q){return capA(M.rec.cap,q);}
function aByt(q){var g=planG(),x=strat()[0],al=strat().slice(1);
 if(!g.mv.length)return {q:q,h:g.ch?'Spela '+chipN(g.ch):'Spara bytet',t:'Inget byte ger tillräckligt just nu. Med ett sparat byte har du fler val nästa omgång.',m:[],w:[],a:al.map(function(y){return [mvN(y.mv),sgT(gain5(y.mv)-y.hits*P.hit)+' xP',y.mv.length?y.mv[0][1]:null];}),b:[['Visa i Transfers','h','#byten']],f:['När ska jag spela mina chips?','Vem ska vara kapten?'],c:{t:'byte',ids:al[0]&&al[0].mv.length?[al[0].mv[0][1]]:[]}};
 var big=squadChip(g),sk=sakB(g.mv),inn=g.mv.map(function(m){return m[1];}),B=P.as.byt[RISK]||[],hits=g.hits*P.hit;
 return {q:q,h:(g.ch?chipN(g.ch)+': ':'')+(big?g.mv.length+' byten':mvTxt(g)),t:'',m:[[sgT(big?g.g:gain5(g.mv)-hits),big?'xP':'xP på '+N5+' omgångar'],[hits?'−'+hits:'0','minuspoäng',hits?'neg':'']],s:sk[0],st:sk[1][1]?sk[1][0]+' av '+sk[1][1]+' modeller håller med':'',
  k:inn.slice(0,3).map(function(i){return nm(i)+': '+pctn(PL[i].z[0])+' risk att inte spela';}).join('. '),w:big?[]:[].concat.apply([],B.map(function(b){return b[2].slice(1);})),
  a:al.map(function(y){return [mvN(y.mv),sgT(plus5(y)-plus5(x))+' xP mot förslaget',y.mv.length?y.mv[0][1]:null];}),b:[['Visa i Transfers','h','#byten']].concat(inn.length===1?[['Öppna '+nm(inn[0]),'p',inn[0]]]:[]),f:['Varför?','Vad är risken?','Finns det alternativ?'],c:{t:'byte',ids:inn}};}
function aChip(q){var C=P.as.chips;if(!C.length)return {q:q,h:'Inga chips kvar',t:'Du har använt alla chips.',m:[],w:[],a:[],b:[],f:['Ska jag göra ett byte?'],c:{t:'chip',ids:[]}};var n=C.filter(function(c){return c.gw;}).sort(function(a,b){return a.gw-b.gw;})[0],df=n?n.v-n.sp:0;
 return {q:q,h:n?n.n+' i GW'+n.gw:'Spara alla chips',t:n?'':'Ingen omgång i planen ger mer än chipen väntas vara värda senare.',m:n?[[sgT(n.v),'xP i GW'+n.gw],n.sp?['~'+f1(n.sp),'xP om du väntar']:['–','går ut inom planen']]:[],s:n?(df>=4?3:df>=1.5||!n.sp?2:1):0,st:n?(n.sp&&df<1.5?'skillnaden mot att vänta är liten':'mot att vänta'):'',
  k:'Dubbel- och blankomgångar läggs in senare och kan ändra planen',w:[],a:C.map(function(c){return [c.n,c.gw?'GW'+c.gw+' ('+sgT(c.v)+')':'spara',null];}),b:[['Se chips omgång för omgång','h','#a-chips']],f:['Ska jag göra ett byte?','Hur klättrar jag i ligan?'],c:{t:'chip',ids:[]}};}
function aLiga(q){var l=P.as.lig,V=P.as.lv,N={A:'Balans',B:'Säker',C:'Chans'};if(!l)return {q:q,h:'Ingen liga vald',t:'Ligans tabell gick inte att hämta i den här körningen.',m:[],w:[],a:[],b:[],f:[],c:null};var t=l.tip;
 return {q:q,h:t?(t==='A'?'Håll dig till Balans':'Välj '+N[t]):'Plats '+l.plats+' i '+l.namn,t:t?(t==='A'?'Ingen annan risknivå ger säkert större chans att '+l.mal+'.':f1(l.diff)+' procentenheter större chans att '+l.mal+' än med Balans.'):'',
  m:[[l.plats+(l.av?' av '+l.av:''),'plats i '+l.namn]].concat(l.led?[[l.led+' p','till ledaren']]:[]),w:l.led?[f1(l.led/Math.max(l.kvar,1))+' poäng mer per omgång än ledaren behövs, '+l.kvar+' omgångar är kvar']:[],k:'Rivalernas byten och alla chips saknas i simuleringen. Jämför nivåerna, lita inte på exakta procent',
  a:['B','A','C'].filter(function(k){return V[k];}).map(function(k){return [N[k],f1(V[k].vinst)+'% vinst',null];}),b:[['Visa ligan','h','#a-liga']].concat(t&&t!==RISK?[['Byt till '+N[t],'r',t]]:[]),f:['Ska jag göra ett byte?','Vem ska vara kapten?'],c:{t:'liga',ids:[]}};}
function aSpel(q,i){var p=PL[i],mine=M.cur.xi.concat(M.cur.bn).indexOf(i)>=0||P.sq.indexOf(i)>=0,same=P.pl.filter(function(x){return x.p===p.p&&x.i!==i&&Math.abs(x.c-p.c)<=5&&P.sq.indexOf(x.i)<0;}).sort(function(a,b){return b.xh-a.xh;}).slice(0,3);
 var g=planG(),out=g.mv.some(function(m){return m[0]===i;}),inn=g.mv.some(function(m){return m[1]===i;}),se=null;
 if(!out&&!inn)(P.plans[RISK]||P.plans.A).gw.slice(1).forEach(function(x){if(se||x.ch==='freehit')return;x.mv.forEach(function(m){if(m[0]===i)se=[x.gw,'säljer'];else if(m[1]===i)se=[x.gw,'köper'];});});
 return {q:q,h:p.n+': '+(out?'sälj':inn?'köp':se?(se[1]==='säljer'?'behåll nu, sälj i GW':'köp i GW')+se[0]:mine?'behåll':same.length&&same[0].xh>p.xh+1?'det finns bättre':'ett bra alternativ'),t:out||inn?'Så säger planen för den här omgången.':se?'Planen '+se[1]+' honom i GW'+se[0]+', men det kan ändras.':'',
  m:[[f1(p.x[0]),'xP mot '+oppM(p,0)],[f1(sum(p.x.slice(0,N5))),'xP på '+N5+' omgångar'],[p.m[0]+'′','minuter väntas']],k:pctn(p.z[0])+' risk att inte spela'+(p.nw?'. '+p.nw:''),w:whyP(p).filter(function(x){return x[0]!=='?';}).map(function(x){return x[1];}).slice(0,3),
  a:same.map(function(x){return [x.n,f1(sum(x.x.slice(0,N5)))+' xP',x.i];}),b:[['Öppna '+p.n,'p',i]],f:['Varför?','Vad är risken?'].concat(same.length?['Jämför med '+same[0].n]:[]),c:{t:'spel',ids:[i].concat(same.map(function(x){return x.i;}))}};}
function aJmf(q,a,b){var A=PL[a],B=PL[b],s5=function(p){return sum(p.x.slice(0,N5));};if(s5(B)>s5(A)){var t=A;A=B;B=t;}var df=s5(A)-s5(B);
 return {q:q,h:A.n+' före '+B.n,t:df<1?'Skillnaden är liten, så båda går bra.':'',m:[[f1(s5(A)),A.n+', xP på '+N5+' omg.'],[f1(s5(B)),B.n+', xP på '+N5+' omg.']],s:df>=4?3:df>=1.5?2:1,st:'skillnad '+f1(df)+' xP',w:[],k:A.n+': '+pctn(A.z[0])+' risk att inte spela. '+B.n+': '+pctn(B.z[0]),
  a:[],b:[['Öppna '+A.n,'p',A.i],['Öppna '+B.n,'p',B.i]],f:['Vad är risken?'],c:{t:'spel',ids:[A.i,B.i]}};}
function aSkad(q){var L=M.cur,b=L.xi.concat(L.bn).filter(function(i){return warnM(PL[i]);});return {q:q,h:b.length?b.length+' att hålla koll på':'Inga varningar',t:b.length?'':'Alla 15 är spelklara enligt FPL och väntas få speltid.',m:[],w:b.filter(function(i){return PL[i].nw;}).map(function(i){return nm(i)+': '+PL[i].nw;}),a:b.map(function(i){return [nm(i),pctn(PL[i].z[0])+' risk',i];}),al:'Spelare',b:[],f:['Hur är elvan?','Ska jag göra ett byte?'],c:{t:'skad',ids:b}};}
function aLag(q){var L=M.cur,x=L.xi.slice().sort(function(a,b){return PL[a].x[0]-PL[b].x[0];}),b=L.bn.filter(function(i){return PL[i].p!==1;}).sort(function(a,c){return PL[c].x[0]-PL[a].x[0];});
 return {q:q,h:'Elvan ger '+f1(ptsM())+' xP',t:changedM()?'Det gäller din version.':'',m:[[formM(L),'formation'],[pctn(riskM(L)),'risk att någon uteblir']],w:['Elvan är de som ger flest väntade poäng och går att ställa upp ihop','Bänken ligger i den ordning som ger mest om någon uteblir'],a:[[nm(x[0]),'svagast, '+f1(PL[x[0]].x[0])+' xP',x[0]]].concat(b.length?[[nm(b[0]),'närmast in, '+f1(PL[b[0]].x[0])+' xP',b[0]]]:[]),al:'Spelare',b:[['Visa laget','h','#lag']],f:['Vem ska vara kapten?','Är någon skadad?'],c:{t:'lag',ids:[x[0]]}};}
/* följdfrågor om det senaste svaret */
function follow(q,n,f){var c=LOG[0]&&LOG[0].c;if(!c)return null;
 if(f.length===1&&c.ids.length&&f[0]!==c.ids[0]&&/jamfor|\bmot\b|\beller\b|istallet|i stallet|battre/.test(n))return aJmf(q,c.ids[0],f[0]);
 if(f.length===1&&c.t==='kap'&&M.cur.xi.indexOf(f[0])>=0&&!/byt|salj|kop/.test(n))return capA(f[0],q);
 if(f.length)return null;
 var i=c.ids[0],p=PL[i];
 if(/varfor|motiver|forklara/.test(n)&&p&&(c.t==='kap'||c.t==='byte'||c.t==='spel')){var w=whyP(p);return {q:q,h:'Därför '+p.n,t:'',m:[[f1(p.x[0]),'xP nästa omgång'],[placP(p)[0]+' av '+placP(p)[1],'plats bland '+PGR[p.p]]],w:w.map(function(x){return x[1];}),a:[],b:[['Öppna '+p.n,'p',i]],f:['Vad är risken?','Finns det alternativ?'],c:c};}
 if(/\brisk/.test(n)&&p&&c.t!=='liga'&&c.t!=='chip'){var q9=p.q,sp=sprP(p);return {q:q,h:'Risken med '+p.n,t:'',m:[[pctn(p.z[0]),'risk att inte spela',p.z[0]>=.25?'neg':'']].concat(q9?[[q9[0]+'–'+q9[2]+' p','8 av 10 utfall']]:[]),w:(p.nw?[p.nw]:[]).concat(sp?['Modellerna ger '+f1(sp[0])+' till '+f1(sp[1])+' xP nästa omgång'+(sp[1]-sp[0]>=1.5?', så prognosen är osäker':'')]:[]).concat(p.m[0]<70?['Väntas bara spela '+p.m[0]+' minuter']:[]),a:[],b:[['Öppna '+p.n,'p',i]],f:['Varför?','Finns det alternativ?'],c:c};}
 if(/alternativ|annars|nast bast|\bandra\b|nagon annan/.test(n)){if(c.t==='kap'&&c.ids[1])return capA(c.ids[1],q);if(c.t==='spel'&&c.ids[1])return aSpel(q,c.ids[1]);
  if(c.t==='byte'){var S1=strat().slice(1);if(S1.length)return {q:q,h:mvN(S1[0].mv),t:'Det är nästa väg efter förslaget.',m:S1.map(function(y){return [sgT(plus5(y)-plus5(strat()[0])),mvN(y.mv)+', xP mot förslaget'];}),w:S1[0].mv.length?(S1[0].why[0]||[]):[],a:P.as.alt.slice(0,3).map(function(x){return [nm(x[1])+' → '+nm(x[2]),sgT(gain5([[x[1],x[2]]]))+' xP',x[2]];}),b:[['Visa i Transfers','h','#byten']],f:['Vem ska vara kapten?'],c:{t:'byte',ids:S1[0].mv.length?[S1[0].mv[0][1]]:c.ids}};}}
 return null;}
var ORD=' en ett den det de vem vad vilka vilken hur nar var ar om ska jag mitt min mina mot med for till fran i pa av och eller bor kan man sin son sen nu inte byte byta lag laget kapten chip chips liga ligan bank poang ';
function find(q){var n=' '+norm(q).split(' ').filter(function(w){return ORD.indexOf(' '+w+' ')<0;}).join(' ')+' ',res=[];P.pl.slice().sort(function(a,b){return b.o-a.o;}).forEach(function(p){var f=norm(p.n),l=f.split(' ').pop();if(n.indexOf(' '+f+' ')>=0||(l.length>3&&n.indexOf(' '+l+' ')>=0)){if(!res.some(function(i){var g=norm(PL[i].n);return g===f||g.split(' ').pop()===l;}))res.push(p.i);}});return res;}
function answer(q){var n=norm(q),f=find(q),fo=follow(q,n,f);if(fo)return fo;
 if(f.length>1)return aJmf(q,f[0],f[1]);if(f.length)return aSpel(q,f[0]);
 if(/kapten|captain|armbind|vice/.test(n))return aKap(q);
 if(/chip|wildcard|free ?hit|bench ?boost|triple/.test(n))return aChip(q);
 if(/liga|klattr|vinn|ledar|risk|placering|chans/.test(n))return aLiga(q);
 if(/skad|avstang|frisk|osaker/.test(n))return aSkad(q);
 if(/byt|kop|salj|transfer|spara/.test(n))return aByt(q);
 if(/elva|start|bank|uppstall|formation|\blag/.test(n))return aLag(q);
 return {q:q,h:'Det kan jag inte svara på',t:'Jag svarar bara utifrån sidans egna siffror. Fråga om kapten, byten, chips, ligan, skador eller elvan, eller skriv ett eller två spelarnamn. För andra frågor kan du kopiera frågan till Claude.',m:[],w:[],a:[],b:[],f:['Vem ska vara kapten?','Ska jag göra ett byte?'],c:null};}
var QS=[['Kapten','Vem ska vara kapten?'],['Byte','Ska jag göra ett byte?'],['Chips','När ska jag spela mina chips?'],['Klättra i ligan','Hur klättrar jag i ligan?'],['Skador','Är någon skadad?']];
function svH(a){return '<h3>'+h(a.h)+'</h3>'+(a.t?'<p>'+h(a.t)+'</p>':'')+(a.m.length?'<div class="mx">'+a.m.map(function(x){return '<div><b class="'+(x[2]||'')+'">'+h(x[0])+'</b>'+h(x[1])+'</div>';}).join('')+'</div>':'')+
 (a.s?'<div class="ln">'+dots(a.s)+'<span><b>'+SN[a.s]+' säkerhet</b>'+(a.st?' · '+h(a.st):'')+'</span></div>':'')+(a.k?'<div class="ln rk1"><i aria-hidden="true">!</i><span><b>Risk</b> · '+h(a.k)+'</span></div>':'')+
 (a.w.length?'<ul class="yl2">'+a.w.map(function(x){return '<li>'+h(x)+'</li>';}).join('')+'</ul>':'')+
 (a.a.length?'<div class="s mut" style="margin:10px 0 6px">'+(a.al||'Alternativ')+'</div><div class="als">'+a.a.map(function(x){var t='<b>'+h(x[0])+'</b><small>'+h(x[1])+'</small>';return x[2]!=null?'<button type="button" data-p="'+x[2]+'">'+t+'</button>':'<div>'+t+'</div>';}).join('')+'</div>':'')+
 (a.b.length?'<div class="bs">'+a.b.map(function(x){return '<button type="button" class="act" data-b="'+x[1]+'" data-v="'+h(x[2])+'">'+h(x[0])+'</button>';}).join('')+'</div>':'')+(a.done?'<div class="note"><b>'+h(a.done)+'</b></div>':'');}
function coachH(){var a=LOG[0];return '<div class="sh-h"><h2>Coachen</h2><button type="button" class="sh-x" data-c="x" aria-label="Stäng">×</button></div>'+
 '<div aria-live="polite">'+(a?'<div class="sv"><div class="q">'+h(a.q)+'</div>'+svH(a)+'</div>'+(a.f.length?'<div class="qs f">'+a.f.map(function(x){return '<button type="button" data-fq="'+h(x)+'">'+h(x)+'</button>';}).join('')+'</div>':''):'')+'</div>'+
 '<form class="ask"><input id="cq" class="inp" type="text" autocomplete="off" enterkeyhint="send" aria-label="Skriv en fråga" placeholder="Fråga, eller skriv ett spelarnamn"><button type="submit">Fråga</button></form>'+
 '<div class="qs">'+QS.map(function(x,k){return '<button type="button" data-q="'+k+'">'+x[0]+'</button>';}).join('')+'</div>'+
 LOG.slice(1).map(function(a){return '<details class="sv0"><summary><span><small>'+h(a.q)+'</small>'+h(a.h)+'</span></summary><div class="in">'+svH(a)+'</div></details>';}).join('')+
 '<button type="button" class="act l" data-c="kop">Kopiera frågan och mitt lag till Claude</button><div class="note" id="kopn">Coachen räknar på appens siffror och ger bara förslag. Inget ändras hos FPL och inget skickas härifrån.</div>';}
function ask0(q){if(!needM())return;LOG=[answer(q)].concat(LOG).slice(0,12);openC('coach',coachH());}
function ask(q){q=q.trim();if(!q)return;LOG.unshift(answer(q));LOG=LOG.slice(0,12);var s=cs.querySelector('.sh-in');s.innerHTML=coachH();s.scrollTop=0;}
function teamTxt(){var L=M.cur,g=planG(),row=function(i){var p=PL[i];return '- '+p.n+' ('+P.teams[p.t]+', '+POSN[p.p]+', '+mny(p.c)+'m): xP '+p.x.map(f1).join('/')+', nästa '+oppM(p,0)+', start '+pctn(p.ps)+(p.nw?', '+p.nw:'');};
 return 'Fråga om mitt FPL-lag: '+(LOG[0]?LOG[0].q:'Vad tycker du om laget och planen?')+'\n\nOmgång '+G[0]+'. xP per omgång GW'+G.join('/')+' (prognoser).\nStartelva:\n'+L.xi.map(row).join('\n')+'\nBänk i ordning:\n'+L.bn.map(row).join('\n')+'\nKapten '+nm(L.cap)+', vice '+nm(L.vice)+'.\nBank '+mny(P.bank)+'m, fria byten '+P.ft+'. Appens förslag: '+(g.mv.length?mvTxt(g):'spara bytet')+(dec('byte')<0?' (jag har valt: '+mvN(curMv())+')':'')+(g.ch?', chip '+chipN(g.ch):'')+'.\nChips kvar: '+(P.as.chips.map(function(c){return c.n+' (GW'+c.fr+'–'+c.till+')';}).join(', ')||'inga')+'.'+(P.as.lig?'\nLiga: plats '+P.as.lig.plats+(P.as.lig.led?', '+P.as.lig.led+' poäng till ledaren':'')+'.':'');}
function copyT(){var t=teamTxt(),n=d.getElementById('kopn'),ok=function(){n.textContent='Kopierat. Klistra in det i Claude.';},no=function(){var a=d.createElement('textarea');a.value=t;a.className='inp';a.style.height='160px';a.setAttribute('aria-label','Text att kopiera');n.textContent='Markera och kopiera texten:';n.appendChild(a);a.select();};
 if(navigator.clipboard&&navigator.clipboard.writeText)navigator.clipboard.writeText(t).then(ok,no);else no();}
if(cs){cs.addEventListener('click',function(e){if(e.target===cs){closeC();return;}var b=e.target.closest('button');if(!b)return;e.stopPropagation();var a=b.getAttribute('data-c');
  if(a==='x')closeC();else if(a==='kop')copyT();
  else if(b.hasAttribute('data-q'))ask(QS[+b.getAttribute('data-q')][1]);
  else if(b.hasAttribute('data-fq'))ask(b.getAttribute('data-fq'));
  else if(b.hasAttribute('data-p'))openP(+b.getAttribute('data-p'));
  else if(b.hasAttribute('data-b')){var ty=b.getAttribute('data-b'),v=b.getAttribute('data-v');
   if(ty==='p')openP(+v);else if(ty==='h'){closeC();if(location.hash===v)route();else location.hash=v;}
   else if(ty==='r'){setRisk(v,true);LOG[0].done='Risknivån är bytt här i appen.';LOG[0].b=[];cs.querySelector('.sh-in').innerHTML=coachH();}
   else if(ty==='c'){v=+v;var L=M.cur;setM({xi:L.xi,bn:L.bn,cap:v,vice:L.vice===v?L.cap:L.vice});LOG[0].done=nm(v)+' är kapten i din version här i appen. Hos FPL ändrar du själv.';LOG[0].b=[['Visa laget','h','#lag']];cs.querySelector('.sh-in').innerHTML=coachH();root.classList.add('modal');}}
  else if(a==='alla'){var al=nOk()===KP.length;KP.forEach(function(x){if(al)setDec(x[0],0);else if(!dec(x[0]))setDec(x[0],1);});redrawAll();redrawK();}
  else if(b.hasAttribute('data-k')){var k=b.getAttribute('data-k');setDec(k,dec(k)?0:1);redrawAll();redrawK();var x=cs.querySelector('[data-k="'+k+'"]');if(x)x.focus();}});
 cs.addEventListener('submit',function(e){e.preventDefault();ask(d.getElementById('cq').value);});}
function needM(){if(!M&&P){inited.lag=1;APP.lag();}return !!M;}
(function(){var a=d.getElementById('dlk'),b=d.getElementById('cob');if(a)a.addEventListener('click',function(){if(needM())openC('koll',kollH());});
 if(b)b.addEventListener('click',function(){if(!needM())return;if(!LOG.length)LOG=[aKap('Vem ska vara kapten?')];openC('coach',coachH());});})();

/* diagram: tryck eller håll över en omgång för att läsa av den */
function readF(e){var r=e.target.closest&&e.target.closest('.hit');if(!r)return;var f=r.closest('.fig');[].forEach.call(f.querySelectorAll('.hit.on'),function(x){x.classList.remove('on');});r.classList.add('on');f.querySelector('.rd').textContent=r.getAttribute('data-tip');}
d.addEventListener('click',readF);d.addEventListener('mouseover',readF);

/* ------------------------------------------------------------------ Transfers */
var T=null;
APP.byten=function(){var box=d.getElementById('tt');if(!box||!P)return;
 T={out:[],inn:{},pos:0,q:'',base:teamRow(P.sq)};
 T.model=modelMoves();
 box.addEventListener('click',onT);box.addEventListener('input',function(e){if(e.target.id==='ttq'){T.q=e.target.value;renderT(true);}});
 renderT();};
function newSquad(){var sq=P.sq.filter(function(i){return T.out.indexOf(i)<0;});T.out.forEach(function(o){if(T.inn[o])sq.push(T.inn[o]);});return sq;}
function openSlots(){return T.out.filter(function(o){return !T.inn[o];});}
function bankNow(){var b=P.bank;T.out.forEach(function(o){if(T.inn[o])b+=(PL[o].s!=null?PL[o].s:PL[o].c)-PL[T.inn[o]].c;});return b;}
function clubs(sq){var c={};sq.forEach(function(i){c[PL[i].t]=(c[PL[i].t]||0)+1;});return c;}
function applyMoves(mv){T.out=[];T.inn={};mv.forEach(function(m){if(P.sq.indexOf(m[0])>=0&&PL[m[1]]){T.out.push(m[0]);T.inn[m[0]]=m[1];}});}
function onT(e){var b=e.target.closest('button');if(!b)return;var a=b.getAttribute('data-a'),id=+b.getAttribute('data-v');
 if(a==='sell'){if(T.out.indexOf(id)<0)T.out.push(id);T.pos=PL[id].p;}
 else if(a==='undo'){T.out=T.out.filter(function(o){return o!==id;});delete T.inn[id];}
 else if(a==='buy'){var sl=openSlots().filter(function(o){return PL[o].p===PL[id].p;})[0];if(sl!=null)T.inn[sl]=id;}
 else if(a==='pos'){T.pos=id;}
 else if(a==='model'){applyMoves(T.model);}
 else if(a==='reset'){T.out=[];T.inn={};}
 else return;
 renderT();}
function renderT(listOnly){var box=d.getElementById('tt');if(!box)return;
 var open=openSlots(),sq=newSquad(),bank=bankNow(),n=T.out.length-open.length,hits=Math.max(0,n-P.ft),cl=clubs(sq);
 var over=Object.keys(cl).filter(function(t){return cl[t]>P.lim;});
 var posOpen=open.map(function(o){return PL[o].p;});if(posOpen.length&&posOpen.indexOf(T.pos)<0)T.pos=posOpen[0];
 var list=renderBuy(open,sq,bank,cl);
 if(listOnly){var L=d.getElementById('ttl');if(L)L.innerHTML=list;return;}
 var html='<div class="card tt-sum"><div class="big3"><div><b class="'+(bank<0?'neg':'')+'">'+mny(bank)+'</b><span>Bank efter</span></div>'+
  '<div><b>'+n+'</b><span>Byten ('+P.ft+' fria)</span></div><div><b class="'+(hits?'neg':'')+'">'+(hits?'−'+hits*P.hit:'0')+'</b><span>Minuspoäng</span></div></div>';
 if(bank<0)html+='<div class="warn">Pengarna räcker inte: '+mny(-bank)+' saknas.</div>';
 if(over.length)html+='<div class="warn">Max '+P.lim+' spelare per klubb: '+over.map(function(t){return h(P.teams[t]);}).join(', ')+'.</div>';
 if(open.length)html+='<div class="note">Välj ersättare för: '+open.map(function(o){return '<b>'+h(PL[o].n)+'</b> ('+POSN[PL[o].p]+')';}).join(', ')+'.</div>';
 else html+=effectTable(sq,hits);
 html+='<div class="btnrow"><button class="btn ghost" type="button" data-a="model">Modellens förslag</button><button class="btn ghost" type="button" data-a="reset">Återställ</button></div>'+
  '<div class="note">Modellens förslag GW'+G[0]+': '+(T.model.length?T.model.map(function(m){return h(PL[m[0]]?PL[m[0]].n:m[0])+' → '+h(PL[m[1]]?PL[m[1]].n:m[1]);}).join(', '):'spara bytet')+'.</div></div>';
 html+='<h3>Ditt lag <small>tryck Sälj</small></h3><div class="card list tt-sq">';
 [1,2,3,4].forEach(function(pos){P.sq.filter(function(i){return PL[i].p===pos;}).sort(function(a,b){return PL[b].xh-PL[a].xh;}).forEach(function(i){
  var p=PL[i],sold=T.out.indexOf(i)>=0,rep=T.inn[i];
  html+='<div class="it'+(sold?' sold':'')+'"><div><b class="pl" data-id="'+i+'">'+h(p.n)+'</b>'+stag(p)+'<span class="s mut" style="display:block">'+h(tsh(i))+' · '+POSN[pos]+' · säljs för '+mny(p.s!=null?p.s:p.c)+' · '+f1(p.xh)+' xP</span>'+
   (rep?'<span class="s pos" style="display:block">→ <b class="pl" data-id="'+rep+'">'+h(PL[rep].n)+'</b> '+mny(PL[rep].c)+' · '+f1(PL[rep].xh)+' xP</span>':'')+'</div>'+
   '<div class="r">'+(sold?'<button class="sbtn" type="button" data-a="undo" data-v="'+i+'">Ångra</button>':'<button class="sbtn" type="button" data-a="sell" data-v="'+i+'">Sälj</button>')+'</div></div>';});});
 html+='</div>';
 if(open.length){html+='<h3>Köp <small>sorterat på effekt för laget</small></h3><div class="seg2">'+
  [1,2,3,4].filter(function(p){return posOpen.indexOf(p)>=0;}).map(function(p){return '<button type="button" class="'+(p===T.pos?'on':'')+'" data-a="pos" data-v="'+p+'">'+POSN[p]+'</button>';}).join('')+'</div>'+
  '<label class="lbl2" for="ttq">Sök spelare</label><input id="ttq" class="inp" type="search" autocomplete="off" placeholder="Namn eller lag" value="'+h(T.q)+'">'+
  '<div id="ttl" class="card list">'+list+'</div>';}
 box.innerHTML=html;}
function effectTable(sq,hits){var after=teamRow(sq),mv=T.model,msq=P.sq.slice();
 mv.forEach(function(m){var k=msq.indexOf(m[0]);if(k>=0&&PL[m[1]])msq[k]=m[1];});
 var mrow=teamRow(msq),mh=Math.max(0,mv.length-P.ft)*P.hit,r='';
 for(var k=0;k<NG;k++){r+='<tr><td>GW'+G[k]+'</td><td class="r">'+f1(T.base[k])+'</td><td class="r"><b>'+f1(after[k])+'</b></td><td class="r">'+sg(after[k]-T.base[k])+'</td><td class="r">'+f1(mrow[k])+'</td></tr>';}
 var gain=sum(after)-sum(T.base)-hits*P.hit,mg=sum(mrow)-sum(T.base)-mh;
 r+='<tr class="tot"><td>Totalt</td><td class="r">'+f1(sum(T.base))+'</td><td class="r"><b>'+f1(sum(after))+'</b></td><td class="r">'+sg(sum(after)-sum(T.base))+'</td><td class="r">'+f1(sum(mrow))+'</td></tr>';
 var tb='<details class="why"><summary>Per omgång</summary><div class="tblw"><table class="tbl"><tr><th>Omg.</th><th class="r">Nu</th><th class="r">Ditt lag</th><th class="r">Skillnad</th><th class="r">Modellen</th></tr>'+r+'</table></div></details>';
 return '<div class="netto">Netto efter minuspoäng: '+sg(gain)+' xP · modellens första vecka: '+sg(mg)+' xP</div>'+
  '<div class="note">xP för bästa elvan varje omgång med kapten, vicekapten och automatiska byten (samma regler som planen). Gäller om laget behålls '+NG+' omgångar. Prognos, inte facit.</div>'+tb;}
function renderBuy(open,sq,bank,cl){if(!open.length)return '';
 var slot=open.filter(function(o){return PL[o].p===T.pos;})[0];if(slot==null)return '';
 var q=T.q.trim().toLowerCase(),have={};sq.forEach(function(i){have[i]=1;});
 var budget=bank+(PL[slot].s!=null?PL[slot].s:PL[slot].c);
 var c=P.pl.filter(function(p){return p.p===T.pos&&!have[p.i]&&p.i!==slot&&p.st!=='u'&&p.st!=='n'&&
  (!q||norm(p.n).indexOf(norm(q))>=0||P.teams[p.t].toLowerCase().indexOf(q)>=0||P.tname[p.t].toLowerCase().indexOf(q)>=0);});
 c.sort(function(a,b){return b.xh-a.xh;});c=c.slice(0,q?30:20);
 var base=sq.slice();open.forEach(function(o){base.push(o);});var b0=sum(teamRow(base));
 c.forEach(function(p){var s2=base.slice();s2[s2.indexOf(slot)]=p.i;p._ef=sum(teamRow(s2))-b0;});
 c.sort(function(a,b){return b._ef-a._ef;});
 var cl2=clubs(sq.filter(function(i){return i!==slot;}));
 return c.map(function(p){var ok=p.c<=budget,club=(cl2[p.t]||0)<P.lim;
  return '<div class="it'+(ok&&club?'':' dim')+'"><div><b class="pl" data-id="'+p.i+'">'+h(p.n)+'</b>'+stag(p)+'<span class="s mut" style="display:block">'+h(P.teams[p.t])+' · '+mny(p.c)+' · '+f1(p.xh)+' xP · ägd '+p.o+'%'+(ok?'':' · för dyr')+(club?'':' · klubben full')+'</span></div>'+
   '<div class="r"><b>'+sg(p._ef)+'</b><div class="s mut">effekt</div><button class="sbtn buy" type="button" data-a="buy" data-v="'+p.i+'"'+(ok&&club?'':' disabled')+'>Köp</button></div></div>';}).join('')||'<div class="mut s">Inga träffar.</div>';}

/* ------------------------------------------------------------------ Spelare */
var S={q:'',pos:0,team:0,price:0,own:100,sort:'xh',n:40,cmp:[],fo:0,xp:0,fx:9};
var SORTS={xh:['xP '+(G.length?'GW'+G[0]+'–'+G[G.length-1]:''),function(p){return p.xh;}],x0:['xP nästa omgång',function(p){return p.x[0];}],
 g:['xGI per 90',function(p){return p.g;}],vf:['xP per miljon',function(p){return p.xh/(p.c/10);}],mi:['Minuter',function(p){return p.mi;}],
 fo:['Form',function(p){return p.fo;}],fx:['Matcher (lättast först)',function(p){return -fxAvg(p.t);}],o:['Ägande',function(p){return p.o;}]};
APP.spelare=function(){var box=d.getElementById('sp');if(!box||!P)return;
 var mxp=0;P.pl.forEach(function(p){mxp=Math.max(mxp,p.c);});S.price=mxp;S.mxp=mxp;
 var teams=Object.keys(P.teams).sort(function(a,b){return P.tname[a]<P.tname[b]?-1:1;});
 box.innerHTML='<div class="card ctl">'+
  '<label class="lbl2" for="spq">Sök</label><input id="spq" class="inp" type="search" autocomplete="off" placeholder="Namn eller lag">'+
  '<div class="seg2" role="group" aria-label="Position">'+['Alla','MV','FÖR','MIT','ANF'].map(function(t,k){return '<button type="button" data-pos="'+k+'"'+(k===0?' class="on"':'')+'>'+t+'</button>';}).join('')+'</div>'+
  '<div class="ctl2"><div><label class="lbl2" for="spt">Lag</label><select id="spt" class="inp"><option value="0">Alla lag</option>'+teams.map(function(t){return '<option value="'+t+'">'+h(P.tname[t])+'</option>';}).join('')+'</select></div>'+
  '<div><label class="lbl2" for="sps">Sortera</label><select id="sps" class="inp">'+Object.keys(SORTS).map(function(k){return '<option value="'+k+'">'+h(SORTS[k][0])+'</option>';}).join('')+'</select></div>'+
  '<div><label class="lbl2" for="spo">Ägande</label><select id="spo" class="inp"><option value="100">Alla</option><option value="20">Under 20 %</option><option value="10">Under 10 %</option><option value="5">Under 5 %</option><option value="2">Under 2 %</option></select></div>'+
  '<div><label class="lbl2" for="spp">Maxpris <b id="sppv">'+mny(mxp)+'</b></label><input id="spp" class="rng" type="range" min="38" max="'+mxp+'" step="1" value="'+mxp+'"></div></div>'+
  '<details class="why"><summary>Fler filter</summary><div class="ctl2"><div><label class="lbl2" for="spf">Form</label><select id="spf" class="inp"><option value="0">Alla</option><option value="3">Minst 3</option><option value="5">Minst 5</option><option value="7">Minst 7</option></select></div>'+
  '<div><label class="lbl2" for="spx">xP per omgång</label><select id="spx" class="inp"><option value="0">Alla</option><option value="2">Minst 2</option><option value="3">Minst 3</option><option value="4">Minst 4</option></select></div>'+
  '<div><label class="lbl2" for="spg">Matcher</label><select id="spg" class="inp"><option value="9">Alla</option><option value="3">Medel eller lättare</option><option value="2.6">Bara lätta</option></select></div></div></details></div>'+
  '<div id="spc"></div><div id="spl" class="card list"></div><button id="spm" class="btn ghost wide" type="button">Visa fler</button>'+
  '<div class="note">Tryck på ett namn för detaljer. Tryck + för att jämföra 2–4 spelare. xP är prognoser.</div>';
 box.addEventListener('input',function(e){var t=e.target;
  if(t.id==='spq')S.q=t.value;else if(t.id==='spp'){S.price=+t.value;d.getElementById('sppv').textContent=mny(S.price);}
  else return;S.n=40;renderS();});
 box.addEventListener('change',function(e){var t=e.target;if(t.id==='spt')S.team=+t.value;else if(t.id==='sps')S.sort=t.value;else if(t.id==='spo')S.own=+t.value;else if(t.id==='spf')S.fo=+t.value;else if(t.id==='spx')S.xp=+t.value;else if(t.id==='spg')S.fx=+t.value;else return;S.n=40;renderS();});
 box.addEventListener('click',function(e){var b=e.target.closest('button');if(!b)return;
  if(b.hasAttribute('data-pos')){S.pos=+b.getAttribute('data-pos');[].forEach.call(box.querySelectorAll('[data-pos]'),function(x){x.classList.toggle('on',x===b);});S.n=40;renderS();}
  else if(b.id==='spm'){S.n+=40;renderS();}
  else if(b.hasAttribute('data-cmp')){var id=+b.getAttribute('data-cmp'),k=S.cmp.indexOf(id);if(k>=0)S.cmp.splice(k,1);else if(S.cmp.length<4)S.cmp.push(id);renderS();}
  else if(b.id==='spcx'){S.cmp=[];renderS();}});
 renderS();};
function renderS(){var q=S.q.trim().toLowerCase(),fn=SORTS[S.sort][1];
 var L=P.pl.filter(function(p){return (!S.pos||p.p===S.pos)&&(!S.team||p.t===S.team)&&p.c<=S.price&&p.o<S.own+0.0001&&p.fo>=S.fo&&p.xh>=S.xp*NG&&fxAvg(p.t)<=S.fx&&
  (!q||norm(p.n).indexOf(norm(q))>=0||P.tname[p.t].toLowerCase().indexOf(q)>=0||P.teams[p.t].toLowerCase()===q);});
 L.sort(function(a,b){return fn(b)-fn(a);});
 var lbl={xh:function(p){return f1(p.xh);},x0:function(p){return f1(p.x[0]);},g:function(p){return p.g.toFixed(2);},vf:function(p){return (p.xh/(p.c/10)).toFixed(2);},
  mi:function(p){return p.mi;},fo:function(p){return p.fo.toFixed(1);},fx:function(p){return fxAvg(p.t).toFixed(1);},o:function(p){return p.o+'%';}}[S.sort];
 var sub={xh:'xP',x0:'xP GW'+G[0],g:'xGI/90',vf:'xP/£',mi:'min',fo:'form',fx:'svårighet',o:'ägd'}[S.sort];
 var html=L.slice(0,S.n).map(function(p){var on=S.cmp.indexOf(p.i)>=0;
  return '<div class="it"><div><b class="pl" data-id="'+p.i+'">'+h(p.n)+'</b>'+(P.sq.indexOf(p.i)>=0?' ✓':'')+stag(p)+
   '<span class="s mut" style="display:block">'+h(P.teams[p.t])+' · '+POSN[p.p]+' · '+mny(p.c)+' · ägd '+p.o+'%'+(S.sort!=='xh'?' · '+f1(p.xh)+' xP':'')+'</span>'+
   '<span class="fxr">'+[0,1,2].filter(function(k){return k<NG;}).map(function(k){return fxt(p.t,k);}).join('')+'</span></div>'+
   '<div class="r"><b>'+lbl(p)+'</b><div class="s mut">'+sub+'</div></div>'+
   '<button class="cmp'+(on?' on':'')+'" type="button" data-cmp="'+p.i+'" aria-pressed="'+on+'" aria-label="Jämför '+h(p.n)+'">'+(on?'✓':'+')+'</button></div>';}).join('');
 d.getElementById('spl').innerHTML=html||'<div class="mut s">Inga spelare matchar filtret.</div>';
 d.getElementById('spm').hidden=L.length<=S.n;
 var c=d.getElementById('spc');
 if(S.cmp.length<2){c.innerHTML=S.cmp.length?'<div class="note">Välj minst en till att jämföra med.</div>':'';return;}
 var ids=S.cmp,met=[['Lag',function(p){return h(P.teams[p.t]);}],['Pris',function(p){return mny(p.c);}],['xP '+NG+' omg.',function(p){return '<b>'+f1(p.xh)+'</b>';}],
  ['xP GW'+G[0],function(p){return f1(p.x[0]);}],['Golv–tak GW'+G[0],function(p){return p.q?p.q[0]+'–'+p.q[2]:'–';}],['10+ GW'+G[0],function(p){return p.q?Math.round(p.q[3]*100)+'%':'–';}],
  ['Start',function(p){return Math.round(p.ps*100)+'%';}],['xGI/90',function(p){return p.g.toFixed(2);}],['xP/£',function(p){return (p.xh/(p.c/10)).toFixed(2);}],
  ['Minuter',function(p){return p.mi;}],['Form',function(p){return p.fo.toFixed(1);}],['Ägd',function(p){return p.o+'%';}],['Nästa match',function(p){return fxt(p.t,0);}]];
 var t='<table class="tbl stick"><tr><th></th>'+ids.map(function(i,n){return '<th><i class="dot" style="background:'+COLS[n]+'"></i>'+h(PL[i].n)+'</th>';}).join('')+'</tr>'+
  met.map(function(m){return '<tr><td class="mut">'+m[0]+'</td>'+ids.map(function(i){return '<td>'+m[1](PL[i])+'</td>';}).join('')+'</tr>';}).join('')+'</table>';
 c.innerHTML='<div class="card"><div class="cmph"><h3>Jämförelse</h3><button id="spcx" class="sbtn" type="button">Rensa</button></div>'+svgLines(ids)+
  '<div class="tblw">'+t+'</div><div class="note">Linjerna = xP per omgång. Golv–tak = P10–P90.</div></div>';}

try{var rs=localStorage.getItem('fpl-risk');if(rs)setRisk(rs,false);}catch(e){}
window.addEventListener('hashchange',route);route();
/* öppnas sidan direkt på en annan flik ska förslaget och Deadlinekollen ändå vara klara */
try{needM();}catch(e){}
tick();setInterval(tick,60000);
})();
"""

TEAM_COLORS = {"ARS": "#ef0107", "AVL": "#7a1a44", "BHA": "#0057b8", "BOU": "#da291c", "BRE": "#e30613", "BUR": "#6c1d45",
               "CHE": "#034694", "COV": "#59cbe8", "CRY": "#1b458f", "EVE": "#003399", "FUL": "#f2f2f2", "HUL": "#f5a12d",
               "IPS": "#3a64a3", "LEE": "#ffcd00", "LEI": "#003090", "LIV": "#c8102e", "MCI": "#6cabdd", "MUN": "#da291c",
               "NEW": "#2b2b2b", "NFO": "#dd0000", "SOU": "#d71920", "SUN": "#eb172b", "TOT": "#f4f4f4", "WHU": "#7a263a",
               "WOL": "#fdb913", "MID": "#e21a23", "WAT": "#fbee23", "NOR": "#00a650", "SHU": "#ee2737", "LUT": "#f78f1e"}
CHIP_CLS = {"wildcard": "wc", "freehit": "fh", "bboost": "bb", "3xc": "tc"}


def esc(s):
    return html.escape(str(s))


def pname(D, i):
    return D.players[i]["web_name"]


def tshort(D, i):
    return D.short[D.club[i]]


def pct(x):
    return f"{100 * x:.0f}%"


def money(v):
    return f"£{v / 10:.1f}"


def signed(x, d=1):
    cls = "pos" if x > 0.05 else "neg" if x < -0.05 else "mut"
    return f'<span class="{cls}">{x:+.{d}f}</span>'


def chip_badge(ch):
    return f'<span class="chip {CHIP_CLS[ch]}">{CHIP_NAME[ch]}</span>' if ch else ""


def tags(D, i):
    out = ""
    st = D.players[i].get("status", "a")
    if st != "a":
        out += f'<span class="tag t-warn">{ {"d": "osäker", "i": "skadad", "s": "avstängd", "u": "borta", "n": "ej spelbar"}.get(st, st)}</span>'
    g = D.glob_own.get(i, 0) * 100
    if g < DIF_GLOBAL and eo_of(D, i) < DIF_LEAGUE:
        out += '<span class="tag t-dif">DIF</span>'
    elif D.ref and D.ref["eo_next"].get(i, 0) >= 0.5:
        out += '<span class="tag t-hot">MALL</span>'
    if i in D.yc_risk:
        out += '<span class="tag t-warn">1 gult från avstängning</span>'
    return out


def price_cell(D, i):
    t = price_trend(D, i)
    arrow = ' <span class="up">↑</span>' if t > 0 else ' <span class="down">↓</span>' if t < 0 else ""
    return f"{money(D.cost[i])}{arrow}"


def price_notes(D, plan):
    """Byten i planen som bör göras före nattens prisändring."""
    out = []
    for k, step in enumerate(plan[:2]):
        if step.get("chip") in ("wildcard", "freehit") and k == 1:
            continue
        for o, i in step["moves"]:
            if price_trend(D, i) > 0:
                out.append(f'{esc(pname(D, i))} väntas stiga i pris' + (" – gör bytet i kväll" if k == 0 else
                           f' – köps i GW{step["gw"]}, överväg att göra bytet redan i kväll'))
            if price_trend(D, o) < 0:
                out.append(f'{esc(pname(D, o))} väntas sjunka i pris' + (" – sälj i kväll" if k == 0 else
                           f' – säljs i GW{step["gw"]}, överväg att sälja redan i kväll'))
    return out


def fx_diff(D, team, opp, home, diff):
    lam_for, lam_ag, _, _ = fixture_lambdas(D, team, opp, home, diff)
    q = (lam_for - lam_ag) / max(D.mu, 0.5)      # egen svårighet från lagens xG
    return 1 if q > 0.6 else 2 if q > 0.2 else 3 if q > -0.2 else 4 if q > -0.6 else 5


def cup_text(D, team, gw):
    lst = D.cups.get(team, {}).get(gw, []) if hasattr(D, "cups") else []
    seen, out = set(), []
    for w, c in lst:
        k = (w.date(), c)
        if k not in seen:
            seen.add(k)
            out.append(f'{CUP_NAME.get(c, c)} {sv_dag(w)}')
    return ", ".join(out)


def fx_cell(D, team, gw, xp=None):
    fx = D.fix[team].get(gw, [])
    if not fx:
        return '<div class="cell"><div class="f d0">–</div></div>'
    out = ""
    busy = " busy" if cup_text(D, team, gw) else ""
    for n, (opp, home, diff) in enumerate(fx):
        s = D.short[opp].upper() if home else D.short[opp].lower()
        sub = f"<small>{xp:.1f}</small>" if xp is not None and n == len(fx) - 1 else ""
        out += f'<div class="f d{fx_diff(D, team, opp, home, diff)}{busy}">{esc(s)}{sub}</div>'
    return f'<div class="cell">{out}</div>'


def fx_inline(D, team, gw):
    fx = D.fix[team].get(gw, [])
    if not fx:
        return "ingen match"
    return " + ".join((D.short[o].upper() + " (h)") if h else (D.short[o] + " (b)") for o, h, _ in fx)


_TBL_N = itertools.count(1)


def table(headers, rows, num=(), cls="", row_cls=None, extra=()):
    """extra = kolumner som döljs tills man trycker "Visa alla kolumner" (ren CSS, inget JS)."""
    def c(k):
        return " ".join(x for x in ("r" if k in num else "", "x" if k in extra else "") if x)
    h = "".join(f'<th class="{c(k)}">{x}</th>' for k, x in enumerate(headers))
    body = ""
    for n, r in enumerate(rows):
        rc = f' class="{row_cls[n]}"' if row_cls and row_cls[n] else ""
        body += f"<tr{rc}>" + "".join(f'<td class="{c(k)}">{x}</td>' for k, x in enumerate(r)) + "</tr>"
    tbl = f'<div class="tblw"><table class="tbl {cls}"><tr>{h}</tr>{body}</table></div>'
    if extra:
        n = next(_TBL_N)
        tbl = (f'<input type="checkbox" id="cols{n}" class="cols"><label for="cols{n}" class="colbtn">'
               f'<span class="a">Visa alla kolumner</span><span class="b">Visa färre kolumner</span></label>{tbl}')
    return tbl


def stat_rows(D, pos, gw0, xp0, sp0):
    """Rubriker och rader för statistiktabellen för en position (topp 15). Kolumnerna beror på vilka källor som
    finns (SquadPilot, FPL-Core-Insights, Understat), så rubriker och rader byggs på samma ställe."""
    lst = [i for i in D.players if POS[i] == pos and D.players[i].get("status") not in ("u", "n")]
    lst.sort(key=lambda i: -D.xp_h[i])
    rows = []
    for i in lst[:15]:
        ft_ = D.feat[i]
        p = D.players[i]
        extra = [n for k, n in (("penalties_order", "straff"), ("direct_freekicks_order", "frisp."),
                                ("corners_and_indirect_freekicks_order", "hörnor")) if p.get(k) == 1]
        net = (p.get("transfers_in_event", 0) - p.get("transfers_out_event", 0)) / 1000
        q0 = D.unc.get(gw0, {}).get(i)
        row = [player_cell(D, i), f"<b>{D.xp_h[i]:.1f}</b>{unc_range(D, i)}", f"{xp0[i]:.1f}", price_cell(D, i), pct(ft_["pstart"]),
               pct(q0["p10plus"]) if q0 else "–", esc(D.ptype.get(i, "")) or "–"]
        if sp0:
            spr = sp0.get(i, {}).get("start")
            row.append(pct(spr) if spr is not None else "–")
        row += [f"{ft_['xg90']:.2f}", f"{ft_['xa90']:.2f}"]
        if pos in DC_THRESHOLD:
            row.append(pct(ft_["dc_hit"]))
        if pos == 1:
            row.append(f"{ft_['saves90']:.1f}")
        cr = core_rates(D, i)
        if D.core_ok:
            row += ([f"{cr['npxg90']:.2f}", f"{cr['xgot90']:.2f}", f"{cr['box90']:.1f}"] if cr else ["–", "–", "–"])
        if D.us_ok:
            ur = us_rates(D, i)
            row += ([f"{ur['chain90']:.2f}", f"{ur['build90']:.2f}"] if ur else ["–", "–"])
        row += [f"{D.xp_h[i] / (D.cost[i] / 10):.2f}", f"{D.glob_own[i] * 100:.1f}%", signed(net, 0) + "k",
                f"<span class='mut'>{'-'.join(str(m) for m in ft_['recent_min'])}</span>", esc(", ".join(extra))]
        rows.append(row)
    heads = ["Spelare", "xP", f"GW{gw0}", "Pris", "Start", f"10+ GW{gw0}", "Typ"] + (["Start (SP)"] if sp0 else []) + ["xG/90", "xA/90"] + (["DC"] if pos in DC_THRESHOLD else []) \
        + (["Rädd/90"] if pos == 1 else []) + (["npxG/90", "xGOT/90", "Box/90"] if D.core_ok else []) \
        + (["xGChain/90", "xGBuild/90"] if D.us_ok else []) \
        + ["xP/£", "Ägd", "Netto", "Minuter", "Fasta"]
    bad = [len(r) for r in rows if len(r) != len(heads)]
    if bad:                                          # rubriker och rader måste ha samma kolumner
        raise ValueError(f"statistiktabellen: {len(heads)} rubriker men {bad[0]} värden i en rad")
    k_own = heads.index("Ägd")                       # Ägd flyttas till femte kolumnen
    order = [0, 1, 2, 3, k_own] + [k for k in range(4, len(heads)) if k != k_own]
    heads = [heads[k] for k in order]
    rows = [[r[k] for k in order] for r in rows]
    return heads, rows


def unc_range(D, i, gw=None):
    """'P10–P90' som liten text: hela perioden, eller en omgång. Tomt om fördelning saknas."""
    q = D.unc.get(gw, {}).get(i) if gw else D.unc_h.get(i)
    return f'<div class="s mut">{q["p10"]}–{q["p90"]}</div>' if q else ""


def player_cell(D, i, extra=""):
    own = " ✓" if i in D.squad else ""
    return (f'<b class="pl" data-id="{i}">{esc(pname(D, i))}</b>{own}{tags(D, i)}'
            f"<span class='s mut pc'>{badge(D, CLUB[i])}{esc(tshort(D, i))} · {POS_NAME[POS[i]]} · {money(D.cost[i])}{extra}</span>")


def has_img(D, team, kind):
    return kind in getattr(D, "images", {}).get(D.teams[team].get("code"), {})


def badge(D, team):
    """Klubbmärke 16 px (bakgrundsbild via CSS-klass, med namn för skärmläsare). Tomt om bilden saknas."""
    if not has_img(D, team, "badge"):
        return ""
    return f'<i class="bd b-{team}" role="img" aria-label="{esc(D.short[team])}"></i>'


def shirt_player(D, i, xp, cap=None, vice=None, label=None):
    c = TEAM_COLORS.get(tshort(D, i), "#cfd3dc")
    badge_ = '<span class="cb">C</span>' if i == cap else ('<span class="cb v">V</span>' if i == vice else "")
    kind = "gk" if POS[i] == 1 else "shirt"
    if has_img(D, CLUB[i], kind):
        gk = f' img {"g" if kind == "gk" else "s"}-{CLUB[i]}" role="img" aria-label="Tröja {esc(tshort(D, i))}'
    else:
        gk = " gk" if POS[i] == 1 else ""
    flag = " flag" if D.players[i].get("status", "a") != "a" else ""
    sub = label or esc(tshort(D, i))
    return (f'<button type="button" class="p{flag}" data-id="{i}" aria-label="{esc(pname(D, i))}, visa detaljer">'
            f'<span class="shirt{gk}" style="--c:{c}">{badge_}</span>'
            f'<span class="n">{esc(pname(D, i))}</span><span class="o">{sub}</span><span class="x">{xp[i]:.1f}</span></button>')


PITCH_LINES = ('<svg aria-hidden="true" viewBox="0 0 374 420" preserveAspectRatio="none"><g fill="none" stroke="#fff" stroke-opacity=".13" stroke-width="1.5">'
               '<path d="M92 0V62H282V0M142 0V24H232V0M152 62a40 30 0 0 0 70 0M0 419H374M127 420a60 52 0 0 1 120 0"/></g></svg>')


def pitch(D, xi, bench, cap, vice, xp, em=None):
    """Planen. em = förväntade minuter per spelare: visas i stället för lagnamnet (tröjan visar laget)."""
    rows = ""
    for pos in (1, 2, 3, 4):
        ps = sorted([i for i in xi if POS[i] == pos], key=lambda i: -xp[i])
        rows += '<div class="row">' + "".join(shirt_player(D, i, xp, cap, vice, label=(f"{em[i]:.0f}′" if em else None))
                                              for i in ps) + "</div>"
    out, n = "", 0
    for b in bench:
        if POS[b] == 1:
            lbl = "MV"
        else:
            n += 1
            lbl = f"B{n}"
        out += shirt_player(D, b, xp, label=lbl)
    rows += '<div class="benchrow">' + out
    rows += "</div>"
    return f'<div class="pitch">{PITCH_LINES}{rows}</div>'


def transfer_board(D, o, i, sell):
    """Veckans byte som bytesskylt: en rad UT (röd LED) och en rad IN (grön LED) med lag, pris och xP för perioden."""
    def line(k, cls, pid, price):
        return (f'<div class="brow led {cls}"><span class="bl">{k}</span><div class="bn">{esc(pname(D, pid))}'
                f'<small>{badge(D, CLUB[pid]) if k == "IN" else ""}{esc(tshort(D, pid))} · {money(price)}m</small></div>'
                f'<div class="bx"><b>{D.xp_h[pid]:.1f}</b><small>xP</small></div></div>')
    return (f'<div class="board" aria-label="Byte: {esc(pname(D, o))} ut, {esc(pname(D, i))} in">'
            + line("UT", "r", o, sell.get(o, D.cost[o])) + line("IN", "g", i, D.cost[i]) + '</div>')


def clock_html(sec):
    """Tid kvar till deadline (JavaScript räknar ner den)."""
    if sec <= 0:
        return "deadline har passerat"
    d_, h_, m_ = int(sec // 86400), int(sec % 86400 // 3600), int(sec % 3600 // 60)
    return f"{d_} d {h_} h kvar" if d_ else f"{h_} h {m_} min kvar"


def transfer_row(D, o, i, sell, done=False, gain=None):
    g = f" · {gain:+.1f} xP" if gain is not None else ""
    return (f'<div class="tr{" done" if done else ""}"><div class="o">{esc(pname(D, o))}<small>{money(sell.get(o, D.cost[o]))}m · {esc(tshort(D, o))}</small></div>'
            f'<div class="ar" aria-hidden="true">→</div><div class="i">{esc(pname(D, i))}<small>{badge(D, CLUB[i])}{money(D.cost[i])}m · {esc(tshort(D, i))}{g}</small></div></div>')


# ----------------------------------------------------------------------- därför och när

def nfmt_s(v):
    """Tal med tecken: +4.5"""
    return f"{v:+.1f}".replace("-", "−")


def nfmt(x, d=1):
    """Svenskt decimaltecken."""
    return f"{x:.{d}f}".replace(".", ",")


def fx_words(D, team, gws):
    out, easy = [], 0
    for g in gws:
        for o, h, d in D.fix[team].get(g, []):
            out.append(D.short[o].upper() + " (h)" if h else D.short[o].lower() + " (b)")
            easy += fx_diff(D, team, o, h, d) <= 2
    return out, easy


def started_of(D, i, n=5):
    rm = D.feat[i]["recent_min"][-n:]
    return sum(1 for m in rm if m >= 60), len(rm)


def explain_move(D, plan, o, i, k=0):
    """2–4 korta punkter med fakta om bytet o -> i i planens omgång k."""
    gws = D.gws[k:]
    tot = sum(D.xp[g][i] - D.xp[g][o] for g in gws)
    nxt = D.xp[gws[0]][i] - D.xp[gws[0]][o]
    pts = [f"+{nfmt(tot)} xP över {len(gws)} omgångar ({'+' if nxt >= 0 else '−'}{nfmt(abs(nxt))} nästa omgång)"]
    words, easy = fx_words(D, CLUB[i], gws[:3])
    if words:
        lbl = {3: "tre lätta matcher", 2: "två lätta matcher", 1: "en lätt match"}.get(min(easy, 3), "")
        pts.append(f"Spelar {', '.join(words)}" + (f": {lbl}" if lbl else ""))
    po = D.players[o]
    st, n = started_of(D, o)
    if po.get("status", "a") != "a":
        ch = po.get("chance_of_playing_next_round")
        pts.append(f"{pname(D, o)} är {'osäker' if po.get('status') == 'd' else 'borta'}"
                   + (f" ({ch} %)" if ch is not None else "") + f" och har startat {st} av {n}")
    elif D.feat[o]["pstart"] < 0.7:
        pts.append(f"{pname(D, o)} har startat {st} av {n} senaste")
    e = eo_of(D, i)
    if e < 0.3:
        pts.append(f"Ägs av {pct(e)} {'i ligan' if D.ref else 'globalt'}. Du klättrar om han levererar")
    dis = sp_disagree(D, i, gws[0])
    pts = pts[:3] + [dis] if dis else pts
    return pts[:4]


def explain_step(D, step, alts=None):
    """Punkter för hela veckans drag: minuspoäng eller varför vi sparar."""
    if step["hits"]:
        return [f"−{HIT_COST * step['hits']} lönar sig: netto {'+' if step['gain'] - HIT_COST * step['hits'] >= 0 else '−'}"
                f"{nfmt(abs(step['gain'] - HIT_COST * step['hits']))} efter minuspoängen"]
    if not step["moves"] and not step["chip"]:
        best = max((g for g, _, _ in alts or []), default=0.0)
        return [f"Spara: bästa bytet ger bara +{nfmt(best)}. Två fria byten nästa vecka är värt mer"]
    return []


def span_txt(D, i, gw):
    """Golv och tak från SquadPilot för kaptenskortet (tomt om det saknas)."""
    r = (getattr(D, "sp", {}) or {}).get(gw, {}).get(i)
    if not r or r["ceil"] <= 0:
        return ""
    return f'<small>Golv {r["floor"]:.0f} · Tak {r["ceil"]:.0f} p</small>'


def explain_captain(D, plan, cap, vice, k=0):
    gw = D.gws[k]
    xp = D.xp[gw]
    det = D.detail.get(cap, {}) if k == 0 else {}
    pg = det.get("_avail", 1.0) * (1 - math.exp(-det.get("_xg", 0))) if det else None
    words, _ = fx_words(D, CLUB[cap], [gw])
    pts = [f"{nfmt(xp[cap])} xP" + (f", {pct(pg)} chans till mål" if pg is not None else "")
           + (f" mot {', '.join(words)}" if words else "")]
    share = cap_share(D, cap)
    pts.append(f"Kapten hos {pct(share)} {'i ligan' if D.ref else 'globalt'}"
               + (". Samma val som mängden, låg risk" if share >= 0.5 else ". Du kan klättra om han levererar"))
    others = sorted((i for i in plan[k]["xi"] if i != cap), key=lambda i: -xp[i])
    if others:
        two = others[0]
        fx = D.fix[CLUB[two]].get(gw) or []
        h = fx[0][1] if fx else None
        where = "" if h is None else (", hemmamatch" if h else " och bortamatch")
        pts.append(f"{pname(D, two)}: {nfmt(xp[cap] - xp[two])} xP lägre{where}")
    dis = sp_disagree(D, cap, gw)
    if dis:
        pts.append(dis)
    return pts


def transfer_timing(D, o, i):
    """Returnerar (etikett, text, css-klass) för när bytet ska göras."""
    if o is None:
        return ("Spara", "Inget byte den här veckan", "t-mut")
    if price_trend(D, i) > 0 or price_trend(D, o) < 0:
        who = pname(D, i) if price_trend(D, i) > 0 else pname(D, o)
        return ("Gör ikväll", f"Gör ikväll – priset {'stiger' if price_trend(D, i) > 0 else 'sjunker'} troligen ({who})", "t-hot")
    dl = parse_time(D.deadline)
    hours = (dl - datetime.now(timezone.utc)).total_seconds() / 3600 if dl else 0
    doubt = [x for x in (o, i) if D.players[x].get("status") == "d"]
    if doubt and hours > 24:
        return ("Vänta på besked", f"Vänta på presskonferensen – {pname(D, doubt[0])} är osäker", "t-warn")
    return ("Före deadline", f"Senast {sv_dag(dl, True) if dl else 'deadline'}", "t-dif")


def why_box(points, title="Därför"):
    if not points:
        return ""
    return (f'<details class="why"><summary>{title}</summary><ul class="in">'
            + "".join(f"<li>{esc(t)}</li>" for t in points) + "</ul></details>")


def alt_paths(D, plan):
    """Solverns andra lösningar (iter 1–2): totalt xP och skillnad mot huvudplanen."""
    alts = getattr(D, "alt_plans", [])
    if not alts:
        return ""
    base = sum(s["pts"] for s in plan)
    rows = ""
    for n, ap in enumerate(alts, 1):
        tot = sum(s["pts"] for s in ap)
        first = ap[0]
        what = ", ".join(f"{esc(pname(D, o))} → {esc(pname(D, i))}" for o, i in first["moves"]) or "spara"
        steps = " · ".join(f'GW{s["gw"]}: {CHIP_NAME[s["chip"]] if s["chip"] else (str(len(s["moves"])) + " byte" if s["moves"] else "spara")}' for s in ap[1:])
        rows += (f'<div class="it"><div><b>Väg {n + 1}</b><span class="s mut pc">GW{first["gw"]}: {what}</span>'
                 f'<span class="s mut pc">{steps}</span></div><div class="r"><b>{tot:.0f}</b>'
                 f'<span class="s mut pc">{tot - base:+.1f} xP</span></div></div>')
    return (f'<details><summary>Andra vägar att gå <small>{len(alts)} st</small></summary><div class="in list">{rows}'
            '<div class="note">Solverns näst bästa lösningar med ett annat första drag. xP utan avtagande vikt, så en väg kan '
            'visa fler poäng men vara sämre när senare omgångar väger mindre.</div></div></details>')


def plans_html(D, bank0):
    """Plan A, B och C: byten per omgång med nettokostnad, bank, minuspoäng och poäng, och vad B/C avstår mot A."""
    P = getattr(D, "plans", None) or {}
    if len(P) < 2:
        return ""
    A = P["A"]
    tot_a = sum(st["pts"] for st in A)
    summary, details = [], ""
    for kind in LEVELS:
        pl = P.get(kind)
        if not pl:
            continue
        name, desc = PLAN_INFO[kind]
        sp = [team_spread(D, st) for st in pl]
        tot = sum(st["pts"] for st in pl)
        floor = sum(x["p10"] for x in sp) / len(sp)
        ceil_ = sum(x["p90"] for x in sp) / len(sp)
        eo = sum(x["eo"] for x in sp) / len(sp)
        summary.append([f"<b>{esc(name)}</b>", f"{tot:.1f}", "–" if kind == "A" else f"{tot - tot_a:+.1f}",
                        f"{floor:.1f}", f"{ceil_:.1f}", f"{eo * 100:.0f} %"])
        rows, prev_bank = [], bank0
        for st, x in zip(pl, sp):
            if st["chip"] == "freehit":
                what, net = "Free Hit: " + ", ".join(f"{pname(D, o)} → {pname(D, i)}" for o, i in st["moves"]), "–"
            else:
                what = ", ".join(f"{pname(D, o)} → {pname(D, i)}" for o, i in st["moves"]) or "spara"
                if st["chip"] == "wildcard":
                    what = "Wildcard: " + what
                net = f'{(prev_bank - st["bank"]) / 10:+.1f}' if st["moves"] else "0.0"
                prev_bank = st["bank"]
            chip = f" ({CHIP_NAME[st['chip']]})" if st["chip"] in ("bboost", "3xc") else ""
            rows.append([f"GW{st['gw']}", esc(what) + chip, net, money(st["bank"]), str(-HIT_COST * st["hits"]) if st["hits"] else "0",
                         f"{st['pts']:.1f}", f"{x['p10']:.0f}–{x['p90']:.0f}", esc(pname(D, st["cap"]))])
        vs = "" if kind == "A" else (f' Avstår {tot_a - tot:.1f} xP mot Balans' if tot < tot_a else f' {tot - tot_a:+.1f} xP mot Balans')
        details += (f'<details><summary>{esc(name)} <small>{tot:.0f} xP</small></summary>'
                    f'<div class="in"><div class="s mut">{esc(desc)}{esc(vs)}.</div>'
                    + table(["Omg.", "Byten", "Kostnad £m", "Bank", "Minus", "xP", "P10–P90", "Kapten"], rows, num=(2, 3, 4, 5), cls="stick")
                    + '</div></details>')
    head = table(["Nivå", "xP", "Mot Balans", "Golv/omg.", "Tak/omg.", "Ägande i ligan"], summary, num=(1, 2, 3, 4, 5))
    note = ("<div class=\"note\">Kostnad = vad bytena drar från banken (minus = pengar tillbaka). Alla poäng är prognoser i vanlig xP, minuspoäng inräknade. Golv och tak = P10 och P90 för lagets "
            "poäng per omgång (normalapproximation av spelarnas fördelningar, kaptenen räknad dubbelt). Säker straffar spridning "
            f"({RISK_B} per poäng² varians), Chans räknar {UP_C * 100:.0f} % av taket över snittet för spelare som få i ligan har. "
            f"och tar högst {HIT_CAP_C} extra byte per omgång. Alla nivåer använder samma chips.</div>")
    return f'<h2>Jämför nivåerna <small>hela planen</small></h2><div class="card">{head}</div>{details}{note}'


def prices_html(D, plan):
    """Priser för truppen och planerade köp: bekräftade ändringar (FPL) skilt från uppskattad trend."""
    buys = [i for st in plan[:2] for _, i in st["moves"] if i not in D.squad]
    ids = sorted(D.squad, key=lambda i: (POS[i], -D.cost[i])) + [i for i in dict.fromkeys(buys)]
    rows = []
    for i in ids:
        p = D.players[i]
        ev, start = int(f(p.get("cost_change_event"))), int(f(p.get("cost_change_start")))
        t = price_trend(D, i)
        trend = "kan stiga" if t > 0 else "kan sjunka" if t < 0 else "–"
        own = i in D.squad
        rows.append([esc(pname(D, i)) + ("" if own else " <span class=\"mut s\">(köp i planen)</span>"), money(D.cost[i]),
                     signed(ev / 10) if ev else "0.0", signed(start / 10) if start else "0.0",
                     money(D.sell[i]) if own else "–", trend])
    return ('<details><summary>Priser <small>bekräftat och uppskattat</small></summary><div class="in">'
            + table(["Spelare", "Pris", "Ändrat i omg. (FPL)", "Sedan start (FPL)", "Säljpris", "Trend (uppskattning)"], rows, num=(1, 2, 3, 4), cls="stick")
            + '<div class="note">Bekräftat = FPL:s egna siffror (cost_change_event och cost_change_start). Trend = egen uppskattning från '
              'nettoköp i omgången i förhållande till antal ägare; FPL:s prisalgoritm är inte offentlig, så den kan slå fel.</div></div></details>')


def transfer_log(D):
    """Dina gjorda byten (FPL:s transfers-API): poäng för köpt mot såld spelare från bytets omgång tills den köpte
    såldes vidare eller till senaste spelade omgången. Free Hit-veckor räknas inte (laget återställs)."""
    fh = {c["event"] for c in D.hist.get("chips", []) if c.get("name") == "freehit"}
    wc = {c["event"] for c in D.hist.get("chips", []) if c.get("name") == "wildcard"}
    tr = sorted((t for t in D.transfers if t.get("event") not in fh), key=lambda t: t.get("time", ""))
    out = []
    for n, t in enumerate(tr):
        e, i, o = t["event"], t["element_in"], t["element_out"]
        end = next((u["event"] - 1 for u in tr[n + 1:] if u["element_out"] == i), D.last_done)
        gws = [g for g in range(e, end + 1) if g in D.live_all and D.events.get(g, {}).get("finished")]   # bara klara omgångar
        if not gws:
            continue
        pi = sum(f(D.live_all[g].get(i, {}).get("total_points")) for g in gws)
        po = sum(f(D.live_all[g].get(o, {}).get("total_points")) for g in gws)
        out.append({"gw": e, "in": i, "out": o, "pi": pi, "po": po, "n": len(gws), "wc": e in wc,
                    "price_in": t.get("element_in_cost"), "price_out": t.get("element_out_cost")})
    return out


def transfer_log_html(D):
    log = transfer_log(D)
    if not log:
        return ""
    rows = []
    for r in reversed(log):
        name = lambda i: esc(D.players[i]["web_name"]) if i in D.players else str(i)
        now_in = D.cost.get(r["in"])
        dp = f" ({(now_in - r['price_in']) / 10:+.1f})" if now_in and r["price_in"] else ""
        rows.append([f"GW{r['gw']}" + (" WC" if r["wc"] else ""), f"{name(r['out'])} → {name(r['in'])}", str(r["n"]),
                     f"{r['po']:.0f}", f"{r['pi']:.0f}", f"<b>{r['pi'] - r['po']:+.0f}</b>", money(r["price_in"]) + dp if r["price_in"] else "–"])
    tot = sum(r["pi"] - r["po"] for r in log if not r["wc"])
    return (f'<details><summary>Dina byten <small>{len(log)} st · {tot:+.0f} p</small></summary><div class="in">'
            + table(["Omg.", "Ut → in", "Omg. räknade", "Såld p", "Köpt p", "Skillnad", "Köpt för (ändring)"], rows, num=(2, 3, 4, 5), cls="stick")
            + '<div class="note">Poäng från bytets omgång tills den köpte såldes vidare (eller till senaste spelade omgången). '
              'Minuspoäng ingår inte. Free Hit-veckor räknas inte. Summan i rubriken räknar inte Wildcard-byten.</div></div></details>')


def sim_parts(D, S):
    """Delar av ligasimuleringen för Ligan-fliken: sammanfattning, troliga kaptener, skillnader och not."""
    parts = {"summary": "", "caps": "", "diffs": "", "note": ""}
    if not S:
        return parts
    me, rv = S["me"], S["rival"]
    period = f"GW{S['gw_from']}–{S['gw_to']}"
    if S.get("kaptener"):
        mx = max([v for _, v in S["kaptener"]] + [0.01])
        rows = ""
        for i, v in S["kaptener"]:
            nu = S["liga_nu"].get(i, 0)
            rows += (f'<div class="it"><div style="flex:1;min-width:0"><b>{esc(pname(D, i))}</b>'
                     f'<span class="s mut pc">Kaptenad nu: {nu} av {S["n_rivals"]}</span>'
                     f'<div class="bar"><i style="--w:{100 * v / mx:.0f}%"></i></div></div>'
                     f'<div class="r"><b class="num" data-count="{100 * v:.0f}" data-suffix="%">{100 * v:.0f}%</b></div></div>')
        vw = ", ".join(S["varlden"]) or "–"
        g = S["varlden_gws"]
        rng = f"GW{g[0]}–{g[-1]}" if len(g) > 1 else (f"GW{g[0]}" if g else "")
        parts["caps"] = (f'<h2>Troliga kaptener <small>GW{D.gws[0]}</small></h2><div class="card list">{rows}</div>'
                         f'<div class="note">Mest kaptenad i världen {rng}: {esc(vw)}. Sannolikheten bygger på xP, popularitet, '
                         f'världens mallkapten och varje rivals egna kaptensval de senaste {CAP_HIST_GWS} omgångarna.</div>')
    if S["full"]:
        stats = [(f'{me["vinst"]:.1f}', "%", "Vinst utan byten"), (f'{me["topp3"]:.0f}', "%", "Topp 3"), (f'{S["med"]}', "", "Trolig slutplats")]
        note = f'I 8 av 10 simuleringar slutar du mellan plats {S["lo"]} och {S["hi"]}.'
    else:
        o = S["n"] - 1
        stats = [(str(S["rank_now"]), "", "Plats nu"), (f'{S["beat"]:.0f}', f"/{o}", "Lag runt dig du slår"), (f'{S["edge"]:+.0f}', "", "xP mot snittet")]
        note = (f'Jämfört med de {o} lagen på din sida i tabellen (plats {S["offset"] + 1}–{S["offset"] + S["n"]}). '
                'xP mot snittet = hur många fler poäng din trupp väntas ta än deras, resten av säsongen.')
    parts["summary"] = ('<div class="card big3" data-enter>' + "".join(
        f'<div><b class="num" data-count="{v}" data-suffix="{u}">{v}{u}</b><span>{l}</span></div>' for v, u, l in stats)
        + f'</div><div class="note">{note}</div>')
    if S["diffs"]:
        items = "".join(
            f'<div class="df"><span class="{"pos" if d > 0 else "neg"}">{"Du har" if d > 0 else "Rivalen har"}</span>'
            f'<b>{esc(pname(D, i))}{" (C)" if c else ""}</b><em class="{"pos" if d > 0 else "neg"}">{d:+.1f}</em></div>'
            for d, i, c in S["diffs"])
        parts["diffs"] = (f'<h2>Skillnader mot {esc(rv["lag"])}</h2><div class="card">{items}'
                          f'<div class="note">xP {period} som skiljer era trupper, med bästa elvan varje omgång. (C) = kapten hos någon av er ibland.</div></div>')
    parts["note"] = (f'<div class="note">{S["runs"]} simuleringar av {period}. Alla lag behåller sin nuvarande trupp och ställer upp sin '
                     'bästa elva med bästa kaptenen. Chips och framtida byten räknas inte – inte heller dina, så planen kan förbättra siffrorna.</div>')
    return parts


# ======================================================================= bilder, ikon och utdata

SHIRT_URL = "https://fantasy.premierleague.com/dist/img/shirts/standard/shirt_{code}{gk}-66.webp"
BADGE_URL = "https://resources.premierleague.com/premierleague/badges/70/t{code}.png"
IMG_CACHE = os.path.join(CACHE, "img")


def fetch_bytes(url, name):
    """Hämtar en bild en gång och sparar den. None om den inte går att få tag på (då används CSS-reserven)."""
    if os.environ.get("FPL_MOCK"):
        return None
    fp = os.path.join(IMG_CACHE, name)
    if os.path.exists(fp):
        with open(fp, "rb") as fh:
            data = fh.read()
        if data or time.time() - os.path.getmtime(fp) < 86400:   # misslyckad hämtning: försök igen efter ett dygn
            return data or None
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=10) as r:
            data = r.read()
    except Exception:
        data = b""
    try:
        os.makedirs(IMG_CACHE, exist_ok=True)
        with open(fp, "wb") as fh:      # även misslyckade sparas (tom fil), så vi inte försöker varje gång
            fh.write(data)
    except OSError:
        pass
    return data or None


def team_images(D):
    """Tröjor och klubbmärken per lag: {code: {"shirt": bytes, "gk": bytes, "badge": bytes}}."""
    jobs = []
    for t in D.teams.values():
        c = t.get("code")
        if c is None:
            continue
        jobs += [(c, "shirt", SHIRT_URL.format(code=c, gk=""), f"shirt_{c}.webp"),
                 (c, "gk", SHIRT_URL.format(code=c, gk="_1"), f"shirt_{c}_1.webp"),
                 (c, "badge", BADGE_URL.format(code=c), f"t{c}.png")]
    out = {}
    with ThreadPoolExecutor(8) as ex:
        for (c, kind, _, name), data in zip(jobs, ex.map(lambda j: fetch_bytes(j[2], j[3]), jobs)):
            if data:
                out.setdefault(c, {})[kind] = (name, data)
    return out


def image_css(D, site_mode):
    """CSS-klasser per lag (.s-<id> tröja, .g-<id> målvaktströja, .b-<id> märke). Lokalt bäddas bilderna in
    (fungerar offline och i Filer-appen), på webben pekar de på site/img."""
    import base64
    rules = []
    for tid, t in D.teams.items():
        imgs = D.images.get(t.get("code"), {})
        for kind, cls in (("shirt", "s"), ("gk", "g"), ("badge", "b")):
            if kind not in imgs:
                continue
            name, data = imgs[kind]
            if site_mode:
                url = f"img/{name}"
            else:
                mime = "image/webp" if name.endswith(".webp") else "image/png"
                url = f"data:{mime};base64,{base64.b64encode(data).decode()}"
            rules.append(f".{cls}-{tid}{{background-image:url({url})}}")
    return "\n".join(rules)


FONT_CSS_URL = "https://fonts.googleapis.com/css2?family=Archivo:wdth,wght@75..125,400..800&display=swap"
FONT_UA = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1"


FONT_FAMILIES = ("Archivo",)   # OFL, Google Fonts: ett variabelt typsnitt med både vikt och bredd


def font_files():
    """Typsnitten i FONT_CSS_URL (latin, woff2), hämtas en gång och sparas. Lista med
    {"family", "weight", "file", "data"}. Variabla typsnitt (en fil för flera vikter) hämtas bara en gång.
    Sparas också listan över filer, så att FPL_MOCK och körningar utan nät använder kopiorna."""
    import hashlib
    idx = os.path.join(IMG_CACHE, "typsnitt.json")
    faces = None
    try:
        with open(idx, encoding="utf-8") as fh:
            saved = json.load(fh)
        if saved.get("url") == FONT_CSS_URL:
            faces = saved["faces"]
    except Exception:
        pass
    if faces is None and not os.environ.get("FPL_MOCK"):
        try:
            req = urllib.request.Request(FONT_CSS_URL, headers={"User-Agent": FONT_UA})
            with urllib.request.urlopen(req, timeout=10) as r:
                css = r.read().decode("utf-8")
            faces = []
            for block in css.split("@font-face")[1:]:
                m_f = re.search(r"font-family:\s*'([^']+)'", block)
                m_w = re.search(r"font-weight:\s*(\d+)(?:\s+(\d+))?", block)
                m_s = re.search(r"font-stretch:\s*([\d.%]+(?:\s+[\d.%]+)?)", block)
                m_u = re.search(r"src:\s*url\((https://[^)]+\.woff2)\)", block)
                if m_f and m_w and m_u and "U+0000-00FF" in block:
                    slug = re.sub(r"[^a-z]+", "-", m_f.group(1).lower()).strip("-")
                    faces.append({"family": m_f.group(1), "weight": int(m_w.group(1)), "weight2": int(m_w.group(2) or m_w.group(1)),
                                  "stretch": m_s.group(1) if m_s else "", "url": m_u.group(1),
                                  "file": f"{slug}-{hashlib.sha1(m_u.group(1).encode()).hexdigest()[:8]}.woff2"})
            os.makedirs(IMG_CACHE, exist_ok=True)
            with open(idx, "w", encoding="utf-8") as fh:
                json.dump({"url": FONT_CSS_URL, "faces": faces}, fh)
        except Exception:
            faces = None
    out, got = [], {}
    for fc in faces or []:
        if fc["file"] not in got:
            fp = os.path.join(IMG_CACHE, fc["file"])
            data = None
            if os.path.exists(fp) and os.path.getsize(fp) > 0:
                with open(fp, "rb") as fh:
                    data = fh.read()
            elif not os.environ.get("FPL_MOCK"):
                data = fetch_bytes(fc["url"], fc["file"])
            got[fc["file"]] = data
        if got[fc["file"]]:
            out.append({"family": fc["family"], "weight": fc["weight"], "weight2": fc.get("weight2", fc["weight"]),
                        "stretch": fc.get("stretch", ""), "file": fc["file"], "data": got[fc["file"]]})
    return out


def font_css(D, site_mode):
    """@font-face för typsnitten: publicerat som filer i fonts/, lokalt inbakade (sidan fungerar offline).
    Saknas ett typsnitt används reserverna i CSS:en (--disp, --dig, --body)."""
    import base64
    css, enc, groups = "", {}, {}
    for fc in getattr(D, "fonts", None) or []:
        g = groups.setdefault((fc["family"], fc["file"]), dict(fc, weights=[]))
        g["weights"] += [fc["weight"], fc.get("weight2", fc["weight"])]
    for fc in groups.values():
        w = min(fc["weights"]), max(fc["weights"])
        fc["weight"] = w[0] if w[0] == w[1] else f"{w[0]} {w[1]}"
        if site_mode:
            url = f"fonts/{fc['file']}"
        else:
            url = enc.get(fc["file"]) or enc.setdefault(fc["file"], f"data:font/woff2;base64,{base64.b64encode(fc['data']).decode()}")
        css += (f'@font-face{{font-family:"{fc["family"]}";font-style:normal;font-weight:{fc["weight"]};'
                + (f'font-stretch:{fc["stretch"]};' if fc.get("stretch") else "") + 'font-display:swap;'
                f'src:url({url}) format("woff2")}}')
    return css


def png_icon(size=180):
    """Hemskärmsikon utan bibliotek: mörk bakgrund, grön ring och en vit boll."""
    import zlib, struct
    rows = []
    c = (size - 1) / 2
    for y in range(size):
        row = bytearray([0])
        for x in range(size):
            d = math.hypot(x - c, y - c) / size
            if d < 0.20:
                px = (245, 247, 246)
            elif d < 0.25:
                px = (10, 12, 11)
            elif d < 0.34:
                px = (0, 230, 118)
            else:
                g = int(28 * (1 - y / size))
                px = (10 + g // 3, 12 + g, 11 + g // 2)
            row += bytes(px)
        rows.append(bytes(row))
    raw = b"".join(rows)

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xffffffff)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def write_output(D, page):
    """Lokalt: fpl_rapport.html. I GitHub Actions (CI=true): site/index.html med bilder, manifest och ikon."""
    if not CI:
        with open(REPORT, "w", encoding="utf-8") as fh:
            fh.write(page)
        return
    img = os.path.join(SITE, "img")
    os.makedirs(img, exist_ok=True)
    for kinds in D.images.values():
        for name, data in kinds.values():
            with open(os.path.join(img, name), "wb") as fh:
                fh.write(data)
    fdir = os.path.join(SITE, "fonts")
    os.makedirs(fdir, exist_ok=True)
    for fc in getattr(D, "fonts", None) or []:
        with open(os.path.join(fdir, fc["file"]), "wb") as fh:
            fh.write(fc["data"])
    with open(os.path.join(SITE, "apple-touch-icon.png"), "wb") as fh:
        fh.write(png_icon(180))
    with open(os.path.join(SITE, "icon-512.png"), "wb") as fh:
        fh.write(png_icon(512))
    manifest = {"name": "FPL-planeraren", "short_name": "FPL", "start_url": "./", "display": "standalone",
                "background_color": "#0a0c0b", "theme_color": "#0a0c0b",
                "icons": [{"src": "apple-touch-icon.png", "sizes": "180x180", "type": "image/png"},
                          {"src": "icon-512.png", "sizes": "512x512", "type": "image/png"}]}
    with open(os.path.join(SITE, "manifest.webmanifest"), "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, ensure_ascii=False, indent=2)
    with open(os.path.join(SITE, "index.html"), "w", encoding="utf-8") as fh:
        fh.write(page)
    with open(os.path.join(SITE, ".nojekyll"), "w") as fh:
        fh.write("")


# ----------------------------------------------------------------------- fas 6: datakällor, JSON-data och flikar

SRC_ORDER = (("FPL API", "Spelare, matcher, ditt lag, ligan, poäng per omgång"),
             ("FPL-Core-Insights", "Avslut, xG/xA, straffar, defensivt, målvakter, lagstatistik, cup- och Europamatcher"),
             ("Understat", "xG, npxG, xGChain och xGBuildup"),
             ("StrikerAPI", "Egen xG och xA (de 100 bästa), valfri med gratisnyckel"),
             ("FPL Cat", "Andra modell: xP, minuter och startchans (vägs in i samlad xP). Pro ger 6 omgångar, gratis 1"),
             ("Core-prognos", "Andra modell: xP för 5 omgångar, uppdateras dagligen (vägs in i samlad xP)"),
             ("pl-catalogue", "Andra modell: xP för resten av säsongen, uppdateras varje vecka (vägs in i samlad xP)"),
             ("vaastav", "Förra säsongens klubb och lagstyrka för nyförvärv (lagjustering av xG/xA)"),
             ("SquadPilot", "Andra modell (saknar licens, används inte)"))
SRC_TXT = {"ok": ("Hämtad", "t-ok"), "gammal": ("Gammal kopia", "t-warn"), "fel": ("Saknas", "t-bad"),
           "av": ("Avstängd", "t-mut"), "mock": ("Testdata", "t-mut"), None: ("Inte använd", "t-mut")}


def _ts_html(ts):
    """Tid som text (lokal) + data-rel så att sidan kan skriva 'för 3 h sedan'."""
    if not ts:
        return "–"
    t = datetime.fromtimestamp(ts, timezone.utc)
    return f'<span data-rel="{t.isoformat(timespec="seconds")}">{sv_dag(t, True)}</span>'


def source_problems(D):
    """Källor som fallerade eller bara gav en gammal kopia, och steg som misslyckades."""
    out = []
    for key, _ in SRC_ORDER:
        st = src_status(key)
        if st in ("fel", "gammal"):
            out.append(f"{key}: {SRC_TXT[st][0].lower()}" + (f" ({SOURCES[key]['note']})" if SOURCES[key].get("note") else ""))
    for name, err in STEP_ERRORS:
        out.append(f"steget {name} misslyckades")
    return out


def backtest_summary():
    try:
        with open(os.path.join(DATA_PROC, "backtest.json"), encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return None


def src_coverage(D):
    """Antal spelare med data och antal fält med värden, per källa (visas i källtabellen)."""
    fi = field_info(D)
    empty = set(getattr(D, "core_empty", []))
    nf = lambda src: sum(1 for k, v in fi.items() if v["kalla"] == src and v["typ"] == "observerad" and k not in empty)
    fpl_n = sum(1 for p in D.players.values() if f(p.get("minutes")) > 0)
    out = {"FPL API": (fpl_n, nf("FPL")),
           "FPL-Core-Insights": (len(getattr(D, "core", {})), nf("FPL-Core-Insights") if getattr(D, "core_ok", False) else 0),
           "Understat": (len(getattr(D, "us", {})), len(US_STAT) if getattr(D, "us_ok", False) else 0),
           "StrikerAPI": (len(getattr(D, "st", {})), len(ST_STAT) if getattr(D, "st_ok", False) else 0),
           "FPL Cat": (len(getattr(D, "fcat", {})), 4 if getattr(D, "fcat_ok", False) else 0),
           **{ALT_NAME[k]: (len((getattr(D, "alt", None) or {}).get(k, {})), 1 if (getattr(D, "alt", None) or {}).get(k) else 0) for k in ALT_NAME},
           "vaastav": (sum(1 for h in getattr(D, "hist_start", {}).values() if h.get("code") in (getattr(D, "prev_team", None) or {})),
                       2 if getattr(D, "prev_team", None) else 0)}
    if getattr(D, "sp", None):
        out["SquadPilot"] = (len(D.sp.get(D.gws[0], {})), None)
    return out


def sources_html(D):
    rows = []
    cov = src_coverage(D)
    for key, what in SRC_ORDER:
        st = src_status(key)
        lbl, cls = SRC_TXT[st]
        r = SOURCES.get(key, {})
        note = esc(r.get("note", "")) if (st != "ok" or r.get("note")) else ""
        n_pl, n_f = cov.get(key, (None, None))
        last = {"Understat": getattr(D, "us_last", None), "StrikerAPI": getattr(D, "st_last", None)}.get(key)
        when = _ts_html(r.get("ts"))
        if last and st != "ok" and parse_time(last):
            when = f"Senast lyckad {esc(sv_dag(parse_time(last), True))}"
        rows.append([f"<b>{esc(key)}</b><span class='s mut'>{esc(what)}</span>",
                     f'<span class="tag {cls}">{lbl}</span>' + (f"<span class='s mut'>{note}</span>" if note else ""),
                     (f"{n_pl}" if n_pl else "–"), (f"{n_f}" if n_f else "–"), when])
        if key == "FPL Cat" and getattr(D, "fcat_ok", False):
            ca = parse_time(D.fcat_meta.get("computed_at") or "")
            rows[-1][0] += f"<span class='s mut'>{FC_CREDIT}</span>"
            if ca:
                rows[-1][1] += f"<span class='s mut'>modellen körd {esc(sv_dag(ca, True))}</span>"
        for ak, an in ALT_NAME.items():
            if key == an and (getattr(D, "alt", None) or {}).get(ak):
                am = D.alt_meta[ak]
                ct = parse_time(am.get("created") or "")
                rows[-1][0] += f"<span class='s mut'>{ALT_CREDIT[ak]}</span>"
                rows[-1][1] += (f"<span class='s mut'>GW{am['gws'][0]}–{am['gws'][-1]}, "
                                + (f"prognos från {esc(sv_dag(ct, True))}" if ct else "okänt när prognosen gjordes") + "</span>")
        if key == "StrikerAPI" and getattr(D, "st_credits", None) is not None:
            rows[-1][1] += f"<span class='s mut'>{D.st_credits} krediter kvar den här månaden</span>"
    cal = getattr(D, "calib", None) or {}
    rows.append(["<b>Kalibrering</b><span class='s mut'>tools/kalibrera.py, vaastav-data</span>",
                 f'<span class="tag {"t-ok" if cal else "t-warn"}">{"Inläst" if cal else "Saknas"}</span>', "–", "–",
                 esc(cal.get("created", "–")) if cal else "–"])
    bt = backtest_summary()
    rows.append(["<b>Backtest</b><span class='s mut'>tools/backtest.py</span>",
                 f'<span class="tag {"t-ok" if bt else "t-mut"}">{"Inläst" if bt else "Saknas"}</span>', "–", "–",
                 esc(bt.get("created", "–")) if bt else "–"])
    html_ = table(["Källa", "Status", "Spelare", "Fält", "Senast hämtad"], rows, num=(2, 3), cls="srct")
    if getattr(D, "core_empty", None):
        html_ += ('<div class="note">Tomma i FPL-Core-Insights den här säsongen (visas inte som 0): '
                  + esc(", ".join(D.core_empty)) + '.</div>')
    if STEP_ERRORS:
        html_ += ('<div class="warn">Misslyckade steg i den här körningen: '
                  + esc("; ".join(f"{n} ({e})" for n, e in STEP_ERRORS)) + '. Sidan visar resten utan dem.</div>')
    html_ += ('<div class="note">Hämtad = ny data i den här körningen eller en sparad kopia som fortfarande är färsk '
              '(grunddata högst 1 h, avslutade omgångar sparas för gott). Gammal kopia = hämtningen misslyckades och en äldre '
              'sparad kopia används. Saknas = ingen data alls, planeraren räknar utan källan.</div>')
    return html_


def backtest_html(D):
    bt = backtest_summary()
    if not bt:
        return '<div class="mut s">Ingen backtest ännu. Kör python3 tools/backtest.py.</div>'
    rows = []
    for s, v in sorted(bt.get("sasonger", {}).items()):
        a, f5 = v.get("alla", {}), v.get("form5", {})
        kap = v.get("kapten", {})
        rows.append([s + (" ✓" if s == bt.get("valid") else ""), f'<b>{a.get("mae", 0):.2f}</b>', f'{f5.get("mae", 0):.2f}',
                     f'{a.get("rho", 0):.2f}', f'{f5.get("rho", 0):.2f}',
                     f'{kap.get("egen", 0):.1f} / {kap.get("mest_vald", 0):.1f}' if kap else "–"])
    v = bt.get("sasonger", {}).get(bt.get("valid"), {})
    tk = v.get("tackning", {})
    out = table(["Säsong", "Fel egen", "Fel form", "Rang egen", "Rang form", "Kapten egen / mest vald"], rows,
                num=(1, 2, 3, 4, 5), cls="stick")
    if tk:
        out += (f'<div class="note">Golv och tak {esc(bt.get("valid", ""))}: {tk.get("under_p10", 0) * 100:.1f} % hamnade under golvet '
                f'(väntat {tk.get("vantat_under", 0) * 100:.1f} %), {tk.get("over_p90", 0) * 100:.1f} % över taket '
                f'(väntat {tk.get("vantat_over", 0) * 100:.1f} %). Start: Brier {v.get("brier_start", 0):.3f} mot '
                f'{v.get("brier_start_ref", 0):.3f} om alla fick samma chans (lägre är bättre).</div>')
    out += (f'<div class="note">Fel = snittmiss i poäng per spelare och omgång, form = snittet av de 5 senaste omgångarna. '
            f'Rang = rangkorrelation (1 = perfekt). ✓ = valideringssäsong, vikter ändras bara om den blir bättre. '
            f'Skadenyheter fanns inte historiskt, så felet för spelare som missar matcher är större här än i verkligheten. '
            f'Körd {esc(bt.get("created", ""))}. Hela rapporten: BACKTEST.md.</div>')
    return out


def em_of(D, i, gw, k):
    try:
        return expected_minutes(D, i, gw, k)
    except Exception:
        return 0.0


WIN_KEYS = ("3", "6", "säsong", "hemma", "borta")
# statistik per källa i spelardetaljen: (fält, namn, källa, positioner). Värdet är per 90 minuter.
SRC_SHORT = {"FPL": "FPL", "FPL-Core-Insights": "Core", "Understat": "Understat", "StrikerAPI": "Striker"}
SS_KEYS = (("expected_goals", "xG", (1, 2, 3, 4)), ("xg", "xG", (2, 3, 4)), ("us_xg", "xG", (2, 3, 4)), ("st_xg", "xG", (2, 3, 4)),
           ("npxg", "npxG", (2, 3, 4)), ("us_npxg", "npxG", (2, 3, 4)),
           ("expected_assists", "xA", (1, 2, 3, 4)), ("xa", "xA", (2, 3, 4)), ("us_xa", "xA", (2, 3, 4)), ("st_xa", "xA", (2, 3, 4)),
           ("expected_goal_involvements", "xGI", (2, 3, 4)), ("total_shots", "Skott", (2, 3, 4)),
           ("shots_on_target", "Skott på mål", (2, 3, 4)), ("xgot", "xGOT", (3, 4)),
           ("touches_opposition_box", "Touches i boxen", (2, 3, 4)), ("chances_created", "Skapade chanser", (2, 3, 4)),
           ("us_key_passes", "Nyckelpassningar", (2, 3, 4)), ("big_chances_missed", "Missade stora chanser", (3, 4)),
           ("defensive_contribution", "Def. bidrag", (2, 3, 4)), ("clearances_blocks_interceptions", "CBI", (2, 3)),
           ("tackles", "Tacklingar", (2, 3, 4)), ("recoveries", "Bollvinster", (2, 3, 4)),
           ("interceptions", "Brytningar", (2, 3)), ("aerial_duels_won", "Vunna luftdueller", (2, 3, 4)),
           ("saves", "Räddningar", (1,)), ("expected_goals_conceded", "xGC", (1, 2)), ("xgot_faced", "xGOT emot", (1,)),
           ("goals_prevented", "Förhindrade mål", (1,)), ("saves_inside_box", "Räddningar i boxen", (1,)))


def source_stats(D, i):
    """[[fältindex, senaste 6 per 90, säsong per 90], ...] för spelardetaljen (bara fält som har värden)."""
    st_ = D.stats.get(i) or {}
    w6, ws = (st_.get("6") or {}).get("p90", {}), (st_.get("säsong") or {}).get("p90", {})
    out = []
    for n, (k, _, poss) in enumerate(SS_KEYS):
        if D.pos[i] not in poss or (k not in w6 and k not in ws):
            continue
        out.append([n, w6.get(k), ws.get(k)])
    return out


BRK = ["speltid", "mål", "assist", "nolla", "insläppta", "räddningar", "def. bidrag", "bonus", "kort"]


def page_data(D, plan, bank, ft):
    """All data som sidans JavaScript behöver (Transfers, Spelare, spelardetalj). Bara prognoser och fakta
    som planeraren redan räknat: inget räknas om i Python när du klickar."""
    gws = D.gws
    inc = set(D.squad) | {i for i, p in D.players.items()
                          if D.xp_h[i] >= 0.5 or (f(p.get("minutes")) >= 90 and p.get("status") != "u")}
    for pl in (getattr(D, "plans", {}) or {"A": plan}).values():
        for st in pl:
            inc |= set(st["squad"])
    done = sorted(g for g in D.live_all if g <= D.last_done)[-8:]
    r2 = lambda v: round(v, 2)
    alts_ = alt_models(D)
    pls = []
    for i in sorted(inc, key=lambda i: -D.xp_h[i]):
        p, ft_ = D.players[i], D.feat[i]
        q = D.unc.get(gws[0], {}).get(i)
        qh = D.unc_h.get(i)
        st_ = D.stats.get(i) or {}
        win = [[w["omg"], w["min"], round(w["tot"].get("total_points", 0)), w["p90"].get("expected_goals", 0),
                w["p90"].get("expected_assists", 0), w["p90"].get("defensive_contribution", 0)] if w else None
               for w in (st_.get(k) for k in WIN_KEYS)]
        hp, hm = [], []
        for g in done:
            s_ = D.live_all.get(g, {}).get(i)
            hp.append(int(f(s_.get("total_points"))) if s_ is not None else None)
            hm.append(int(f(s_.get("minutes"))) if s_ is not None else None)
        row = {"i": i, "n": p["web_name"], "t": D.club[i], "p": D.pos[i], "c": D.cost[i],
               "o": round(D.glob_own.get(i, 0) * 100, 1),
               "x": [r2(D.xp[g][i]) for g in gws],
               "m": [round(em_of(D, i, g, k)) for k, g in enumerate(gws)],
               "ps": round(ft_["pstart"], 2), "st": p.get("status", "a"), "mi": int(f(p.get("minutes"))),
               "fo": f(p.get("form")), "g": r2(ft_["xg90"] + ft_["xa90"]), "pt": int(f(p.get("total_points"))),
               "pr": price_trend(D, i)}
        z = [round(D.p0[g].get(i, 0.0) * 100) for g in gws]      # chans att inte spela, i procent
        if any(z):
            row["z"] = z
        if any(v is not None for v in hp):
            row["h"] = [hp, hm]
        if any(win):
            row["w"] = win
        if p.get("news"):
            row["nw"] = p["news"]
        det = D.detail.get(i)
        if det:       # egen modell, nästa omgång: xP per del i ordningen BRK
            br = [round(det.get(k, 0) * det.get("_avail", 1.0), 2) for k in BRK]
            if any(br):
                row["br"] = br
        if i in D.sell:
            row["s"] = D.sell[i]
        if D.ref:
            row["e"] = round(D.ref["eo_next"].get(i, 0) * 100, 1)
        if q:
            row["q"] = [q["p10"], q["med"], q["p90"], round(q["p10plus"], 3)]
        if qh:
            row["qh"] = [qh["p10"], qh["p90"]]
        if D.ptype.get(i):
            row["ty"] = D.ptype[i]
        nb = getattr(D, "newbie", {}).get(i)
        if nb:        # nyförvärv: [första omgången, matcher sedan dess, starter, minuter, förra säsongen i PL]
            row["nf"] = [nb["gw"], nb["matcher"], nb["starter"], nb["minuter"], 1 if nb["forra"] else 0]
        ss = source_stats(D, i)
        if ss:
            row["ss"] = ss
        fcv = getattr(D, "fcat", {}).get(i)
        if fcv:       # FPL Cat per omgång: xP, minuter, startchans, P10, P90 (None = okänt)
            row["fc"] = [[fcv[g].get(k) for k in ("xp", "expected_minutes", "start_chance", "xp_q10", "xp_q90")]
                         if g in fcv else None for g in gws]
        ax = [[None if g not in v.get(i, {}) else round(v[i][g], 1) for g in gws] for _, _, v in alts_]
        if any(x is not None for a_ in ax for x in a_):
            row["ax"] = ax
        pls.append(row)
    fx = {}
    for t in D.teams:
        fx[t] = [[[D.short[o], 1 if h else 0, fx_diff(D, t, o, h, dd)] for (o, h, dd) in D.fix[t][g]] for g in gws]
    plans = {}
    for kind, pl in (getattr(D, "plans", {}) or {"A": plan}).items():
        plans[kind] = {"lbl": PLAN_INFO.get(kind, (kind, ""))[0],
                       "gw": [{"gw": st["gw"], "mv": st["moves"], "ch": st["chip"], "c": st["cap"], "v": st["vice"],
                               "pts": round(st["pts"], 2), "hits": st["hits"], "g": round(st["gain"], 1), "bk": st["bank"], "xi": st["xi"], "bn": st["bench"]} for st in pl]}
    return {"gws": gws, "hg": done, "wk": list(WIN_KEYS), "bank": bank, "ft": ft, "hit": HIT_COST, "maxft": D.max_ft, "lim": D.team_limit,
            "sq": list(D.squad), "teams": {t: D.short[t] for t in D.teams},
            "tname": {t: D.teams[t]["name"] for t in D.teams}, "fx": fx, "pl": pls, "plans": plans,
            "league": D.ref["name"] if D.ref else "",
            "im": [t for t in D.teams if has_img(D, t, "shirt") and has_img(D, t, "gk")],      # lag med riktiga tröjor
            "tc": {t: TEAM_COLORS.get(D.short[t], "#cfd3dc") for t in D.teams},
            "sk": [[n, SRC_SHORT.get(field_info(D).get(k, {}).get("kalla"), "?"),
                    1 if field_info(D).get(k, {}).get("typ") == "beräknad" else 0] for k, n, _ in SS_KEYS],
            "fccr": FC_CREDIT if getattr(D, "fcat_ok", False) else "",
            "nfl": NEW_LABEL, "brk": BRK, "axn": [nm for _, nm, _ in alts_], "axc": alt_credits(D),
            "fcat": fcat_note(D)}


def fcat_note(D):
    """När FPL Cat-modellen kördes, som text för sidan."""
    m_ = getattr(D, "fcat_meta", {}) or {}
    ca = parse_time(m_.get("computed_at") or "")
    if not ca:
        return ""
    return (f"Körd {sv_dag(ca, True)}" + ("" if m_.get("keyed") else ", bara nästa omgång (ingen nyckel)")
            + (", gammal kopia: FPL Cat svarade inte" if m_.get("stale") else "") + ".")


def json_script(obj, id_):
    txt = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    return f'<script type="application/json" id="{id_}">{txt}</script>'


def plan_parts(D, plan, kind, chip_info, bank, ft, cfg, alts):
    """De delar av sidan som beror på planen: veckans drag, kapten, startelva och planen framåt. En gång per risknivå."""
    now = plan[0]
    gw0 = D.gws[0]
    xp0 = D.xp[gw0]
    nh = len(D.gws)
    where = "i ligan" if D.ref else "globalt"
    style_name = PLAN_INFO[kind][0]

    # ---------------------------------------------------------------- varningar
    warn = ""
    soon = [c for c in chip_info if c["expires"]]
    if soon:
        names = ", ".join(f'{CHIP_NAME[c["chip"]]} (senast GW{c["stop"]})' for c in soon)
        warn += f'<div class="wl">Försvinner snart: {esc(names)}.</div>'
    if not cfg.get("_ft_manual") and len(now["moves"]) > 1:
        warn += ('<div class="wl">Fria byten är beräknat. Kolla siffran i appen innan du gör flera byten.</div>')

    # ---------------------------------------------------------------- gör detta nu
    nowx = ""
    nowh = f'<div class="card now" data-enter><div class="lbl">Gör så här · GW{gw0}</div>'
    if now["chip"]:
        nowh += f'<div style="margin:8px 0 2px">{chip_badge(now["chip"])}</div>'
    if D.pending:
        nowh += '<div class="s" style="margin-top:8px;font-weight:700">Redan gjort i appen</div>'
        for t in D.pending:
            nowh += transfer_row(D, t["element_out"], t["element_in"], {t["element_out"]: t["element_out_cost"]}, done=True)
        if getattr(D, "pending_hits", 0):
            nowh += f'<div class="hit">−{HIT_COST * D.pending_hits} redan taget</div>'
        nowh += (f'<div class="when">Fria byten kvar: <b>{ft}</b> · bank {money(bank)}m'
                 + (' · angivna av dig' if any(t.get("manual") for t in D.pending) else "") + '</div>')
    for err in getattr(D, "manual_errors", []):
        nowh += f'<div class="wl">Gjorda byten: {esc(err)}. Skriv som i FPL, t.ex. "Silva (BOU)".</div>'
    if now["moves"]:
        n = len(now["moves"])
        nowh += f'<div class="big">{n} byte{"n" if n > 1 else ""}</div>'
        for o, i in now["moves"]:
            lbl, txt, cls = transfer_timing(D, o, i)
            nowh += transfer_board(D, o, i, D.sell)
            nowh += f'<div class="when"><span class="tag {cls}">{esc(lbl)}</span> {opinion_html(D, o, i)}</div>'
            nowh += why_box([txt] + explain_move(D, plan, o, i) + opinion_text(D, o, i))
        cells = ""
        if not now["chip"]:
            cells += f'<div class="led g"><b>{now["gain"]:+.1f}</b><span>xP-vinst GW{D.gws[0]}–{D.gws[-1]}</span></div>'
        net = now["gain"] - HIT_COST * now["hits"]
        cells += (f'<div class="led{" r" if now["hits"] else ""}"><b{"" if now["hits"] else " class=mutd"}>{"−" + str(HIT_COST * now["hits"]) if now["hits"] else "0"}</b>'
                  f'<span>minuspoäng{f", netto {net:+.1f} xP" if now["hits"] else ""}</span></div>')
        nowh += f'<div class="gainrow">{cells}</div>'
    if D.pending:
        nowx += (f'<div class="wl">Redan gjort: {esc(", ".join(pname(D, t["element_out"]) + " → " + pname(D, t["element_in"]) for t in D.pending))}'
                 + (f' (−{HIT_COST * D.pending_hits} redan taget)' if getattr(D, "pending_hits", 0) else "") + f'. Fria byten kvar: {ft}, bank {money(bank)}m.</div>')
    nowx += "".join(f'<div class="wl">Gjorda byten: {esc(err)}. Skriv som i FPL, t.ex. "Silva (BOU)".</div>' for err in getattr(D, "manual_errors", []))
    for t in price_notes(D, plan):
        nowx += f'<div class="wl">{t}</div>'
        nowh += f'<div class="wl">{t}</div>'
    if not now["moves"] and not now["chip"]:
        nowh += ('<div class="big">Spara bytet</div><div class="s">Inget byte ger tillräckligt just nu. '
                 'Du får ett extra fritt byte nästa omgång.</div>')
        nowh += why_box(explain_step(D, now, alts))
    how = ('På sidan: tryck <b>Uppdatera</b> längst ner → <b>Run workflow</b> och skriv bytena i rutan <b>byten</b>, '
           't.ex. <i>Szoboszlai &gt; Ødegaard, Van Hecke &gt; Muharemović</i>.' if CI else
           'Kör <code>python3 fpl_planer.py</code> (utan snabb) och svara på frågan om gjorda byten, '
           't.ex. <i>Szoboszlai &gt; Ødegaard, Van Hecke &gt; Muharemović</i>.')
    how = (f'<details class="why"><summary>Har du redan gjort byten?</summary><ul class="in"><li>{how}</li>'
           '<li>FPL visar inte byten före deadline, så planeraren vet inte om dem annars. De gäller fram till deadline.</li></ul></details>')
    nowh += warn + how + '</div>'
    nowx = f'<div class="card">{nowx}{warn}{how}</div>'
    em0 = {i: em_of(D, i, gw0, 0) for i in now["squad"]}
    lrows, nb = [], 0
    for i in sorted(now["xi"], key=lambda i: (POS[i], -xp0[i])) + list(now["bench"]):
        if i in now["bench"]:
            nb += POS[i] != 1
            lbl = "MV" if POS[i] == 1 else f"B{nb}"
        else:
            lbl = POS_NAME[POS[i]]
        role = " (C)" if i == now["cap"] else " (V)" if i == now["vice"] else ""
        lrows.append([f'<span class="mut">{lbl}</span>', player_cell(D, i) + esc(role), f"<b>{xp0[i]:.1f}</b>",
                      f"{em0[i]:.0f}", pct(D.feat[i]["pstart"]), pct(D.p0[gw0].get(i, 0))])
    lineup = table(["", "Spelare", "xP", "Min", "Start", "Spelar ej"], lrows, num=(2, 3, 4, 5), cls="stick",
                   row_cls=["bn" if k == 11 else "" for k in range(len(lrows))])
    pitch_html = (f'<h2>Startelvan <small>GW{gw0} · tryck på en spelare</small></h2>'
                  + pitch(D, now["xi"], now["bench"], now["cap"], now["vice"], xp0, em0)
                  + '<div class="note">Under namnet: förväntade minuter och xP. Bänken i den ordning FPL byter in: '
                    'B1 först. Målvakt byts bara mot målvakt.</div>')

    # ---------------------------------------------------------------- plan
    cards = ""
    for k, st in enumerate(plan):
        xp = D.xp[st["gw"]]
        items = ""
        for o, i in st["moves"]:
            items += f'<li><span class="o">{esc(pname(D, o))}</span> <span class="mut">→</span> <span class="i">{esc(pname(D, i))}</span> <span class="mut s">{money(D.cost[i])}</span></li>'
        if not st["moves"] and not st["chip"]:
            items = '<li class="mut">Inget byte – spara</li>'
        if st["hits"]:
            items += f'<li><span class="neg"><b>−{HIT_COST * st["hits"]} poäng</b></span> <span class="mut s">extra byten</span></li>'
        items += f'<li><span class="mut">Kapten</span> <b>{esc(pname(D, st["cap"]))}</b> <span class="mut s">{st["cap_pts"]:.1f} xP</span></li>'
        items += (f'<li class="mut s">Fria byten in: {st["ft_before"]} · Bänk {st["bench_pts"]:.1f} xP · Bank {money(st["bank"])}m</li>')
        team = pitch(D, st["xi"], st["bench"], st["cap"], st["vice"], xp)
        cards += (f'<div class="gw" id="gw{st["gw"]}{kind}"><div class="h"><div><b>GW{st["gw"]}</b><div style="margin-top:4px">{chip_badge(st["chip"])}</div></div>'
                  f'<div class="xp">{st["pts"]:.1f}<small>xP</small></div></div><ul>{items}</ul>'
                  f'<details><summary>Visa laget</summary>{team}</details></div>')
    tiles = ""
    for k, st in enumerate(plan):
        what = CHIP_NAME[st["chip"]] if st["chip"] else (f'{len(st["moves"])} byte{"n" if len(st["moves"]) > 1 else ""}' if st["moves"] else "spara")
        tiles += (f'<a class="tile {CHIP_CLS.get(st["chip"], "")}{" next" if k == 0 else ""}" href="#gw{st["gw"]}{kind}"><b>GW{st["gw"]}</b>'
                  f'<i>{st["pts"]:.0f}<small> xP</small></i><span>{esc(what)}</span></a>')
    plan_html = (f'<h2>Plan {nh} omgångar <small>svep →</small></h2><div class="tl">{tiles}</div><div class="gws">{cards}</div>'
                 f'<div class="note">Totalt {sum(s["pts"] for s in plan):.0f} xP GW{D.gws[0]}–{D.gws[-1]}, minuspoäng inräknade.</div>{alt_paths(D, plan) if kind == "A" else ""}')

    # ---------------------------------------------------------------- kapten
    cands = sorted(now["squad"], key=lambda i: -xp0[i])[:6]
    caps = ""
    for i in cands:
        det = D.detail.get(i, {})
        a = det.get("_avail", 1.0)
        pg = a * (1 - math.exp(-det.get("_xg", 0)))
        pgi = a * (1 - math.exp(-det.get("_xg", 0) - det.get("_xa", 0)))
        mark = "<em>C</em>" if i == now["cap"] else ""
        share = f'<span class="pill">{"Kapten i ligan" if D.ref else "Ägd globalt"} <b>{pct(cap_share(D, i))}</b></span>'
        caps += (f'<div class="cap"><div><div class="nm">{esc(pname(D, i))}{mark}{tags(D, i)}</div>'
                 f'<div class="s mut">{esc(tshort(D, i))} · {esc(fx_inline(D, D.club[i], gw0))}'
                 + (f' · <span style="color:var(--yel)">{esc(cup_text(D, D.club[i], gw0))} innan</span>' if cup_text(D, D.club[i], gw0) else "")
                 + '</div></div>'
                 f'<div class="v">{xp0[i]:.1f}</div>'
                 f'<div class="meta"><span class="pill">Mål <b>{pct(pg)}</b></span><span class="pill">Mål/assist <b>{pct(pgi)}</b></span>'
                 + (f'<span class="pill">10+ <b>{pct(D.unc[gw0][i]["p10plus"])}</b></span>'
                    f'<span class="pill">Golv–tak <b>{D.unc[gw0][i]["p10"]}–{D.unc[gw0][i]["p90"]}</b></span>' if i in D.unc.get(gw0, {}) else "")
                 + f'{share}</div>'
                 '</div>')
    capc = (f'<div class="card capcard"><div class="arms">'
            f'<div class="c"><span class="arm">C</span><b>{esc(pname(D, now["cap"]))}</b><i class="num" data-count="{now["cap_pts"]:.1f}">{now["cap_pts"]:.1f}</i>'
            f'<small>xP · {esc(fx_inline(D, D.club[now["cap"]], gw0))}</small>{span_txt(D, now["cap"], gw0)}</div>'
            f'<div class="v"><span class="arm v">V</span><b>{esc(pname(D, now["vice"]))}</b><i class="num">{xp0[now["vice"]]:.1f}</i>'
            f'<small>xP · {esc(fx_inline(D, D.club[now["vice"]], gw0))}</small>{span_txt(D, now["vice"], gw0)}</div></div>')
    capc += why_box(explain_captain(D, plan, now["cap"], now["vice"]))
    safe = max(now["xi"], key=lambda i: xp0[i])
    if safe != now["cap"]:
        capc += (f'<div class="s mut" style="margin-top:8px">Säkraste kaptenen är <b>{esc(pname(D, safe))}</b> ({xp0[safe]:.1f} xP). '
                 f'Nivån {esc(style_name)} väljer {esc(pname(D, now["cap"]))}, {"kapten hos" if D.ref else "ägd av"} {pct(cap_share(D, now["cap"]))} {where}, '
                 f'för chansen att klättra.</div>')
    capc += "</div>"
    cap_html = (f'<h2>Kapten <small>GW{gw0}</small></h2>{capc}'
                f'<details><summary>Alla kaptenskandidater <small>{len(cands)} st</small></summary><div class="in">{caps}'
                '<div class="note">En kapten som många har ger säkra poäng. En som få har ger chansen att klättra, och risken att tappa.</div></div></details>')

    # ---------------------------------------------------------------- veckans byte på Mitt lag
    if now["moves"]:
        what = ", ".join(f"{pname(D, o)} ut, {pname(D, i)} in" for o, i in now["moves"])
        sub = "Bytet är med i laget ovan" if len(now["moves"]) == 1 else "Bytena är med i laget ovan"
        if now["hits"]:
            sub += f" · −{HIT_COST * now['hits']} poäng"
        val = "" if now["chip"] else f"<i>{nfmt_s(now['gain'])} xP</i>"
    else:
        what, sub, val = "Spara bytet", "Inget byte ger tillräckligt just nu", ""
    if now["chip"]:
        what = f'Spela {CHIP_NAME[now["chip"]]}' + (f": {what}" if now["moves"] else "")
    week = f'<a class="wk" href="#byten"><div><b>{esc(what)}</b><span>{esc(sub)}</span></div>{val}</a>'
    listing = (f'<details><summary>Elva och bänk som lista</summary><div class="in">{lineup}'
               f'<div class="note">Modellens förslag. Min = förväntade minuter GW{gw0}. Start = chans att starta när han är tillgänglig. '
               f'Spelar ej = chans att inte spela alls. Prognoser, inte facit.</div></div></details>')
    return {"now": nowh, "nowx": nowx, "cap": cap_html, "lag": pitch_html, "plan": plan_html, "week": week, "list": listing}


def assist_data(D, plans, chip_info, vals, alts, sim, upd):
    """Underlag för coachen och deadlinekollen: förklaringar, chipvärden, läget i ligan och fel i källorna.
    Allt är sådant planeraren redan räknat ut. Svaren sätts ihop i webbläsaren när du frågar."""
    out = {"kap": {}, "byt": {}, "strat": {}, "alt": [[round(g, 1), o, i] for g, o, i in alts],
           "fel": source_problems(D), "tid": datetime.now(timezone.utc).isoformat(timespec="seconds"), "upd": upd,
           "ftb": bool(D.pending), "chips": [], "kort": {}, "lig": None, "lv": {}}
    for k, pl in plans.items():
        now = pl[0]
        out["kap"][k] = explain_captain(D, pl, now["cap"], now["vice"])
        out["byt"][k] = [[o, i, explain_move(D, pl, o, i), list(transfer_timing(D, o, i)[:2])] for o, i in now["moves"]]
        out["strat"][k] = [dict(x, why=[explain_move(D, pl, o, i)[1:] for o, i in x["mv"]],
                                nar=list(transfer_timing(D, *x["mv"][0])[:2]) if x["mv"] else None)
                           for x in getattr(D, "strat", {}).get(k, [])]
        r = ((sim or {}).get("planer") or {}).get(k)
        if r and sim.get("full"):
            out["lv"][k] = {"vinst": round(r["vinst"], 1), "topp3": round(r["topp3"]), "plats": round(r["plats"], 1)}
    for c in chip_info:
        out["chips"].append({"c": c["chip"], "n": CHIP_NAME[c["chip"]], "fr": c["start"], "till": c["stop"], "gw": c["gw"],
                             "v": None if c["value"] is None else round(c["value"], 1), "bg": c["best_gw"],
                             "bv": None if c["best_val"] is None else round(c["best_val"], 1), "sp": round(c["reserve"], 1),
                             "per": [round(vals[c["chip"]].get(g, 0.0), 1) if c["start"] <= g <= c["stop"] else None for g in D.gws]})
    R = D.ref
    if R and R.get("me"):
        me = R["me"]
        up = sorted((r for r in R["rows"] if r["rank"] < me["rank"]), key=lambda r: r["rank"])
        rc = (sim or {}).get("risk")
        out["lig"] = {"namn": R["name"], "plats": me["rank"], "av": R["n"] + 1 if (sim or {}).get("full") else None,
                      "upp": up[-1]["total"] - me["total"] if up else 0, "led": up[0]["total"] - me["total"] if up and up[0]["rank"] == 1 else None,
                      "kvar": len(D.future), "tip": rc["val"] if rc and sim.get("full") else None,
                      "mal": rc["mal"] if rc else "", "diff": round(rc["diff"], 1) if rc else 0}
    return out


def load_own_log(D):
    """Dina egna lag i klara omgångar (samma FPL-adress som för aktuella laget): kaptenens poäng, bäst i elvan och bänken."""
    gws = [h["event"] for h in D.hist.get("current", []) if D.events.get(h["event"], {}).get("finished") and h["event"] in D.live_all]
    def one(g):
        try:
            return g, fetch(f"entry/{D.entry['id']}/event/{g}/picks/", permanent=True)
        except Exception:
            return g, None
    with ThreadPoolExecutor(6) as ex:
        got = [(g, d) for g, d in ex.map(one, gws) if d and d.get("picks")]
    D.own_log = []
    for g, d in sorted(got, key=lambda t: t[0]):
        tp = lambda i: f(D.live_all[g].get(i, {}).get("total_points"))
        xi = [x["element"] for x in d["picks"] if x.get("multiplier", 0) >= 1]
        cap = next((x for x in d["picks"] if x.get("multiplier", 0) >= 2), None) or next((x for x in d["picks"] if x.get("is_captain")), None)
        if not xi or not cap:
            continue
        best = max(xi, key=tp)
        D.own_log.append({"gw": g, "cap": cap["element"], "cp": tp(cap["element"]), "best": best, "bp": tp(best), "chip": d.get("active_chip"),
                          "bank": sum(tp(x["element"]) for x in d["picks"] if x.get("position", 0) > 11)})
    return D.own_log


def figur(svg, tips, legend="", note=""):
    """Diagram med avläsning: tryck på en omgång så visas siffrorna under diagrammet. tips = [(x, bredd, text)]."""
    H = int(re.search(r'viewBox="0 0 \d+ (\d+)"', svg).group(1))
    hit = "".join(f'<rect class="hit" x="{x:.1f}" y="0" width="{w:.1f}" height="{H}" data-tip="{esc(t)}"><title>{esc(t)}</title></rect>' for x, w, t in tips)
    lg = f'<div class="lg">{legend}</div>' if legend else ""
    return (f'<div class="card fig">{lg}{svg.replace("</svg>", hit + "</svg>")}<div class="rd" aria-live="polite">{esc(tips[-1][2]) if tips else ""}</div>'
            + (f'<div class="note">{note}</div>' if note else "") + '</div>')


def gw_axis(gws, x0, bw, H):
    n = len(gws)
    return "".join(f'<text x="{x0 + (k + .5) * bw:.1f}" y="{H - 4}" class="l">{g}</text>' for k, g in enumerate(gws)
                   if n <= 10 or (k % 3 == 0 and n - 1 - k >= 2) or k == n - 1)


def cols_svg(gws, vals, marks, label, two=False):
    """Staplar per omgång. marks = jämförelsevärde: streck, eller en grå stapel bredvid om two=True."""
    W, H, pad, top = 340, 150, 18, 18
    bw = min((W - 4) / len(gws), 70)
    mx = max([v for v in vals] + [m for m in marks if m is not None] + [1])
    y = lambda v: H - pad - (H - pad - top) * max(v, 0) / mx
    out, best = f'<line x1="0" x2="{W}" y1="{H - pad}" y2="{H - pad}" class="ax"/>', vals.index(max(vals))
    for k, (v, m) in enumerate(zip(vals, marks)):
        x = 2 + k * bw
        if two:
            w = min(bw / 2 - 3, 24)
            c = x + bw / 2
            if m is not None:
                out += (f'<rect x="{c - w - 1:.1f}" y="{y(m):.1f}" width="{w:.1f}" height="{H - pad - y(m):.1f}" rx="3" class="b2"/>'
                        f'<text x="{c - w / 2 - 1:.1f}" y="{y(m) - 4:.1f}" class="v">{m:.0f}</text>')
            out += (f'<rect x="{c + 1:.1f}" y="{y(v):.1f}" width="{w:.1f}" height="{H - pad - y(v):.1f}" rx="3" class="b1"/>'
                    f'<text x="{c + w / 2 + 1:.1f}" y="{y(v) - 4:.1f}" class="v">{v:.0f}</text>')
            continue
        out += f'<rect x="{x + 1:.1f}" y="{y(v):.1f}" width="{bw - 2:.1f}" height="{H - pad - y(v):.1f}" rx="3" class="b1"/>'
        if m is not None:
            out += f'<line x1="{x + 1:.1f}" x2="{x + bw - 1:.1f}" y1="{y(m):.1f}" y2="{y(m):.1f}" class="wh"/>'
        if k in (best, len(vals) - 1):
            out += f'<text x="{x + bw / 2:.1f}" y="{y(max(v, m) if m and m > v and y(v) - y(m) < 16 else v) - 4:.1f}" class="v">{v:.0f}</text>'
    return f'<svg class="chart" viewBox="0 0 {W} {H}" role="img" aria-label="{esc(label)}">{out}{gw_axis(gws, 2, bw, H)}</svg>', bw


LG_DU = '<span><i class="k1"></i>{}</span><span><i class="k2"></i>{}</span>'
LG_2 = '<span><i class="k1"></i>{}</span><span><i class="k3"></i>{}</span>'


def rank_html(D):
    """Rankingen efter varje omgång. Bäst överst."""
    cur = [(h["event"], h["overall_rank"]) for h in D.hist.get("current", []) if h.get("overall_rank")]
    if len(cur) < 2:
        return ""
    W, H, pad, top, x0 = 340, 160, 18, 16, 34
    lo, hi = min(r for _, r in cur), max(r for _, r in cur)
    sp = max(hi - lo, 1)
    lo, hi = max(lo - sp * .08, 1), hi + sp * .08
    bw = (W - x0 - 8) / len(cur)
    y = lambda r: top + (H - pad - top) * (r - lo) / (hi - lo)
    X = lambda k: x0 + (k + .5) * bw
    kort = lambda r: f"{r / 1e6:.1f}M" if r >= 1e6 else f"{r / 1e3:.0f}k" if r >= 1e4 else f"{r:.0f}"
    g = "".join(f'<line x1="{x0}" x2="{W}" y1="{y(v):.1f}" y2="{y(v):.1f}" class="grid"/><text x="{x0 - 5}" y="{y(v) + 4:.1f}" class="yl">{kort(v)}</text>'
                for v in (lo + (hi - lo) * t for t in (.08, .5, .92)))
    best = min(range(len(cur)), key=lambda k: cur[k][1])
    pts = " ".join(f"{X(k):.1f},{y(r):.1f}" for k, (_, r) in enumerate(cur))
    dots = "".join(f'<circle cx="{X(k):.1f}" cy="{y(cur[k][1]):.1f}" r="4.5" class="pt"/>' for k in {best, len(cur) - 1})
    svg = (f'<svg class="chart" viewBox="0 0 {W} {H}" role="img" aria-label="Ranking efter varje omgång">{g}<polyline points="{pts}" class="ln1"/>{dots}'
           f'<text x="{X(best):.1f}" y="{max(y(cur[best][1]) - 8, 10):.1f}" class="v">{kort(cur[best][1])}</text>{gw_axis([c[0] for c in cur], x0, bw, H)}</svg>')
    sv = lambda r: f"{r:,}".replace(",", " ")
    return '<h3>Ranking</h3>' + figur(svg, [(x0 + k * bw, bw, f"GW{e}: plats {sv(r)}") for k, (e, r) in enumerate(cur)],
                                      note=f"Högre upp är bättre. Bäst: plats {sv(cur[best][1])} efter GW{cur[best][0]}. Omgången som pågår räknas när FPL är klar.")


def captain_html(D):
    log = getattr(D, "own_log", None) or []
    if not log:
        return ""
    svg, bw = cols_svg([r["gw"] for r in log], [r["cp"] for r in log], [r["bp"] for r in log], "Kaptenens poäng per omgång mot bäste spelaren i elvan")
    nm = lambda i: pname(D, i) if i in D.players else str(i)
    tips = [(2 + k * bw, bw, f"GW{r['gw']}: {nm(r['cap'])} {r['cp']:.0f} p. Bäst: {nm(r['best'])} {r['bp']:.0f} p") for k, r in enumerate(log)]
    hit = sum(1 for r in log if r["cp"] >= r["bp"])
    snitt = sum(r["cp"] for r in log) / len(log)
    return '<h3>Kaptener</h3>' + figur(svg, tips, LG_DU.format("Din kapten", "Bäst i elvan"),
        f"Kaptenen var bäst i elvan {hit} av {len(log)} omgångar och tog i snitt {snitt:.1f} poäng, före dubbleringen.")


def heltal(v):
    """Heltal med tecken: +4, −4 eller 0."""
    v = round(v)
    return f"+{v}" if v > 0 else f"−{-v}" if v < 0 else "0"


def transfer_chart(D):
    """Dina byten: poäng köpt minus såld, senaste först."""
    log = [r for r in transfer_log(D) if not r["wc"]]
    if not log:
        return ""
    nm = lambda i: esc(pname(D, i)) if i in D.players else str(i)
    mx = max([abs(r["pi"] - r["po"]) for r in log] + [1])
    rows = ""
    for r in list(reversed(log))[:10]:
        v = r["pi"] - r["po"]
        rows += (f'<div class="dv{" m" if v < 0 else ""}"><span>GW{r["gw"]}</span><div><b>{nm(r["out"])} → {nm(r["in"])}</b>'
                 f'<i style="--w:{50 * abs(v) / mx:.0f}%"></i></div><em>{heltal(v)}</em></div>')
    plus, tot = sum(1 for r in log if r["pi"] > r["po"]), sum(r["pi"] - r["po"] for r in log)
    return (f'<h3>Byten</h3><div class="card">{rows}<div class="note">Poäng för den köpta minus den sålda, från bytet tills den köpta såldes eller till nu. '
            f'{plus} av {len(log)} byten har gett plus, totalt {heltal(tot)} poäng före minuspoäng. Byten med Wildcard och Free Hit räknas inte.</div></div>')


def chip_results(D):
    """Vad de använda chipen gav, räknat ur dina egna lag."""
    log = {r["gw"]: r for r in getattr(D, "own_log", None) or []}
    pt = {h["event"]: h["points"] - (h.get("event_transfers_cost") or 0) for h in D.hist.get("current", [])}
    rows = []
    for c in sorted(D.hist.get("chips", []), key=lambda c: c["event"]):
        g, r = c["event"], log.get(c["event"])
        avg = D.events.get(g, {}).get("average_entry_score")
        if c["name"] == "bboost" and r:
            v, t = r["bank"], "poäng från bänken"
        elif c["name"] == "3xc" and r:
            v, t = r["cp"], f"extra poäng av {pname(D, r['cap']) if r['cap'] in D.players else 'kaptenen'}"
        elif g in pt and avg:
            v, t = pt[g] - avg, f"mot snittet i omgången ({pt[g]} mot {avg})"
        else:
            continue
        rows.append(f'<div class="kv2"><div><b>{esc(CHIP_NAME.get(c["name"], c["name"]))}</b><span>GW{g} · {esc(t)}</span></div><em>{heltal(v)}</em></div>')
    if not rows:
        return ""
    return (f'<h3>Använda chips</h3><div class="card">{"".join(rows)}<div class="note">Bench Boost och Triple Captain = de extra poäng chipet gav. '
            'Wildcard och Free Hit går inte att mäta exakt, så där visas omgången mot snittet i FPL.</div></div>')


def squad_dev(D):
    """Spelarnas poäng i de senaste omgångarna."""
    gws = sorted(g for g in D.live_all if g <= D.last_done)[-8:]
    if not gws:
        return ""
    data = {i: [int(f(D.live_all[g].get(i, {}).get("total_points"))) for g in gws] for i in D.squad}
    mx = max([v for d_ in data.values() for v in d_] + [1])
    rows = ""
    for i in sorted(D.squad, key=lambda i: -sum(data[i])):
        bars = "".join(f'<i style="--h:{max(100 * v / mx, 0):.0f}%"{" class=z" if v <= 1 else ""}><u>{v}</u></i>' for v in data[i])
        rows += f'<button type="button" class="sq p-lnk" data-id="{i}"><b>{esc(pname(D, i))}</b><span class="spk" aria-hidden="true">{bars}</span><em>{sum(data[i])}</em></button>'
    return (f'<h3>Spelarnas poäng</h3><div class="card"><div class="sq hd"><b></b><span>GW{gws[0]}–{gws[-1]}</span><em>Summa</em></div>{rows}'
            '<div class="note">Alla i din nuvarande trupp, även omgångar innan du köpte dem. Tryck på ett namn för profilen.</div></div>')


def precision_html(D):
    """Snittmiss per prognos över de senaste omgångarna, kortast stapel är bäst."""
    acc = getattr(D, "accuracy", None) or []
    rows = []
    for k, n in ACC_SOURCES:
        v = [r["mae"][k] for r in acc if r["mae"].get(k) is not None]
        if v:
            rows.append((n, sum(v) / len(v), len(v)))
    if len(rows) < 2:
        return ""
    mx = max(r[1] for r in rows)
    bars = "".join(f'<div class="cb-r w{" on" if n in ("Egen", "Samlad") else ""}"><span>{esc(n)}</span><div class="bar"><i style="--w:{100 * v / mx:.0f}%"></i></div><b>{v:.2f}</b></div>'
                   for n, v, _ in rows)
    olika = len({r[2] for r in rows}) > 1
    return (f'<h3>Prognosernas miss</h3><div class="card">{bars}<div class="note">Genomsnittlig miss i poäng per spelare, kortare är bättre. '
            f'{max(r[2] for r in rows)} omgångar.{" Alla källor finns inte för alla omgångar, så jämförelsen är ungefärlig." if olika else ""}</div></div>')


def season_html(D):
    """Dina poäng per omgång (minuspoängen avdragna) mot snittet i FPL, från din historik."""
    cur = [(h["event"], h["points"] - (h.get("event_transfers_cost") or 0), h) for h in D.hist.get("current", [])]
    if not cur:
        return ""
    avg = {g: D.events.get(g, {}).get("average_entry_score") for g, _, _ in cur}
    svg, bw = cols_svg([g for g, _, _ in cur], [p for _, p, _ in cur], [avg[g] for g, _, _ in cur], "Dina poäng per omgång mot snittet")
    tips = [(2 + k * bw, bw, f"GW{g}: {p} p" + (f", snittet {avg[g]}" if avg[g] else "")) for k, (g, p, _) in enumerate(cur)]
    over = sum(1 for g, pt, _ in cur if avg[g] and pt > avg[g])
    hits = sum(h.get("event_transfers_cost") or 0 for _, _, h in cur)
    bench = sum(h.get("points_on_bench") or 0 for _, _, h in cur)
    return '<h3>Poäng per omgång</h3>' + figur(svg, tips, LG_DU.format("Du", "Snittet i FPL"),
        f"Du har slagit snittet {over} av {len(cur)} omgångar. Minuspoäng i år: {hits}. Poäng kvar på bänken: {bench}.")


def leagues_html(D):
    """Din placering i alla privata ligor du är med i. Bara din egen rad: de andra lagen visas inte."""
    rows = []
    for l in D.entry.get("leagues", {}).get("classic", []):
        if l.get("league_type") != "x" or not l.get("entry_rank"):
            continue
        d_ = (l.get("entry_last_rank") or l["entry_rank"]) - l["entry_rank"]
        rows.append([f'<b>{esc(l["name"])}</b>', f'{l["entry_rank"]} av {l.get("rank_count") or "?"}',
                     f'<span class="{"up" if d_ > 0 else "down"}">{"↑" if d_ > 0 else "↓"} {abs(d_)}</span>' if d_ else "–"])
    if not rows:
        return ""
    return f'<h2>Dina ligor</h2><div class="card">{table(["Liga", "Plats", "Ändring"], rows, num=(1, 2))}</div>'


def advice_track(D):
    """Råden som sparades före deadline jämfört med utfallet, för klara omgångar."""
    out = []
    for g in sorted(D.live_all):
        if g > D.last_done or not D.events.get(g, {}).get("finished"):
            continue
        try:
            with open(os.path.join(HISTORY, f"xp_gw{g}.json"), encoding="utf-8") as fh:
                h = json.load(fh)
        except (OSError, ValueError):
            continue
        xi, cap, bl = h.get("xi") or [], h.get("cap"), h.get("blend") or {}
        if len(xi) != 11 or cap not in xi:
            continue
        pts = {i: f(D.live_all[g].get(i, {}).get("total_points")) for i in xi}
        best = max(xi, key=lambda i: pts[i])
        r = {"gw": g, "xp": sum(f(bl.get(str(i))) for i in xi) + f(bl.get(str(cap))), "p": sum(pts.values()) + pts[cap],
             "cap": cap, "cp": pts[cap], "best": best, "bp": pts[best], "byten": None}
        mv = ((h.get("rad") or {}).get("A") or {}).get("byten")
        if mv:
            tp = lambda i: f(D.live_all[g].get(i, {}).get("total_points"))
            r["byten"] = sum(tp(i) - tp(o) for o, i in mv)
        out.append(r)
    return out


def advice_html(D):
    log = advice_track(D)
    head = '<h2>Väntat mot utfall <small>råden före deadline</small></h2>'
    if not log:
        return head + '<div class="card mut s">Råden sparas från och med nu och jämförs med utfallet när omgången är klar.</div>'
    nm = lambda i: esc(pname(D, i)) if i in D.players else str(i)
    rows = [[f"GW{r['gw']}", f"{r['xp']:.0f}", f"<b>{r['p']:.0f}</b>", f"{nm(r['cap'])} {r['cp']:.0f}", f"{nm(r['best'])} {r['bp']:.0f}",
             "–" if r["byten"] is None else f"{r['byten']:+.0f}"] for r in reversed(log)]
    svg, bw = cols_svg([r["gw"] for r in log], [r["p"] for r in log], [r["xp"] for r in log], "Väntade och verkliga poäng för den föreslagna elvan", two=True)
    tips = [(2 + k * bw, bw, f"GW{r['gw']}: väntat {r['xp']:.0f}, utfall {r['p']:.0f}") for k, r in enumerate(log)]
    note = ("Utfall = poängen för elvan som planeraren föreslog, med dubbla poäng för kaptenen men utan automatiska byten och chips."
            + (f" {len(log)} omgångar är för få för att säga hur bra råden är." if len(log) < 8 else ""))
    return (head + figur(svg, tips, LG_2.format("Utfall", "Väntat"), note)
            + '<details><summary>Kapten och byten per omgång</summary><div class="in">'
            + table(["Omg.", "Väntat", "Utfall", "Kapten (p)", "Bäst i elvan", "Byten"], rows, num=(1, 2, 5), cls="stick")
            + '<div class="note">Byten = poäng för köpta minus sålda samma omgång, sparas från version 5.0.</div></div></details>')


def chip_bars(D, chip_info, vals):
    """Vad varje chip väntas ge per omgång, jämfört med vad det är värt att spara."""
    out = ""
    for c in sorted(chip_info, key=lambda c: (c["gw"] or 99, c["start"])):
        gws = [g for g in D.gws if c["start"] <= g <= c["stop"]]
        if not gws:
            continue
        v = [vals[c["chip"]].get(g, 0.0) for g in gws]
        mx = max([abs(x) for x in v] + [c["reserve"], 1])
        bars = "".join(f'<div class="cb-r{" on" if g == c["gw"] else ""}"><span>GW{g}</span><div class="bar"><i style="--w:{100 * max(x, 0) / mx:.0f}%"></i></div><b>{x:+.1f}</b></div>'
                       for g, x in zip(gws, v))
        if c["reserve"]:
            bars += f'<div class="cb-r sp"><span>Spara</span><div class="bar"><i style="--w:{100 * c["reserve"] / mx:.0f}%"></i></div><b>~{c["reserve"]:.1f}</b></div>'
        out += (f'<div class="card"><div class="cmph"><h3>{CHIP_NAME[c["chip"]]}</h3><span class="s mut">'
                + (f'förslag GW{c["gw"]}' if c["gw"] else "förslag: spara") + f'</span></div>{bars}</div>')
    if not out:
        return ""
    return (out + '<div class="note">Extra poäng mot att inte spela chipet den omgången. Spara = uppskattat värde senare i samma chipfönster, '
            'så ett chip bör spelas först när en omgång ger mer än så.</div>')


def build_report(D, plan, chip_info, vals, bank, ft, cfg, level, alts, sim=None):
    e = D.entry
    gw0 = D.gws[0]
    xp0 = D.xp[gw0]
    nh = len(D.gws)
    plans = {k: v for k, v in (getattr(D, "plans", None) or {"A": plan}).items() if v}
    level = level if level in plans else "A"
    parts = {k: plan_parts(D, plans[k], k, chip_info, bank, ft, cfg, alts) for k in LEVELS if k in plans}
    lv = lambda key: by_level({k: v[key] for k, v in parts.items()})

    # ---------------------------------------------------------------- topp
    rank = e.get("summary_overall_rank") or 0
    rank_s = (f"{rank / 1e6:.2f}M" if rank >= 1e6 else f"{rank / 1000:.0f}k" if rank >= 10000 else str(rank)) if rank else "–"
    kpis = [(money(bank) + "m", "Bank"), (str(ft), ("Fria byten kvar" if D.pending else "Fria byten") + ("" if cfg.get("_ft_manual") or any(t.get("manual") for t in D.pending) else " (ber.)")),
            (by_level({k: f"{plans[k][0]['pts']:.0f}" for k in parts}, "span"), f"xP GW{gw0}")]
    dlt = parse_time(D.deadline)
    dl = sv_dag(dlt, True) if dlt else D.deadline
    left = ""
    if dlt:
        sec = (dlt - datetime.now(timezone.utc)).total_seconds()
        left = f'<b class="cd" data-cd>{clock_html(sec)}</b>'
    name = e.get("name", "Mitt lag")
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    upd_url = f"https://github.com/{repo}/actions/workflows/fpl.yml" if re.fullmatch(r"[\w.-]+/[\w.-]+", repo) else ""
    upd = f'<p><a class="btn ghost" href="{esc(upd_url)}">Uppdatera</a></p>' if upd_url else ""
    top = (f'<header class="top"><div class="top-in"><div><h1>{esc(name)}</h1>'
           f'<div class="clock" data-dl="{esc(D.deadline)}">GW{gw0} · {esc(dl)} · {left}</div></div><button type="button" class="upd jsonly" id="dlk" aria-haspopup="dialog">Deadlinekoll</button></div></header>')
    kpi_html = ('<div class="card big3">' + "".join(f'<div><b>{v}</b><span>{esc(l)}</span></div>' for v, l in kpis) + '</div>')

    alt_rows = []
    for g, o, i in alts:
        row = [f'<span class="neg">{esc(pname(D, o))}</span>',
               f"<b>{esc(pname(D, i))}</b>{tags(D, i)}<span class='s mut'>{esc(tshort(D, i))} · {money(D.cost[i])}</span>",
               signed(g)]
        if D.ref:
            row.append(pct(D.ref["eo_next"].get(i, 0)))
        row.append(f"{D.glob_own[i] * 100:.1f}%")
        alt_rows.append(row)
    heads = ["Ut", "In", "xP"] + (["EO liga"] if D.ref else []) + ["Ägd"]
    alt_html = (table(heads, alt_rows, num=tuple(range(2, len(heads)))) if alt_rows
                else "<div class='mut s'>Inga lönsamma byten ryms i budgeten.</div>")
    alt_html += f"<div class='note'>Bästa enskilda byten med pengarna du har. xP över {nh} omgångar. Senare omgångar räknas lite lägre här, så talen är mindre än i förslaget överst. Låg EO = du kan klättra på honom.</div>"
    alt_details = f'<details><summary>Andra bra byten <small>{len(alts)} st</small></summary><div class="in">{alt_html}</div></details>'

    # ---------------------------------------------------------------- liga
    league_html = ""
    if D.ref:
        R = D.ref
        me = R.get("me")
        P = sim_parts(D, sim)
        simt = {t["entry"]: t for t in (sim or {}).get("teams", [])}
        lst = R["rows"]
        if me and len(lst) > 20:
            k = next(n for n, r in enumerate(lst) if r["entry"] == me["entry"])
            if k > 8 and lst[0]["rank"] == 1:
                lst = lst[:3] + [None] + lst[k - 4:k + 5]
            else:
                lst = lst[max(0, k - 6):k + 7]
        elif len(lst) > 20:
            lst = lst[:12]
        mxw = max([t["vinst"] for t in simt.values()] + [1])
        rows = '<div class="lt-h"><span>#</span><span>Lag</span><span>Poäng</span><span>Vinst</span></div>'
        for r in lst:
            if r is None:
                rows += '<div class="lt-gap">…</div>'
                continue
            mine = bool(me and r["entry"] == me["entry"])
            cp = pname(D, r["_cap"]) if r.get("_cap") in D.players else "–"
            gap = (r["total"] - me["total"]) if me else 0
            t = simt.get(r["entry"])
            win = (f'<b>{t["vinst"]:.0f}%</b><div class="bar"><i style="--w:{100 * t["vinst"] / mxw:.0f}%"></i></div>' if t else "<b>–</b>")
            more = (f'<div class="lt-more"><span>Topp 3 <b>{t["topp3"]:.0f}%</b></span><span>Snittplats <b>{t["snittplats"]:.1f}</b></span>'
                    + ("" if mine else f'<span>Du slutar före <b>{t["fore"]:.0f}%</b></span>') + "</div>") if t else ""
            rows += (f'<details class="lt{" me" if mine else ""}"><summary><span class="lp">{r["rank"]}</span>'
                     f'<span class="ln"><b>{esc(r["entry_name"])}</b><small>{esc(r["player_name"])} · C: {esc(cp)}</small></span>'
                     f'<span class="lpt"><b>{r["total"]}</b><small>{"" if mine or not me else f"{gap:+d}"}</small></span>'
                     f'<span class="lw">{win}</span></summary>{more}</details>')
        table_html = (f'<h2>Tabellen <small>tryck på ett lag</small></h2><div class="card ltable">{rows}</div>'
                      f'<div class="note">C = rivalens kapten i den pågående omgången (GW{D.pick_gw}). Vinst = chans att vinna ligan i simuleringen.</div>')

        def plist(ids, sign):
            out = ""
            for i in ids:
                eo = R["eo_next"].get(i, 0)
                rel = D.xp_h[i] * (1 - eo) if sign > 0 else -D.xp_h[i] * eo
                out += (f'<div class="it"><div>{player_cell(D, i)}</div><div class="r"><b>{signed(rel)}</b>'
                        f'<div class="s mut">EO {pct(eo)} · {D.xp_h[i]:.1f} xP</div></div></div>')
            return out or "<div class='mut s'>Inga.</div>"
        threats = sorted([i for i in D.players if i not in D.squad and R["eo_next"].get(i, 0) >= 0.3], key=lambda i: -D.xp_h[i] * R["eo_next"][i])
        weapons = sorted(D.squad, key=lambda i: R["eo_next"].get(i, 0))
        hot = (f'<h2>Hot <small>motståndarna har dem, inte du</small></h2><div class="card list">{plist(threats[:8], -1)}</div>'
               f'<h2>Dina vapen <small>få motståndare har dem</small></h2><div class="card list">{plist(weapons[:6], 1)}</div>'
               '<div class="note">EO = effektivt ägande i startelvan, kapten räknas dubbelt. Siffran till höger är poäng du tar in (+) '
               f'eller riskerar att tappa (−) mot ligan över {nh} omgångar.</div>')
        chips_l = ""
        if R["chips"]:
            chips_l = ('<h2>Chips i ligan</h2><div class="card">'
                       + esc(", ".join(f"{CHIP_NAME.get(k, k)} ×{v}" for k, v in R["chips"].items()))
                       + f'<div class="note">Använda förra omgången (GW{D.pick_gw}).</div></div>')
        league_html = (f'<h2>{esc(R["name"])} <small>{R["n"]} lag</small></h2>{P["summary"]}{table_html}'
                       f'{P["caps"]}{P["diffs"]}{hot}{chips_l}{P["note"]}')
    else:
        league_html = '<div class="card mut">Ingen liga vald. Välj en med python3 fpl_planer.py (utan snabb).</div>'

    # ---------------------------------------------------------------- difs
    budget = {pos: bank + max([D.sell[i] for i in D.squad if POS[i] == pos] or [0]) for pos in POS_NAME}
    dif_html = ""
    for pos in (1, 2, 3, 4):
        lst = [i for i in D.players if POS[i] == pos and i not in D.squad and D.players[i].get("status") in ("a", "d")
               and D.glob_own[i] * 100 < DIF_GLOBAL and eo_of(D, i) < DIF_LEAGUE and D.feat[i]["pstart"] >= 0.5]
        lst.sort(key=lambda i: -D.xp_h[i])
        rows = []
        for i in lst[:8]:
            afford = "✓" if D.cost[i] <= budget[pos] else ""
            rows.append([player_cell(D, i), f"{D.glob_own[i] * 100:.1f}%"] + ([pct(eo_of(D, i))] if D.ref else [])
                        + ([pct(D.sp_eo.get(i, 0.0))] if D.sp_eo else [])
                        + [f"<b>{D.xp_h[i]:.1f}</b>", f"{xp0[i]:.1f}", afford])
        heads = ["Spelare", "Ägd"] + (["EO liga"] if D.ref else []) + (["EO topp"] if D.sp_eo else []) + ["xP", f"GW{gw0}", "Råd"]
        body = table(heads, rows, num=tuple(range(1, len(heads)))) if rows else "<div class='mut s'>Inga som passar just nu.</div>"
        dif_html += f'<div class="pp pp{pos}"><div class="card">{body}</div></div>'
    ref_txt = f'jämfört med {D.ref["n"]} lag i {esc(D.ref["name"])}' if D.ref else "jämfört med alla FPL-lag"
    dif_html = (f'<h2>Difs <small>att klättra med</small></h2>{dif_html}'
                f'<div class="note">Ägande {ref_txt}. Dif = ägs av färre än {DIF_GLOBAL:.0f}% och under {DIF_LEAGUE * 100:.0f}% EO i ligan, '
                'och startar oftast. Råd ✓ = går att köpa med banken plus din dyraste spelare på positionen.'
                + (f' EO topp = effektivt ägande bland topplagen enligt SquadPilot ({esc(D.sp_eo_gen)}).' if D.sp_eo else "")
                + '</div>')

    # ---------------------------------------------------------------- chips
    rows = ""
    mxv = max([abs(c["value"] or 0) for c in chip_info] + [abs(c["best_val"] or 0) for c in chip_info] + [1])
    for c in sorted(chip_info, key=lambda c: (c["gw"] or 99, c["start"])):
        win = f"Gäller GW{c['start']}–{c['stop']}"
        if c["gw"]:
            when, val, v = f'GW{c["gw"]}', f'+{c["value"]:.1f} xP', c["value"]
        elif c["best_gw"]:
            when, val, v = "Spara", f'bäst GW{c["best_gw"]}: +{c["best_val"]:.1f}', c["best_val"]
        else:
            when, val, v = "Senare", "utanför planen", 0
        alt = []
        if c.get("best_gw"):
            alt.append(f'bäst GW{c["best_gw"]} +{c["best_val"]:.1f}')
        if c.get("second_gw"):
            alt.append(f'näst bäst GW{c["second_gw"]} +{c["second_val"]:.1f}')
        opp = (f' · spara: ~{c["reserve"]:.1f} · netto {c["net"]:+.1f}' if c.get("net") is not None and c["reserve"]
               else (" · går ut, inget att spara till" if c["gw"] and c["expires"] else ""))
        rows += (f'<div class="ch"><div style="flex:1;min-width:0">{chip_badge(c["chip"])}<div class="s mut" style="margin-top:5px">{win}</div>'
                 f'<div class="s mut">{esc(" · ".join(alt))}{esc(opp)}</div>'
                 f'<div class="bar"><i style="--w:{int(100 * abs(v or 0) / mxv)}%"></i></div></div>'
                 f'<div class="r"><b>{when}</b><div class="s mut">{val}</div></div></div>')
    if not rows:
        rows = '<div class="mut">Inga chips kvar.</div>'
    used = ", ".join(f'{CHIP_NAME.get(c["name"], c["name"])} GW{c["event"]}' for c in D.chips_used) or "inga"
    vt = table(["Chip"] + [f"GW{g}" for g in D.gws],
               [[CHIP_NAME[ch]] + [f"{vals[ch].get(g, 0):.1f}" for g in D.gws] for ch in CHIP_NAME], num=tuple(range(1, nh + 1)), cls="stick")
    srows = []
    for gw in D.future:
        n = [len(D.fix[t][gw]) for t in D.teams]
        blank, double = sum(1 for x in n if x == 0), sum(1 for x in n if x >= 2)
        if blank or double:
            mine = sum(1 for i in D.squad if len(D.fix[D.club[i]][gw]) == 0)
            mine2 = sum(1 for i in D.squad if len(D.fix[D.club[i]][gw]) >= 2)
            srows.append([f"GW{gw}", str(blank), str(double), f"{mine} / {mine2}"])
    season = (table(["Omgång", "Utan match", "2 matcher", "Dina (blank/dubbel)"], srows, num=(1, 2, 3)) if srows
              else '<div class="mut s">Inga blank- eller dubbelomgångar inlagda ännu.</div>')
    uns = sum(D.unscheduled.values()) // 2
    if uns:
        season += f'<div class="note">{uns} matcher saknar datum – de blir ofta dubbelomgångar senare.</div>'
    pri = getattr(D, "sp_priors", {}) or {}
    def top_share(key):
        v = sorted(((int(g), f(x)) for g, x in (pri.get(key) or {}).items() if str(g).isdigit() and int(g) >= D.next_gw),
                   key=lambda t: -t[1])[:3]
        return ", ".join(f"GW{g} ({x * 100:.0f} %)" for g, x in sorted(v) if x >= 0.05)
    hist_txt = ""
    if any(c["start"] >= 20 for c in chip_info) and (top_share("blank_share") or top_share("double_share")):
        hist_txt = ('<div class="note">Brukar bli blank: ' + (top_share("blank_share") or "–")
                    + '. Brukar bli dubbel: ' + (top_share("double_share") or "–")
                    + '. Andel av de senaste säsongerna (SquadPilot). Spara Free Hit och Bench Boost till sådana omgångar.</div>')
    chip_html = (f'<h2>Chips <small>spela eller vänta</small></h2>{chip_bars(D, chip_info, vals)}<details><summary>Alla chips i korthet</summary><div class="in">{rows}</div></details><div class="note">Redan använda: {esc(used)}.</div>{hist_txt}'
                 f'<details><summary>Chipvärde per omgång</summary><div class="in">{vt}<div class="note">Extra xP mot att inte spela chipet den omgången. '
                 f'Bench Boost = bänkens poäng utöver det som ändå kommer via automatiska byten. Triple Captain = kaptenens extra poäng '
                 f'(vicekaptenen om kaptenen inte spelar). Spara = uppskattat värde senare i samma chipfönster (chips från olika fönster '
                 f'räknas var för sig).</div></div></details>'
                 f'<details><summary>Blank- och dubbelomgångar</summary><div class="in">{season}</div></details>')
    soon_c = [c for c in chip_info if (c["gw"] and c["gw"] <= D.gws[min(2, nh - 1)]) or c["expires"]]
    chip_soon = ""
    if soon_c:
        items = ""
        for c in soon_c:
            when = f'GW{c["gw"]}' if c["gw"] else f'går ut efter GW{c["stop"]}'
            val = f'<i>+{c["value"]:.1f}<small> xP</small></i>' if c["gw"] else ""
            items += f'<div class="ctile {CHIP_CLS[c["chip"]]}"><b>{CHIP_NAME[c["chip"]]}</b><span>{esc(when)}</span>{val}</div>'
        chip_soon = f'<h2>Chip</h2><div class="ctiles">{items}</div>'

    # ---------------------------------------------------------------- matcher
    grid = "<div></div>" + "".join(f'<div class="hd">{g}</div>' for g in D.gws) + '<div class="hd">Σ</div>'
    for i in sorted(D.squad, key=lambda i: (POS[i], -D.cost[i])):
        grid += f'<div class="nm">{esc(pname(D, i))}<small>{badge(D, CLUB[i])}{POS_NAME[POS[i]]} · {money(D.sell[i])}</small></div>'
        grid += "".join(fx_cell(D, D.club[i], g, D.xp[g][i]) for g in D.gws)
        grid += f'<div class="sum">{D.xp_h[i]:.0f}</div>'
    squad_fx = f'<div class="fxt" style="--n:{nh};grid-template-columns:minmax(84px,1.35fr) repeat({nh},minmax(0,1fr)) 26px">{grid}</div>'
    trows = []
    for t in D.teams:
        lf = sum(sum(x[0] for x in D.team_lam[t][g]) for g in D.gws)
        cs = sum(sum(math.exp(-x[1]) for x in D.team_lam[t][g]) for g in D.gws)
        trows.append((lf, cs, t))

    def team_grid(order, key_lbl, key_idx):
        gr = "<div></div>" + "".join(f'<div class="hd">{g}</div>' for g in D.gws) + f'<div class="hd">{key_lbl}</div>'
        for r in order:
            t = r[2]
            gr += f'<div class="nm">{badge(D, t)}{esc(D.teams[t]["name"])}</div>' + "".join(fx_cell(D, t, g) for g in D.gws)
            gr += f'<div class="sum">{r[key_idx]:.1f}</div>'
        return f'<div class="fxt" style="grid-template-columns:minmax(84px,1.35fr) repeat({nh},minmax(0,1fr)) 30px">{gr}</div>'
    cup_rows = ""
    for g in D.gws:
        for t in sorted(D.teams, key=lambda t: D.teams[t]["name"]):
            txt = cup_text(D, t, g)
            if txt:
                mine = sum(1 for i in D.squad if D.club[i] == t)
                cup_rows += (f'<div class="it"><div><b>GW{g} · {esc(D.teams[t]["name"])}</b><span class="s mut" style="display:block">{esc(txt)}</span></div>'
                             f'<div class="r s mut">{f"{mine} i ditt lag" if mine else ""}</div></div>')
    cup_list = (f'<details><summary>Cup- och Europamatcher <small>rotationsrisk</small></summary><div class="in list">{cup_rows}'
                '<div class="note">Från FPL Core Insights (github.com/olbauday/FPL-Core-Insights). Matcher syns när lottningen är klar.</div></div></details>'
                if cup_rows else "")
    my_fx = (f'<h3>Dina spelares matcher <small>GW{D.gws[0]}–{D.gws[-1]}</small></h3>'
             f'<div class="card">{squad_fx}<div class="note">VERSALER = hemma. Siffran = xP. Färg = egen svårighet från lagens xG. '
             f'Gul kant = laget spelar cup- eller Europamatch högst {CUP_DAYS} dagar innan (rotationsrisk).</div></div>')
    fx_html = (f'<h2>Matcher <small>GW{D.gws[0]}–{D.gws[-1]}</small></h2>{cup_list}'
               f'<details><summary>Alla lag – bäst för anfall <small>förv. mål</small></summary><div class="in">{team_grid(sorted(trows, key=lambda r: -r[0]), "Mål", 0)}</div></details>'
               f'<details><summary>Alla lag – bäst för försvar <small>nollor</small></summary><div class="in">{team_grid(sorted(trows, key=lambda r: -r[1]), "CS", 1)}</div></details>')

    # ---------------------------------------------------------------- statistik
    stat_html = ""
    sp0 = (getattr(D, "sp", {}) or {}).get(gw0, {})
    for pos in (1, 2, 3, 4):
        heads, rows = stat_rows(D, pos, gw0, xp0, sp0)
        stat_html += (f'<div class="pp pp{pos}"><div class="card">'
                      + table(heads, rows, num=tuple(range(1, len(heads) - 2)), cls="stick", extra=tuple(range(5, len(heads))))
                      + "</div></div>")
        if pos == 4:
            stat_html = f'<h2>Statistik <small>topp 15 · xP {nh} omg.</small></h2>' + stat_html
    stat_html += ('<div class="note">Siffrorna under xP är golv och tak för perioden (P10–P90): 8 av 10 utfall väntas hamna '
                  'där. 10+ = chans till minst 10 poäng nästa omgång. Typ: Säker = minst 2 p med 85 % chans, Tak = minst 6 % '
                  'chans till 10+, Chansning = under 75 % chans till 2+ men minst 4 % till 10+. Prognoser, inte facit.</div>')
    stat_tables, stat_html = stat_html, ""
    val = [i for i in D.players if D.players[i].get("status") in ("a", "d") and D.feat[i]["pstart"] >= 0.6]
    val.sort(key=lambda i: -D.xp_h[i] / (D.cost[i] / 10))
    vrows = [[player_cell(D, i), f"<b>{D.xp_h[i] / (D.cost[i] / 10):.2f}</b>", f"{D.xp_h[i]:.1f}"] for i in val[:12]]
    stat_html += f'<details><summary>Mest poäng per miljon <small>ordinarie</small></summary><div class="in">{table(["Spelare", "xP/£", "xP"], vrows, num=(1, 2))}</div></details>'
    if D.core_ok:
        gks = [i for i in D.players if POS[i] == 1 and core_rates(D, i) and core_rates(D, i)["min"] >= 450]
        gks.sort(key=lambda i: -core_rates(D, i)["gp"])
        grows = [[player_cell(D, i), f"<b>{core_rates(D, i)['gp']:+.1f}</b>", f"{core_rates(D, i)['gp90']:+.2f}",
                  f"{D.feat[i]['saves90']:.1f}"] for i in gks[:12]]
        stat_html += ('<details><summary>Målvakter: räddade mål över förväntat <small>säsong</small></summary><div class="in">'
                      + table(["Målvakt", "Mål", "Per 90", "Rädd/90"], grows, num=(1, 2, 3))
                      + '<div class="note">Insläppta mål jämfört med vad skottens kvalitet (xGOT) borde ge. Plus = bättre än väntat.</div></div></details>')
        srows = sorted(D.teams, key=lambda t: -D.team_setxg.get(t, 0))
        srows = [[f"{badge(D, t)}{esc(D.teams[t]['name'])}", f"<b>{D.team_setxg[t]:.2f}</b>", f"{D.team_pen.get(t, 0):.2f}"] for t in srows[:10]]
        stat_html += ('<details><summary>Fasta situationer per lag <small>xG per match</small></summary><div class="in">'
                      + table(["Lag", "Fasta xG", "Straffar"], srows, num=(1, 2))
                      + '<div class="note">Bra för försvarare som tar hörnor eller nickar in dem.</div></div></details>')
    stat_tables += ('<div class="note">Start = chans att starta. DC = andel starter med defensiva bidrag över tröskeln (+2 p). '
                 + ('xGChain = xG i alla anfall spelaren var med i, xGBuild = samma utan skott och sista passning (Understat). ' if D.us_ok else '')
                 + 'Pris ↑/↓ = trolig prisändring i natt (nettoköp i förhållande till antal ägare). Netto = köpt minus sålt denna omgång i tusental. Kolumnen Spelare står still när du sveper.</div>')
    ts = getattr(D, "team_stats", {}) or {}
    if ts:
        def tv(t, k, w="6"):
            v = ts.get(t, {}).get(w, {}).get("snitt", {}).get(k)
            return v
        def tcell(v, d=2):
            return "–" if v is None else f"{v:.{d}f}"
        order_t = sorted(ts, key=lambda t: -((tv(t, "for_expected_goals_xg") or 0) - (tv(t, "mot_expected_goals_xg") or 0)))
        trows = []
        for t in order_t:
            cs = tv(t, "nolla")
            trows.append([f"{badge(D, t)}{esc(D.short[t])}", f"<b>{tcell(tv(t, 'for_expected_goals_xg'))}</b>",
                          tcell(tv(t, "mot_expected_goals_xg")), tcell(tv(t, "for_non_penalty_xg")), tcell(tv(t, "mot_non_penalty_xg")),
                          tcell(tv(t, "for_total_shots"), 1), tcell(tv(t, "mot_total_shots"), 1), tcell(tv(t, "for_big_chances"), 1),
                          tcell(tv(t, "mot_big_chances"), 1), tcell(tv(t, "for_touches_in_opposition_box"), 0),
                          tcell(tv(t, "mal_for"), 1), tcell(tv(t, "mal_mot"), 1), pct(cs) if cs is not None else "–",
                          pct(tv(t, "nolla", "säsong")) if tv(t, "nolla", "säsong") is not None else "–"])
        stat_html += ('<details><summary>Lagstatistik <small>snitt per match, senaste 6</small></summary><div class="in">'
                      + table(["Lag", "xG", "xGA", "npxG", "npxGA", "Skott", "Skott emot", "Stora ch.", "Stora ch. emot",
                               "Box", "Mål", "Insl.", "Nolla 6", "Nolla säs."], trows,
                              num=tuple(range(1, 14)), cls="stick")
                      + '<div class="note">Mål, insläppta och nollor: FPL. xG, npxG, skott, stora chanser och touches i boxen: '
                        'FPL-Core-Insights (för och emot). Saknas ett värde i en match räknas den inte in. Sorterat på xG minus xGA. '
                        'Påverkar inte xP: lagstyrkan i modellen räknas som förut.</div></div></details>')
    alts_ = alt_models(D)
    if alts_:
        arw = []
        for i in sorted(D.squad, key=lambda i: (POS[i], -D.xp[D.gws[0]][i])):
            cells = [player_cell(D, i), f"<b>{D.xp[D.gws[0]][i]:.1f}</b>"]
            for _, _, v in alts_:
                x = v.get(i, {}).get(D.gws[0])
                cells.append("–" if x is None else f"{x:.1f}")
            cells.append(f"<b>{D.xp_h[i]:.1f}</b>")
            arw.append(cells)
        ah = ["Spelare", f"Samlad GW{D.gws[0]}"] + [nm for _, nm, _ in alts_] + [f"Samlad GW{D.gws[0]}–{D.gws[-1]}"]
        stat_html += ('<details><summary>Din trupp: alla modeller <small>xP</small></summary><div class="in">'
                      + table(ah, arw, num=tuple(range(1, len(ah))), cls="stick")
                      + '<div class="note">Alla modeller för nästa omgång, sist samlad xP för hela perioden. '
                        f'Samlad xP väger ihop modellerna och styr planen. {alt_credits(D)}.</div></div></details>')
    stat_html = f'<h2>Lag och spelare <small>säsong</small></h2>{stat_html}'

    # ---------------------------------------------------------------- ditt lag
    flags = ""
    for i in D.squad:
        p = D.players[i]
        net = p.get("transfers_in_event", 0) - p.get("transfers_out_event", 0)
        issues = []
        if p.get("status") != "a":
            issues.append(esc(p.get("news") or p.get("status")))
        if D.feat[i]["pstart"] < 0.6:
            issues.append(f"startar bara {pct(D.feat[i]['pstart'])} av matcherna")
        for g in D.gws[:2]:
            txt = cup_text(D, D.club[i], g)
            if txt:
                issues.append(f"GW{g}: {esc(txt)} innan ligamatchen – rotationsrisk")
        tr = price_trend(D, i)
        if tr < 0:
            issues.append(f"priset väntas sjunka i natt ({net / 1000:+.0f}k netto) – säljpris {money(D.sell[i])}")
        elif tr > 0:
            issues.append(f"priset väntas stiga i natt ({net / 1000:+.0f}k netto)")
        yr = D.yc_risk.get(i)
        if yr:
            issues.append(f"{yr['yc']} gula kort – ett till före lagets match {yr['cut']} ger {yr['ban']} matchs avstängning "
                          f"(risk {pct(yr['p'])} inom planen)")
        if i in getattr(D, "euro", {}):
            issues.append(f'<span class="tag t-warn">Europa i veckan</span> {D.euro[i]} min i Europa högst 3 dagar före ligamatchen')
        dis = sp_disagree(D, i, gw0)
        if dis:
            issues.append(f'<span class="tag t-mut">Oeniga</span> {esc(dis)}')
        if issues:
            flags += f'<div class="it"><div>{player_cell(D, i)}<div class="s" style="margin-top:4px">{"<br>".join(issues)}</div></div></div>'
    flags = f'<div class="card list">{flags}</div>' if flags else '<div class="card mut">Inget att anmärka.</div>'
    keys = BRK
    brow = []
    for i in sorted(D.squad, key=lambda i: -xp0[i]):
        det = D.detail.get(i, {})
        a = det.get("_avail", 1.0)
        brow.append([f"<b>{esc(pname(D, i))}</b>", f"<b>{D.xp_ours[gw0].get(i, 0):.1f}</b>"] + [f"{det.get(k, 0) * a:.1f}" for k in keys])
    breakdown = table(["Spelare", "xP"] + [k.capitalize() for k in keys], brow, num=tuple(range(1, len(keys) + 2)), cls="stick")
    acc = getattr(D, "accuracy", [])
    if acc:
        srcs = [(k, n) for k, n in ACC_SOURCES if any(r["mae"].get(k) is not None for r in acc)]
        def cell(r, k):
            v = r["mae"].get(k)
            if v is None:
                return "–"
            best = min(x for x in r["mae"].values() if x is not None)
            return f"<b>{v:.2f}</b>" if v == best else f"{v:.2f}"
        arows = [[f"GW{r['gw']}"] + [cell(r, k) for k, _ in srcs]
                 + [f"{r['rho']['ours']:.2f}" if r["rho"].get("ours") is not None else "–",
                    signed(r["bias"], 2) if r.get("bias") is not None else "–",
                    (f"{r['team_xp']:.0f} / {r['team_act']}" if r.get("team_xp") is not None and r.get("team_act") is not None else "–"),
                    f"{r['brier_0min']:.3f}" if r.get("brier_0min") is not None else "–"]
                 for r in acc]
        avg = []
        for k, _ in srcs:
            v = [r["mae"][k] for r in acc if r["mae"].get(k) is not None]
            avg.append(f"<b>{sum(v) / len(v):.2f}</b>" if v else "–")
        arows.append(["Snitt"] + avg + ["", "", "", ""])
        wtxt = (f" SquadPilot väger nu {getattr(D, 'sp_weight', SP_W) * 100:.0f} % i xP (1/fel², mellan 20 och 70 %)."
                if getattr(D, "sp", None) else "")
        acc_html = (table(["Omg."] + [n for _, n in srcs] + ["Rang", "Snittfel", "Lag xP/verkl.", "0 min (Brier)"], arows,
                          num=tuple(range(1, len(srcs) + 5)), cls="stick")
                    + '<div class="note">Siffrorna = genomsnittlig miss i poäng per spelare med en prognos, även de som fick 0 minuter '
                      '(lägre är bättre, bäst i fet stil). 0 min = hur väl chansen att inte spela stämde (Brier, lägre är bättre). '
                      'Förra omg. = poängen från omgången innan, en enkel jämförelse. Rang = hur väl egen modell rangordnade de 100 med högst xP '
                      '(1 = perfekt, 0 = slump). Snittfel över 0 = modellen var för försiktig, under 0 = för optimistisk.' + wtxt + '</div>')
    else:
        acc_html = ('<div class="mut s">Samlar data. Varje körning sparar modellens xP i mappen history; '
                    'när omgången är spelad jämförs de med verkliga poäng här.</div>')
    acc_block = (f'<h2>Modellens träffsäkerhet <small>{f"senaste {len(acc)} omg." if acc else "samlar data"}</small></h2>'
                 f'<div class="card">{acc_html}</div>')
    gwp = next((r for r in D.hist.get("current", []) if r["event"] == D.pick_gw), {})
    last = f" · GW{D.pick_gw}: {gwp['points']}" if gwp.get("points") is not None else ""
    summary = (f'<div class="card big3"><div><b>{rank_s}</b><span>Ranking</span></div>'
               f'<div><b>{e.get("summary_overall_points", 0)}</b><span>Poäng{last}</span></div>'
               f'<div><b>{money(D.value)}m</b><span>Lagvärde</span></div></div>')
    seg = "".join(f'<input type="radio" name="pos" id="pos{k}" class="segin"{" checked" if k == 3 else ""}>' for k in (1, 2, 3, 4))
    seg += ('<div class="seg" role="radiogroup" aria-label="Position">'
            + "".join(f'<label for="pos{k}">{POS_NAME[k]}</label>' for k in (1, 2, 3, 4)) + "</div>")

    # ---------------------------------------------------------------- översikt: bara det viktigaste
    probs = source_problems(D)
    # bara det som påverkar planen står överst. Valfria källor nämns med en rad längst ner.
    big = [x for x in probs if x.startswith(("FPL API", "FPL-Core-Insights", "steget"))]
    small = [x.split(":")[0] for x in probs if x not in big]
    src_warn = (f'<div class="warn">{esc("; ".join(big))}. Planen räknas med det som finns. '
                f'<a href="#a-src">Se Analys → Källor</a>.</div>' if big else "")
    src_note = (f'<div class="note">Saknas just nu: {esc(", ".join(small))}. Planen räknas utan. <a href="#a-src">Källor</a></div>' if small else "")
    inj = ""
    for i in sorted(D.squad, key=lambda i: -D.p0[gw0].get(i, 0)):
        p = D.players[i]
        q = D.p0[gw0].get(i, 0)
        yr = D.yc_risk.get(i)
        if q < 0.25 and p.get("status", "a") in ("a", "d"):       # gula kort och små tveksamheter står under Laget
            continue
        why = esc(p.get("news") or "") or ("startar sällan" if q >= 0.3 else "")
        if yr:
            why += (" · " if why else "") + f"{yr['yc']} gula kort, avstängning vid ett till"
        play = 1 - q
        lvl = "g" if play >= 0.75 else "" if play >= 0.5 else "r"
        inj += (f'<div class="it"><div>{player_cell(D, i)}<span class="s mut" style="display:block">{why}</span></div>'
                f'<div class="r"><div class="odds led {lvl}"><b>{pct(play)}</b></div><div class="s mut">chans att spela</div></div></div>')
    inj_html = (f'<h2>Läkarrummet <small>skador och avstängningar · GW{gw0}</small></h2>'
                + (f'<div class="card list">{inj}</div>' if inj else '<div class="card mut">Inga skador eller avstängningar i laget.</div>'))
    # Mitt lag är startsidan: planen räknas i webbläsaren så att den går att ändra. Utan JavaScript visas modellens elva.
    n_fl = flags.count('class="it"')
    tab_lag = (f'<section class="tab" id="lag" aria-label="Mitt lag">{src_warn}<div class="duo"><div><div id="ml" class="jsonly"></div><div class="nojs">{lv("lag")}{lv("week")}{inj_html}</div></div>'
               f'<div><div id="prio" class="jsonly"></div>{risk_bar(D, sim, level)}'
               f'<details class="kap"><summary>Kaptensval <small>varför och alternativ</small></summary><div class="in">{lv("cap")}</div></details>'
               f'<details><summary>Håll koll på <small>{f"{n_fl} spelare" if n_fl else "inget just nu"}</small></summary><div class="in">{flags}</div></details>'
               f'{lv("list")}'
               f'<details><summary>Var poängen kommer ifrån <small>egen modell</small></summary><div class="in">{breakdown}</div></details></div></div>'
               f'{my_fx}{src_note}</section>')

    # ---------------------------------------------------------------- transfers
    nojs = '<div class="card mut nojs-msg">Den här delen behöver JavaScript. Öppna sidan i Safari.</div>'
    tab_byten = (f'<section class="tab" id="byten" aria-label="Transfers">{kpi_html}<div class="duo"><div><div class="nojs">{lv("now")}</div><div id="dec" class="jsonly"></div><div class="jsonly">{lv("nowx")}</div></div><div>{risk_bar(D, sim, level)}{chip_soon}</div></div>{lv("plan")}'
                 f'<h2>Prova byten <small>räknas direkt</small></h2>'
                 f'<div id="tt" class="jsonly"></div>{nojs}'
                 f'{plans_html(D, bank)}{alt_details}{prices_html(D, plan)}{transfer_log_html(D)}</section>')

    # ---------------------------------------------------------------- spelare
    tab_spelare = (f'<section class="tab" id="spelare" aria-label="Spelare"><h2>Spelare <small>xP GW{D.gws[0]}–{D.gws[-1]}</small></h2>'
                   f'<div id="sp" class="jsonly"></div><div class="nojs allpp">{stat_tables}</div></section>')

    # ---------------------------------------------------------------- analys
    subnav = ('<nav class="subnav" aria-label="Analys">'
              + "".join(f'<a href="#{a}">{t}</a>' for a, t in (("a-sas", "Säsongen"), ("a-liga", "Ligan"), ("a-chips", "Chips"), ("a-difs", "Difs"),
                                                               ("a-stat", "Lag"), ("a-fx", "Matcher"), ("a-acc", "Modellen"),
                                                               ("a-src", "Källor")))
              + "</nav>")
    tab_analys = (f'<section class="tab" id="analys" aria-label="Analys">{subnav}'
                  f'<div class="an" id="a-sas"><h2>Säsongen</h2>{summary}{season_html(D)}{rank_html(D)}{captain_html(D)}{transfer_chart(D)}{chip_results(D)}{squad_dev(D)}</div><div class="an" id="a-liga">{lage_html(D, sim)}{league_html}{leagues_html(D)}</div><div class="an" id="a-chips">{chip_html}</div>'
                  f'<div class="an" id="a-difs">{seg}<div class="posw">{dif_html}</div></div><div class="an" id="a-stat">{stat_html}</div>'
                  f'<div class="an" id="a-fx">{fx_html}</div><div class="an" id="a-acc">{advice_html(D)}{precision_html(D)}{acc_block}'
                  f'<h3>Backtest <small>tidigare säsonger</small></h3><div class="card">{backtest_html(D)}</div></div>'
                  f'<div class="an" id="a-src"><h2>Datakällor <small>status i den här körningen</small></h2><div class="card">{sources_html(D)}</div></div></section>')
    ico = {"lag": '<path d="M8 3l4 2 4-2 5 3-2 5-3-1v11H8V10l-3 1-2-5z"/>',
           "byten": '<path d="M4 8h14l-4-4M20 16H6l4 4"/>',
           "spelare": '<circle cx="11" cy="11" r="6"/><path d="M20 20l-4.5-4.5"/>',
           "analys": '<path d="M4 20V10M10 20V4M16 20v-7M22 20H2"/>'}
    tabbar = ('<nav class="tabbar" aria-label="Flikar">'
              + "".join(f'<a href="#{t}" data-t="{t}"><svg viewBox="0 0 24 24" aria-hidden="true">{ico[t]}</svg><span>{n}</span></a>'
                        for t, n in (("lag", "Mitt lag"), ("byten", "Transfers"), ("spelare", "Spelare"),
                                     ("analys", "Analys")))
              + '<button type="button" id="cob" class="cbtn" aria-label="Fråga coachen" aria-haspopup="dialog"><svg viewBox="0 0 24 24" aria-hidden="true">'
                '<path d="M5 5h14v10h-8l-4 4v-4H5z"/></svg></button></nav>')
    head_links = ('<link rel="manifest" href="manifest.webmanifest"><link rel="apple-touch-icon" href="apple-touch-icon.png">'
                  if CI else "")
    stamp = datetime.now(timezone.utc)
    foot = (f'<div class="foot">{upd}FPL-planeraren {VERSION} · Optimerare: {esc(getattr(D, "engine", "snabbsökning"))} · <span data-ts="{stamp.isoformat()}">uppdaterad {sv_dag(stamp, True)}</span>.<br>'
            f'xP = förväntade poäng. {("Samlad av egen modell, " + alt_credits(D) + ".") if alt_models(D, own=False) else "Egen modell."}'
            '<details class="why"><summary>Så räknas siffrorna</summary><div class="in">'
            'xP = förväntade poäng från egen modell med FPL:s poängregler: speltid, xG/xA, nollor och insläppta mål från lagens xG, '
            'räddningar, defensiva bidrag, bonus, kort och skador. Matchdata: <a href="https://github.com/olbauday/FPL-Core-Insights">FPL-Core-Insights</a> '
            '(cupmatcher, straffar, avslut, målvakter). '
            + ('xGChain och xGBuildup: <a href="https://understat.com">Understat</a>. ' if getattr(D, "us_ok", False) else "")
            + (f'Andra modell: <a href="https://github.com/baliddeki/squadpilot-models">SquadPilot-models</a> (genererad {esc(D.sp_gen)}), '
               f'väger {int(getattr(D, "sp_weight", SP_W) * 100)} % i xP, plus matchodds och startchans för nya spelare. ' if getattr(D, "sp", None) else "")
            + (f'Kalibrerad {esc(D.calib.get("created", ""))} på {D.calib.get("n_matches", 0)} matcher '
               f'({", ".join(esc(x) for x in D.calib.get("seasons", []))}, data: vaastav/Fantasy-Premier-League). ' if getattr(D, "calib", None) else "")
            +
            f'Fria byten {"angivet av dig" if cfg.get("_ft_manual") else "beräknat från historiken"}, '
            f'bank {"angiven av dig" if cfg.get("_bank_manual") else "från FPL"}. Planen är ett förslag, inte en garanti. '
            'Sidans storlek: __PAGE_SIZE__.</div></details></div>')
    data_js = json_script(dict(page_data(D, plan, bank, ft), **{"as": assist_data(D, plans, chip_info, vals, alts, sim, upd_url)}), "pdata")
    page = f"""<!doctype html><html lang="sv" class="risk-{level}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="color-scheme" content="dark"><meta name="theme-color" content="#0e1312">
<meta name="apple-mobile-web-app-capable" content="yes"><meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
<meta name="apple-mobile-web-app-title" content="FPL">{head_links}
<title>FPL GW{gw0} · {esc(name)}</title><style>{font_css(D, CI)}{CSS}{image_css(D, CI)}</style></head><body>{top}<main>
{tab_lag}{tab_byten}{tab_spelare}{tab_analys}{foot}
</main>{tabbar}<div id="sheet" class="sheet" hidden></div><div id="cs" class="sheet" hidden></div><div id="dlg" class="dlg" hidden></div>{data_js}<script>{JS}</script></body></html>"""
    size = len(page.encode("utf-8"))
    data_kb = len(data_js.encode("utf-8")) / 1024
    return page.replace("__PAGE_SIZE__", f"{size / 1024:.0f} kB, varav {data_kb:.0f} kB spelardata (JSON)")


# ======================================================================= huvudprogram


def focus_league(D, cfg=None):
    name = ((cfg or {}).get("huvudliga") or HUVUDLIGA).strip().lower()
    for l in D.entry.get("leagues", {}).get("classic", []):
        if l.get("name", "").strip().lower() == name:
            return l["id"]
    return None


def choose_league(D, cfg):
    leagues = [l for l in D.entry.get("leagues", {}).get("classic", [])]
    focus = focus_league(D, cfg)
    private = sorted([l for l in leagues if l.get("league_type") == "x"], key=lambda l: l["id"] != focus)
    opts = [(l["id"], f'{l["name"]} (plats {l.get("entry_rank") or "?"} av {l.get("rank_count") or "?"})'
             + (" - huvudliga" if l["id"] == focus else "")) for l in private]
    opts.append((314, "Topp 50 i världen (eliten)"))
    print("\nVilka vill du jämföra dig med? (difs, kaptensval och vinstchans)")
    for n, (lid, txt) in enumerate(opts, 1):
        print(f"  {n}. {txt}")
    print("  0. Ingen liga, bara globalt ägande")
    cur = cfg.get("league")
    default = next((str(n) for n, (lid, _) in enumerate(opts, 1) if lid == cur), "1" if private else "0")
    ans = ask("Välj nummer", default)
    if ans.isdigit() and 1 <= int(ans) <= len(opts):
        cfg["league"] = opts[int(ans) - 1][0]
    else:
        cfg["league"] = None


def source_defaults(D):
    """Tomma resultat för alla valfria källor, så att sidan går att bygga även om en källa fallerar helt."""
    D.cups = {t: {} for t in D.teams}
    D.other_games = {t: [] for t in D.teams}
    D.core, D.core_ok, D.euro, D.team_pen, D.team_setxg = {}, False, {}, {}, {}
    D.core_gw, D.stats, D.core_team, D.core_fill, D.core_rows, D.team_stats = {}, {}, {}, {}, 0, {}
    D.sp, D.sp_odds, D.sp_eo, D.sp_priors, D.sp_gen, D.sp_eo_gen = {}, {}, {}, {}, "", ""
    D.hist_prior, D.hist_start, D.mover_old, D.join, D.newbie, D.prev_team, D.prev_rel = {}, {}, {}, {}, {}, {}, {}
    D.us, D.us_ok, D.us_last = {}, False, None
    D.st, D.st_ok, D.st_last, D.st_credits = {}, False, None, None
    D.fcat, D.fcat_ok, D.fcat_meta = {}, False, {}
    D.alt, D.alt_meta = {}, {}
    D.ref = None
    D.glob_own = {i: f(p.get("selected_by_percent")) / 100 for i, p in D.players.items()}


STEP_ERRORS = []      # steg som misslyckades i den här körningen (visas på sidan)


def safe(fn, *args, reset=None):
    """Kör en datakälla. Vid fel: varning, tomt resultat (källans standardvärden) - sidan visas ändå."""
    try:
        return fn(*args)
    except Exception as e:
        print(f"  ! {fn.__name__} misslyckades ({type(e).__name__}: {e}) - fortsätter utan")
        STEP_ERRORS.append((fn.__name__, f"{type(e).__name__}: {e}"[:160]))
        if reset:
            reset()
        return None


def main():
    global POS, CLUB
    quick = CI or (len(sys.argv) > 1 and sys.argv[1].lower().startswith("snabb"))
    cfg = load_cfg()
    if not os.environ.get("FPL_MOCK"):
        save_cfg(cfg)                     # skriver in nya standardvärden (t.ex. "huvudliga") i filen
    print(f"\n=== FPL-planeraren {VERSION} ===\n")
    if CI and not cfg.get("team_id"):
        sys.exit("CI: inget lag-ID. Sätt team_id i fpl_installningar.json eller hemligheten FPL_TEAM_ID.")
    if not cfg.get("team_id") or not quick:
        tid = ""
        while not tid:
            tid = parse_team_id(ask("Ditt lag-ID (siffror eller länken till ditt lag)", cfg.get("team_id", "")))
            if not tid:
                print("  Hittade inget lag-ID. Skriv siffrorna, t.ex. 5180832.")
        cfg["team_id"] = tid
        h = ask("Hur många omgångar framåt ska planen gälla (6-8)", cfg.get("horizon", 6))
        cfg["horizon"] = int(h) if h.isdigit() else 6
        s = ask("Spelstil: 0 = Säker, 1 = Balans, 2 = Chans (klättra med difs)", cfg.get("style", "1"))
        cfg["style"] = s if s in STYLES else "1"
        a = ask("Spelare du INTE vill köpa (namn, komma emellan, Enter = inga)", ",".join(cfg.get("avoid", [])) or "")
        cfg["avoid"] = [x.strip() for x in a.split(",") if x.strip()]
        save_cfg(cfg)
    horizon = int(clamp(int(cfg.get("horizon", 6)), 6, 8))   # minst 6 omgångar (uppdraget fas 5)
    level = STYLE_LEVEL.get(str(cfg.get("style", "1")), "A")       # vald nivå när sidan öppnas första gången
    style_name, tol_move, tol_cap = STYLES["1"]                    # huvudplanen är alltid Balans, de andra räknas i plan_variants

    t0 = time.time()
    migrate_dirs()
    calib = load_calibration()
    D = load_all(cfg, horizon)
    D.calib = calib
    D.use_sp = bool(cfg.get("squadpilot"))
    if D.use_sp and CI:      # SquadPilot saknar licens: deras siffror får aldrig hamna på den publika sidan
        print("  ! SquadPilot saknar licens och används inte i GitHub Actions - avstängt")
        D.use_sp = False
    D.use_us = bool(cfg.get("understat"))
    D.use_st = bool(cfg.get("striker"))
    D.use_fcat = bool(cfg.get("fplcat", True))
    D.use_alt = bool(cfg.get("prognoser", True))
    source_defaults(D)
    POS, CLUB = D.pos, D.club
    safe(load_cups, D)
    safe(load_core, D)
    safe(load_understat, D)
    safe(load_striker, D)
    safe(load_fplcat, D)
    safe(load_alt, D)
    safe(build_stats, D)          # efter Understat och StrikerAPI: databasen visar deras värden separat
    safe(load_squadpilot, D)
    focus = focus_league(D, cfg)
    if focus and cfg.get("league_focus") != focus:   # första gången: byt till huvudligan
        cfg["league"], cfg["league_focus"] = focus, focus
        save_cfg(cfg)
    if not quick:
        choose_league(D, cfg)
        save_cfg(cfg)

    D.pending_hits = 0
    if not quick:
        cur_txt = cfg.get("gjorda_byten") if manual_transfers_valid(D, cfg) else ""
        cur_txt = cur_txt if isinstance(cur_txt, str) else ", ".join(f"{a} > {b}" for a, b in parse_transfers(cur_txt))
        t = ask(f"Byten du redan gjort inför GW{D.next_gw}, t.ex. 'Szoboszlai > Ødegaard, Van Hecke > Muharemović' "
                f"(Enter = {'samma' if cur_txt else 'inga'}, 0 = rensa)", "")
        if t.strip() == "0":
            cfg["gjorda_byten"], cfg["gjorda_byten_tid"] = "", None
        elif t.strip():
            cfg["gjorda_byten"] = t.strip()
            cfg["gjorda_byten_tid"] = datetime.now(timezone.utc).isoformat(timespec="minutes")
        save_cfg(cfg)
    apply_manual_transfers(D, cfg)
    bank, ft = D.bank_api, D.ft_est
    cfg["_bank_manual"] = cfg["_ft_manual"] = False
    saved_ft = cfg.get("ft_manual")
    if saved_ft and saved_ft.get("gw") == D.next_gw:
        ft, cfg["_ft_manual"] = int(saved_ft["ft"]), True
    if cfg.get("fria_byten") is not None and (cfg.get("fria_byten_gw") == D.next_gw or in_window(D, cfg.get("fria_byten_tid"))
                                              or (cfg.get("fria_byten_gw") is None and not cfg.get("fria_byten_tid"))):
        ft, cfg["_ft_manual"] = int(cfg["fria_byten"]), True
    if cfg.get("bank") is not None:
        bank, cfg["_bank_manual"] = int(round(float(str(cfg["bank"]).replace(",", ".")) * 10)), True
    if not quick:
        b = ask(f"Pengar i banken i miljoner (Enter = {bank / 10:.1f} från FPL)", "")
        if b:
            try:
                bank = int(round(float(b.replace(",", ".")) * 10))
                cfg["_bank_manual"] = True
            except ValueError:
                print("  Ogiltigt belopp, använder FPL:s siffra.")
        t = ask(f"Fria byten kvar - kolla i appen (Enter = {ft}{'' if cfg['_ft_manual'] else ', beräknat'})", "")
        if t.isdigit():
            ft = int(t)
            cfg["_ft_manual"] = True
            cfg["ft_manual"] = {"gw": D.next_gw, "ft": ft}
            cfg["fria_byten"], cfg["fria_byten_gw"] = ft, D.next_gw
            cfg["fria_byten_tid"] = datetime.now(timezone.utc).isoformat(timespec="minutes")
        save_cfg(cfg)
    names = {p["web_name"].lower(): i for i, p in D.players.items()}
    avoid = [names[a.lower()] for a in cfg.get("avoid", []) if a.lower() in names]
    unknown = [a for a in cfg.get("avoid", []) if a.lower() not in names]
    if unknown:
        print("  ! hittade inte:", ", ".join(unknown))

    D.accuracy = safe(model_accuracy, D) or []
    w = blend_weight(D.accuracy)
    if w is not None:
        D.sp_weight = w
    safe(load_history, D)
    print(f"Räknar xP för {len(D.players)} spelare över GW{D.gws[0]}-{D.gws[-1]} ...")
    project(D)
    safe(load_rivals, D, cfg, reset=lambda: setattr(D, "ref", None))
    set_style(D, tol_move, tol_cap)
    print("Planerar byten (steg 1/3) ...")
    base_plan = simulate(D, ft, bank, {}, avoid)
    print("Räknar chipvärden (steg 2/3) ...")
    vals = chip_values(D, base_plan, avoid)
    far = far_chip_values(D, base_plan[-1]["squad"])
    chips_at, info = assign_chips(D, vals, far)
    print("Slutlig plan med chips (steg 3/3) ...")
    D.alt_plans, D.engine = [], "snabbsökning"
    plans = run_solver(D, ft, bank, chips_at, avoid)
    if plans:
        plan, D.alt_plans, D.engine = plans[0], plans[1:], "open-fpl-solver (HiGHS)"
        print(f"  Solvern gav {len(plans)} planer")
    else:
        plan = simulate(D, ft, bank, chips_at, avoid)

    print("Plan B (riskjusterad) och C (uppsida) ...")
    D.plans = plan_variants(D, ft, bank, chips_at, avoid, plan)
    alts = top_moves(D, D.squad, bank, D.sell, avoid)
    save_xp_history(D, plan)
    sim = None
    if D.ref:
        print(f"Simulerar ligan {SIM_RUNS} gånger ...")
        sim = safe(simulate_league, D, plan, SIM_RUNS, 16, D.plans)    # ett fel stoppar inte rapporten och syns under Datakällor
    safe(load_own_log, D)
    D.images = safe(team_images, D) or {}
    D.fonts = safe(font_files) or []
    write_output(D, build_report(D, plan, info, vals, bank, ft, cfg, level, alts, sim))

    now = plan[0]
    print(f"\n--- GW{now['gw']} ({style_name}) ---")
    if now["chip"]:
        print("Chip:", CHIP_NAME[now["chip"]])
    for o, i in now["moves"]:
        print(f"  UT {pname(D, o)}  ->  IN {pname(D, i)}")
    if now["hits"]:
        print(f"  Minuspoäng: -{HIT_COST * now['hits']}")
    if not now["moves"] and not now["chip"]:
        print("  Spara bytet")
    print(f"  Kapten: {pname(D, now['cap'])}   Vice: {pname(D, now['vice'])}")
    if sim:
        me = sim["me"]
        if sim["full"]:
            print(f"\nLigan {D.ref['name']}: vinstchans {me['vinst']:.1f}%, topp 3 {me['topp3']:.0f}%, "
                  f"trolig slutplats {sim['med']} (8 av 10: {sim['lo']}-{sim['hi']})")
        else:
            print(f"\nLigan {D.ref['name']}: du slår i snitt {sim['beat']:.0f} av {sim['n'] - 1} lag runt dig, "
                  f"{sim['edge']:+.0f} xP mot deras snitt")
    print("\nChipplan:")
    for c in info:
        when = f"GW{c['gw']}" if c["gw"] else "spara"
        print(f"  {CHIP_NAME[c['chip']]:15} (GW{c['start']}-{c['stop']}): {when}")
    if CI:
        print(f"\nKlart på {time.time() - t0:.0f} s. Sida: {os.path.join(SITE, 'index.html')}\n")
    else:
        print(f"\nKlart på {time.time() - t0:.0f} s. Rapport: {REPORT}")
        print("Öppna filen i en webbläsare.\n")


if __name__ == "__main__":
    main()
