# StatCreed

Automation for the StatCreed college basketball site.

## Daily Sports Reference stats

`.github/workflows/daily-stats.yml` runs every morning at about 2:17 AM Alaska time (backup run about 3:47 AM).
It downloads the four Sports Reference men's college basketball team tables (4 requests, 6 seconds apart),
checks them (365-ish rows, same teams in every table, points add up, W + L = G) and saves them in `data/sr/`:

- `school.csv`, `opp.csv`, `adv.csv`, `advopp.csv`: the tables, in the exact format the site's model reads
- `meta.json`: when it ran, which season, and whether every check passed

Nothing is saved if any check fails. A failed run opens an issue labeled `stats-failure` (GitHub emails you).
The site's 4:07 AM update reads these files and publishes them. To run it by hand: Actions → Daily Sports Reference stats → Run workflow.

## Daily ESPN splits (private test only)

`.github/workflows/daily-espn.yml` runs at about 2:32 AM Alaska time (backup about 3:52 AM). It reads ESPN's
public scoreboard feed (free, no key, unofficial) one game day at a time and saves in `data/espn/`:

- `games.csv`: every finished Division I game: date, home and away team, scores, neutral site, conference game
- `splits.csv`: each team's home / away / neutral record and average margin, plus conference and non-conference record
- `meta.json`: when it ran, how many games, and whether every check passed

Sports Reference stays the main stats source; this only adds where games were played and who they were against.
It is research data for the private test, and the public model does not read it. Nothing is saved if a day fails to
download, the feed format changes or more than 1% of games look wrong; a failed run opens an issue labeled `espn-failure`.
