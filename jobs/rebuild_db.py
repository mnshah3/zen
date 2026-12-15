"""Rebuild the DuckDB archive from committed parquet.

The database is derived data and is never committed, so any fresh checkout --
including every GitHub Actions run -- starts without one. This reconstructs it.

REBUILD EVERY TABLE, NOT THE ONES SOMEONE REMEMBERED

An earlier version rebuilt prices and announcements only. That was invisible
locally, where the database had accumulated corpactions and indices from
backfills run months earlier, and fatal in CI, where nothing exists that this
job does not create. The daily brief died on

    CatalogException: Table with name corpactions does not exist

the first morning a chart needed corporate-action adjustment -- a bug that
could only ever appear on the runner, in a table this job silently declined to
build.

So the list below is the archive. A table with parquet on disk and no entry
here is a failure waiting for the first query that needs it.
"""

from __future__ import annotations

import logging

from zen.data import (announcements, bank_results, bse_announcements, corpactions, events, financials, indices,
                      market_daily, shareholding, shareholding_detail, shp_holders, statements, store)
from zen.data import amfi_nav, brsr, bse_results, fpi_sectors, index_members, insider, ratings, rpt, segments, sme

log = logging.getLogger(__name__)

# Tables the daily brief and the signal check read directly. A failure in one
# of these is fatal, because the alternative is an email built on a table that
# silently came back empty.
# financials became required on 2026-09-24. A failed rebuild used to leave the
# table empty with only a warning, and every strategy reads it.
REQUIRED = ("prices", "announcements", "corpactions", "indices", "financials")


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    con = store.connect()
    counts, failed = {}, []

    builders = [
        ("prices", lambda: store.rebuild_from_parquet(con)),
        # Non-EQ/BE series (trade-for-trade and others), kept apart so the
        # universe reads exactly what it always did (spec Clarification 34).
        ("prices_other", lambda: store.rebuild_other_from_parquet(con)),
        ("announcements", lambda: announcements.rebuild_from_parquet(con)),
        ("corpactions", lambda: corpactions.rebuild_from_parquet(con)),
        ("indices", lambda: indices.rebuild_from_parquet(con)),
        ("financials", lambda: financials.rebuild_from_parquet(con)),
        # Optional (not in REQUIRED): research data for the dashboard, used by no strategy.
        ("shareholding", lambda: shareholding.rebuild_shareholding(con)),
        ("pledges", lambda: shareholding.rebuild_pledges(con)),
        ("shareholding_detail", lambda: shareholding_detail.rebuild(con)),
        ("shp_holders", lambda: shp_holders.rebuild(con)),            # named holders: promoter group, 1% and more, SBOs
        ("bank_results", lambda: bank_results.rebuild(con)),
        ("statements", lambda: statements.rebuild(con)),
        ("events", lambda: events.rebuild(con)),
        ("bse_announcements", lambda: bse_announcements.rebuild(con)),
        ("market_daily", lambda: market_daily.rebuild(con)),         # delivery, deals, fii_dii, surveillance
        ("mf_nav", lambda: amfi_nav.rebuild(con)),                    # mutual fund NAVs (AMFI)
        ("bse_results", lambda: bse_results.rebuild(con)),            # BSE's results; local files only
        ("insider", lambda: insider.rebuild(con)),                    # insider trades (SEBI PIT, NSE)
        ("fpi_sectors", lambda: fpi_sectors.rebuild(con)),            # FPI investment by sector (NSDL, fortnightly)
        ("index_members", lambda: index_members.rebuild(con)),        # NSE index constituents, each list as first read
        ("ratings", lambda: ratings.rebuild(con)),                    # credit rating actions, read from the filings
        ("segments", lambda: segments.rebuild(con)),                  # revenue and profit by business segment
        ("rpt", lambda: rpt.rebuild(con)),                            # related-party transactions, half-yearly
        ("brsr", lambda: brsr.rebuild(con)),                          # what each company does, from its BRSR
        ("sme", lambda: sme.rebuild(con)),                            # NSE Emerge: list, facts, filings, results (sme_* tables)
    ]

    try:
        for name, build in builders:
            try:
                counts[name] = build()
            except Exception as e:                               # noqa: BLE001
                failed.append(name)
                log.error("%s: rebuild failed -- %s", name, e)
        cov = store.coverage(con)
    finally:
        con.close()

    log.info("rebuilt %s | %s to %s | %s sessions | %s symbols",
             " | ".join(f"{k} {v:,}" for k, v in counts.items()),
             cov["first"], cov["last"], f"{cov['trading_days']:,}",
             f"{cov['symbols']:,}")

    fatal = [t for t in failed if t in REQUIRED]
    if fatal:
        log.error("required tables missing: %s -- refusing to continue", ", ".join(fatal))
        return 1
    if failed:
        log.warning("optional tables missing: %s", ", ".join(failed))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
