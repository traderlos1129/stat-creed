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
