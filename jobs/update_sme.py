"""NSE Emerge (the SME board): its list, each company's quote facts, filings, half-yearly results,
shareholding and corporate actions, into data/sme (zen.data.sme). Prices need nothing here: NSE's
bhavcopy already carries the SME series and jobs/update_prices stores them in prices_other.

    python -m jobs.update_sme                         # the nightly: the last week, a share of the facts
    python -m jobs.update_sme --backfill              # once: everything since the integrated filing began
    python -m jobs.update_sme --only results --start 2025-04-01 --end 2026-11-20

Every part is tried even if another fails; the job exits non-zero if any failed, after saving what
succeeded. Nothing here is read by a strategy (zen.data.sme says why the tables are apart).
"""

from __future__ import annotations

import argparse
import logging
import sys
import time
from datetime import date, timedelta

import pandas as pd

from zen.data import sme
from zen.data.bhavcopy import _session

PARTS = ("list", "facts", "corpactions", "shareholding", "announcements", "results")
BACKFILL_FILING_DAYS = 400           # a year of filings for each page's list, with a margin
log = logging.getLogger("update_sme")


def _windows(start: date, end: date, days: int):
    d = start
    while d <= end:
        e = min(end, d + timedelta(days=days - 1))
        yield d, e
        d = e + timedelta(days=1)


def _facts_todo(listed: pd.DataFrame, limit: int) -> dict[str, str]:
    """The symbols whose facts are oldest (never fetched first), up to `limit`: the whole board in a
    week of nights at the default, a new listing on its first night."""
    old = pd.read_parquet(sme.FACTS_FILE) if sme.FACTS_FILE.exists() else pd.DataFrame(columns=sme.FACT_COLUMNS)
    when = dict(zip(old["symbol"], pd.to_datetime(old["fetched_at"])))
    never = pd.Timestamp("2000-01-01")
    rows = sorted(listed.itertuples(), key=lambda r: (when.get(r.symbol, never), r.symbol))[:limit]
    return {r.symbol: r.series or "SM" for r in rows}


def main(argv=None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    p = argparse.ArgumentParser()
    p.add_argument("--days", type=int, default=7, help="filings, results and shareholding broadcast in the last N days")
    p.add_argument("--start", type=date.fromisoformat)
    p.add_argument("--end", type=date.fromisoformat)
    p.add_argument("--backfill", action="store_true", help="every part from its own start (results from the integrated filing)")
    p.add_argument("--facts-limit", type=int, default=90, help="quote pages a night (about 1.1 s each)")
    p.add_argument("--results-limit", type=int, default=400, help="results XBRL files a run")
    p.add_argument("--only", default=",".join(PARTS))
    p.add_argument("--reread", help="read again the results files a run recorded with this outcome (e.g. 'no half year')")
    a = p.parse_args(argv)
    parts = [x for x in a.only.split(",") if x]
    end = a.end or date.today()
    start = a.start or (end - timedelta(days=a.days))
    s = _session()
    failed = []

    listed = pd.read_parquet(sme.LIST_FILE) if sme.LIST_FILE.exists() else pd.DataFrame(columns=sme.LIST_COLUMNS)
    if "list" in parts:
        try:
            listed = sme.fetch_list(session=s)
            sme.write_list(listed)
            print(f"list: {len(listed):,} securities ({', '.join(f'{k} {v}' for k, v in listed['series'].value_counts().items())})")
        except Exception as e:                                       # noqa: BLE001
            failed.append("list")
            log.error("list: %s", e)

    if "facts" in parts and len(listed):
        try:
            todo = _facts_todo(listed, len(listed) if a.backfill else a.facts_limit)
            got = sme.fetch_facts(todo)
            held = sme.write_facts(got)
            print(f"facts: {int((got['note'] == 'ok').sum()):,} of {len(got):,} fetched | held {int((held['note'] == 'ok').sum()):,}")
        except Exception as e:                                       # noqa: BLE001 - progress is saved by write_facts only on success
            failed.append("facts")
            log.error("facts: %s", e)

    if "corpactions" in parts:
        try:
            ca_from = date(2015, 1, 1) if a.backfill else end - timedelta(days=120)
            ca = sme.fetch_corpactions(ca_from, end + timedelta(days=60), session=s)
            sme.write_corpactions(ca)
            print(f"corporate actions: {len(ca):,} ({int(ca['factor'].notna().sum()) if len(ca) else 0} splits or bonuses)")
        except Exception as e:                                       # noqa: BLE001
            failed.append("corpactions")
            log.error("corporate actions: %s", e)

    if "shareholding" in parts:
        try:
            sh_from = date(2024, 1, 1) if a.backfill else end - timedelta(days=max(a.days, 30))
            sh = sme.fetch_shareholding(sh_from, end, session=s)
            sme.write_shareholding(sh)
            print(f"shareholding: {len(sh):,} filings, {sh['symbol'].nunique() if len(sh) else 0:,} companies")
            if sh.empty and (end - sh_from).days >= 14:
                raise RuntimeError("no SME shareholding filing in two weeks: the fetch failed")
        except Exception as e:                                       # noqa: BLE001
            failed.append("shareholding")
            log.error("shareholding: %s", e)

    if "announcements" in parts:
        try:
            an_from = end - timedelta(days=BACKFILL_FILING_DAYS) if a.backfill else start
            n = 0
            for w0, w1 in _windows(an_from, end, 30):         # a day a request (announcements.fetch); a month at a time
                an = sme.fetch_announcements(w0, w1, session=s, strict=not a.backfill)
                sme.write_announcements(an)
                n += len(an)
                if a.backfill:
                    time.sleep(2)
            print(f"announcements: {n:,} from {an_from} to {end}")
        except Exception as e:                                       # noqa: BLE001
            failed.append("announcements")
            log.error("announcements: %s", e)

    if "results" in parts:
        try:
            r_from = sme.RESULTS_FROM if a.backfill else start
            n_files = n_rows = bad = 0
            for w0, w1 in _windows(r_from, end, 61):          # the listing pages through a window; two months keep it short
                rows, tried = sme.fetch_results(w0, w1, session=s, tried=sme.tried_urls(),
                                                limit=None if a.backfill else a.results_limit)
                sme.write_results(rows)                       # saved window by window: a stopped backfill resumes
                sme.save_tried(tried)
                n_files, n_rows = n_files + len(tried), n_rows + len(rows)
                bad += int((rows["income_ties"] == False).sum() + (rows["profit_ties"] == False).sum()) if len(rows) else 0  # noqa: E712
            print(f"results: {n_files:,} files read, {n_rows:,} periods ({bad} lines that do not add up)")
        except Exception as e:                                       # noqa: BLE001
            failed.append("results")
            log.error("results: %s", e)

    if a.reread:
        try:
            t = pd.read_csv(sme.TRIED_FILE, parse_dates=["period_end", "broadcast_dt"])
            again = t[t["outcome"] == a.reread]
            rows, tried = sme.read_listed(again[["symbol", "period_end", "broadcast_dt", "xbrl_url"]], s)
            sme.write_results(rows)
            sme.save_tried(tried)
            print(f"read again: {len(again):,} files, {len(rows):,} periods, outcomes {pd.Series([x['outcome'] for x in tried]).value_counts().to_dict()}")
        except Exception as e:                                       # noqa: BLE001
            failed.append("reread")
            log.error("reread: %s", e)

    if failed:
        print(f"failed: {', '.join(failed)}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
