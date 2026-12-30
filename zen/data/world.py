"""Every country's economy, and India's trade with each, into data/world. Research data: no strategy reads it.

Sources, all public and read without a key:
  weo           IMF World Economic Outlook (api.imf.org SDMX, IMF.RES/WEO), annual from 1980 with the IMF's own projections.
                A year's figure is the edition's; `edition` in meta.json names it. IMF data may be reused with the IMF named.
  cpi, fx       IMF Consumer Price Index (change over a year, monthly) and Exchange Rates (local currency for one US dollar,
                monthly average); the euro area (EMU) with its harmonised index. The IMF's file has held a period that had not happened yet (Zimbabwe, March 2027, seen on
                29 Dec 2026): a period after the current month is dropped.
  trade_month   IMF International Trade in Goods by partner: India's exports (free on board) and imports (cost, insurance and
                freight) by partner and month, US dollars, as India reports them.
  policy        BIS central bank policy rates, from the daily bulk file, kept as the days on which a rate changed, with the last
                day the BIS had a figure for (a bank that stopped setting a rate stays at its last day). The BIS named.
  wb, countries World Bank World Development Indicators, annual from 2010, and its list of countries (CC BY 4.0).
  trade_goods   CEPII BACI (HS 2022, Etalab Open Licence 2.0): India's trade by partner and four-digit heading, US$ thousand, and
                for exports the partner's imports of that heading from everyone (`world`). BACI reconciles what the two sides
                report, so its totals differ from trade_month's where goods pass through a port of transit (the Netherlands):
                it is used for what the goods are, not for how much. It files Taiwan as "Other Asia, nes" (S19).
  trade_share   CEPII BACI in its longer edition (HS 2012, from 2012): for each partner and four-digit heading India has sold at
                least SHARE_FLOOR of in some year, India's sales and the partner's imports from everyone, every year, so that a
                rise in exports can be split into a larger market and a larger share of it.
  trade_rivals  The same edition: what each country sold of each heading to all countries but India (WLD is everyone), those
                with RIVAL or more of the heading, and India whatever its share.

A store is rewritten only when what it holds changed. A read that comes back much smaller than the store is refused.
"""
from __future__ import annotations

import io
import json
import re
import zipfile
from datetime import date
from pathlib import Path

import pandas as pd

DIR = Path("data/world")
TIMEOUT = 120
BROWSER = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"}
CSV = {**BROWSER, "Accept": "application/vnd.sdmx.data+csv;version=1.0.0"}
IMF = "https://api.imf.org/external/sdmx/2.1/data"

WEO = ["NGDP_RPCH", "PCPIPCH", "BCA_NGDPD", "NGDPD", "NGDPDPC", "PPPPC", "PPPSH", "LP", "LUR", "GGXWDG_NGDP", "GGXCNL_NGDP", "NID_NGDP",
       "NGSD_NGDP", "TXG_RPCH", "TMG_RPCH"]
WB = {"NE.EXP.GNFS.ZS": "exports_gdp", "NE.IMP.GNFS.ZS": "imports_gdp", "FI.RES.TOTL.CD": "reserves_usd", "FI.RES.TOTL.MO": "reserves_months",
      "BX.KLT.DINV.WD.GD.ZS": "fdi_gdp", "NV.IND.MANF.ZS": "manufacturing_gdp", "FS.AST.PRVT.GD.ZS": "credit_gdp",
      "CM.MKT.LCAP.GD.ZS": "market_cap_gdp", "SP.URB.TOTL.IN.ZS": "urban", "SP.POP.65UP.TO.ZS": "over65", "SL.UEM.TOTL.ZS": "unemployment",
      "SP.POP.TOTL": "population"}
WB_API = "https://api.worldbank.org/v2"
BIS_POLICY = "https://data.bis.org/static/bulk/WS_CBPOL_csv_flat.zip"
BACI = "https://www.cepii.fr/DATA_DOWNLOAD/baci/data/BACI_HS22_V{v}.zip"
BACI_LONG = "https://www.cepii.fr/DATA_DOWNLOAD/baci/data/BACI_HS12_V{v}.zip"
SHARE_FLOOR, RIVAL = 1000.0, 0.01                              # US$ thousand in some year; a share of the heading's world trade
INDIA = 699                                                    # India's code in BACI
IMF_CODES = {"KOS": "XKX", "WBG": "PSE", "G163": "EMU"}        # the IMF's own codes, as the World Bank's; the euro area
BACI_CODES = {"S19": "TWN"}
FLOOR = 100.0                                                  # US$ thousand: a heading below it with a partner in a year is left out
KEYS = {"countries": ["iso3"], "weo": ["country", "indicator", "year"], "cpi": ["country", "period"], "fx": ["country", "period"],
        "policy": ["country", "date"], "wb": ["country", "indicator", "year"], "trade_month": ["partner", "period"],
        "trade_goods": ["year", "flow", "partner", "hs4"], "trade_share": ["year", "partner", "hs4"], "trade_rivals": ["year", "hs4", "exporter"]}
START = 2010


def is_country(code) -> bool:
    """An ISO alpha-3 code, not one of the IMF's groups (G001, GX123, TX799)."""
    return isinstance(code, str) and re.fullmatch(r"[A-Z]{3}", code) is not None


def _imf(text: str, need: set[str]) -> pd.DataFrame:
    df = pd.read_csv(io.StringIO(text), low_memory=False)
    if not need <= set(df.columns):
        raise ValueError(f"IMF answer lacks {sorted(need - set(df.columns))}")
    df["OBS_VALUE"] = pd.to_numeric(df["OBS_VALUE"], errors="coerce")
    df = df[df["OBS_VALUE"].notna()]
    df = df.assign(COUNTRY=df["COUNTRY"].replace(IMF_CODES))
    return df


def month(s: pd.Series) -> pd.Series:
    """2026-M11 -> 2026-11."""
    return s.astype(str).str.replace("-M", "-", regex=False)


def weo_points(text: str) -> pd.DataFrame:
    df = _imf(text, {"COUNTRY", "INDICATOR", "TIME_PERIOD", "OBS_VALUE"})
    df = df[(df["COUNTRY"].map(is_country) | (df["COUNTRY"] == "G001")) & df["INDICATOR"].isin(WEO)]
    out = pd.DataFrame({"country": df["COUNTRY"].replace({"G001": "WLD"}), "indicator": df["INDICATOR"], "year": df["TIME_PERIOD"].astype(int),
                        "value": df["OBS_VALUE"].astype(float)})
    return tidy("weo", out)


def monthly_points(name: str, text: str, today: date) -> pd.DataFrame:
    df = _imf(text, {"COUNTRY", "TIME_PERIOD", "OBS_VALUE"})
    out = pd.DataFrame({"country": df["COUNTRY"], "period": month(df["TIME_PERIOD"]), "value": df["OBS_VALUE"].astype(float)})
    out = out[out["country"].map(is_country) & (out["period"] <= f"{today:%Y-%m}")]
    if name == "fx":
        out = out[out["value"] > 0]
    return tidy(name, out)


def trade_points(exports: str, imports: str, today: date) -> pd.DataFrame:
    parts = []
    for col, text in (("exports", exports), ("imports", imports)):
        df = _imf(text, {"COUNTERPART_COUNTRY", "TIME_PERIOD", "OBS_VALUE"})
        p = df["COUNTERPART_COUNTRY"].replace(IMF_CODES)
        x = pd.DataFrame({"partner": p.replace({"G001": "WLD"}), "period": month(df["TIME_PERIOD"]), col: df["OBS_VALUE"].astype(float)})
        x = x[(x["partner"].map(is_country)) & (x["period"] <= f"{today:%Y-%m}")]
        parts.append(x.set_index(["partner", "period"])[col])
    return tidy("trade_month", pd.concat(parts, axis=1).reset_index())


def policy_points(data: bytes) -> tuple[pd.DataFrame, dict]:
    """The days on which each bank's rate changed since 2000, and the last day the BIS holds for each."""
    z = zipfile.ZipFile(io.BytesIO(data))
    df = pd.read_csv(z.open(z.namelist()[0]), dtype=str, usecols=lambda c: c.split(":")[0] in ("FREQ", "REF_AREA", "TIME_PERIOD", "OBS_VALUE"))
    df.columns = [c.split(":")[0] for c in df.columns]
    df = df[df["FREQ"].str.startswith("D")]
    df = df.assign(country=df["REF_AREA"].str.split(":").str[0].str.strip(), value=pd.to_numeric(df["OBS_VALUE"], errors="coerce"))
    df = df[df["value"].notna() & (df["TIME_PERIOD"] >= "2000-01-01")].sort_values(["country", "TIME_PERIOD"])
    last = df.groupby("country")["TIME_PERIOD"].max().to_dict()
    moved = df[df["value"] != df.groupby("country")["value"].shift()]
    out = pd.DataFrame({"country": moved["country"], "date": moved["TIME_PERIOD"], "rate": moved["value"]})
    return tidy("policy", out), last


def wb_countries(rows: list[dict]) -> pd.DataFrame:
    keep = [r for r in rows if (r.get("region") or {}).get("value") not in (None, "Aggregates")]
    num = lambda v: float(v) if v not in (None, "") else None      # noqa: E731
    return tidy("countries", pd.DataFrame([{"iso3": r["id"], "iso2": r["iso2Code"], "name": r["name"].strip(), "region": r["region"]["value"].strip(),
                                            "income": (r.get("incomeLevel") or {}).get("value"), "capital": r.get("capitalCity") or None,
                                            "lat": num(r.get("latitude")), "lon": num(r.get("longitude"))} for r in keep]))


def wb_points(code: str, rows: list[dict], known: set[str]) -> pd.DataFrame:
    out = [{"country": r["countryiso3code"], "indicator": WB[code], "year": int(r["date"]), "value": float(r["value"])}
           for r in rows if r.get("value") is not None and r.get("countryiso3code") in known]
    return pd.DataFrame(out, columns=["country", "indicator", "year", "value"])


def baci_points(path, chunk: int = 2_000_000) -> pd.DataFrame:
    """India's trade by partner and four-digit heading from a BACI zip, US$ thousand; for exports also the partner's imports of
    the heading from every country."""
    z = zipfile.ZipFile(path)
    names = z.namelist()
    codes = pd.read_csv(z.open(next(n for n in names if n.startswith("country_codes"))), encoding="utf-8")
    iso = codes.set_index("country_code")["country_iso3"].replace(BACI_CODES).to_dict()
    out = []
    for n in sorted(x for x in names if re.match(r"BACI_HS\d\d_Y\d{4}_", x)):
        year = int(re.search(r"_Y(\d{4})_", n).group(1))
        ex, im, tot = [], [], []
        for c in pd.read_csv(z.open(n), usecols=["i", "j", "k", "v"], dtype={"i": "int32", "j": "int32", "k": str, "v": "float64"}, chunksize=chunk):
            c["h"] = c["k"].str.zfill(6).str[:4]
            ex.append(c[c["i"] == INDIA].groupby(["j", "h"])["v"].sum())
            im.append(c[c["j"] == INDIA].groupby(["i", "h"])["v"].sum())
            tot.append(c.groupby(["j", "h"])["v"].sum())
        add = lambda p: pd.concat(p).groupby(level=[0, 1]).sum()      # noqa: E731
        x, m, w = add(ex), add(im), add(tot)
        x = pd.DataFrame({"value": x, "world": w.reindex(x.index)}).assign(flow="exports")
        m = pd.DataFrame({"value": m}).assign(flow="imports", world=float("nan"))
        both = pd.concat([x, m])
        both.index.names = ["p", "hs4"]
        both = both.reset_index()
        both["partner"], both["year"] = both["p"].map(iso), year
        out.append(both[both["value"] >= FLOOR])
    d = pd.concat(out)
    return tidy("trade_goods", d[d["partner"].map(is_country)][["year", "flow", "partner", "hs4", "value", "world"]].round({"value": 1, "world": 1}))


def share_points(path, chunk: int = 2_000_000) -> tuple[pd.DataFrame, pd.DataFrame]:
    """India's sales against each partner's imports from everyone, and who else sells each heading, from a BACI zip."""
    z = zipfile.ZipFile(path)
    names = z.namelist()
    codes = pd.read_csv(z.open(next(n for n in names if n.startswith("country_codes"))), encoding="utf-8")
    iso = codes.set_index("country_code")["country_iso3"].replace(BACI_CODES).to_dict()
    add = lambda p: pd.concat(p).groupby(level=[0, 1]).sum()      # noqa: E731
    cells, rivals = [], []
    for n in sorted(x for x in names if re.match(r"BACI_HS\d\d_Y\d{4}_", x)):
        year = int(re.search(r"_Y(\d{4})_", n).group(1))
        ind, tot, sold = [], [], []
        for c in pd.read_csv(z.open(n), usecols=["i", "j", "k", "v"], dtype={"i": "int32", "j": "int32", "k": str, "v": "float64"}, chunksize=chunk):
            c["h"] = c["k"].str.zfill(6).str[:4]
            c = c[c["j"] != INDIA]
            ind.append(c[c["i"] == INDIA].groupby(["j", "h"])["v"].sum())
            tot.append(c.groupby(["j", "h"])["v"].sum())
            sold.append(c.groupby(["i", "h"])["v"].sum())
        x, w, s = add(ind), add(tot), add(sold)
        t = pd.DataFrame({"value": x.reindex(w.index).fillna(0.0), "world": w})
        t.index.names = ["p", "hs4"]
        cells.append(t.reset_index().assign(year=year))
        whole = s.groupby(level=1).sum()
        s = s.rename("value").rename_axis(["p", "hs4"]).reset_index()
        s = s[(s["value"] >= RIVAL * s["hs4"].map(whole)) | (s["p"] == INDIA)]
        s["exporter"] = s["p"].map(iso)
        rivals.append(pd.concat([s[["hs4", "exporter", "value"]], whole.rename("value").rename_axis("hs4").reset_index().assign(exporter="WLD")]).assign(year=year))
    d = pd.concat(cells, ignore_index=True)
    top = d.groupby(["p", "hs4"])["value"].transform("max")
    d = d[top >= SHARE_FLOOR]
    d = d.assign(partner=d["p"].map(iso))
    r = pd.concat(rivals, ignore_index=True)
    return (tidy("trade_share", d[d["partner"].map(is_country)][["year", "partner", "hs4", "value", "world"]].round({"value": 1, "world": 1})),
            tidy("trade_rivals", r[r["exporter"].map(is_country)][["year", "hs4", "exporter", "value"]].round({"value": 1})))


def tidy(name: str, df: pd.DataFrame) -> pd.DataFrame:
    k = KEYS[name]
    if df.duplicated(k).any():
        raise ValueError(f"{name}: {int(df.duplicated(k).sum())} repeated keys")
    return df.sort_values(k).reset_index(drop=True)


# ---------------------------------------------------------------- the stores

def path(name: str, root: Path = Path(".")) -> Path:
    return root / DIR / f"{name}.parquet"


def load(name: str, root: Path = Path(".")) -> pd.DataFrame | None:
    p = path(name, root)
    return pd.read_parquet(p) if p.exists() else None


def save(name: str, fresh: pd.DataFrame, root: Path = Path("."), floor: float = 0.8) -> bool:
    """Write `fresh` if it differs from the store. True when written; refused (ValueError) when it holds under `floor` of the store's rows."""
    old = load(name, root)
    if fresh.empty or (old is not None and len(fresh) < floor * len(old)):
        raise ValueError(f"{name}: {len(fresh)} rows against {0 if old is None else len(old)} stored, refused")
    if old is not None and list(old.columns) == list(fresh.columns) and old.reset_index(drop=True).equals(fresh.reset_index(drop=True).astype(old.dtypes.to_dict())):
        return False
    p = path(name, root)
    p.parent.mkdir(parents=True, exist_ok=True)
    fresh.to_parquet(p, index=False)
    return True


def meta(root: Path = Path(".")) -> dict:
    p = root / DIR / "meta.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def save_meta(m: dict, root: Path = Path(".")) -> None:
    p = root / DIR / "meta.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(m, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")


# ---------------------------------------------------------------- the sources

def _get(session, url: str, headers=BROWSER, **kw):
    r = session.get(url, timeout=TIMEOUT, headers=headers, **kw)
    r.raise_for_status()
    return r


def fetch_weo(session) -> pd.DataFrame:
    return weo_points(_get(session, f"{IMF}/IMF.RES,WEO/.{'+'.join(WEO)}.A?startPeriod=1980&detail=dataonly", CSV).text)


def weo_edition(session) -> str | None:
    """The publication date of the edition served now (YYYY-MM-DD)."""
    df = pd.read_csv(io.StringIO(_get(session, f"{IMF}/IMF.RES,WEO/G001.NGDP_RPCH.A?startPeriod=2024", CSV).text))
    v = df["PUBLICATION_DATE"].dropna() if "PUBLICATION_DATE" in df else pd.Series(dtype=str)
    return str(v.iloc[0])[:10] if len(v) else None


def fetch_monthly(session, name: str, today: date) -> pd.DataFrame:
    key = {"cpi": "CPI/.CPI._T.YOY_PCH_PA_PT.M", "fx": "ER/.XDC_USD.PA_RT.M"}[name]
    d = monthly_points(name, _get(session, f"{IMF}/IMF.STA,{key}?startPeriod={START}-01&detail=dataonly", CSV).text, today)
    if name == "cpi" and not (d["country"] == "EMU").any():          # the euro area has only the harmonised index
        e = _get(session, f"{IMF}/IMF.STA,CPI/G163.HICP._T.YOY_PCH_PA_PT.M?startPeriod={START}-01&detail=dataonly", CSV).text
        d = tidy(name, pd.concat([d, monthly_points(name, e, today)], ignore_index=True))
    return d


def fetch_trade(session, today: date) -> pd.DataFrame:
    one = lambda k: _get(session, f"{IMF}/IMF.STA,IMTS/IND.{k}..M?startPeriod={START}-01&detail=dataonly", CSV).text      # noqa: E731
    return trade_points(one("XG_FOB_USD"), one("MG_CIF_USD"), today)


def fetch_policy(session) -> tuple[pd.DataFrame, dict]:
    return policy_points(_get(session, BIS_POLICY).content)


def fetch_countries(session) -> pd.DataFrame:
    return wb_countries(_get(session, f"{WB_API}/country?format=json&per_page=400").json()[1])


def fetch_wb(session, known: set[str], this_year: int) -> pd.DataFrame:
    parts = [wb_points(c, _get(session, f"{WB_API}/country/all/indicator/{c}?format=json&per_page=20000&date={START}:{this_year}").json()[1] or [], known) for c in WB]
    return tidy("wb", pd.concat(parts, ignore_index=True))


def baci_newest(session, today: date) -> str | None:
    """The newest BACI release on CEPII's site (one each January): "202601"."""
    for y in (today.year, today.year - 1):
        if session.head(BACI.format(v=f"{y}01"), timeout=60, headers=BROWSER, allow_redirects=True).status_code == 200:
            return f"{y}01"
    return None
