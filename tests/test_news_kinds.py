"""News kinds by fixed word lists (zen/data/news_kinds.py), with headlines stored 24 Oct to 23 Dec 2026 and NSE subjects."""

from __future__ import annotations

import pytest

from zen.data import news_kinds as nk

HEADLINES = [
    ("BPCL has significant 're-rating' potential despite capex pressure; Jefferies projects 28% upside", "broker"),   # 28 Dec 2026
    ("Morgan Stanley picks up 1% stake in Zomato", "mna"),
    ("Fire at Oil India Ltd's intermediate tank farm in Assam's Dibrugarh kills 1", "accident"),
    ("Maruti Suzuki shares dip as fire incident may hurt production by 35k units", "accident"),
    ("Gas leak at ONGC well in Konaseema; initiates control operations", "accident"),
    ("Intellect Design shares slip after company reports cyber incident affecting 'IT assets'", "accident"),
    ("Ashok Leyland bags order for 124 blast-protected armoured vehicles", "orders"),
    ("JSW Steel commissions new blast furnace at Vijayanagar", "capacity"),
    ("J.C. Flowers files insolvency petition against debt-laden McLeod Russell for Rs 793-crore default", "distress"),
    ("Sebi bars EKI Energy, MD Dabkara, others from market; imposes penalty", "regulation"),
    ("ICICI Bank faces Rs 17.16 crore GST demand from West Bengal tax authorities", "regulation"),
    ("ED attaches Rs 70-crore assets in Unitech case", "regulation"),
    ("Marksans Pharma shares fall 3% after USFDA flags six observations at Goa facility", "regulation"),
    ("Dr Reddy's proposed arthritis drug fails to secure USFDA approval", "regulation"),
    ("Ion Exchange India bags Rs 199 crore order from Adani Power", "orders"),
    ("BHEL bags order from government for 2 GW plant", "orders"),
    ("Supreme Court agrees to hear JSW Steel's plea over iron ore valuation", "litigation"),
    ("Go Digit General Insurance faces Rs 204 crore arbitration claim from Girnar Insurance Brokers", "litigation"),
    ("KPI Green Energy Q2 net profit dips 21% to Rs 92 cr", "results"),
    ("Jio Platforms profit zooms 14% on healthy user mix, digital play", "results"),
    ("S&P cuts Tata Motors PV rating to BBB-; JLR to BB+ on cash burn", "rating"),
    ("Sansera Engineering Block Deal: Promoters likely to sell 5.57% stake at Rs 5,300 floor price", "promoter"),
    ("SAIL shares tank 5% as govt's Rs 4,279-crore OFS kicks off", "promoter"),
    ("Zee Entertainment to buy 51% stake in White Fox Labs for Rs 27 crore", "mna"),
    ("Sun Pharma completes $11.75 bn Organon buyout; focus shifts to integration", "mna"),
    ("Belrise Industries arm to acquire Spanish aerospace group for Rs 899 crore in all-cash deal", "mna"),
    ("LCC Projects shares jump 6% as JV bags Rs 728 crore Rajasthan irrigation project", "orders"),
    ("Shakti Pumps bags Rs 472 crore order from Maharashtra Discom for 20,000 solar water pumps", "orders"),
    ("TCS wins $1 billion deal from UK insurer", "orders"),
    ("Sky Gold and Diamonds shareholders approve raising Rs 1,800 crore through QIP, other routes", "fundraise"),
    ("Bajaj Finance issues 5.74 crore warrants to promoter for Rs 5,799 crore", "fundraise"),
    ("Ramco Systems appoints Gayathri R as new CFO", "management"),
    ("Noel Tata to step down as Voltas chairman, appointed Chairman Emeritus", "management"),
    ("AM Naik, the L&T lifer who rose from junior engineer to chairman, dies at 84", "management"),
    ("Trident approves Rs 4,650 crore expansion plan with new yarn plant and capacity addition", "capacity"),
    ("BPCL commissions integrated lube blending plant, base oil terminal in Maha", "capacity"),
    ("Dr Reddy's gets USFDA nod for biosimilars to treat bone complications in cancer patients", "approval"),
    ("MobiKwik secures NBFC registration, aims to disburse Rs 5,000 crore worth loans over 3-4 years", "approval"),
    ("Here's why Goldman Sachs downgraded Westlife Foodworld to 'Sell'; check target", "broker"),
    ("Broker's call: Laurus Labs (Buy)", "broker"),
    ("Auto stocks outperform; Eicher Motors hits new high; TaMo PV, M&M gain 2%", None),
    ("Patanjali Foods declares Rs 1.25 per share interim dividend, sets December 11 as record date", "payout"),
    ("Mphasis eyes double-digit FY27 growth on strong deal pipeline, AI demand", "outlook"),
    # an approved investment in plants is capital spending (28 Dec 2026; read as outlook before)
    ("NCL Industries approves Rs 595 cr solar-wind investment in Tamil Nadu, eyes cement plant in Odisha", "capacity"),
    ("PB Fintech jumps 9% after recent rout, among top Nifty 500 gainers", None),
]


@pytest.mark.parametrize("title,want", HEADLINES)
def test_a_headline_has_its_kind(title, want):
    assert nk.headline(title) == want


def test_the_economy_and_markets():
    assert nk.macro("Brent crude jumps 4% as OPEC+ extends cuts") == "crude"
    assert nk.macro("RBI keeps repo rate unchanged at 5.25%") == "rates"
    assert nk.macro("Rupee slips to one-week low on dollar rally") == "rupee"
    assert nk.macro("IMD sees normal monsoon, kharif sowing up 4%") == "monsoon"
    assert nk.macro("GST Council cuts rates on 12 items") == "policy"
    assert nk.macro("India's CPI inflation eases to 1.8% in November") == "economy"
    assert nk.macro("Reliance Industries dissolves China-based subsidiary") is None


FILINGS = [
    ("Bagging/Receiving of orders/contracts: Larsen & Toubro has informed the Exchange about order win", None, "orders"),
    ("Bagging orders/contract: XYZ Ltd bags order", None, "orders"),
    ("Acquisition: Acquisition of 51% stake in White Fox Labs", None, "mna"),
    ("Action(s) taken or orders passed: Penalty imposed by GST authority", None, "regulation"),
    ("Pendency of Litigation(s)/dispute(s) or the outcome impacting the Company: Order of High Court", None, "litigation"),
    ("Defaults on Payment of Interest/Principal: Delay in payment", None, "distress"),
    ("Strikes/Lockouts/Disturbances: Strike at Manesar plant", None, "accident"),
    ("Updates: Fire incident occurred at the Company's plant at Dahej", None, "accident"),
    ("Updates: Fire safety audit completed at the plant", None, None),
    ("Resignation: Resignation of Mr X as Chief Financial Officer", None, "management"),
    ("Resignation: Resignation of Ms Y as Independent Director", None, None),
    ("Change in Management: Appointment of Mr Z as Managing Director and CEO", None, "management"),
    ("Resignation of Statutory Auditor: ABC & Co", None, "management"),
    ("Issue of Securities: Fund raising by way of QIP", None, "fundraise"),
    ("Capacity addition: Commissioning of new line", None, "capacity"),
    ("Product launch: Launch of new SUV", None, "approval"),
    ("News Verification: Clarification on news item", None, "query"),
    ("Outcome of Board Meeting: Financial results for the quarter", "results", "results"),
    ("Outcome of Board Meeting: Dividend", "routine", None),
]


@pytest.mark.parametrize("subject,category,want", FILINGS)
def test_a_filing_has_its_kind(subject, category, want):
    assert nk.filing(subject, category) == want


def test_every_kind_has_a_label_and_material_kinds_are_kinds():
    assert set(nk.MATERIAL) <= set(nk.KINDS)
    assert all(k in nk.KINDS for k, _ in nk.HEADLINE + nk.MACRO_RULES)
    assert set(nk.FILING.values()) <= set(nk.KINDS)
    assert nk.label("orders") == "Order or contract" and nk.label(None) is None


def test_the_hand_check_of_28_dec_2026():
    # read wrongly in the hand check of 30 matched stories, 28 Dec 2026
    assert nk.headline("HAL could see 3-5% earnings upgrade if it delivers 16-18 Tejas jets in FY27: Elara Securities") == "broker"
    assert nk.headline("MV Electrosystems shares up 12% after 34% crash from peak; stock still up 77% from IPO price. "
                       "What's driving the gains?") is None
    assert nk.headline("Shyam Metalics to expand presence in higher-value steel with ₹1,800 cr investment in pipe, cold "
                       "rolling facilities") == "capacity"
    assert nk.headline("Five top Indian Oil Corporation executives retire after serving the PSU for more than three decades") == "management"
    # and what must not move
    assert nk.headline("Infosys Q3 earnings beat estimates") == "results"
    assert nk.headline("Meesho IPO opens today; price band Rs 105-111") == "fundraise"
    assert nk.headline("Tata Steel Q3 results: profit jumps 20%") == "results"
    assert nk.headline("Jefferies upgrades Infosys to buy, target Rs 2,000") == "broker"


# 28 Dec 2026, the coordinator's review of 07e09ac: headline -> kind
REVIEW = [
    # a lender's NPA is its asset quality, never its own default
    ("SBI Q2 results: gross NPA falls to 1.7%, net profit up 12%", "results"),
    ("HDFC Bank asset quality improves, net NPA at 0.3%", "results"),
    ("Canara Bank to sell NPA accounts worth Rs 2,000 crore", None),
    ("Bajaj Finance shares fall on rising NPA worry", None),
    # product recalls
    ("Maruti recalls 10,000 cars", "recall"),
    ("Dr Reddy's recalls drug in US", "recall"),
    ("Fire risk prompts recall of 5,000 scooters by Ola Electric", "recall"),
    ("Ratan Tata recalls early days at Tata Motors", None),
    # a month's or a quarter's operating figures
    ("Hero MotoCorp November sales rise 8%", "operations"),
    ("Adani Ports cargo up 12% in November", "operations"),
    ("Coal India production falls 3% in Nov", "operations"),
    ("HDFC Bank Q3 business update: loans up 10%", "operations"),
    ("Maruti may see production cut", None),
    ("Hero MotoCorp Q3 results: profit up 12%", "results"),
    # a court's approval of a deal is the deal's; a business split off is a deal, a share split a payout
    ("Vedanta demerger gets NCLT approval", "mna"),
    ("Tata Motors to split CV business", "mna"),
    ("Stock split: Bosch to split shares 1:20", "payout"),
    ("NCLAT dismisses appeal against Vedanta demerger", "litigation"),
    # deaths at work, strikes, outages; a top officer's death is a management change
    ("Employee dies at Tata Steel plant", "accident"),
    ("IndiGo pilots strike work", "accident"),
    ("Bharti Airtel network down for thousands of users", "accident"),
    ("Founder of Infosys dies at 90", "management"),
    # litigation's false hits
    ("Sat deals: Titan launches new store", "approval"),
    ("Zomato launches appeal for riders", "approval"),
    ("Court of Wards store opens in Mumbai", None),
    ("Supreme Court stays SEBI order on Adani", "litigation"),
    ("Infosys files appeal against tax order", "litigation"),
    ("Delhi HC asks Vedanta to respond", "litigation"),
]


@pytest.mark.parametrize("title,want", REVIEW)
def test_the_review_of_28_dec_2026(title, want):
    assert nk.headline(title) == want


def test_recall_and_operations_are_kinds_with_labels_and_recall_is_material():
    assert nk.KINDS["recall"] == "Product recall" and nk.KINDS["operations"] == "Monthly sales, volume or output"
    assert "recall" in nk.MATERIAL and "operations" in nk.MATERIAL


# 28 Dec 2026: read wrongly in the audit of 200 headlines dated after the rules were written (ledger news2.md)
AUDIT = [
    ("BOI halts fund transfers after cyber scare; SBI Life flags security event", "accident"),
    ("AI cyberattacks pummel Indian banks; Axis Bank, Saraswat Co-operative report fresh incidents", "accident"),
    ("Axis Bank Becomes Latest Target as AI-Driven Cyberattacks Hit Indian Lenders", "accident"),
    ("Bank of India shares fall over 6% in two sessions; retail internet banking services remain suspended", "accident"),
    ("Banks may tighten transaction security with OTPs as cyber fraud risks rise in 2027: IndusInd Bank", None),
    ("Balaji Telefilms Firing Case: Accused in Ekta Kapoor's Office Shooting Injured in Police Encounter", None),
    ("TCS Q3 results, dividend announcement date and time: Quarterly earnings schedule declared in exchange filing", None),
    ("Kotak Mahindra Bank Q3 Results: Date, Time, Dividend News, Earnings Call Schedule And More", None),
    ("Eighth pay panel is the next consumption trigger: Icra's Aditi Nayar", None),
    ("Bondada Engineering shares jump 17% on ₹5,600 crore BharatNet project win", "orders"),
    ("AZAD Engineering Extends GE Vernova Supply Agreement to 2032", "orders"),
    ("Panacea Biotec shares surge 13% on ₹350 crore UNICEF vaccine supply arrangement", "orders"),
    ("Bharat Forge-led consortium selected for India's indigenous fifth-generation fighter aircraft programme", "orders"),
    ("Knowledge Marine retains 80% FY27 revenue growth guidance, expects ₹3,500 crore order book", "outlook"),
    ("Aeroflex Industries shares surge 8% on ₹200.53 crore expansion plan", "capacity"),
    ("InCred Holdings invests ₹350 crore into NBFC arm to boost lending capacity", "fundraise"),
    ("Royal Enfield maker Eicher Motors invests ₹43 crore in Bounce as EV startup raises ₹225 crore", "mna"),
    ("Anuh Pharma signs Rs. 25 crore term loan agreement with HDFC Bank", "fundraise"),
    ("SEBI flags corporate governance lapse at Sundaram Clayton", "regulation"),
    ("Waaree Energies Accused Of Tax Violations, Firm Refutes Charges", "regulation"),
    ("Syrma SGS, Avalon Technologies Ride Strong Demand Wave; JPMorgan Flags Supply Bottlenecks", "broker"),
    ("M&M, Hyundai, Ather Energy And Three More: Why Nomura Is Betting On These Six Auto Stocks Ahead Of December Auto Sales", "broker"),
    ("IREDA crosses ₹1 lakh crore in loans outstanding as renewable energy financing expands", "operations"),
    ("Who is Anil Soni? NTPC veteran takes charge of Group Company as CEO of Ayana Renewable Power", "management"),
    ("Waaree Energies receives reclassification request from Waaree Semicon", "promoter"),
    ("Hyundai Motor India's engineering arm gets 408 acres in Telangana", "capacity"),
]


@pytest.mark.parametrize("title,want", AUDIT)
def test_the_audit_of_200_unseen_headlines(title, want):
    assert nk.headline(title) == want



# 28 Dec 2026: the second draw of 30 matched stories
SECOND = [
    ("Narayana Hrudayalaya share price tanks 13% on top-level exit; time to buy the dip or stay away?", "management"),
    ("Syrma SGS shares worth ₹710 crore change hands in pre-open block window; Stock gains", "promoter"),
    ("City Union Bank signs loan agreement with IFC for additional $60 million", "fundraise"),
    ("Deven Choksey prefers defence stocks, sees growth in CDMO pharma; cautious on IIFL Finance", "broker"),
    ("TCS to announce Q3 results on January 12, 2027; board to consider third interim dividend", None),
    ("Allied Blenders, United Spirits among Karan Taurani's top AlcoBev picks; prefers spirits over beer", "broker"),
]


@pytest.mark.parametrize("title,want", SECOND)
def test_the_second_draw_of_30(title, want):
    assert nk.headline(title) == want



# 28 Dec 2026: read wrongly in the held-out check (134 search results for 120 companies the audit did not use)
HELDOUT = [
    ("Dev Accelerator to invest ₹25 crore to add 70,419 sq ft workspace in Bengaluru", "capacity"),
    ("Data Patterns, Bharat Forge, BEML: Defence stocks gain after securing lowest bid for AMCA stealth fighter jet", "orders"),
    ("Cholamandalam Investment and Finance Company issues ₹5,000 crore in securities", "fundraise"),
    ("Birlasoft names Madhavan H as Chief Executive Officer & Managing Director", "management"),
    ("Anthem Biosciences CEO Ajay Bhardwaj says supply chain shifts to drive long-term growth", "outlook"),
    ("Zaggle Prepaid signs 3-year agreement with Dabur India to provide Zaggle Zoyer platform", "orders"),
    ("BF Utilities Consolidated September 2026 Net Sales at Rs 269.73 crore, up 16.45% Y-o-Y", "results"),
    ("DEE Development Engineers receives INR 50 crore pipe supply LoI from BHEL", "orders"),
    ("High dividend paying stock: Maharashtra Scooters name changed; check new scrip symbol on NSE", None),
    ("Ambuja Cements to contest GST orders exceeding ₹102 crore", "regulation"),
    ("Dhanlaxmi Bank wants new CMD", "management"),
    ("Dhanlaxmi Bank hunts for CEO with 'resolution skills, emotional intelligence'", "management"),
    ("Affordable HFCs better placed to benefit from rising interest rates: Crisil", None),
    ("City Union Bank signs loan agreement with IFC for additional $60 million", "fundraise"),
    ("ONGC Awards Rs. 2.08 bn Gas Contract to Deep Industries", "orders"),
    ("BLS International plans fresh fundraise to fuel global acquisition push", "fundraise"),
    ("Tata Power wins awards for its green projects", None),
    ("Infosys to acquire Versent for $150 million", "mna"),
]


@pytest.mark.parametrize("title,want", HELDOUT)
def test_the_heldout_check(title, want):
    assert nk.headline(title) == want
