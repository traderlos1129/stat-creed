#!/usr/bin/env python3
"""StatCreed: ESPN game results for home/away/neutral splits, conference vs non-conference
records and matchup history. Research data only: feeds the PRIVATE test, never the public model.

Sports Reference (fetch_sr.py) stays the main stats source. This script only adds what
Sports Reference's season tables don't have: where each game was played and who it was against.

Source: ESPN's public scoreboard feed (free, no key, unofficial, so it is checked strictly).
One request per game day, 3 seconds apart. After the first full-season run it only
re-reads the last few days.

Never estimates or fills in a number: a game that looks wrong is skipped and listed in meta.json;
if any day fails to download, the feed format changes, or more than 1% of games look wrong,
nothing is written and the script exits non-zero so the workflow raises an alert.

Usage: python3 scripts/fetch_espn.py OUT_DIR [SEASON_END_YEAR]
Writes:
  games.csv   one row per finished Division I game (date, home, away, scores, neutral site, conference game)
  splits.csv  one row per team: home / away / neutral record and average margin, conference and non-conference record
  meta.json   when it ran, how many games, and whether every check passed
"""
import csv, datetime, json, os, sys, time, urllib.request
from collections import defaultdict

UA = "StatCreed/1.0 (personal stats site; github.com/traderlos1129/stat-creed)"
URL = ("https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/scoreboard"
       "?dates={d}&groups=50&limit=400")  # groups=50 = Division I
AK = datetime.timezone(datetime.timedelta(hours=-9))  # Alaska standard time
RECHECK_DAYS = 3  # re-read recent days in case a late game or score correction came in

GAME_COLS = ["event_id", "date", "home_id", "home", "home_conf_id", "home_score",
             "away_id", "away", "away_conf_id", "away_score", "neutral_site", "conference_game"]


def season_year(today):
    return today.year + 1 if today.month >= 8 else today.year


def get_json(url, tries=4):
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.loads(r.read().decode("utf-8", "replace"))
        except Exception as e:
            last = e
            time.sleep(20 * (i + 1))
    raise RuntimeError(f"download failed after {tries} tries: {url}: {last}")


def parse_day(data, day):
    """Return (finished games, problems) for one scoreboard day."""
    if not isinstance(data, dict) or not isinstance(data.get("events"), list):
        return [], [f"{day}: response has no events list (ESPN feed may have changed)"]
    games, problems = [], []
    for ev in data["events"]:
        eid = str(ev.get("id", ""))
        comps = ev.get("competitions") or []
        if not eid or len(comps) != 1:
            problems.append(f"{day}: event {eid or '?'} has {len(comps)} competitions")
            continue
        c = comps[0]
        status = ((c.get("status") or ev.get("status") or {}).get("type") or {})
        if not status.get("completed"):
            continue  # not played yet, postponed or canceled: skip, don't guess
        teams = {t.get("homeAway"): t for t in (c.get("competitors") or [])}
        if set(teams) != {"home", "away"} or len(c.get("competitors") or []) != 2:
            problems.append(f"{day}: game {eid} doesn't have exactly one home and one away team")
            continue
        row = {"event_id": eid, "date": day,
               "neutral_site": int(bool(c.get("neutralSite"))),
               "conference_game": int(bool(c.get("conferenceCompetition")))}
        ok = True
        for side in ("home", "away"):
            t = teams[side]
            team = t.get("team") or {}
            name = (team.get("location") or team.get("shortDisplayName") or team.get("displayName") or "").strip()
            try:
                score = int(str(t.get("score", "")).strip())
            except ValueError:
                score = None
            if not team.get("id") or not name or score is None or not (0 <= score <= 200):
                problems.append(f"{day}: game {eid} has a bad {side} team or score")
                ok = False
                break
            row[f"{side}_id"] = str(team["id"])
            row[side] = name
            row[f"{side}_conf_id"] = str(team.get("conferenceId", ""))
            row[f"{side}_score"] = score
        if ok and row["home_score"] == row["away_score"]:
            problems.append(f"{day}: game {eid} is marked final but tied")
            ok = False
        if ok:
            games.append(row)
    return games, problems


def load_games(path):
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as f:
        return {r["event_id"]: r for r in csv.DictReader(f)}


def build_splits(games):
    s = defaultdict(lambda: defaultdict(int))
    names = {}
    for g in games:
        h, a = g["home_id"], g["away_id"]
        names[h], names[a] = g["home"], g["away"]
        hm = int(g["home_score"]) - int(g["away_score"])
        neutral = int(g["neutral_site"]) == 1
        conf = int(g["conference_game"]) == 1
        for tid, margin, where in ((h, hm, "neutral" if neutral else "home"),
                                   (a, -hm, "neutral" if neutral else "away")):
            t = s[tid]
            won = margin > 0
            t[f"{where}_w"] += won
            t[f"{where}_l"] += not won
            t[f"{where}_margin_sum"] += margin
            k = "conf" if conf else "nonconf"
            t[f"{k}_w"] += won
            t[f"{k}_l"] += not won
    rows = []
    for tid, t in s.items():
        r = {"team_id": tid, "team": names[tid]}
        for w in ("home", "away", "neutral"):
            n = t[f"{w}_w"] + t[f"{w}_l"]
            r[f"{w}_w"], r[f"{w}_l"] = t[f"{w}_w"], t[f"{w}_l"]
            r[f"{w}_avg_margin"] = round(t[f"{w}_margin_sum"] / n, 1) if n else ""
        for k in ("conf", "nonconf"):
            r[f"{k}_w"], r[f"{k}_l"] = t[f"{k}_w"], t[f"{k}_l"]
        r["games"] = sum(t[f"{w}_w"] + t[f"{w}_l"] for w in ("home", "away", "neutral"))
        rows.append(r)
    rows.sort(key=lambda r: r["team"])
    return rows


def main():
    out = sys.argv[1]
    today = datetime.datetime.now(AK).date()
    year = int(sys.argv[2]) if len(sys.argv) > 2 else season_year(today)
    season_start = datetime.date(year - 1, 11, 1)
    last_day = min(today - datetime.timedelta(days=1), datetime.date(year, 4, 15))
    os.makedirs(out, exist_ok=True)
    games_path = os.path.join(out, "games.csv")

    saved = load_games(games_path)
    if saved and all(r["date"][:4] in (str(year - 1), str(year)) for r in saved.values()):
        newest = max(datetime.date.fromisoformat(r["date"]) for r in saved.values())
        start = max(season_start, newest - datetime.timedelta(days=RECHECK_DAYS))
    else:
        saved, start = {}, season_start  # first run or new season: read the whole season

    errs, warnings, fetched, day = [], [], 0, start
    while day <= last_day:
        if fetched:
            time.sleep(3)
        try:
            data = get_json(URL.format(d=day.strftime("%Y%m%d")))
            games, problems = parse_day(data, day.isoformat())
            for pr in problems:  # a broken feed fails the run; one odd game is skipped and listed
                (errs if "events list" in pr else warnings).append(pr)
            for g in games:
                saved[g["event_id"]] = g
        except Exception as e:
            errs.append(f"{day}: {e}"[:400])
        fetched += 1
        day += datetime.timedelta(days=1)

    games = sorted(saved.values(), key=lambda r: (r["date"], r["event_id"]))
    # Sanity checks on the whole season so far
    days_in = (last_day - season_start).days
    if days_in >= 20 and len(games) < 30 * days_in:
        errs.append(f"only {len(games)} finished games after {days_in} days of season (expected far more)")
    if warnings and len(warnings) > max(5, 0.01 * len(games)):
        errs.append(f"{len(warnings)} games skipped as malformed (more than 1%): ESPN feed may have changed")
    if games:
        neutral_share = sum(int(g["neutral_site"]) for g in games) / len(games)
        if not (0.02 <= neutral_share <= 0.40) and len(games) > 500:
            errs.append(f"neutral-site share looks wrong: {neutral_share:.0%} of games")

    meta = {"source": "ESPN public scoreboard feed (unofficial)", "use": "private test only",
            "season": year, "fetched_at_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "stats_date_alaska": today.isoformat(), "days_read": fetched,
            "days_range": f"{start} to {last_day}", "finished_games": len(games),
            "status": "ok" if not errs else "failed", "errors": errs[:50],
            "skipped_games": warnings[:50]}
    if not errs:  # write only when every check passed
        with open(games_path, "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=GAME_COLS)
            w.writeheader()
            w.writerows(games)
        splits = build_splits(games)
        with open(os.path.join(out, "splits.csv"), "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(splits[0].keys()) if splits else ["team_id"])
            w.writeheader()
            w.writerows(splits)
        meta["teams"] = len(splits)
    with open(os.path.join(out, "meta.json"), "w") as f:
        json.dump(meta, f, indent=1)
    print(json.dumps({k: v for k, v in meta.items() if k not in ("errors", "skipped_games")}),
          "errors:", len(errs), "skipped:", len(warnings))
    sys.exit(0 if not errs else 1)


if __name__ == "__main__":
    main()
