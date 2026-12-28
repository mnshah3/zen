"""India's economy and the world's into data/economy (zen.data.economy): CPI divisions and groups, core CPI (computed),
services, GVA by industry, the WPI tree, jobs, RBI's weekly supplement, effective exchange rates, leading indicators,
IMF forecasts and US rates and prices, each value with its release date.

    python -m jobs.update_economy                      # the recent past: new values and revisions
    python -m jobs.update_economy --backfill --titles rbi_titles.json   # everything the sources hold (run once)
    python -m jobs.update_economy --only cpi           # one dataset by the start of its name

Research data: no strategy reads it. A source that fails is logged and the others go on; the job fails only when every
source fails.
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import date, datetime, timezone
from pathlib import Path

import pandas as pd

from zen.data import economy as ec
from zen.data import macro
from zen.data import official_industry as oi

log = logging.getLogger(__name__)
CPI24_FROM = pd.Timestamp(2025, 1, 1)
WPI22_FROM = pd.Timestamp(2023, 4, 1)
WPI11 = (pd.Timestamp(2012, 4, 1), pd.Timestamp(2024, 3, 1))     # base 2011-12, one year past the new base's start
WSS_FROM = date(2016, 1, 1)


def months(a: pd.Timestamp, b: pd.Timestamp) -> list[pd.Timestamp]:
    return list(pd.date_range(a, b, freq="MS"))


def save(name, fresh, root, seen, cal, backfill) -> int:
    add = ec.merge(name, ec.load(name, root), fresh, seen, cal, backfill=backfill)
    return ec.append(name, add, root)


def weights(session, root: Path) -> pd.DataFrame:
    """The CPI weights file (base 2024 from MoSPI's workbook, base 2012 from the press release figures), read once."""
    p = root / ec.DIR / "cpi_weights.parquet"
    if p.exists():
        return pd.read_parquet(p)
    r = session.get(ec.CPI24_WEIGHTS_URL, timeout=ec.TIMEOUT, headers=ec.BROWSER)
    r.raise_for_status()
    w = pd.concat([ec.cpi24_weights(r.content), ec.cpi12_weights()], ignore_index=True)
    p.parent.mkdir(parents=True, exist_ok=True)
    w.to_parquet(p, index=False)
    return w


def wss_list(session, root: Path, backfill: bool, titles: Path | None, today: date) -> list:
    """WSS extracts not stored yet: from this month's and last month's archive pages, and for a backfill also a cache of
    RBI's archive titles."""
    rows = []
    if backfill and titles:
        t = json.loads(titles.read_text(encoding="utf-8"))
        rows = [tuple(x) for v in t.values() for x in v]
    for k in (1, 0):
        m = (pd.Timestamp(today).replace(day=1) - pd.DateOffset(months=k))
        rows += macro.archive_month(session, m.year, m.month)
    rel = [(d, p) for d, p in ec.wss_releases(rows) if d >= WSS_FROM]
    st = ec.load("rbi", root)
    done = set(st["source_url"]) if len(st) else set()
    return [(d, p) for d, p in rel if ec.RBI_RELEASE.format(prid=p) not in done]


def mpc_check(session, root: Path, today: date) -> None:
    """data/economy/mpc_schedule.json: the schedule in the code, plus any newer RBI schedule release in this month's
    archive (RBI publishes the next year's dates in March)."""
    sched = {k: dict(v) for k, v in ec.MPC_SCHEDULE.items()}
    try:
        rows = macro.archive_month(session, today.year, today.month)
        for d, prid, title in rows:
            if "meeting schedule of the monetary policy committee" in str(title).lower():
                fy = str(title).strip()[-9:].replace("-20", "-")[-7:]
                if fy not in sched:
                    days = ec.mpc_schedule(macro.release_text(session, int(prid)))
                    if len(days) >= 4:
                        sched[fy] = {"prid": int(prid), "days": days}
    except Exception as e:                           # noqa: BLE001 - the coded schedule stands
        log.warning("MPC schedule check not done (%s: %s)", type(e).__name__, e)
    p = root / ec.DIR / "mpc_schedule.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(sched, indent=1), encoding="utf-8")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--backfill", action="store_true", help="everything the sources hold")
    ap.add_argument("--root", default=".", help="the repository root (data/economy and data/indices under it)")
    ap.add_argument("--only", help="datasets by the start of their names, comma separated")
    ap.add_argument("--titles", help="a JSON cache of RBI's press release archive (for the WSS backfill)")
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    import requests
    root, seen = Path(a.root), datetime.now(timezone.utc)
    today = seen.date()
    s = requests.Session()
    cal = oi.Calendar(oi.nse_sessions(root))
    want = [x.strip() for x in (a.only or "").split(",") if x.strip()]
    run = lambda name: not want or any(name.startswith(w) for w in want)          # noqa: E731
    this_month = pd.Timestamp(today).replace(day=1)
    recent = months(this_month - pd.DateOffset(months=3), this_month)
    ok, failed, added = [], [], 0

    def step(name, fn):
        nonlocal added
        if not run(name):
            return
        try:
            n = fn()
            added += n
            ok.append(f"{name} +{n}")
        except Exception as e:                       # noqa: BLE001 - the other sources go on
            failed.append(name)
            log.warning("%s not read (%s: %s)", name, type(e).__name__, e)

    step("cpi24", lambda: save("cpi24", ec.fetch_cpi24(s, months(CPI24_FROM, this_month) if a.backfill else recent),
                               root, seen, cal, a.backfill))
    if a.backfill:
        step("cpi12", lambda: save("cpi12", ec.fetch_cpi12(s), root, seen, cal, True))

    def core():
        w = weights(s, root)
        pts = ec.core_points(ec.load("cpi24", root), ec.load("cpi12", root), w[w["base"] == "2024"])
        return save("core", pts, root, seen, cal, a.backfill)
    step("core", core)
    step("isp", lambda: save("isp", ec.fetch_isp(s), root, seen, cal, a.backfill))

    def nas():
        parts = [ec.fetch_nas(s, "2022-23")] + ([ec.fetch_nas(s, "2011-12")] if a.backfill else [])
        return save("nas", pd.concat(parts, ignore_index=True), root, seen, cal, a.backfill)
    step("nas", nas)

    def wpi():
        parts = [ec.fetch_wpi_tree(s, "2022-23", months(WPI22_FROM, this_month) if a.backfill else recent)]
        if a.backfill:
            parts.append(ec.fetch_wpi_tree(s, "2011-12", months(*WPI11)))
        return save("wpi", pd.concat(parts, ignore_index=True), root, seen, cal, a.backfill)
    step("wpi", wpi)
    step("plfs", lambda: save("plfs", ec.fetch_plfs(s, list(range(2025 if a.backfill else today.year - 1, today.year + 1))),
                              root, seen, cal, a.backfill))

    def rbi():
        rel = wss_list(s, root, a.backfill, Path(a.titles) if a.titles else None, today)
        n = save("rbi", ec.fetch_wss(s, rel), root, seen, cal, a.backfill) if rel else 0
        mpc_check(s, root, today)
        return n
    step("rbi", rbi)
    step("bis_eer", lambda: save("bis_eer", ec.fetch_bis_eer(s, "1994-01" if a.backfill else f"{today.year - 2}-01"),
                                 root, seen, cal, a.backfill))
    step("oecd_cli", lambda: save("oecd_cli", ec.fetch_oecd_cli(s, "2000-01" if a.backfill else f"{today.year - 3}-01"),
                                  root, seen, cal, a.backfill))
    step("imf_weo", lambda: save("imf_weo", ec.fetch_weo(s, 2000), root, seen, cal, a.backfill))
    step("us", lambda: save("us", ec.fetch_us(s, a.backfill), root, seen, cal, a.backfill))
    print(f"economy: {added} rows added; read {', '.join(ok) or 'nothing'}" + (f"; failed {', '.join(failed)}" if failed else ""))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
