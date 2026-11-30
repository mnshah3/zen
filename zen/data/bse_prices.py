"""BSE's daily prices (the equity bhavcopy) and its list of scrips with each one's group and market cap,
for the companies NSE does not list: BSE's own main-board companies and BSE SME.

NOT YET IN THE NIGHTLY RUN. BSE refuses GitHub's runners (zen.data.bse_results, measured 19 Oct 2026).
From a home connection its API answers only requests that do not send back its bot manager's cookies
(bse_results.session, 20 Nov 2026): on 23 Nov 2026 a session that kept them was answered "Access Denied"
after its first request. So nothing here is called by a scheduled job.
The owner's Cloudflare Worker (zen-portfolios bse-proxy/, not deployed) is the route: with BSE_PROXY
(its address) and BSE_PROXY_KEY (its secret) set, every request goes through it. BSE's terms prohibit
reproduction and redistribution of its data: what this fetches is kept in the private repository and
the owner's site only, never in this public one.

SOURCES, AS MEASURED ON 23 NOV 2026 (one request each, from a home connection)

  www.bseindia.com/download/BhavCopy/Equity/BhavCopy_BSE_CM_0_0_0_<YYYYMMDD>_F_0000.CSV
      the day's file, 5,098 scrips on 20 Nov 2026, in the same UDiFF layout as NSE's: scrip code
      (FinInstrmId), ISIN, symbol, BSE's group (SctySrs: A, B, T, X, XT, Z, ZP, P; M, MT, MS, TS for
      SME), OHLC, previous close, volume, value, trades and the board lot (NewBrdLotQty)
  api.bseindia.com/BseIndiaAPI/api/ListofScripData/w?segment=Equity&status=Active
      every active scrip (5,138 on 20 Nov 2026) with its group, ISIN, face value and BSE's market cap
      in Rs crore (Mktcap)
"""

from __future__ import annotations

import io
import os
from datetime import date

import pandas as pd

BHAV = "https://www.bseindia.com/download/BhavCopy/Equity/BhavCopy_BSE_CM_0_0_0_{d:%Y%m%d}_F_0000.CSV"
SCRIPS = ("https://api.bseindia.com/BseIndiaAPI/api/ListofScripData/w?Group=&Scripcode=&industry="
          "&segment=Equity&status=Active")
HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                   "Chrome/129.0 Safari/537.36"),
    "Referer": "https://www.bseindia.com/",
    "Origin": "https://www.bseindia.com",
    "Accept": "application/json, text/plain, */*",
}
SME_GROUPS = {"M", "MT", "MS", "TS", "IP"}        # BSE SME: normal, trade-for-trade, two surveillance groups, the ITP
NOT_COMPANIES = {"R", "F", "G", "E", "IF"}        # rights entitlements, debt, government securities and the like
COLUMNS = ["date", "scrip_cd", "symbol", "isin", "group", "name", "open", "high", "low", "close", "prev_close",
           "volume", "turnover", "trades", "lot"]


def board(group: str | None, isin: str | None = None) -> str | None:
    """"sme", "main", or None for what is not a company's equity (a rights entitlement, a bond, a partly
    paid line: an ISIN beginning IN9)."""
    g = (group or "").strip().upper()
    if not g or g in NOT_COMPANIES or (isin or "").startswith("IN9"):
        return None
    return "sme" if g in SME_GROUPS else "main"


def routed(url: str) -> tuple[str, dict]:
    """The address to ask and the headers to send: BSE's own, or the owner's proxy when BSE_PROXY is set
    (the path and query kept, the host replaced, its key sent as X-Proxy-Key)."""
    base = os.environ.get("BSE_PROXY", "").rstrip("/")
    if not base:
        return url, dict(HEADERS)
    path = url.split("://", 1)[1].split("/", 1)[1]
    return f"{base}/{path}", {**HEADERS, "X-Proxy-Key": os.environ.get("BSE_PROXY_KEY", "")}


def parse_bhavcopy(text: str) -> pd.DataFrame:
    """BSE's equity bhavcopy (UDiFF) as COLUMNS, one row a scrip; prices in rupees, value in rupees."""
    df = pd.read_csv(io.StringIO(text), dtype={"FinInstrmId": "Int64", "SctySrs": str, "TckrSymb": str, "ISIN": str},
                     keep_default_na=False, na_values=[""])
    df = df[df.get("FinInstrmTp", "STK") == "STK"] if "FinInstrmTp" in df else df
    out = pd.DataFrame({
        "date": pd.to_datetime(df["TradDt"]), "scrip_cd": df["FinInstrmId"].astype("Int64"),
        "symbol": df["TckrSymb"].str.strip(), "isin": df["ISIN"].str.strip(), "group": df["SctySrs"].str.strip(),
        "name": df["FinInstrmNm"].str.strip(), "open": pd.to_numeric(df["OpnPric"], errors="coerce"),
        "high": pd.to_numeric(df["HghPric"], errors="coerce"), "low": pd.to_numeric(df["LwPric"], errors="coerce"),
        "close": pd.to_numeric(df["ClsPric"], errors="coerce"), "prev_close": pd.to_numeric(df["PrvsClsgPric"], errors="coerce"),
        "volume": pd.to_numeric(df["TtlTradgVol"], errors="coerce").astype("Int64"),
        "turnover": pd.to_numeric(df["TtlTrfVal"], errors="coerce"),
        "trades": pd.to_numeric(df["TtlNbOfTxsExctd"], errors="coerce").astype("Int64"),
        "lot": pd.to_numeric(df.get("NewBrdLotQty"), errors="coerce").astype("Int64") if "NewBrdLotQty" in df else pd.NA})
    return out[out["close"] > 0].reset_index(drop=True)[COLUMNS]


def parse_scrips(rows: list[dict]) -> pd.DataFrame:
    """BSE's list of scrips: code, symbol, name, group, ISIN, face value, BSE's market cap (Rs crore), board."""
    out = []
    for r in rows or []:
        if not isinstance(r, dict) or not r.get("SCRIP_CD"):
            continue
        try:
            mc = float(str(r.get("Mktcap") or "").replace(",", "")) if str(r.get("Mktcap") or "").strip() else None
        except ValueError:
            mc = None
        isin = (r.get("ISIN_NUMBER") or "").strip() or None
        out.append({"scrip_cd": int(r["SCRIP_CD"]), "symbol": (r.get("scrip_id") or "").strip() or None,
                    "name": (r.get("Issuer_Name") or r.get("Scrip_Name") or "").strip() or None,
                    "group": (r.get("GROUP") or "").strip() or None, "isin": isin,
                    "face_value": pd.to_numeric(r.get("FACE_VALUE"), errors="coerce"), "mcap_cr": mc,
                    "status": r.get("Status"), "board": board(r.get("GROUP"), isin)})
    return pd.DataFrame(out, columns=["scrip_cd", "symbol", "name", "group", "isin", "face_value", "mcap_cr", "status", "board"])


def _session():
    """BSE's services answer only a client that keeps none of their bot manager's cookies (bse_results.session)."""
    from zen.data import bse_results
    return bse_results.session()


def fetch_bhavcopy(d: date, session=None) -> pd.DataFrame:
    s = session or _session()
    url, headers = routed(BHAV.format(d=d))
    r = s.get(url, headers=headers, timeout=60)
    r.raise_for_status()
    if not r.text.startswith("TradDt"):
        raise RuntimeError(f"BSE's bhavcopy for {d} is not a bhavcopy: {r.text[:80]!r}")
    return parse_bhavcopy(r.text)


def fetch_scrips(session=None) -> pd.DataFrame:
    s = session or _session()
    url, headers = routed(SCRIPS)
    r = s.get(url, headers=headers, timeout=60)
    r.raise_for_status()
    df = parse_scrips(r.json())
    if len(df) < 3000:
        raise RuntimeError(f"BSE's list of scrips has only {len(df)} rows")
    return df


def not_on_nse(scrips: pd.DataFrame, nse_isins: set) -> pd.DataFrame:
    """BSE's companies NSE does not list (by ISIN), each on its board."""
    s = scrips[scrips["board"].notna()]
    return s[~s["isin"].isin(nse_isins)].reset_index(drop=True)
