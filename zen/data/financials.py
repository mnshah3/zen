"""Quarterly financials: the 2025-onward scheme, and the shared XBRL parser.

TWO ENDPOINTS, TWO ERAS

/api/integrated-filing-results is the scheme NSE introduced in 2025. It carries
income statement and balance sheet as tagged Ind-AS XBRL and stamps every
filing with the moment NSE broadcast it.

Everything before 2025 comes from the older endpoint, handled in
financials_legacy.py. That one was written off here as a dead end -- the note
this docstring used to carry said it "serves a single quarter" -- which was
wrong. It returns nothing unless `period=Quarterly` is passed, and with it
returns 87,449 filings back to 2016. Reading a docstring for a conclusion
someone else reached is how a wrong one survives; this one survived for weeks.

WHAT THE COMBINED ARCHIVE SUPPORTS -- measured, not assumed

  Income statement   2018 onward, quarterly, standalone and consolidated
  Balance sheet      Sep 2022 onward, half-yearly, as SEBI requires
  Broadcast stamps   throughout, so point-in-time filtering holds

So a live screen works on everything. A backtest of income-statement factors
has about 29 quarters; one of leverage or return-on-capital has about 14, which
is one market regime and worth saying out loud whenever a number comes out of
it.

POINT-IN-TIME

`broadcast_dt` is when NSE published the filing, not when the period ended. A
December quarter is published in mid-January; a screen filtering on period end
would grant itself six weeks of foresight. known_at() filters on broadcast_dt,
and the table keeps every revision so that a query about November cannot see a
correction published in January.

EXCEPTIONAL ITEMS

Indian companies book one-off land sales and write-offs above the profit line
often enough that raw net profit is a poor guide to earning power.
`profit_normalised` strips them, `profit_reported` keeps them, and both are
stored so a screen's choice is visible rather than implicit.
"""

from __future__ import annotations

import logging
import re
import time
from datetime import date, datetime
from pathlib import Path
from xml.etree import ElementTree as ET

import pandas as pd

from zen.data.bhavcopy import _session

log = logging.getLogger(__name__)

WARMUP = "https://www.nseindia.com/companies-listing/corporate-filings-financial-results"
BY_SYMBOL = ("https://www.nseindia.com/api/integrated-filing-results"
             "?index=equities&symbol={symbol}")
BY_RANGE = ("https://www.nseindia.com/api/integrated-filing-results"
            "?index=equities&from_date={frm}&to_date={to}&size={size}&page={page}")

PARQUET_DIR = Path("data/financials")

# Ind-AS taxonomy tags. Balance-sheet tags appear only in March and September
# filings; their absence in a June or December filing is expected, not an error.
TAGS = {
    # income statement
    "RevenueFromOperations": "revenue",
    "OtherIncome": "other_income",
    "Income": "total_income",
    "CostOfMaterialsConsumed": "materials",
    "EmployeeBenefitExpense": "employee_cost",
    "FinanceCosts": "finance_costs",
    "DepreciationDepletionAndAmortisationExpense": "depreciation",
    "OtherExpenses": "other_expenses",
    "Expenses": "total_expenses",
    "ProfitBeforeExceptionalItemsAndTax": "pbt_before_exceptional",
    "ExceptionalItemsBeforeTax": "exceptional_items",
    "ProfitBeforeTax": "pbt",
    "TaxExpense": "tax",
    "ProfitLossForPeriodFromContinuingOperations": "profit_continuing",
    "ProfitLossForPeriod": "profit_reported",
    "BasicEarningsLossPerShareFromContinuingOperations": "eps_basic",
    "DilutedEarningsLossPerShareFromContinuingOperations": "eps_diluted",
    # balance sheet -- half-yearly only
    "BorrowingsNoncurrent": "debt_long",
    "BorrowingsCurrent": "debt_short",
    "Equity": "equity",
    "EquityShareCapital": "equity_capital",
    "OtherEquity": "other_equity",
    "Assets": "assets",
    "Liabilities": "liabilities",
    "CurrentAssets": "current_assets",
    "CurrentLiabilities": "current_liabilities",
    "NoncurrentAssets": "noncurrent_assets",
    "NoncurrentLiabilities": "noncurrent_liabilities",
}

# Insurers file in IRDAI's formats (life "_LI_", general "_GI_" documents). These carry
# assets and the current lines under the Ind-AS names above but profit, EPS and net
# worth under their own, which were not read until 2026-10-18: no insurer had a profit,
# an EPS or a share count in the archive, so none could be valued. Their names are read
# only from a document carrying INSURANCE_MARK, the EPS line both formats share and the
# Ind-AS statement never uses, so no other filing can pick them up.
#
# The two formats use the same names for different lines, measured on all 109 insurer
# filings stored on 2026-10-18 (57 life, 52 general):
#   * ShareholdersFunds is a life insurer's net worth (share capital, reserves and the
#     shareholders' fair value change account) but only that fair value change account
#     in a general insurer's balance sheet. A general insurer's net worth is therefore
#     share capital + reserves and surplus + that line (ICICIGI, 30 Sep 2026: 499.6 +
#     17,505.7 + 814.6 crore, against 814.6 crore read as its net worth before).
#   * A general insurer's "profit before extraordinary items" is before tax (it equals
#     its profit before tax in all 52), so it is not taken as profit after tax.
#   * ProvisionForTax is a general insurer's tax (profit before less after tax in all
#     52) but the first one in a life filing is the policyholders' account's (it differs
#     from profit before less after tax in 56 of 57), so a life insurer's tax is taken
#     as that difference instead.
#   * Both report one EPS as "basic and diluted"; before extraordinary items is the
#     counterpart of EPS from continuing operations, so it fills both.
INSURANCE_MARK = b"BasicAndDilutedEPSAfterExtraordinaryItemsNetOfTaxExpenseForThePeriodNotToBeAnnualized"
GENERAL_MARK = b"GrossPremiumsWritten"          # in all 52 general filings, none of the 57 life
INSURANCE_TAGS = {
    "BasicAndDilutedEPSBeforeExtraordinaryItemsNetOfTaxExpenseForThePeriodNotToBeAnnualized": "eps_basic",
    "ShareCapital": "equity_capital",
    "ReservesAndSurplus": "other_equity",
}
LIFE_TAGS = {
    **INSURANCE_TAGS,
    "ProfitLossBeforeTax": "pbt",
    "ProfitLossAfterTaxBeforeExtraordinaryItems": "profit_continuing",
    "ProfitLossAfterTaxAndExtraordinaryItems": "profit_reported",
    "ShareholdersFunds": "equity",
}
GENERAL_TAGS = {
    **INSURANCE_TAGS,
    "OperatingIncome": "total_income",            # the revenue account's total, as a life insurer's Income
    "ProfitOrLossBeforeTax": "pbt",
    "ProvisionForTax": "tax",
    "ProfitLossAfterTax": "profit_reported",
    "ShareholdersFunds": "_fair_value_shareholders",
}


# EPS ON ANOTHER LINE (20 Nov 2026). The statement has three EPS lines: from continuing operations (the one
# read, TAGS), from discontinued operations, and from both. Some filers put the quarter's EPS on the wrong
# one and 0 on the continuing line: Shaily Engineering's consolidated Mar, Jun and Sep 2026 filings show
# continuing 0, discontinued 8.74, 10.45 and 13.32 and both 8.74, 10.45 and 13.32, with no discontinued
# operations at all; Orissa Minerals' Sep 2023 one 0, 3.21 and 3.21. Read as filed, its trailing EPS was a
# quarter of the real one and its P/E history jumped from 74 to 390. Others leave every EPS line at 0 beside
# a profit (BPL, Sep 2023: Rs 9.8 crore of profit, all six lines 0.00), or drop the minus sign of a loss
# (Orissa Minerals, Jun 2024: a Rs 2.08 crore loss on 60 lakh shares, EPS filed as 3.46). Read from the same
# context as the rest of the quarter, the lines below decide, and only within the document itself:
#   * a continuing-operations EPS that is 0 or absent beside a profit, in a filing with no profit from
#     discontinued operations, is the "both" line where that one is not 0, has the profit's sign and, where
#     the filing states its share count, is that profit over it within 25% (and an EPS's rounding);
#   * an EPS of 0 on every line beside a profit that is at least 5 paise a share (the filing's own paid-up
#     capital over its face value) was not given: it is left empty, not 0;
#   * an EPS of the opposite sign to the profit it is of (the owners' share where the filing states one) that
#     is that profit over the filing's own share count within 2% is that EPS with its sign put right.
# `detail["eps_fix"]` says which, when one applies.
EPS_LINES = {
    "BasicEarningsLossPerShareFromContinuingAndDiscontinuedOperations": "_eps_both",
    "DilutedEarningsLossPerShareFromContinuingAndDiscontinuedOperations": "_eps_both_diluted",
    "ProfitLossFromDiscontinuedOperationsAfterTax": "_profit_discontinued",
    "ProfitOrLossAttributableToOwnersOfParent": "_profit_owners",
    "PaidUpValueOfEquityShareCapital": "_paid_up",
    "FaceValueOfEquityShareCapital": "_face_value",
}
EPS_SHARE_FLOOR = 0.05          # Rs a share: a profit this large cannot round to an EPS of 0.00
EPS_SIGN_BAND = 0.02
EPS_BOTH_BAND = 0.25


def _eps_lines(facts: dict) -> str | None:
    """Put the quarter's EPS right where it is on another line (EPS ON ANOTHER LINE), in place; drops the
    helper lines. Returns what was done, or None."""
    both, both_d = facts.pop("_eps_both", None), facts.pop("_eps_both_diluted", None)
    disc, owners = facts.pop("_profit_discontinued", None), facts.pop("_profit_owners", None)
    paid, face = facts.pop("_paid_up", None), facts.pop("_face_value", None)
    profit = facts.get("profit_continuing", facts.get("profit_reported"))
    eps = facts.get("eps_basic")
    if not profit:
        return None
    shares = paid / face if paid and face and paid > 0 and face > 0 else None
    of = owners if owners else profit
    if not eps and not disc and both and (both > 0) == (of > 0):
        # and, where the filing states its share count, the line is that profit over it (25%, and the
        # rounding of an EPS filed to two decimals): Gangotri Textiles' -0.10 beside a loss of Rs 2.4 lakh
        # on 2.1 crore shares is not its EPS, and is left as filed
        if shares is None or abs(abs(both) * shares / abs(of) - 1) <= EPS_BOTH_BAND + 0.005 / abs(both):
            facts["eps_basic"] = both
            if not facts.get("eps_diluted"):
                facts["eps_diluted"] = both_d if both_d else both
            return "both_line"
    if shares is None:
        return None
    if eps == 0 and not both and abs(profit) / shares >= EPS_SHARE_FLOOR:
        facts.pop("eps_basic", None)
        if not facts.get("eps_diluted"):
            facts.pop("eps_diluted", None)
        return "not_given"
    if eps and of and (eps > 0) != (of > 0) and abs(abs(eps) * shares / abs(of) - 1) <= EPS_SIGN_BAND:
        facts["eps_basic"] = -eps
        d = facts.get("eps_diluted")
        if d and (d > 0) == (eps > 0):
            facts["eps_diluted"] = -d
        return "sign"
    return None


def _insurer_facts(facts: dict, general: bool) -> dict:
    """The lines an insurer's format does not state the way the Ind-AS one does (see LIFE_TAGS)."""
    if "eps_basic" in facts:
        facts["eps_diluted"] = facts["eps_basic"]
    if general:
        fv = facts.pop("_fair_value_shareholders", None)
        facts.pop("equity", None)
        if "equity_capital" in facts and "other_equity" in facts:
            facts["equity"] = facts["equity_capital"] + facts["other_equity"] + (fv or 0.0)
    elif "pbt" in facts and "profit_continuing" in facts:
        facts["tax"] = facts["pbt"] - facts["profit_continuing"]
    return facts


DERIVED = ["ebitda", "profit_normalised", "shares_implied",
           "debt_total", "debt_to_equity", "has_balance_sheet"]

# quarter_span_days and then excise_duty are LAST, after xbrl_url, and must stay so (a column added
# later goes after them). The table is
# rebuilt with a positional INSERT ... SELECT * over read_parquet(union_by_name),
# and union_by_name appends a column missing from the first file at the end. A
# file written before the column existed then lines up with one written after
# only if the new column is the last one in both.
COLUMNS = ["symbol", "company", "period_end", "broadcast_dt", "consolidated",
           "audited", *dict.fromkeys(TAGS.values()), *DERIVED, "xbrl_url",
           "quarter_span_days", "excise_duty"]

SCHEMA = """
CREATE TABLE IF NOT EXISTS financials (
    symbol       VARCHAR NOT NULL,
    company      VARCHAR,
    period_end   DATE    NOT NULL,
    broadcast_dt TIMESTAMP NOT NULL,
    consolidated BOOLEAN NOT NULL,
    audited      BOOLEAN,
    revenue DOUBLE, other_income DOUBLE, total_income DOUBLE,
    materials DOUBLE, employee_cost DOUBLE, finance_costs DOUBLE,
    depreciation DOUBLE, other_expenses DOUBLE, total_expenses DOUBLE,
    pbt_before_exceptional DOUBLE, exceptional_items DOUBLE,
    pbt DOUBLE, tax DOUBLE,
    profit_continuing DOUBLE, profit_reported DOUBLE,
    eps_basic DOUBLE, eps_diluted DOUBLE,
    debt_long DOUBLE, debt_short DOUBLE, equity DOUBLE,
    equity_capital DOUBLE, other_equity DOUBLE,
    assets DOUBLE, liabilities DOUBLE,
    current_assets DOUBLE, current_liabilities DOUBLE,
    noncurrent_assets DOUBLE, noncurrent_liabilities DOUBLE,
    ebitda DOUBLE, profit_normalised DOUBLE, shares_implied DOUBLE,
    debt_total DOUBLE, debt_to_equity DOUBLE, has_balance_sheet BOOLEAN,
    xbrl_url VARCHAR,
    -- Days spanned by the context the income-statement figures came from;
    -- NULL when none were taken (a filing tagging only a half-year or year has
    -- its duration figures left empty) and in rows parsed before the column.
    quarter_span_days INTEGER,
    -- The quarter's excise duty, a line of other expenses (EXCISE_LINE), from 21 Oct 2026; NULL
    -- where the filing has no such line and in rows parsed before the column.
    excise_duty DOUBLE,
    -- Keyed on the DOCUMENT, not on (symbol, period, basis). A company files a
    -- quarter and then files it again: 572 keys in this archive, 132 of them
    -- with revised figures. Keying on the period would keep only the last
    -- version, and a backtest asking what was known in November would then see
    -- a correction published in January. Every version is kept and known_at()
    -- picks the latest one that had actually been broadcast by the as-of date.
    PRIMARY KEY (xbrl_url)
);
"""


def _dt(raw) -> datetime | None:
    for fmt in ("%d-%b-%Y %H:%M:%S", "%d-%b-%Y %H:%M", "%d-%b-%Y",
                "%d-%B-%Y %H:%M:%S"):
        try:
            return datetime.strptime(str(raw or "").strip(), fmt)
        except ValueError:
            continue
    return None


_NSE_ARCHIVES = re.compile(r"^https?://nsearchives\.nseindia\.(?:com|in)/", re.I)


def doc_key(url) -> str:
    """One key for one document. NSE has listed the same XBRL file under nsearchives.nseindia.com and,
    since 2026, nsearchives.nseindia.in; keyed by the URL as listed, 681 filings were stored twice
    (identical figures, found 30 Nov 2026). The URL itself is stored and fetched as listed."""
    return _NSE_ARCHIVES.sub("https://nsearchives.nseindia.com/", str(url).strip())


def _period(raw) -> date | None:
    v = _dt(raw)
    return v.date() if v else None


def _rows(payload) -> list:
    return payload if isinstance(payload, list) else (payload or {}).get("data", [])


def _warm(s, tries: int = 2) -> None:
    """Open NSE's filings page for its cookies before the API is asked anything.

    From cloud machines that page is at times too slow to answer while the API itself still works
    with the home page's cookies (the session already holds them, and the announcements job uses
    nothing else). So a page that never answers is retried, then passed over with a warning. The
    listing's own pages are what must not fail: they retry and then raise, so a window can never
    come back short."""
    for attempt in range(tries):
        try:
            s.get(WARMUP, timeout=25)
            return
        except Exception as e:                                       # noqa: BLE001
            if attempt == tries - 1:
                log.warning("NSE filings page did not answer (%s); going on with the home page's cookies", e)
                return
            log.warning("NSE warm-up attempt %d timed out, retrying", attempt + 1)
            time.sleep(5 * (attempt + 1))


def listing(symbol: str | None = None, start: date | None = None,
            end: date | None = None, session=None, page_size: int = 100,
            max_pages: int = 200, index: str = "equities") -> pd.DataFrame:
    """Financial filings, by symbol or across a broadcast-date window. `index` is NSE's board:
    "equities" (the main board, the default) or "sme" (NSE Emerge, zen.data.sme).

    The feed mixes "Integrated Filing- Financials" with governance filings;
    only the former carry figures, so the rest are dropped here rather than
    silently producing empty XBRL parses downstream.
    """
    s = session or _session()
    _warm(s)

    raw = []
    if symbol:
        r = s.get(BY_SYMBOL.format(symbol=symbol).replace("index=equities", f"index={index}"), timeout=60)
        r.raise_for_status()
        raw = _rows(r.json())
    else:
        if not (start and end):
            raise ValueError("a date range is required when no symbol is given")
        for page in range(1, max_pages + 1):
            url = BY_RANGE.format(frm=f"{start:%d-%m-%Y}", to=f"{end:%d-%m-%Y}",
                                  size=page_size, page=page).replace("index=equities", f"index={index}")
            # A failed page used to log a warning and stop, returning whatever
            # had arrived so far as if it were the whole window. That is how
            # the March 2025 quarter came to hold 1,516 companies against about
            # 2,200 either side of it: results season is when pages fail, and
            # a short list looks exactly like a quiet week. Retry, then raise.
            batch, last_err = None, None
            for attempt in range(3):
                try:
                    r = s.get(url, timeout=90)
                    r.raise_for_status()
                    payload = r.json()
                    # A 200 carrying something other than rows (an error page,
                    # a bot check) is a failure, not an empty page.
                    if not isinstance(payload, (list, dict)) or (
                            isinstance(payload, dict) and "data" not in payload):
                        raise ValueError(f"unexpected payload: {str(payload)[:120]}")
                    batch = _rows(payload)
                    break
                except Exception as e:                               # noqa: BLE001
                    last_err = e
                    log.warning("page %d attempt %d failed (%s)", page, attempt + 1, e)
                    time.sleep(2 * (attempt + 1))
                    try:
                        s.get(WARMUP, timeout=25)
                    except Exception:                                # noqa: BLE001
                        pass
            if batch is None:
                raise RuntimeError(
                    f"financials listing {start}..{end} failed on page {page} after "
                    f"3 attempts ({last_err}); refusing to return a partial window")
            if not batch:
                break
            raw.extend(batch)
            if len(batch) < page_size:
                break
        else:
            raise RuntimeError(f"financials listing {start}..{end} still had rows after "
                               f"{max_pages} pages; narrow the window rather than truncate")

    out = []
    for row in raw:
        if "financial" not in str(row.get("type", "")).lower():
            continue
        bdt = _dt(row.get("broadcast_Date") or row.get("creation_Date"))
        pe = _period(row.get("qe_Date"))
        sym = (row.get("symbol") or "").strip()
        url = str(row.get("xbrl") or row.get("ixbrl") or "").strip()
        if not (bdt and pe and sym and url.startswith("http")):
            continue
        out.append({
            "symbol": sym,
            "company": (row.get("cmName") or row.get("smName") or "").strip() or None,
            "period_end": pe,
            "broadcast_dt": bdt,
            "consolidated": str(row.get("consolidated", "")).lower().startswith("cons"),
            "audited": str(row.get("audited", "")).lower().startswith("audit"),
            "xbrl_url": url,
        })
    return pd.DataFrame(out)


# The longest span whose figures are accepted as "the quarter". Calendar
# quarters run 89 to 92 days; 100 leaves room for a quarter that ends a few
# days off the calendar and is still far below a half-year (181-183) or a year.
QUARTER_MAX_DAYS = 100

# EXCISE DUTY. Revenue from operations is filed GROSS of excise duty (Ind AS 115 keeps it in
# revenue; GST and cess are left out), and the duty is one of the lines the filing breaks "other
# expenses" into (DetailsOfOtherExpensesAxis, each with a DescriptionOfOtherExpenses). For the few
# industries still under excise -- tobacco, liquor, fuel, natural gas -- revenue then mixes sales with
# a tax collected for the state: ITC's Jun-2026 quarter files Rs 29,523 crore of revenue, of which
# Rs 10,409 crore is excise duty, after cigarettes moved from a cess to an excise duty in Feb 2026.
# The duty is kept as its own column so a reader can take revenue net of it (Screener's "Sales" is,
# to the crore: 29,523 - 10,409 = 19,114). Only a line described as excise duty alone is counted;
# "Excise duty, VAT and TCS" or "Royalty, Cess & Excise Duty" mix it with other items the filing
# does not split, and "Excise Duty and Service Tax" with a tax that ended in 2017, so they are left
# out. "Excise duty recovered" is Reliance's own name for it in some quarters (the duty recovered from
# customers in the price): its Jun-2026 line, Rs 2,382 crore, is exactly what separates its filed
# revenue from Screener's. Misspellings filers use are accepted ("Exise", "Exice", "Excie", "Exciese",
# GAIL's "EnExcise": 36 filings of the 38 companies on 21 Oct 2026).
EXCISE_LINE = re.compile(r"^(state\s+|en)?ex(?=[ces]*i)[cise]{2,5}\s+dut(y|ies)(\s+(expenses?|recovered|(on|in)\s+.*))?$",
                         re.IGNORECASE)


def parse_xbrl(content: bytes, detail: dict | None = None, tags: dict | None = None) -> dict:
    """Extract tagged figures for the period being reported.

    A filing carries several contexts: the quarter just ended, the year-ago
    quarter, cumulative periods, and instant contexts for balance-sheet items.
    Duration facts are taken from the shortest span ending latest -- the
    quarter itself rather than a nine-month cumulative -- and instant facts
    from the latest instant, which is the balance-sheet date.

    THE QUARTER MUST BE A QUARTER. "Shortest span ending latest" is only the
    quarter when the filing tags one. DELTACORP's first Sep-2025 filing tags
    its income statement for 2025-04-01 to 2025-09-30 and nothing shorter, so
    the rule returned a half-year as the quarter (2,619.5m against a real
    quarter of 1,310.5m in its own revised filing three days later). A March
    filing carrying only the year would have been stored four times too large.
    So duration facts are accepted only from a span of at most
    QUARTER_MAX_DAYS. When the chosen span is longer, the filing's income
    statement is treated as NOT REPORTED: left empty, never derived (no H1
    minus Q1), because a derivation silently mixes two documents. Instant
    (balance-sheet) facts are still taken; a half-year filing's balance sheet
    is exactly as valid as a quarter's.

    `quarter_span_days` is returned with the figures: the length in days of the
    span the duration facts came from, absent when none were taken.

    `tags` maps XBRL element names to output columns; it defaults to TAGS (the Ind-AS
    statement). Another taxonomy (banks' results, zen/data/bank_results.py) passes its own map
    and gets exactly the same period rules.

    `detail`, when a dict is passed, is filled with why: duration_source
    ("declared", "OneD", "audit_fallback" or None), rejected_span_days (the
    length of a refused period; an undated OneD is accepted as the quarter, see
    below, so it is never refused), and dropped_columns
    -- figures present in the document that this rule refused.
    """
    tagmap = TAGS if tags is None else tags
    insurer = tags is None and INSURANCE_MARK in content
    general = insurer and GENERAL_MARK in content
    if insurer:
        tagmap = {**TAGS, **(GENERAL_TAGS if general else LIFE_TAGS)}
    elif tags is None:
        tagmap = {**TAGS, **EPS_LINES}            # helper lines, read and dropped below (EPS ON ANOTHER LINE)
    try:
        root = ET.fromstring(content)
    except ET.ParseError as e:
        log.debug("unparseable XBRL: %s", e)
        return {}

    spans: dict[str, tuple[date, date]] = {}
    instants: dict[str, date] = {}
    # Contexts whose ONLY dimension is the audit-qualification axis. Used to
    # fill a tag that has no undimensioned fact at all, never to override one.
    audited: dict[str, tuple] = {}
    # Periods of the declared, dimensioned "One..." contexts. In the 2018-2024
    # documents these carry the same reporting-period dates the undeclared
    # OneD stands for; they date OneD when its own date facts are missing.
    one_dim_spans: set[tuple[date, date]] = set()
    expense_ctx: dict[str, tuple[date, date]] = {}      # other expenses broken down, by line
    for ctx in root.iter():
        if not (ctx.tag.endswith("}context") or ctx.tag == "context"):
            continue
        cid = ctx.get("id")
        if not cid:
            continue
        start = end = inst = None
        dimensioned = False
        axes = []
        for node in ctx.iter():
            tag = node.tag.split("}")[-1]
            txt = (node.text or "").strip()
            if tag == "startDate" and txt:
                start = txt
            elif tag == "endDate" and txt:
                end = txt
            elif tag == "instant" and txt:
                inst = txt
            elif tag in ("explicitMember", "typedMember"):
                axes.append(((node.get("dimension") or "").split(":")[-1],
                             txt.split(":")[-1]))
                # A dimensioned context reports one SEGMENT, not the company:
                # ReportableSegmentsAxis, DetailsOfOtherExpensesAxis and the
                # rest all carry the same period as the company total, so a
                # rule that selects on dates alone ties with them and picks
                # whichever appears first in the document. That silently
                # returned one business division's revenue as if it were the
                # whole company. Company totals are always undimensioned.
                dimensioned = True
        try:
            if start and end:
                period = ("span", date.fromisoformat(start), date.fromisoformat(end))
            elif inst:
                period = ("instant", date.fromisoformat(inst))
            else:
                continue
        except ValueError:
            continue

        if dimensioned:
            if period[0] == "span" and cid.startswith("One"):
                one_dim_spans.add((period[1], period[2]))
            if period[0] == "span" and any(a.endswith("OtherExpensesAxis") for a, _ in axes):
                expense_ctx[cid] = (period[1], period[2])
            # One exception, and only one. AuditedOrAdjustedAxis is SEBI's
            # statement-of-impact-of-audit-qualifications disclosure, not a
            # business segment: AuditedMember is the company as reported and
            # AdjustedMember is the same company after the auditor's
            # qualifications. Some small caps tag Assets and Liabilities under
            # it and nowhere else, so treating it like a segment discards a
            # company total that is not in dispute -- PLATIND's two Assets
            # facts are byte-identical across both members.
            #
            # Held as a FALLBACK rather than a preference. Of 114 documents
            # carrying the axis, 44 have both an undimensioned Assets and an
            # AuditedMember Assets, and 19 of those disagree -- one reports
            # undimensioned liabilities of 29.1bn against an audited figure of
            # 558m that equals its own assets and is plainly a filer error.
            # Undimensioned wins wherever it exists.
            if axes == [("AuditedOrAdjustedAxis", "AuditedMember")]:
                audited[cid] = period
            continue

        if period[0] == "span":
            spans[cid] = (period[1], period[2])
        else:
            instants[cid] = period[1]

    def pick_duration(candidates: dict) -> tuple[set, int | None, set, int | None]:
        """(accepted refs, their span, refused refs, the refused span)."""
        if not candidates:
            return set(), None, set(), None
        latest_end = max(b for _, b in candidates.values())
        shortest = min((b - a).days for a, b in candidates.values() if b == latest_end)
        chosen = {c for c, (a, b) in candidates.items()
                  if b == latest_end and (b - a).days == shortest}
        if shortest <= QUARTER_MAX_DAYS:
            return chosen, shortest, set(), None
        return set(), None, chosen, shortest

    dur, span_days, rejected, refused_days = pick_duration(spans)
    rejected_days = [refused_days] if rejected else []
    inst: set[str] = set()
    if instants:
        latest = max(instants.values())
        inst |= {c for c, d in instants.items() if d == latest}

    # The 2018-2024 filings declare ONLY dimensioned segment contexts and then
    # reference the company-level figures through a context they never declare
    # -- "OneD" for the period and "OneI" for the balance-sheet instant. It is
    # invalid XBRL, but it is what NSE served for seven years, and a parser
    # that ignores it reads a filing as segment data with no company totals.
    # An undeclared reference carries no segment by construction, so those two
    # are safe to accept as the company. Any other undeclared reference is left
    # alone: missing a figure is recoverable, attributing a division's revenue
    # to the company is not.
    #
    # An undeclared OneD has no dates of its own, so its length is not taken on
    # trust. The document states the period as facts under OneD --
    # DateOfStartOfReportingPeriod and DateOfEndOfReportingPeriod -- and those
    # decide. Banks' documents omit the start date; for them the declared
    # "One..." segment contexts decide instead (the longest, if they differ):
    # in the 515 sampled documents carrying both, the two sources agreed every
    # time. A OneD whose length the document does not establish, or that is
    # longer than a quarter, is refused like any other long span. Measured on
    # 577 legacy documents (2018-2024): every one that dates OneD dates a
    # quarter, and the figures reconcile with the neighbouring quarters -- in
    # 165 of 168 testable September filings the stored June quarter plus OneD
    # equals the half-year figure the same document reports, to within 3%.
    declared = set(spans) | set(instants)
    referenced = {n.get("contextRef") for n in root.iter()} - {None}
    oned_period = None
    if "OneI" in referenced and "OneI" not in declared:
        inst.add("OneI")
    duration_source = "declared" if dur else None
    if "OneD" in referenced and "OneD" not in declared:
        stated: dict[str, str] = {}
        for node in root.iter():
            if node.get("contextRef") == "OneD":
                tag = node.tag.split("}")[-1]
                if tag in ("DateOfStartOfReportingPeriod", "DateOfEndOfReportingPeriod"):
                    stated.setdefault(tag, (node.text or "").strip()[:10])
        oned_days = None
        try:
            d = (date.fromisoformat(stated["DateOfEndOfReportingPeriod"])
                 - date.fromisoformat(stated["DateOfStartOfReportingPeriod"])).days
            oned_days = d if d >= 0 else None
        except (KeyError, ValueError):
            pass
        try:
            oned_period = (date.fromisoformat(stated["DateOfStartOfReportingPeriod"]),
                           date.fromisoformat(stated["DateOfEndOfReportingPeriod"]))
        except (KeyError, ValueError):
            pass
        if oned_days is None and one_dim_spans:
            oned_days = max((b - a).days for a, b in one_dim_spans)
        if oned_days is not None and oned_days <= QUARTER_MAX_DAYS:
            dur.add("OneD")
            if span_days is None:
                span_days, duration_source = oned_days, "OneD"
        elif oned_days is None:
            # The document does not date OneD at all. Refusing it, as this
            # rule first did, dropped real quarterly figures: in all 577 legacy
            # documents where OneD CAN be dated it is exactly the quarter, and
            # the old parser always took it. So an undated OneD is accepted as
            # the quarter, and recorded as such so it can be told apart.
            # quarter_span_days stays empty because no length was established.
            dur.add("OneD")
            if duration_source is None:
                duration_source = "OneD_undated"
        else:
            # Dated, and longer than a quarter: refused like any long span.
            rejected.add("OneD")
            rejected_days.append(oned_days)

    # Audit-axis contexts for the same period, kept separate so they can only
    # ever fill a gap. The quarter rule applies to them exactly as above.
    a_spans = {c: (p[1], p[2]) for c, p in audited.items() if p[0] == "span"}
    a_inst = {c: p for c, p in audited.items() if p[0] == "instant"}
    fb_dur, fb_days, fb_rejected, fb_refused_days = pick_duration(a_spans)
    if fb_rejected:
        rejected |= fb_rejected
        rejected_days.append(fb_refused_days)
    fb_inst: set[str] = set()
    if a_inst:
        latest = max(p[1] for p in a_inst.values())
        fb_inst |= {c for c, p in a_inst.items() if p[1] == latest}

    facts: dict = {}
    source: dict[str, str] = {}

    def collect(refs: set) -> None:
        # The first value in document order wins, as setdefault did.
        for node in root.iter():
            col = tagmap.get(node.tag.split("}")[-1])
            ref = node.get("contextRef")
            if not col or col in facts or ref not in refs or not node.text:
                continue
            try:
                facts[col] = float(re.sub(r"[,\s]", "", node.text))
            except ValueError:
                continue
            source[col] = ref

    # OneD is the reported quarter. Some legacy filings also declare FourD with
    # the SAME dates while it holds year-to-date values (240 of 910 sampled).
    # The quarter used to win only because OneD comes first in the document.
    # It now wins by rule: OneD is collected first, and FourD is not used at
    # all when OneD is present, since its figures are not the quarter.
    if "OneD" in dur:
        dur = dur - {"FourD"}
        collect({"OneD"} | inst)
    if dur or inst:
        collect(dur | inst)
    if fb_dur or fb_inst:
        # Second pass only: anything already found from an undimensioned
        # context stands, so this can add a missing figure and never replace one.
        collect(fb_dur | fb_inst)

    took = {ref for col, ref in source.items() if not col.startswith("_")}     # the helper lines are not figures
    if took & dur:
        facts["quarter_span_days"] = span_days
    elif took & fb_dur:
        facts["quarter_span_days"] = fb_days
        duration_source = "audit_fallback"
    else:
        duration_source = None
    if insurer:
        _insurer_facts(facts, general)
    eps_fix = _eps_lines(facts) if tags is None and not insurer else None
    if tags is None and not insurer and duration_source in ("declared", "OneD", "OneD_undated"):
        quarter = {spans[c] for c in dur if c in spans}
        if "OneD" in dur and "OneD" not in declared:
            # the undeclared OneD's own stated dates, else the declared "One..." spans of a quarter's length
            quarter |= {oned_period} if oned_period else {p for p in one_dim_spans if (p[1] - p[0]).days <= QUARTER_MAX_DAYS}
        duty = _excise(root, expense_ctx, quarter)
        if duty is not None:
            facts["excise_duty"] = duty

    if detail is not None:
        dropped = set()
        if rejected:
            for node in root.iter():
                col = tagmap.get(node.tag.split("}")[-1])
                if (col and not col.startswith("_") and col not in facts and node.get("contextRef") in rejected
                        and (node.text or "").strip()):
                    dropped.add(col)
        detail.update(duration_source=duration_source, eps_fix=eps_fix,
                      quarter_span_days=facts.get("quarter_span_days"),
                      rejected_span_days=max(rejected_days) if rejected_days else None,
                      dropped_columns=sorted(dropped))
    return facts


def _excise(root, expense_ctx: dict, quarter: set) -> float | None:
    """The quarter's excise duty: the "other expenses" lines described as excise duty alone
    (EXCISE_LINE), from the breakdown contexts dated exactly as the quarter the income statement was
    taken from, and no longer than a quarter. Matched on dates only: a year-end filing's "One..."
    breakdown can be the year's (United Spirits, Mar 2023: Rs 20,493 crore, the four quarters' duty
    together), so a context's name says nothing. None without such a line."""
    ok = {c for c, per in expense_ctx.items() if per in quarter and (per[1] - per[0]).days <= QUARTER_MAX_DAYS}
    # As for the company totals (OneD before FourD in parse_xbrl): a "Four..." breakdown dated as the
    # quarter can hold the year to date. United Spirits' Dec-2022 filing dates FourOperatingExpenses02D
    # Oct to Dec while it holds nine months' excise (Rs 13,915 crore, the quarter's being Rs 3,831 crore).
    # Where the quarter has a "One..." breakdown, only that counts.
    if any(c.startswith("One") for c in ok):
        ok = {c for c in ok if c.startswith("One")}
    if not ok:
        return None
    desc, vals = {}, {}
    for node in root.iter():
        ref = node.get("contextRef")
        if ref not in ok:
            continue
        tag = node.tag.split("}")[-1]
        txt = (node.text or "").strip()
        if tag == "DescriptionOfOtherExpenses":
            desc[ref] = " ".join(txt.replace("&amp;", "&").split())
        elif tag == "OtherExpenses" and txt:
            try:
                vals[ref] = float(re.sub(r"[,\s]", "", txt))
            except ValueError:
                continue
    hits = [vals[r] for r, d in desc.items() if r in vals and EXCISE_LINE.match(d)]
    return float(sum(hits)) if hits else None


def _derive(row: dict) -> dict:
    pbt_pre = row.get("pbt_before_exceptional")
    fin = row.get("finance_costs") or 0.0
    dep = row.get("depreciation") or 0.0
    other_inc = row.get("other_income") or 0.0
    # Operating EBITDA: other income is stripped because it is usually
    # treasury yield rather than the business earning anything.
    row["ebitda"] = (pbt_pre + fin + dep - other_inc) if pbt_pre is not None else None

    profit = row.get("profit_continuing")
    if profit is None:
        profit = row.get("profit_reported")
    exc = row.get("exceptional_items") or 0.0
    row["profit_normalised"] = (profit - exc) if profit is not None else None
    row["profit_reported"] = row.get("profit_reported") or profit

    eps = row.get("eps_basic")
    row["shares_implied"] = (profit / eps) if (eps and profit is not None and eps) else None

    dl, ds, eq = row.get("debt_long"), row.get("debt_short"), row.get("equity")
    if dl is not None or ds is not None:
        row["debt_total"] = (dl or 0.0) + (ds or 0.0)
    else:
        row["debt_total"] = None
    row["debt_to_equity"] = (row["debt_total"] / eq) if (row["debt_total"] is not None
                                                        and eq) else None
    row["has_balance_sheet"] = eq is not None and row.get("assets") is not None
    return row


def fetch(symbol: str | None = None, start: date | None = None,
          end: date | None = None, limit: int | None = None) -> pd.DataFrame:
    s = _session()
    index = listing(symbol=symbol, start=start, end=end, session=s)
    if index.empty:
        return pd.DataFrame(columns=COLUMNS)
    index = index.sort_values("broadcast_dt", ascending=False)
    if limit:
        index = index.head(limit)

    rows, failed = [], 0
    for meta in index.to_dict("records"):
        try:
            r = s.get(meta["xbrl_url"], timeout=60)
            r.raise_for_status()
            facts = parse_xbrl(r.content)
        except Exception:
            failed += 1
            continue
        if not facts:
            failed += 1
            continue
        rows.append(_derive({**meta, **facts}))

    if rows:
        df = pd.DataFrame(rows).reindex(columns=COLUMNS)
        log.info("financials: %d parsed (%d with balance sheet), %d unusable",
                 len(df), int(df["has_balance_sheet"].fillna(False).sum()), failed)
        return df
    log.warning("financials: nothing parsed of %d filings", len(index))
    return pd.DataFrame(columns=COLUMNS)


def ensure_schema(con) -> None:
    con.execute(SCHEMA)
    # Migration: quarter_span_days arrived on 2026-09-24. A database built
    # before then has a 41-column table, and every positional insert into it
    # would fail, so the column is added in place. It goes last, which is
    # where COLUMNS puts it.
    con.execute("ALTER TABLE financials ADD COLUMN IF NOT EXISTS quarter_span_days INTEGER")
    con.execute("ALTER TABLE financials ADD COLUMN IF NOT EXISTS excise_duty DOUBLE")    # 21 Oct 2026, also last


_COLS_SQL = ", ".join(COLUMNS)


def upsert(con, df: pd.DataFrame) -> int:
    if df.empty:
        return 0
    ensure_schema(con)
    con.register("incoming_fin", df)
    before = con.execute("SELECT count(*) FROM financials").fetchone()[0]
    con.execute(f"INSERT OR IGNORE INTO financials ({_COLS_SQL}) "
                f"SELECT {_COLS_SQL} FROM incoming_fin")
    after = con.execute("SELECT count(*) FROM financials").fetchone()[0]
    con.unregister("incoming_fin")
    return after - before


def write_parquet(df: pd.DataFrame, out_dir: Path = PARQUET_DIR) -> list[Path]:
    """Append filings to one parquet per quarter, keeping every revision.

    De-duplicated on the DOCUMENT (`xbrl_url`), like the table's primary key.
    It used to de-duplicate on (symbol, period_end, consolidated) keeping the
    last, which silently threw away every earlier version of a revised filing
    each time it wrote. A backtest asking what was known in November would then
    see January's correction. It had not fired only because the updater never
    fetched revisions; the 2026-09-23 backfill added about 2,200 of them.

    `period_end` is normalised to datetime64 on both sides. The backfill wrote
    timestamps and this writer wrote dates, and pyarrow refuses to mix them.
    """
    if df.empty:
        return []
    df = df.copy()
    df["period_end"] = pd.to_datetime(df["period_end"])
    written = []
    for q, chunk in df.groupby(df["period_end"].map(
            lambda d: f"{d:%Y-%m}" if pd.notna(d) else "unknown")):
        p = out_dir / f"{q}.parquet"
        p.parent.mkdir(parents=True, exist_ok=True)
        if p.exists():
            old = pd.read_parquet(p)
            old["period_end"] = pd.to_datetime(old["period_end"])
            chunk = pd.concat([old, chunk], ignore_index=True)
        chunk = chunk.drop_duplicates(subset=["xbrl_url"], keep="first")
        chunk.to_parquet(p, index=False, compression="zstd")
        written.append(p)
    return written


# Bookkeeping that lives alongside the statements and is not a statement:
# the filing index, and the ledger of documents NSE confirmed it does not hold.
# A bare *.parquet glob swept both into the table and the insert failed with
# "41 columns but 45 values supplied" -- an error about column counts that was
# really about two files having no business being read at all.
NON_STATEMENT = ("legacy_index", "legacy_missing")


def statement_files(out_dir: Path = PARQUET_DIR) -> list[Path]:
    """Parquet files that actually hold financial statement rows."""
    return sorted(p for p in out_dir.glob("*.parquet")
                  if p.stem not in NON_STATEMENT)


def rebuild_from_parquet(con, out_dir: Path = PARQUET_DIR) -> int:
    ensure_schema(con)
    files = statement_files(out_dir) if out_dir.exists() else []
    if not files:
        return 0
    listed = ", ".join(f"'{p.as_posix()}'" for p in files)
    # One row per document. The same XBRL can appear in two quarter files when
    # a filing is re-broadcast across a boundary, so the insert is deduplicated
    # on the document itself rather than trusting the files not to overlap.
    # 813 documents appear twice with the same figures but different period
    # ends (almost always one year or one quarter apart, e.g. a Mar-2018 filing
    # broadcast in May 2018 also stored as 2017-03-31, one second later). The
    # copy with the LATEST period_end is the document's own period; the other
    # is a mislabel. Ordering on broadcast_dt alone picked the mislabel in 685
    # cases and was arbitrary in 150 exact ties (strategy v1 Clarification 22).
    # Delete and insert in one transaction, with columns named rather than
    # positional. Before 2026-09-24 a failed insert (a column-count mismatch
    # after a schema change) left the table deleted and empty, and rebuild_db
    # only logged a warning.
    # A column no file holds yet (one just added to COLUMNS, before any file was written with it)
    # is selected as empty rather than failing the whole rebuild.
    held = {r[0] for r in con.execute(
        f"DESCRIBE SELECT * FROM read_parquet([{listed}], union_by_name=true)").fetchall()}
    select = ", ".join(c if c in held else f"NULL AS {c}" for c in COLUMNS)
    con.execute("BEGIN TRANSACTION")
    try:
        con.execute("DELETE FROM financials")
        con.execute(f"""INSERT INTO financials ({_COLS_SQL})
            SELECT {select} FROM (
                SELECT *, row_number() OVER (PARTITION BY xbrl_url
                                             ORDER BY period_end DESC, broadcast_dt DESC) AS rn
                FROM read_parquet([{listed}], union_by_name=true)
                WHERE xbrl_url IS NOT NULL) WHERE rn = 1""")
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    return con.execute("SELECT count(*) FROM financials").fetchone()[0]


def known_at(con, asof: date, consolidated: bool = True,
             require_balance_sheet: bool = False) -> pd.DataFrame:
    """Latest results per company that had actually been PUBLISHED by asof.

    Filtering on broadcast_dt rather than period end is the whole point. Set
    require_balance_sheet when a screen needs leverage, since only March and
    September filings carry it.
    """
    ensure_schema(con)
    sql = ["SELECT * FROM (SELECT *, row_number() OVER ("
           "PARTITION BY symbol ORDER BY period_end DESC, broadcast_dt DESC) AS rn",
           "FROM financials WHERE CAST(broadcast_dt AS DATE) <= ?"]
    params: list = [asof]
    sql.append("AND consolidated = ?")
    params.append(consolidated)
    if require_balance_sheet:
        sql.append("AND has_balance_sheet")
    sql.append(") WHERE rn = 1")
    return con.execute(" ".join(sql), params).df()
