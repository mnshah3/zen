"""Economic headlines by country, from the GDELT Project's Global Knowledge Graph (gdeltproject.org: free to use with the project
named and linked). Every fifteen minutes GDELT publishes a file of the articles it read, with each page's own title; this keeps the
English titles that name a country and an economic subject. Fixed rules, no model.

A headline is a country's when its title names the country, its people, its central bank or its currency (NAMES), and names a
subject of KINDS. Kept once however many outlets carry it. Left out: press-release wires, syndication farms, automated market
pages and outlets a government runs to speak for itself (OUT), opinion, sport and advertising (NOT_NEWS). Only the title, the
outlet's address, the link and the time are kept: the page links out.
"""
from __future__ import annotations

import html
import io
import re
import zipfile
from datetime import datetime, timedelta, timezone

FILE = "https://data.gdeltproject.org/gdeltv2/{t}.gkg.csv.zip"
LAST = "https://data.gdeltproject.org/gdeltv2/lastupdate.txt"
STEP = timedelta(minutes=15)
DAYS = 14                      # a headline is kept this long
PER_COUNTRY = 12

NAMES = {
    "USA": r"\bU\.S\.|\bUS\b(?!\$)|United States|(?<!Latin )(?<!South )(?<!Central )(?<!North )\bAmericans?\b(?! Samoa)|Federal Reserve|\bFed\b(?! Cup)|Wall Street|Treasury yields?",
    "CHN": r"\bChina\b|\bChinese\b|\bBeijing\b|\bPBOC\b|\byuan\b|\brenminbi\b", "JPN": r"\bJapan(?:ese)?\b|\bBOJ\b|Bank of Japan|\byen\b",
    "DEU": r"\bGerman(?:y|s)?\b|Bundesbank", "GBR": r"\bUK\b|\bU\.K\.|\bBritain\b|\bBritish\b(?! Columbia)|Bank of England|\bBoE\b|\bsterling\b",
    "FRA": r"\bFrance\b|\bFrench\b", "ITA": r"\bItal(?:y|ian)\b", "CAN": r"\bCanad(?:a|ian)s?\b|\bloonie\b", "BRA": r"\bBrazil(?:ian)?\b|\bCopom\b",
    "RUS": r"\bRussian?\b|\broubles?\b|\brubles?\b|\bKremlin\b", "KOR": r"South Korean?\b|Bank of Korea|\bBOK\b", "AUS": r"\bAustralian?\b|\bRBA\b|\bAussie\b",
    "MEX": r"(?<!New )\bMexic(?:o|an)\b|\bBanxico\b", "ESP": r"\bSpain\b|\bSpanish\b", "IDN": r"\bIndonesian?\b|\brupiah\b", "NLD": r"\bNetherlands\b|\bDutch\b",
    "SAU": r"\bSaudi\b", "TUR": r"\bT(?:u|ü)rki(?:ye|sh)\b|\bTurkey\b|\bTurkish\b|\blira\b(?! \(?Leban)", "CHE": r"\bSwitzerland\b|\bSwiss\b", "POL": r"\bPoland\b|\bPolish\b|\bzloty\b",
    "TWN": r"\bTaiwan(?:ese)?\b", "BEL": r"\bBelgi(?:um|an)\b", "ARG": r"\bArgentin(?:a|e|ian)\b|\bMilei\b", "SWE": r"\bSwed(?:en|ish)\b|\bRiksbank\b",
    "IRL": r"(?<!Northern )(?<!New )\bIreland\b|(?<!Northern )\bIrish\b", "ISR": r"\bIsraeli?\b", "ARE": r"\bUAE\b|\bEmirati?\b|\bEmirates\b(?! (?:airline|NBD))|\bDubai\b|Abu Dhabi",
    "SGP": r"\bSingapore(?:an)?\b", "THA": r"\bThai(?:land)?\b|\bbaht\b", "AUT": r"\bAustrian?\b", "NOR": r"\bNorw(?:ay|egian)\b|Norges Bank", "VNM": r"\bVietnam(?:ese)?\b",
    "PHL": r"\bPhilippines?\b|\bFilipino\b|Bangko Sentral", "BGD": r"\bBangladeshi?\b|\btaka\b", "MYS": r"\bMalaysian?\b|\bringgit\b|Bank Negara", "DNK": r"\bDenmark\b|\bDanish\b",
    "COL": r"\bColombian?\b", "ZAF": r"South African?\b|\bSARB\b", "HKG": r"Hong Kong", "EGY": r"\bEgypt(?:ian)?\b", "PAK": r"\bPakistani?\b", "ROU": r"\bRomanian?\b", "CHL": r"\bChile(?:an)?\b",
    "IRN": r"\bIran(?:ian)?\b", "CZE": r"\bCzech\b", "FIN": r"\bFinland\b|\bFinnish\b", "PRT": r"\bPortug(?:al|uese)\b", "PER": r"\bPeru(?:vian)?\b", "KAZ": r"\bKazakh(?:stan)?\b",
    "GRC": r"\bGreece\b|\bGreek\b", "IRQ": r"\bIraqi?\b", "NZL": r"New Zealand|\bRBNZ\b", "DZA": r"\bAlgerian?\b", "HUN": r"\bHungar(?:y|ian)\b|\bforint\b", "QAT": r"\bQatari?\b",
    "UKR": r"\bUkrain(?:e|ian)\b|\bhryvnia\b", "KWT": r"\bKuwaiti?\b", "MAR": r"\bMorocc(?:o|an)\b", "NGA": r"\bNigerian?\b|\bnaira\b", "KEN": r"\bKenyan?\b", "GHA": r"\bGhana(?:ian)?\b|\bcedi\b",
    "ETH": r"\bEthiopian?\b", "LKA": r"\bSri Lankan?\b", "NPL": r"\bNepal(?:ese|i)?\b", "MMR": r"\bMyanmar\b", "IND": r"\bIndia(?:n|’s|'s)?\b(?! Wells)|\bRBI\b|\brupee\b",
    "TZA": r"\bTanzanian?\b", "UGA": r"\bUgandan?\b", "ZMB": r"\bZambian?\b|\bkwacha\b", "ZWE": r"\bZimbabwe(?:an)?\b", "AGO": r"\bAngolan?\b", "CIV": r"Ivory Coast|C(?:o|ô)te d.Ivoire", "VEN": r"\bVenezuelan?\b",
    "ECU": r"\bEcuador(?:ean|ian)?\b", "BGR": r"\bBulgarian?\b", "HRV": r"\bCroatian?\b", "SRB": r"\bSerbian?\b", "ISL": r"\bIceland(?:ic)?\b", "OMN": r"\bOmani?\b", "BHR": r"\bBahraini?\b", "JOR": r"\bJordanian\b|\bJordan(?:'s|’s) (?:economy|exports|GDP|inflation|central bank)",
    "LBN": r"\bLeban(?:on|ese)\b", "TUN": r"\bTunisian?\b", "LBY": r"\bLibyan?\b", "SEN": r"\bSenegal(?:ese)?\b", "RWA": r"\bRwandan?\b", "MOZ": r"\bMozambi(?:que|can)\b", "UZB": r"\bUzbek(?:istan)?\b", "AZE": r"\bAzerbaijani?\b",
    "ARM": r"\bArmenian?\b", "GEO": r"\bGeorgian? (?:economy|central bank|lari|GDP|inflation)|\bTbilisi\b", "KHM": r"\bCambodian?\b", "LAO": r"\bLaos\b|\bLao\b", "MNG": r"\bMongolian?\b(?<!Inner Mongolia)", "CUB": r"\bCuban?\b", "JAM": r"\bJamaican?\b",
    "TTO": r"\bTrinidad\b", "PAN": r"\bPanama(?:nian)?\b", "CRI": r"Costa Rican?\b", "DOM": r"Dominican Republic", "BOL": r"\bBolivian?\b", "URY": r"\bUruguay(?:an)?\b", "PRY": r"\bParaguay(?:an)?\b", "FJI": r"\bFiji(?:an)?\b",
    "BWA": r"\bBotswana\b", "NAM": r"\bNamibian?\b", "MUS": r"\bMauritius\b", "MWI": r"\bMalawi(?:an)?\b", "BLR": r"\bBelarus(?:ian)?\b", "SVK": r"\bSlovak(?:ia)?\b", "SVN": r"\bSloveni(?:a|an)\b", "LTU": r"\bLithuanian?\b",
    "LVA": r"\bLatvian?\b", "EST": r"\bEstonian?\b", "CYP": r"\bCyp(?:rus|riot)\b", "MLT": r"\bMalt(?:a|ese)\b", "LUX": r"\bLuxembourg\b", "AFG": r"\bAfghan(?:istan)?\b", "SYR": r"\bSyrian?\b", "YEM": r"\bYemeni?\b", "SDN": r"(?<!South )\bSudan(?:ese)?\b",
    "SSD": r"South Sudan(?:ese)?\b", "SOM": r"\bSomali(?:a)?\b", "COD": r"DR Congo|Democratic Republic of (?:the )?Congo|\bDRC\b", "CMR": r"\bCameroon(?:ian)?\b", "NER": r"\bNiger\b(?! Delta)", "MLI": r"\bMalian?\b", "BFA": r"Burkina Faso", "BEN": r"\bBenin\b(?! City)",
    "TGO": r"\bTogo(?:lese)?\b", "GAB": r"\bGabon(?:ese)?\b", "SLE": r"Sierra Leone", "LBR": r"\bLiberian?\b", "GMB": r"\bGambian?\b", "MDG": r"\bMadagascar\b", "PNG": r"Papua New Guinea|\bPNG\b", "GTM": r"\bGuatemalan?\b", "HND": r"\bHonduran?s?\b",
    "NIC": r"\bNicaraguan?\b", "SLV": r"El Salvador", "HTI": r"\bHaitian?\b", "GUY": r"\bGuyan(?:a|ese)\b", "SUR": r"\bSurinam(?:e|ese)\b", "BRB": r"\bBarbad(?:os|ian)\b", "BHS": r"\bBaham(?:as|ian)\b", "MDV": r"\bMaldiv(?:es|ian)\b", "BTN": r"\bBhutan(?:ese)?\b",
    "BRN": r"\bBrunei\b", "KGZ": r"\bKyrgyz(?:stan)?\b", "TJK": r"\bTajik(?:istan)?\b", "TKM": r"\bTurkmenistan\b", "MDA": r"\bMoldovan?\b", "ALB": r"\bAlbanian?\b", "BIH": r"\bBosnian?\b", "MKD": r"North Macedonian?\b", "MNE": r"\bMontenegrin\b|\bMontenegro\b",
    "XKX": r"\bKosovo\b", "PSE": r"\bPalestinian\b|West Bank", "PRK": r"North Korean?\b", "MAC": r"\bMacau\b|\bMacao\b", "EMU": r"\bECB\b|European Central Bank|\beuro ?zone\b|\beuro area\b"}

MONEY = r"(?:yen|yuan|rupee|lira|peso|naira|rupiah|ringgit|won|baht|rouble|ruble|sterling|dollar|euro|franc|rand|zloty|cedi|taka|dirham|riyal|shilling|kwacha|real|krona|krone|forint|hryvnia|currency)"
MOVES = r"(?:falls?|fell|slides?|slid|rises?|rose|gains?|weakens?|weakened|strengthens?|slips?|hits?|drops?|firms?|steadies|plunges?|tumbles?|edges?|depreciat\w*|appreciat\w*|closes|opens|settles|at (?:a )?record)"
KINDS = [                                                     # the first that fits names the headline's subject
    ("rates", r"(?:interest|policy|repo|benchmark|key|lending|cash) rates?\b|\brate (?:cuts?|hikes?|decision|pause|rises?|increase|call)\b|\b(?:cuts?|hikes?|raises?|holds?|keeps?|leaves?) (?:its |the |key |benchmark |main |policy )*(?:interest |lending )?rates?\b|central bank|monetary policy|\bFed\b|\bECB\b|\bBOJ\b"),
    ("prices", r"\binflation(?:ary)?\b|\bdeflation\b|consumer prices?|\bCPI\b|\bPPI\b|producer prices|cost of living|fuel (?:prices?|subsid)|food prices"),
    ("currency", rf"\b{MONEY} {MOVES}\b|\bdevalu\w+|(?:foreign exchange|forex|foreign) reserves|capital controls|exchange rate"),
    ("trade", r"\b(?:exports|imports)\b|\btrade (?:deals?|deficit|surplus|war|talks|pact|gap|agreement|balance|curbs)\b|\btariffs?\b|free[- ]trade|\bFTA\b|(?:export|import) (?:ban|curbs?|controls?|dut(?:y|ies)|quotas?)|current account"),
    ("jobs", r"\bunemployment\b|\bjobless\b|\bpayrolls\b|jobs report|labou?r market|minimum wage"),
    ("budget", r"\bbudget (?:deficit|surplus|gap|plan|cuts?)|\b(?:draft|national|annual|federal|state|20\d\d) budget\b|\bfiscal\b|(?:public|national|external|sovereign|government|foreign) debt|debt[- ]to[- ]GDP|debt (?:relief|restructuring|crisis|sustainability)|bond yields?|sovereign (?:bond|rating|wealth)|credit rating|\bIMF\b|World Bank|\bVAT\b"),
    ("growth", r"\bGDP\b|gross domestic|\brecession\b|\bstagflation\b|\beconomic (?:growth|outlook|slowdown|recovery|crisis|activity)\b|(?<!digital )(?<!rural )(?<!creative )(?<!blue )(?<!green )(?<!circular )(?<!gig )(?<!local )\beconomy\b|\bPMI\b|factory (?:output|activity|orders)|manufacturing activity|industrial (?:output|production)|retail sales|foreign (?:direct )?investment|\bFDI\b|oil (?:output|production|exports)|\bremittances\b"),
]
NOT_NEWS = re.compile(
    r"\b(?:opinion|editorial|op-ed|column|letters?:|podcast|horoscope|quiz|obituary|cricket|PSL|IPL|players?|football|soccer|rugby|tennis|olympics?|world cup|coach|T20|ODI|wickets?|episode|movie|film|album|economy (?:class|seats?)|webinar|"
    r"market (?:size|report|research|forecast|share)|CAGR|20\d\d-20\d\d|price target|stocks? to (?:buy|watch)|\bETFs?\b|press release|sponsored|crossword|dear abby|how to\b|lottery|personal loan|credit cards?|calculator|best .{0,20}rates|CD rates|"
    r"savings rates|HELOC|refinanc\w+|bitcoin|crypto\w*|recipe|gift|sweepstakes|webcast|money questions|military|arms|weapons|CPI ?\(M\)?|(?:electricity|power|gas|water|telecom|mobile|industrial electricity) tariffs?|latest (?:business )?news|salt|digital economy)\b|\?$|^(?:watch|photos?|video|live):", re.I)
OUT = re.compile(
    r"iheart|openpr|targetednews|prnewswire|globenewswire|businesswire|accesswire|newswire|einpresswire|streetinsider|marketscreener|(?:^|\.)fool\.com|benzinga|zacks|patch\.com|bignewsnetwork|webindia123|menafn|cedarnews|ghanamma|el-balad|"
    r"townhall|americanthinker|investmentwatchblog|zerohedge|thegatewaypundit|(?:^|\.)sana\.sy|breitbart|naturalnews|globalresearch|infowars|sputnik|(?:^|\.)rt\.com|presstv|cgtn|xinhua|globaltimes|people\.cn|chinadaily|ecns\.cn|bjreview|cctv|news\.cn|pravdareport|floridastatesman|shockya|worldtribune|(?:^|\.)tass\.|kcna|telesur|sb\.by|belta\.by|zerohedge|wnd\.com|theepochtimes|"
    r"fxstreet|investing\.com|dailymail|mirror\.co|express\.co|thesun|dailystar|dailyrecord|walesonline|birminghammail|ibtimes|(?:gazette|sun|star|herald|news|times)\.net$|"
    r"^(?:indiagazette|iraqsun|cambodiantimes|southeastasiapost|asiabulletin|nigeriasun|newzealandstar|philippinetimes|chinanationalnews|irishsun|britainnews|africaleader|zimbabwestar|kenyastar|japanherald|singaporestar|malaysiasun|thailandnews|vietnamtribune|srilankasource|"
    r"russiaherald|uzbekistannews|tajikistannews|turkmenistannews|iranherald|israelherald|afghanistansun|pakistantelegraph|bangladeshsun|nepalnational|myanmarnews|indonesianews|australianherald|canadastandard|mexicostar|brazilsun|argentinastar)\.", re.I)
_NAMES = {k: re.compile(v) for k, v in NAMES.items()}
_KINDS = [(k, re.compile(v, re.I)) for k, v in KINDS]
_OTHER_RUPEE = {"PAK", "LKA", "NPL", "MUS"}


def clean(title: str) -> str:
    """The title without the outlet's own name at its end."""
    t = re.sub(r"\s+", " ", html.unescape(html.unescape(title or ""))).strip()
    for _ in range(2):
        cut = re.sub(r"\s+(?:\||–|—|-|::|»|•)\s+[^|–—•»]{2,45}$", "", t)
        t = cut if len(cut) >= 28 else t
    t = re.sub(r"^\[[^\]]{2,20}\]\s*|^[A-Z][A-Z -]{4,16} - ", "", t)        # [INTERVIEW], YEAR-ENDER -
    lead = re.match(r"^[^|–—]{3,24}?\s(?:\||–|—|-)\s+(.{40,})$", t)       # the outlet's name in front, when the rest still names a country
    if lead and countries(lead.group(1)):
        t = lead.group(1)
    return t.strip(" |-–—")


def countries(title: str) -> list[str]:
    """The countries a title names, in the order it names them, three at most; none when the title only borrows a word."""
    hit = sorted((m.start(), k) for k, r in _NAMES.items() for m in [r.search(title)] if m)
    ks = [k for _, k in hit]
    if "IND" in ks and _OTHER_RUPEE & set(ks) and not re.search(r"\bIndian?\b|\bRBI\b", title):
        ks.remove("IND")                                      # Pakistan's rupee, Sri Lanka's
    return ks[:3] if len(ks) <= 4 else []                     # a title that lists five countries is about none of them


def kind(title: str) -> str | None:
    return next((k for k, r in _KINDS if r.search(title)), None)


def keep(title: str, domain: str) -> tuple[str, list[str], str] | None:
    """(title, countries, kind) for a headline that is kept, else None."""
    if OUT.search(domain or ""):
        return None
    t = clean(title)
    if not 28 <= len(t) <= 160 or NOT_NEWS.search(t) or not re.search(r"[a-z]", t):
        return None
    k = kind(t)
    c = countries(t) if k else []
    return (t, c, k) if c else None


def story(title: str) -> str:
    """A key under which the same story's repeats fall together: its first eight words that carry meaning."""
    return " ".join([w for w in re.sub(r"[^a-z0-9% ]", " ", title.lower()).split() if len(w) > 2 or w.isdigit()][:8])


def articles(data: bytes):
    """(time, domain, url, title) of each article in one GDELT file."""
    z = zipfile.ZipFile(io.BytesIO(data))
    for line in z.read(z.namelist()[0]).decode("utf-8", "replace").split("\n"):
        c = line.split("\t")
        if len(c) < 27:
            continue
        m = re.search(r"<PAGE_TITLE>(.*?)</PAGE_TITLE>", c[26])
        if m and c[4].startswith("http"):
            yield c[1], c[3], c[4], m.group(1)


def slots(since: datetime | None, upto: datetime, most: int) -> list[datetime]:
    """The quarter-hours after `since` up to `upto`, the newest `most` of them, oldest first."""
    out, t = [], upto
    while len(out) < most and (since is None or t > since):
        out.append(t)
        t -= STEP
    return out[::-1]


def merge(old: list[dict], new: list[dict], now: datetime) -> list[dict]:
    """The kept stories, newest first: none older than DAYS, a story once (its earliest report), PER_COUNTRY for a country."""
    floor = (now - timedelta(days=DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    seen, out, n = {}, [], {}
    for r in sorted(old + new, key=lambda r: r["dt"]):
        if r["dt"] >= floor:
            seen.setdefault(story(r["t"]), r)
    for r in sorted(seen.values(), key=lambda r: r["dt"], reverse=True):
        c = [x for x in r["c"] if n.get(x, 0) < PER_COUNTRY]
        if c:
            for x in r["c"]:
                n[x] = n.get(x, 0) + 1
            out.append(r)
    return out


def stamp(t: str) -> datetime:
    return datetime.strptime(t, "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc)
