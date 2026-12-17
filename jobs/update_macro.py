"""India's macro series into data/macro (zen.data.macro): the policy rate and RBI's decisions, the rupee and
government bonds, each from its official free source.

    python -m jobs.update_macro               # the recent past: new days and revisions
    python -m jobs.update_macro --backfill    # every day the sources hold (run once)

Research data: no strategy reads it. A source that fails is logged and the others go on; the job fails only when
every source fails.
"""
from __future__ import annotations

import argparse
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path

from zen.data import macro

log = logging.getLogger(__name__)


def update_policy_rate(session, root: Path, seen, backfill: bool) -> int:
    start = "2001-01-01" if backfill else f"{seen.year - 1}-01-01"
    fresh = macro.fetch_policy_rate(session, start)
    return macro.append("policy_rate", macro.merge(macro.load("policy_rate", root), fresh, seen), root)


RECENT_MONTHS = 4                   # a nightly run reads the archive pages of this many months back


def rbi_titles(session, months, cache: Path | None = None, pause: float = 1.0) -> list[tuple]:
    """(date, prid, title) for every release in the given (year, month)s, from RBI's archive, one page a month. A
    cache (JSON of {"YYYY-MM": [[day, prid, title], ...]}) holds pages already read, so a stopped backfill resumes."""
    import json
    import re
    import time
    import pandas as pd
    done = json.loads(cache.read_text(encoding="utf-8")) if cache and cache.exists() else {}
    t = session.get(macro.RBI_ARCHIVE, timeout=macro.TIMEOUT, headers=macro.HEADERS).text
    form = dict(re.findall(r'<input type="hidden" name="([^"]+)" id="[^"]+" value="([^"]*)"', t))
    out = []
    for y, m in months:
        key = f"{y}-{m:02d}"
        if key not in done:
            rows = macro.archive_month(session, y, m, form)
            done[key] = [[d.strftime("%b %d, %Y"), prid, title] for d, prid, title in rows]
            if cache:
                cache.write_text(json.dumps(done, ensure_ascii=False), encoding="utf-8")
            time.sleep(pause)
        out += [(pd.to_datetime(d, format="%b %d, %Y"), int(p), " ".join(str(x).split())) for d, p, x in done[key] if d]
    return out


TITLES_CACHE: Path | None = None     # --titles: archive pages already read (a backfill that stopped resumes)


def update_decisions(session, root: Path, seen, backfill: bool) -> int:
    """RBI's decisions: on a backfill from Apr 2001, else the last RECENT_MONTHS months, merged into the store (a
    decision already stored and unchanged is left as it was)."""
    import time
    import pandas as pd
    from zen.data.official_industry import nse_sessions
    today = pd.Timestamp(seen.date())
    first = pd.Timestamp(2001, 4, 1) if backfill else (today - pd.DateOffset(months=RECENT_MONTHS)).replace(day=1)
    months = [(p.year, p.month) for p in pd.period_range(first, today, freq="M")]
    titles = rbi_titles(session, months, TITLES_CACHE)
    texts = {}
    for d, prid, title in titles:
        if macro.title_kind(title) == "mpc":
            texts[prid] = macro.release_text(session, prid)
            time.sleep(0.5)
    points = macro.latest(macro.load("policy_rate", root))
    dec = macro.build_decisions(titles, points, nse_sessions(root), texts)
    bad = macro.check_decisions(dec, points[points["date"] >= first] if not backfill else points)
    for b in bad:
        log.warning("decisions: %s", b)
    dec = dec[dec["date"] >= first]
    return macro.append_decisions(macro.merge_decisions(macro.load_decisions_raw(root), dec, seen), root)


def update_fx(session, root: Path, seen, backfill: bool) -> int:
    start = "1999-01-01" if backfill else f"{seen.year - 1}-12-01"
    fresh = macro.fetch_fx(session, backfill, start)
    return macro.append("fx", macro.merge(macro.load("fx", root), fresh, seen), root)


GSEC_FROM = "2015-06-01"            # NSE's index file first carries the G-sec indices between Apr 2015 and Apr 2016


def update_gsec(session, root: Path, seen, backfill: bool) -> int:
    """NSE's G-sec indices: on a backfill every NSE session from GSEC_FROM (zen's own index archive lists them),
    else the weekdays of the last ten days; a day already stored is not asked for again."""
    import pandas as pd
    from zen.data.official_industry import nse_sessions
    stored = macro.load("gsec", root)
    have = set(pd.to_datetime(stored["date"])) if len(stored) else set()
    today = pd.Timestamp(seen.date())
    if backfill:
        days = [d for d in nse_sessions(root) if d >= pd.Timestamp(GSEC_FROM)]
    else:
        days = list(pd.bdate_range(today - pd.Timedelta(days=10), today))
    days = [d for d in days if d not in have and d <= today]
    added = 0
    for i in range(0, len(days), 250):                  # stored as it goes: a stopped backfill resumes where it was
        fresh = macro.fetch_gsec(days[i:i + 250])
        added += macro.append("gsec", macro.merge(macro.load("gsec", root), fresh, seen), root)
    return added


SOURCES = [("policy rate (BIS)", update_policy_rate), ("decisions (RBI)", update_decisions), ("fx (H.10, ECB)", update_fx),
           ("gsec (NSE)", update_gsec)]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--backfill", action="store_true", help="every day the sources hold")
    ap.add_argument("--root", default=".", help="the repository root (data/macro under it)")
    ap.add_argument("--only", help="one source by the start of its name, e.g. 'policy'")
    ap.add_argument("--titles", help="a JSON cache of RBI's archive pages (for a backfill)")
    a = ap.parse_args(argv)
    global TITLES_CACHE
    TITLES_CACHE = Path(a.titles) if a.titles else None
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    import requests
    root, seen = Path(a.root), datetime.now(timezone.utc)
    s = requests.Session()
    ok, failed, added = [], [], 0
    for name, fn in SOURCES:
        if a.only and not name.startswith(a.only):
            continue
        try:
            n = fn(s, root, seen, a.backfill)
            added += n
            ok.append(f"{name} +{n}")
        except Exception as e:                       # noqa: BLE001 - the other sources go on
            failed.append(name)
            log.warning("%s not read (%s: %s)", name, type(e).__name__, e)
    print(f"macro: {added} rows added; read {', '.join(ok) or 'nothing'}" + (f"; failed {', '.join(failed)}" if failed else ""))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
