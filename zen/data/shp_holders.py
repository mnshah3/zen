"""Who holds a company by name: each holder line of each shareholding filing.

WHY A SEPARATE TABLE

`shareholding_detail` keeps the categories of each filing (promoter, foreign and domestic
institutions, mutual funds and the rest) and skips, on purpose, the lines that name a holder.
Those lines are in the same document: the promoter group member by member, and every public
holder of 1% or more (SEBI's circular of 30 Jun 2022 asks for their names). This table keeps
them, keyed by the filing's `record_id` and the line, so nothing that reads the other two
tables changes. No strategy reads it.

HOW A DOCUMENT HOLDS THEM (seven filings read on 2 Dec 2026, four taxonomies, 2018 to 2026)

Each holder line has its own context on an axis of its own, `DetailsOfSharesHeldBy<Kind>Axis`
(the promoter individuals' is spelt `DetailsSharesHeldByIndividualsOrHUFAxis`), and its facts
are split over two contexts: the text (name, category) on one and the numbers on the other.
The current format names them `D_<Member>_Context15` and `<Member>_Context15`; the older ones
`...001D` and `...001I`. The line is the context id without the `D_` or the trailing D or I.

Promoter or public. The current format tags `TypeOfPromoterShareholding` on every promoter
group line and on no public one (Titan, Nazara and Reliance, Sep 2026: masked, but present).
The older formats have no such tag, and there the axis decides: the promoter table's own axes
are the individuals and HUFs, the central and state governments, "any other" Indian and "any
other" foreign holders (PROMOTER_AXES). Each filing's promoter lines are added up and set
against the promoter total the same document states (`promoter_agrees`), so a filing read
wrongly shows as such.

Category lines. Some lines carry a category instead of a name ("Bodies Corporate",
"Clearing Members"): the current format says so ("Category" against "More than 1 percentage
of shareholding"); in the older ones the name is the category's own. `is_category` marks them;
they are kept, never taken for a holder.

Significant beneficial owners (Regulation 31 and the SBO rules) are a table of their own:
the owner, the registered holder it holds through, and its share as filed (`table` "sbo").

Units. Percentages are fractions from 2023 (0.2788) and percents before (27.88); the document's
own total decides, as in shareholding_detail. Stored in percent.

PAN is masked on every line (******), so nothing here can tie one person across companies by
PAN. `name_norm` is a fixed spelling for matching (upper case, punctuation and honorifics
dropped, PVT and LTD spelt out); matching one holder across filings is left to the readers,
by fixed rules, never inferred here.
"""

from __future__ import annotations

import os
import re
import unicodedata
from pathlib import Path
from xml.etree import ElementTree as ET

import pandas as pd

OUT_DIR = Path("data/shp_holders")
CATEGORY_AXIS = "CategoryOfShareholdersAxis"
WHOLE = "shareholdingpatternmember"
PROMOTER_MEMBER = "shareholdingofpromoterandpromotergroupmember"
_HOLDER_AXIS = re.compile(r"^Details(?:Of)?SharesHeldBy(\w+?)Axis$")
SBO_AXIS = "SignificantBeneficialOwnersAxis"
UNCLAIMED = "SharesWhichRemainUnclaimed"
PROMOTER_TAG = "TypeOfPromoterShareholding"
# the promoter table's axes in the formats without PROMOTER_TAG (SEBI's Table II: Indian individuals
# and HUFs, central or state governments, any other Indian; foreign "any other")
PROMOTER_AXES = {"IndividualsOrHUF", "CentralGovernmentOrStateGovernments", "OthersIndianShareholders",
                 "OtherForeignShareholders", "FinancialInstitutionsOrBanks"}
CATEGORY_FLAG = "WhetherACategoryOrMoreThan1PercentageOfShareholding"
CATEGORY_TAGS = ("CategoryOfOtherIndianShareholders", "CategoryOfOtherForeignShareholders", "CategoryOfOtherInstitutions",
                 "CategoryOfOtherNonInstitutions", "CategoryOfOtherShareholders")
ENCUMBERED_TAGS = ("NumberOfSharesEncumbered", "PledgedOrEncumberedNumberOfShares")
LOCKED_TAGS = ("NumberOfSharesInLockedIn", "NumberOfTheLockedInShares")
SBO_SHARE_TAG = "DetailsOfHoldingExerciseOfRightOfTheSBOInTheReportingCompanyWhetherByVirtueOfShares"
AGREE_WITHIN = 0.05                 # percentage points between the promoter lines' sum and the document's total

COLUMNS = ["record_id", "symbol", "period_end", "broadcast_dt", "line", "table", "axis", "category_raw", "is_category",
           "name_raw", "name_norm", "via", "shares", "pct", "n_holders", "pledged_shares", "encumbered_shares",
           "locked_in_shares", "promoter_agrees"]

_HONORIFIC = re.compile(r"^(?:MR|MRS|MS|MISS|DR|SHRI|SMT|KUM|LATE|MESSRS)\.?\s+")


def _local(tag: str) -> str:
    return tag.split("}")[-1]


def _number(text) -> float | None:
    try:
        return float(re.sub(r"[,\s]", "", text or ""))
    except ValueError:
        return None


def norm_name(name: str | None) -> str:
    """A fixed spelling of a holder's name for matching: NFKC, upper case, & as AND, punctuation
    dropped, honorifics dropped, PVT and LTD spelt out, single spaces."""
    s = unicodedata.normalize("NFKC", str(name or "")).upper().replace("&", " AND ")
    s = re.sub(r"^\s*M\s*/\s*S\b\.?", " ", s)                 # M/S, before the slash becomes a space
    s = re.sub(r"[.,'\"()\[\]/\\:;-]", " ", s)
    s = " ".join(s.split())
    while True:
        t = _HONORIFIC.sub("", s)
        if t == s:
            break
        s = t
    s = re.sub(r"\bPVT\b", "PRIVATE", s)
    s = re.sub(r"\bLTD\b", "LIMITED", s)
    return " ".join(s.split())


def _key(ctx_id: str) -> str:
    return re.sub(r"(\d)[DI]$", r"\1", re.sub(r"^D_", "", ctx_id))


def parse(content: bytes) -> list[dict]:
    """The holder lines of one shareholding document: [{line, table, axis, category_raw, is_category,
    name_raw, name_norm, via, shares, pct, n_holders, pledged_shares, encumbered_shares, locked_in_shares,
    promoter_agrees}]. Empty where the document cannot be read or names no holder."""
    try:
        root = ET.fromstring(content)
    except ET.ParseError:
        return []
    axis_of: dict[str, str] = {}                    # holder context -> its axis' kind
    totals: dict[str, str] = {}                     # category context -> whole | promoter
    for ctx in root.iter():
        if _local(ctx.tag) != "context" or not ctx.get("id"):
            continue
        dims = [(( n.get("dimension") or "").split(":")[-1], (n.text or "").strip().split(":")[-1])
                for n in ctx.iter() if _local(n.tag) in ("explicitMember", "typedMember")]
        if len(dims) == 1 and dims[0][0] == CATEGORY_AXIS:
            member = dims[0][1].lower()
            if member in (WHOLE, PROMOTER_MEMBER):
                totals[ctx.get("id")] = "whole" if member == WHOLE else "promoter"
            continue
        for d, _ in dims:
            if d == SBO_AXIS:
                axis_of[ctx.get("id")] = "SignificantBeneficialOwners"
            else:
                m = _HOLDER_AXIS.match(d)
                if m and UNCLAIMED not in d:
                    axis_of[ctx.get("id")] = m.group(1)
    if not axis_of:
        return []
    facts: dict[str, dict[str, str]] = {}
    whole: dict[str, float] = {}
    promoter_total: dict[str, float] = {}
    for node in root:
        ref = node.get("contextRef")
        if not ref:
            continue
        tag = _local(node.tag)
        if ref in totals and tag in ("NumberOfShares", "ShareholdingAsAPercentageOfTotalNumberOfShares"):
            v = _number(node.text)
            if v is not None:
                (whole if totals[ref] == "whole" else promoter_total).setdefault(tag, v)
            continue
        axis = axis_of.get(ref)
        if axis is None:
            continue
        rec = facts.setdefault(_key(ref), {"_axis": axis})
        rec.setdefault(tag, (node.text or "").strip())
    whole_pct = whole.get("ShareholdingAsAPercentageOfTotalNumberOfShares")
    if whole_pct and whole_pct > 0:
        scale = 100.0 / whole_pct
    else:
        pcts = [_number(r.get("ShareholdingAsAPercentageOfTotalNumberOfShares")) for r in facts.values()]
        pcts = [p for p in pcts if p is not None]
        scale = 100.0 if pcts and max(pcts) <= 1.0 else 1.0
    current = any(PROMOTER_TAG in r for r in facts.values())
    rows = []
    for line, r in facts.items():
        axis = r["_axis"]
        if axis == "SignificantBeneficialOwners":
            name = r.get("NameOfSignificantBeneficialOwners")
            share = _number(r.get(SBO_SHARE_TAG))
            rows.append({"line": line, "table": "sbo", "axis": axis, "category_raw": None, "is_category": False,
                         "name_raw": name, "name_norm": norm_name(name), "via": r.get("NameOfRegisteredOwner"),
                         "shares": None, "pct": round(share * scale, 4) if share is not None else None,
                         "n_holders": None, "pledged_shares": None, "encumbered_shares": None, "locked_in_shares": None})
            continue
        name = r.get("NameOfTheShareholder")
        category = next((r[t] for t in CATEGORY_TAGS if r.get(t)), None)
        flag = (r.get(CATEGORY_FLAG) or "").strip().lower()
        if flag:
            is_cat = flag.startswith("category")
        else:
            is_cat = bool(category) and norm_name(category) == norm_name(name)
        promoter = (PROMOTER_TAG in r) if current else (axis in PROMOTER_AXES)
        pct = _number(r.get("ShareholdingAsAPercentageOfTotalNumberOfShares"))
        pledged = _number(r.get("NumberOfSharesEncumberedUnderPledged"))
        encumbered = next((_number(r[t]) for t in ENCUMBERED_TAGS if r.get(t)), None)
        locked = next((_number(r[t]) for t in LOCKED_TAGS if r.get(t)), None)
        rows.append({"line": line, "table": "promoter" if promoter else "public", "axis": axis, "category_raw": category,
                     "is_category": is_cat, "name_raw": name, "name_norm": norm_name(name), "via": None,
                     "shares": _number(r.get("NumberOfShares")), "pct": round(pct * scale, 4) if pct is not None else None,
                     "n_holders": _number(r.get("NumberOfShareholders")), "pledged_shares": pledged,
                     "encumbered_shares": encumbered, "locked_in_shares": locked})
    agrees = _promoter_agrees(rows, promoter_total.get("ShareholdingAsAPercentageOfTotalNumberOfShares"), scale)
    for row in rows:
        row["promoter_agrees"] = agrees
    return sorted(rows, key=lambda x: (x["table"], x["axis"], x["line"]))


def _promoter_agrees(rows: list[dict], total_pct, scale: float) -> bool | None:
    """Do the promoter lines add up to the promoter group's total in the same document? None where
    there is nothing to compare: no promoter total, or no promoter line (a company with no promoter)."""
    lines = [r["pct"] for r in rows if r["table"] == "promoter" and not r["is_category"] and r["pct"] is not None]
    if total_pct is None or not lines:
        return None
    return abs(sum(lines) - total_pct * scale) <= AGREE_WITHIN


def stored_ids(out_dir: Path = OUT_DIR) -> set[str]:
    """The filings whose holder lines are already kept (a filing that names none keeps one row with
    no line, so it is not read again)."""
    files = sorted(Path(out_dir).glob("*.parquet")) if Path(out_dir).exists() else []
    return set(pd.concat([pd.read_parquet(f, columns=["record_id"])["record_id"].astype(str) for f in files])) if files else set()


def rows_for(meta: dict, content: bytes) -> list[dict]:
    """The rows to keep for one filing (meta: a row of shareholding_detail.documents()). A filing that
    names no holder keeps one empty row, so stored_ids counts it as read."""
    base = {"record_id": str(meta["record_id"]), "symbol": meta["symbol"], "period_end": meta["period_end"],
            "broadcast_dt": meta["broadcast_dt"]}
    lines = parse(content)
    return [{**base, **r} for r in lines] if lines else [{**base, **{c: None for c in COLUMNS if c not in base}}]


def write(rows: list[dict] | pd.DataFrame, out_dir: Path = OUT_DIR) -> list[Path]:
    """Yearly parquet files by period end; a filing read again replaces its rows (whole or not at all)."""
    df = rows if isinstance(rows, pd.DataFrame) else pd.DataFrame(rows, columns=COLUMNS)
    if df.empty:
        return []
    df = df.reindex(columns=COLUMNS).copy()
    df["period_end"] = pd.to_datetime(df["period_end"])
    df["broadcast_dt"] = pd.to_datetime(df["broadcast_dt"])
    written = []
    for year, chunk in df.groupby(df["period_end"].dt.year):
        p = Path(out_dir) / f"{int(year)}.parquet"
        p.parent.mkdir(parents=True, exist_ok=True)
        if p.exists():
            old = pd.read_parquet(p)
            old = old[~old["record_id"].astype(str).isin(set(chunk["record_id"].astype(str)))]
            chunk = pd.concat([old, chunk], ignore_index=True)
        chunk = chunk.reindex(columns=COLUMNS)
        for c in ("is_category", "promoter_agrees"):
            chunk[c] = chunk[c].astype("boolean")
        for c in ("shares", "pct", "n_holders", "pledged_shares", "encumbered_shares", "locked_in_shares"):
            chunk[c] = pd.to_numeric(chunk[c], errors="coerce").astype("float64")
        for c in ("record_id", "symbol", "line", "table", "axis", "category_raw", "name_raw", "name_norm", "via"):
            chunk[c] = chunk[c].astype("string")
        chunk = chunk.sort_values(["symbol", "period_end", "record_id", "table", "line"], na_position="last")
        tmp = p.with_name(p.name + ".tmp")
        chunk.to_parquet(tmp, index=False, compression="zstd")
        os.replace(tmp, p)
        written.append(p)
    return written


SCHEMA = ("record_id VARCHAR, symbol VARCHAR, period_end TIMESTAMP, broadcast_dt TIMESTAMP, line VARCHAR, \"table\" VARCHAR, "
          "axis VARCHAR, category_raw VARCHAR, is_category BOOLEAN, name_raw VARCHAR, name_norm VARCHAR, via VARCHAR, "
          "shares DOUBLE, pct DOUBLE, n_holders DOUBLE, pledged_shares DOUBLE, encumbered_shares DOUBLE, "
          "locked_in_shares DOUBLE, promoter_agrees BOOLEAN")


def rebuild(con, out_dir: Path = OUT_DIR) -> int:
    """The archive's shp_holders table from the yearly files (the empty row a filing with no named holder keeps is left
    out). Optional research data: no strategy reads it."""
    con.execute("DROP TABLE IF EXISTS shp_holders")
    con.execute(f"CREATE TABLE shp_holders ({SCHEMA})")
    if not Path(out_dir).exists() or not any(Path(out_dir).glob("*.parquet")):
        return 0
    cols = ", ".join(f'"{c}"' for c in COLUMNS)
    con.execute(f"INSERT INTO shp_holders ({cols}) SELECT {cols} FROM read_parquet('{Path(out_dir).as_posix()}/*.parquet', "
                "union_by_name=true) WHERE line IS NOT NULL")
    return con.execute("SELECT count(*) FROM shp_holders").fetchone()[0]
