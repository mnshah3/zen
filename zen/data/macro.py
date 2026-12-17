"""India's macro series, kept point in time: the policy rate and RBI's decisions, the rupee, government bonds
(the owner, 16 Dec 2026: "how rupee appreciation depreciation, currency, bond rates, repo rates, cuts, hikes, how
they relate to stock market"). Research data: no strategy reads it.

SOURCES KEPT, AS CHECKED ON 16-17 DEC 2026 (free, no login, no key, an ordinary HTTP client)
  policy_rate   BIS central bank policy rates (stats.bis.org, dataflow WS_CBPOL, key D.IN), daily, CSV. For India,
                BIS's own note: "from 3 Apr 2001 onwards: official repo overnight rate", the bank rate before; only
                the repo era is kept. BIS dates a change by the day it took effect and runs about two months behind
                (19 Oct 2026 was its latest day on 16 Dec), so RBI's decisions below carry the rate past it.
  fx            The rupee and the main currencies, daily, from two central banks:
                - the Federal Reserve's H.10 release (federalreserve.gov Data Download Program, CSV): rupees per US
                  dollar, US dollars per euro and per pound, yen per dollar, the noon buying rates in New York, from
                  Feb 2000 (FRED's DEXINUS is the same series). H.10 comes out weekly, on Monday for the week before.
                - the ECB's euro reference rates (data-api.ecb.europa.eu, EXR): rupees, dollars, pounds and yen per
                  euro at 14:15 CET, from Jan 1999 (the rupee from 13 Jan 2000), published the same afternoon. Rupees
                  per dollar from the ECB is a cross of its two rates, made in the research layer, not stored.

  gsec          NSE's government bond indices from NSE's daily index file (ind_close_all, the file zen.data.indices
                reads), from late 2015: the Nifty 10 yr Benchmark G-Sec (total return, and its clean price), the
                composite G-sec index and the 4-8, 8-13, 11-15 and 15-plus year indices. They are price levels, not
                yields: a fall in the clean price index is a rise in the 10-year yield. Published each evening.
                India's 10-year yield itself is kept by zen-portfolios as FRED's monthly INDIRLTLT01STM (OECD); no
                free official source gives it daily as a file (see below).

NOT USED, AND WHY (checked 16-17 Dec 2026)
  FBIL (fbil.org.in), the official rupee reference rates from Jul 2018 and the G-sec par yields: shown only through
      the site's own pages (a script application that loads Google reCAPTCHA); FBIL offers no public file or
      documented interface, so nothing is read from it.
  CCIL (ccilindia.com), tenor-wise indicative G-sec yields: its Data & Statistics section needs a sign-in to
      download, and its terms of use (5.2) forbid copying or scraping content not offered as a download.
  RBI DBIE (data.rbi.org.in): an interactive portal with no documented public download interface.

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


# ---------------------------------------------------------------- RBI's decisions, from its own press releases
#
# THE DECISIONS. Every policy statement since Apr 2001 is a decision, a hold when the rate did not move, and every
# move between statements is one too. They come from RBI's press release archive (rbi.org.in, one page a month),
# read by fixed rules on the release titles:
#   mpc        "Resolution of the Monetary Policy Committee" (from Oct 2016, the off-cycle meetings of Mar 2020,
#              May 2020 and May 2022 included)
#   review     the scheduled statements before the MPC: the annual policy, the mid-term and quarter reviews, the
#              mid-quarter reviews (from Sep 2010) and the bi-monthly statements (Apr 2014 to Aug 2016)
#   unscheduled a move between statements, the release whose title says RBI raised or cut the repo or its policy
#              rates, or announced monetary policy measures
# Notices that a statement will come out on a later day, "highlights", "macroeconomic and monetary developments"
# and the minutes are not decisions. Statements on the same day are one decision.
#
# THE RATE. The rate before and after each decision is BIS's repo series: a statement claims a change that took
# effect within MOVE_DAYS after it; a change no statement claims is an unscheduled move, dated by the latest
# matching release up to MATCH_DAYS before the change took effect (or, with none, by that day). Past BIS's last day,
# the rate is read from the MPC resolution's own sentence ("... the policy repo rate ... to 6.00 per cent"). Where
# both exist, the resolution's rate is checked against BIS's.
#
# THE STANCE. From Oct 2016, the stance the resolution names, one of STANCES, read from its stance sentence
# ("decided to retain the stance of calibrated tightening"; for "change the stance from X to Y", Y). Before the MPC,
# RBI named no stance in this form and none is given.
#
# THE TIME. Every scheduled statement and MPC resolution was released during NSE's session (from 11 am to 2.30 pm
# over the years), so its first session to react is the same day. An unscheduled release states no time: on a day
# NSE did not trade, the first session is the next one; on a trading day it is not known whether the market had it,
# and in_session is left empty.

RBI_ARCHIVE = "https://rbi.org.in/Scripts/BS_PressReleaseDisplay.aspx"
RBI_RELEASE = "https://www.rbi.org.in/Scripts/BS_PressReleaseDisplay.aspx?prid={prid}"
MOVE_DAYS = 3                   # a statement's change takes effect the same day or within this many days
MATCH_DAYS = 7                  # an unscheduled move's release, up to this many days before it took effect
STANCES = ["withdrawal of accommodation", "calibrated tightening", "accommodative", "neutral"]
DECISION_COLUMNS = ["date", "kind", "action", "bp", "rate", "prev_rate", "effective", "stance", "stance_change",
                    "in_session", "title", "prid", "url", "rate_source", "seen_at", "revision"]

import re  # noqa: E402

_MPC = re.compile(r"resolution of the monetary policy committee", re.I)
_REVIEW = re.compile(r"bi-monthly monetary policy statement|mid-quarter monetary policy review|"
                     r"\b(first|second|third)\s+quarter(ly)?\s+review|mid\s*-?\s*term\s+review|"
                     r"annual (monetary and credit )?policy|monetary (and credit )?policy for the (year|first half)|"
                     r"monetary policy statement", re.I)
_UNSCHED = re.compile(r"\b(increases?|hikes?|raises?|cuts?|reduces?|reduction in|change in|revises?|revision in)\b"
                      r"[^:]{0,60}?\b(repo|policy rates?|interest rates?|bank rate)\b|monetary policy (and liquidity management )?measures", re.I)
_NOT = re.compile(r"\bon (the )?(website|rbi website)|\bon (mon|tues|wednes|thurs|fri|satur)day|"
                  r"\bon (january|february|march|april|may|june|july|august|september|october|november|december)\s+\d|"
                  r"\bon \d{1,2}(st|nd|rd|th)? (january|february|march|april|may|june|july|august|september|october|november|december)|"
                  r"highlights|macroeconomic and monetary developments|minutes|transcript|working paper|study|lecture|"
                  r"report|survey|conference|nre|fcnr|deposits|draft|guidelines|operations on|\bschedule|dates? of|"
                  r"special fixed|results|auction|reporting friday|no (immediate )?(bank )?rate cut|no repo rate cut|"
                  r"telecast|window|meeting of the monetary policy committee for", re.I)
MPC_FROM = pd.Timestamp(2016, 10, 1)    # from the first MPC meeting, its resolutions are the decisions
NOTICE_DAYS = 45                        # a review title followed by one of the same type this soon was its notice


def review_type(title: str) -> str | None:
    t = str(title or "").lower()
    for k, rx in (("mid-quarter", r"mid-quarter"), ("mid-term", r"mid\s*-?\s*term"), ("bi-monthly", r"bi-monthly"),
                  ("quarter", r"quarter(ly)? review"), ("annual", r"annual|for the year|policy statement")):
        if re.search(rx, t):
            return k
    return None


def title_kind(title: str) -> str | None:
    """mpc, review, unscheduled or None for a press release title."""
    t = " ".join(str(title or "").split())
    if _NOT.search(t):
        return None
    if _MPC.search(t):
        return "mpc"
    if _REVIEW.search(t):
        return "review"
    if _UNSCHED.search(t):
        return "unscheduled"
    return None


def archive_month(session, year: int, month: int, form: dict | None = None) -> list[tuple]:
    """(date, prid, title) for every release RBI lists in a month (the archive page's own year and month buttons)."""
    if form is None:
        t = session.get(RBI_ARCHIVE, timeout=TIMEOUT, headers=HEADERS).text
        form = dict(re.findall(r'<input type="hidden" name="([^"]+)" id="[^"]+" value="([^"]*)"', t))
    r = session.post(RBI_ARCHIVE, data={**form, "hdnYear": str(year), "hdnMonth": str(month), "__EVENTTARGET": "",
                                        "__EVENTARGUMENT": "", "UsrFontCntr$btn": ""}, timeout=TIMEOUT, headers=HEADERS)
    r.raise_for_status()
    return archive_rows(r.text)


def archive_rows(html_text: str) -> list[tuple]:
    rows, day = [], None
    for m in re.finditer(r'class="tableheader"[^>]*><b>([A-Za-z]{3} \d{2}, \d{4})<|href=BS_PressReleaseDisplay\.aspx\?prid=(\d+)>([^<]+)<',
                         html_text):
        if m.group(1):
            day = pd.Timestamp(datetime.strptime(m.group(1), "%b %d, %Y"))
        elif day is not None:
            rows.append((day, int(m.group(2)), " ".join(m.group(3).split())))
    return rows


def release_text(session, prid: int) -> str:
    """A release's words, tags and scripts removed."""
    import html as _html
    r = session.get(RBI_RELEASE.format(prid=prid), timeout=TIMEOUT, headers=HEADERS)
    r.raise_for_status()
    t = re.sub(r"(?s)<script.*?</script>|<style.*?</style>|<[^>]+>", " ", r.text)
    return " ".join(_html.unescape(t).split())


_RATE = re.compile(r"policy repo rate(?:[^.]|\d\.\d){0,200}?\b(?:at|to)\s+(\d{1,2}\.\d{1,2})\s*per\s*cent", re.I)
_STANCE_SENT = re.compile(r"[^.]*\b(stance|withdrawal of accommodation)\b[^.]*\.", re.I)


def parse_resolution(text: str) -> dict:
    """The repo rate and the stance an MPC resolution states, by fixed rules (None where a rule finds nothing)."""
    t = " ".join(str(text or "").split())
    m = _RATE.search(t)
    rate = float(m.group(1)) if m else None
    stance = None
    for s in _STANCE_SENT.finditer(t):
        sent = s.group(0).lower()
        if not any(k in sent for k in ("decided", "decision", "voted", "mpc also", "remain focused", "consistent with")):
            continue
        m2 = re.search(r"change (?:the|its) (?:monetary policy )?stance from (.+?) to (.+)", sent)
        part = m2.group(2) if m2 else sent
        hits = sorted((part.find(x), x) for x in STANCES if x in part)
        if hits:
            stance = hits[0][1]
            break
    return {"rate": rate, "stance": stance}


def build_decisions(titles: list[tuple], points: pd.DataFrame, sessions, texts: dict | None = None) -> pd.DataFrame:
    """The decision table from the archive's titles, BIS's repo series and the MPC resolutions' texts ({prid: text})."""
    texts = texts or {}
    sess = pd.DatetimeIndex(sorted(set(pd.to_datetime(list(sessions))))) if sessions is not None else pd.DatetimeIndex([])
    t = pd.DataFrame(titles, columns=["date", "prid", "title"])
    t["kind"] = t["title"].map(title_kind)
    t = t[t["kind"].notna() & (t["date"] >= REPO_FROM)].sort_values(["date", "prid"])
    sched = t[(t["kind"] == "mpc") | ((t["kind"] == "review") & (t["date"] < MPC_FROM))]
    # a review title followed within NOTICE_DAYS by another of the same type announced that later statement
    rv = sched[sched["kind"] == "review"].assign(ty=lambda x: x["title"].map(review_type))
    notice = set()
    for r in rv.itertuples():
        later = rv[(rv["ty"] == r.ty) & (rv["date"] > r.date) & (rv["date"] <= r.date + pd.Timedelta(days=NOTICE_DAYS))]
        if len(later):
            notice.add(r.Index)
    sched = sched.drop(index=list(notice))
    # one decision a day; an MPC resolution is the day's decision when there is one
    sched = sched.assign(o=sched["kind"].map({"mpc": 0, "review": 1})).sort_values(["date", "o", "prid"])
    sched = sched.drop_duplicates("date", keep="first")
    ch = changes(points)
    pts = points.sort_values("date").set_index("date")["value"]
    last_bis = pts.index.max() if len(pts) else pd.Timestamp(1900, 1, 1)

    def rate_before(d):
        p = pts[pts.index < d]
        return float(p.iloc[-1]) if len(p) else None

    rows, claimed = [], set()
    for r in sched.itertuples(index=False):
        hit = ch[(ch["date"] >= r.date) & (ch["date"] <= r.date + pd.Timedelta(days=MOVE_DAYS))]
        parsed = parse_resolution(texts.get(r.prid, "")) if r.kind == "mpc" else {"rate": None, "stance": None}
        if len(hit):
            h = hit.iloc[0]
            claimed.add(h["date"])
            rate, prev, eff, src = float(h["value"]), float(h["prev"]), h["date"], "BIS"
        elif r.date <= last_bis:
            prev = rate_before(r.date + pd.Timedelta(days=MOVE_DAYS + 1))
            rate, eff, src = prev, None, "BIS"
        else:                                   # past BIS: the resolution's own figure
            prev = rows[-1]["rate"] if rows else rate_before(r.date)
            rate, eff, src = parsed["rate"], None, "RBI resolution"
            if rate is not None and prev is not None and abs(rate - prev) > 1e-9:
                eff = r.date
        rows.append({"date": r.date, "kind": r.kind, "rate": rate, "prev_rate": prev, "effective": eff, "stance": parsed["stance"],
                     "in_session": True, "title": r.title, "prid": int(r.prid), "rate_source": src,
                     "parsed_rate": parsed["rate"]})
    uns = t[t["kind"] == "unscheduled"]
    for h in ch[~ch["date"].isin(claimed)].itertuples(index=False):
        near = uns[(uns["date"] <= h.date) & (uns["date"] >= h.date - pd.Timedelta(days=MATCH_DAYS))]
        if len(near):
            e = near.iloc[-1]
            d, title, prid = e["date"], e["title"], int(e["prid"])
        else:
            d, title, prid = h.date, None, None
        if d.weekday() >= 5 or (len(sess) and sess[0] <= d <= sess[-1] and d not in sess):
            in_session = False                  # NSE did not trade that day: the next session is the first
        else:
            in_session = None                   # a trading day, the hour not stated
        rows.append({"date": d, "kind": "unscheduled", "rate": float(h.value), "prev_rate": float(h.prev), "effective": h.date,
                     "stance": None, "in_session": in_session,
                     "title": title, "prid": prid, "rate_source": "BIS", "parsed_rate": None})
    out = pd.DataFrame(rows).sort_values("date").reset_index(drop=True)
    diff = (out["rate"] - out["prev_rate"]).round(4)
    out["bp"] = (diff * 100).round().astype("Int64")
    out["action"] = ["hike" if b > 0 else "cut" if b < 0 else "hold" if b == 0 else None for b in out["bp"].fillna(-99999)]
    out.loc[out["bp"].isna(), "action"] = None
    prev_stance = out["stance"].where(out["kind"] == "mpc").ffill().shift()
    out["stance_change"] = (out["kind"] == "mpc") & out["stance"].notna() & prev_stance.notna() & (out["stance"] != prev_stance)
    out["url"] = [RBI_RELEASE.format(prid=int(p)) if pd.notna(p) else None for p in out["prid"]]
    return out


DEC_KEY = ["kind", "action", "bp", "rate", "prev_rate", "stance", "in_session", "prid"]


def _eq(a, b) -> bool:
    na, nb = a is None or (isinstance(a, float) and a != a) or a is pd.NA or a is pd.NaT, \
        b is None or (isinstance(b, float) and b != b) or b is pd.NA or b is pd.NaT
    if na or nb:
        return na and nb
    try:
        return abs(float(a) - float(b)) < 1e-9
    except (TypeError, ValueError):
        return str(a) == str(b)


def merge_decisions(stored: pd.DataFrame, fresh: pd.DataFrame, seen) -> pd.DataFrame:
    """Decisions to add: a day not stored yet, or one whose kind, action, rate, stance or release now differs from
    the latest stored revision (a new revision; nothing stored is rewritten)."""
    seen = pd.Timestamp(seen)
    seen = seen.tz_convert("UTC") if seen.tzinfo else seen.tz_localize("UTC")
    latest_ = {}
    if len(stored):
        for r in stored.sort_values("revision").to_dict("records"):
            latest_[pd.Timestamp(r["date"])] = r
    add = []
    for r in fresh.to_dict("records"):
        old = latest_.get(pd.Timestamp(r["date"]))
        if old is None:
            add.append({**r, "seen_at": seen, "revision": 0})
        elif not all(_eq(old.get(k), r.get(k)) for k in DEC_KEY):
            add.append({**r, "seen_at": seen, "revision": int(old["revision"]) + 1})
    out = pd.DataFrame(add, columns=DECISION_COLUMNS)
    return out


def append_decisions(rows: pd.DataFrame, root: Path = Path(".")) -> int:
    if rows.empty:
        return 0
    p = path_of("rbi_decisions", root)
    old = pd.read_parquet(p) if p.exists() else pd.DataFrame(columns=DECISION_COLUMNS)
    new = pd.concat([old, rows[DECISION_COLUMNS]], ignore_index=True) if len(old) else rows[DECISION_COLUMNS].copy()
    if new.duplicated(["date", "revision"]).any():
        raise ValueError("rbi_decisions: a revision would be stored twice")
    for c in ("date", "effective"):
        new[c] = pd.to_datetime(new[c])
    for c in ("rate", "prev_rate"):
        new[c] = new[c].astype(float)
    new["bp"] = pd.array(new["bp"], dtype="Int64")
    new["prid"] = pd.array(new["prid"], dtype="Int64")
    new["revision"] = new["revision"].astype(int)
    new["in_session"] = new["in_session"].astype("boolean")
    new["stance_change"] = new["stance_change"].astype(bool)
    new["seen_at"] = pd.to_datetime(new["seen_at"], utc=True)
    new = new.sort_values(["date", "revision"]).reset_index(drop=True)
    p.parent.mkdir(parents=True, exist_ok=True)
    new.to_parquet(p, index=False)
    return len(rows)


def load_decisions_raw(root: Path = Path(".")) -> pd.DataFrame:
    p = path_of("rbi_decisions", root)
    return pd.read_parquet(p) if p.exists() else pd.DataFrame(columns=DECISION_COLUMNS)


def load_decisions(root: Path = Path("."), when=None) -> pd.DataFrame:
    """The decision table at its latest revision (or as zen held it at the end of `when`)."""
    p = path_of("rbi_decisions", root)
    if not p.exists():
        return pd.DataFrame(columns=DECISION_COLUMNS)
    d = pd.read_parquet(p)
    if when is not None:
        cut = pd.Timestamp(when).normalize() + pd.Timedelta(days=1)
        d = d[pd.to_datetime(d["seen_at"], utc=True) < (cut.tz_localize("UTC") if cut.tzinfo is None else cut)]
    return d.sort_values("revision").drop_duplicates("date", keep="last").sort_values("date").reset_index(drop=True)


def check_decisions(dec: pd.DataFrame, points: pd.DataFrame) -> list[str]:
    """What does not tally: a BIS change no decision carries, and a resolution whose rate differs from BIS's."""
    bad = []
    ch = changes(points)
    have = set(pd.to_datetime(dec["effective"].dropna()))
    for h in ch.itertuples(index=False):
        if h.date not in have:
            bad.append(f"BIS change on {h.date:%Y-%m-%d} to {h.value} carried by no decision")
    m = dec[dec["parsed_rate"].notna() & (dec["rate_source"] == "BIS")]
    for r in m.itertuples(index=False):
        if abs(r.parsed_rate - r.rate) > 1e-9:
            bad.append(f"{r.date:%Y-%m-%d}: the resolution says {r.parsed_rate}, BIS {r.rate}")
    return bad


# ---------------------------------------------------------------- the rupee and the main currencies

# The H.10 package of every currency's rate (the Data Download Program's own link), and the ones kept:
# (H.10 identifier, series, what it is)
H10 = ("https://www.federalreserve.gov/datadownload/Output.aspx?rel=H10&series=60f32914ab61dfab590e0e470153e3ae"
       "&lastobs={n}&from=&to=&filetype=csv&label=include&layout=seriescolumn")
H10_KEEP = [("RXI_N.B.IN", "usdinr_h10", "rupees per US dollar"), ("RXI$US_N.B.EU", "eurusd_h10", "US dollars per euro"),
            ("RXI$US_N.B.UK", "gbpusd_h10", "US dollars per pound"), ("RXI_N.B.JA", "usdjpy_h10", "yen per US dollar")]
ECB = ("https://data-api.ecb.europa.eu/service/data/EXR/D.INR+USD+GBP+JPY.EUR.SP00.A"
       "?format=csvdata&detail=dataonly&startPeriod={start}")
ECB_KEEP = {"INR": "eurinr_ecb", "USD": "eurusd_ecb", "GBP": "eurgbp_ecb", "JPY": "eurjpy_ecb"}
FX_LABELS = {s: lab for _, s, lab in H10_KEEP} | {"eurinr_ecb": "rupees per euro", "eurusd_ecb": "US dollars per euro",
                                                  "eurgbp_ecb": "pounds per euro", "eurjpy_ecb": "yen per euro"}


def h10_points(text: str) -> pd.DataFrame:
    """The kept rates from H.10's CSV: five lines of labels, then a header row whose first cell is "Time Period";
    a day without a rate is written "ND"."""
    lines = text.splitlines()
    head = next((i for i, l in enumerate(lines) if l.startswith('"Time Period"') or l.startswith("Time Period")), None)
    if head is None:
        raise ValueError("H.10 answer has no Time Period row")
    df = pd.read_csv(io.StringIO("\n".join(lines[head:])))
    out = []
    for col, series, _ in H10_KEEP:
        if col not in df.columns:
            raise ValueError(f"H.10 answer lacks {col}")
        v = pd.to_numeric(df[col], errors="coerce")
        ok = v.notna()
        out.append(pd.DataFrame({"series": series, "date": pd.to_datetime(df.loc[ok, "Time Period"]), "value": v[ok],
                                 "source": f"Federal Reserve H.10 {col}"}))
    return pd.concat(out, ignore_index=True)


def ecb_points(text: str) -> pd.DataFrame:
    df = pd.read_csv(io.StringIO(text))
    if not {"CURRENCY", "TIME_PERIOD", "OBS_VALUE"} <= set(df.columns):
        raise ValueError("ECB answer lacks CURRENCY, TIME_PERIOD or OBS_VALUE")
    df = df[df["CURRENCY"].isin(ECB_KEEP) & pd.to_numeric(df["OBS_VALUE"], errors="coerce").notna()]
    return pd.DataFrame({"series": df["CURRENCY"].map(ECB_KEEP), "date": pd.to_datetime(df["TIME_PERIOD"]),
                         "value": df["OBS_VALUE"].astype(float),
                         "source": "ECB euro reference rate EXR D." + df["CURRENCY"] + ".EUR.SP00.A"}).reset_index(drop=True)


def fetch_fx(session, backfill: bool = False, start: str = "1999-01-01") -> pd.DataFrame:
    """Both sources; one failing leaves the other (the caller sees an error only when both fail)."""
    parts, errors = [], []
    try:
        r = session.get(H10.format(n=7000 if backfill else 40), timeout=TIMEOUT, headers=HEADERS)
        r.raise_for_status()
        parts.append(h10_points(r.text))
    except Exception as e:                           # noqa: BLE001 - the ECB's rates still come
        errors.append(f"H.10 {type(e).__name__}")
        log.warning("H.10 not read (%s: %s)", type(e).__name__, e)
    try:
        r = session.get(ECB.format(start=start), timeout=TIMEOUT, headers=HEADERS)
        r.raise_for_status()
        parts.append(ecb_points(r.text))
    except Exception as e:                           # noqa: BLE001
        errors.append(f"ECB {type(e).__name__}")
        log.warning("ECB not read (%s: %s)", type(e).__name__, e)
    if not parts:
        raise RuntimeError("; ".join(errors))
    return pd.concat(parts, ignore_index=True)


# ---------------------------------------------------------------- government bonds (NSE's G-sec indices)

GSEC = {"nifty 10 yr benchmark g-sec": "gsec10_tri", "nifty 10 yr benchmark g-sec (clean price)": "gsec10_clean",
        "nifty composite g-sec": "gsec_composite", "nifty 4-8 yr g-sec": "gsec_4_8", "nifty 8-13 yr g-sec": "gsec_8_13",
        "nifty 11-15 yr g-sec": "gsec_11_15", "nifty 15 yr and above g-sec": "gsec_15plus"}
GSEC_LABELS = {"gsec10_tri": "Nifty 10 yr Benchmark G-Sec", "gsec10_clean": "Nifty 10 yr Benchmark G-Sec (clean price)",
               "gsec_composite": "Nifty Composite G-sec", "gsec_4_8": "Nifty 4-8 yr G-Sec", "gsec_8_13": "Nifty 8-13 yr G-Sec",
               "gsec_11_15": "Nifty 11-15 yr G-Sec", "gsec_15plus": "Nifty 15 yr and above G-Sec"}


def _gsec_name(name) -> str:
    """NSE's label folded: case, spaces, and a trailing word "index" (NSE writes some with it and some without)."""
    s = " ".join(str(name).split()).lower()
    return s[:-6] if s.endswith(" index") else s


def gsec_points(text: str, d) -> pd.DataFrame:
    """The G-sec indices' closes from one ind_close_all file. The requested day is the date (as zen.data.indices)."""
    df = pd.read_csv(io.StringIO(text))
    df.columns = [c.strip() for c in df.columns]
    if "Index Name" not in df or "Closing Index Value" not in df:
        raise ValueError("NSE index file lacks Index Name or Closing Index Value")
    key = df["Index Name"].map(_gsec_name).map(GSEC)
    v = pd.to_numeric(df["Closing Index Value"].astype(str).str.replace(",", ""), errors="coerce")
    ok = key.notna() & v.notna() & (v > 0)
    return pd.DataFrame({"series": key[ok], "date": pd.Timestamp(d), "value": v[ok],
                         "source": "NSE ind_close_all " + df.loc[ok, "Index Name"].astype(str).str.strip()}).reset_index(drop=True)


def fetch_gsec(days, session=None, pause: float = 1.0) -> pd.DataFrame:
    """The G-sec closes for the given sessions, one NSE file a day, a pause between files (as zen.data.indices)."""
    import time
    from zen.data import indices
    from zen.data.bhavcopy import _session
    s = session or _session()
    out = []
    for i, d in enumerate(days):
        text = indices.fetch_text(pd.Timestamp(d).date(), session=s)
        if text:
            try:
                out.append(gsec_points(text, d))
            except Exception as e:                   # noqa: BLE001 - one bad file leaves the others
                log.warning("%s: G-sec indices not read (%s)", pd.Timestamp(d).date(), e)
        if pause and i < len(days) - 1:
            time.sleep(pause)
    return pd.concat(out, ignore_index=True) if out else pd.DataFrame(columns=["series", "date", "value", "source"])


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
