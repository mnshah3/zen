"""Brief A -- the daily market and news brief, kept in state/briefs for the dashboard.

Three parts, in this order:

  1. the bridge   where the news and the archive agree or disagree
  2. the data     breadth, divergence, extremes, rotation, unusual volume
  3. the news     ranked, deduplicated, explained, with the numbers pulled out

Everything degrades rather than fails: no Gemini key means extracted facts
instead of prose, a broken chart means no chart, a dead feed means fewer
stories. The brief is written either way.

It is read on the dashboard. The owner stopped the email on 30 Dec 2026, so nothing is sent
unless --email asks for it.

    python -m jobs.daily_brief --dry-run     # writes preview_brief.html
    python -m jobs.daily_brief
"""

from __future__ import annotations

import argparse
import logging
import re
from datetime import datetime, timedelta
from pathlib import Path

from zen.data import announcements, freshness, store
from zen.monitor import backdrop, bridge, edition, explain, extract, insights, market, news
from zen.notify import charts, mailer, render

log = logging.getLogger(__name__)

# Phrases the explainer uses when it has concluded a story does not matter to
# an Indian investor. Written as an explicit alternation rather than assembled
# in a shell heredoc, because the last attempt at that turned every  into a
# literal backspace byte: the pattern compiled cleanly and matched nothing.
IRRELEVANT = re.compile(
    "no (?:direct[, ]*(?:and )?immediate |direct |immediate "
    "|broader |material |significant )?"
    "(?:impact|bearing|relevance|effect|implication)"
    "|is (?:trivial|not relevant|irrelevant)"
    "|does not (?:affect|matter|impact)"
    "|does not (?:directly )?reach India"
    "|little (?:direct )?(?:impact|bearing|relevance)"
    # Widened 2 Dec 2026. In the 40 editions to then, 46 short explanations
    # dismissed their own story in words the pattern missed ("has no direct
    # financial impact on listed Indian equities", "no material transmission
    # mechanism", "negligible bearing"); each was read and all 46 were
    # dismissals. Up to four qualifiers may sit between "no" and the noun.
    r"|no (?:[\w-]+,? (?:or |and )?){0,4}(?:impact|bearing|relevance|effect|implication|transmission|mechanism|catalyst)"
    "|negligible (?:direct )?(?:impact|bearing|relevance|influence|transmission)"
    "|no material fundamental"
    "|without (?:presenting )?(?:a single |any )?material",
    re.I)

EMPLOYEE_SCHEME = re.compile(
    r"\b(?:ESOP|ESOS|ESPS|SBEB|RSU)s?\b|restricted stock unit|employee stock", re.I)


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser()
    p.add_argument("--hours", type=int, default=24, help="window shown in the brief")
    p.add_argument("--email", action="store_true", help="also send it by email, which is off since 30 Dec 2026")
    p.add_argument("--match-hours", type=int, default=48,
                   help="wider window used only for matching stock moves to news")
    p.add_argument("--dry-run", action="store_true",
                   help="render locally without sending or consuming memory")
    p.add_argument("--no-ai", action="store_true",
                   help="skip Gemini even if a key is present")
    return p.parse_args()


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    args = parse_args()

    # --- archive first ----------------------------------------------------
    # The archive is computed before the sections are built, because which
    # stocks it flagged determines which stories get promoted.
    con = store.connect()
    asof = con.execute("SELECT max(date) FROM prices").fetchone()[0]
    derived = insights.collect(con, asof) if asof else {}

    # Filings for the session being reported. Refreshed here rather than in the
    # price job so a manually triggered brief is never reading stale filings.
    if asof:
        # A failure here still sends the brief, but jobs.data_health runs after
        # it in the workflow and turns the run red when the archive is stale,
        # so a broken refresh can no longer hide behind a green badge.
        try:
            fresh_ann = announcements.fetch(asof - timedelta(days=1), asof, strict=True)
            announcements.upsert(con, fresh_ann)
            announcements.write_parquet(fresh_ann, con=con)
            if not args.dry_run and not fresh_ann.empty:
                freshness.record("announcements")
        except Exception as e:
            log.warning("announcement refresh failed (%s); using what is stored", e)
        filings = announcements.for_session(con, asof, material_only=True)
        # Employee share-scheme allotments (ESOP, RSU) carry NSE's "Allotment of
        # Securities" label, so they sit in the capital bucket beside real fund
        # raises; they were 471 of 1,660 capital filings in 2026 and crowded the
        # eight slots. Hidden from the email only; the category is unchanged.
        if not filings.empty:
            scheme = filings["subject"].fillna("").str.contains(EMPLOYEE_SCHEME)
            filings = filings[~((filings["category"] == "capital") & scheme)]
    else:
        filings = None

    summary = market.summary()

    # --- news -------------------------------------------------------------
    # Collected once over the wider window. The brief shows the last `hours`;
    # stock-move matching uses the full pool, because a filing on the previous
    # evening routinely drives the next session's volume and would otherwise
    # look unexplained.
    pool = news.collect(args.match_hours)
    connected = bridge.matched_articles(derived, pool)
    sections = news.build(lookback_hours=args.hours,
                          remember=not args.dry_run,
                          pool=pool, connected=connected)
    ordered = [a for arts in sections.values() for a in arts]
    log.info("%d stories shown (pool %d over %dh, %d matched to the archive)",
             len(ordered), len(pool), args.match_hours, len(connected))

    # Jargon is always useful. Numbers are only worth pulling out when nothing
    # explains the story -- once a paragraph states them in context, a row of
    # bare chips reading "4%27 per cent" is noise, not detail.
    facts_map, glossary_seen = {}, {}
    for i, a in enumerate(ordered, start=1):
        text = f"{a.title} {a.summary}"
        for term, meaning in extract.jargon(text):
            glossary_seen.setdefault(term, meaning)

    explanations = {} if args.no_ai else explain.explain(ordered)

    # Anything the model did not cover falls back to the article's own opening
    # sentence, so every story carries some context even with no key at all.
    for i, a in enumerate(ordered, start=1):
        if not explanations.get(i):
            if (s := extract.first_sentence(a.summary, a.title)):
                explanations[i] = s
            else:
                # Nothing to explain it with; the raw numbers are better
                # than an empty entry.
                facts_map[i] = extract.facts(f"{a.title} {a.summary}")
    # Drop what the explainer itself judged irrelevant.
    #
    # Asked why a story matters to an Indian investor, the model sometimes
    # answers that it does not: "This Australian expansion has no direct impact
    # on Indian markets." That is a correct answer and a wasted slot -- five of
    # twenty-five in the first live brief, a fifth of the email spent telling
    # the reader about things it had just called irrelevant. The judgement is
    # already made; this acts on it.
    #
    # The length guard matters. A real explanation may note that one leg of a
    # story has no direct impact before explaining the leg that does; a
    # dismissal is short because there is nothing else to say.
    keyed = {a.key: i for i, a in enumerate(ordered, start=1)}
    dismissed = {a.key for a in ordered
                 if (t := explanations.get(keyed[a.key])) and len(t) < 320
                 and IRRELEVANT.search(t)}

    set_aside = [(a, explanations.get(keyed[a.key])) for a in ordered if a.key in dismissed]
    if dismissed:
        sections = {name: kept for name, arts in sections.items()
                    if (kept := [a for a in arts if a.key not in dismissed])}
        # The renderer keys explanations by POSITION, so both maps are rebuilt
        # against the new ordering. Left pointing at the old one, every
        # surviving story would inherit a neighbour's explanation.
        by_key = {a.key: (explanations.get(keyed[a.key]), facts_map.get(keyed[a.key]))
                  for a in ordered}
        ordered = [a for arts in sections.values() for a in arts]
        explanations, facts_map = {}, {}
        for i, a in enumerate(ordered, start=1):
            exp, fac = by_key.get(a.key, (None, None))
            if exp:
                explanations[i] = exp
            if fac:
                facts_map[i] = fac
        log.info("dropped %d stories the explainer called irrelevant; %d shown",
                 len(dismissed), len(ordered))

    images = charts.build_all(derived)
    bridge_text = bridge.build(derived, summary, pool, con=con)
    # Index closes from the archive; the overnight strip from FRED and the ECB. Both degrade
    # to nothing rather than stop the brief.
    try:
        bd = backdrop.indices(con, asof)
    except Exception as e:
        log.warning("index backdrop failed (%s)", e)
        bd = {}
    global_items = backdrop.global_backdrop()
    try:
        from zen.notify import signals as brief_signals
        sig = brief_signals.collect(con)
    except Exception as e:                              # never stops the brief
        log.warning("insider, rating and FPI signals failed (%s)", e)
        sig = {}
    con.close()

    # --- render -----------------------------------------------------------
    subject, html, text = render.daily_brief(
        sections=sections,
        market=summary,
        insights=derived,
        charts=images,
        explanations=explanations,
        facts_map=facts_map,
        bridge_text=bridge_text,
        filings=filings,
        when=datetime.now(),
        backdrop=bd,
        global_items=global_items,
        signals=sig,
    )

    if args.dry_run:
        out = Path("preview_brief.html")
        # cid: images cannot render in a browser, so inline them for the preview.
        preview = html
        for name, blob in images.items():
            import base64
            b64 = base64.b64encode(blob).decode()
            preview = preview.replace(f"cid:{name}", f"data:image/png;base64,{b64}")
        out.write_text(preview, encoding="utf-8")
        log.info("dry run -- wrote %s (%s)", out, subject)
        log.info("charts: %s | explained: %d | bridge: %s",
                 list(images) or "none", len(explanations),
                 "yes" if bridge_text else "no")
        return 0

    # Kept for the dashboard's Brief page (zen-portfolios reads state/briefs), the only place it
    # is read: a brief that could not be kept fails the run. Written before any email.
    data = None
    try:                                            # the figures for the Brief page (zen/monitor/edition.py)
        con2 = store.connect()
        try:
            session = (summary or {}).get("session")
            data = edition.build(con2, session, datetime.now().date(), summary, derived, sections,
                                 explanations, dismissed=set_aside, read=bridge_text, filings=filings,
                                 overnight=global_items, signals=sig) if session else None
        finally:
            con2.close()
    except Exception as e:                          # never stops the brief
        log.warning("the brief's data for the dashboard failed (%s: %s)", type(e).__name__, e)
    return finish(lambda: save_brief(subject, html, sections, bd, summary, derived, datetime.now(), data=data),
                  lambda: mailer.send(subject, html, text, images=images), args.email)


def finish(save, send, email: bool = False) -> int:
    """Keep the brief, and send it only when asked. 0 when it was kept (and sent, if asked), else 1."""
    try:
        save()
    except Exception as e:
        log.error("could not save the brief for the dashboard (%s: %s)", type(e).__name__, e)
        return 1
    return 0 if not email or send() else 1


BRIEFS = Path("state/briefs")


def save_brief(subject: str, html: str, sections: dict, bd: dict | None, summary: dict,
               derived: dict | None, when: datetime, folder: Path = BRIEFS, data: dict | None = None) -> Path:
    """state/briefs/<date>.json: the brief as one page, with the few fields the dashboard
    lists it by. One file per calendar day; a re-run on the same day replaces it."""
    import json
    n50 = next((r for r in (bd or {}).get("headline") or [] if r["name"] == "Nifty 50"), None)
    b = (summary or {}).get("breadth") or {}
    rec = {
        "date": when.strftime("%Y-%m-%d"),
        "session": str((summary or {}).get("session") or "")[:10] or None,
        "subject": subject,
        "verdict": render._verdict(summary or {}, derived or {}, bd) if b.get("advancers") else "",
        "stories": sum(len(v) for v in sections.values()),
        "nifty50": n50,
        "advancers": b.get("advancers"),
        "decliners": b.get("decliners"),
        "generated_at": when.strftime("%Y-%m-%dT%H:%M:%S"),
        "html": html,
        "data": data,
    }
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{rec['date']}.json"
    path.write_text(json.dumps(rec, ensure_ascii=False, indent=0), encoding="utf-8")
    return path


if __name__ == "__main__":
    raise SystemExit(main())
