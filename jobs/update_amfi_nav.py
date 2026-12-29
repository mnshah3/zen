"""Mutual fund NAVs from AMFI into data/mf_nav (zen/data/amfi_nav.py says what is kept and why).

    python -m jobs.update_amfi_nav                      # the sessions since the last one stored, and the ten days before it again
    python -m jobs.update_amfi_nav --since 2026-10-01   # every session from this date again
    python -m jobs.update_amfi_nav --monthly 2018-06    # backfill: the last session of each month
    python -m jobs.update_amfi_nav --dir ../data/mf_nav # into another folder (zen-portfolios keeps them)

AMFI's terms allow personal, non-commercial use only and forbid publishing, so the NAVs are never
committed to zen (public): zen-portfolios, a private repository, keeps them.

The backfill reads one session a month (about 1.2 MB each), enough to compare returns over months
and years; from the first daily run on, every session is kept.

A day's NAVs arrive through the evening: some funds by nine, most by eleven, a few the next day. So a
stored date says only that somebody had published. Each run reads the last RECHECK_DAYS days again and the
newest read wins (29 Dec 2026: one early fund had closed 23, 24 and 28 Dec to the other 827).
"""

from __future__ import annotations

import argparse
import logging
import time
from datetime import date, timedelta
from pathlib import Path

import duckdb
import pandas as pd
import requests

from zen.data import amfi_nav

log = logging.getLogger("update_amfi_nav")
RECHECK_DAYS = 10


def read_from(have: set, today: date) -> date:
    """The first day to read: RECHECK_DAYS before the last date stored, so a day stored in part is filled."""
    return (min(max(have), today) if have else today) - timedelta(days=RECHECK_DAYS)


def month_end_sessions(start: str, until: date) -> list[date]:
    """The last NSE session of each month from `start` (YYYY-MM) to the month before `until`."""
    con = duckdb.connect("data/zen.duckdb", read_only=True)
    days = pd.to_datetime(pd.Series([r[0] for r in con.execute("SELECT DISTINCT date FROM prices WHERE date >= ?",
                                                                 [pd.Timestamp(start + "-01").date()]).fetchall()]))
    con.close()
    last = days.groupby(days.dt.to_period("M")).max()
    return [d.date() for p, d in last.items() if p < pd.Period(until, "M")]


def main(argv=None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--monthly", metavar="YYYY-MM", help="backfill the last session of each month from this month")
    ap.add_argument("--since", metavar="YYYY-MM-DD", help="read every session from this date again (90 days at most)")
    ap.add_argument("--dir", default=str(amfi_nav.NAV_DIR), help="where the NAV files are kept")
    a = ap.parse_args(argv)
    root = Path(a.dir)
    s = requests.Session()
    have = amfi_nav.stored_dates(root)
    if a.monthly:
        for d in month_end_sessions(a.monthly, date.today()):
            if d in have:
                continue
            for back in range(4):                      # a session AMFI published nothing for: the day before
                df = amfi_nav.fetch(s, d - timedelta(days=back), d - timedelta(days=back))
                if len(df):
                    break
                time.sleep(1)
            log.info("%s: %s rows%s", d, amfi_nav.store(df, root), "" if len(df) and df["date"].iloc[0] == d else f" (from {df['date'].iloc[0] if len(df) else 'nothing'})")
            time.sleep(1)
        return 0
    end = date.today()
    start = date.fromisoformat(a.since) if a.since else read_from(have, end)
    df = amfi_nav.fetch(s, start, end)
    log.info("%s to %s: %s rows over %s sessions", start, end, amfi_nav.store(df, root), df["date"].nunique() if len(df) else 0)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
