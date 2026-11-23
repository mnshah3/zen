"""NSE Emerge, the SME board: its companies, their facts, filings, half-yearly results,
shareholding and corporate actions, kept apart from the main board's tables.

WHY APART

The main board's tables (announcements, financials, shareholding, corpactions) are what zen's
strategies, the brief and the research engine read. NSE Emerge companies trade in their own
series (SM, ST, SZ: NSE's bhavcopy already carries them, stored in `prices_other`), file results
every half year rather than every quarter (SEBI LODR regulation 33), mostly under Indian GAAP
rather than Ind AS, and trade in lots. Mixing them into the main tables would change what every
reader of those tables sees. So they live under data/sme and in sme_* tables, and nothing that
reads the main board's tables sees them.

SOURCES, AS MEASURED ON 20 NOV 2026 (one request each, from a home connection; every one is on
www.nseindia.com or NSE's archives, the hosts the nightly jobs already reach from GitHub's runners)

  archives.nseindia.com/emerge/corporates/content/SME_EQUITY_L.csv
      the board's list: 583 lines on 20 Nov 2026 (477 SM, 105 ST, 1 SZ), one of them a rights
      entitlement (IEML-RE1). The nsearchives host answered "Service Temporarily Unavailable" for the
      same path, and its content/equities/SME_EQUITY_L.csv held one old line, so this host is used.
  /api/NextApi/apiClient/GetQuoteApi?functionName=getSymbolData&series=SM&symbol=..
      the quote page: issued shares (issuedSize), face value, the market lot, the day's price band and
      its width, NSE's own market cap, the listing date, NSE's four industry levels, boardStatus "SME"
  /api/corporate-announcements?index=sme              filings, as the main board's (88 on 19 Nov 2026)
  /api/integrated-filing-results?index=sme            results filings since the March 2025 half year
                                                      (the integrated filing), each with its XBRL
  /api/corporate-share-holdings-master?index=sme      shareholding filings, with the symbol
  /api/corporates-corporateActions?index=sme          bonuses, splits, dividends (series SM/ST)

HALF-YEARLY RESULTS (parse_results)

An SME results filing reports the half year as its period (context OneD: 1 Apr to 30 Sep, or 1
Oct to 31 Mar) and, in the March filing, the year as well (FourD: 1 Apr to 31 Mar). Two taxonomies
occur, both under NSE's in-capmkt namespace: Ind AS (INTEGRATED_FILING_INDAS) and Indian GAAP
(INTEGRATED_FILING_NONINDAS), which names some lines differently (ProfitLossForThePeriod against
ProfitLossForPeriod, ShareholdersFunds against Equity, LongTermBorrowings against
BorrowingsNoncurrent). zen.data.financials.parse_xbrl rightly refuses a half year as a quarter, so
these filings are read here, period by period, with each taxonomy's names written out below. The
figures are as filed, in rupees (XBRL values are absolute whatever the filing's rounding), EPS in
rupees a share. Each row says whether its lines add up (income, profit before tax, profit), so a
reader can leave out a filing that does not.
"""

from __future__ import annotations

import csv
import io
import logging
import re
import time
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd

log = logging.getLogger(__name__)

SERIES = ("SM", "ST", "SZ")          # NSE Emerge: normal, trade-for-trade, and the third, rarer series
LIST_URL = "https://archives.nseindia.com/emerge/corporates/content/SME_EQUITY_L.csv"
QUOTE_API = "https://www.nseindia.com/api/NextApi/apiClient/GetQuoteApi"
ANN_API = "https://www.nseindia.com/api/corporate-announcements?index=sme&from_date={frm}&to_date={to}"
SH_API = ("https://www.nseindia.com/api/corporate-share-holdings-master"
          "?index=sme&from_date={start}&to_date={end}")
CA_API = "https://www.nseindia.com/api/corporates-corporateActions?index=sme&from_date={frm}&to_date={to}"
RESULTS_FROM = date(2025, 4, 1)      # the integrated filing's first SME half year (Mar 2025) was filed from April 2025

DIR = Path("data/sme")
LIST_FILE = DIR / "list.parquet"
FACTS_FILE = DIR / "facts.parquet"
RESULTS_DIR = DIR / "results"
TRIED_FILE = DIR / "results_tried.csv"     # every results XBRL read, with what came of it
ANN_DIR = DIR / "announcements"
SH_DIR = DIR / "shareholding"
CA_DIR = DIR / "corpactions"

LIST_COLUMNS = ["symbol", "company", "series", "listed", "paid_up_value", "isin", "face_value"]
FACT_COLUMNS = ["symbol", "series", "isin", "company", "issued", "face_value", "market_lot", "band_lo", "band_hi",
                "band_pct", "nse_mcap", "last_price", "close_price", "listed", "macro", "sector", "industry",
                "basic_industry", "board", "status", "fetched_at", "note"]
_RIGHTS = re.compile(r"-RE\d*$")      # rights entitlements (IEML-RE1) trade in the series too


# --------------------------------------------------------------------------- the board's list

def parse_list(text: str) -> pd.DataFrame:
    """NSE's SME_EQUITY_L.csv: one row per listed security, rights entitlements left out. Its header
    ends with a comma (an empty last column) and its dates are 16-Nov-26 or 16-NOV-2026."""
    reader = csv.DictReader(io.StringIO(text))
    reader.fieldnames = [f.strip().replace(" ", "_") for f in reader.fieldnames or []]
    out = []
    for row in reader:
        row = {k: (v or "").strip() for k, v in row.items() if k}
        sym = row.get("SYMBOL", "")
        if not sym or _RIGHTS.search(sym):
            continue
        listed = None
        for fmt in ("%d-%b-%y", "%d-%b-%Y"):
            try:
                listed = datetime.strptime(row.get("DATE_OF_LISTING", ""), fmt).date()
                break
            except ValueError:
                continue
        out.append({"symbol": sym, "company": row.get("NAME_OF_COMPANY") or None, "series": row.get("SERIES") or None,
                    "listed": listed, "paid_up_value": _num(row.get("PAID_UP_VALUE")), "isin": row.get("ISIN_NUMBER") or None,
                    "face_value": _num(row.get("FACE_VALUE"))})
    return pd.DataFrame(out, columns=LIST_COLUMNS)


def fetch_list(session=None) -> pd.DataFrame:
    from zen.data.bhavcopy import _session
    s = session or _session()
    r = s.get(LIST_URL, timeout=30)
    r.raise_for_status()
    df = parse_list(r.text)
    if len(df) < 300:          # the board has held 500 to 600 companies since 2024: a short file is a failed one
        raise RuntimeError(f"NSE's SME list has only {len(df)} rows: not replacing the stored list")
    return df


# --------------------------------------------------------------------------- each company's quote page

def _num(v) -> float | None:
    try:
        s = str(v).strip().replace(",", "")
        x = float(s) if s not in ("", "-", "None", "null", "NA", "nan") else None
    except (TypeError, ValueError):
        return None
    return x if x is None or x == x else None


def _qdate(v) -> date | None:
    s = str(v or "").strip()[:11]
    for fmt in ("%d-%b-%Y", "%d-%B-%Y"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


def parse_quote(payload: dict) -> dict | None:
    """The facts of one getSymbolData payload: issued shares, the lot, the price band, NSE's market
    cap and industry. None when it carries no company."""
    rows = payload.get("equityResponse") if isinstance(payload, dict) else None
    if not rows:
        return None
    e = rows[0] or {}
    m, t, p, s = (e.get("metaData") or {}), (e.get("tradeInfo") or {}), (e.get("priceInfo") or {}), (e.get("secInfo") or {})
    if not m.get("symbol"):
        return None
    band = str(p.get("priceBand") or "")
    lo = hi = None
    if "-" in band:
        a, _, b = band.partition("-")
        lo, hi = _num(a), _num(b)
    issued = _num(t.get("issuedSize"))
    return {"symbol": m.get("symbol"), "series": m.get("series") or t.get("series"), "isin": m.get("isinCode"),
            "company": m.get("companyName"), "issued": issued if issued and issued > 0 else None,
            "face_value": _num(t.get("faceValue")), "market_lot": _num(t.get("marketLot")),
            "band_lo": lo, "band_hi": hi, "band_pct": _num(p.get("ppriceBand")),
            "nse_mcap": _num(t.get("totalMarketCap")), "last_price": _num(t.get("lastPrice")),
            "close_price": _num(m.get("closePrice")), "listed": _qdate(s.get("listingDate")),
            "macro": s.get("macro") or None, "sector": s.get("sector") or None,
            "industry": s.get("industryInfo") or None, "basic_industry": s.get("basicIndustry") or None,
            "board": s.get("boardStatus") or None, "status": s.get("secStatus") or None}


def fetch_facts(symbols: dict[str, str], client=None, pause: float = 0.0) -> pd.DataFrame:
    """Each symbol's quote facts ({symbol: series}). The series asked first is the one the board's list
    gives; the other SME series after it, as a company moves between SM and ST."""
    from zen.data.industry import Blocked, Client
    client = client or Client()
    out = []
    for sym, series in symbols.items():
        row = {c: None for c in FACT_COLUMNS} | {"symbol": sym, "fetched_at": pd.Timestamp.now(tz="UTC").tz_localize(None),
                                                 "note": "unavailable"}
        for ser in [series] + [x for x in SERIES if x != series]:
            try:
                r = client.get(sym, ser)
            except Exception as ex:                                    # noqa: BLE001 - a timeout: recorded, the next symbol goes on
                row["note"] = f"error: {type(ex).__name__}"
                continue
            if r.status_code == 403:
                raise Blocked(f"NSE answered 403 at {sym}")
            if r.status_code != 200:
                row["note"] = f"error: {r.status_code}"
                continue
            try:
                got = parse_quote(r.json())
            except ValueError:
                got = None
            if got and got.get("issued"):
                row.update(got, note="ok")
                break
        out.append(row)
        if pause:
            time.sleep(pause)
    return pd.DataFrame(out, columns=FACT_COLUMNS)


# --------------------------------------------------------------------------- half-yearly results

HALF_DAYS = (175, 190)
YEAR_DAYS = (355, 375)

# line -> the element names that carry it, Ind AS's first; the first one present wins
DURATION_TAGS = {
    "revenue": ("RevenueFromOperations",),
    "other_income": ("OtherIncome",),
    "total_income": ("Income",),
    "materials": ("CostOfMaterialsConsumed",),
    "purchases": ("PurchasesOfStockInTrade",),
    "inventory_change": ("ChangesInInventoriesOfFinishedGoodsWorkInProgressAndStockInTrade",),
    "employee_cost": ("EmployeeBenefitExpense",),
    "finance_costs": ("FinanceCosts",),
    "depreciation": ("DepreciationDepletionAndAmortisationExpense", "DepreciationAndAmortisationExpense"),
    "other_expenses": ("OtherExpenses",),
    "total_expenses": ("Expenses",),
    "pbt_before_exceptional": ("ProfitBeforeExceptionalItemsAndTax", "ProfitBeforeExceptionalAndExtraordinaryItemsAndTax"),
    "exceptional_items": ("ExceptionalItemsBeforeTax", "ExceptionalItems"),
    "extraordinary_items": ("ExtraordinaryItems",),
    "pbt": ("ProfitBeforeTax",),
    "tax": ("TaxExpense",),
    "associates": ("ShareOfProfitLossOfAssociatesAndJointVenturesAccountedForUsingEquityMethod", "ShareOfProfitLossOfAssociates"),
    "discontinued": ("ProfitLossFromDiscontinuedOperationsAfterTax", "ProfitLossFromDiscontinuingOperationAfterTax"),
    "minority_share": ("ProfitLossOfMinorityInterest",),      # Indian GAAP only: deducted before its profit for the period
    "profit": ("ProfitLossForPeriod", "ProfitLossForThePeriod"),
    # Ind AS consolidated: the owners' share is its own line. Indian GAAP's ProfitLossForThePeriod is
    # already after minority interest (ProfitLossForPeriodBeforeMinorityInterest less ProfitLossOfMinorityInterest)
    "profit_owners": ("ProfitOrLossAttributableToOwnersOfParent",),
    "eps_basic": ("BasicEarningsLossPerShareFromContinuingAndDiscontinuedOperations",
                  "BasicEarningsLossPerShareFromContinuingOperations"),
    "eps_diluted": ("DilutedEarningsLossPerShareFromContinuingAndDiscontinuedOperations",
                    "DilutedEarningsLossPerShareFromContinuingOperations"),
    "paid_up_capital": ("PaidUpValueOfEquityShareCapital",),
    "face_value": ("FaceValueOfEquityShareCapital",),
}
INSTANT_TAGS = {
    "share_capital": ("EquityShareCapital", "ShareCapital"),
    "equity": ("Equity", "ShareholdersFunds"),
    "equity_owners": ("EquityAttributableToOwnersOfParent",),
    "minority": ("NonControllingInterest", "MinorityInterest"),
    "borrowings_long": ("BorrowingsNoncurrent", "LongTermBorrowings"),
    "borrowings_short": ("BorrowingsCurrent", "ShortTermBorrowings"),
    "cash": ("CashAndCashEquivalents",),
    "bank_balances": ("BankBalanceOtherThanCashAndCashEquivalents",),
    "current_investments": ("CurrentInvestments",),
    "receivables": ("TradeReceivablesCurrent", "TradeReceivables"),
    "inventories": ("Inventories",),
    "payables": ("TradePayablesCurrent", "TradePayables"),
    "assets": ("Assets",),
    "current_assets": ("CurrentAssets",),
    "current_liabilities": ("CurrentLiabilities",),
}
TEXT_TAGS = {"symbol": "Symbol", "company": "NameOfTheCompany", "isin": "ISIN", "type_of_company": "TypeOfCompany",
             "nature": "NatureOfReportStandaloneConsolidated", "audited": "WhetherResultsAreAuditedOrUnaudited",
             "reporting": "TypeOfReportingPeriod"}
TIE = 0.005          # a line that adds up does so to within half a percent (of the larger side), or Rs 1 lakh
TIE_ABS = 1e5

RESULT_COLUMNS = (["symbol", "company", "isin", "consolidated", "ind_as", "audited", "kind", "period_start", "period_end",
                   "days", "broadcast_dt", "xbrl_url"] + list(DURATION_TAGS) + list(INSTANT_TAGS)
                  + ["bs_date", "income_ties", "pbt_ties", "profit_ties"])


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _ties(a, b) -> bool | None:
    if a is None or b is None:
        return None
    return abs(a - b) <= max(TIE_ABS, TIE * max(abs(a), abs(b)))


def checks(f: dict, ind_as: bool) -> tuple:
    """Whether a period's lines add up: (total income is revenue plus other income, profit before tax is income
    less expenses with the exceptional and extraordinary items, profit is profit before tax less tax with the
    associates' share, discontinued operations and, under Indian GAAP, the minority's share). Filers sign the
    exceptional, extraordinary and minority lines either way, so either sign adds up. None where a line is not filed."""
    g = lambda k: None if f.get(k) is None or (isinstance(f.get(k), float) and f.get(k) != f.get(k)) else float(f[k])   # noqa: E731
    known = [g("revenue"), g("other_income")]
    inc = _ties(g("total_income"), sum(known)) if all(x is not None for x in known) else None
    pbt_ok = None
    if g("total_income") is not None and g("total_expenses") is not None and g("pbt") is not None:
        x = (g("exceptional_items") or 0.0) + (g("extraordinary_items") or 0.0)
        base = g("total_income") - g("total_expenses")
        pbt_ok = bool(_ties(g("pbt"), base + x) or _ties(g("pbt"), base - x))
    profit_ok = None
    if g("pbt") is not None and g("tax") is not None and g("profit") is not None:
        base = g("pbt") - g("tax") + (g("associates") or 0.0) + (g("discontinued") or 0.0)
        m = 0.0 if ind_as else (g("minority_share") or 0.0)
        profit_ok = bool(_ties(g("profit"), base - m) or _ties(g("profit"), base + m))
    return inc, pbt_ok, profit_ok


def parse_results(content: bytes) -> list[dict]:
    """The half year (kind "H") and, where the filing carries it, the year to the same date (kind "Y")
    of one SME results XBRL, each with the balance sheet at that date. [] for a document with neither."""
    try:
        root = ET.fromstring(content)
    except ET.ParseError as e:
        log.debug("unparseable XBRL: %s", e)
        return []
    spans, instants = {}, {}
    for ctx in root.iter():
        if _local(ctx.tag) != "context" or not ctx.get("id"):
            continue
        start = end = inst = None
        dimensioned = False
        for node in ctx.iter():
            t, txt = _local(node.tag), (node.text or "").strip()
            if t == "startDate":
                start = txt
            elif t == "endDate":
                end = txt
            elif t == "instant":
                inst = txt
            elif t in ("explicitMember", "typedMember"):
                dimensioned = True          # a segment, an expense line or a related party: never the company total
        if dimensioned:
            continue
        try:
            if start and end:
                spans[ctx.get("id")] = (date.fromisoformat(start), date.fromisoformat(end))
            elif inst:
                instants[ctx.get("id")] = date.fromisoformat(inst)
        except ValueError:
            continue
    facts: dict[tuple[str, str], str] = {}
    for node in root.iter():
        ref = node.get("contextRef")
        if ref and (ref in spans or ref in instants):
            facts.setdefault((_local(node.tag), ref), (node.text or "").strip())
    if not spans:
        return []

    def days(c):
        a, b = spans[c]
        return (b - a).days + 1

    def filled(c):
        return any(k[1] == c for k in facts)

    halves = [c for c in spans if HALF_DAYS[0] <= days(c) <= HALF_DAYS[1] and filled(c)]
    all_years = [c for c in spans if YEAR_DAYS[0] <= days(c) <= YEAR_DAYS[1] and filled(c)]
    # an SME company that reports every quarter files its March results as the quarter and the year, with no half
    # year in them: the year is read (kind "Y"), and its second half is the year less its first (research/sme.py)
    if not halves and not all_years:
        return []
    texts = {k: next((facts[(tag, c)] for c in spans if (tag, c) in facts), None) for k, tag in TEXT_TAGS.items()}
    rank = lambda c: (spans[c][1], sum(1 for k in facts if k[1] == c))          # noqa: E731
    half = max(halves, key=rank) if halves else None
    end = spans[half][1] if half else spans[max(all_years, key=rank)][1]
    years = [c for c in all_years if spans[c][1] == end]
    years.sort(key=rank, reverse=True)
    inst = next((c for c, d in instants.items() if d == end), None)
    main = half or years[0]
    ind_as = (("ProfitLossForPeriod", main) in facts or ("Equity", inst) in facts
              or ("BorrowingsNoncurrent", inst) in facts) and ("ShareholdersFunds", inst) not in facts

    def pick(tags: dict, ctx) -> dict:
        out = {}
        for col, names in tags.items():
            out[col] = None
            for n in names:
                v = _num(facts.get((n, ctx))) if ctx is not None else None
                if v is not None:
                    out[col] = v
                    break
        return out

    bs = pick(INSTANT_TAGS, inst)
    if bs["equity_owners"] is None and bs["equity"] is not None:
        # Indian GAAP's shareholders' funds leave minority interest out; under Ind AS total equity holds it
        bs["equity_owners"] = bs["equity"] - (bs["minority"] or 0.0) if ind_as else bs["equity"]
    nature = (texts.get("nature") or "").lower()
    rows = []
    for kind, c in ([("H", half)] if half else []) + [("Y", y) for y in years[:1]]:
        f = pick(DURATION_TAGS, c)
        if f["profit_owners"] is None:
            f["profit_owners"] = f["profit"]
        inc, pbt_ok, profit_ok = checks(f, ind_as)
        rows.append({"symbol": texts.get("symbol"), "company": texts.get("company"), "isin": texts.get("isin"),
                     "consolidated": nature.startswith("cons"), "ind_as": bool(ind_as),
                     "audited": (texts.get("audited") or "").lower().startswith("audit"),
                     "kind": kind, "period_start": spans[c][0], "period_end": spans[c][1], "days": days(c),
                     **f, **bs, "bs_date": instants.get(inst) if inst else None,
                     "income_ties": inc, "pbt_ties": pbt_ok, "profit_ties": profit_ok})
    return rows


def fetch_results(start: date, end: date, session=None, tried: set | None = None, limit: int | None = None,
                  pause: float = 0.5) -> tuple[pd.DataFrame, list[dict]]:
    """Every SME results filing broadcast from start to end, read: (rows as parse_results gives them,
    with the listing's broadcast time and XBRL address; the files tried, each with its outcome).
    A file in `tried` is not read again."""
    from zen.data import financials
    from zen.data.bhavcopy import _session
    s = session or _session()
    lst = financials.listing(start=start, end=end, session=s, index="sme")
    tried = tried or set()
    rows, log_ = [], []
    if lst.empty:
        return pd.DataFrame(columns=RESULT_COLUMNS), log_
    lst = lst[~lst["xbrl_url"].isin(tried)].sort_values("broadcast_dt")
    if limit is not None:
        lst = lst.head(limit)
    return read_listed(lst, s, pause)


def read_listed(lst: pd.DataFrame, s, pause: float = 0.5) -> tuple[pd.DataFrame, list[dict]]:
    """Read each listed filing's XBRL (columns symbol, period_end, broadcast_dt, xbrl_url and, from NSE's listing,
    consolidated: where it is missing the document's own basis is kept)."""
    rows, log_ = [], []
    if "consolidated" not in lst:
        lst = lst.assign(consolidated=None)
    for r in lst.itertuples():
        try:
            resp = s.get(r.xbrl_url, timeout=60)
            resp.raise_for_status()
            got = parse_results(resp.content)
            outcome = "ok" if any(g["kind"] == "H" for g in got) else "year only" if got else "no half year"
        except Exception as e:                                         # noqa: BLE001 - tried again next run
            log.warning("%s %s: %s", r.symbol, r.xbrl_url, e)
            got, outcome = [], None
        if outcome is not None:
            log_.append({"xbrl_url": r.xbrl_url, "symbol": r.symbol, "period_end": r.period_end,
                         "broadcast_dt": r.broadcast_dt, "outcome": outcome, "tried_at": datetime.now().replace(microsecond=0)})
        for g in got:
            # the listing's own symbol, period and basis win: a filer's document can carry another's symbol
            g.update(symbol=r.symbol, broadcast_dt=r.broadcast_dt, xbrl_url=r.xbrl_url)
            if r.consolidated is not None and not pd.isna(r.consolidated):
                g["consolidated"] = bool(r.consolidated)
            if g["kind"] in ("H", "Y") and g["period_end"] != pd.Timestamp(r.period_end).date():
                g["kind"] += "?"           # the document's period is not the one the listing says: kept, never read
            rows.append(g)
        if pause:
            time.sleep(pause)
    return pd.DataFrame(rows, columns=RESULT_COLUMNS), log_


# --------------------------------------------------------------------------- filings, shareholding, corporate actions

def fetch_announcements(start: date, end: date, session=None, strict: bool = False) -> pd.DataFrame:
    from zen.data import announcements
    return announcements.fetch(start, end, session=session, strict=strict, api=ANN_API)


def fetch_shareholding(start: date, end: date, session=None) -> pd.DataFrame:
    from zen.data import shareholding
    return shareholding.fetch_shareholding(start, end, session=session, api=SH_API)


def fetch_corpactions(start: date, end: date, session=None) -> pd.DataFrame:
    from zen.data import corpactions
    return corpactions.fetch(start, end, session=session, api=CA_API)


# --------------------------------------------------------------------------- storage

def tried_urls(path: Path = TRIED_FILE) -> set:
    if not path.exists():
        return set()
    return set(pd.read_csv(path)["xbrl_url"])


def save_tried(entries: list[dict], path: Path = TRIED_FILE) -> None:
    if not entries:
        return
    new = pd.DataFrame(entries)
    old = pd.read_csv(path) if path.exists() else pd.DataFrame(columns=new.columns)
    path.parent.mkdir(parents=True, exist_ok=True)
    pd.concat([old, new], ignore_index=True).drop_duplicates("xbrl_url", keep="last").to_csv(path, index=False, lineterminator="\n")


def _typed_results(df: pd.DataFrame) -> pd.DataFrame:
    out = df.reindex(columns=RESULT_COLUMNS).copy()
    for c in ("period_start", "period_end", "bs_date"):
        out[c] = pd.to_datetime(out[c]).astype("datetime64[us]")
    out["broadcast_dt"] = pd.to_datetime(out["broadcast_dt"]).astype("datetime64[us]")
    for c in list(DURATION_TAGS) + list(INSTANT_TAGS):
        out[c] = pd.to_numeric(out[c], errors="coerce").astype("float64")
    for c in ("consolidated", "ind_as", "audited"):
        out[c] = out[c].fillna(False).astype(bool)
    for c in ("income_ties", "pbt_ties", "profit_ties"):
        out[c] = out[c].astype("boolean")
    out["days"] = pd.to_numeric(out["days"], errors="coerce").astype("Int64")
    return out


def recheck(df: pd.DataFrame) -> pd.DataFrame:
    """The rows with their checks worked out again from their own lines (checks), as typed for storage."""
    out = df.copy()
    got = [checks(r, bool(r["ind_as"])) for r in out.to_dict("records")]
    for i, c in enumerate(("income_ties", "pbt_ties", "profit_ties")):
        out[c] = pd.array([x[i] for x in got], dtype="boolean")
    return out


def write_results(df: pd.DataFrame, out_dir: Path = RESULTS_DIR) -> list[Path]:
    """One parquet per year of period end; a filing's rows are keyed by its XBRL address and kind. The checks are
    worked out again on every write, for the rows already stored too."""
    if df.empty:
        return []
    df = _typed_results(df)
    written = []
    for year, chunk in df.groupby(df["period_end"].dt.year):
        p = out_dir / f"{int(year)}.parquet"
        p.parent.mkdir(parents=True, exist_ok=True)
        if p.exists():
            chunk = pd.concat([_typed_results(pd.read_parquet(p)), chunk], ignore_index=True)
        chunk = recheck(chunk.drop_duplicates(["xbrl_url", "kind"], keep="last").sort_values(["symbol", "period_end", "broadcast_dt", "kind"]))
        chunk.to_parquet(p, index=False, compression="zstd")
        written.append(p)
    return written


def write_list(df: pd.DataFrame, path: Path = LIST_FILE) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    out = df.reindex(columns=LIST_COLUMNS).copy()
    out["listed"] = pd.to_datetime(out["listed"]).astype("datetime64[us]")
    out.sort_values("symbol").to_parquet(path, index=False, compression="zstd")


def write_facts(new: pd.DataFrame, path: Path = FACTS_FILE) -> pd.DataFrame:
    """Merge newly fetched facts into the stored ones: a symbol's last good fetch is kept over a failed one."""
    old = pd.read_parquet(path) if path.exists() else pd.DataFrame(columns=FACT_COLUMNS)
    good = new[new["note"] == "ok"]
    bad = new[(new["note"] != "ok") & ~new["symbol"].isin(old["symbol"])]
    out = pd.concat([old[~old["symbol"].isin(good["symbol"])], good, bad], ignore_index=True).reindex(columns=FACT_COLUMNS)
    out["listed"] = pd.to_datetime(out["listed"]).astype("datetime64[us]")
    out["fetched_at"] = pd.to_datetime(out["fetched_at"]).astype("datetime64[us]")
    for c in ("issued", "face_value", "market_lot", "band_lo", "band_hi", "band_pct", "nse_mcap", "last_price", "close_price"):
        out[c] = pd.to_numeric(out[c], errors="coerce").astype("float64")
    path.parent.mkdir(parents=True, exist_ok=True)
    out = out.sort_values("symbol").reset_index(drop=True)
    out.to_parquet(path, index=False, compression="zstd")
    return out


def write_announcements(df: pd.DataFrame, out_dir: Path = ANN_DIR) -> list[Path]:
    from zen.data import announcements
    return announcements.write_parquet(df, out_dir=out_dir)


def write_shareholding(df: pd.DataFrame, out_dir: Path = SH_DIR) -> list[Path]:
    from zen.data import shareholding
    return shareholding.write_shareholding(df, out_dir=out_dir)


def write_corpactions(df: pd.DataFrame, out_dir: Path = CA_DIR) -> list[Path]:
    """As corpactions.write_parquet, with the factor typed: a year whose actions are all dividends would
    otherwise store it as a column of nulls that no other year's file can be read with."""
    from zen.data import corpactions
    if df.empty:
        return []
    paths = corpactions.write_parquet(df.astype({"factor": "float64"}), out_dir=out_dir)
    for p in paths:
        pd.read_parquet(p).astype({"factor": "float64"}).to_parquet(p, index=False, compression="zstd")
    return paths


TABLES = {"sme_list": (LIST_FILE, False), "sme_facts": (FACTS_FILE, False), "sme_results": (RESULTS_DIR, True),
          "sme_announcements": (ANN_DIR, True), "sme_shareholding": (SH_DIR, True), "sme_corpactions": (CA_DIR, True)}


def rebuild(con, root: Path = DIR) -> int:
    """The sme_* tables from data/sme: optional research data, read by no strategy. A table with no
    files yet is not created, and readers check for it."""
    n = 0
    for table, (path, is_dir) in TABLES.items():
        p = root / path.relative_to(DIR)
        pattern = str(p / "**" / "*.parquet") if is_dir else str(p)
        if (is_dir and not (p.exists() and any(p.rglob("*.parquet")))) or (not is_dir and not p.exists()):
            con.execute(f"DROP TABLE IF EXISTS {table}")
            continue
        con.execute(f"CREATE OR REPLACE TABLE {table} AS SELECT * FROM read_parquet('{pattern}', union_by_name=true)")
        n += con.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
    return n
