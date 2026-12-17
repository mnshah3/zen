"""India's macro series, kept point in time: the policy rate and RBI's decisions, the rupee, government bonds
(the owner, 16 Dec 2026: "how rupee appreciation depreciation, currency, bond rates, repo rates, cuts, hikes, how
they relate to stock market"). Research data: no strategy reads it.

SOURCES KEPT, AS CHECKED ON 16-17 DEC 2026 (free, no login, no key, an ordinary HTTP client)
  policy_rate   BIS central bank policy rates (stats.bis.org, dataflow WS_CBPOL, key D.IN), daily, CSV. For India,
                BIS's own note: "from 3 Apr 2001 onwards: official repo overnight rate", the bank rate before; only
                the repo era is kept. BIS dates a change by the day it took effect and runs about two months behind
                (19 Oct 2026 was its latest day on 16 Dec), so RBI's decisions below carry the rate past it.

STORE
  data/macro/<name>.parquet, one row per (series, date, revision). Revision 0 is the value zen first stored, with
  `seen_at`, the time zen stored it; a later different value for the same day is a new row with the next revision.
  Nothing stored is rewritten. The history stored by the first backfill carries the values as the sources showed
  them that day.
"""

from __future__ import annotations

import io
import logging
from datetime import datetime
from pathlib import Path

import pandas as pd

log = logging.getLogger(__name__)

DIR = Path("data/macro")
TIMEOUT = 90
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) zen research data"}
COLUMNS = ["series", "date", "value", "source", "seen_at", "revision"]

BIS = "https://stats.bis.org/api/v1/data/WS_CBPOL/D.IN/all?format=csv&startPeriod={start}"
REPO_FROM = pd.Timestamp(2001, 4, 3)            # BIS: the official repo rate from this day; the bank rate before


# ---------------------------------------------------------------- the policy rate

def bis_points(text: str) -> pd.DataFrame:
    """The repo rate by day from BIS's CSV: days with a value only (BIS writes a missing day as status M with no
    value), from 3 Apr 2001."""
    df = pd.read_csv(io.StringIO(text))
    if not {"TIME_PERIOD", "OBS_VALUE"} <= set(df.columns):
        raise ValueError("BIS answer has no TIME_PERIOD and OBS_VALUE columns")
    df = df[pd.to_numeric(df["OBS_VALUE"], errors="coerce").notna()]
    out = pd.DataFrame({"series": "repo_bis", "date": pd.to_datetime(df["TIME_PERIOD"]),
                        "value": df["OBS_VALUE"].astype(float), "source": "BIS WS_CBPOL D.IN"})
    return out[out["date"] >= REPO_FROM].sort_values("date").reset_index(drop=True)


def fetch_policy_rate(session, start: str = "2001-01-01") -> pd.DataFrame:
    r = session.get(BIS.format(start=start), timeout=TIMEOUT, headers=HEADERS)
    r.raise_for_status()
    return bis_points(r.text)


def changes(points: pd.DataFrame) -> pd.DataFrame:
    """The days the rate took a new value, with the value before: (date, value, prev)."""
    p = points.sort_values("date")
    prev = p["value"].shift()
    ch = p[prev.notna() & (p["value"] != prev)]
    return pd.DataFrame({"date": ch["date"].to_numpy(), "value": ch["value"].to_numpy(), "prev": prev[ch.index].to_numpy()})


# ---------------------------------------------------------------- the store

def path_of(name: str, root: Path = Path(".")) -> Path:
    return root / DIR / f"{name}.parquet"


def load(name: str, root: Path = Path(".")) -> pd.DataFrame:
    p = path_of(name, root)
    if not p.exists():
        return pd.DataFrame(columns=COLUMNS)
    return pd.read_parquet(p)


def merge(stored: pd.DataFrame, fresh: pd.DataFrame, seen: datetime) -> pd.DataFrame:
    """The rows to add: days not stored yet, and days whose value differs from the latest stored revision."""
    seen = pd.Timestamp(seen)
    seen = seen.tz_convert("UTC") if seen.tzinfo else seen.tz_localize("UTC")
    latest = {}
    if len(stored):
        for r in stored.sort_values("revision").itertuples(index=False):
            latest[(r.series, pd.Timestamp(r.date))] = r
    add = []
    for r in fresh.itertuples(index=False):
        k = (r.series, pd.Timestamp(r.date))
        old = latest.get(k)
        if old is None:
            add.append({"series": r.series, "date": k[1], "value": float(r.value), "source": r.source, "seen_at": seen, "revision": 0})
        elif abs(float(old.value) - float(r.value)) > 1e-9:
            add.append({"series": r.series, "date": k[1], "value": float(r.value), "source": r.source, "seen_at": seen,
                        "revision": int(old.revision) + 1})
    return pd.DataFrame(add, columns=COLUMNS)


def append(name: str, rows: pd.DataFrame, root: Path = Path(".")) -> int:
    """Add rows to a store. Rows already there are kept as they were."""
    if rows.empty:
        return 0
    old = load(name, root)
    new = pd.concat([old, rows[COLUMNS]], ignore_index=True) if len(old) else rows[COLUMNS].copy()
    if new.duplicated(["series", "date", "revision"]).any():
        raise ValueError(f"{name}: a revision would be stored twice")
    new["date"] = pd.to_datetime(new["date"])
    new["value"] = new["value"].astype(float)
    new["revision"] = new["revision"].astype(int)
    new["seen_at"] = pd.to_datetime(new["seen_at"], utc=True)
    new = new.sort_values(["series", "date", "revision"]).reset_index(drop=True)
    p = path_of(name, root)
    p.parent.mkdir(parents=True, exist_ok=True)
    new.to_parquet(p, index=False)
    return len(rows)


def latest(df: pd.DataFrame) -> pd.DataFrame:
    """Each (series, day) at its latest revision."""
    if df.empty:
        return df
    return (df.sort_values("revision").drop_duplicates(["series", "date"], keep="last")
              .sort_values(["series", "date"]).reset_index(drop=True))


def as_of(df: pd.DataFrame, when) -> pd.DataFrame:
    """Each (series, day) as zen held it at the end of `when` (by seen_at)."""
    if df.empty:
        return df
    cut = pd.Timestamp(when).normalize() + pd.Timedelta(days=1)
    cut = cut.tz_localize("UTC") if cut.tzinfo is None else cut
    return latest(df[pd.to_datetime(df["seen_at"], utc=True) < cut])
