"""Official monthly industry statistics, kept point in time, and the NSE sectors each one informs (the
owner, 30 Nov 2026: what moves a sector between results, from official sources only).

SOURCES KEPT, AS CHECKED ON 30 NOV 2026 (no login, no key, an ordinary HTTP client)
  IIP   the Index of Industrial Production, MoSPI's eSankhyiki API (api.mospi.gov.in, iip/getIIPData).
        Base 2011-12 from Apr 2012 to Mar 2026; base 2022-23 from Apr 2023 (first published 1 Jun 2026
        with April 2026). Index and MoSPI's own year-on-year growth for the general index, its three
        sectors, the six use-based groups and the manufacturing divisions (NIC 2008, two digits).
  CPI   the Consumer Price Index, the same API: base 2012 (cpi/getCPIIndex, to Dec 2025) and base 2024
        (cpi/getCPIData, from Jan 2025, published from Jan 2026's figure). All India, rural and urban
        combined: the general index and food and beverages.
  ICI   the Index of Eight Core Industries, the Office of the Economic Adviser (DPIIT, eaindustry.nic.in):
        the workbooks on ici_download_data.asp (base 2011-12 and base 2022-23, which adds iron ore) and
        the monthly press releases (archive_data/ici_press_release/IPR_<year>_<month>.pdf, one per month
        of data since Apr 2011), whose embargo line gives the release date.

  WPI   the Wholesale Price Index, MoSPI's API (wpi/getWpiRecords): the index for all commodities and the food
        index (the other major groups come with every item under them, 70 and more pages, and the API refuses so
        many requests: 429 on 17 Dec 2026); base 2011-12 (Apr 2012 to Apr 2026) and base
        2022-23 (from Apr 2023). The API gives the index only: growth over twelve months is the index against the
        same month a year before in the same base, the way the WPI release states inflation (added 17 Dec 2026).
  GDP   quarterly GDP growth over the same quarter a year before, at constant prices (real) and current prices
        (nominal), MoSPI's API (nas/getNASData, indicator 22, the Current series); base 2011-12 and base 2022-23
        (from 2023-24). MoSPI's own growth figures (added 17 Dec 2026).

  MoSPI's API states no terms on its page; MoSPI's and OEA's sites are Government of India sites
  published for reuse with the source acknowledged (GIGW, NDSAP). Every row carries its source URL.

RELEASE DATES (the day a figure became public; every release here is after NSE's close)
  IIP   the 12th, or the working day before when the 12th is not one, at 5.30 pm and later 4 pm, for
        months to Feb 2025; from Mar 2025 (MoSPI's notice of 17 Apr 2025) the 28th at 4 pm, or the
        next working day. Moved by MoSPI: Oct 2025 to 1 Dec 2025 (GDP the same day), Apr 2026 to
        1 Jun 2026 (the new base's first release). Checked: Aug 2024 on 11 Oct 2024, Mar 2026 on
        28 Apr 2026, May 2026 on 29 Jun 2026 (MoSPI's release calendar 2026-27 and the press).
  CPI   the 12th at 5.30 pm and later 4 pm, or the next working day. Checked: Mar 2026 on 13 Apr 2026,
        Apr 2026 on 12 May 2026, Jun 2026 on 13 Jul 2026 (MoSPI's release calendar 2026-27).
  ICI   read from each month's press release: "embargoed ... till 5.00 PM today i.e. 29th November 2024"
        or "New Delhi, Dated: November 29th, 2024". A release the rules cannot read keeps no date.
  WPI   the 14th of the next month at 12 noon, or the next working day: the one release here inside NSE's session.
  GDP   the last working day of the second month after the quarter (Q1, Apr-Jun, at the end of August), 4 pm or
        later.
  A working day is a weekday NSE traded (NSE's sessions stand in for the government's holidays, which
  they almost always match). Feb to Jun 2020 have no date: the lockdown moved and thinned those
  releases and the dates were not checked one by one.

POINT IN TIME
  data/industry/<series>.parquet holds one row per (base, period, revision). Revision 0 is the first
  value zen stored; when a source later shows a different value or growth for that month, a new row is
  added with the next revision number and the date zen saw it as its release date. Nothing stored is
  rewritten. A month zen stores on a run within RELEASE_SLACK days of its calendar date keeps the
  calendar date; one seen later than that, outside a backfill, takes the day zen saw it.
  The history stored by the first backfill (30 Nov 2026) carries the values as the sources showed them
  that day, so a month revised after its first release shows the revised figure under its first release
  date: the quick estimates are not in the API or the workbooks. From the first nightly run on, each
  revision is its own dated row.
"""

from __future__ import annotations

import io
import logging
import re
import zipfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

log = logging.getLogger(__name__)

DIR = Path("data/industry")
MOSPI = "https://api.mospi.gov.in/api/"
OEA = "https://eaindustry.nic.in/"
ICI_PAGE = OEA + "ici_download_data.asp"
ICI_ARCHIVE = OEA + "ici_press_release_archive.asp"
TIMEOUT = 60
PAGE = 200                      # the API refuses a larger page
RELEASE_SLACK = 3               # days a release may be stored after its calendar date and keep that date
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) zen research data"}
COLUMNS = ["series", "base", "period", "value", "yoy", "unit", "status", "release_date", "release_basis",
           "seen_at", "revision", "source_url"]

MONTHS = {m: i for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july", "august",
                                      "september", "october", "november", "december"], 1)}


@dataclass(frozen=True)
class Series:
    key: str
    label: str
    source: str                 # iip, cpi, ici
    group: str                  # how the pages group the series
    pick: dict                  # base -> what selects it in that base's data


IIP_DIV = "Manufacturing"


def _div(name):
    return ("Sectoral", IIP_DIV, name)


SERIES = [Series(*a) for a in [
    ("iip_general", "IIP, general index", "iip", "Industrial production",
     {"2011-12": ("General", "General", ""), "2022-23": ("General", "General", "")}),
    ("iip_mining", "IIP, mining", "iip", "Industrial production",
     {"2011-12": ("Sectoral", "Mining", ""), "2022-23": ("Sectoral", "Mining & Quarrying", "")}),
    ("iip_manufacturing", "IIP, manufacturing", "iip", "Industrial production",
     {"2011-12": ("Sectoral", "Manufacturing", ""), "2022-23": ("Sectoral", "Manufacturing", "")}),
    ("iip_electricity", "IIP, electricity", "iip", "Industrial production",
     {"2011-12": ("Sectoral", "Electricity", ""), "2022-23": ("Sectoral", "Electricity & Gas Supply", "Electricity")}),
    *[(f"iip_{k}", f"IIP, {lab.lower()}", "iip", "Use-based", {b: ("Use-based category", cat, "") for b in ("2011-12", "2022-23")})
      for k, lab, cat in [("primary", "Primary goods", "Primary Goods"), ("capital", "Capital goods", "Capital Goods"),
                          ("intermediate", "Intermediate goods", "Intermediate Goods"),
                          ("infra", "Infrastructure and construction goods", "Infrastructure/ Construction Goods"),
                          ("durables", "Consumer durables", "Consumer Durables"),
                          ("nondurables", "Consumer non-durables", "Consumer Non-durables")]],
    *[(f"iip_{k}", f"IIP, {lab}", "iip", "Manufacturing", {b: _div(name) for b in ("2011-12", "2022-23")})
      for k, lab, name in [
          ("food", "food products", "Manufacture of Food Products"),
          ("beverages", "beverages", "Manufacture of Beverages"),
          ("tobacco", "tobacco products", "Manufacture of Tobacco Products"),
          ("textiles", "textiles", "Manufacture of Textiles"),
          ("apparel", "wearing apparel", "Manufacture of Wearing Apparel"),
          ("leather", "leather products", "Manufacture of Leather and Related Products"),
          ("paper", "paper products", "Manufacture of Paper and Paper Products"),
          ("petroleum", "coke and refined petroleum", "Manufacture of Coke and Refined Petroleum Products"),
          ("chemicals", "chemicals", "Manufacture of Chemicals and Chemical Products"),
          ("pharma", "pharmaceuticals", "Manufacture of basic pharmaceutical products and pharmaceutical preparations"),
          ("rubber_plastics", "rubber and plastics", "Manufacture of Rubber and Plastics Products"),
          ("nonmetallic", "non-metallic minerals", "Manufacture of Other Non-metallic Mineral Products"),
          ("basic_metals", "basic metals", "Manufacture of Basic Metals"),
          ("fabricated_metals", "fabricated metal products", "Manufacture of Fabricated Metal Products, Except Machinery and Equipment"),
          ("electronics", "computers and electronics", "Manufacture of Computer, Electronic and Optical Products"),
          ("electrical", "electrical equipment", "Manufacture of Electrical Equipment"),
          ("machinery", "machinery", "Manufacture of Machinery and Equipment n.e.c."),
          ("motor_vehicles", "motor vehicles", "Manufacture of Motor Vehicles, Trailers and Semi-trailers"),
          ("other_transport", "other transport equipment", "Manufacture of Other Transport Equipment"),
          ("furniture", "furniture", "Manufacture of Furniture")]],
    ("cpi_general", "CPI, general", "cpi", "Prices",
     {"2012": ("General", "General-Overall"), "2024": ("CPI (General)",)}),
    ("cpi_food", "CPI, food and beverages", "cpi", "Prices",
     {"2012": ("Food and Beverages", "Food and Beverages-Overall"), "2024": ("Food and beverages",)}),
    *[(f"wpi_{k}", f"WPI, {lab}", "wpi", "Wholesale prices", {"2011-12": c11, "2022-23": c22})
      for k, lab, c11, c22 in [("all", "all commodities", "1000000000", "1000000000"),
                               ("food", "food index", "2000000000", "1400000000")]],
    ("gdp_real", "GDP growth, real", "nas", "Growth", {"2011-12": "constant_price", "2022-23": "constant_price"}),
    ("gdp_nominal", "GDP growth, nominal", "nas", "Growth", {"2011-12": "current_price", "2022-23": "current_price"}),
    *[(f"ici_{k}", f"Core industries, {lab}", "ici", "Core industries", {"2011-12": col11, "2022-23": col22})
      for k, lab, col11, col22 in [
          ("overall", "overall index", "overall", "overall"), ("coal", "coal", "coal", "coal"),
          ("crude_oil", "crude oil", "crude oil", "crude oil"), ("natural_gas", "natural gas", "natural gas", "natural gas"),
          ("refinery", "refinery products", "petroleum refinery products", "refinery products"),
          ("fertilizers", "fertilizers", "fertilizers", "fertilizers"), ("steel", "steel", "steel", "steel"),
          ("cement", "cement", "cement", "cement"), ("electricity", "electricity", "electricity", "electricity"),
          ("iron_ore", "iron ore", None, "iron ore")]],
]]
BY_KEY = {s.key: s for s in SERIES}

# Which NSE sectors, industries and basic industries each series speaks for, and why. A series with no row
# here (the general index, manufacturing, primary and intermediate goods, the overall core index) is
# shown with the market, not with a sector.
SECTOR_MAP = [
    # (series, level, NSE name, reason)
    ("iip_mining", "industry", "Consumable Fuels", "Coal is the largest weight in IIP mining"),
    ("iip_mining", "industry", "Oil", "Crude oil and natural gas extraction are counted in IIP mining"),
    ("iip_mining", "industry", "Minerals & Mining", "Iron ore and other minerals are counted in IIP mining"),
    ("iip_electricity", "sector", "Power", "Electricity generated is the power sector's volume"),
    ("iip_capital", "sector", "Capital Goods", "Output of machinery and equipment for investment"),
    ("iip_infra", "sector", "Construction Materials", "Cement, steel and other goods used in building and infrastructure"),
    ("iip_infra", "sector", "Construction", "Output of the materials construction consumes, a gauge of building activity"),
    ("iip_durables", "sector", "Consumer Durables", "Output of household durable goods"),
    ("iip_nondurables", "sector", "Fast Moving Consumer Goods", "Output of everyday consumer goods"),
    ("iip_food", "industry", "Food Products", "Manufacture of food products, NIC division 10"),
    ("iip_food", "industry", "Agricultural Food & other Products", "Manufacture of food products, NIC division 10"),
    ("iip_beverages", "industry", "Beverages", "Manufacture of beverages, NIC division 11"),
    ("iip_tobacco", "industry", "Cigarettes & Tobacco Products", "Manufacture of tobacco products, NIC division 12"),
    ("iip_textiles", "sector", "Textiles", "Manufacture of textiles, NIC division 13"),
    ("iip_apparel", "sector", "Textiles", "Manufacture of wearing apparel, NIC division 14"),
    ("iip_leather", "basic_industry", "Footwear", "Manufacture of leather and footwear, NIC division 15"),
    ("iip_leather", "basic_industry", "Leather And Leather Products", "Manufacture of leather and footwear, NIC division 15"),
    ("iip_paper", "sector", "Forest Materials", "Manufacture of paper and paper products, NIC division 17"),
    ("iip_petroleum", "industry", "Petroleum Products", "Refined petroleum products, NIC division 19"),
    ("iip_chemicals", "industry", "Chemicals & Petrochemicals", "Manufacture of chemicals, NIC division 20"),
    ("iip_chemicals", "industry", "Fertilizers & Agrochemicals", "Fertilizers and agrochemicals are in NIC division 20"),
    ("iip_pharma", "industry", "Pharmaceuticals & Biotechnology", "Manufacture of pharmaceuticals, NIC division 21"),
    ("iip_rubber_plastics", "basic_industry", "Tyres & Rubber Products", "Tyres are in NIC division 22"),
    ("iip_rubber_plastics", "basic_industry", "Plastic Products - Industrial", "Plastic products, NIC division 22"),
    ("iip_rubber_plastics", "basic_industry", "Plastic Products - Consumer", "Plastic products, NIC division 22"),
    ("iip_nonmetallic", "sector", "Construction Materials", "Cement, glass and ceramics, NIC division 23"),
    ("iip_basic_metals", "industry", "Ferrous Metals", "Iron and steel, NIC division 24"),
    ("iip_basic_metals", "industry", "Non - Ferrous Metals", "Aluminium, copper and zinc, NIC division 24"),
    ("iip_fabricated_metals", "industry", "Industrial Products", "Fabricated metal products, NIC division 25"),
    ("iip_electronics", "industry", "IT - Hardware", "Computers and electronic products, NIC division 26"),
    ("iip_electronics", "industry", "Telecom - Equipment & Accessories", "Communication equipment, NIC division 26"),
    ("iip_electronics", "basic_industry", "Consumer Electronics", "Consumer electronics, NIC division 26"),
    ("iip_electrical", "industry", "Electrical Equipment", "Manufacture of electrical equipment, NIC division 27"),
    ("iip_machinery", "industry", "Industrial Manufacturing", "Machinery and equipment, NIC division 28"),
    ("iip_machinery", "basic_industry", "Tractors", "Agricultural machinery and tractors, NIC division 28"),
    ("iip_motor_vehicles", "industry", "Automobiles", "Cars and commercial vehicles, NIC division 29"),
    ("iip_motor_vehicles", "industry", "Auto Components", "Parts and accessories for motor vehicles, NIC division 29"),
    ("iip_motor_vehicles", "basic_industry", "Commercial Vehicles", "Commercial vehicles, NIC division 29"),
    ("iip_other_transport", "basic_industry", "2/3 Wheelers", "Motorcycles and scooters, NIC division 30"),
    ("iip_other_transport", "industry", "Aerospace & Defense", "Aircraft, ships and military vehicles, NIC division 30"),
    ("iip_furniture", "basic_industry", "Furniture Home Furnishing", "Manufacture of furniture, NIC division 31"),
    ("cpi_general", "industry", "Banks", "Inflation sets the course of the policy rate, and with it lenders' cost of funds"),
    ("cpi_general", "industry", "Finance", "Inflation sets the course of the policy rate, and with it lenders' cost of funds"),
    ("cpi_food", "sector", "Fast Moving Consumer Goods", "Food prices are both input costs and rural buying power"),
    ("ici_coal", "industry", "Consumable Fuels", "Coal production"),
    ("ici_crude_oil", "industry", "Oil", "Crude oil production"),
    ("ici_natural_gas", "industry", "Oil", "Natural gas production by the explorers"),
    ("ici_natural_gas", "industry", "Gas", "Natural gas supplied to the gas distributors"),
    ("ici_refinery", "industry", "Petroleum Products", "Refinery throughput"),
    ("ici_fertilizers", "industry", "Fertilizers & Agrochemicals", "Fertilizer production"),
    ("ici_steel", "industry", "Ferrous Metals", "Steel production"),
    ("ici_cement", "industry", "Cement & Cement Products", "Cement production"),
    ("ici_electricity", "sector", "Power", "Electricity generation"),
    ("ici_iron_ore", "industry", "Minerals & Mining", "Iron ore production"),
]


def sector_map() -> pd.DataFrame:
    return pd.DataFrame(SECTOR_MAP, columns=["series", "level", "name", "reason"])


# ---------------------------------------------------------------- reading the sources

def _f(x):
    try:
        v = float(str(x).replace(",", "").strip())
    except (TypeError, ValueError):
        return None
    return v if v == v else None


def _month_start(year: int, month: str | int) -> pd.Timestamp:
    m = month if isinstance(month, int) else MONTHS[str(month).strip().lower()]
    return pd.Timestamp(int(year), m, 1)


def mospi_rows(session, path: str, limit: int = PAGE, pages: int | None = None, **params) -> list[dict]:
    """Every row of one API query, page by page (or the first `pages` pages)."""
    out, page = [], 1
    while True:
        r = session.get(MOSPI + path, params={**params, "Format": "JSON", "limit": limit, "page": page},
                        timeout=TIMEOUT, headers=HEADERS)
        r.raise_for_status()
        j = r.json()
        if "data" not in j:
            raise ValueError(f"MoSPI {path}: {str(j)[:200]}")
        out += j["data"] or []
        total = int((j.get("meta_data") or {}).get("totalPages") or 1)
        if page >= total or (pages and page >= pages):
            return out
        page += 1


def iip_points(rows: list[dict], base: str, url: str) -> pd.DataFrame:
    """The kept series from IIP rows of one base."""
    want = {s.pick[base]: s.key for s in SERIES if s.source == "iip" and base in s.pick}
    out = []
    for r in rows:
        k = want.get((r.get("type"), r.get("category"), r.get("sub_category") or ""))
        if k and str(r.get("base_year")) == base:
            out.append({"series": k, "base": base, "period": _month_start(r["year"], r["month"]), "value": _f(r.get("index")),
                        "yoy": _f(r.get("growth_rate")), "unit": "index", "status": None, "source_url": url})
    return _frame(out)


def cpi_points(rows: list[dict], base: str, url: str) -> pd.DataFrame:
    """All India, rural and urban combined."""
    out = []
    for s in SERIES:
        if s.source != "cpi" or base not in s.pick:
            continue
        p = s.pick[base]
        for r in rows:
            if str(r.get("sector")) != "Combined" or str(r.get("state", "All India")) != "All India":
                continue
            if base == "2012":
                hit = (r.get("group"), r.get("subgroup")) == p
            else:
                hit = r.get("division") == p[0] and not r.get("group") and not r.get("class")
            if hit:
                out.append({"series": s.key, "base": base, "period": _month_start(r["year"], r["month"]),
                            "value": _f(r.get("index")), "yoy": _f(r.get("inflation")), "unit": "index",
                            "status": r.get("status") or None, "source_url": url})
    return _frame(out)


def fetch_iip(session, base: str, years: list[int] | None = None) -> pd.DataFrame:
    params = {"base_year": base, "frequency": "Monthly", "type": "All"}
    if years:
        params["year"] = ",".join(map(str, years))
    url = f"{MOSPI}iip/getIIPData?base_year={base}&frequency=Monthly"
    return iip_points(mospi_rows(session, "iip/getIIPData", **params), base, url)


def fetch_cpi(session, base: str, years: list[int] | None = None, months: list[pd.Timestamp] | None = None) -> pd.DataFrame:
    """Base 2012 by year with MoSPI's own filters (All India, combined). Base 2024's endpoint does not apply the
    sector filter, so each month is asked for on its own: its first page lists the All India divisions, rural, urban
    and combined, before any state or item, and a month whose page lacks the general index is an error."""
    if base == "2012":
        path, params = "cpi/getCPIIndex", {"base_year": "2012", "series": "Current", "state_code": "99", "sector_code": "3"}
        if years:
            params["year"] = ",".join(map(str, years))
        return cpi_points(mospi_rows(session, path, **params), base, f"{MOSPI}{path}?base_year=2012")
    path, rows = "cpi/getCPIData", []
    for m in months or []:
        got = mospi_rows(session, path, limit=60, pages=1, base_year=base, series="Current", year=str(m.year), month_code=str(m.month))
        if not got:
            continue                                   # not published yet
        if not any(r.get("division") == "CPI (General)" and r.get("sector") == "Combined" for r in got):
            raise ValueError(f"CPI {base} {m:%b %Y}: the first page has no All India general index")
        rows += got
    return cpi_points(rows, base, f"{MOSPI}{path}?base_year={base}")


def wpi_points(rows: list[dict], series: str, base: str, url: str) -> pd.DataFrame:
    """One WPI series of one base: the index by month, and its change over twelve months against the same base's
    index a year before (in percent, two decimals). The API names the group column `majorgroup` in base 2011-12 and
    `major_group` in 2022-23; only the group's own row (no group, sub-group or item) is kept."""
    pts = {}
    for r in rows:
        if r.get("group") or r.get("item") or r.get("subgroup") or r.get("sub_group"):
            continue
        v = _f(r.get("index_value"))
        if v is not None and str(r.get("base_year")) == base:
            pts[_month_start(r["year"], r["month"])] = v
    out = []
    for p, v in sorted(pts.items()):
        prev = pts.get(p - pd.DateOffset(years=1))
        out.append({"series": series, "base": base, "period": p, "value": v,
                    "yoy": round((v / prev - 1) * 100, 2) if prev else None, "unit": "index", "status": None, "source_url": url})
    return _frame(out)


def fetch_wpi(session, base: str) -> pd.DataFrame:
    path, parts = "wpi/getWpiRecords", []
    for s in SERIES:
        if s.source == "wpi" and base in s.pick:
            rows = mospi_rows(session, path, base_year=base, major_group_code=s.pick[base])
            parts.append(wpi_points(rows, s.key, base, f"{MOSPI}{path}?base_year={base}&major_group_code={s.pick[base]}"))
    parts = [p for p in parts if len(p)]
    return pd.concat(parts, ignore_index=True) if parts else _frame([])


QUARTER_START = {"Q1": 4, "Q2": 7, "Q3": 10, "Q4": 1}


def gdp_points(rows: list[dict], base: str, url: str) -> pd.DataFrame:
    """Quarterly GDP growth: each quarter dated by its first month (Q1 of 2026-27 is Apr 2026), real and nominal."""
    out = []
    for r in rows:
        if str(r.get("base_year")) != base or str(r.get("frequency")) != "Quarterly" or r.get("quarter") not in QUARTER_START:
            continue
        y0 = int(str(r["year"])[:4])
        m = QUARTER_START[r["quarter"]]
        p = pd.Timestamp(y0 + (1 if m == 1 else 0), m, 1)
        for s in SERIES:
            if s.source == "nas" and base in s.pick:
                g = _f(r.get(s.pick[base]))
                if g is not None:
                    out.append({"series": s.key, "base": base, "period": p, "value": None, "yoy": g, "unit": "growth",
                                "status": None, "source_url": url})
    return _frame(out)


def fetch_gdp(session, base: str) -> pd.DataFrame:
    path = "nas/getNASData"
    rows = mospi_rows(session, path, base_year=base, series="Current", frequency_code="Quarterly", indicator_code="22")
    return gdp_points(rows, base, f"{MOSPI}{path}?base_year={base}&series=Current&frequency_code=Quarterly&indicator_code=22")


# --- the core industries workbooks (an .xlsx read with the standard library: zen has no Excel reader)

_NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
_REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"


def _col(ref: str) -> int:
    n = 0
    for ch in re.match(r"[A-Z]+", ref).group(0):
        n = n * 26 + ord(ch) - 64
    return n - 1


def xlsx_sheets(data: bytes) -> dict[str, list[list]]:
    """{sheet name: rows of cell text} from a workbook's bytes."""
    z = zipfile.ZipFile(io.BytesIO(data))
    shared = []
    if "xl/sharedStrings.xml" in z.namelist():
        for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall("m:si", _NS):
            shared.append("".join(t.text or "" for t in si.iter("{%s}t" % _NS["m"])))
    rels = {r.get("Id"): r.get("Target") for r in ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))}
    out = {}
    for s in ET.fromstring(z.read("xl/workbook.xml")).find("m:sheets", _NS):
        t = rels[s.get(_REL)].lstrip("/")
        t = t if t.startswith("xl/") else "xl/" + t
        rows = []
        for row in ET.fromstring(z.read(t)).iter("{%s}row" % _NS["m"]):
            cells = {}
            for c in row.findall("m:c", _NS):
                v = c.find("m:v", _NS)
                if c.get("t") == "s" and v is not None:
                    val = shared[int(v.text)]
                elif c.get("t") == "inlineStr":
                    val = "".join(x.text or "" for x in c.iter("{%s}t" % _NS["m"]))
                else:
                    val = v.text if v is not None else None
                cells[_col(c.get("r"))] = val
            rows.append([cells.get(i) for i in range(max(cells) + 1)] if cells else [])
        out[s.get("name")] = rows
    return out


def _excel_month(x) -> pd.Timestamp | None:
    """A month label: 'Apr-23' as text, or an Excel date serial (the 2011-12 workbook)."""
    s = str(x or "").strip()
    m = re.fullmatch(r"([A-Za-z]{3})-(\d{2})", s)
    if m:
        return pd.Timestamp(datetime.strptime(m.group(1).title() + m.group(2), "%b%y")).normalize().replace(day=1)
    v = _f(s)
    if v is not None and 30000 < v < 60000 and float(v).is_integer():
        d = pd.Timestamp("1899-12-30") + pd.Timedelta(days=int(v))
        return d.replace(day=1)
    return None


def _norm_head(h) -> str:
    s = re.sub(r"\(.*?\)|%|index of|growth of|index|growth rate|overall growth rate", " ", str(h or "").lower())
    return re.sub(r"\s+", " ", s).strip()


def ici_points(data: bytes, base: str, url: str) -> pd.DataFrame:
    """Index and growth for each core industry, month by month, from one workbook."""
    sheets = xlsx_sheets(data)
    want = {s.pick[base]: s.key for s in SERIES if s.source == "ici" and s.pick.get(base)}
    got: dict[tuple, dict] = {}
    for name, field in (("Index", "value"), ("Growth (%)", "yoy")):
        rows = sheets.get(name) or []
        head_at = next((i for i, r in enumerate(rows) if r and str(r[0] or "").strip().lower().startswith("months")), None)
        if head_at is None:
            raise ValueError(f"core industries workbook: no header row in sheet {name}")
        cols = {}
        for j, h in enumerate(rows[head_at][1:], 1):
            # the overall column by its own first word: base 2011-12's "Overall Growth rate" cleans to nothing
            n = "overall" if str(h or "").strip().lower().startswith("overall") else _norm_head(h)
            if n in want:
                cols[j] = want[n]
        if set(cols.values()) != set(want.values()):
            raise ValueError(f"core industries workbook ({base}, {name}): columns {sorted(set(want.values()) - set(cols.values()))} not found")
        for r in rows[head_at + 1:]:
            p = _excel_month(r[0] if r else None)
            if p is None:
                continue
            for j, k in cols.items():
                v = _f(r[j]) if j < len(r) else None
                if v is not None:
                    got.setdefault((k, p), {"series": k, "base": base, "period": p, "value": None, "yoy": None,
                                            "unit": "index", "status": None, "source_url": url})[field] = round(v, 4)
    return _frame(list(got.values()))


_CHAIN = Path(__file__).with_name("certs") / "oea_chain.pem"
_BUNDLE: list[str] = []


def oea_verify() -> str:
    """A CA file for eaindustry.nic.in: certifi's roots plus the two Let's Encrypt certificates the site does not
    send (zen/data/certs/oea_chain.pem). The chain still ends at ISRG Root X1, which certifi already trusts."""
    if not _BUNDLE:
        import tempfile
        import certifi
        p = Path(tempfile.mkdtemp(prefix="zen-ca-")) / "ca.pem"
        p.write_bytes(Path(certifi.where()).read_bytes() + b"\n" + _CHAIN.read_bytes())
        _BUNDLE.append(str(p))
    return _BUNDLE[0]


def oea_get(session, url: str):
    r = session.get(url, timeout=TIMEOUT, headers=HEADERS, verify=oea_verify())
    r.raise_for_status()
    return r


def ici_workbooks(page_html: str) -> dict[str, str]:
    """{base: workbook address} from the download page, the latest workbook of each base."""
    out = {}
    for href in re.findall(r'href="([^"]*Core[ _]Industries[ _](\d{4})[ _-](\d{2})[^"]*\.xlsx)"', page_html, re.I):
        path, y1, y2 = href
        base = f"{y1}-{y2}"
        url = OEA + path.lstrip("/").replace(" ", "%20")
        if base not in out or url > out[base]:
            out[base] = url
    return out


def ici_latest_release(page_html: str) -> tuple[str, date] | None:
    """The current press release named on the download page and the date in its name."""
    m = re.findall(r'href="([^"]*Press_Release_ICI_(\d{8})\.pdf)"', page_html, re.I)
    if not m:
        return None
    path, d = max(m, key=lambda x: x[1])
    return OEA + path.lstrip("/"), datetime.strptime(d, "%Y%m%d").date()


def ici_archive(page_html: str) -> list[tuple[pd.Timestamp, str]]:
    """(month of data, press release address) for every release in the archive."""
    out = set()
    for path, y, m in re.findall(r'href="([^"]*IPR_(\d{4})_(\d{2})\.pdf)"', page_html, re.I):
        out.add((pd.Timestamp(int(y), int(m), 1), OEA + path.lstrip("/")))
    return sorted(out)


_EMBARGO = re.compile(r"till\s+\d{1,2}[.:]\d{2}\s*[AP]\.?M\.?\s*(?:today\s*,?\s*i\.?\s*e\.?\s*|of\s+)?(\d{1,2})(?:st|nd|rd|th)?\s+([A-Za-z]+),?\s+(\d{4})", re.I)
_DATED = re.compile(r"Dated\s*:?\s*([A-Za-z]+)\s+(\d{1,2})(?:st|nd|rd|th)?\s*,?\s*(\d{4})", re.I)
_FOR = re.compile(r"FOR\s+(?:THE\s+MONTH\s+OF\s+)?([A-Z]+)\s*,?\s*(\d{4})", re.I)


def ici_release_date(text: str) -> date | None:
    """The release date a core industries press release states, by its embargo line or its date line."""
    t = re.sub(r"\s+", " ", text or "")
    for rx, order in ((_EMBARGO, "dmy"), (_DATED, "mdy")):
        m = rx.search(t)
        if m:
            a, b, y = m.groups()
            day, mon = (a, b) if order == "dmy" else (b, a)
            mo = MONTHS.get(mon.lower())
            if mo:
                try:
                    return date(int(y), mo, int(day))
                except ValueError:
                    return None
    return None


def pdf_text(data: bytes, pages: int = 1) -> str:
    from pdfminer.high_level import extract_text
    return extract_text(io.BytesIO(data), maxpages=pages)


# ---------------------------------------------------------------- release dates

class Calendar:
    """Working days: weekdays NSE traded. Past the last known session, every weekday counts."""

    def __init__(self, sessions):
        s = pd.DatetimeIndex(pd.to_datetime(list(sessions))).normalize().unique().sort_values()
        self.days = set(s.date)
        self.last = s[-1].date() if len(s) else date(1900, 1, 1)
        self.first = s[0].date() if len(s) else date(1900, 1, 1)

    def working(self, d: date) -> bool:
        if d.weekday() >= 5:
            return False
        if self.first <= d <= self.last:
            return d in self.days
        return True

    def back(self, d: date) -> date:
        while not self.working(d):
            d -= timedelta(days=1)
        return d

    def fwd(self, d: date) -> date:
        while not self.working(d):
            d += timedelta(days=1)
        return d


IIP_MOVED = {pd.Timestamp(2025, 10, 1): date(2025, 12, 1), pd.Timestamp(2026, 4, 1): date(2026, 6, 1)}
CPI_MOVED: dict = {}
UNDATED = (pd.Timestamp(2020, 2, 1), pd.Timestamp(2020, 6, 1))     # lockdown months: no date claimed
NEW_IIP_RULE = pd.Timestamp(2025, 3, 1)


def _next_month(p: pd.Timestamp, k: int = 1) -> pd.Timestamp:
    return (p + pd.DateOffset(months=k)).normalize().replace(day=1)


def calendar_release(series: str, period: pd.Timestamp, cal: Calendar) -> date | None:
    """The scheduled release date of a month's figure, by the rules above (None where no rule holds)."""
    period = pd.Timestamp(period).replace(day=1)
    if UNDATED[0] <= period <= UNDATED[1]:
        return None
    src = BY_KEY[series].source
    if src == "iip":
        if period in IIP_MOVED:
            return IIP_MOVED[period]
        if period < NEW_IIP_RULE:
            n = _next_month(period, 2)
            return cal.back(date(n.year, n.month, 12))
        n = _next_month(period, 1)
        return cal.fwd(date(n.year, n.month, 28))
    if src == "cpi":
        if period in CPI_MOVED:
            return CPI_MOVED[period]
        n = _next_month(period, 1)
        return cal.fwd(date(n.year, n.month, 12))
    if src == "wpi":
        n = _next_month(period, 1)
        return cal.fwd(date(n.year, n.month, 14))
    if src == "nas":
        n = _next_month(period, 5)                       # the first day of the month after the release month
        return cal.back(date(n.year, n.month, 1) - timedelta(days=1))
    return None


def nse_sessions(root: Path = Path(".")) -> pd.DatetimeIndex:
    """NSE's sessions, from the index archive."""
    import glob
    days = set()
    for f in glob.glob(str(root / "data" / "indices" / "**" / "*.parquet"), recursive=True):
        try:
            d = pd.read_parquet(f, columns=["date"])
        except Exception:                       # noqa: BLE001 - a file without dates adds none
            continue
        days.update(pd.to_datetime(d["date"]).dt.normalize())
    return pd.DatetimeIndex(sorted(days))


# ---------------------------------------------------------------- the store

def _frame(rows: list[dict]) -> pd.DataFrame:
    df = pd.DataFrame(rows, columns=["series", "base", "period", "value", "yoy", "unit", "status", "source_url"])
    if len(df):
        df["period"] = pd.to_datetime(df["period"])
        df = df[df["value"].notna() | df["yoy"].notna()]
    return df.reset_index(drop=True)


def path_of(series: str, root: Path = Path(".")) -> Path:
    return root / DIR / f"{series}.parquet"


def load(series: str, root: Path = Path(".")) -> pd.DataFrame:
    p = path_of(series, root)
    if not p.exists():
        return pd.DataFrame(columns=COLUMNS)
    return pd.read_parquet(p)


def load_all(root: Path = Path(".")) -> pd.DataFrame:
    frames = [load(s.key, root) for s in SERIES if path_of(s.key, root).exists()]
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=COLUMNS)


def _same(a, b) -> bool:
    if a is None or b is None or (isinstance(a, float) and a != a) or (isinstance(b, float) and b != b):
        return (a is None or a != a) == (b is None or b != b)
    return abs(float(a) - float(b)) < 1e-9


def merge(stored: pd.DataFrame, fresh: pd.DataFrame, seen: datetime, release_of, backfill: bool = False) -> pd.DataFrame:
    """The rows to add: months not stored yet, and months whose value or growth now differs from the latest
    stored revision. `release_of(series, period)` gives (date, basis) or (None, basis). Nothing stored changes."""
    seen = pd.Timestamp(seen).tz_convert("UTC") if pd.Timestamp(seen).tzinfo else pd.Timestamp(seen).tz_localize("UTC")
    today = seen.date()
    latest = {}
    if len(stored):
        st = stored.sort_values("revision")
        for r in st.itertuples(index=False):
            latest[(r.series, r.base, pd.Timestamp(r.period))] = r
    add = []
    for r in fresh.itertuples(index=False):
        k = (r.series, r.base, pd.Timestamp(r.period))
        old = latest.get(k)
        if old is None:
            d, basis = release_of(r.series, k[2])
            if not backfill and (d is None or not (d <= today <= d + timedelta(days=RELEASE_SLACK))):
                if d is None or d > today or today > d + timedelta(days=RELEASE_SLACK):
                    d, basis = today, "first seen by zen"
            add.append({**r._asdict(), "release_date": d, "release_basis": basis, "seen_at": seen, "revision": 0})
        elif not (_same(old.value, r.value) and _same(old.yoy, r.yoy)):
            add.append({**r._asdict(), "release_date": today, "release_basis": "revision first seen by zen",
                        "seen_at": seen, "revision": int(old.revision) + 1})
    out = pd.DataFrame(add, columns=COLUMNS)
    if len(out):
        out["period"] = pd.to_datetime(out["period"])
        out["release_date"] = pd.to_datetime(out["release_date"])
    return out


def append(series: str, rows: pd.DataFrame, root: Path = Path(".")) -> int:
    """Add rows to a series' file. Rows already there are kept byte for byte."""
    if rows.empty:
        return 0
    old = load(series, root)
    new = pd.concat([old, rows[COLUMNS]], ignore_index=True) if len(old) else rows[COLUMNS].copy()
    key = ["base", "period", "revision"]
    if new.duplicated(key).any():
        raise ValueError(f"{series}: a revision would be stored twice")
    new = new.sort_values(["base", "period", "revision"]).reset_index(drop=True)
    for c in ("value", "yoy"):
        new[c] = new[c].astype(float)
    new["revision"] = new["revision"].astype(int)
    new["period"] = pd.to_datetime(new["period"])
    new["release_date"] = pd.to_datetime(new["release_date"])
    new["seen_at"] = pd.to_datetime(new["seen_at"], utc=True)
    p = path_of(series, root)
    p.parent.mkdir(parents=True, exist_ok=True)
    new.to_parquet(p, index=False)
    return len(rows)


def as_of(df: pd.DataFrame, when) -> pd.DataFrame:
    """Each (series, base, month) as it stood at the end of `when`: the latest revision public by then."""
    if df.empty:
        return df
    when = pd.Timestamp(when).normalize()
    d = df[pd.to_datetime(df["release_date"]).notna() & (pd.to_datetime(df["release_date"]) <= when)]
    return d.sort_values("revision").drop_duplicates(["series", "base", "period"], keep="last").reset_index(drop=True)


def current(df: pd.DataFrame) -> pd.DataFrame:
    """Each series in its latest base, latest revision of every month (for the pages)."""
    if df.empty:
        return df
    last = df.sort_values("revision").drop_duplicates(["series", "base", "period"], keep="last")
    newest = last.groupby("series")["base"].max()
    return last[last["base"] == last["series"].map(newest)].sort_values(["series", "period"]).reset_index(drop=True)


def first_releases(df: pd.DataFrame) -> pd.DataFrame:
    """Each series' months as first published: for each month, the base of its earliest release date
    (a month published in an old base and later restated in a new one keeps the old base's release)."""
    if df.empty:
        return df
    d = df[pd.to_datetime(df["release_date"]).notna()].sort_values(["release_date", "revision"])
    d = d[d["revision"] == d.groupby(["series", "base", "period"])["revision"].transform("min")]
    return d.drop_duplicates(["series", "period"], keep="first").sort_values(["series", "period"]).reset_index(drop=True)
