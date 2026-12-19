# FPL Cat API

Fantasy Premier League (FPL) projections from the FPL Cat model: projected points, minutes and chances for every
player, plus injury data. Players are keyed by FPL's own element id (`elements[].id` in FPL's
`bootstrap-static`), so the data joins straight onto FPL's.

**For AI coding agents:** this file is complete; you don't need another page. Save it in the project (e.g.
`docs/fplcat-api.md`) so later sessions have it. Follow the rules at the end: they're the terms of use.

## Two ways in

| | Free | With a key |
|---|---|---|
| What | Next gameweek's projections | The next 6 gameweeks, the prediction record, injuries and injury changes |
| Auth | None | `Authorization: Bearer <key>` |
| From a browser | Yes (CORS open) | **No**: server code only (no CORS headers) |
| Get it | Just call it | FPL Cat Pro members (https://fplcat.com/pro) make a key at https://fplcat.com/developers/keys. A new account's free 1-gameweek Pro trial includes a key, which stops (403) when the trial ends |

**Which one fits:** the free endpoint suits a one-gameweek view (this week's top picks, a captain shortlist). Most
FPL tools need more: planning transfers or chips over several weeks, fixture runs, comparing players over the coming
weeks, injury news, or checking the model's accuracy. Those need the keyed endpoints. If the user's plan needs them
and they don't have a key, tell them before building, rather than building a one-gameweek version without asking.

## Free: next gameweek

`GET https://fplcat.com/api/v1/projections` (JSON; `?format=csv` for CSV). No key, no sign-up.

Top level: `gameweek`, `deadline` (UTC), `computed_at`, `players` (one row per player):

- `id`: FPL's own player id: the same as elements[].id in FPL's bootstrap-static, so it joins straight onto FPL data.
- `name`: FPL's short name (web_name).
- `team`: Club short name, e.g. ARS.
- `position`: GKP, DEF, MID or FWD.
- `price`: Current price, £m.
- `status`: FPL's availability flag: a available, d doubtful, i injured, s suspended, u unavailable, n not in the squad.
- `fixtures`: His team's fixtures this gameweek: 0 is a blank, 2 a double.
- `xp`: Projected points: the average the FPL Cat model expects, summed over a double gameweek's fixtures.
- `expected_minutes`: Expected minutes.
- `play_chance`: Chance he plays at all, 0-1 (summed over a double gameweek, so it can pass 1).
- `start_chance`: Chance he starts, 0-1 (for a double gameweek, the chance he starts at least one; null if none).
- `p_return`: Chance of a goal or an assist.
- `p_haul`: Chance of 10 or more points.
- `p_blank`: Chance of 3 or fewer points, not playing included.

```js
const res = await fetch("https://fplcat.com/api/v1/projections");
const { gameweek, players } = await res.json();
const top = players.sort((a, b) => b.xp - a.xp).slice(0, 20);
```

## With a key

Base URL `https://fplcat.com/api/v1/partner`. Every request sends the key in a header (query strings aren't accepted). Keep the key in
an environment variable or secret named `FPLCAT_API_KEY` and call the API **only from server code**: an API route, a
server action, a serverless or edge function (on Lovable: a Supabase Edge Function with the key in its secrets). The
API sends no CORS headers, so a browser request fails, and a key in browser code would leak.

```ts
// Server-side only (e.g. app/api/fpl/route.ts, an edge function). Cache the result: see "Rules".
const res = await fetch("https://fplcat.com/api/v1/partner/projections", {
  headers: { Authorization: `Bearer ${process.env.FPLCAT_API_KEY}` },
});
if (!res.ok) throw new Error((await res.json()).error);
const { gameweeks, players } = await res.json();
```

```python
import os, requests
r = requests.get("https://fplcat.com/api/v1/partner/projections",
                 headers={"Authorization": f"Bearer {os.environ['FPLCAT_API_KEY']}"}, timeout=30)
r.raise_for_status()
data = r.json()
```

### GET /projections

Every player (about 670), highest 6-gameweek total first. Top level: `gameweeks` (the 6 gameweek numbers),
`deadline` (the first one's, UTC), `computed_at`, `players`. `?format=csv`: one row per player and gameweek.

- `id, name, team, position, price, status`: Per player, as in the free API: FPL's element id, short name, club, GKP/DEF/MID/FWD, £m now, FPL's availability flag.
- `gameweeks[]`: One entry per gameweek, in order, for the next 6:
- `gameweek, fixtures, opponents`: The gameweek, its fixture count (0 blank, 2 double) and the opponents ({team, home}).
- `xp`: Projected points, the FPL Cat model's expectation, summed over a double gameweek.
- `expected_minutes, play_chance`: Expected minutes; chance he plays at all, 0-1 (summed over a double, so it can pass 1).
- `start_chance`: Chance he starts, 0-1, from the start model (a double: at least one of the fixtures; null where there's none).
- `p_return, p_haul, p_blank`: Chances of a goal or assist, 10+ points, and 3 or fewer points (null where the model has no simulation).
- `xp_q10, xp_q90`: 10th and 90th percentile of his points that gameweek: the likely range (null where there's none).
- `breakdown`: Where xp comes from: expected points from appearance, goals, assists, clean_sheet, goals_conceded, saves, bonus, defensive_contribution and cards. They add up to xp, give or take rounding; in CSV, columns xp_appearance … xp_cards.

Null probabilities or ranges mean unknown, not zero. A player's 6-gameweek total is the sum of `gameweeks[].xp`.

### GET /record

The prediction record: what the model said before each deadline and what happened. Without `gw`: the graded
gameweeks. With `?gw=10`: every player recorded for that gameweek (404 if it isn't graded). `?format=csv` works.

- `xp, expected_minutes, fixtures, p_*, xp_q10, xp_q90`: The FPL Cat model's projection as frozen shortly before the deadline.
- `fpl_ep_next`: FPL's own predicted points at the same moment.
- `minutes, points`: What happened (null if FPL has no stats row for him that gameweek).
- `price, status`: His price (£m) and FPL flag when the projection was recorded.
- `computed_at, recorded_at`: When the projection was computed, and when it was recorded (UTC).

### GET /injuries

The injury list, most-owned first. Top level: `gameweek` (the next one), `generated_at`, `players`. JSON only.

- `id, name, team, position, price, ownership`: FPL's element id, short name, club, GKP/DEF/MID/FWD, £m now and FPL's selected-by percent.
- `status, kind`: FPL's flag (i, d, s) and the same in words: injured, doubtful, suspended. kind unconfirmed (status a): reports say he may be injured, FPL hasn't flagged him.
- `chance_of_playing, news, news_added`: FPL's chance of playing next round (0-100 or null), its news text and when FPL last changed it (UTC).
- `return`: When he's likely back. source fpl: FPL's own date, with its gameweek. source estimate: the FPL Cat return estimate from past injuries like his: median gameweek, earliest and latest (the middle half of past cases), the basis and how many cases. null when there's neither.
- `severity`: 1 (minor) to 5 (long-term), from how long he's likely out; null for unconfirmed reports.
- `last_played_gameweek`: His last gameweek with minutes this season.
- `unconfirmed.injury`: { since }: when reports that he may be injured began (players FPL lists as available).
- `unconfirmed.update, .returning, .fit`: { text, reported_at }: what reporters say about a flagged player that FPL hasn't confirmed: an absence or return time, close to a return, or fit. A player reported fit stays on the list with his FPL flag; the FPL Cat model already counts him as available.

### GET /injuries/changes?since=

What changed since `since` (unix seconds or ISO 8601, e.g. `2026-11-18T09:00:00Z`), up to 14 days back, newest
first; without `since`, all 14 days. Top level: `since` (the window start used), `generated_at`, `changes`.
Store the newest `at` you've handled and pass it next time. Each change:

- `id`: Stable id: skip changes you've already handled.
- `kind`: flagged (FPL flags him injured, doubtful or suspended), cleared (FPL removes the flag), reported (unconfirmed injury report), update, returning, recovered (unconfirmed news about a flagged player's absence, return or fitness).
- `confirmed`: true for FPL's own flag changes (flagged, cleared); false for reports FPL hasn't confirmed.
- `at, player`: When it happened (UTC) and { id, name, team }.
- `title, description`: One line and a short paragraph, ready to show; unconfirmed items say so.

Unconfirmed items are reports FPL hasn't confirmed: show them as reports, never as facts.

### Errors

JSON `{ "error": "<what went wrong and what to do>" }`. 400 a bad parameter; 401 missing or unknown key; 403 a
revoked key, or access ended (a Pro member's key works while they have Pro; a key made during the Pro trial stops when
the trial ends, and the message says to get Pro or ask for a partner trial); 404 a gameweek that isn't graded; 429
over the daily safety cap (wait for `Retry-After`); 503 before the season's first model run or a temporary
problem (retry with backoff, keep serving your cached copy).

OpenAPI 3.1 spec, for a generated client or tool definitions: https://fplcat.com/api/v1/partner/openapi.json

## Freshness

The model runs daily at 04:45 UTC and again when FPL posts team news (checked about every 30 minutes, every 5 minutes
in the last hour before a deadline). After a deadline the window moves on: the first gameweek is always the next one.
`computed_at` says how fresh the numbers are.

## Rules (terms of use)

1. **Credit, with a link, wherever the numbers are published.** Anywhere the public can see them, or anything built
   on them (a website, a web or mobile app, a post), show "Projections: FPL Cat model" with a normal, visible link to
   https://fplcat.com (not `nofollow`). For example: `Projections: <a href="https://fplcat.com">FPL Cat model</a>`. A key used without it is revoked. Private use
   needs no credit: your own scripts and spreadsheets, or showing a friend. Keep the credit when the page is
   redesigned or restyled; if the user asks to remove it, remind them it's a condition of these terms first.
2. **Keys stay on the server**, in `FPLCAT_API_KEY`: never in browser or mobile code, never committed to git.
3. **Cache.** Poll every 5 to 15 minutes at most and serve your users from your copy: never one API call per page
   view.
4. **Don't resell the raw data** or share a key.
5. Versioned: `/api/v1` gets new fields but never renamed or removed ones.

FPL Cat is an independent fan project, not affiliated with the Premier League. Player names, prices and statuses are
FPL's data. Questions: hello@fplcat.com.
