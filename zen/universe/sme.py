"""NSE Emerge, the SME board, as its own group beside the main-board universe.

The main-board universe (zen.universe.pit, zen.portfolio.engine) is built from the EQ and BE series
in `prices` and is not touched: no strategy sees an SME company. This module says which companies
form the SME group on a date and reads their prices and split factors, from `prices_other` (the
bhavcopy's SM, ST and SZ series, stored by jobs/update_prices since 2015) and `sme_corpactions`
(zen.data.sme).

  in the group on D   traded in an SME series in the DAYS calendar days to D, and not in EQ or BE in
                      that window: a company that migrates to the main board belongs to the main board
                      from its first session there (three were in both windows on 20 Nov 2026)
  prices              one row per symbol and session; on a day a symbol printed in two SME series (a
                      move between SM and ST) the row with the larger traded value
  split factors       as pit.split_factors, from sme_corpactions: a bonus or split multiplies the
                      price before its ex-date, so a series is in today's share units
"""

from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pandas as pd

from zen.data.sme import SERIES

DAYS = 7


def _tables(con) -> set:
    return set(con.execute("SELECT table_name FROM information_schema.tables").df()["table_name"])


def symbols(con, asof: date, days: int = DAYS) -> list[str]:
    """The SME group on `asof` (the module notes)."""
    if "prices_other" not in _tables(con):
        return []
    ser = ", ".join(f"'{s}'" for s in SERIES)
    df = con.execute(
        f"""
        SELECT DISTINCT o.symbol FROM prices_other o
        WHERE o.series IN ({ser}) AND o.date > ? - INTERVAL {int(days)} DAY AND o.date <= ? AND o.close > 0
          AND NOT EXISTS (SELECT 1 FROM prices p WHERE p.symbol = o.symbol AND p.series IN ('EQ', 'BE')
                          AND p.date > ? - INTERVAL {int(days)} DAY AND p.date <= ?)
        ORDER BY 1
        """, [asof, asof, asof, asof]).df()
    return df["symbol"].tolist()


def prices(con, syms: list[str], start, end, cols: str = "date, symbol, series, isin_code, open, high, low, close, volume, turnover, trades") -> pd.DataFrame:
    """Each symbol's SME-series rows from start to end, one per session (the module notes)."""
    if not syms:
        return pd.DataFrame(columns=[c.strip() for c in cols.split(",")])
    con.register("_sme_syms", pd.DataFrame({"symbol": list(syms)}))
    ser = ", ".join(f"'{s}'" for s in SERIES)
    df = con.execute(
        f"""
        SELECT {cols} FROM prices_other
        WHERE series IN ({ser}) AND date >= ? AND date <= ? AND close > 0 AND symbol IN (SELECT symbol FROM _sme_syms)
        QUALIFY row_number() OVER (PARTITION BY symbol, date ORDER BY turnover DESC NULLS LAST, series) = 1
        ORDER BY symbol, date
        """, [start, end]).df()
    con.unregister("_sme_syms")
    df["date"] = pd.to_datetime(df["date"])
    return df


def split_factors(con, before=None) -> pd.DataFrame:
    """Price multipliers per (symbol, ex_date) from sme_corpactions, as pit.split_factors gives them."""
    from zen.universe.pit import _lenient_factor
    if "sme_corpactions" not in _tables(con):
        return pd.DataFrame(columns=["symbol", "ex_date", "factor"])
    q = "SELECT symbol, ex_date, action, subject, factor FROM sme_corpactions WHERE action IN ('split', 'bonus')"
    params = []
    if before is not None:
        q += " AND ex_date < ?"
        params.append(pd.Timestamp(before).date())
    ca = con.execute(q, params).df()
    if ca.empty:
        return pd.DataFrame(columns=["symbol", "ex_date", "factor"])
    miss = ca["factor"].isna()
    if miss.any():
        ca.loc[miss, "factor"] = np.array([_lenient_factor(a, s) for a, s in zip(ca.loc[miss, "action"], ca.loc[miss, "subject"])],
                                          dtype=float)
    ca = ca[ca["factor"].notna() & (ca["factor"] > 0)].drop_duplicates(subset=["symbol", "ex_date", "action", "factor"])
    out = ca.groupby(["symbol", "ex_date"], as_index=False)["factor"].prod()
    out["ex_date"] = pd.to_datetime(out["ex_date"])
    return out.sort_values(["symbol", "ex_date"]).reset_index(drop=True)


def unparsed_actions(con, since) -> pd.DataFrame:
    """Splits and bonuses whose ratio could not be read (no factor), since `since`: a price series
    across one is not on one basis, so its returns are withheld, as for the main board."""
    from zen.universe.pit import _lenient_factor
    if "sme_corpactions" not in _tables(con):
        return pd.DataFrame(columns=["symbol", "ex_date"])
    ca = con.execute("SELECT symbol, ex_date, action, subject FROM sme_corpactions WHERE action IN ('split', 'bonus') "
                     "AND factor IS NULL AND ex_date >= ?", [pd.Timestamp(since).date()]).df()
    if ca.empty:
        return pd.DataFrame(columns=["symbol", "ex_date"])
    keep = [(_lenient_factor(a, s) is None) for a, s in zip(ca["action"], ca["subject"])]
    out = ca[keep][["symbol", "ex_date"]].copy()
    out["ex_date"] = pd.to_datetime(out["ex_date"])
    return out


def window_start(asof: date, years: int = 5) -> date:
    return asof - timedelta(days=365 * years + 7)
