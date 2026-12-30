"""Every country's economy and India's trade with each into data/world (zen.data.world).

    python -m jobs.update_world                       # every source; CEPII's yearly file only when a newer release is out
    python -m jobs.update_world --only cpi,fx         # some of them
    python -m jobs.update_world --baci FILE.zip --baci-version 202601

A source that fails is logged and the others go on; the job fails only when every source it was asked for fails.
"""
from __future__ import annotations

import argparse
import logging
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import requests

from zen.data import world as w

log = logging.getLogger(__name__)
ORDER = ["countries", "weo", "cpi", "fx", "trade_month", "policy", "wb", "trade_goods", "trade_share"]


def goods(session, root: Path, m: dict, today, zip_path: str | None, version: str | None, name: str = "trade_goods"):
    """CEPII's file, read when it is a newer release than the one held. None when the release held is the newest."""
    url, read = (w.BACI, w.baci_points) if name == "trade_goods" else (w.BACI_LONG, w.share_points)
    v = version or w.baci_newest(session, today)
    if not v or (not zip_path and (m.get(name) or {}).get("edition") == v and w.path(name, root).exists()):
        return None, v
    if zip_path:
        return read(zip_path), v
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp) / "baci.zip"
        with session.get(url.format(v=v), timeout=w.TIMEOUT, headers=w.BROWSER, stream=True) as r:
            r.raise_for_status()
            with p.open("wb") as f:
                for part in r.iter_content(1 << 20):
                    f.write(part)
        return read(p), v


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--only", default="")
    ap.add_argument("--root", type=Path, default=Path("."))
    ap.add_argument("--baci")
    ap.add_argument("--baci-version")
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    names = [x for x in a.only.split(",") if x] or ORDER
    session, today, ok = requests.Session(), datetime.now(timezone.utc).date(), 0
    m = w.meta(a.root)
    for n in names:
        try:
            extra = {}
            if n == "countries":
                df = w.fetch_countries(session)
            elif n == "weo":
                df, extra = w.fetch_weo(session), {"edition": w.weo_edition(session)}
            elif n in ("cpi", "fx"):
                df = w.fetch_monthly(session, n, today)
            elif n == "trade_month":
                df = w.fetch_trade(session, today)
            elif n == "policy":
                df, last = w.fetch_policy(session)
                extra = {"last": last}
            elif n == "wb":
                df = w.fetch_wb(session, set(w.load("countries", a.root)["iso3"]), today.year)
            elif n in ("trade_goods", "trade_share"):
                df, v = goods(session, a.root, m, today, a.baci, a.baci_version, n)
                if df is None:
                    log.info("%s: release %s held", n, v)
                    ok += 1
                    continue
                extra = {"edition": v}
                if n == "trade_share":
                    df, rivals = df
                    w.save("trade_rivals", rivals, a.root)
                    log.info("trade_rivals: %d rows", len(rivals))
            else:
                raise ValueError(f"no such source: {n}")
            wrote = w.save(n, df, a.root)
            was = m.get(n) or {}
            m[n] = {**was, **extra, "rows": len(df), "checked": f"{today}", "changed": f"{today}" if wrote else was.get("changed", f"{today}")}
            log.info("%s: %d rows%s", n, len(df), ", written" if wrote else ", unchanged")
            ok += 1
        except Exception as e:                                          # noqa: BLE001  one source down is not the others'
            log.warning("%s failed: %s: %s", n, type(e).__name__, e)
    w.save_meta(m, a.root)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
