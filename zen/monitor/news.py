"""Collect, deduplicate and rank market news for the daily brief.

The ranking is deliberately rule-based rather than model-driven: it is
inspectable, free, and gives the same answer twice. A model is only worth
adding for summarising, not for deciding what matters.
"""

from __future__ import annotations

import hashlib
import html
import json
import logging
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher
from pathlib import Path

import feedparser
import requests

from zen.monitor import extract
from zen.monitor.feeds import FEEDS, JUNK_PATTERNS, NOISE, SECTIONS
from zen.monitor import marketaux, themes

log = logging.getLogger(__name__)

STATE = Path("state/seen.json")
MEMORY_DAYS = 7

# Several publishers reject feedparser's default user-agent outright and return
# an empty document with a 200, so feeds are fetched via requests first.
_JUNK = re.compile("|".join(JUNK_PATTERNS), re.I)

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")


def _parse_feed(url: str):
    r = requests.get(url, headers={"User-Agent": UA, "Accept": "application/rss+xml,*/*"},
                     timeout=25)
    r.raise_for_status()
    return feedparser.parse(r.content)


@dataclass
class Article:
    title: str
    link: str
    source: str
    trust: float
    published: datetime
    summary: str = ""
    corroboration: int = 1
    section: str = "Markets"
    score: float = 0.0
    also: list[str] = field(default_factory=list)
    # (theme name, strength, matched terms) from zen.monitor.themes. Carried on
    # every article, not only those in the themes section, so a thematic story
    # ranked into Companies or Geopolitics still shows why it mattered.
    themes: list = field(default_factory=list)
    # NSE tickers the story is actually about, and the sentiment that came with
    # them. Populated only for Marketaux stories -- an RSS headline has neither,
    # and guessing a ticker from a headline is the error this replaces.
    symbols: list = field(default_factory=list)
    sentiment: float | None = None
    # The picture the feed itself carries with the story (_image), https only; "" without one.
    # Kept with the edition for the dashboard's Brief page, which shows it on the owner's site only.
    image: str = ""

    @property
    def key(self) -> str:
        norm = re.sub(r"[^a-z0-9 ]", "", self.title.lower())
        return hashlib.sha1(norm.encode()).hexdigest()[:16]


def _now() -> datetime:
    return datetime.now(timezone.utc)


_IMG = re.compile(r"""<img\b[^>]*?\bsrc\s*=\s*["']([^"']+)""", re.I)


def _image(e) -> str:
    """The picture a feed entry carries: media:content (an image), media:thumbnail, an image
    enclosure, or the first <img> in its summary or content, in that order. An https address only;
    Mint's generic section pictures (/logo/ in the path) count as none. "" without one."""
    tried = []
    for m in e.get("media_content") or []:
        medium, typ = str(m.get("medium") or "").lower(), str(m.get("type") or "").lower()
        if medium in ("", "image") and (not typ or typ.startswith("image/")):
            tried.append(m.get("url"))
    tried += [m.get("url") for m in e.get("media_thumbnail") or []]
    for enc in e.get("enclosures") or []:
        typ = str(enc.get("type") or "").lower()
        if not typ or typ.startswith("image/"):
            tried.append(enc.get("href") or enc.get("url"))
    for blob in [e.get("summary") or ""] + [c.get("value") or "" for c in e.get("content") or []]:
        tried += [html.unescape(m.group(1)) for m in _IMG.finditer(blob)]
    for u in tried:
        u = str(u or "").strip()
        if u.lower().startswith("https://") and "/logo/" not in u.lower() and len(u) <= 500 and not re.search(r"\s", u):
            return u
    return ""


def collect(lookback_hours: int = 24) -> list[Article]:
    cutoff = _now() - timedelta(hours=lookback_hours)
    out: list[Article] = []
    for source, (url, trust) in FEEDS.items():
        try:
            parsed = _parse_feed(url)
        except Exception as e:
            log.warning("%s: feed failed (%s)", source, e)
            continue

        kept = 0
        for e in parsed.entries:
            tm = e.get("published_parsed") or e.get("updated_parsed")
            if not tm:
                continue
            pub = datetime(*tm[:6], tzinfo=timezone.utc)
            if pub < cutoff:
                continue
            title = re.sub(r"\s+", " ", e.get("title", "")).strip()
            # Feeds emit quoting artefacts: ">From dance floor to war".
            title = title.lstrip(">|-– ").strip()
            if not title or any(n in title.lower() for n in NOISE):
                continue
            if _JUNK.search(title):
                continue
            out.append(Article(
                title=title,
                link=e.get("link", ""),
                source=source,
                trust=trust,
                published=pub,
                summary=re.sub(r"<[^>]+>", "", e.get("summary", ""))[:400].strip(),
                image=_image(e),
            ))
            kept += 1
        log.info("%-22s %3d entries, %2d fresh", source, len(parsed.entries), kept)

    # Entity-tagged news, if a key is configured. Trust is high not because the
    # outlets are better -- they are often the same ones -- but because the
    # ticker attribution is stated by the provider rather than inferred here.
    for st in marketaux.collect(hours=max(lookback_hours, 36)):
        if st.published < cutoff:
            continue
        title = re.sub(r"\s+", " ", st.title).strip().lstrip(">|-– ").strip()
        if not title or any(n in title.lower() for n in NOISE) or _JUNK.search(title):
            continue
        out.append(Article(
            title=title,
            link=st.url,
            source=st.source,
            trust=0.82,
            published=st.published,
            summary=st.summary[:400],
            symbols=st.indian_symbols,
            sentiment=st.sentiment,
            image=st.image if st.image.lower().startswith("https://") else "",
        ))
    return out


def deduplicate(articles: list[Article], threshold: float = 0.72) -> list[Article]:
    """Collapse near-identical headlines, keeping a corroboration count.

    Several outlets covering one event is itself evidence the event matters,
    so the count is kept rather than thrown away.
    """
    groups: list[Article] = []
    for a in sorted(articles, key=lambda x: (-x.trust, x.published)):
        for g in groups:
            if SequenceMatcher(None, a.title.lower(), g.title.lower()).ratio() >= threshold:
                g.corroboration += 1
                if a.source != g.source and a.source not in g.also:
                    g.also.append(a.source)
                if not g.image and a.image:          # the same story's picture from another outlet
                    g.image = a.image
                break
        else:
            groups.append(a)
    return groups


BREAKING_OUTLETS = 3      # independent outlets carrying the same story
BREAKING_HOURS = 8


def is_breaking(a: Article) -> bool:
    """Breaking is a property of coverage, not of vocabulary.

    Several independent outlets running the same story within hours is the
    signal. Keyword lists cannot detect that -- and every publisher labels its
    own copy urgent, so their wording is worthless as evidence.
    """
    age_h = (_now() - a.published).total_seconds() / 3600
    if a.corroboration >= BREAKING_OUTLETS:
        return True
    return a.corroboration >= 2 and age_h <= BREAKING_HOURS


def classify(a: Article) -> str:
    """Assign a keyword section. Breaking and Connected are set elsewhere."""
    text = f"{a.title} {a.summary}".lower()
    best, best_hits = "Capital markets", 0
    for name, cfg in SECTIONS.items():
        if not cfg["keywords"]:
            continue
        hits = sum(1 for k in cfg["keywords"] if k in text)
        if hits > best_hits:
            best, best_hits = name, hits
    return best


def score(a: Article) -> float:
    """Trust, corroboration, recency -- and whether he actually cares.

    The first three make a good front page. Without the fourth, two readers
    with opposite portfolios get the identical email, which is what this brief
    was doing: of 703 articles collected, thirteen touched a theme he had named.

    Theme affinity is added rather than multiplied. Multiplying would bury every
    story outside his theses, and a brief that only shows what he already
    believes is worse than a generic one -- he still needs to know the market
    fell. Adding lifts thematic stories above equally-corroborated noise while
    leaving the rest ranked as before.
    """
    age_h = (_now() - a.published).total_seconds() / 3600
    recency = max(0.0, 1.0 - age_h / 36)
    corrob = min(a.corroboration, 4) / 4
    base = 0.40 * a.trust + 0.35 * corrob + 0.25 * recency
    return round(base + 0.45 * themes.affinity(f"{a.title} {a.summary}"), 4)


def _load_seen() -> dict[str, str]:
    if not STATE.exists():
        return {}
    try:
        return json.loads(STATE.read_text())
    except json.JSONDecodeError:
        log.warning("seen.json unreadable; starting fresh")
        return {}


def _save_seen(seen: dict[str, str]) -> None:
    cutoff = _now() - timedelta(days=MEMORY_DAYS)
    fresh = {k: v for k, v in seen.items() if datetime.fromisoformat(v) > cutoff}
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(fresh, indent=0, sort_keys=True))


def build(lookback_hours: int = 24, remember: bool = True,
          pool: list[Article] | None = None,
          connected: list[Article] | None = None) -> dict[str, list[Article]]:
    """Ranked articles per section, excluding anything sent in the last week.

    `pool` lets the caller supply an already-collected, wider set of articles
    so the brief can display a 24-hour window while matching stock moves
    against a longer one, without fetching every feed twice.

    `connected` are articles the caller has matched to stocks the archive
    flagged; they are promoted into their own section regardless of keywords.
    """
    seen = _load_seen()
    if pool is None:
        pool = collect(lookback_hours)

    cutoff = _now() - timedelta(hours=lookback_hours)
    articles = deduplicate([a for a in pool if a.published >= cutoff])

    fresh = []
    for a in articles:
        if a.key in seen:
            continue
        a.section = "Breaking" if is_breaking(a) else classify(a)
        a.score = score(a)
        fresh.append(a)

    # Stories the caller has already matched to the archive outrank every
    # other placement -- that connection is the reason the brief exists.
    connected_keys = {a.key for a in (connected or [])}
    for a in fresh:
        # Theme membership is recorded on every article regardless of section,
        # so the renderer can badge a story wherever it ends up.
        a.themes = themes.match(f"{a.title} {a.summary}")
        if a.themes and a.themes[0][1] >= 0.6 and a.key not in connected_keys:
            a.section = "Your themes"
        if a.key in connected_keys:
            a.section = "Connected to your data"

    sections: dict[str, list[Article]] = {}
    for name, cfg in SECTIONS.items():
        candidates = [a for a in fresh if a.section == name]
        # Geopolitics earns its place only where it plausibly reaches India.
        if name == "Geopolitics":
            candidates = [a for a in candidates
                          if extract.india_relevant(f"{a.title} {a.summary}")]
        picked = sorted(candidates, key=lambda x: -x.score)
        if picked:
            sections[name] = picked[: cfg["limit"]]

    if remember:
        stamp = _now().isoformat()
        for group in sections.values():
            for a in group:
                seen[a.key] = stamp
        _save_seen(seen)
    return sections
