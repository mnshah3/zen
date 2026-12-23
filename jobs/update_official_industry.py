"""Official monthly industry statistics into data/industry (zen.data.official_industry): the Index of Industrial
Production, the Consumer and Wholesale Price Indices and quarterly GDP growth from MoSPI's API, and the eight core industries from the Office of the Economic
Adviser's workbooks, each month with the day it became public.

    python -m jobs.update_official_industry               # this year and last: new months and revisions
    python -m jobs.update_official_industry --backfill    # every month the sources hold (run once)

Release dates. IIP and CPI by MoSPI's release calendar (official_industry.calendar_release). The core industries by
each month's own press release: its embargo or date line, read by fixed rules from the PDF's first page; the newest
release by the date in its name on the download page. A month with no readable release keeps no date, and the pages
show it as undated rather than guess.

Research data: no strategy reads it. A source that fails is logged and the others go on; the job fails only when
every source fails.
"""
from __future__ import annotations

import argparse
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from zen.data import official_industry as oi

log = logging.getLogger(__name__)
BASES_IIP = ("2011-12", "2022-23")
ICI_BASES = ("2011-12", "2022-23")          # the 2004-05 workbook ends in 2017 and no kept series reads it
CPI_2024_FROM = pd.Timestamp(2025, 1, 1)    # base 2024's first month


def fetch_all(session, years: list[int] | None, months_2024: list[pd.Timestamp]) -> tuple[pd.DataFrame, dict, list, list]:
    """Every kept series' months from the three sources: (rows, the ICI download page's newest release, sources
    read, sources failed)."""
    parts, ok, failed, latest = [], [], [], None
    for base in BASES_IIP:
        try:
            parts.append(oi.fetch_iip(session, base, years))
            ok.append(f"IIP {base}")
        except Exception as e:                       # noqa: BLE001 - the other sources go on
            failed.append(f"IIP {base}")
            log.warning("IIP %s not read (%s: %s)", base, type(e).__name__, e)
    try:
        parts.append(oi.fetch_cpi(session, "2012", years))
        ok.append("CPI 2012")
    except Exception as e:                           # noqa: BLE001
        failed.append("CPI 2012")
        log.warning("CPI 2012 not read (%s: %s)", type(e).__name__, e)
    try:
        parts.append(oi.fetch_cpi(session, "2024", months=months_2024))
        ok.append("CPI 2024")
    except Exception as e:                           # noqa: BLE001
        failed.append("CPI 2024")
        log.warning("CPI 2024 not read (%s: %s)", type(e).__name__, e)
    for base in BASES_IIP:                          # WPI and GDP have the same two bases as IIP
        for name, fetch in (("WPI", oi.fetch_wpi), ("GDP", oi.fetch_gdp)):
            try:
                parts.append(fetch(session, base))
                ok.append(f"{name} {base}")
            except Exception as e:                   # noqa: BLE001
                failed.append(f"{name} {base}")
                log.warning("%s %s not read (%s: %s)", name, base, type(e).__name__, e)
    try:
        page = oi.oea_get(session, oi.ICI_PAGE).text
        latest = oi.ici_latest_release(page)
        for base, url in oi.ici_workbooks(page).items():
            if base in ICI_BASES:
                parts.append(oi.ici_points(oi.oea_get(session, url).content, base, url))
                ok.append(f"core industries {base}")
    except Exception as e:                           # noqa: BLE001
        failed.append("core industries")
        log.warning("core industries not read (%s: %s)", type(e).__name__, e)
    parts = [p for p in parts if len(p)]
    rows = pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(columns=["series", "base", "period", "value", "yoy"])
    return dedupe(rows), latest, ok, failed


def dedupe(rows: pd.DataFrame) -> pd.DataFrame:
    """One row a (series, base, month). 2 Dec 2026: MoSPI's CPI 2012 answer lists Jun 2022 and Aug 2023 of food and
    beverages twice, identical. One copy of an identical month is kept; a month whose copies differ is left out and
    named, not guessed."""
    key = ["series", "base", "period"]
    dup = rows[rows.duplicated(key, keep=False)]
    if not len(dup):
        return rows
    g = dup.groupby(key).agg(nv=("value", lambda x: x.nunique(dropna=False)), ny=("yoy", lambda x: x.nunique(dropna=False)))
    bad = g[(g["nv"] > 1) | (g["ny"] > 1)].index
    if len(bad):
        log.warning("left out, the source gives two different figures: %s", [f"{k[0]} {k[2]:%b %Y}" for k in bad])
        rows = rows[~rows.set_index(key).index.isin(bad)]
    return rows.drop_duplicates(key).reset_index(drop=True)


def ici_dates(session, months: set, latest) -> dict:
    """{month: release date} for the core-industries months asked for, from the press release archive and the newest
    release on the download page."""
    out = {}
    if not months:
        return out
    try:
        archive = oi.ici_archive(oi.oea_get(session, oi.ICI_ARCHIVE).text)
    except Exception as e:                           # noqa: BLE001 - those months stay undated
        log.warning("core industries release archive not read (%s: %s)", type(e).__name__, e)
        archive = []
    for m, url in archive:
        if m not in months:
            continue
        try:
            d = oi.ici_release_date(oi.pdf_text(oi.oea_get(session, url).content))
        except Exception as e:                       # noqa: BLE001
            log.warning("core industries release for %s not read (%s)", m.strftime("%b %Y"), type(e).__name__)
            d = None
        if d:
            out[m] = d
    if latest:
        # the newest release, named by its date on the download page, is for the month before its own (20 Nov 2026: Oct)
        rel = latest[1]
        m = (pd.Timestamp(rel.year, rel.month, 1) - pd.DateOffset(months=1)).normalize()
        if m in months and m not in out:
            out[m] = rel
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--backfill", action="store_true", help="every month the sources hold")
    ap.add_argument("--root", default=".", help="the repository root (data/industry and data/indices under it)")
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    import requests
    root, seen = Path(a.root), datetime.now(timezone.utc)
    s = requests.Session()
    years = None if a.backfill else [seen.year - 1, seen.year]
    start = CPI_2024_FROM if a.backfill else max(CPI_2024_FROM, pd.Timestamp(seen.year - 1, 1, 1))
    months_2024 = list(pd.date_range(start, pd.Timestamp(seen.date()), freq="MS"))
    rows, latest, ok, failed = fetch_all(s, years, months_2024)
    if not ok:
        log.error("no source answered: %s", ", ".join(failed))
        return 1
    cal = oi.Calendar(oi.nse_sessions(root))
    # the core-industries months not stored yet need their press releases
    need = set()
    for key, g in rows[rows["series"].astype(str).str.startswith("ici_")].groupby("series"):
        st = oi.load(key, root)
        have = set(pd.to_datetime(st["period"])) if len(st) else set()
        need |= set(pd.to_datetime(g["period"])) - have
    ici = ici_dates(s, need, latest)

    def release_of(series, period):
        src = oi.BY_KEY[series].source
        if src == "ici":
            d = ici.get(pd.Timestamp(period))
            return (d, "the month's press release") if d else (None, "no release date read")
        d = oi.calendar_release(series, period, cal)
        basis = {"wpi": "the WPI release calendar (the 14th at noon)", "nas": "the GDP release calendar (end of the second month)"}
        return (d, basis.get(src, "MoSPI's release calendar")) if d else (None, "no release rule for this month")

    added = 0
    for key, g in rows.groupby("series"):
        add = oi.merge(oi.load(key, root), g, seen, release_of, backfill=a.backfill)
        added += oi.append(key, add, root)
    print(f"official industry series: {added} rows added; read {', '.join(ok)}" + (f"; failed {', '.join(failed)}" if failed else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
