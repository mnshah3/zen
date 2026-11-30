"""Fetch quarterly financials from NSE integrated filings.

    python -m jobs.update_financials --days 30
    python -m jobs.update_financials --start 2025-01-01 --end 2026-09-30
    python -m jobs.update_financials --symbol RELIANCE
"""

from __future__ import annotations

import argparse
import logging
import time
from datetime import date, timedelta

import pandas as pd

from zen.data import financials as fin, freshness, rpt, segments, store, xbrl_cache

log = logging.getLogger(__name__)
CHUNK_DAYS = 30          # one results-season slice at a time
FLUSH_EVERY = 400
RETRY_PAUSE = 30         # seconds before the failed downloads are tried again
RETRY_GAP = 0.5          # seconds between them the second time
FAILED = object()        # take(): the document could not be downloaded or parsed


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    p = argparse.ArgumentParser()
    p.add_argument("--days", type=int, default=30)
    p.add_argument("--start", type=date.fromisoformat)
    p.add_argument("--end", type=date.fromisoformat)
    p.add_argument("--symbol")
    args = p.parse_args()

    con = store.connect()
    fin.ensure_schema(con)

    if args.symbol:
        df = fin.fetch(symbol=args.symbol)
        fin.write_parquet(df)
        added = fin.upsert(con, df)
        print(f"{args.symbol}: {len(df)} filings, {added} new")
        con.close()
        return 0

    end = args.end or date.today()
    start = args.start or (end - timedelta(days=args.days))

    # Documents already stored are skipped, by XBRL URL. Skipping by (symbol,
    # quarter, basis) instead, as this used to, meant a company's revised
    # filing was never fetched, so the live archive and a backfilled one held
    # different versions of the same quarter. Revisions are kept: the engine
    # uses whichever version had been broadcast by each decision date.
    have = set()
    try:
        have = {fin.doc_key(r[0]) for r in con.execute("SELECT xbrl_url FROM financials").fetchall()}
    except Exception:                                            # noqa: BLE001
        pass
    log.info("%d filing documents already stored", len(have))

    total_new, buf, cur = 0, [], start
    failed_windows, retry = [], []
    seg_rows: list[dict] = []                # segments of the documents fetched (zen.data.segments)
    rpt_rows: list[dict] = []                # related-party transactions in them (zen.data.rpt)

    def take(meta, session):
        """One filing: its derived row (None when it carries no figures), or FAILED when it could not be
        downloaded or parsed. A stored copy is read instead of downloaded; a download is stored before
        it is parsed (zen/data/xbrl_cache.py)."""
        nonlocal seg_rows, rpt_rows
        try:
            content = xbrl_cache.get(meta["xbrl_url"])
            if content is None:
                resp = session.get(meta["xbrl_url"], timeout=60)
                resp.raise_for_status()
                content = resp.content
                xbrl_cache.put(meta["xbrl_url"], content)
            facts = fin.parse_xbrl(content)
        except Exception:                                        # noqa: BLE001
            return FAILED
        try:                        # revenue and profit by segment from the same document
            seg_rows += segments.rows_for(meta, segments.parse_segments(content))
        except Exception:                                        # noqa: BLE001
            pass
        try:                        # and the related-party transactions a half year's standalone filing discloses
            rpt_rows += rpt.rows_for(meta, rpt.parse_rpt(content))
        except Exception:                                        # noqa: BLE001
            pass
        if not facts:
            return None
        have.add(fin.doc_key(meta["xbrl_url"]))
        return fin._derive({**meta, **facts})

    def store_rows(rows) -> int:
        nonlocal buf
        df = pd.DataFrame(rows).reindex(columns=fin.COLUMNS)
        # Parquet first. The database is rebuilt from parquet, so a row
        # that reached the database but not the file would be skipped
        # by every later run and then vanish at the next rebuild.
        buf.append(df)
        if sum(len(b) for b in buf) >= FLUSH_EVERY:
            fin.write_parquet(pd.concat(buf, ignore_index=True))
            buf = []
        return fin.upsert(con, df)
    while cur <= end:
        stop = min(cur + timedelta(days=CHUNK_DAYS), end)
        try:
            idx = fin.listing(start=cur, end=stop)
        except Exception as e:                                   # noqa: BLE001
            # Keep going so one bad window does not cost the others, but
            # remember it: the run must end in failure, not quietly succeed
            # with a month missing.
            log.error("%s to %s: listing failed (%s)", cur, stop, e)
            failed_windows.append(f"{cur}..{stop}")
            cur = stop + timedelta(days=1)
            continue

        if not idx.empty:
            # one document under either of NSE's hosts is one document (fin.doc_key)
            k = idx["xbrl_url"].map(fin.doc_key)
            idx = idx[~k.isin(have) & ~k.duplicated()]

        if not idx.empty:
            session = fin._session()
            rows = []
            for meta in idx.to_dict("records"):
                row = take(meta, session)
                if row is FAILED:
                    retry.append(meta)
                elif row is not None:
                    rows.append(row)
            if rows:
                total_new += store_rows(rows)
                log.info("%s to %s: +%d (total %d)", cur, stop, len(rows), total_new)
        cur = stop + timedelta(days=1)

    # A second pass over the downloads that failed, after a pause and slower (2 Nov 2026: 246 of the
    # week's filings failed within 35 seconds, NSE refusing the burst, among them Reliance's and
    # NTPC's results, and the evening's export went without them)
    failed_docs = 0
    if retry:
        log.warning("%d documents failed; trying them again after %d seconds", len(retry), RETRY_PAUSE)
        time.sleep(RETRY_PAUSE)
        session, rows = fin._session(), []
        for meta in retry:
            row = take(meta, session)
            if row is FAILED:
                failed_docs += 1                # not in `have`, so retried next run
            elif row is not None:
                rows.append(row)
            time.sleep(RETRY_GAP)
        if rows:
            total_new += store_rows(rows)
            log.info("second pass: +%d (total %d)", len(rows), total_new)

    if buf:
        fin.write_parquet(pd.concat(buf, ignore_index=True))
    if seg_rows:
        segments.write_parquet(pd.DataFrame(seg_rows))
        log.info("segments: %d rows from %d filings", len(seg_rows), len({r["xbrl_url"] for r in seg_rows}))
    if rpt_rows:
        rpt.write_parquet(pd.DataFrame(rpt_rows))
        log.info("related-party transactions: %d rows from %d filings", len(rpt_rows), len({r["xbrl_url"] for r in rpt_rows}))

    stats = con.execute(
        "SELECT count(*), count(DISTINCT symbol), count(*) FILTER (WHERE has_balance_sheet), "
        "min(period_end), max(period_end) FROM financials").fetchone()
    con.close()
    print(f"added {total_new:,} | total {stats[0]:,} filings, {stats[1]:,} companies, "
          f"{stats[2]:,} with balance sheet | {stats[3]} to {stats[4]}")
    if failed_docs:
        print(f"{failed_docs} documents failed to download or parse; they will be retried")
    if failed_windows:
        print(f"LISTING FAILED for {len(failed_windows)} window(s): {', '.join(failed_windows)}")
        return 1
    freshness.record("financials")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
