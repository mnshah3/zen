"""The strategy check: which names each screen ranks highest after a price update.

It keeps the set in state/last_signals.json when it changes. The owner stopped every
email alert on 30 Dec 2026, so nothing is sent unless --email asks for it, and then
only when the set has changed.

    python -m jobs.signal_check --dry-run
    python -m jobs.signal_check
"""

from __future__ import annotations

import argparse
import json
import logging
from datetime import date, datetime
from pathlib import Path

from zen.data import store
from zen.notify import mailer, render
from zen.signals.momentum import Momentum

log = logging.getLogger(__name__)

# The last set kept, so an unchanged ranking is not written or sent again.
SENT = Path("state/last_signals.json")

STRATEGIES = [Momentum()]


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser()
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--force", action="store_true",
                   help="keep (and send) the set even if it is unchanged")
    p.add_argument("--email", action="store_true",
                   help="also send it by email, which is off since 30 Dec 2026")
    return p.parse_args()


def _previous() -> set[str]:
    if not SENT.exists():
        return set()
    try:
        return set(json.loads(SENT.read_text()).get("keys", []))
    except json.JSONDecodeError:
        return set()


def _remember(keys: set[str], asof: date) -> None:
    SENT.parent.mkdir(parents=True, exist_ok=True)
    SENT.write_text(json.dumps(
        {"asof": asof.isoformat(), "keys": sorted(keys)}, indent=0))


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    args = parse_args()

    con = store.connect()
    try:
        asof = con.execute("SELECT max(date) FROM prices").fetchone()[0]
        if asof is None:
            log.error("archive is empty -- run jobs.update_prices first")
            return 1

        signals = []
        for strat in STRATEGIES:
            found = strat.generate(con, asof)
            log.info("%s: %d signals", strat.name, len(found))
            signals.extend(found)
    finally:
        con.close()

    if not signals:
        log.info("nothing fired; staying quiet")
        return 0

    keys = {f"{s.strategy}:{s.action}:{s.symbol}" for s in signals}
    if not args.force and keys == _previous():
        log.info("signal set unchanged; nothing to keep")
        return 0

    if not args.email and not args.dry_run:
        _remember(keys, asof)
        log.info("kept %d signals for %s; not emailed", len(keys), asof)
        return 0

    # Validated only if EVERY contributing strategy is. One unvalidated screen
    # in the mix makes the whole email a calibration run, because the reader
    # cannot be expected to sort the trustworthy rows from the rest.
    context = {
        "validated": all(getattr(st, "validated", False) for st in STRATEGIES),
        "strategy": ", ".join(sorted({s.strategy for s in signals})),
        "note": (f"Ranking as of the {asof} close. Entry is assumed at the next "
                 "session open, which is what the backtest measures."),
    }
    subject, html, text = render.signal_alert(
        [s.to_dict() for s in signals], context, datetime.now())

    if args.dry_run:
        out = Path("preview_signal.html")
        out.write_text(html, encoding="utf-8")
        log.info("dry run -- wrote %s (%s)", out, subject)
        return 0

    if mailer.send(subject, html, text):
        _remember(keys, asof)
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
