"""The morning brief's figures as data, for the dashboard's Brief page (zen-portfolios site/briefs.py).

Saved with each edition (state/briefs/<date>.json, under "data") beside the email as sent; the
email itself is unchanged. Two halves:

- market(): read from the archive by fixed rules, from the same tables and the same functions the
  email is built from (market.summary, insights.collect, backdrop.indices), plus what the email
  has no room for: each index's open, high, low and close, the spread of the day's returns, the
  session's path (intraday.py), FII and DII flows, bulk and block deals and what is due on the
  day the brief goes out.
- stories(): what the email was built from that is not in the archive: the read, the stories
  with their explanations (and the ones the explainer itself called irrelevant, set aside), the
  filings and the overnight figures; and the insider trades and rating actions the email's
  owner-only section shows (zen.notify.signals).

No model is asked anything here. A story keeps its https link and the picture its own feed carried
(news.py _image), as the email links it; the dashboard shows pictures on the owner's site only.
Fields added after the first editions (a story's link and img, a filing's address, signals) are
optional: the page reads editions without them. Schema 1.
"""
from __future__ import annotations

import html
import math
import re
from datetime import date, datetime, timedelta

import pandas as pd

from zen.monitor import intraday
from zen.monitor.backdrop import HEADLINE, SECTORS
from zen.monitor.insights import ADJ_JOIN, EQUITY, PREV_ADJ

SCHEMA = 1
SPARK = 30                       # closes kept per index
FLOW_SESSIONS = 30
DEALS_TOP = 8
# the spread of the day's returns, in percent: (-inf, -10), [-10, -5), ... [-0.5, 0), exactly 0,
# (0, 0.5), [0.5, 1), ... [10, inf)
EDGES = [-10, -5, -3, -2, -1, -0.5, 0, 0.5, 1, 2, 3, 5, 10]
FILINGS_KEPT = 40               # the session's latest filings of every kind
FILINGS_MATERIAL = 100          # and every one that is not an investor update, up to this many
FILING_LABELS = {"exchange_query": "Exchange query", "results": "Results", "guidance": "Investor update",
                 "expansion": "Expansion", "contraction": "Disruption", "orders": "Order win", "mna": "M&A",
                 "capital": "Fund raising", "ratings": "Rating action", "regulatory": "Legal or regulatory",
                 "licenses": "Approval", "management": "Management change", "dividend": "Dividend"}


def plain(x):
    """JSON-ready: frames to records, dates to ISO text, numpy to Python, NaN to None, floats to
    4 decimals (6 significant figures for large ones)."""
    if isinstance(x, pd.DataFrame):
        return [plain(r) for r in x.to_dict("records")]
    if isinstance(x, dict):
        return {str(k): plain(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [plain(v) for v in x]
    if isinstance(x, (pd.Timestamp, datetime)):
        return x.strftime("%Y-%m-%d %H:%M") if (x.hour or x.minute) else x.strftime("%Y-%m-%d")
    if isinstance(x, date):
        return x.isoformat()
    if hasattr(x, "item") and not isinstance(x, (str, bytes)):
        x = x.item()
    if isinstance(x, float):
        return None if not math.isfinite(x) else round(x, 4)
    return x


def _q(con, sql, *args) -> pd.DataFrame:
    return con.execute(sql, list(args)).df()


def indices(con, session: date) -> dict[str, dict]:
    """Each headline and sector index that printed on `session`: open, high, low, close, the
    previous close, the day's move and over 5 and 21 sessions, P/E and the last SPARK closes."""
    names = list(dict.fromkeys(HEADLINE + SECTORS))
    df = _q(con, f"SELECT index_name, date, open, high, low, close, pct_change, pe FROM indices "
                 f"WHERE index_name IN ({', '.join('?' * len(names))}) AND date <= ? AND date >= ? "
                 f"ORDER BY index_name, date", *names, session, session - timedelta(days=120))
    out = {}
    for name, g in df.groupby("index_name"):
        g = g.dropna(subset=["close"])
        if not len(g) or pd.Timestamp(g["date"].iloc[-1]).date() != session:
            continue
        c = g["close"].tolist()
        last = g.iloc[-1]

        def back(n):
            return c[-1 - n] if len(c) > n else None

        def rel(p):
            return round((c[-1] / p - 1) * 100, 2) if p else None

        out[name] = {"name": name, "open": last["open"], "high": last["high"], "low": last["low"],
                     "close": c[-1], "prev": back(1), "r1w": rel(back(5)),
                     # NSE's own move where it printed one, as the email shows it
                     "pct": round(float(last["pct_change"]), 2) if pd.notna(last["pct_change"]) else rel(back(1)),
                     "r1m": rel(back(21)), "pe": last["pe"], "spark": [round(x, 2) for x in c[-SPARK:]]}
    return out


def spread(con, session: date) -> dict | None:
    """How the day's returns were spread: counts of shares in each band of EDGES. The same shares
    and the same adjusted previous close as the median stock in insights.breadth_divergence."""
    df = _q(con, f"SELECT p.close / ({PREV_ADJ}) - 1 AS r FROM prices p {ADJ_JOIN} "
                 f"WHERE p.date = ? AND {EQUITY} AND p.prev_close > 0 AND p.turnover > 0", session)
    if len(df) < 100:
        return None
    r = df["r"] * 100
    bins = [[None, EDGES[0], int((r < EDGES[0]).sum())]]
    for lo, hi in zip(EDGES[:-1], EDGES[1:]):
        if hi == 0:
            n = int(((r >= lo) & (r < 0)).sum())
        elif lo == 0:
            bins.append([0, 0, int((r == 0).sum())])
            n = int(((r > 0) & (r < hi)).sum())
        else:
            n = int(((r >= lo) & (r < hi)).sum())
        bins.append([lo, hi, n])
    bins.append([EDGES[-1], None, int((r >= EDGES[-1]).sum())])
    return {"bins": bins, "n": int(len(r)), "median": round(float(r.median()), 2)}


def flows(con, session: date) -> dict | None:
    """FII/FPI and DII net buying (Rs crore) for the last FLOW_SESSIONS dates up to `session`."""
    df = _q(con, "SELECT date, category, net_cr FROM fii_dii WHERE date <= ? AND date >= ? ORDER BY date",
            session, session - timedelta(days=FLOW_SESSIONS * 2))
    if df.empty:
        return None
    w = df.pivot_table(index="date", columns="category", values="net_cr", aggfunc="last").tail(FLOW_SESSIONS)
    fii, dii = (w[c] if c in w else pd.Series(dtype=float) for c in ("FII/FPI", "DII"))
    rows = [[d, fii.get(d), dii.get(d)] for d in w.index]
    return {"date": w.index[-1], "rows": rows}


def deals(con, session: date) -> list[list]:
    """The session's largest bulk and block deals: [kind, symbol, client, side, value in Rs crore],
    one line per client, side and company."""
    df = _q(con, "SELECT kind, symbol, client, side, qty, price FROM deals WHERE date = ?", session)
    if df.empty:
        return []
    df["val"] = df["qty"] * df["price"] / 1e7
    df = df.sort_values("val", ascending=False).drop_duplicates(subset=["symbol", "client", "side"])
    return [[k, s, str(c)[:48], str(sd).title(), round(v, 1)] for k, s, c, sd, v in
            zip(df["kind"], df["symbol"], df["client"], df["side"], df["val"])][:DEALS_TOP]


def due(con, day: date) -> dict:
    """What is set for the day the brief goes out: NSE's event calendar, the ex-dates and the F&O
    ban list for that day."""
    ev = _q(con, "SELECT symbol, company, purpose, is_results FROM events WHERE event_date = ? ORDER BY symbol", day)
    ex = _q(con, "SELECT symbol, coalesce(subject, action) AS what FROM corpactions WHERE ex_date = ? ORDER BY symbol", day)
    ban = _q(con, "SELECT DISTINCT symbol FROM fo_ban WHERE trade_date = ? ORDER BY symbol", day)
    return {"date": day, "events": [[s, c, p, bool(r)] for s, c, p, r in zip(ev["symbol"], ev["company"], ev["purpose"], ev["is_results"])],
            "ex": [[s, w] for s, w in zip(ex["symbol"], ex["what"])], "ban": ban["symbol"].tolist()}


def volume_x(con, session: date, symbols: list[str], lookback: int = 60) -> dict[str, float]:
    """Each share's volume on `session` against its median over the `lookback` sessions before."""
    if not symbols:
        return {}
    days = [r[0] for r in con.execute("SELECT DISTINCT date FROM prices WHERE date < ? ORDER BY date DESC LIMIT ?",
                                      [session, lookback]).fetchall()]
    if not days:
        return {}
    ph = ", ".join("?" * len(symbols))
    df = _q(con, f"""WITH h AS (SELECT symbol, median(volume) mv, count(*) n FROM prices
                     WHERE date BETWEEN ? AND ? AND symbol IN ({ph}) AND volume > 0 GROUP BY 1)
                     SELECT p.symbol, p.volume / h.mv AS vx FROM prices p JOIN h USING (symbol)
                     WHERE p.date = ? AND h.mv > 0 AND h.n >= ?""",
            min(days), max(days), *symbols, session, int(lookback * 0.6))
    return {s: round(float(v), 1) for s, v in zip(df["symbol"], df["vx"])}


def reasons(con, session: date, symbols: list[str], filings: pd.DataFrame | None, news_syms: dict[str, str]) -> dict:
    """What sits beside each mover, by fixed rules and without asserting a cause: the session's
    material filings by category, its bulk and block deals, a story naming the share, an ex-date
    on the session and volume at three times usual or more. [kind, label] pairs."""
    out: dict[str, list] = {s: [] for s in symbols}
    if filings is not None and len(filings):
        for s, g in filings[filings["symbol"].isin(symbols)].groupby("symbol"):
            for c in dict.fromkeys(g["category"].dropna()):
                out[s].append(["filing", FILING_LABELS.get(c, str(c).replace("_", " ").capitalize())])
    if symbols:
        ph = ", ".join("?" * len(symbols))
        d = _q(con, f"SELECT symbol, side, sum(qty * price) / 1e7 AS v FROM deals WHERE date = ? AND symbol IN ({ph}) GROUP BY 1, 2",
               session, *symbols)
        for s, g in d.groupby("symbol"):
            parts = [f"{'bought' if str(sd).upper() == 'BUY' else 'sold'} {v:,.0f} cr" for sd, v in zip(g["side"], g["v"])]
            out[s].append(["deal", "Bulk or block deal: " + ", ".join(parts)])
        ex = _q(con, f"SELECT symbol, coalesce(subject, action) AS what FROM corpactions WHERE ex_date = ? AND symbol IN ({ph})",
                session, *symbols)
        for s, w in zip(ex["symbol"], ex["what"]):
            out[s].append(["action", f"Ex-date: {str(w)[:40]}"])
    for s, title in news_syms.items():
        if s in out:
            out[s].append(["news", title[:90]])
    for s, v in volume_x(con, session, symbols).items():
        if v >= 3:
            out[s].append(["volume", f"Volume {v:,.0f}x usual"])
    return out


def market(con, session: date, day: date, summary: dict, derived: dict, *, filings: pd.DataFrame | None = None,
           news_syms: dict[str, str] | None = None, replay_range: str = "5d") -> dict:
    """The archive's half. session: the session the brief reports; day: the day it goes out."""
    ix = indices(con, session)
    movers = (summary or {}).get("movers") or {}
    uv = derived.get("unusual_volume")
    uv = uv if isinstance(uv, pd.DataFrame) else pd.DataFrame()
    syms = [r["symbol"] for k in ("gainers", "losers") for r in movers.get(k) or []]
    syms += [s for s in (uv["symbol"].tolist() if "symbol" in uv else []) if s not in syms]
    official = {n: {"close": ix[n]["close"], "prev": ix[n]["prev"]} for n in intraday.SYMBOLS if n in ix}
    return {
        "indices": [ix[n] for n in HEADLINE if n in ix],
        "sectors": sorted((ix[n] for n in SECTORS if n in ix), key=lambda r: -(r["pct"] or 0)),
        "replay": intraday.replay(session, official, replay_range),
        "breadth": (summary or {}).get("breadth"),
        "tiers": (summary or {}).get("tiers"),
        "spread": spread(con, session),
        "breadth_history": derived.get("breadth_history"),
        "divergence": derived.get("divergence"),
        "extremes": derived.get("extremes"),
        "rotation": derived.get("rotation"),
        "movers": movers,
        "unusual": uv,
        "reasons": reasons(con, session, syms, filings, news_syms or {}),
        "flows": flows(con, session),
        "deals": deals(con, session),
        "due": due(con, day),
    }


def _https(u) -> str:
    u = str(u or "").strip()
    return u if u.lower().startswith("https://") and len(u) <= 600 and not re.search(r"\s", u) else ""


def paragraphs(read: str | None) -> list[str]:
    """The read as plain paragraphs: the bridge writes HTML (bold names, entities, <br><br> between
    paragraphs, bridge.build), and plain text with blank lines between paragraphs is read the same way."""
    parts = re.split(r"<br\s*/?>\s*<br\s*/?>|</p>\s*<p[^>]*>|\n\s*\n", read or "")
    return [t for t in (re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", p))).strip() for p in parts) if t]


def filings_kept(filings: pd.DataFrame | None) -> list[list]:
    """The session's filings, oldest first: [symbol, label, subject, time, address]. Every filing that
    is not an investor update (results, ratings, orders and the rest) up to FILINGS_MATERIAL, and the
    latest of the rest up to FILINGS_KEPT in all; the address is the filing's https link or ""."""
    if filings is None or not len(filings):
        return []
    f = filings.sort_values("an_dt")
    upd = f["category"] == "guidance"
    keep = f[~upd].tail(FILINGS_MATERIAL)
    keep = pd.concat([keep, f[upd].tail(max(0, FILINGS_KEPT - len(keep)))]).sort_values("an_dt", kind="stable")
    return [[r.symbol, FILING_LABELS.get(r.category, str(r.category)), str(r.subject or "")[:160], r.an_dt,
             _https(getattr(r, "url", ""))] for r in keep.itertuples()]


def signals_kept(sig: dict | None) -> dict:
    """The email's insider trades and rating actions (zen.notify.signals.collect), as shown there."""
    sig = sig or {}
    ins = sig.get("insiders") or {}
    pick = ("symbol", "company", "who", "net_cr", "n")
    return {"insiders": {k: [{c: x.get(c) for c in pick} for x in ins.get(k) or []] for k in ("buys", "sells")},
            "ratings": [{"symbol": r.get("symbol"), "company": r.get("company"), "action": r.get("action"),
                         "agency": r.get("agency"), "url": _https(r.get("url"))} for r in (sig.get("ratings") or [])[:8]]}


def stories(sections: dict, explanations: dict, dismissed: list | None = None, read: str | None = None,
            filings: pd.DataFrame | None = None, overnight: list | None = None, signals: dict | None = None) -> dict:
    """The email's other half. sections: {name: [Article]} as shown, in order; explanations keyed
    by position in that order (as render.daily_brief takes them); dismissed: [(Article, text)] the
    explainer itself called irrelevant."""
    news, i = [], 0
    for name, arts in sections.items():
        for a in arts:
            i += 1
            news.append({"sec": name, "title": a.title, "source": a.source, "at": a.published,
                         "exp": explanations.get(i) or "", "symbols": list(a.symbols or [])[:4],
                         "themes": [t[0] for t in (a.themes or [])][:3],
                         "link": _https(a.link), "img": _https(getattr(a, "image", ""))})
    return {"read": paragraphs(read),
            "news": news,
            "dismissed": [{"title": a.title, "source": a.source, "exp": t} for a, t in (dismissed or [])],
            "filings": filings_kept(filings),
            "overnight": overnight or [],
            "signals": signals_kept(signals)}


def news_symbols(sections: dict) -> dict[str, str]:
    """{symbol: the first story's title} for the stories that name NSE symbols."""
    out: dict[str, str] = {}
    for arts in sections.values():
        for a in arts:
            for s in a.symbols or []:
                out.setdefault(str(s).upper(), a.title)
    return out


def build(con, session: date, day: date, summary: dict, derived: dict, sections: dict, explanations: dict, *,
          dismissed=None, read=None, filings=None, overnight=None, signals=None, replay_range: str = "5d") -> dict:
    return plain({"schema": SCHEMA, "session": session, "day": day,
                  **market(con, session, day, summary, derived, filings=filings,
                           news_syms=news_symbols(sections), replay_range=replay_range),
                  **stories(sections, explanations, dismissed, read, filings, overnight, signals)})
