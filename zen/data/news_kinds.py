"""What kind of news a headline or a filing is, by fixed word lists (23 Dec 2026, the owner: "make it really good";
10 Nov: "analyse how price moves based on news, macros").

No model reads anything here: a headline's kind is the first list below whose words it holds, in the order written, and a
filing's kind comes from NSE's own subject line (the words before its colon, zen/data/filing_types.py) with a few words of
the subject for accidents and for which officer left or joined. The lists were written from the 15,453 business-press
headlines stored 24 Oct to 23 Dec 2026 and NSE's subtypes of 2022 to 2026; tests/test_news_kinds.py holds the cases.

KINDS, in the order a headline is tried (the first that fits wins, so "fire at the plant" is an accident before it is
capacity, and a downgrade by Moody's is a rating action before it is a broker's call):

  recall      a product recalled: vehicles, drugs, devices (28 Dec 2026)
  accident    a fire, an explosion, a fatal accident, a strike or lockout, a cyber attack or an outage
  distress    a default, insolvency, a resolution plan, liquidation (a lender's NPAs are its asset quality, not its own
              default: results when reported, else no kind)
  regulation  a regulator's or tax authority's action against the company: an order, a penalty, a ban, a show-cause notice,
              a search, a warning letter or observations from the US FDA
  litigation  a court, a tribunal, an arbitration, a lawsuit (a court's or tribunal's approval of a merger or demerger is
              the deal's: mna)
  operations  a month's or a quarter's operating figures: sales, volumes, cargo, output, a lender's business update
              (28 Dec 2026)
  results     a quarter's or a year's figures
  rating      a credit rating agency's action (CRISIL, ICRA, CARE, India Ratings, Fitch, Moody's, S&P ...)
  promoter    the promoter's buying, selling or pledging, a block or bulk deal, an offer for sale
  orders      an order, a contract, a project or a tender won
  mna         an acquisition, a merger or demerger, a business split off, a stake bought or sold, an open offer, a joint
              venture, a delisting
  fundraise   a QIP, a rights or preferential issue, bonds or NCDs, an IPO of the company or a unit
  management  a chief executive, managing director, finance head or chairman appointed, leaving or dying
  broker      a brokerage's rating or target price
  capacity    a plant commissioned, capacity added, capital spending
  approval    an approval, a licence or a product launch
  payout      a dividend, a bonus, a split, a buyback
  outlook     the company's own targets, guidance or plans

and for a headline that names no company kind, the economy and markets (MACRO): crude, rates, rupee, monsoon, policy,
economy (inflation, growth, industrial output).

MATERIAL: the kinds that change what a company is worth or what it may do (MATERIAL below). A broker's call, a payout, the
company's own outlook and the economy are shown, never put first.
"""

from __future__ import annotations

import re

KINDS = {
    "recall": "Product recall",
    "accident": "Accident, fire, strike or outage",
    "distress": "Default or insolvency",
    "regulation": "Regulator's action or penalty",
    "litigation": "Litigation",
    "operations": "Monthly sales, volume or output",
    "results": "Results",
    "rating": "Credit rating action",
    "promoter": "Promoter action or block deal",
    "mna": "Acquisition, merger or stake sale",
    "orders": "Order or contract",
    "fundraise": "Fund raising",
    "management": "Management change",
    "capacity": "Capacity or capital spending",
    "approval": "Approval, licence or launch",
    "broker": "Broker's call",
    "payout": "Dividend, bonus, split or buyback",
    "outlook": "Company's outlook",
    "query": "Exchange asked about a report",
    "crude": "Crude oil",
    "rates": "Interest rates",
    "rupee": "Rupee",
    "monsoon": "Monsoon and crops",
    "policy": "Government policy",
    "economy": "Economic data",
}
MATERIAL = frozenset({"recall", "operations", "accident", "distress", "regulation", "litigation", "results", "rating",
                      "promoter", "mna", "orders", "fundraise", "management", "capacity", "approval"})
MACRO = ("crude", "rates", "rupee", "monsoon", "policy", "economy")

_BROKERS = (r"jefferies|morgan stanley|goldman(?: sachs)?|nomura|clsa|citi(?:group)?|jp ?morgan|ubs|bernstein|macquarie|"
            r"motilal oswal|kotak (?:institutional equities|securities|neo)|icici securities|axis (?:securities|direct|capital)|"
            r"nuvama|emkay|ambit|hsbc|bofa(?: securities)?|investec|antique|elara|systematix|prabhudas lilladher|pl capital|"
            r"sharekhan|anand rathi|choice broking|geojit|centrum|dolat|yes securities|mirae asset|bob capital|sbi securities|"
            r"hdfc securities|religare|nirmal bang|ventura|monarch|stoxbox|asit c\.? mehta|amsec|brokerages?|analysts?")
_ACTION = (r"passes (?:an )?order|orders? (?:against|to (?:pay|stop|halt|refund|deposit|disgorge))|penalt\w*|fine[sd]?|bans?|barred|debarred|show[- ]cause|notices?|demands?|warning letter|observations?|"
           r"raids?|search(?:es|ed)?|probe[sd]?|investigat\w*|imposes?|levie[sd]|suspend\w*|cancel\w*|revok\w*|curbs?|"
           r"restrict\w*|directs?|summons|attach\w*|seiz\w*|freez\w*|import alert|form 483|adverse|flags?|flagged|advisory|"
           r"violations?|lapses?|non-compliance")
_BODIES = (r"sebi|rbi|cci|irdai|trai|dgca|pfrda|usfda|us ?fda|fda|ema|mhra|who|cdsco|dcgi|enforcement directorate|\bed\b|"
           r"income[- ]tax|i-t (?:dept|department)|tax (?:department|authorities|officials)|gst (?:dept|department|authorities|council)|"
           r"dggi|dgft|dri|cbi|sfio|mca|nse|bse|customs|regulator")

# a broker named after the headline's last colon is the source of its view (28 Dec 2026: "HAL could see 3-5% earnings
# upgrade if it delivers 16-18 Tejas jets in FY27: Elara Securities" read as results)
_BY_BROKER = re.compile(rf":\s*(?:{_BROKERS})(?: (?:securities|capital|research|institutional equities|global))?\s*$", re.I)

_MONTH = (r"(?:jan(?:uary)?|feb(?:ruary)?|march|mar|apr(?:il)?|(?-i:May)|june?|july?|aug(?:ust)?|sept?(?:ember)?|"
          r"oct(?:ober)?|nov(?:ember)?|dec(?:ember)?|monthly|(?:march|june|september|december) quarter)")
_FIGURES = (r"(?:sales|volumes?|cargo|output|production|dispatch(?:es)?|despatch(?:es)?|deliveries|wholesales?|"
            r"retail sales|throughput|traffic|passengers?|footfalls?|registrations|offtake|generation)")
_OFFICERS = r"chairman|chairperson|founder|co-?founder|ceo|md|managing director|promoter|director|president|chief|veteran|former"

# a results date or schedule is no kind at all, not results and not the dividend it mentions (28 Dec 2026 audit: "Kotak
# Mahindra Bank Q3 Results: Date, Time, Dividend News, Earnings Call Schedule And More")
_SCHEDULE = re.compile(r"\b(?:results?|earnings)\b[^.;|]{0,60}\b(?:date|dates|schedule|calendar)\b|"
                       r"\b(?:date|schedule)\b[^.;|]{0,30}\b(?:results?|earnings)\b|"
                       # "TCS to announce Q3 results on January 12, 2027" (the second draw of 30, 28 Dec 2026)
                       r"\bto (?:announce|declare|report|consider) (?:its )?(?:q[1-4] )?(?:fy\s?\d{2,4} )?(?:results|earnings) on\b", re.I)
_REPORTED = re.compile(r"\b(?:rises?|rose|falls?|fell|jumps?|drops?|beats?|miss(?:es|ed)?|surges?|declines?|grows?|grew|"
                       r"profit (?:up|down)|posts?|reports?)\b", re.I)

HEADLINE: list[tuple[str, re.Pattern]] = [(k, re.compile(p, re.I)) for k, p in [
    # 28 Dec 2026 (the review): a product recall, before an accident ("fire risk prompts recall of 5,000 scooters")
    ("recall", r"\brecall(?:s|ed|ing)? (?:of )?(?:about |over |nearly |around )?(?:[\d,.]+(?: lakh| million)? )?"
               r"(?:[\w'-]+ ){0,3}(?:units?|vehicles?|cars?|bikes?|scooters?|motorcycles?|two-wheelers?|trucks?|buses|"
               r"tyres?|drugs?|medicines?|tablets?|capsules?|injections?|vials?|batch(?:es)?|bottles?|packs?|products?|"
               r"lots?|devices?|models?|implants?|syrups?|generics?|formulations?)\b|"
               r"\b(?:product|voluntary|drug|vehicle|class (?:i{1,3}|[123])|nationwide|global) recalls?\b|\brecalls? [\d,.]+\b"),
    ("accident", r"\bfire (?:at|in|breaks|broke|accident|incident|mishap|engulf\w*)|\b(?:major|massive|minor|huge) fire\b|"
                 r"\bblaze\b|\bexplosion\b|\bblast(?! furnace|-protected|-proof|-resistant| protected)\b|\b(?:fatal|industrial|major) accident\b|\bmishap\b|"
                 # a death is an accident unless it is a top officer's (management): 28 Dec 2026 "Employee dies at Tata Steel plant"
                 # a crime story (an encounter, the accused, a shooter) is no accident of the company's (28 Dec 2026 audit)
                 r"^(?!.*\b(?:accused|encounter|arrested|custody|shooter|extortion|firing case|murder\w*)\b).*\b(?:killed|kills|injured|casualt\w*)\b|"
                 rf"^(?!.*\b(?:{_OFFICERS}|accused|encounter|arrested|custody|shooter|murder\w*)\b).*\b(?:dies|die|died|dead|deaths?)\b|"
                 r"\b(?:gas|oil|crude|chemical|toxic) leak\w*\b|"
                 r"\bworkers?'? strike\b|\bstrike (?:at|by|over|enters|called|continues|ends)\b|\bon strike\b|\bstrike work\b|"
                 r"\b(?:pilots?|employees?|staff|unions?|drivers?|crew|truckers?|doctors?|nurses?|labou?r|workmen)'? strikes?\b|"
                 r"\bgo(?:es)? on strike\b|\block-?out\b|\bwork stoppage\b|\bransomware\b|"
                 # 28 Dec 2026 audit of 200 unseen headlines: plurals, scares, frauds, leaks and breaches
                 r"\bcyber ?(?:security )?(?:attacks?|incidents?|scares?|frauds?|breach(?:es)?|events?)\b(?! risks?)|"
                 r"\b(?:security|data) (?:events?|incidents?|breach(?:es)?|leaks?)\b|\bhack(?:ed|ers?|ing)\b|"
                 r"\bunauthori[sz]ed transactions?\b|(?<!covenant )(?<!contract )\bbreach\b(?! of (?:contract|trust|covenant|agreement))|"
                 r"\bservices? (?:remain |were |are )?suspended\b|\bsuspends? (?:\w+ ){0,3}services\b|"
                 r"\bhalts? (?:\w+ ){0,2}(?:transfers|payments|transactions)\b|"
                 r"\b(?:services?|systems?|outage|platform|network|app|website|servers?|upi) (?:down|outage|disrupt\w*|glitch)\b|"
                 r"\boutage\b|\bplant shut ?down\b|"
                 r"\bhalts? (?:production|operations)\b|\bsuspends? (?:production|operations)\b"),
    ("distress", r"\binsolvency\b|\bcirp\b|\bibc\b|\bdefault(?:s|ed)? on\b|\bdefaults\b|\bbankrupt\w*\b|\bliquidation\b|"
                 r"\bresolution plan\b|\bdebt recast\b|\bmissed (?:a )?(?:payment|interest|coupon)\b"),
    ("regulation", rf"\b(?:{_BODIES})\b[^.;|]{{0,60}}\b(?:{_ACTION})\b|\b(?:{_ACTION})\b[^.;|]{{0,30}}\b(?:by|from) (?:the )?(?:{_BODIES})\b|"
                   r"\bpenalt(?:y|ies)\b|\bfined\b|\bshow[- ]cause\b|\btax demand\b|\bgst demand\b|\bwarning letter\b|"
                   r"\bform 483\b|\bimport alert\b|\bofficial action indicated\b|\bOAI\b|\bcomplete response letter\b|"
                   r"\bfails? to (?:secure|get|win|receive) [^.;|]{0,30}\b(?:approval|nod|clearance)\b|"
                   r"\b(?:tax|gst|customs) (?:violations?|evasion)\b|(?<!against )(?<!against a )\b(?:tax|gst|customs) orders?\b|\baccused of\b|"
                   r"\b(?:price band|circuit (?:limit|filter)) (?:cut|revis\w*|reduc\w*|lowered)\b"),
    # 28 Dec 2026 (the review): SAT only in capitals ("Sat deals"), an appeal only to a court, a tribunal or against an
    # order ("launches appeal for riders"), a court only as one ("Court of Wards"); a court's approval of a merger or a
    # demerger is the deal's (mna)
    ("litigation", r"^(?!.*\b(?:demerg\w*|merg(?:er|es|ed|ing)|amalgamat\w*|scheme of arrangement)\b[^.;|]{0,60}\b(?:approv\w*|nod|"
                   r"sanction\w*|clears?|cleared|allows?|go-ahead)\b)(?!.*\b(?:approv\w*|nod|sanction\w*|clears?|cleared|go-ahead)\b"
                   r"[^.;|]{0,40}\b(?:demerg\w*|merger|amalgamat\w*|scheme of arrangement)\b)"
                   r".*(?:\b(?:supreme|high|district|sessions|consumer|commercial|special|family|us|uk|delaware|federal|"
                   r"delhi|bombay|madras|calcutta|karnataka|gujarat|allahabad|kerala|telangana|patna|orissa) court\b|"
                   r"\bcourt(?:s|'s)? (?:order\w*|rul\w*|verdict|case|battle|fight|directs?|stays?|dismiss\w*|rejects?|quash\w*|"
                   r"uphold\w*|upheld|allows?|grants?|refuses?|asks?|seeks?|issues?|notice|hearing|admits?|summons|relief|"
                   r"setback|rap|nod|declines?)\b|\b(?:moves?|moved|approach\w*|in|to|before|by|the|top|apex) court\b|"
                   r"\b(?:hc|tribunal|nclat|nclt|arbitra\w*|lawsuits?|sues?|sued|litigation|petitions?|plea|verdict|judgment|"
                   r"class action|injunction|appellate)\b|(?-i:\bSAT\b)|\bappeal(?:s|ed)? (?:against|to|in|before|at|with)\b|"
                   r"\bfiles? (?:an )?appeal\b|\bsettlements? with (?:the )?(?:centre|govt|government|sebi|regulator|lenders)\b)"),
    # 28 Dec 2026 (the review): a month's or a quarter's operating figures, before results ("Hero MotoCorp November sales
    # rise 8%", "Adani Ports cargo up 12% in November", "Coal India production falls 3% in Nov")
    ("operations", rf"^(?!.*\b(?:ahead of|net sales|consolidated|standalone)\b)(?:.*\b{_MONTH}\b[^.;|]{{0,40}}\b{_FIGURES}\b|.*\b{_FIGURES}\b[^.;|]{{0,40}}\b(?:in|for|during) {_MONTH}\b)|"
                   r"\bsales volumes? (?:grows?|grew|rises?|rose|up|jumps?|falls?|fell|declines?|down)\b|"
                   r"\bcross(?:es|ed)? ₹?[\d,.]+ (?:lakh )?(?:crore|cr) (?:in |of )?(?:loans?|aum|deposits?|advances|disbursements?|"
                   r"sales|revenue|premiums?)\b|"
                   r"\bbusiness update\b|\bprovisional (?:figures|numbers|data|update)\b|"
                   r"\b(?:q[1-4]|quarterly) (?:business|operational|operating) update\b"),
    # a results date, schedule or preview, or a guess at the next figures, is not results (28 Dec 2026 audit)
    ("results", r"^(?!.*(?:\b(?:date|dates|schedule|calendar|preview|what to expect|when will)\b|\b(?:may|could|likely to|"
                r"expected to|poised to|set to)\b)(?!.*\b(?:rises?|rose|falls?|fell|jumps?|drops?|beats?|miss(?:es|ed)?|"
                r"surges?|declines?|grows?|grew|reports?|posts?|up \d|down \d)\b))"
                r".*(?:\bq[1-4](?:\s?fy\s?'?\d{2,4})?\b|\bh[12]\s?fy\s?\d{2,4}\b|\b(?:quarterly|annual) (?:results?|earnings|numbers)\b|"
                r"\bresults?\b|\bearnings\b(?! (?:upgrades?|downgrades?|estimates?|forecasts?|revisions?|cuts?|visibility))|\bnet profit\b|\bprofit (?:after tax|before tax|rises|falls|jumps|drops|surges|"
                r"declines|up|down|doubles|triples|soars|plunges|slumps|grows|dips|climbs|tanks|halves|zooms|leaps|rebounds|"
                r"recovers|nearly (?:doubles|triples|halves))\b|\bpat\b|\bebitda\b|"
                r"\b(?:revenue|sales|income) (?:rises|falls|grows|jumps|drops|up|down|surges|declines|dips|climbs)\b|"
                r"\bnet loss\b|\bloss (?:widens|narrows)\b|\bswings? to (?:a )?(?:profit|loss)\b|\btopline\b|\bbottomline\b|"
                r"\b(?:beats?|miss(?:es)?) (?:street )?(?:estimates|expectations)\b|"
                r"\bnet sales\b|\basset quality (?:improves|improved|worsens|worsened|deteriorates|stable|steady|eases)\b|"
                r"\b(?:gross|net) npas? (?:at|falls?|rises?|declines?|improves?|eases?|up|down|of|dips?|drops?)\b)"),
    # an agency named for its view of the economy is no rating action ("...: Icra's Aditi Nayar", 28 Dec 2026 audit)
    ("rating", r"\b(?:crisil|icra|care ratings|careedge|care edge|india ratings|ind-?ra|fitch|moody'?s|s&p|acuite|brickwork|"
               r"infomerics)\b[^.;|]{0,60}\b(?:upgrad\w*|downgrad\w*|reaffirm\w*|assign\w*|rat(?:ed|ing|ings)|outlook|"
               r"revis\w*|places?|watch|withdraw\w*|cuts?|raises?)\b|"
               r"\b(?:upgrad\w*|downgrad\w*|reaffirm\w*|assign\w*|rat(?:ed|ing)|revis\w*)\b[^.;|]{0,40}\b(?:crisil|icra|"
               r"care ratings|careedge|india ratings|ind-?ra|fitch|moody'?s|s&p|acuite|brickwork|infomerics)\b|\bcredit rating\b|\b(?:rating|outlook) (?:upgrade|downgrade|revis\w*|reaffirm\w*|cut|raised)\b|"
               r"\b(?:aaa|aa\+?|bbb-?|bb\+?)\b(?=[^.]{0,20}\brating\b)"),
    ("promoter", r"\bpromoters?\b[^.;|]{0,50}\b(?:buy|buys|bought|sell|sells|sold|offload\w*|pledg\w*|stake|hikes?|raises?|"
                 r"cuts?|trims?|ups|increases?|reduces?|creeping|divest\w*|exit\w*)\b|\bpledg(?:e|es|ed|ing)\b|"
                 r"\b(?:block|bulk) (?:deals?|window|trades?)\b|\bchange hands\b|\boffer for sale\b|\breclassif\w*|\bofs\b|\b(?:government|govt|centre)(?:'s)? [^.;|]{0,30}"
                 r"\b(?:sells?|divest\w*|dilut\w*|stake sale|ofs)\b"),
    ("orders", r"^(?!.*\b(?:wins?|won|bags?|bagged|receives?|received|gets?) (?:\w+ ){0,3}awards?\b)(?:.*?)(?:"
               r"\bawards? (?:[^;|]{0,40} )?(?:contracts?|orders?|projects?)\b[^;|]{0,30}\bto\b|\b(?:bags?|bagged|bagging|wins?|won|secures?|secured|receives?|received|lands?|landed|awarded|gets?|bags)\b"
               r"[^.;|]{0,60}\b(?:orders?|contracts?|projects?|tenders?|letters? of (?:award|intent)|loa|loi|work orders?|"
               r"mandates?|deals?)\b|\border(?:s)? (?:worth|win|wins|inflow|from)\b|\b(?:project|contract|order|tender)s? wins?\b|"
               r"\b(?:supply|personal care|long-term|multi-year|commercial|licensing|distribution|offtake|manufacturing) "
               r"(?:deal|agreement|contract|arrangement|pact)s?\b|\b(?:extends?|renews?) [^.;|]{0,40}\b(?:agreement|contract|deal|pact)\b|"
               r"\blowest bid\b|\bsigns? (?:a )?(?:\d+-year |multi-year |long-term )?(?:agreement|contract|deal|pact) with\b|"
               r"\b(?:selected|shortlisted|chosen) (?:for|as|to)\b[^.;|]{0,60}\b(?:programme|program|project|contract|order|"
               r"tender|partner)\b|\bletters? of (?:award|intent)\b|"
               r"\b(?:l1|lowest) bidder\b|\bemerges? (?:as )?(?:the )?(?:l1|lowest bidder)\b)"),
    ("mna", r"^(?!.*\bfund ?rais(?:e|es|ing)\b)(?:.*?)(?:\bacquir\w*|\bacquisition\b|\btakeover\b|\bmerger\b|\bmerg(?:e|es|ed|ing)\b|\bamalgamat\w*|\bdemerg\w*|"
            r"\bspin-?off\b|\bhive[- ]off\b|\bdivest\w*|"
            r"\bsplit (?:its |the |off )?(?:[\w-]+ ){0,2}(?:business(?:es)?|units?|arms?|divisions?|operations|verticals?|segments?)\b|"
            r"\b(?:business|company|corporate) split\b|\bstake (?:sale|purchase|buy|acquisition)\b|"
            r"\b(?:buys?|sells?|sold|bought|picks? up|offloads?|exits?|acquires?|raises?|hikes?|ups) [^.;|]{0,30}\bstake\b|"
            r"\bopen offer\b|\bdelist\w*|\bbuyout\b|"
            r"\binvests? (?:₹|rs\.? ?|\$|usd ?)?[\d,.]+ (?:crore|cr|mn|million|bn|billion) in\b|\bjoins? hands with\b|"
            r"\b(?:higher|larger|bigger|controlling|majority) stake\b|\b(?:forms?|sets? up|signs?|enters?(?: into)?|announces?|creates?|"
            r"establish\w*|floats?) (?:a |an )?(?:\w+ )?(?:joint venture|jv)\b|\bjoint venture (?:with|agreement|pact)\b|\bsale of (?:its )?(?:unit|business|division|"
            r"arm|subsidiary|plant|brand)\b|\bto sell (?:its )?(?:unit|business|division|arm|subsidiary|stake|brand)\b)"),
    ("fundraise", r"\bqip\b|\brights issue\b|\bpreferential (?:issue|allotment)\b|\bfund ?rais\w*|\braises? [^.;|]{0,40}"
                  r"\b(?:crore|cr|bn|billion|million|mn|via|through|from)\b|\bncds?\b|\bdebentures?\b|\bbonds? (?:issue|sale)\b|"
                  r"\b(?:issue|sale) of bonds\b|(?<!from )(?<!over )(?<!above )(?<!below )(?<!since )(?<!its )\bipo\b(?! (?:price|level|high|low))|\bfpo\b|\banchor investors?\b|\bprivate placement\b|\bwarrants\b|"
                  r"\bequity infusion\b|\bcapital infusion\b|\bfresh issue\b|\bissues? (?:₹|rs\.? ?)?[\d,.]+ (?:crore|cr) (?:in |of |worth )?(?:securities|shares|bonds|ncds|debentures)\b|\bterm loans?\b|\b(?:avails?|secures?|raises?) (?:a )?loan\b|\bloan agreement\b|"
                  r"\binvests? [^.;|]{0,30}\binto (?:its )?(?:[\w-]+ ){0,2}(?:arm|subsidiary|unit)\b"),
    ("management", r"\b(?:ceo|cfo|coo|cto|md|managing director|chairman|chairperson|chief executive|chief financial|"
                   r"whole-?time director|executive director|president|founder)\b[^.;|]{0,50}\b(?:resign\w*|quits?|steps? down|"
                   r"exits?|appoint\w*|names?|named|elevat\w*|re-?appoint\w*|replac\w*|succeed\w*|retir\w*|sacked|fired|"
                   r"ousted|removed|to head|takes charge|joins|dies|passes away|demise)\b|\b(?:resigns?|resigned|steps? down|"
                   r"appointed|named|elevated|appoints|names) (?:as )?(?:new )?(?:ceo|cfo|md|chairman|chief|managing|president)\b|"
                   r"\bnew (?:ceo|cfo|md|chairman|chief executive|managing director)\b|\bsuccession\b|"
                   r"\b(?:names|appoints|appointed|named|elevates|ropes in|hires)\b (?:[\w.]+ ){0,4}as (?:its |the )?(?:new )?(?:ceo|cfo|md|"
                   r"cmd|chairman|chief|managing director|president)\b|\b(?:wants?|needs?|seeks?|hunts? for|searches for|looks? for) "
                   r"(?:a )?new (?:ceo|cfo|md|cmd|chairman|chief)\b|\bhunts? for (?:a )?(?:ceo|cfo|md|cmd|chairman|chief)\b|"
                   r"\btop-level (?:exits?|resignations?|changes?|rejig)\b|\b(?:senior|top) (?:management|leadership) "
                   r"(?:exits?|exodus|churn|rejig|changes?)\b|"
                   r"\b(?:takes? charge|appointed|named|elevated|joins) (?:\w+ ){0,6}as (?:the )?(?:new )?(?:ceo|cfo|md|chairman|"
                   r"managing director|chief)\b|"
                   r"\b(?:top|senior|key) (?:\w+ ){0,4}(?:executives?|officials?|management)\b[^.;|]{0,20}\b(?:retire\w*|resign\w*|"
                   r"quit\w*|exit\w*|step(?:s|ped)? down)\b"),
    # a broker's call before capacity and approval (28 Dec 2026: "...potential despite capex pressure; Jefferies projects 28%
    # upside" read as capacity)
    ("broker", rf"\b(?:{_BROKERS})\b[^.;|]{{0,60}}\b(?:buy|sell|hold|target|upgrades?|downgrades?|upside|downside|rating|"
               r"positive|negative|bullish|bearish|betting|bets?|flags?|cautious|prefers?|"
               r"neutral|add|reduce|accumulate|overweight|underweight|outperform|underperform|initiat\w*|coverage|picks?)\b|"
               r"\btarget price\b|\bprice target\b|\b(?:upgrades?|downgrades?|upgraded|downgraded) (?:to|on|the|\w+ to)\b|"
               r"\binitiat\w* coverage\b|\b(?:buy|sell) (?:call|rating)\b|['‘’\"](?:buy|sell|hold|add|reduce)['‘’\"]|"
               r"\b(?:overweight|underweight)\b|\b(?:rated|rating|to|at|retains?|maintains?) ['\u2018\u2019\"]?(?:outperform|"
               r"underperform)\b|\bbroker'?s'? call\b|\bearnings (?:upgrades?|downgrades?)\b|"
               r"\b(?:top|preferred) (?:\w+ ){0,2}(?:picks?|bets?)\b|\b(?:cautious|bullish|bearish) on\b"),
    ("capacity", r"(?<!lending )(?<!borrowing )\bcapacity\b|\bexpansion (?:plans?|projects?|capex)\b|"
                 r"\b(?:₹|rs\.? ?)?[\d,.]+ (?:crore|cr) expansion\b|\b[\d,.]+ acres\b|\bland (?:parcel|allot\w*)\b|"
                 r"\b(?:adds?|opens?) (?:\w+ ){0,3}(?:cinemas?|screens?|stores?|outlets?|branches|hotels?|plants?)\b|"
                 r"\b(?:add|adds|adding) [\d,.]+ (?:lakh )?sq ?ft\b|"
                 r"\b(?:plants?|facilit(?:y|ies)|data cent(?:re|er)s?|factor(?:y|ies))\b[^.;|]{0,40}\binvestment\b|"
                 r"\bnew (?:[\w-]+ )?(?:plant|unit|facility|factory)\b|\bcapex\b|\bcommission(?:s|ed|ing) (?:a |the |its |new )?(?:[\w-]+ ){0,3}(?:plant|unit|facility|"
                 r"line|capacity|project|terminal|mill|furnace|kiln|refinery|store|hospital)\b|\bcommercial (?:production|"
                 r"operations)\b|\bgreenfield\b|\bbrownfield\b|\bsets? up (?:a |its )?(?:new )?(?:plant|unit|facility|factory)\b|"
                 r"\bnew (?:plant|unit|facility|factory|manufacturing)\b|\binaugurat\w*|\bground-?breaking\b|"
                 r"\bfoundation stone\b|\b\d+(?:\.\d+)? ?(?:mtpa|ltpa|tpa|mw|gw|mwp|gwp)\b|\bexpan(?:sion|ds?) (?:of |its )?"
                 r"(?:capacity|plant|facility|manufacturing|production)\b|"
                 r"\binvest(?:s|ment|ing)?\b[^.;|]{0,50}\b(?:plants?|facilit(?:y|ies)|units?|factor(?:y|ies)|mills?|data cent(?:re|er)s?)\b"),
    ("approval", r"\b(?:gets?|receives?|secures?|wins?|obtains?|granted|bags?|awarded)\b[^.;|]{0,40}\b(?:nod|approvals?|"
                 r"clearances?|licen[cs]es?|authori[sz]ation|certifications?|accreditation|patents?|green ?light|registration)\b|"
                 r"\b(?:nod|approval|clearance) (?:for|from|to)\b|\b(?:usfda|us ?fda|fda|dcgi|cdsco|ema|mhra|who|sebi|rbi|cci|irdai|"
                 r"trai|dgca|nclt|government|cabinet)\b[^.;|]{0,30}\b(?:nod|approv\w*|clears?|allows?|permits?)\b|\banda\b|"
                 r"\blaunch(?:es|ed)?\b|\bunveils?\b|\bintroduces?\b|\brolls? out\b|"
                 r"\b(?:govt|government|centre|ministry|regulator) (?:extends?|relaxes?|eases?)\b"),
    ("payout", r"^(?!.*\bname chang\w*)(?:.*\bdividends?\b)|\bbonus (?:issue|shares?)\b|\bstock split\b|\bsplit\b|\bbuy-?back\b|\brecord date\b|"
               r"\bex-(?:dividend|date|bonus|split)\b"),
    ("outlook", r"\border book\b|\bgrowth (?:catalysts?|drivers?|plans?|outlook)\b|\bdrive\w* (?:[\w'-]+ ){0,3}growth\b|\bguidance\b|\btargets?\b|\baims?\b|\beyes\b|\bplans?\b|\bexpects?\b|\boutlook\b|\bforecasts?\b|"
                r"\broadmap\b|\bby fy ?\d{2}\b|\bvision 20\d\d\b"),
]]
MACRO_RULES: list[tuple[str, re.Pattern]] = [(k, re.compile(p, re.I)) for k, p in [
    ("crude", r"\bcrude\b|\bbrent\b|\bwti\b|\boil prices?\b|\bopec\+?\b"),
    ("rates", r"\brepo rate\b|\brate (?:cut|hike|pause)s?\b|\binterest rates?\b|\bmonetary policy\b|\bmpc\b|\bfed\b|\bfomc\b|"
              r"\bfederal reserve\b|\bbond yields?\b|\bg-?secs?\b|\b10-year yield\b|\bcrr\b|\bslr\b|\bliquidity\b|\becb\b"),
    ("rupee", r"\brupee\b|\busd/?inr\b|\bforex reserves?\b|\bdollar index\b|\bdxy\b"),
    ("monsoon", r"\bmonsoon\b|\brainfall\b|\bkharif\b|\brabi\b|\bimd\b|\bel ni[nñ]o\b|\bla ni[nñ]a\b|\bdrought\b|\bsowing\b"),
    ("policy", r"\bbudget\b|\bgst (?:council|rates?|cut|hike|rejig|reform)\b|\btariffs?\b|\bpli\b|\bcabinet\b|\bexport ban\b|"
               r"\b(?:import|customs|export|excise) duty\b|\bwindfall tax\b|\btrade (?:deal|pact|agreement|talks)\b|"
               r"\b(?:sebi|rbi) (?:rules|norms|circular|framework|guidelines|proposes|eases|tightens)\b|\bpolicy\b"),
    ("economy", r"\binflation\b|\bcpi\b|\bwpi\b|\bgdp\b|\biip\b|\bpmi\b|\bindustrial output\b|\bcore sector\b|"
                r"\btrade deficit\b|\bcurrent account\b|\bfiscal deficit\b|\bgst collections?\b"),
]]


def headline(title: str | None) -> str | None:
    """The kind of a headline about a company (the first of HEADLINE that fits), or None."""
    t = (title or "").replace("’", "'")
    if _BY_BROKER.search(t):
        return "broker"
    if _SCHEDULE.search(t) and not _REPORTED.search(t):
        return None
    for k, rx in HEADLINE:
        if rx.search(t):
            return k
    return None


def macro(title: str | None) -> str | None:
    """The economy or market kind of a headline (MACRO_RULES), or None."""
    t = (title or "").replace("’", "'")
    for k, rx in MACRO_RULES:
        if rx.search(t):
            return k
    return None


# ---- filings: NSE's own subtype, the words before the subject's colon (lower case), both of its vocabularies
FILING = {
    "bagging/receiving of orders/contracts": "orders", "bagging orders/contract": "orders",
    "awarding of order(s)/contract(s)": "orders", "awarding orders/contract": "orders",
    "acquisition": "mna", "amalgamation/merger": "mna", "scheme of arrangement": "mna", "sale or disposal": "mna",
    "sale or disposal of unit/division": "mna", "diversification/disinvestment": "mna", "open offer": "mna",
    "public announcement-open offer": "mna", "delisting": "mna", "buyback": "payout",
    "issue of securities": "fundraise", "preferential issue": "fundraise", "qualified institutional placement": "fundraise",
    "rights issue": "fundraise", "raising of funds": "fundraise",
    "capacity addition": "capacity", "commencement of commercial production/operations": "capacity",
    "capacity addition/product launch": "capacity", "product launch": "approval",
    "strikes/lockouts/disturbances": "accident",
    "action(s) taken or orders passed": "regulation", "action(s) initiated or orders passed": "regulation",
    "litigations/disputes/regulatory actions": "regulation",
    "defaults on payment of interest/principal": "distress", "corporate insolvency resolution process": "distress",
    "resignation of statutory auditor": "management",
    "news verification": "query", "rumour verification - regulation 30(11)": "query",
    "financial result updates": "results", "integrated filing- financial": "results",
}
_FILING_STARTS = (("pendency of litigation", "litigation"), ("granting/withdrawal/surrender", "approval"))
_PEOPLE = ("change in management", "resignation", "appointment", "cessation", "resignation of director/kmp/smp",
           "change in director(s)", "retirement", "re-appointment")
_TOP = re.compile(r"chief executive|\bceo\b|managing director|\bmd\b|chief financial|\bcfo\b|\bchairman\b|chairperson", re.I)
_NOT_TOP = re.compile(r"independent director|company secretary|compliance officer|\bcs\b|nominee director", re.I)
_ACCIDENT = re.compile(r"\b(?:fire (?:incident|accident|broke|occurred|outbreak|mishap)|(?:major|minor|massive|outbreak of|"
                       r"incident of|accident of) fire|fire (?:at|in) (?:the |our |its |one of |a )?(?:\w+ ){0,3}(?:plant|factory|"
                       r"unit|facility|warehouse|premises|store|godown|works)|explosion (?:at|in|occurred)|blast (?:at|in|occurred)|"
                       r"industrial accident|fatal accident|major accident|cyber ?(?:security )?(?:attack|incident))\b", re.I)
_NOT_ACCIDENT = re.compile(r"insurance claim|claim (?:received|settle)|resum(?:ption|ed|es)|restor|fire (?:safety|insurance|"
                           r"fighting|protection|retardant|resistant|extinguisher)|\bceasefire\b", re.I)


def filing(subject: str | None, category: str | None = None) -> str | None:
    """The kind of an exchange filing from NSE's subtype (FILING), its words for an accident (_ACCIDENT) or for a top
    officer joining or leaving (_TOP, not an independent director or the company secretary), or None. A results filing
    (category 'results') is results."""
    s = str(subject or "").strip()
    head = s.split(":", 1)[0].strip().lower()
    if _ACCIDENT.search(s) and not _NOT_ACCIDENT.search(s):
        return "accident"
    if head in FILING:
        return FILING[head]
    for start, k in _FILING_STARTS:
        if head.startswith(start):
            return k
    if head in _PEOPLE and _TOP.search(s) and not _NOT_TOP.search(s):
        return "management"
    if category == "results":
        return "results"
    return None


def label(kind: str | None) -> str | None:
    return KINDS.get(kind) if kind else None
