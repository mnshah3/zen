"""Adds the Brief page's data (zen/monitor/edition.py) to editions saved before it existed. By hand:

    python -m jobs.backfill_brief_data [--db data/zen.duckdb] [--force]

The archive's half is worked out again from the archive for the edition's session. What only the
email has (the read, the stories and their explanations, the overnight figures) is read back from
the email as sent by fixed parsing. An edition keeps no data unless the archive agrees with what
the email printed: the advancers and decliners exactly (counted as the email counted them, against
the raw previous close), and the Nifty 50's close and move at the email's own precision. What is
kept is counted against the previous close adjusted for splits and bonuses (market.py, 3 Dec 2026). The read's sentence on the index against the median stock, and the verdict,
are written again with the Nifty 50's own move (insights.breadth_divergence, 2 Dec 2026); the email
is left as sent.

The 5-minute bars (intraday.py) reach back about 60 sessions, so run this soon after a gap.
"""
from __future__ import annotations

import argparse
import html as html_mod
import json
import logging
import re
from datetime import date
from pathlib import Path

import duckdb

from zen.data.announcements import MATERIAL
from zen.monitor import backdrop, bridge, edition, insights, market
from zen.notify import render

log = logging.getLogger(__name__)
BRIEFS = Path("state/briefs")

_TAG = re.compile(r"<[^>]+>")
_OLD_DIV = re.compile(r"The (?:biggest names carried the session|broader market did better than the "
                      r"(?:busiest names|index))\..*?(?:suggests?\.|Participation was wide\.)", re.S)


def _text(s: str) -> str:
    return re.sub(r"\s+", " ", html_mod.unescape(_TAG.sub(" ", s or ""))).strip()


def read_paras(h: str) -> list[str]:
    m = re.search(r"Today&rsquo;s read</div>\s*<div[^>]*>(.*?)</div>\s*</div>", h, re.S)
    if not m:
        return []
    parts = re.split(r"<br\s*/?>\s*<br\s*/?>|</p>\s*<p[^>]*>", m.group(1))
    return [p for p in (_text(x) for x in parts) if p]


def news_items(h: str) -> list[dict]:
    if "What happened" not in h:
        return []
    out = []
    tail = h.split("What happened", 1)[1]
    for chunk in re.split(r'<div style="font-size:12px;font-weight:700;color:#16181d;\s*margin:16px 0 8px;">', tail)[1:]:
        sec = _text(chunk.split("<", 1)[0])
        for m in re.finditer(r'font-size:14px;font-weight:600;line-height:1.4;">(.*?)</a>'
                             r'(?:<div style="font-size:13px;color:#3a3f47;margin-top:6px;\s*line-height:1.62;">(.*?)</div>)?'
                             r'(.*?)<div style="font-size:11px;color:#9ca3af;margin-top:4px;">(.*?)</div>', chunk, re.S):
            title, exp, mid, src = m.groups()
            source = _text(src).split(" · ")[0].split(" · ")[0]
            out.append({"sec": sec, "title": _text(title), "source": source, "at": None, "exp": _text(exp),
                        "symbols": re.findall(r"\b[A-Z][A-Z0-9&\-]{2,}\b", _text(mid))[:4], "themes": []})
    return out


_MON = {m: i for i, m in enumerate(["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"], 1)}


def overnight(h: str, day: date) -> list[dict]:
    i = h.find("Overnight")
    if i < 0:
        return []
    seg = h[i:i + 4000]
    out = []
    for lab, val, chg, when in re.findall(r'letter-spacing:0.07em;font-weight:600;">([^<]+)</div><div[^>]*>([^<]+)</div>'
                                          r'<div[^>]*><span[^>]*>([^<]+)</span> <span[^>]*>([^<]+)</span>', seg):
        lab, chg = html_mod.unescape(lab), html_mod.unescape(chg).replace("−", "-")
        try:
            v = float(html_mod.unescape(val).replace(",", "").rstrip("%"))
            c = float(re.sub(r"[^0-9.+-]", "", chg))
            dd, mon = when.strip().split()
            y = day.year - (1 if _MON[mon] > day.month else 0)
            d = date(y, _MON[mon], int(dd))
        except (ValueError, KeyError):
            continue
        kind = "yield" if "bp" in chg else "fx" if "/" in lab else "index"
        out.append({"label": lab, "value": v, "change": c, "kind": kind, "date": d})
    return out


def one(con, rec: dict) -> tuple[dict | None, str]:
    from jobs.daily_brief import IRRELEVANT as irr
    day, session = date.fromisoformat(rec["date"]), date.fromisoformat(rec["session"])
    # the email counted against the raw previous close until 3 Dec 2026; the archive must agree with
    # it on that basis before the corrected counts (market.breadth, adjusted) are kept
    raw = con.execute("SELECT sum(CASE WHEN close > prev_close THEN 1 ELSE 0 END), sum(CASE WHEN close < prev_close THEN 1 ELSE 0 END) "
                      "FROM prices WHERE date = ? AND isin_code LIKE 'INE%' AND prev_close > 0", [session]).fetchone()
    if tuple(int(x or 0) for x in raw) != (rec.get("advancers"), rec.get("decliners")):
        return None, f"breadth {raw} against the email's {rec.get('advancers')}/{rec.get('decliners')}"
    b = market.breadth(con, session)
    bd = backdrop.indices(con, session)
    n50 = next((r for r in bd.get("headline") or [] if r["name"] == "Nifty 50"), None)
    e50 = rec.get("nifty50") or {}
    if not n50 or round(n50["close"], 1) != round(e50.get("close") or 0, 1) or round(n50["pct"], 2) != round(e50.get("pct") or 0, 2):
        return None, f"Nifty 50 {n50 and (n50['close'], n50['pct'])} against the email's {(e50.get('close'), e50.get('pct'))}"
    summary = {"session": session, "breadth": b, "tiers": market.tier_performance(con, session),
               "movers": market.movers(con, session)}
    derived = insights.collect(con, session)
    m = sorted(MATERIAL)
    filings = con.execute(f"SELECT * FROM announcements WHERE session_date = ? AND category IN ({', '.join('?' * len(m))}) "
                          f"ORDER BY an_dt DESC", [session, *m]).df()
    h = rec["html"]
    news = news_items(h)
    if len(news) != rec.get("stories"):
        log.info("%s: %d stories read back, the email listed %s; stories left out", rec["date"], len(news), rec.get("stories"))
        news = []
    kept, set_aside = [], []
    for n in news:
        (set_aside if n["exp"] and len(n["exp"]) < 320 and irr.search(n["exp"]) else kept).append(n)
    paras = read_paras(h)
    new_div = bridge._breadth_vs_headlines(derived, summary) or ""
    paras = [p2 for p2 in (_OLD_DIV.sub(new_div, p).strip() for p in paras) if p2]
    data = edition.market(con, session, day, summary, derived, filings=filings,
                          news_syms={s: n["title"] for n in kept for s in n["symbols"]}, replay_range="60d")
    data.update({"read": paras, "news": kept,
                 "dismissed": [{"title": n["title"], "source": n["source"], "exp": n["exp"]} for n in set_aside],
                 "filings": [[r.symbol, edition.FILING_LABELS.get(r.category, str(r.category)), str(r.subject or "")[:160], r.an_dt]
                             for r in filings.sort_values("an_dt").itertuples()][-40:],
                 "overnight": overnight(h, day),
                 "verdict": render._verdict(summary, derived, bd)})
    return edition.plain({"schema": edition.SCHEMA, "session": session, "day": day, "backfilled": True, **data}), "ok"


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default="data/zen.duckdb")
    ap.add_argument("--dir", default=str(BRIEFS))
    ap.add_argument("--force", action="store_true", help="work out editions that already have data again")
    a = ap.parse_args(argv)
    con = duckdb.connect(a.db, read_only=True)
    done = skipped = 0
    for f in sorted(Path(a.dir).glob("*.json")):
        rec = json.loads(f.read_text(encoding="utf-8"))
        if (rec.get("data") and not a.force) or not rec.get("session"):
            continue
        try:
            data, why = one(con, rec)
        except Exception as e:                               # noqa: BLE001 - one edition never stops the rest
            data, why = None, f"{type(e).__name__}: {e}"
        if data is None:
            skipped += 1
            log.warning("%s: no data (%s)", f.stem, why)
            continue
        rec["data"] = data
        f.write_text(json.dumps(rec, ensure_ascii=False, indent=0), encoding="utf-8", newline="\n")
        done += 1
        log.info("%s: session %s, %d stories, %d set aside, replay %s", f.stem, rec["session"], len(data["news"]),
                 len(data["dismissed"]), ", ".join(data["replay"]) or "none")
    log.info("%d editions given data, %d left without", done, skipped)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
