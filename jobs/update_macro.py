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


def update_fx(session, root: Path, seen, backfill: bool) -> int:
    start = "1999-01-01" if backfill else f"{seen.year - 1}-12-01"
    fresh = macro.fetch_fx(session, backfill, start)
    return macro.append("fx", macro.merge(macro.load("fx", root), fresh, seen), root)


SOURCES = [("policy rate (BIS)", update_policy_rate), ("fx (H.10, ECB)", update_fx)]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--backfill", action="store_true", help="every day the sources hold")
    ap.add_argument("--root", default=".", help="the repository root (data/macro under it)")
    ap.add_argument("--only", help="one source by the start of its name, e.g. 'policy'")
    a = ap.parse_args(argv)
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
