"""Read who holds each company's public float from its shareholding filings
(zen.data.shareholding_detail).

    python -m jobs.update_shareholding_detail               # every filing not yet read
    python -m jobs.update_shareholding_detail --limit 400   # at most 400 this run, the newest
    python -m jobs.update_shareholding_detail --no-archive  # do not rebuild the archive's table
    python -m jobs.update_shareholding_detail --new-only    # skip filings read before a field was added
    python -m jobs.update_shareholding_detail --rows-out F  # also keep this run's rows in F (parquet)
    python -m jobs.update_shareholding_detail --merge-rows F  # only merge the rows in F into data/
    python -m jobs.update_shareholding_detail --holders-only --since 2026-03-31 --limit 2000
                                                            # only the named holders (zen.data.shp_holders) of filings
                                                            # read before they were kept, periods from --since on
    python -m jobs.update_shareholding_detail --merge-holders F  # only merge the holder rows in F into data/shp_holders

Each filing read also keeps its named holder lines in data/shp_holders (3 Dec 2026), from the same download.

A run's rows are merged into the yearly files, one row a filing (write() keeps the last), so
writing the same rows again on top of newer files loses and doubles nothing. The backfill
workflow relies on that: when another job has pushed new versions of the same files, it starts
again from those and merges the rows it kept with --rows-out.

The filings are the ones data/shareholding already lists, read from those files, so this needs
no archive and runs on a fresh checkout (the backfill workflow uses --no-archive). Documents
are read in batches and each batch is written before the next. Optional research data:
nothing in zen's strategies reads it. The last line printed is the count still to read, for a
workflow that wants to run again until there are none.
"""

from __future__ import annotations

import argparse
import logging

import pandas as pd

from zen.data import shareholding_detail as detail
from zen.data import shp_holders

BATCH = 250


def main(argv=None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    p = argparse.ArgumentParser()
    p.add_argument("--limit", type=int)
    p.add_argument("--pause", type=float, default=0.3, help="seconds between downloads")
    p.add_argument("--no-archive", action="store_true", help="leave the archive alone (a checkout without one)")
    p.add_argument("--new-only", action="store_true",
                   help="only filings never read, not ones read before a field was added (the daily job's way: "
                        "re-reading is for the backfill workflow, so the two never write the same files)")
    p.add_argument("--rows-out", help="also keep every row this run reads in this parquet file")
    p.add_argument("--merge-rows", help="merge the rows in this parquet file into data/ and do nothing else")
    p.add_argument("--holders-only", action="store_true",
                   help="read only the named holders of filings whose holders are not kept yet (writes data/shp_holders only)")
    p.add_argument("--since", help="with --holders-only: periods ending on or after this date (YYYY-MM-DD)")
    p.add_argument("--merge-holders", help="merge the holder rows in this parquet file into data/shp_holders and do nothing else")
    a = p.parse_args(argv)

    if a.merge_holders:
        rows = pd.read_parquet(a.merge_holders)
        shp_holders.write(rows)
        print(f"holders: merged {len(rows):,} rows from {a.merge_holders}")
        return 0

    if a.merge_rows:
        rows = pd.read_parquet(a.merge_rows)
        detail.write(rows)
        print(f"shareholding detail: merged {len(rows):,} rows from {a.merge_rows}")
        return 0

    docs = detail.documents()
    if a.holders_only:
        return _holders_only(docs, a)
    waiting = docs[~docs["record_id"].astype(str).isin(detail.stored_ids(complete=not a.new_only))]
    # Newest first, always: old filings NSE no longer serves stay unread, and read first they
    # would end each run (fetch stops after a run of failures) before the new ones were reached.
    todo = waiting.iloc[::-1]
    if a.limit:
        todo = todo.head(a.limit)
    read = split = failed = 0
    kept = []
    for at in range(0, len(todo), BATCH):
        batch = todo.iloc[at:at + BATCH]
        named: list = []
        rows, missed = detail.fetch(batch, pause=a.pause, holders=named)
        detail.write(rows)
        shp_holders.write(named)
        if a.rows_out and len(rows):
            kept.append(rows)
            pd.concat(kept, ignore_index=True).to_parquet(a.rows_out, index=False)   # whole file each batch
        read += len(rows)
        failed += missed
        split += int(rows["has_split"].sum()) if len(rows) else 0
        logging.info("shareholding detail: %d of %d documents done", min(at + BATCH, len(todo)), len(todo))
        if len(rows) + missed < len(batch):       # fetch gave up: NSE is refusing
            break
    n = None
    if not a.no_archive:
        from zen.data import store
        con = store.connect()
        try:
            n = detail.rebuild(con)
            shp_holders.rebuild(con)
        finally:
            con.close()
    left = len(waiting) - read
    print(f"shareholding detail: {len(todo):,} documents to read, {read:,} read ({split:,} with the split), "
          f"{failed:,} not fetched" + (f" | table {n:,} rows" if n is not None else ""))
    print(f"remaining={left}")
    return 1 if len(todo) and read == 0 else 0


def _holders_only(docs: pd.DataFrame, a) -> int:
    """The named holders of filings read before they were kept: newest first, in batches, each written before the next."""
    waiting = docs[~docs["record_id"].astype(str).isin(shp_holders.stored_ids())]
    if a.since:
        waiting = waiting[pd.to_datetime(waiting["period_end"]) >= pd.Timestamp(a.since)]
    todo = waiting.iloc[::-1]
    if a.limit:
        todo = todo.head(a.limit)
    read = failed = lines = 0
    kept = []
    for at in range(0, len(todo), BATCH):
        batch = todo.iloc[at:at + BATCH]
        named: list = []
        rows, missed = detail.fetch(batch, pause=a.pause, holders=named)
        shp_holders.write(named)
        if a.rows_out and named:                  # with --rows-out, this run's holder rows, for --merge-holders
            kept.append(pd.DataFrame(named, columns=shp_holders.COLUMNS))
            pd.concat(kept, ignore_index=True).to_parquet(a.rows_out, index=False)
        read += len(rows)
        failed += missed
        lines += sum(1 for r in named if r.get("line") is not None)
        logging.info("holders: %d of %d documents done", min(at + BATCH, len(todo)), len(todo))
        if len(rows) + missed < len(batch):       # fetch gave up: NSE is refusing
            break
    if not a.no_archive:
        from zen.data import store
        con = store.connect()
        try:
            shp_holders.rebuild(con)
        finally:
            con.close()
    print(f"holders: {len(todo):,} documents to read, {read:,} read, {lines:,} holder lines, {failed:,} not fetched")
    print(f"remaining={len(waiting) - read}")
    return 1 if len(todo) and read == 0 else 0


if __name__ == "__main__":
    raise SystemExit(main())
