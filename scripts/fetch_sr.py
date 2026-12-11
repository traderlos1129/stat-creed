#!/usr/bin/env python3
"""StatCreed: download the four Sports Reference men's college basketball team tables
and save them as the exact CSVs the site's model reads (data/stats.js format).

Polite by design: 4 requests, 6 seconds apart, identified user agent, retries with backoff.
Never estimates or fills in a number: a table that fails to download or validate is not written,
and the script exits non-zero so the workflow raises an alert.

Usage: python3 scripts/fetch_sr.py OUT_DIR [SEASON_END_YEAR]
"""
import datetime, json, os, re, sys, time, urllib.request
from lxml import html as LH

UA = "StatCreed/1.0 (personal stats site; github.com/traderlos1129/stat-creed)"
PAGES = {  # page slug, table id, output file, [(csv header, SR data-stat)]
    "school": ("school-stats", "basic_school_stats", "school.csv", [
        ("G", "g"), ("W", "wins"), ("L", "losses"), ("SRS", "srs"), ("SOS", "sos"), ("Tm", "pts"), ("Opp", "opp_pts"),
        ("MP", "mp"), ("FG", "fg"), ("FGA", "fga"), ("3P", "fg3"), ("3PA", "fg3a"), ("FT", "ft"), ("FTA", "fta"),
        ("ORB", "orb"), ("TRB", "trb"), ("TOV", "tov")]),
    "opp": ("opponent-stats", "basic_opp_stats", "opp.csv", [
        ("oFG", "opp_fg"), ("oFGA", "opp_fga"), ("o3P", "opp_fg3"), ("o3PA", "opp_fg3a"), ("oFT", "opp_ft"),
        ("oFTA", "opp_fta"), ("oORB", "opp_orb"), ("oTRB", "opp_trb"), ("oTOV", "opp_tov")]),
    "adv": ("advanced-school-stats", "adv_school_stats", "adv.csv", [
        ("Pace", "pace"), ("ORtg", "off_rtg"), ("FTr", "fta_per_fga_pct"), ("3PAr", "fg3a_per_fga_pct"), ("TS%", "ts_pct"),
        ("TRB%", "trb_pct"), ("AST%", "ast_pct"), ("STL%", "stl_pct"), ("BLK%", "blk_pct"), ("eFG%", "efg_pct"),
        ("TOV%", "tov_pct"), ("ORB%", "orb_pct"), ("FT/FGA", "ft_rate")]),
    "advopp": ("advanced-opponent-stats", "adv_opp_stats", "advopp.csv", [
        ("oPace", "opp_pace"), ("oORtg", "opp_off_rtg"), ("oFTr", "opp_fta_per_fga_pct"), ("o3PAr", "opp_fg3a_per_fga_pct"),
        ("oTS%", "opp_ts_pct"), ("oTRB%", "opp_trb_pct"), ("oAST%", "opp_ast_pct"), ("oSTL%", "opp_stl_pct"),
        ("oBLK%", "opp_blk_pct"), ("oeFG%", "opp_efg_pct"), ("oTOV%", "opp_tov_pct"), ("oORB%", "opp_orb_pct"),
        ("oFT/FGA", "opp_ft_rate")]),
}

def season_year(today):
    return today.year + 1 if today.month >= 8 else today.year

def get(url, tries=4):
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.read().decode("utf-8", "replace")
        except Exception as e:  # network error or HTTP error: back off and retry
            last = e
            time.sleep(30 * (i + 1))
    raise RuntimeError(f"download failed after {tries} tries: {url}: {last}")

def find_table(doc_text, table_id):
    doc = LH.fromstring(doc_text)
    t = doc.get_element_by_id(table_id, None)
    if t is None:  # SR sometimes ships tables inside HTML comments
        for c in re.findall(r"<!--(.*?)-->", doc_text, re.S):
            if f'id="{table_id}"' in c:
                t = LH.fromstring(c).get_element_by_id(table_id, None)
                if t is not None:
                    break
    if t is None:
        ids = re.findall(r'<table[^>]*id="([^"]+)"', doc_text)
        raise RuntimeError(f"table {table_id} not found; tables on page: {ids}")
    return t

def clean_name(s):
    s = s.replace("\xa0", " ").strip()
    s = re.sub(r"\s*NCAA$", "", s).strip()
    return s

def parse(doc_text, table_id, cols):
    t = find_table(doc_text, table_id)
    rows, seen_stats = [], set()
    for tr in t.xpath(".//tbody/tr"):
        if "thead" in (tr.get("class") or "") or "over_header" in (tr.get("class") or ""):
            continue
        cells = {c.get("data-stat"): c.text_content().strip() for c in tr.xpath("./th|./td")}
        seen_stats |= set(cells)
        name = cells.get("school_name")
        if not name:
            continue
        missing = [ds for _, ds in cols if ds not in cells]
        if missing:
            raise RuntimeError(f"{table_id}: columns {missing} not found; available: {sorted(cells)}")
        rows.append([clean_name(name)] + [cells[ds] for _, ds in cols])
    return rows

def num(x):
    return float(x) if x not in ("", None) else None

def validate(t):
    errs = []
    for k, rows in t.items():
        if len(rows) < 350:
            errs.append(f"{k}: only {len(rows)} rows")
    norm = lambda s: re.sub(r"[^a-z0-9]", "", s.lower())
    names = {k: {norm(r[0]) for r in rows} for k, rows in t.items()}
    base = names["school"]
    for k in ("opp", "adv", "advopp"):
        if names[k] != base:
            errs.append(f"{k}: school names differ from school-stats ({len(base ^ names[k])} mismatches)")
    S = t["school"]; O = {norm(r[0]): r for r in t["opp"]}
    ok_t = ok_o = 0
    for r in S:
        g, w, l = int(r[1]), int(r[2]), int(r[3])
        if w + l != g:
            errs.append(f"W+L != G for {r[0]}")
        tm, opp, fg, fg3, ft = num(r[6]), num(r[7]), num(r[9]), num(r[11]), num(r[13])
        if tm == 2 * fg + fg3 + ft:
            ok_t += 1
        o = O.get(norm(r[0]))
        if o and opp == 2 * num(o[1]) + num(o[3]) + num(o[5]):
            ok_o += 1
    if ok_t < 0.95 * len(S): errs.append(f"points check failed: {ok_t}/{len(S)}")
    if ok_o < 0.95 * len(S): errs.append(f"opponent points check failed: {ok_o}/{len(S)}")
    return errs

def main():
    out = sys.argv[1]
    today = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=-9))).date()  # Alaska standard time
    year = int(sys.argv[2]) if len(sys.argv) > 2 else season_year(today)
    os.makedirs(out, exist_ok=True)
    tables, statuses = {}, {}
    for i, (k, (slug, tid, fn, cols)) in enumerate(PAGES.items()):
        if i:
            time.sleep(6)
        url = f"https://www.sports-reference.com/cbb/seasons/men/{year}-{slug}.html"
        try:
            tables[k] = parse(get(url), tid, cols)
            statuses[k] = f"ok ({len(tables[k])} rows)"
        except Exception as e:
            statuses[k] = f"failed: {e}"[:400]
    meta = {"source": "sports-reference.com", "season": year, "fetched_at_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "stats_date_alaska": today.isoformat(), "tables": statuses}
    if len(tables) == 4:
        errs = validate(tables)
    else:
        errs = [f"{k}: {v}" for k, v in statuses.items() if not v.startswith("ok")]
    meta["status"] = "ok" if not errs else "failed"
    meta["errors"] = errs
    if not errs:  # write all four only when every check passed
        for k, (slug, tid, fn, cols) in PAGES.items():
            hdr = ["School"] + [h for h, _ in cols]
            body = tables[k]  # Sports Reference order, as before
            with open(os.path.join(out, fn), "w", encoding="utf-8") as f:
                f.write(",".join(hdr) + "\n" + "\n".join(",".join(r) for r in body) + "\n")
    with open(os.path.join(out, "meta.json"), "w") as f:
        json.dump(meta, f, indent=1)
    print(json.dumps(meta))
    sys.exit(0 if not errs else 1)

if __name__ == "__main__":
    main()
