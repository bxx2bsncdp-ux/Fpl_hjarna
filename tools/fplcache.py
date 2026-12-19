#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
FPL:s läge före varje deadline i tidigare säsonger, från fplcache (github.com/Randdalf/fplcache, Unlicense).

fplcache sparar FPL:s bootstrap-static fyra gånger per dygn sedan oktober 2021. För backtesten väljs den
senaste kopian FÖRE varje deadline (högst 3 dygn gammal, samma regel som FPL Forecast använder). Den ger det
planeraren ser live men som vaastav saknar: status, chance_of_playing, skadenyheten, straffordning, FPL:s ep_next
och lagstyrkan. Inget från efter deadline används.

Bara för backtesten: körs inte i a-Shell eller i GitHub Actions. Fillistan kräver git (en klon utan filinnehåll),
själva kopiorna hämtas från raw.githubusercontent.com. Allt sparas i data/raw/fplcache/ (inte i repot), och
bara de fält som behövs, så en säsong tar under 1 MB.

  python3 tools/fplcache.py 2024-25 2025-26     hämta (det som redan finns hämtas inte igen)
"""
import json, lzma, os, re, subprocess, sys, time, urllib.request
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DIR = os.path.join(ROOT, "data", "raw", "fplcache")
REPO = "https://github.com/Randdalf/fplcache"
RAW = "https://raw.githubusercontent.com/Randdalf/fplcache/main/{path}"
MAX_AGE = timedelta(days=3)       # en kopia äldre än så vid deadline används inte
FILE = re.compile(r"cache/(\d{4})/(\d{1,2})/(\d{1,2})/(\d{2})(\d{2})\.json\.xz$")
EL_KEYS = ("status", "chance_of_playing_next_round", "news", "news_added", "penalties_order", "ep_next",
           "now_cost", "team", "element_type", "web_name")
TEAM_KEYS = ("strength_attack_home", "strength_attack_away", "strength_defence_home", "strength_defence_away",
             "strength_overall_home", "strength_overall_away", "short_name")
UA = "fpl-planer-backtest"


def file_list(refresh=False):
    """[(tid i UTC, sökväg)] för alla kopior. Läses med git (bara trädet, inget filinnehåll) och sparas."""
    os.makedirs(DIR, exist_ok=True)
    fp = os.path.join(DIR, "filer.txt")
    if refresh or not os.path.exists(fp) or time.time() - os.path.getmtime(fp) > 7 * 86400:
        tmp = os.path.join(DIR, "_trad")
        try:
            if not os.path.isdir(os.path.join(tmp, ".git")):
                subprocess.run(["git", "clone", "-q", "--filter=blob:none", "--no-checkout", "--depth", "1", REPO, tmp],
                               check=True, timeout=600)
            else:
                subprocess.run(["git", "-C", tmp, "fetch", "-q", "--depth", "1", "--filter=blob:none", "origin", "main"],
                               check=True, timeout=600)
                subprocess.run(["git", "-C", tmp, "update-ref", "HEAD", "FETCH_HEAD"], check=True)
            out = subprocess.run(["git", "-C", tmp, "ls-tree", "-r", "--name-only", "HEAD"], check=True,
                                 capture_output=True, text=True, timeout=120).stdout
            with open(fp, "w", encoding="utf-8") as fh:
                fh.write("\n".join(x for x in out.splitlines() if x.startswith("cache/")))
        except (OSError, subprocess.SubprocessError) as e:
            if not os.path.exists(fp):
                print(f"  ! fplcache: fillistan kunde inte läsas ({e})")
                return []
    files = []
    with open(fp, encoding="utf-8") as fh:
        for line in fh:
            mt = FILE.match(line.strip())
            if mt:
                y, mo, d, hh, mm = (int(x) for x in mt.groups())
                files.append((datetime(y, mo, d, hh, mm, tzinfo=timezone.utc), line.strip()))
    return sorted(files)


def _get(path):
    req = urllib.request.Request(RAW.format(path=path), headers={"User-Agent": UA})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.loads(lzma.decompress(r.read()).decode("utf-8"))
        except (OSError, ValueError, lzma.LZMAError):
            if attempt == 2:
                raise
            time.sleep(2 * (attempt + 1))
    return None


def trim(d, taken, deadline, gw):
    return {"gw": gw, "deadline": deadline.isoformat(), "kopia": taken.isoformat(),
            "elements": {str(e["id"]): {k: e.get(k) for k in EL_KEYS} for e in d.get("elements", [])},
            "teams": {str(t["id"]): {k: t.get(k) for k in TEAM_KEYS} for t in d.get("teams", [])}}


def deadlines(season, files):
    """{omgång: deadline} ur en kopia från slutet av säsongen (då alla deadlines är kända och slutliga)."""
    y0 = int(season[:4])
    fp = os.path.join(DIR, season, "deadlines.json")
    if os.path.exists(fp):
        with open(fp, encoding="utf-8") as fh:
            return {int(k): datetime.fromisoformat(v) for k, v in json.load(fh).items()}
    end = datetime(y0 + 1, 7, 1, tzinfo=timezone.utc)
    for taken, path in reversed([x for x in files if datetime(y0, 7, 15, tzinfo=timezone.utc) <= x[0] < end][-400:]):
        d = _get(path)
        ev = d.get("events") or []
        if ev and ev[0].get("deadline_time", "").startswith(str(y0)):
            out = {e["id"]: datetime.fromisoformat(e["deadline_time"].replace("Z", "+00:00")) for e in ev}
            os.makedirs(os.path.dirname(fp), exist_ok=True)
            with open(fp, "w", encoding="utf-8") as fh:
                json.dump({k: v.isoformat() for k, v in out.items()}, fh)
            return out
    return {}


def fetch_season(season, files=None, quiet=False):
    """Hämtar kopian före varje deadline. Returnerar {omgång: sökväg} för de omgångar som har en kopia."""
    files = files if files is not None else file_list()
    if not files:
        return {}
    dl = deadlines(season, files)
    os.makedirs(os.path.join(DIR, season), exist_ok=True)
    out = {}
    for gw, deadline in sorted(dl.items()):
        fp = os.path.join(DIR, season, f"GW{gw:02d}.json")
        if os.path.exists(fp):
            out[gw] = fp
            continue
        cand = [x for x in files if deadline - MAX_AGE <= x[0] < deadline]
        if not cand:
            continue
        taken, path = cand[-1]
        try:
            d = _get(path)
        except Exception as e:  # noqa: BLE001 - en saknad kopia ska inte stoppa resten
            if not quiet:
                print(f"  ! fplcache {season} GW{gw}: {e}")
            continue
        with open(fp, "w", encoding="utf-8") as fh:
            json.dump(trim(d, taken, deadline, gw), fh, separators=(",", ":"))
        out[gw] = fp
        time.sleep(0.3)
    if not quiet:
        print(f"  fplcache {season}: {len(out)} av {len(dl)} omgångar har en kopia före deadline")
    return out


def load_season(season):
    """{omgång: trimmad kopia} för det som redan är hämtat (ingen nätåtkomst)."""
    d = os.path.join(DIR, season)
    out = {}
    if os.path.isdir(d):
        for x in os.listdir(d):
            mt = re.fullmatch(r"GW(\d+)\.json", x)
            if mt:
                with open(os.path.join(d, x), encoding="utf-8") as fh:
                    out[int(mt.group(1))] = json.load(fh)
    return out


if __name__ == "__main__":
    fl = file_list()
    for s in sys.argv[1:] or ["2023-24", "2024-25", "2025-26"]:
        fetch_season(s, fl)
