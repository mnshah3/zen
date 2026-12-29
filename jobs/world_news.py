"""Economic headlines by country (zen.data.world_news) as one small file for the owner's site: live/world_news.json.

    python -m jobs.world_news --out OUT.json --prev PREV.json        # the quarter-hours since the file before
    python -m jobs.world_news --out OUT.json --hours 72              # a first file

Reads GDELT's fifteen-minute files after the last one the previous file read, at most --hours of them, six at a time. A file GDELT
did not publish is passed over. Nothing is written when the newest file cannot be read.
"""
from __future__ import annotations

import argparse
import json
import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import requests

from zen.data import world_news as wn

log = logging.getLogger(__name__)
COLS = ["dt", "c", "k", "t", "src", "u"]
AGENT = {"User-Agent": "zen research data"}


def newest(session) -> datetime:
    text = session.get(wn.LAST, timeout=60, headers=AGENT).text
    return wn.stamp(next(line for line in text.splitlines() if "gkg" in line).rsplit("/", 1)[1].split(".")[0])


def read(session, t: datetime) -> list[dict] | None:
    try:
        r = session.get(wn.FILE.format(t=f"{t:%Y%m%d%H%M%S}"), timeout=90, headers=AGENT)
        if r.status_code != 200:
            return None
        out = []
        for at, dom, url, title in wn.articles(r.content):
            k = wn.keep(title, dom)
            if k:
                out.append({"dt": wn.stamp(at).strftime("%Y-%m-%dT%H:%M:%SZ"), "c": k[1], "k": k[2], "t": k[0], "src": dom.removeprefix("www."), "u": url})
        return out
    except Exception as e:                                            # noqa: BLE001  one file is not the others'
        log.warning("%s: %s", t, type(e).__name__)
        return None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--prev", type=Path)
    ap.add_argument("--hours", type=float, default=72)
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    was = {}
    if a.prev and a.prev.exists():
        try:
            was = json.loads(a.prev.read_text(encoding="utf-8"))
        except ValueError:
            log.warning("the file before could not be read; starting again")
    session = requests.Session()
    upto = newest(session)
    since = wn.stamp(was["upto"]) if was.get("upto") else None
    todo = wn.slots(since, upto, int(a.hours * 4))
    with ThreadPoolExecutor(6) as ex:
        got = list(ex.map(lambda t: read(session, t), todo))
    if todo and all(g is None for g in got):
        log.error("none of %d files could be read", len(todo))
        return 1
    old = [dict(zip(was.get("cols", []), r)) for r in was.get("rows", [])]
    rows = wn.merge(old, [x for g in got if g for x in g], upto)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps({"at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "upto": f"{upto:%Y%m%d%H%M%S}", "days": wn.DAYS, "source": "GDELT Project", "cols": COLS,
                                 "rows": [[r[c] for c in COLS] for r in rows]}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    log.info("%d files, %d headlines, %d countries", len(todo), len(rows), len({c for r in rows for c in r["c"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
