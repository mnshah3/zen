"""India's economy, and the world's, in official figures kept point in time (the owner, 23 Dec 2026: "macro economics
more data on that. all that cpi etc etc"). It adds to zen.data.official_industry (IIP, CPI headline and food, WPI
headline and food, GDP growth, the core industries) and zen.data.macro (the repo rate, RBI's decisions, the rupee,
G-sec indices) and repeats none of them. Research data: no strategy reads it.

SOURCES KEPT, AS CHECKED ON 23 DEC 2026 (free, no login, no key, an ordinary HTTP client)
  cpi24     MoSPI's CPI, base 2024 (api.mospi.gov.in cpi/getCPIData), All India, rural and urban combined, from Jan 2025:
            the general index, the 12 divisions and the 43 groups (COICOP 2018), the index and MoSPI's own inflation.
            The Consumer Food Price Index of this base is the group Food, code 01.1 (MoSPI's API notes).
  cpi12     MoSPI's CPI, base 2012 (cpi/getCPIIndex), All India combined, Jan 2013 to Dec 2025: the general index, the
            six groups, their sub-groups and the Consumer Food Price Index (group "Consumer Food Price").
  cpi weights  base 2024: MoSPI's Annexure 5.3 workbook of the Expert Group Report on the CPI (Jan 2026,
            mospi.gov.in/uploads/documents/documents/1770882060101-Annex_5pt3.xlsx): All India division and group weights,
            rural, urban and combined. Base 2012: the combined weights of the six groups as MoSPI prints them in every
            base-2012 CPI press release (CPI_WEIGHTS_2012 below, with that source).
  core CPI  NOT AN OFFICIAL FIGURE: computed by zen from MoSPI's indices and weights. The general index of a fixed-weight
            base is the weighted mean of its parts, so the index without food and fuel is
            (W x general - w_food x food - w_fuel x fuel) / (W - w_food - w_fuel), in each base on its own:
              base 2012: without "Food and beverages" (45.86) and "Fuel and light" (6.84);
              base 2024: without division 01 "Food and beverages" and group 04.5 "Electricity, gas and other fuels".
            Inflation is the computed index against the same month a year before IN THE SAME BASE. No index is carried
            across bases, so no linking factor is used: base 2012 gives the months to Dec 2025, base 2024 from Jan 2026.
            The check that the weights are right: the same formula over all parts gives back MoSPI's general index
            (tests and the ledger).
  isp       MoSPI's Index of Services Production (trial), base 2024-25 (isp/getISPRecords): the overall index and its
            sub-sectors, index and MoSPI's growth, monthly.
  nas       MoSPI's quarterly national accounts (nas/getNASData), bases 2011-12 and 2022-23: GVA at basic prices by the
            eight broad industries and in total, real and nominal, Rs crore, with MoSPI's growth over the same quarter a
            year before; GDP, private and government consumption, fixed investment, exports and imports, Rs crore.
            (GDP growth itself is official_industry's gdp_real and gdp_nominal.)
  wpi       MoSPI's WPI (wpi/getWpiRecords), bases 2011-12 and 2022-23: the index of each major group (primary articles,
            fuel and power, manufactured products), group and sub-group. Index values only: MoSPI asks that the index
            not be presented as inflation; a twelve-month change is made in the research layer and called the change in
            the index. (All commodities and the food index are official_industry's wpi_all and wpi_food.)
  plfs      MoSPI's Periodic Labour Force Survey (plfs/getData): the monthly bulletin from Apr 2025 (current weekly
            status, All India): the unemployment rate, labour force participation and worker population ratios, ages 15
            and above, persons, rural and urban; the unemployment rate for urban, rural and ages 15-29; the quarterly
            bulletin's unemployment rate from Apr-Jun 2025. The API holds no earlier quarters (checked 23 Dec 2026).
  rbi       RBI's Weekly Statistical Supplement, the weekly press release "Reserve Bank of India - Bulletin Weekly
            Statistical Supplement - Extract" (rbi.org.in BS_PressReleaseDisplay.aspx?prid=...), read as HTML: foreign
            exchange reserves (total, foreign currency assets, gold, SDRs, reserve position in the IMF; US$ million) as
            on each Friday; scheduled commercial banks' aggregate deposits, bank credit and non-food credit (Rs crore)
            with RBI's year-on-year growth, fortnightly; broad money M3 (Rs crore) with RBI's year-on-year change.
            RBI's copyright policy: "may be reproduced accurately and without modification, subject to appropriate
            acknowledgement of the RBI as the source" (rbi.org.in/Scripts/Disclaimer.aspx). Figures are kept as printed
            (Rs billion before 2017 times 100 is Rs crore), with one exception said in its status: where a printed
            deposits total does not add up to its own demand and time parts (16 Aug 2019), the sum of the parts.
            RBI's MPC meeting schedule for the year, from its own press release (MPC_SCHEDULE below).
  bis_eer   BIS effective exchange rates (stats.bis.org, WS_EER), India, broad basket, monthly: real (REER) and nominal
            (NEER), 2020 = 100. BIS: its statistics may be reproduced with the source cited.
  oecd_cli  OECD composite leading indicator (sdmx.oecd.org, DSD_STES@DF_CLI), amplitude adjusted, monthly: India, the
            G20, the United States and China. OECD data are CC BY 4.0. Each month's value is revised as data arrive;
            every value seen is kept as a revision.
  imf_weo   IMF World Economic Outlook (api.imf.org SDMX, IMF.RES/WEO): real GDP growth, consumer price inflation (annual
            average) and the current account in % of GDP, for India and the world. India's years are fiscal years
            (2026 is FY2026/27, the IMF's LATEST_ACTUAL_ANNUAL_DATA note). Each edition is a revision dated by its
            PUBLICATION_DATE; the API serves only the current edition, so editions are kept from the first run on.
            IMF data: free to use with the IMF cited.
  us        The Federal Reserve's H.15 (Data Download Program, CSV): the effective federal funds rate and Treasury yields
            at 3 months, 2 and 10 years, daily. The US CPI for all urban consumers, not seasonally adjusted, all items
            and less food and energy, from the BLS public API v1 (api.bls.gov, no key; FRED's public CSV of the same
            series, CPIAUCNS and CPILFENS, when BLS refuses). US government works, public domain.

NOT USED, AND WHY (23 Dec 2026)
  FBIL and CCIL (captcha-gated; scraping forbidden), see zen.data.macro. RBI DBIE: portal only. rbidocs.rbi.org.in serves a
  script challenge to an ordinary client (bot defence), so nothing is read from it. The IMF DataMapper API refuses an
  ordinary client (403); the SDMX API above serves the same WEO. DBnomics copies lag their sources (OECD MEI India CPI to
  Dec 2023, BIS REER to May 2025), so the sources are read directly. cpi.mospi.gov.in did not answer (connection refused).

RELEASE DATES (the day a value became public)
  CPI by MoSPI's calendar (official_industry.calendar_release: the 12th, 4 pm, or the next working day); WPI the 14th at
  noon; GDP and GVA the last working day of the second month after the quarter; PLFS monthly the 15th of the next month,
  6 pm, or the next working day (the first bulletin, Apr 2025, came out on 15 May 2025). The WSS by its press release's
  date. The WEO by its PUBLICATION_DATE. H.15 the next US weekday after the day. ISP, the PLFS quarterly bulletin, BIS,
  OECD and BLS have no rule here: their first stored months carry no release date (shown as undated), and later months
  the day zen first saw them.

STORE
  data/economy/<dataset>.parquet, the columns of official_industry (series, base, period, value, yoy, unit, status,
  release_date, release_basis, seen_at, revision, source_url), one row per (series, base, period, revision). Revision 0
  is the first value zen stored; a later different value is the next revision, dated the day zen saw it. Nothing stored
  is rewritten. `status` carries MoSPI's provisional/final mark, the WEO edition, or "computed" for core CPI.
"""

from __future__ import annotations

import io
import logging
import html
import re
import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd

from zen.data import official_industry as oi

log = logging.getLogger(__name__)

DIR = Path("data/economy")
COLUMNS = oi.COLUMNS
MOSPI = oi.MOSPI
TIMEOUT = 90
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) zen research data"}
BROWSER = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                         "Chrome/130.0 Safari/537.36"}
PAUSE = 0.8                       # seconds between requests to one host
COMPUTED = "computed from MoSPI's indices and weights"

DATASETS = ["cpi24", "cpi12", "core", "isp", "nas", "wpi", "plfs", "rbi", "bis_eer", "oecd_cli", "imf_weo", "us"]


def _f(x):
    return oi._f(x)


def _frame(rows: list[dict]) -> pd.DataFrame:
    return oi._frame(rows)


def get_json(session, path: str, params: dict, tries: int = 4, pause: float = PAUSE) -> dict:
    """One MoSPI API page. A refusal for too many requests (429) waits and asks again."""
    for i in range(tries):
        r = session.get(MOSPI + path, params={**params, "Format": "JSON"}, timeout=TIMEOUT, headers=HEADERS)
        if r.status_code == 429 and i < tries - 1:
            time.sleep(10 * (i + 1))
            continue
        r.raise_for_status()
        time.sleep(pause)
        return r.json()
    raise RuntimeError(f"MoSPI {path}: refused")


def mospi_pages(session, path: str, limit: int = 200, stop=None, **params) -> list[dict]:
    """Every row of one query, page by page; `stop(rows of a page)` ends early when it returns True."""
    out, page = [], 1
    while True:
        j = get_json(session, path, {**params, "limit": limit, "page": page})
        if "data" not in j:
            raise ValueError(f"MoSPI {path}: {str(j)[:200]}")
        rows = j["data"] or []
        out += rows
        total = int((j.get("meta_data") or {}).get("totalPages") or 1)
        if page >= total or not rows or (stop and stop(rows)):
            return out
        page += 1


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(s).lower()).strip("_")[:48]


# ---------------------------------------------------------------- CPI, base 2024: divisions and groups

CPI24_PATH = "cpi/getCPIData"


def cpi24_points(rows: list[dict], url: str) -> pd.DataFrame:
    """All India, combined: the general index (series cpi24_00), each division (cpi24_<code>, e.g. cpi24_01) and each
    group (cpi24_01_1); classes, sub-classes and items are not kept. The CFPI of this base is cpi24_01_1."""
    out = []
    for r in rows:
        if str(r.get("sector")) != "Combined" or str(r.get("state", "All India")) != "All India":
            continue
        if r.get("class") or r.get("sub_class") or r.get("item"):
            continue
        div, grp, code = r.get("division"), r.get("group"), r.get("code")
        if div == "CPI (General)":
            key, label = "cpi24_00", "CPI (General)"
        elif code and not grp:
            key, label = f"cpi24_{code}", div
        elif code and grp:
            key, label = "cpi24_" + str(code).replace(".", "_"), grp
        else:
            continue
        out.append({"series": key, "base": "2024", "period": oi._month_start(r["year"], r["month"]),
                    "value": _f(r.get("index")), "yoy": _f(r.get("inflation")), "unit": "index",
                    "status": label, "source_url": url})
    return _frame(out)


def fetch_cpi24(session, months: list[pd.Timestamp]) -> pd.DataFrame:
    """Each month on its own (the endpoint ignores the sector filter). MoSPI lists the general index, the divisions and
    the groups before any class, so the pages stop at the first page that reaches the classes; a month must give the
    general index, 12 divisions and 43 groups, or it is an error."""
    parts = []
    for m in months:
        rows = mospi_pages(session, CPI24_PATH, limit=100, stop=lambda rs: any(x.get("class") for x in rs),
                           base_year="2024", series="Current", year=str(m.year), month_code=str(m.month), state_code="1")
        if not rows:
            continue                                     # not published yet
        p = cpi24_points(rows, f"{MOSPI}{CPI24_PATH}?base_year=2024&year={m.year}&month_code={m.month}&state_code=1")
        n_div = p["series"].str.fullmatch(r"cpi24_\d\d").sum()
        n_grp = p["series"].str.fullmatch(r"cpi24_\d\d_\d").sum()
        if n_div != 13 or n_grp != 43:
            raise ValueError(f"CPI 2024 {m:%b %Y}: {n_div - 1} divisions and {n_grp} groups, not 12 and 43")
        parts.append(p)
    return pd.concat(parts, ignore_index=True) if parts else _frame([])


# ---------------------------------------------------------------- CPI, base 2012: groups and sub-groups

CPI12_PATH = "cpi/getCPIIndex"
CPI12_GROUPS = {"General": "general", "Food and Beverages": "food_bev", "Pan, Tobacco and Intoxicants": "pan",
                "Clothing and Footwear": "clothing", "Housing": "housing", "Fuel and Light": "fuel",
                "Miscellaneous": "misc", "Consumer Food Price": "cfpi"}
# MoSPI's combined weights of base 2012 (Annex of every base-2012 CPI press release, e.g.
# mospi.gov.in/sites/default/files/press_release/CPI_PR_12dec24.pdf); the CFPI is a sub-index, not a seventh part.
CPI_WEIGHTS_2012 = {"food_bev": 45.86, "pan": 2.38, "clothing": 6.53, "housing": 10.07, "fuel": 6.84, "misc": 28.32}
CPI_WEIGHTS_2012_SOURCE = "MoSPI, CPI press release (base 2012), weights for All India combined"


def cpi12_points(rows: list[dict], url: str) -> pd.DataFrame:
    """All India combined: each group's overall index (cpi12_<group>) and each sub-group (cpi12_<group>__<sub>)."""
    out = []
    for r in rows:
        if str(r.get("sector")) != "Combined" or str(r.get("state")) != "All India":
            continue
        g, sub = r.get("group"), str(r.get("subgroup") or "")
        if g not in CPI12_GROUPS:
            continue
        key = f"cpi12_{CPI12_GROUPS[g]}" if sub.endswith("-Overall") else f"cpi12_{CPI12_GROUPS[g]}__{_slug(sub)}"
        out.append({"series": key, "base": "2012", "period": oi._month_start(r["year"], r["month"]),
                    "value": _f(r.get("index")), "yoy": _f(r.get("inflation")), "unit": "index",
                    "status": (sub if not sub.endswith("-Overall") else g) + (f" [{r.get('status')}]" if r.get("status") else ""),
                    "source_url": url})
    return _frame(out)


def fetch_cpi12(session, years: list[int] | None = None) -> pd.DataFrame:
    params = {"base_year": "2012", "series": "Current", "state_code": "99", "sector_code": "3"}
    if years:
        params["year"] = ",".join(map(str, years))
    return cpi12_points(mospi_pages(session, CPI12_PATH, **params), f"{MOSPI}{CPI12_PATH}?base_year=2012&state_code=99&sector_code=3")


# ---------------------------------------------------------------- CPI weights and core CPI (computed)

CPI24_WEIGHTS_URL = "https://www.mospi.gov.in/uploads/documents/documents/1770882060101-Annex_5pt3.xlsx"
CORE_OUT_2024 = ("cpi24_01", "cpi24_04_5")            # food and beverages; electricity, gas and other fuels
CORE_OUT_2012 = ("cpi12_food_bev", "cpi12_fuel")


def cpi24_weights(data: bytes) -> pd.DataFrame:
    """All India division (sheet 5.3a) and group (5.3b) weights: rural, urban and combined, each a share of 100."""
    sheets = oi.xlsx_sheets(data)
    out = []
    for name, level in (("5.3a", "division"), ("5.3b", "group")):
        rows = sheets.get(name) or []
        head = next((i for i, r in enumerate(rows) if r and any(str(c or "").strip().lower() == "combined" for c in r)), None)
        if head is None:
            raise ValueError(f"CPI weights workbook: sheet {name} has no Combined column")
        cols = [str(c or "").strip().lower() for c in rows[head]]
        ci = {k: cols.index(k) for k in ("rural", "urban", "combined")}
        code_i = next(i for i, c in enumerate(cols) if c in ("division", "group code"))
        name_i = next(i for i, c in enumerate(cols) if c in ("division name", "group name"))
        for r in rows[head + 1:]:
            code = str(r[code_i] or "").strip() if len(r) > code_i else ""
            if not re.fullmatch(r"\d\d(\.\d)?", code):
                continue
            key = "cpi24_" + code.replace(".", "_")
            out.append({"base": "2024", "level": level, "series": key, "name": str(r[name_i]).strip(),
                        **{k: _f(r[i]) if len(r) > i else None for k, i in ci.items()}, "source_url": CPI24_WEIGHTS_URL})
    df = pd.DataFrame(out)
    for level, n in (("division", 12), ("group", 43)):
        d = df[df["level"] == level]
        if len(d) != n or abs(d["combined"].sum() - 100) > 0.01:
            raise ValueError(f"CPI weights: {len(d)} {level}s summing to {d['combined'].sum():.4f}, not {n} summing to 100")
    return df


def cpi12_weights() -> pd.DataFrame:
    return pd.DataFrame([{"base": "2012", "level": "group", "series": f"cpi12_{k}", "name": k, "rural": None, "urban": None,
                          "combined": v, "source_url": CPI_WEIGHTS_2012_SOURCE} for k, v in CPI_WEIGHTS_2012.items()])


def core_index(general: pd.Series, parts: dict[str, pd.Series], weights: dict[str, float], total: float = 100.0) -> pd.Series:
    """The general index without the given parts: (total x general - sum of w x part) / (total - sum of w). Each series is
    indexed by month; a month missing any input has no value."""
    df = pd.concat({"g": general, **parts}, axis=1).dropna()
    w_out = sum(weights[k] for k in parts)
    num = total * df["g"] - sum(weights[k] * df[k] for k in parts)
    return num / (total - w_out)


def rebuilt_general(parts: dict[str, pd.Series], weights: dict[str, float]) -> pd.Series:
    """The weighted mean of all parts: MoSPI's general index if the weights are right (the check on the method)."""
    df = pd.concat(parts, axis=1).dropna()
    w = sum(weights[k] for k in parts)
    return sum(weights[k] * df[k] for k in parts) / w


def _yoy(s: pd.Series) -> pd.Series:
    prev = s.copy()
    prev.index = prev.index + pd.DateOffset(years=1)
    return ((s / prev.reindex(s.index) - 1) * 100).round(2)


def core_points(cpi24: pd.DataFrame, cpi12: pd.DataFrame, w24: pd.DataFrame) -> pd.DataFrame:
    """Core CPI in each base from the latest values held: index rounded to 2 decimals, inflation from the unrounded index
    of the same base, to 2 decimals."""
    out = []
    for base, df, gen, drop, weights, total in (
            ("2012", cpi12, "cpi12_general", CORE_OUT_2012, {f"cpi12_{k}": v for k, v in CPI_WEIGHTS_2012.items()}, 100.0),
            ("2024", cpi24, "cpi24_00", CORE_OUT_2024, dict(zip(w24["series"], w24["combined"])) if len(w24) else {}, 100.0)):
        if df is None or df.empty or not weights:
            continue
        d = df.sort_values("revision").drop_duplicates(["series", "period"], keep="last") if "revision" in df else df
        piv = d.pivot_table(index="period", columns="series", values="value", aggfunc="last")
        if gen not in piv or any(k not in piv for k in drop):
            continue
        idx = core_index(piv[gen], {k: piv[k] for k in drop}, weights, total)
        yoy = _yoy(idx)
        for p, v in idx.items():
            out.append({"series": "cpi_core", "base": base, "period": p, "value": round(float(v), 2),
                        "yoy": None if pd.isna(yoy.get(p)) else float(yoy.get(p)), "unit": "index",
                        "status": COMPUTED, "source_url": "computed: " + ", ".join((gen,) + tuple(drop)) + f" (base {base})"})
    return _frame(out)


# ---------------------------------------------------------------- services, national accounts, WPI, jobs

ISP_PATH = "isp/getISPRecords"
FY_MONTH = {m: i for i, m in enumerate(["april", "may", "june", "july", "august", "september", "october", "november",
                                       "december", "january", "february", "march"])}


def fy_month(fy: str, month: str) -> pd.Timestamp:
    """'2026-27' and 'September' -> Sep 2026; 'January' of '2026-27' -> Jan 2027."""
    y0 = int(str(fy)[:4])
    m = oi.MONTHS[str(month).strip().lower()]
    return pd.Timestamp(y0 + (1 if m <= 3 else 0), m, 1)


def isp_points(rows: list[dict], url: str) -> pd.DataFrame:
    out = []
    for r in rows:
        if str(r.get("frequency")) != "Monthly":
            continue
        sub = str(r.get("broad_sub_sector") or "").strip()
        if not sub:
            continue
        key = "isp_overall" if sub.lower().startswith(("all india", "overall", "isp")) else f"isp_{_slug(sub)}"
        out.append({"series": key, "base": str(r.get("base_year")), "period": fy_month(r["year"], r["month"]),
                    "value": _f(r.get("index")), "yoy": _f(r.get("growth_rate")), "unit": "index", "status": sub,
                    "source_url": url})
    return _frame(out)


def fetch_isp(session) -> pd.DataFrame:
    return isp_points(mospi_pages(session, ISP_PATH, base_year="2024-25", frequency_code="2"),
                      f"{MOSPI}{ISP_PATH}?base_year=2024-25&frequency_code=2")


NAS_PATH = "nas/getNASData"
NAS_LEVELS = {"1": "gva", "5": "gdp_level", "9": "gfcf", "10": "pfce", "11": "gfce", "14": "exports", "15": "imports"}
NAS_INDUSTRY = {"Agriculture, Livestock, Forestry and Fishing": "agri", "Mining and Quarrying": "mining",
                "Manufacturing": "manufacturing", "Electricity, Gas, Water Supply & Other Utility Services": "utilities",
                "Construction": "construction",
                "Trade, Hotels, Transport, Communication & Services Related to Broadcasting": "trade",
                "Financial, Real Estate & Professional Services": "finance",
                "Public Administration, Defence & Other Services": "public", "Total Gross Value Added": "total"}


def _quarter(year: str, q: str) -> pd.Timestamp | None:
    m = oi.QUARTER_START.get(q)
    if m is None:
        return None
    y0 = int(str(year)[:4])
    return pd.Timestamp(y0 + (1 if m == 1 else 0), m, 1)


def nas_points(rows_by_ind: dict[str, list[dict]], base: str, url: str) -> pd.DataFrame:
    """Levels (Rs crore) by indicator and GVA growth (%), real and nominal, each quarter dated by its first month. A
    GVA series' growth sits beside its level in the same row."""
    pts: dict[tuple, dict] = {}
    for ind, rows in rows_by_ind.items():
        for r in rows:
            if str(r.get("base_year")) != base or str(r.get("frequency")) != "Quarterly" or r.get("subindustry"):
                continue
            p = _quarter(r.get("year"), r.get("quarter"))
            if p is None:
                continue
            if ind in ("1", "21"):
                sec = NAS_INDUSTRY.get(str(r.get("industry")))
                if sec is None or r.get("institutional_sector"):
                    continue
                stem = f"gva_{sec}"
            elif ind in NAS_LEVELS and not r.get("industry"):
                stem = NAS_LEVELS[ind]
            else:
                continue
            for price, tag in (("constant_price", "real"), ("current_price", "nominal")):
                v = _f(r.get(price))
                if v is None:
                    continue
                k = (f"{stem}_{tag}", p)
                row = pts.setdefault(k, {"series": k[0], "base": base, "period": p, "value": None, "yoy": None,
                                         "unit": "Rs crore", "status": None, "source_url": url})
                row["yoy" if ind == "21" else "value"] = v
    return _frame(list(pts.values()))


def fetch_nas(session, base: str) -> pd.DataFrame:
    got = {}
    for ind in list(NAS_LEVELS) + ["21"]:
        got[ind] = mospi_pages(session, NAS_PATH, base_year=base, series="Current", frequency_code="Quarterly", indicator_code=ind)
    return nas_points(got, base, f"{MOSPI}{NAS_PATH}?base_year={base}&series=Current&frequency_code=Quarterly")


WPI_PATH = "wpi/getWpiRecords"


def wpi_tree_points(rows: list[dict], base: str, url: str) -> pd.DataFrame:
    """Major groups, groups and sub-groups (no sub-sub-groups or items): series wpi_<major>[__<group>[__<sub>]]. The API
    names its columns majorgroup/subgroup in base 2011-12 and major_group/sub_group in 2022-23. All commodities and the
    food index are left to official_industry."""
    out = []
    for r in rows:
        mg = r.get("major_group") or r.get("majorgroup")
        g = r.get("group")
        sg = r.get("sub_group") or r.get("subgroup")
        if r.get("item") or r.get("sub_sub_group") or r.get("sub_subgroup") or not mg:
            continue
        if str(mg).lower().startswith(("wholesale price index", "food index")):
            continue
        key = "wpi_" + "__".join(_slug(x) for x in (mg, g, sg) if x)
        out.append({"series": key, "base": base, "period": oi._month_start(r["year"], r["month"]),
                    "value": _f(r.get("index_value")), "yoy": None, "unit": "index",
                    "status": " / ".join(str(x).strip() for x in (mg, g, sg) if x), "source_url": url})
    return _frame(out)


def fetch_wpi_tree(session, base: str, months: list[pd.Timestamp]) -> pd.DataFrame:
    parts = []
    for m in months:
        rows = mospi_pages(session, WPI_PATH, base_year=base, year=str(m.year), month_code=str(m.month))
        if rows:
            parts.append(wpi_tree_points(rows, base, f"{MOSPI}{WPI_PATH}?base_year={base}&year={m.year}&month_code={m.month}"))
    return pd.concat(parts, ignore_index=True) if parts else _frame([])


PLFS_PATH = "plfs/getData"
PLFS_IND = {"1": "lfpr", "2": "wpr", "3": "ur"}
PLFS_SECTOR = {"rural + urban": "", "rural": "_rural", "urban": "_urban"}
PLFS_AGE = {"15 years and above": "", "15-29 years": "_youth"}


def plfs_points(rows: list[dict], url: str) -> pd.DataFrame:
    """Persons, All India. Monthly: plfs_<ind>[_rural|_urban][_youth]; quarterly: plfs_q_ur[...] dated by the quarter's
    first month."""
    out = []
    for r in rows:
        if str(r.get("state")) != "All India" or str(r.get("gender")) != "person":
            continue
        ind = next((k for k, v in PLFS_IND.items() if str(r.get("indicator", "")).upper().startswith(v.upper())), None)
        sec, age = PLFS_SECTOR.get(str(r.get("sector"))), PLFS_AGE.get(str(r.get("AgeGroup")))
        if ind is None or sec is None or age is None:
            continue
        if str(r.get("frequency")) == "Monthly":
            p, key = oi._month_start(r["year"], r["month"]), f"plfs_{PLFS_IND[ind]}{sec}{age}"
        elif str(r.get("frequency")) == "Quarterly":
            q = {"jan-mar": 1, "apr-jun": 4, "jul-sep": 7, "oct-dec": 10}.get(str(r.get("quarter", "")).lower())
            if q is None:
                continue
            p, key = pd.Timestamp(int(r["year"]), q, 1), f"plfs_q_{PLFS_IND[ind]}{sec}{age}"
        else:
            continue
        out.append({"series": key, "base": "CWS", "period": p, "value": _f(r.get("value")), "yoy": None,
                    "unit": "%", "status": f"{r.get('indicator')}, {r.get('AgeGroup')}, {r.get('sector')}", "source_url": url})
    return _frame(out)


def fetch_plfs(session, years: list[int]) -> pd.DataFrame:
    rows = []
    ys = ",".join(map(str, years))
    for ind in PLFS_IND:
        rows += mospi_pages(session, PLFS_PATH, indicator_code=ind, frequency_code="3", year=ys, state_code="99", gender_code="3")
    for y in years:
        try:
            rows += mospi_pages(session, PLFS_PATH, indicator_code="3", frequency_code="2", year=str(y), state_code="99", gender_code="3")
        except ValueError:
            pass                                          # "No Data Found": no quarterly bulletin that year
    return plfs_points(rows, f"{MOSPI}{PLFS_PATH}?state_code=99&gender_code=3")


# ---------------------------------------------------------------- RBI: the Weekly Statistical Supplement

RBI_RELEASE = "https://www.rbi.org.in/Scripts/BS_PressReleaseDisplay.aspx?prid={prid}"
WSS_TITLE = re.compile(r"weekly\s+statistical\s+supplement\s*[–-]\s*extract", re.I)
_MON = {m[:3]: i for m, i in oi.MONTHS.items()}
_NUM = r"[–−-]?[\d,]+(?:\.\d+)?"


def _num(s) -> float | None:
    s = str(s or "").strip().replace(",", "").replace("–", "-").replace("−", "-")
    try:
        return float(s)
    except ValueError:
        return None


def _date_words(mon: str, day: str, year: str) -> date | None:
    m = _MON.get(mon.strip(". ").lower()[:3])
    try:
        return date(int(year), m, int(day)) if m else None
    except ValueError:
        return None


def wss_tokens(html_text: str) -> list[str]:
    """The release as a list of cell and line texts, in page order."""
    s = re.sub(r"<script.*?</script>|<style.*?</style>", " ", html_text, flags=re.S | re.I)
    s = re.sub(r"<[^>]+>", "|", s)
    s = html.unescape(s.replace("&nbsp;", " "))           # entities too: a minus may come as &#8211;
    return [t for t in (x.strip() for x in re.sub(r"\s+", " ", s).split("|")) if t]


def _after(tokens: list[str], i: int, n: int) -> list[float | None]:
    """The next n numbers after position i ('-' and '–' alone count as no value)."""
    out = []
    for t in tokens[i + 1:]:
        if t in ("-", "–", "—"):
            out.append(None)
        elif re.fullmatch(_NUM, t):
            out.append(_num(t))
        else:
            break
        if len(out) == n:
            break
    return out


def wss_points(html_text: str, released: date, url: str) -> pd.DataFrame:
    """Reserves (table 2), banks' business (table 4) and money stock (table 6) of one WSS extract."""
    tk = wss_tokens(html_text)
    joined = " | ".join(tk)
    out = []

    def add(series, when, value, yoy, unit, label):
        if value is not None and when is not None:
            out.append({"series": series, "base": "RBI", "period": pd.Timestamp(when), "value": value, "yoy": yoy,
                        "unit": unit, "status": label, "source_url": url, "release_date": pd.Timestamp(released)})

    # 2. Foreign Exchange Reserves: "As on December 4, 2026"; rows "1 Total Reserves | Rs | US$ | ..."
    i0 = next((i for i, t in enumerate(tk) if "Foreign Exchange Reserves" in t), None)
    if i0 is not None:
        m = re.search(r"As on ([A-Za-z]+)\.? (\d{1,2}),? (\d{4})", " ".join(tk[i0:i0 + 6]))
        when = _date_words(*m.groups()) if m else None
        for label, key in (("Total Reserves", "fx_total"), ("Foreign Currency Assets", "fx_fca"), ("Gold", "fx_gold"),
                           ("SDRs", "fx_sdr"), ("Reserve Position in the IMF", "fx_rtp")):
            j = next((k for k in range(i0, min(i0 + 80, len(tk))) if re.fullmatch(r"1(\.\d)?\s+" + re.escape(label) + r"\s*#?", tk[k])), None)
            if j is not None:
                v = _after(tk, j, 2)
                if len(v) == 2:
                    add(key, when, v[1], None, "US$ million", label)
    # 4. Scheduled Commercial Banks - Business in India: unit, "as on Nov. 30, 2026"
    i4 = next((i for i, t in enumerate(tk) if re.match(r"4\.\s*Scheduled Commercial Banks", t)), None)
    scb_when = None
    if i4 is not None:
        head = " ".join(tk[i4:i4 + 8])
        mult = 100.0 if re.search(r"Billion|Bn", head) else 1.0
        m = re.search(r"as on ([A-Za-z]+)\.? (\d{1,2}),? ?(\d{4})", head)
        scb_when = _date_words(*m.groups()) if m else None
        def row(label):                                  # a label as printed, footnote marks aside ("7 Bank Credit*", Apr 2022)
            j = next((k for k in range(i4, min(i4 + 120, len(tk))) if tk[k].lower().rstrip("*# ") == label.lower()), None)
            return (j, _after(tk, j, 6)) if j is not None else (None, [])

        for label, key, growth in (("2.1 Aggregate Deposits", "scb_deposits", "2.1a Growth"), ("7 Bank Credit", "scb_credit", "7.1a Growth"),
                                   ("7a.2 Non-food credit", "scb_nonfood_credit", None)):
            j, v = row(label)
            if j is None:
                continue
            yoy = None
            if growth:
                g = next((k for k in range(j, min(j + 30, len(tk))) if tk[k].startswith(growth)), None)
                gv = _after(tk, g, 5) if g is not None else []
                yoy = gv[-1] if len(gv) == 5 else None
            if not v or v[0] is None:                    # RBI prints no growth for non-food credit; none is made here
                continue
            level, name = v[0], label.split(" ", 1)[1]
            if key == "scb_deposits":
                # Deposits are demand plus time. Where the printed total does not add up to its own two parts (16 Aug
                # 2019 printed 126,802.0 beside 1,315,924.0 and 11,364,264.0), the sum of the parts is kept, and said.
                dem, tim = row("2.1.1 Demand")[1][:1], row("2.1.2 Time")[1][:1]
                if dem and tim and dem[0] is not None and tim[0] is not None and abs(level - dem[0] - tim[0]) > 0.005 * (dem[0] + tim[0]):
                    level, name = dem[0] + tim[0], "Aggregate Deposits, demand plus time (the printed total does not add up to them)"
            add(key, scb_when, level * mult, yoy, "Rs crore", name)
    # 6. Money Stock: "M3 | Mar.31 level | current level | fortnight amt | % | ... | YoY amt | %"
    i6 = next((i for i, t in enumerate(tk) if re.match(r"6\.\s*Money Stock", t)), None)
    if i6 is not None:
        head = " ".join(tk[i6:i6 + 30])
        mult = 100.0 if re.search(r"Billion|Bn", head) else 1.0
        j = next((k for k in range(i6, min(i6 + 60, len(tk))) if tk[k] == "M3"), None)
        dates = re.findall(r"(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.? ?(\d{1,2})\b", " ".join(tk[i6:j or i6 + 30]))
        when = None
        if dates and scb_when:
            mon, day = dates[-1]
            when = _date_words(mon, day, str(scb_when.year))
            if when and when > scb_when + timedelta(days=40):
                when = _date_words(mon, day, str(scb_when.year - 1))
        if j is not None:
            v = _after(tk, j, 12)
            if len(v) == 12 and v[1] is not None:
                add("m3", when, v[1] * mult, v[11], "Rs crore", "Broad money M3")
    df = pd.DataFrame(out)
    if not len(df) and "Statistical Supplement" not in joined:
        raise ValueError("not a WSS extract")
    return df


def wss_releases(titles: list[tuple]) -> list[tuple[date, int]]:
    """(release date, prid) of the WSS extracts among RBI press release titles (date, prid, title): the date as RBI's
    archive text ("Dec 25, 2026", the titles cache) or as a date (zen.data.macro.archive_month)."""
    out = []
    for d, prid, title in titles:
        if WSS_TITLE.search(re.sub(r"\s+", " ", str(title))):
            try:
                day = datetime.strptime(d, "%b %d, %Y").date() if isinstance(d, str) else pd.Timestamp(d).date()
            except ValueError:
                continue
            out.append((day, int(prid)))
    return sorted(set(out))


def fetch_wss(session, releases: list[tuple[date, int]], pause: float = 1.5) -> pd.DataFrame:
    parts = []
    for i, (d, prid) in enumerate(releases):
        url = RBI_RELEASE.format(prid=prid)
        try:
            r = session.get(url, timeout=TIMEOUT, headers=HEADERS)
            r.raise_for_status()
            parts.append(wss_points(r.text, d, url))
        except Exception as e:                           # noqa: BLE001 - one release leaves the others
            log.warning("WSS %s (prid %s) not read (%s: %s)", d, prid, type(e).__name__, e)
        if i < len(releases) - 1:
            time.sleep(pause)
    parts = [p for p in parts if len(p)]
    return pd.concat(parts, ignore_index=True) if parts else pd.DataFrame()


# The MPC's meeting dates; the decision is announced on the last day (RBI press release 2025-2026/2306, prid 62422,
# 23 Mar 2026, "Meeting Schedule of the Monetary Policy Committee for 2026-2027").
MPC_SCHEDULE = {"2026-27": {"prid": 62422, "days": [("2026-04-06", "2026-04-08"), ("2026-06-03", "2026-06-05"),
                                                     ("2026-08-03", "2026-08-05"), ("2026-10-05", "2026-10-07"),
                                                     ("2026-12-02", "2026-12-04"), ("2027-02-03", "2027-02-05")]}}


def mpc_schedule(text: str) -> list[tuple[str, str]]:
    """(first day, decision day) of each meeting in an RBI schedule release: 'April 6, 7 and 8, 2026'."""
    out = []
    for m in re.finditer(r"([A-Z][a-z]+) (\d{1,2})((?:, \d{1,2})*) and (\d{1,2}), (\d{4})", text):
        mon, d1, _, dl, y = m.groups()
        a, b = _date_words(mon, d1, y), _date_words(mon, dl, y)
        if a and b:
            out.append((a.isoformat(), b.isoformat()))
    return out


# ---------------------------------------------------------------- BIS, OECD, IMF

BIS_EER = "https://stats.bis.org/api/v1/data/WS_EER/M.{kind}.B.IN/all?format=csv&startPeriod={start}"


def bis_eer_points(text: str, series: str, url: str) -> pd.DataFrame:
    df = pd.read_csv(io.StringIO(text))
    if not {"TIME_PERIOD", "OBS_VALUE"} <= set(df.columns):
        raise ValueError("BIS answer has no TIME_PERIOD and OBS_VALUE columns")
    df = df[pd.to_numeric(df["OBS_VALUE"], errors="coerce").notna()]
    return _frame([{"series": series, "base": "2020=100", "period": pd.Timestamp(str(t) + "-01"), "value": float(v),
                    "yoy": None, "unit": "index", "status": None, "source_url": url} for t, v in zip(df["TIME_PERIOD"], df["OBS_VALUE"])])


def fetch_bis_eer(session, start: str = "1994-01") -> pd.DataFrame:
    parts = []
    for kind, series in (("R", "reer_bis"), ("N", "neer_bis")):
        url = BIS_EER.format(kind=kind, start=start)
        r = session.get(url, timeout=TIMEOUT, headers=HEADERS)
        r.raise_for_status()
        parts.append(bis_eer_points(r.text, series, url))
    return pd.concat(parts, ignore_index=True)


OECD_CLI = ("https://sdmx.oecd.org/public/rest/data/OECD.SDD.STES,DSD_STES@DF_CLI,/{areas}.M.LI...AA...H"
            "?startPeriod={start}&format=csv")
CLI_AREAS = {"IND": "cli_india", "G20": "cli_g20", "USA": "cli_us", "CHN": "cli_china"}


def oecd_cli_points(text: str, url: str) -> pd.DataFrame:
    df = pd.read_csv(io.StringIO(text))
    if not {"REF_AREA", "TIME_PERIOD", "OBS_VALUE"} <= set(df.columns):
        raise ValueError("OECD answer lacks REF_AREA, TIME_PERIOD or OBS_VALUE")
    df = df[df["REF_AREA"].isin(CLI_AREAS) & pd.to_numeric(df["OBS_VALUE"], errors="coerce").notna()]
    return _frame([{"series": CLI_AREAS[a], "base": "amplitude adjusted", "period": pd.Timestamp(str(t) + "-01"),
                    "value": round(float(v), 4), "yoy": None, "unit": "index (long-term average 100)", "status": None,
                    "source_url": url} for a, t, v in zip(df["REF_AREA"], df["TIME_PERIOD"], df["OBS_VALUE"])])


def fetch_oecd_cli(session, start: str = "2000-01") -> pd.DataFrame:
    url = OECD_CLI.format(areas="+".join(CLI_AREAS), start=start)
    r = session.get(url, timeout=TIMEOUT, headers=BROWSER)
    r.raise_for_status()
    return oecd_cli_points(r.text, url)


IMF_WEO = ("https://api.imf.org/external/sdmx/2.1/data/IMF.RES,WEO/IND+G001.NGDP_RPCH+PCPIPCH+BCA_NGDPD.A"
           "?startPeriod={start}")
WEO_KEYS = {"NGDP_RPCH": "gdp", "PCPIPCH": "cpi", "BCA_NGDPD": "ca"}
WEO_AREAS = {"IND": "india", "G001": "world"}
WEO_UNITS = {"gdp": "% change", "cpi": "% change, annual average", "ca": "% of GDP"}


def weo_points(text: str, url: str) -> pd.DataFrame:
    """weo_<gdp|cpi|ca>_<india|world>, one row a year; `status` names the edition by its publication month, and
    release_date is the publication date."""
    df = pd.read_csv(io.StringIO(text))
    need = {"COUNTRY", "INDICATOR", "TIME_PERIOD", "OBS_VALUE", "PUBLICATION_DATE"}
    if not need <= set(df.columns):
        raise ValueError(f"IMF answer lacks {sorted(need - set(df.columns))}")
    df = df[df["COUNTRY"].isin(WEO_AREAS) & df["INDICATOR"].isin(WEO_KEYS) & pd.to_numeric(df["OBS_VALUE"], errors="coerce").notna()]
    out = []
    for r in df.itertuples(index=False):
        pub = pd.Timestamp(str(r.PUBLICATION_DATE)[:10])
        k = WEO_KEYS[r.INDICATOR]
        fy = getattr(r, "LATEST_ACTUAL_ANNUAL_DATA", None)
        out.append({"series": f"weo_{k}_{WEO_AREAS[r.COUNTRY]}", "base": "fiscal year" if r.COUNTRY == "IND" else "calendar year",
                    "period": pd.Timestamp(int(r.TIME_PERIOD), 1, 1), "value": round(float(r.OBS_VALUE), 3), "yoy": None,
                    "unit": WEO_UNITS[k], "status": f"WEO {pub:%b %Y}" + (f"; latest actual {fy}" if isinstance(fy, str) else ""),
                    "source_url": url, "release_date": pub})
    return pd.DataFrame(out)


def fetch_weo(session, start: int = 2000) -> pd.DataFrame:
    url = IMF_WEO.format(start=start)
    r = session.get(url, timeout=TIMEOUT, headers={**BROWSER, "Accept": "application/vnd.sdmx.data+csv;version=1.0.0"})
    r.raise_for_status()
    return weo_points(r.text, url)


# ---------------------------------------------------------------- the United States

H15_FF = ("https://www.federalreserve.gov/datadownload/Output.aspx?rel=H15&series=c5025f4bbbed155a6f17c587772ed69e"
          "&lastobs={n}&from=&to=&filetype=csv&label=include&layout=seriescolumn")
H15_UST = ("https://www.federalreserve.gov/datadownload/Output.aspx?rel=H15&series=bf17364827e38702b42a58cf8eaa3f78"
           "&lastobs={n}&from=&to=&filetype=csv&label=include&layout=seriescolumn")
H15_KEEP = {"RIFSPFF_N.D": "us_fedfunds", "RIFLGFCM03_N.B": "us_3m", "RIFLGFCY02_N.B": "us_2y", "RIFLGFCY10_N.B": "us_10y"}
BLS = "https://api.bls.gov/publicAPI/v1/timeseries/data/"
BLS_KEEP = {"CUUR0000SA0": "us_cpi", "CUUR0000SA0L1E": "us_cpi_core"}
FRED_CSV = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={sid}"
FRED_FOR = {"us_cpi": "CPIAUCNS", "us_cpi_core": "CPILFENS"}


def h15_points(text: str, url: str) -> pd.DataFrame:
    lines = text.splitlines()
    head = next((i for i, l in enumerate(lines) if l.startswith('"Time Period"') or l.startswith("Time Period")), None)
    if head is None:
        raise ValueError("H.15 answer has no Time Period row")
    df = pd.read_csv(io.StringIO("\n".join(lines[head:])))
    out = []
    for col, series in H15_KEEP.items():
        if col not in df.columns:
            continue
        v = pd.to_numeric(df[col], errors="coerce")
        for t, x in zip(df.loc[v.notna(), "Time Period"], v[v.notna()]):
            out.append({"series": series, "base": "H.15", "period": pd.Timestamp(t), "value": float(x), "yoy": None,
                        "unit": "% a year", "status": col, "source_url": url})
    return _frame(out)


def bls_points(j: dict, url: str) -> pd.DataFrame:
    if j.get("status") != "REQUEST_SUCCEEDED":
        raise ValueError(f"BLS: {j.get('status')} {j.get('message')}")
    out = []
    for s in (j.get("Results") or {}).get("series", []):
        key = BLS_KEEP.get(s.get("seriesID"))
        for d in s.get("data", []):
            per = str(d.get("period", ""))
            if key and per.startswith("M") and per != "M13" and _f(d.get("value")) is not None:
                out.append({"series": key, "base": "1982-84=100", "period": pd.Timestamp(int(d["year"]), int(per[1:]), 1),
                            "value": _f(d["value"]), "yoy": None, "unit": "index", "status": s.get("seriesID"), "source_url": url})
    return _frame(out)


def fred_points(text: str, series: str, sid: str) -> pd.DataFrame:
    df = pd.read_csv(io.StringIO(text))
    v = pd.to_numeric(df.iloc[:, 1], errors="coerce")
    return _frame([{"series": series, "base": "1982-84=100", "period": pd.Timestamp(t), "value": float(x), "yoy": None,
                    "unit": "index", "status": f"FRED {sid}", "source_url": FRED_CSV.format(sid=sid)}
                   for t, x in zip(df.iloc[:, 0][v.notna()], v[v.notna()])])


def fetch_us(session, backfill: bool = False) -> pd.DataFrame:
    parts, errors = [], []
    n = 9000 if backfill else 40
    for url in (H15_FF.format(n=n), H15_UST.format(n=n)):
        for k in range(2):                               # 23 Dec 2026: one answer came without its CSV; the next was whole
            try:
                r = session.get(url, timeout=TIMEOUT, headers=HEADERS)
                r.raise_for_status()
                parts.append(h15_points(r.text, url))
                break
            except Exception as e:                       # noqa: BLE001
                if k:
                    errors.append(f"H.15 {type(e).__name__}")
                    log.warning("H.15 not read (%s: %s)", type(e).__name__, e)
                else:
                    time.sleep(5)
    this = date.today().year
    spans = [(y, min(y + 9, this)) for y in range(1995 if backfill else this - 2, this + 1, 10)]
    try:
        got = []
        for a, b in spans:
            r = session.post(BLS, json={"seriesid": list(BLS_KEEP), "startyear": str(a), "endyear": str(b)},
                             timeout=TIMEOUT, headers={**HEADERS, "Content-type": "application/json"})
            r.raise_for_status()
            got.append(bls_points(r.json(), BLS))
            time.sleep(PAUSE)
        parts += got
    except Exception as e:                               # noqa: BLE001 - FRED's copy of the same series
        log.warning("BLS not read (%s: %s): FRED's CSV instead", type(e).__name__, e)
        for series, sid in FRED_FOR.items():
            try:
                r = session.get(FRED_CSV.format(sid=sid), timeout=TIMEOUT, headers=BROWSER)
                r.raise_for_status()
                parts.append(fred_points(r.text, series, sid))
            except Exception as e2:                      # noqa: BLE001
                errors.append(f"US CPI {type(e2).__name__}")
    parts = [p for p in parts if len(p)]
    if not parts:
        raise RuntimeError("; ".join(errors) or "no US series read")
    return pd.concat(parts, ignore_index=True)


# ---------------------------------------------------------------- release dates

def plfs_release(period: pd.Timestamp, cal: oi.Calendar) -> date:
    n = oi._next_month(pd.Timestamp(period), 1)
    return cal.fwd(date(n.year, n.month, 15))


def next_weekday(d) -> date:
    d = pd.Timestamp(d).date() + timedelta(days=1)
    while d.weekday() >= 5:
        d += timedelta(days=1)
    return d


def release_rule(dataset: str, series: str, period, cal: oi.Calendar) -> tuple[date | None, str]:
    """(date, basis) for a value with no release date of its own."""
    p = pd.Timestamp(period)
    if dataset in ("cpi24", "cpi12", "core"):
        return oi.calendar_release("cpi_general", p, cal), "MoSPI's release calendar (the 12th)"
    if dataset == "wpi":
        return oi.calendar_release("wpi_all", p, cal), "the WPI release calendar (the 14th at noon)"
    if dataset == "nas":
        return oi.calendar_release("gdp_real", p, cal), "the GDP release calendar (end of the second month)"
    if dataset == "plfs" and series.startswith("plfs_") and not series.startswith("plfs_q_"):
        return plfs_release(p, cal), "the PLFS monthly bulletin (the 15th of the next month)"
    if dataset == "us" and series in ("us_fedfunds", "us_3m", "us_2y", "us_10y"):
        return next_weekday(p), "H.15, the next US weekday"
    return None, "no release rule for this series"


# ---------------------------------------------------------------- the store

def path_of(name: str, root: Path = Path(".")) -> Path:
    return root / DIR / f"{name}.parquet"


def load(name: str, root: Path = Path(".")) -> pd.DataFrame:
    p = path_of(name, root)
    if not p.exists():
        return pd.DataFrame(columns=COLUMNS)
    return pd.read_parquet(p)


def merge(name: str, stored: pd.DataFrame, fresh: pd.DataFrame, seen, cal: oi.Calendar, backfill: bool = False) -> pd.DataFrame:
    """official_industry.merge with this module's release rules. A row that brings its own release date (the WSS, the
    WEO) keeps it, for a revision too when that date is on or after the stored one."""
    if fresh is None or fresh.empty:
        return pd.DataFrame(columns=COLUMNS)
    own = {}
    if "release_date" in fresh:
        for r in fresh.itertuples(index=False):
            if pd.notna(r.release_date):
                own[(r.series, pd.Timestamp(r.period))] = pd.Timestamp(r.release_date).date()
    basis_own = {"rbi": "the WSS press release's date", "imf_weo": "the WEO's publication date"}.get(name, "the source's own date")

    def release_of(series, period):
        d = own.get((series, pd.Timestamp(period)))
        if d is not None:
            return d, basis_own
        return release_rule(name, series, period, cal)

    cols = ["series", "base", "period", "value", "yoy", "unit", "status", "source_url"]
    fr = fresh[cols].copy()
    fr = fr.drop_duplicates(["series", "base", "period"], keep="last")
    add = oi.merge(stored, fr, seen, release_of, backfill=backfill)
    if len(add) and own:
        today = pd.Timestamp(seen).date()
        for i, r in add.iterrows():
            d = own.get((r["series"], pd.Timestamp(r["period"])))
            if d is not None and d <= today and r["revision"] > 0:
                add.at[i, "release_date"] = pd.Timestamp(d)
                add.at[i, "release_basis"] = basis_own
            elif d is not None and r["revision"] == 0:
                add.at[i, "release_date"] = pd.Timestamp(d)
                add.at[i, "release_basis"] = basis_own
    return add


def append(name: str, rows: pd.DataFrame, root: Path = Path(".")) -> int:
    """Add rows to a dataset's file. Rows already there are kept as they were."""
    if rows is None or rows.empty:
        return 0
    old = load(name, root)
    new = pd.concat([old, rows[COLUMNS]], ignore_index=True) if len(old) else rows[COLUMNS].copy()
    if new.duplicated(["series", "base", "period", "revision"]).any():
        raise ValueError(f"{name}: a revision would be stored twice")
    for c in ("value", "yoy"):
        new[c] = new[c].astype(float)
    new["revision"] = new["revision"].astype(int)
    new["period"] = pd.to_datetime(new["period"])
    new["release_date"] = pd.to_datetime(new["release_date"])
    new["seen_at"] = pd.to_datetime(new["seen_at"], utc=True)
    new = new.sort_values(["series", "base", "period", "revision"]).reset_index(drop=True)
    p = path_of(name, root)
    p.parent.mkdir(parents=True, exist_ok=True)
    new.to_parquet(p, index=False)
    return len(rows)


def latest(df: pd.DataFrame) -> pd.DataFrame:
    """Each (series, base, period) at its latest revision."""
    if df.empty:
        return df
    return (df.sort_values("revision").drop_duplicates(["series", "base", "period"], keep="last")
              .sort_values(["series", "base", "period"]).reset_index(drop=True))


def as_of(df: pd.DataFrame, when) -> pd.DataFrame:
    """Each (series, base, period) as public at the end of `when` (official_industry.as_of)."""
    return oi.as_of(df, when)


def load_weights(root: Path = Path(".")) -> pd.DataFrame:
    p = root / DIR / "cpi_weights.parquet"
    return pd.read_parquet(p) if p.exists() else pd.DataFrame()


# ---------------------------------------------------------------- the calendar ahead

def next_releases(today, cal: oi.Calendar, last: dict[str, pd.Timestamp]) -> list[dict]:
    """The next scheduled release of each dated indicator after `today`, by the same rules: {key, label, period, date,
    basis}. `last` gives each key's latest period held (CPI, IIP, WPI, GDP, PLFS); the MPC from MPC_SCHEDULE."""
    today = pd.Timestamp(today).date()
    out = []
    rules = {"cpi": ("CPI", "cpi_general", 1), "iip": ("IIP", "iip_general", 1), "wpi": ("WPI", "wpi_all", 1),
             "gdp": ("GDP", "gdp_real", 3)}
    for key, (label, series, step) in rules.items():
        p = last.get(key)
        if p is None:
            continue
        for k in range(1, 5):
            nxt = oi._next_month(pd.Timestamp(p), step * k)
            d = oi.calendar_release(series, nxt, cal)
            if d and d > today:
                basis = {"cpi": "MoSPI's release calendar (the 12th)", "iip": "MoSPI's release calendar (the 28th)",
                         "wpi": "the 14th at noon", "gdp": "end of the second month after the quarter"}[key]
                out.append({"key": key, "label": label, "period": nxt.strftime("%Y-%m"), "date": d.isoformat(), "basis": basis})
                break
    p = last.get("plfs")
    if p is not None:
        for k in range(1, 5):
            nxt = oi._next_month(pd.Timestamp(p), k)
            d = plfs_release(nxt, cal)
            if d > today:
                out.append({"key": "plfs", "label": "PLFS", "period": nxt.strftime("%Y-%m"), "date": d.isoformat(),
                            "basis": "the PLFS monthly bulletin (the 15th)"})
                break
    for fy, s in MPC_SCHEDULE.items():
        for a, b in s["days"]:
            if date.fromisoformat(b) > today:
                out.append({"key": "mpc", "label": "RBI MPC", "period": f"{a} to {b}", "date": b,
                            "basis": f"RBI's MPC schedule for {fy} (prid {s['prid']})"})
                break
        else:
            continue
        break
    return sorted(out, key=lambda x: x["date"])
