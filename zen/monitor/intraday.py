"""The session's path for the Brief page's replay: 5-minute bars of the Nifty 50 and the Nifty Bank.

NSE does not publish intraday index history for free, so the bars come from Yahoo Finance's chart
endpoint (^NSEI, ^NSEBANK), which keeps about 60 sessions of 5-minute bars. The last bar is not the
close: NSE's closing value is worked out from the constituents' last half hour, so it usually
differs a little from the 15:25 bar. The close is therefore always NSE's own (the `indices`
table), and the gap between the two is recorded so the page can draw it as a gap.

Never raises: no bars means no replay, and the page falls back to the day's range bars.
"""
from __future__ import annotations

import logging
from datetime import date, datetime, timedelta, timezone

import requests

log = logging.getLogger(__name__)

CHART = "https://query1.finance.yahoo.com/v8/finance/chart/{sym}"
SYMBOLS = {"Nifty 50": "^NSEI", "Nifty Bank": "^NSEBANK"}
IST = timezone(timedelta(hours=5, minutes=30))
MIN_BARS = 40            # a full session has 75; fewer than this is a broken or partial day
TIMEOUT = 15


def parse(payload: dict, session: date) -> list[list]:
    """[["09:15", close], ...] for `session`, in IST, from a chart response. Bars outside
    09:15-15:29 and bars without a close are left out."""
    try:
        res = payload["chart"]["result"][0]
        ts, closes = res["timestamp"], res["indicators"]["quote"][0]["close"]
    except (KeyError, IndexError, TypeError):
        return []
    out = []
    for t, c in zip(ts, closes):
        if c is None:
            continue
        when = datetime.fromtimestamp(t, timezone.utc).astimezone(IST)
        hm = when.strftime("%H:%M")
        if when.date() == session and "09:15" <= hm <= "15:29":
            out.append([hm, round(float(c), 2)])
    return out


def bars(name: str, session: date, rng: str = "5d") -> list[list]:
    sym = SYMBOLS[name]
    try:
        r = requests.get(CHART.format(sym=sym), params={"interval": "5m", "range": rng},
                         headers={"User-Agent": "Mozilla/5.0"}, timeout=TIMEOUT)
        r.raise_for_status()
        return parse(r.json(), session)
    except Exception as e:                                       # noqa: BLE001 - the page goes without it
        log.warning("intraday %s not read (%s)", name, type(e).__name__)
        return []


def replay(session: date, official: dict[str, dict], rng: str = "5d") -> dict:
    """{name: {"pts", "prev", "close", "gap_pct"}} for each index with a full day of bars.
    official: {name: {"close", "prev"}} from NSE. gap_pct: the official close against the last
    bar, in percent."""
    out = {}
    for name in SYMBOLS:
        o = official.get(name) or {}
        if not o.get("close"):
            continue
        pts = bars(name, session, rng)
        if len(pts) < MIN_BARS:
            continue
        out[name] = {"pts": pts, "prev": o.get("prev"), "close": o["close"],
                     "gap_pct": round((o["close"] / pts[-1][1] - 1) * 100, 3)}
    return out
