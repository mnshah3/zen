"""Recent news headlines about one company, from Google News search (the morning brief's own
keyless source).

A search by name returns stories that only mention the company in passing, or are about a
different company with a similar name. So a headline is kept only when it names the company
itself, as one phrase: the name without its legal suffix ("Tata Consultancy Services"), a short
form that stays distinctive (its first two words, when the name is three or more and the two
are not generic), or the NSE symbol in capitals as a whole word ("TCS", never "oil" for OIL).
Pages that are not news are dropped:

  * stock-quote, option-chain and price-prediction pages;
  * outlets whose stories a program writes from the day's price move or a rating model
    (BOT_SOURCES), and items whose outlet is only a web address or that cite a Yahoo-style ticker
    ("BAJAJ-AUTO.NS"), the marks of machine-made pages;
  * photo galleries: a short caption of one part of a product ("Hero MotoCorp Xpulse 210
    Grille"), a run of such captions from one outlet, or a vehicle site's catalogue entry ("Hero
    MotoCorp Xoom 125 Color Matt Giallo Lime"; those sites write their news in sentence case).

When several outlets carry the same story only the newest is kept, so the panel shows different
stories rather than one six times. Headlines come newest first.

Only the headline, the outlet, the link and the time are kept: the dashboard links out, it
does not republish articles. Network failures return an empty list, never an error.
"""

from __future__ import annotations

import calendar
import re
import time
from datetime import datetime, timezone
from urllib.parse import quote_plus

import feedparser
import requests

GNEWS = "https://news.google.com/rss/search?q={q}&hl=en-IN&gl=IN&ceid=IN:en"
UA = "Mozilla/5.0 (compatible; zen-research/1.0)"
# 23 Dec 2026: a legal word is taken off only at the end of a name; "Corporation" or "Company" inside one is part of it
# ("General Insurance Corporation of India" had become "General Insurance of India", which no story writes, so GIC Re's
# page found nothing), and a leading "The" goes ("The Federal Bank", "The Indian Hotels Company": the press writes
# "Federal Bank", "Indian Hotels")
SUFFIX_END = re.compile(r"[\s,]+(?:limited|ltd\.?|private|pvt\.?|corporation|corp\.?|company|co\.?|inc\.?|plc)\.?$", re.I)
LEGAL = re.compile(r"\b(?:limited|ltd\.?|private|pvt\.?|inc\.?|plc)\b\.?", re.I)
CONNECT = {"&", "and", "of", "the", "for", "in", "on", "at", "to", "a"}
GENERIC = {"india", "indian", "the", "and", "of", "industries", "bank", "finance", "financial", "tata", "adani",
           "bajaj", "hindustan", "national", "general", "new", "first", "global", "international", "power",
           "energy", "infra", "infrastructure", "steel", "motors", "capital", "services", "technologies", "systems"}


def core_name(name: str) -> str:
    """The company's name without its legal suffix or brackets: 'Tata Consultancy Services'."""
    n = " ".join(re.sub(r"\(.*?\)", " ", name or "").split()).strip(" .,-")

    def trail(x: str) -> str:
        while (m := SUFFIX_END.search(x)) and m.start() > 0:
            x = x[:m.start()].strip(" .,-")
        return x
    n = trail(" ".join(LEGAL.sub(" ", trail(n)).split()).strip(" .,-"))
    if n.lower().startswith("the ") and len(n.split()) > 1:
        n = n[4:].strip()
    return n


def _phrase(text: str) -> str:
    """Lower case with '&' read as 'and' and runs of spaces collapsed; punctuation is kept, so a
    name never matches across it ('cheap oil: india's' does not name Oil India)."""
    t = (text or "").lower().replace("’", "'").replace("&", " and ")
    return " ".join(t.split())


def _has(text: str, phrase: str) -> bool:
    return bool(phrase) and re.search(r"(?<![a-z0-9])" + re.escape(phrase) + r"(?![a-z0-9])", text) is not None


def _short_form(core: str) -> str | None:
    """The first two words of a name of three or more, unless both are generic or the second is a joining word ("Jammu &",
    "Motor &" are fragments)."""
    words = core.split()
    if (len(words) >= 3 and not ({w.lower() for w in words[:2]} <= GENERIC)
            and words[1].lower() not in CONNECT and words[0].lower() != "the"):
        return " ".join(words[:2])
    return None


NOT_NEWS = re.compile(r"stock price, news, quote|share price (today|live)|share price update|stock quote"
                      r"|\b(share|stock) price( (nse|bse|today|live))?\s*$|\bprice prediction\b"
                      r"|\bprice target 20\d\d\b|\boption chain\b"
                      r"|\bphotos in india\b|\b(image|photo)s? gallery\b|\bwallpapers?\b"
                      # a page a program writes for every stock (23 Dec 2026: "Sun Pharma Share Price Highlights: Sun Pharma Stock
                      # Price History", about 40 a month in Mint's feed)
                      r"|\bshare price highlights\b|\bstock price history\b"
                      # 28 Dec 2026, from the owner's held and followed names: data pages ("LIC Share Price - Live NSE: LICI Stock
                      # Price & Chart", "... Capital Structure: Equity, Debt, and Shareholding Pattern"), a results page that is a
                      # form ("Waaree Energies Q2 Results 2026 - Find Waaree Energies Q2 Earnings Result") and price guesses
                      # ("Where Could Waaree Energies Share Price be in the Next 5 Years?")
                      r"|\bshare price\s*-\s*live\b|\bstock price (?:&|and) chart\b|\bcapital structure\b"
                      r"|\bresults 20\d\d\s*-\s*find\b|\bfind .{0,60}\bearnings results?\b"
                      r"|\bshare price (?:be|target|forecast) (?:in|for) (?:the )?next \d+ years\b|\bwhere (?:could|will|would) .{0,60}\bshare price be\b"
                      # 28 Dec 2026, the audit of 200 headlines: StockIQ's and Google Finance's pages for every stock, a page to
                      # compare stocks, a startup database's funding page, a live price page, a comparison table
                      r"|\b(?:trader|investor) analysis\s*\|\s*stockiq\b|\bstock price and news\s*[–-]\s*google finance\b"
                      r"|^compare with\b|\bfunding rounds? (?:&|and) list of investors\b|\bshare/stock price live\b"
                      r"|:\s*revenue, sales (?:&|and) profit 20\d\d\s*$"
                      # 28 Dec 2026, the held-out check: more pages written for every stock, index fund names, job adverts
                      r"|\bshare price, stock price today\b|\bstock overview \((?:india|bom|nse)|\b(?:financials|company & people) \|\s*\d{6}\b"
                      r"|\bcorporate actions: latest updates\b|\bstock pdf\b|\btarget share price\b|\bshare price forecast\b"
                      r"|\brecruitment 20\d\d\b|\bapply online\b|\bcrisil[- ]ibx\b|\bindex fund\b", re.I)
# a rating agency named as the source of a rating of another company or of a forecast is not news about the agency, unless the
# headline is about its own results or shares (as zen_portfolios/news_index.py's _AS_SOURCE; 28 Dec 2026: 10 of 11 Crisil items)
_AGENCY_SOURCE = re.compile(
    r"^(?!.*\b(?:q[1-4]|quarter|results?|net profit|revenue|dividend|share price|shares|stock|buyback|ceo|chief executive)\b)"
    r".*(?:\b(?:upgrade[sd]?|downgrade[sd]?|reaffirm\w*|assign\w*|ratings?|rated|outlook|says|said|expects?|estimates?|"
    r"projects?|sees|seen|pegs?|forecasts?|according to|report|survey|study|analysis|research|likely|aaa|aa\+?|aa-)\b"
    r"|:\s*(?:crisil|icra|care\s?(?:edge)?(?: ratings)?)(?:['’]s [\w .]+)?\s*(?:\|.*)?$)", re.I | re.S)
SOURCE_ONLY = {"CRISIL", "ICRA", "CARERATING"}
# a name the world uses for other things (Blue Star donuts and ships, a black box, Cheviot sheep, The Archies) is the
# company's only in a headline with a business or market word: a search by name returns the world's news (28 Dec 2026,
# held-out check: 26 of 134 such items). Applied to the search results only, never to the business feeds.
BUSINESS = re.compile(
    r"₹|\brs\.?\s?\d|\$\s?\d|\b(?:crore|cr|lakh|bn|billion|million|mn)\b|\b(?:nse|bse|sensex|nifty|sebi|rbi|nclt|gst|ipo|qip|ofs|ncds?)\b|"
    r"\b(?:shares?|stocks?|ltd|limited|q[1-4]|fy\s?'?\d{2}|h[12]fy\d{2}|results?|profit|revenue|earnings|ebitda|margins?|dividend|"
    r"buyback|ceo|cfo|md|cmd|chairman|board|directors?|promoter|stake|acqui\w+|merger|demerger|orders?|contracts?|deal|tenders?|"
    r"bids?|plants?|capacity|capex|launch\w*|units?|subsidiary|wos|arm|india|indian|tax|penalty|raids?|court|tribunal|ratings?|"
    r"broker\w*|analysts?|coverage|target|upside|investors?|markets?|sales|exports?|customers?|employees|workers|company|firm|"
    r"group|fund\s?rais\w*|raises?|invest\w*|expan\w*|growth|business|agreement|partner\w*|ties? up|joint venture|jv|nod|"
    r"approv\w*|reclassif\w*|incorporat\w*|trading window|cyber\w*|outage|recall\w*|fire|strike|insolvency|default|loans?|"
    r"bank|nbfc|aum|demat|policy|govt|government|centre|ministry|tariffs?|demand|enforcement|operations|cinemas?|stores?|"
    r"eyes|falls?|rises?|jumps?|surges?|tanks?|slumps?|gains?|crash\w*|rall(?:y|ies)|plunges?|soars?)\b", re.I)
# a company whose whole name is also a given name: "Atul" followed by a surname is a person (28 Dec 2026: Atul Bora, Atul
# Patel, Atul Sharma and the composers Ajay-Atul reached Atul Ltd's page)
PERSON_NAMED = {"ATUL": re.compile(r"\bAtul\b(?! [A-Z][a-z]+\b)(?<![–-]Atul)|\bAtul (?:Ltd|Limited|Q[1-4]|Industries|Products)\b")}
# text sent as UTF-8 and read as Windows-1252 somewhere on its way ("â‚¹2 Lakh" for "₹2 Lakh"), put back where it reads cleanly
_MOJIBAKE = re.compile("[\u00c2\u00c3\u00e2][\u0080-\u00bf\u20ac\u201a\u0192\u201e\u2026\u2020\u2021\u02c6\u2030\u0160\u2039\u0152\u017d"
                       "\u2018\u2019\u201c\u201d\u2022\u2013\u2014\u02dc\u2122\u0161\u203a\u0153\u017e\u0178]")


def unmangle(text: str) -> str:
    """Text whose UTF-8 was read as Windows-1252, decoded again; anything else unchanged."""
    if not text or not _MOJIBAKE.search(text):
        return text
    try:
        return text.encode("cp1252").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return text
# outlets that publish machine-written notes on each day's price move or a rating model's output
BOT_SOURCES = {"ad hoc news", "marketsmojo", "univest",
               # 23 Dec 2026, the outlets the search brought to the owner's held and followed names in the week to 22 Dec:
               # notes a program writes from filings, prices or a model (scanx.trade 53, Kalkine India 23, TradingView 17,
               # Simply Wall St 7, Traders Union 6, Multibagg AI 4), and pages that are not news (IMDb, Sofascore, YouTube,
               # LinkedIn, Robinhood, Dealroom); regional copies of a story already carried elsewhere
               "scanx.trade", "kalkine india", "kalkine media", "tradingview", "simply wall st", "simply wall st.",
               "traders union", "multibagg ai", "markhub24", "equitypandit", "flipitmoney", "sahi", "tipranks", "trefis",
               "marketbeat", "stocktitan", "imdb", "sofascore", "youtube", "linkedin", "robinhood", "dealroom",
               "fundsforngos", "motorcycles data", "yahoo finance uk", "yahoo finance australia", "yahoo! finance canada",
               "investing.com south africa", "fashionnetwork france", "fashionnetwork deutschland"}
# one outlet under several names in the search's results
OUTLET = {"the economic times": "Economic Times", "economictimes": "Economic Times", "cnbc tv18": "CNBC-TV18",
          "cnbctv18": "CNBC-TV18", "livemint": "Mint", "mint": "Mint", "moneycontrol.com": "Moneycontrol",
          "moneycontrol": "Moneycontrol", "the financial express": "Financial Express", "financial express": "Financial Express",
          "the hindu businessline": "BusinessLine", "businessline": "BusinessLine", "business standard": "Business Standard",
          "ndtv profit": "NDTV Profit"}


def outlet(src: str | None) -> str | None:
    """The outlet's one name ("The Economic Times" and "Economic Times" are one)."""
    s = (src or "").strip()
    return OUTLET.get(s.lower(), s) or None


def english(title: str) -> bool:
    """Whether a headline is written in English: most of its letters are Latin (a Korean daily's copy of a story is not)."""
    letters = [ch for ch in title if ch.isalpha()]
    return bool(letters) and sum(ch.isascii() for ch in letters) >= 0.7 * len(letters)
TICKER = re.compile(r"\b[A-Z0-9&-]+\.(NS|BO)\b")
GALLERY_HEAD, GALLERY_TAIL = 4, 3      # shared leading words, and the longest tail that still reads as a caption
# a short title that ends in the name of a vehicle part or a view is a picture's caption
CAPTION = re.compile(r"\b(three quarter|side stand|grille|head ?lamps?|tail ?lamps?|tail ?lights?|instrument cluster"
                     r"|(alloy |front |rear )?wheels?|(front|rear|side|top) (view|profile))\s*$", re.I)
CAPTION_WORDS = 9
# vehicle sites whose model catalogue (colours, parts, views) shows up in news search; their own
# headlines are in sentence case, their catalogue entries capitalise every word
CATALOGUE_SOURCES = {"autocar india", "bikewale", "carwale", "bikedekho", "cardekho", "zigwheels"}
STOP = {"a", "an", "the", "and", "or", "of", "in", "on", "at", "to", "for", "with", "by", "from", "as", "is", "its",
        "it", "after", "over", "into", "up", "us", "rs", "inr", "crore", "cr", "lakh", "share", "shares", "stock",
        "stocks", "ltd", "limited",
        # 23 Dec 2026: words every kind of headline writes ("Alembic Pharma gets FDA nod for Riociguat" and "Lupin, Alembic
        # get FDA nod for depression drug" are two stories, not one)
        "get", "gets", "got", "says", "said", "see", "sees", "set", "sets", "will", "may", "can", "new", "more", "than",
        "how", "why", "what", "here", "this", "that", "amid", "despite", "vs", "check", "details", "know"}


def _catalogue_entry(title: str, src: str) -> bool:
    if (src or "").strip().lower() not in CATALOGUE_SOURCES:
        return False
    words = [w for w in title.split() if w[:1].isalpha()]
    return len(title.split()) <= 10 and bool(words) and all(w[0].isupper() for w in words)


def _bad_source(src: str) -> bool:
    s = (src or "").strip().lower()
    return s in BOT_SOURCES or s.startswith(("http://", "https://", "www."))


def _galleries(items: list[dict]) -> set:
    """(outlet, leading words) of photo-gallery runs: two or more items from one outlet that share
    their first GALLERY_HEAD words and differ only in a caption of at most GALLERY_TAIL words."""
    groups: dict = {}
    for x in items:
        w = _phrase(x["t"]).split()
        if len(w) > GALLERY_HEAD:
            groups.setdefault((x["src"], tuple(w[:GALLERY_HEAD])), []).append(len(w) - GALLERY_HEAD)
    return {k for k, tails in groups.items() if len(tails) >= 2 and max(tails) <= GALLERY_TAIL}


def _gallery_key(x: dict) -> tuple:
    return (x["src"], tuple(_phrase(x["t"]).split()[:GALLERY_HEAD]))


def _words(title: str, core: str) -> set:
    """A headline's distinctive words: no stop words, none of the company's own name, '1,300' read
    as '1300', a plural's final s dropped."""
    own = set(re.findall(r"[a-z0-9]+", _phrase(core)))
    t = re.sub(r"(?<=\d),(?=\d)", "", _phrase(title))
    out = set()
    for w in re.findall(r"[a-z0-9]+", t):
        if len(w) < 2 or w in STOP or w in own:
            continue
        out.add(w[:-1] if len(w) > 3 and w.endswith("s") else w)
    return out


def same_story(a: set, b: set) -> bool:
    """Two headlines tell the same story when they share at least three distinctive words and those
    make up half or more of the shorter one."""
    n = len(a & b)
    return n >= 3 and n / min(len(a), len(b)) >= 0.5


# a company named only as the client of another's order is not the story's company: "Dilip Buildcon bags ₹579 crore EPC order
# from NBCC", "ONGC awards ₹1,200 crore contract to Deep Industries" are the contractor's (28 Dec 2026, the Fundamental view's
# check). The client's part: after the order words, "from X" or "by X" to the next comma; before "awards ... contract ... to" or "declares ... lowest bidder".
_ORDER_WIN = re.compile(r"\b(?:bags?|bagged|wins?|won|secures?|secured|receives?|received|gets?|got|lands?|landed|grabs?|bags)\b"
                        r"[^|:;]{0,80}?\b(?:orders?|contracts?|projects?|works?|loa|letters? of (?:award|intent)|deals?|tenders?|mandates?)\b", re.I)
_CLIENT = re.compile(r"\b(?:from|by)\s+[^,|:;()]+", re.I)
# the client named before "awards ... contract ... to" or "declares ... lowest bidder", at the start or after "as", "after"...
_AWARDS = re.compile(r"(?:^|\b(?:after|as|when|once|while)\s+)((?:(?!\b(?:after|as|when|once|while)\b)[^,|:;]){1,60}?)"
                     r"(?=\s+(?:(?:awards?|awarded|gives?)\b(?=[^|:;]{0,60}\b(?:orders?|contracts?|projects?|works?|deals?)\b[^|:;]{0,60}\bto\b)"
                     r"|(?:declares?|names?)\s+(?!as\b|the\b|lowest\b|l-?1\b)(?=[^|:;]{0,40}\b(?:lowest bidder|l-?1 bidder|l-?1)\b)))", re.I)


def without_client(title: str) -> str:
    """The headline without the part that names an order's client (see _ORDER_WIN), or the headline as it is."""
    t = title or ""
    m = _AWARDS.search(t)
    if m and m.group(1).strip():
        t = t[:m.start(1)] + " " + t[m.end(1):]
    w = _ORDER_WIN.search(t)
    if w:
        t = t[:w.end()] + _CLIENT.sub(" ", t[w.end():])
    return t


def mentions(title: str, name: str, symbol: str) -> bool:
    """Whether a headline names the company: its name or a distinctive short form as one phrase,
    or its NSE symbol written in capitals as a whole word; not where it is named only as the client of another's order."""
    rest = without_client(title)
    if rest != (title or "") and not _mentions(rest, name, symbol):
        return False
    return _mentions(title, name, symbol)


def _mentions(title: str, name: str, symbol: str) -> bool:
    sym = (symbol or "").upper()
    if sym in PERSON_NAMED and not PERSON_NAMED[sym].search(title or ""):
        return False
    if sym in SOURCE_ONLY and _AGENCY_SOURCE.search(title or ""):
        return False
    t = _phrase(title)
    core = core_name(name)
    if _has(t, _phrase(core)):
        return True
    short = _short_form(core)
    if short and _has(t, _phrase(short)):
        return True
    return len(sym) >= 3 and re.search(r"(?<![A-Za-z0-9])" + re.escape(sym) + r"(?![A-Za-z0-9])", title or "") is not None


def _key(title: str) -> str:
    return re.sub(r"[^a-z0-9]", "", title.lower())[:80]


def headlines(name: str, symbol: str, days: int = 7, limit: int = 6, timeout: int = 15) -> list[dict]:
    """[{t, src, u, dt}] newest first: headline, outlet, link, ISO time (UTC)."""
    core = core_name(name)
    if not core:
        return []
    url = GNEWS.format(q=quote_plus(f'"{core}" when:{int(days)}d'))
    try:
        r = requests.get(url, headers={"User-Agent": UA, "Accept": "application/rss+xml,*/*"}, timeout=timeout)
        r.raise_for_status()
        feed = feedparser.parse(r.content)
    except Exception:                                                # noqa: BLE001
        return []
    out, seen = [], set()
    for e in feed.entries or []:
        raw = (e.get("title") or "").strip()
        src = ((e.get("source") or {}).get("title") or "").strip()
        title = unmangle(raw[: -len(src) - 3].strip() if src and raw.endswith(" - " + src) else raw)
        if (not title or _bad_source(src) or not english(title) or NOT_NEWS.search(title) or TICKER.search(title)
                or (len(title.split()) <= CAPTION_WORDS and CAPTION.search(title)) or _catalogue_entry(title, src)
                or not mentions(title, name, symbol) or not BUSINESS.search(title)):
            continue
        k = _key(title)
        if k in seen:
            continue
        seen.add(k)
        when = None
        if e.get("published_parsed"):
            # feedparser gives UTC; time.mktime would read it as local time (right only on a UTC machine)
            when = datetime.fromtimestamp(calendar.timegm(e.published_parsed), tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        link = e.get("link") or ""
        if not link.startswith("https://"):
            continue
        out.append({"t": title, "src": outlet(src), "u": link, "dt": when})
    gal = _galleries(out)
    out = [x for x in out if _gallery_key(x) not in gal]
    out.sort(key=lambda x: x["dt"] or "", reverse=True)
    kept, kept_words = [], []
    for x in out:
        w = _words(x["t"], core)
        if any(same_story(w, k) for k in kept_words):
            continue
        kept.append(x)
        kept_words.append(w)
    return kept[:limit]


def for_companies(companies: dict[str, str], days: int = 7, limit: int = 6, pause: float = 0.6) -> dict[str, list]:
    """{symbol: headlines} for {symbol: name}, one search each, politely spaced."""
    out = {}
    for i, (sym, name) in enumerate(companies.items()):
        if i:
            time.sleep(pause)
        out[sym] = headlines(name, sym, days=days, limit=limit)
    return out
