"""Headline matching for company news (zen/data/company_news.py)."""

from __future__ import annotations

import pytest

from zen.data import company_news as cn

CASES = [
    ("Larsen & Toubro wins a large order", "Larsen & Toubro Limited", "LT", True),
    ("TCS Q2 results: profit rises", "Tata Consultancy Services Limited", "TCS", True),
    ("Tata Motors shares fall", "Tata Consultancy Services Limited", "TCS", False),
    ("Moscow's Cheap Oil: India's Strategic Tightrope", "Oil India Limited", "OIL", False),
    ("Sensex rebounds as IT stocks rally and oil eases", "Oil India Limited", "OIL", False),
    ("Oil India vs ONGC: valuation premium", "Oil India Limited", "OIL", True),
    ("Bhansali Engineering commissions a solar plant", "Bhansali Engineering Polymers Limited", "BEPL", True),
    ("Great Eastern Shipping (NSE:GESHIP) certificate", "The Great Eastern Shipping Company Limited", "GESHIP", True),
]


@pytest.mark.parametrize("title,name,symbol,want", CASES)
def test_a_headline_must_name_the_company(title, name, symbol, want):
    assert cn.mentions(title, name, symbol) is want


def test_core_name_and_quote_pages():
    assert cn.core_name("Aurobindo Pharma Limited") == "Aurobindo Pharma"
    assert cn.core_name("Akme Fintrade (India) Limited") == "Akme Fintrade"
    # 23 Dec 2026: a legal word only at the end, "Corporation" inside a name kept, a leading "The" dropped
    assert cn.core_name("General Insurance Corporation of India") == "General Insurance Corporation of India"
    assert cn.core_name("Shipping Corporation Of India Limited") == "Shipping Corporation Of India"
    assert cn.core_name("The New India Assurance Company Limited") == "New India Assurance"
    assert cn.core_name("The Federal Bank  Limited") == "Federal Bank"
    assert cn.core_name("Hindustan Petroleum Corporation Limited") == "Hindustan Petroleum"
    assert cn.core_name("Shree Digvijay Cement Co.Ltd") == "Shree Digvijay Cement"
    assert cn.core_name("D.B.Corp Limited") == "D.B.Corp"
    assert cn._short_form("Jammu & Kashmir Bank") is None and cn._short_form("Great Eastern Shipping") == "Great Eastern"
    assert cn.mentions("New India Assurance loses market share", "The New India Assurance Company Limited", "NIACL")
    assert not cn.mentions("The great rotation into banks", "The Great Eastern Shipping Company Limited", "GESHIP")
    assert cn.NOT_NEWS.search("Aurobindo Pharma Limited (AUROPHARMA.NS) stock price, news, quote and history")
    for t in ["Hindalco Industries Share Price", "Aurobindo Pharma (NSEI:AUROPHARMA) Stock Price",
              "Bajaj Auto Share Price Prediction 2027: Target Rs 11,399-12,757",
              "Hero MotoCorp Xtreme 250R Grille Image \u2013 Xtreme 250R Photos in India",
              "Bajaj Auto (BAJAJ-AUTO) Share Price NSE",
              "HERO MOTOCORP LIMITED Option Chain - Live HERO MOTOCORP LIMITED Option Chain Data, OI & Price",
              "Sun Pharma Share Price Highlights: Sun Pharma Stock Price History"]:
        assert cn.NOT_NEWS.search(t), t
    for t in ["Aurobindo Pharma recalls over 1.1 lakh bottles of paracetamol in US",
              "Uflex, Spectra Systems Bid for RBI Polymer Banknote Tender",
              "Why did the Hero MotoCorp share price fall today after the RBI move?"]:
        assert not cn.NOT_NEWS.search(t), t


RSS = b"""<?xml version="1.0"?><rss version="2.0"><channel>
<item><title>Bajaj Auto stock trades at INR 9,820.00 - AD HOC NEWS</title><link>https://a.example/1</link>
<source url="https://a.example">AD HOC NEWS</source><pubDate>Thu, 08 Oct 2026 10:00:00 GMT</pubDate></item>
<item><title>Bajaj Auto Ltd. is Rated Hold - MarketsMojo</title><link>https://b.example/2</link>
<source url="https://b.example">MarketsMojo</source><pubDate>Thu, 08 Oct 2026 09:00:00 GMT</pubDate></item>
<item><title>Bajaj Auto September sales rise 5% - Business Standard</title><link>https://c.example/3</link>
<source url="https://c.example">Business Standard</source><pubDate>Wed, 07 Oct 2026 09:00:00 GMT</pubDate></item>
</channel></rss>"""


def _feed(monkeypatch, items):
    body = "".join(f'<item><title>{t} - {s}</title><link>https://x.example/{i}</link><source url="https://x.example">{s}</source>'
                   f"<pubDate>Wed, 07 Oct 2026 0{i % 10}:00:00 GMT</pubDate></item>" for i, (t, s) in enumerate(items))
    xml = f'<?xml version="1.0"?><rss version="2.0"><channel>{body}</channel></rss>'.encode()

    class R:
        content = xml

        def raise_for_status(self):
            pass
    monkeypatch.setattr(cn.requests, "get", lambda *a, **k: R())


def test_galleries_web_address_outlets_and_tickers_are_dropped(monkeypatch):
    _feed(monkeypatch, [
        ("Hero MotoCorp Xpulse 210 Grille", "Autocar India"),
        ("Hero MotoCorp Xpulse 210 Side Stand", "Autocar India"),
        ("Hero MotoCorp Xpulse 210 Wheel", "Autocar India"),
        ("HEROMOTOCO.NS Q2 2026 Earnings: 22% Revenue Growth", "Some Site"),
        ("Hero MotoCorp Q2 Earnings beat estimates", "https://www.example.in/"),
        ("Hero MotoCorp Share Price News: fundamentals and sector view", "Univest"),
        ("Hero MotoCorp launches the Xpulse 210 at Rs 1.6 lakh", "Autocar India"),
        ("Hero MotoCorp September sales rise 8%", "Business Standard"),
        ("Hero MotoCorp Xtreme 160R 4V Rear Left Three Quarter", "Autocar India"),
        ("Hero MotoCorp Xpulse 210 Front Wheel", "Autocar India"),
        ("Hero MotoCorp Xoom 125 Color Matt Giallo Lime", "Autocar India"),
        ("Hero MotoCorp Splendor+ Xtec 2.0 Color Matte Grey", "Autocar India"),
    ])
    got = [x["t"] for x in cn.headlines("Hero MotoCorp Limited", "HEROMOTOCO")]
    assert sorted(got) == ["Hero MotoCorp September sales rise 8%", "Hero MotoCorp launches the Xpulse 210 at Rs 1.6 lakh"]


def test_a_vehicle_site_keeps_its_news_and_loses_its_catalogue():
    assert cn._catalogue_entry("Hero MotoCorp Xtreme 125R Color Abrax Orange", "Autocar India")
    assert not cn._catalogue_entry("Hero MotoCorp sales rise 8% in September", "Autocar India")
    assert not cn._catalogue_entry("Bhansali Engineering Polymers Commissions Solar Plant", "EquityBulls")


def test_one_story_from_many_outlets_is_shown_once(monkeypatch):
    _feed(monkeypatch, [
        ("Bhansali Engineering Polymers Commissions 1,300 KW Solar Power Plant at Satnoor Facility", "EquityBulls"),
        ("Bhansali Engineering Polymers Commissions 1300 KW Dc Solar Plant With 64.2 Million Rupees Capex", "TradingView"),
        ("Bhansali Engineering Polymers Sets Up 1,300 KW Solar Plant in Madhya Pradesh", "Sahi"),
        ("Bhansali Engineering commissions 1,300 KW solar plant at Satnoor unit", "scanx.trade"),
        ("Bhansali Engineering Polymers Spends Rs 9.42 Crore on CSR in FY 2025-26", "India CSR"),
    ])
    got = cn.headlines("Bhansali Engineering Polymers Limited", "BEPL")
    assert len(got) == 2
    assert sum("Solar" in x["t"] or "solar" in x["t"] for x in got) == 1


def test_different_stories_that_share_a_few_words_stay_apart():
    core = "Bajaj Auto"
    a = cn._words("Auto sector stocks surge today, October 9: Eicher Motors jumps 3.37%, Bajaj Auto up 2.09%", core)
    b = cn._words("Auto stocks extend fall after RBI rate hike: TVS Motor, Bajaj Auto, Hero MotoCorp among top losers", core)
    assert not cn.same_story(a, b)
    hd = "HDFC Bank"
    assert not cn.same_story(cn._words("HDFC Bank rallies Friday, outperforms market", hd),
                             cn._words("HDFC Bank shares bounce back after rate hike blow; YTD loss tops 29%", hd))


def test_two_stories_from_one_outlet_are_not_a_gallery(monkeypatch):
    _feed(monkeypatch, [
        ("HDFC Bank Q2 results: net profit rises 11% to Rs 19,500 crore", "Moneycontrol.com"),
        ("HDFC Bank Q2 results: deposits grow faster than loans for a third quarter", "Moneycontrol.com"),
    ])
    assert len(cn.headlines("HDFC Bank Limited", "HDFCBANK")) == 2


def test_machine_written_outlets_are_dropped(monkeypatch):
    class R:
        content = RSS

        def raise_for_status(self):
            pass
    monkeypatch.setattr(cn.requests, "get", lambda *a, **k: R())
    got = cn.headlines("Bajaj Auto Limited", "BAJAJ-AUTO")
    assert [x["t"] for x in got] == ["Bajaj Auto September sales rise 5%"]
    assert got[0]["src"] == "Business Standard"


def test_a_network_failure_is_an_empty_list(monkeypatch):
    def boom(*a, **k):
        raise OSError("offline")
    monkeypatch.setattr(cn.requests, "get", boom)
    assert cn.headlines("Oil India Limited", "OIL") == []


def test_outlets_have_one_name_and_foreign_copies_go(monkeypatch):
    _feed(monkeypatch, [
        ("HDFC Bank names a new chief risk officer", "The Economic Times"),
        ("HDFC Bank shares: what the chart says", "TradingView"),
        ("HDFC Bank \uc2e0\uaddc \uc9c0\uc810 \uac1c\uc124 \ubc1c\ud45c", "\uc7ac\uacbd\uc77c\ubcf4"),
        ("HDFC Bank raises Rs 5,000 crore through bonds", "CNBC TV18"),
    ])
    got = cn.headlines("HDFC Bank Limited", "HDFCBANK")
    assert sorted((x["src"], x["t"][:20]) for x in got) == [("CNBC-TV18", "HDFC Bank raises Rs "), ("Economic Times", "HDFC Bank names a ne")]
    assert cn.outlet("Livemint") == "Mint" and cn.outlet("The Business Standard") == "The Business Standard"


def test_two_stories_that_share_only_common_words_stay_apart():
    a = cn._words("Alembic Pharma gets FDA nod for Riociguat tablets", "Alembic")
    b = cn._words("Lupin, Alembic get FDA nod for depression drug", "Alembic")
    assert not cn.same_story(a, b)


def test_data_pages_forms_and_price_guesses_are_not_news():
    for t in ["LIC Share Price - Live NSE: LICI Stock Price & Chart",
              "Life Insurance Corporation of India Capital Structure: Equity, Debt, and Shareholding Pattern",
              "Waaree Energies Q2 Results 2026 - Find Waaree Energies Q2 Earnings Result",
              "Where Could Waaree Energies Share Price be in the Next 5 Years?"]:
        assert cn.NOT_NEWS.search(t), t
    for t in ["Waaree Energies Q2 results: net profit doubles to Rs 1,000 crore", "LIC share price falls 3% after Q2 numbers"]:
        assert not cn.NOT_NEWS.search(t), t


def test_text_read_in_the_wrong_encoding_is_put_back():
    assert cn.unmangle("Sabarimala Devotees to Get \u00e2\u201a\u00b92 Lakh Life Insurance Cover") == "Sabarimala Devotees to Get \u20b92 Lakh Life Insurance Cover"
    assert cn.unmangle("Caf\u00e9 Coffee Day: \u20b9500 crore") == "Caf\u00e9 Coffee Day: \u20b9500 crore"



def test_the_audit_of_28_dec_2026_drops_data_pages_and_people():
    for t in ["Archean Chemical Trader Analysis | StockIQ", "Atam Valves Investor Analysis | StockIQ",
              "Adani Power Ltd (ADANIPOWER: NSE) Stock price and news – Google Finance", "Compare with AXTEL INDUSTRIES",
              "Ather Energy - 2026 Funding Rounds & List of Investors",
              "One 97 Communications Ltd Share/Stock Price Live Today | The HinduBusinessLine",
              "Ather Energy vs Ola Electric: Revenue, Sales & Profit 2026"]:
        assert cn.NOT_NEWS.search(t), t
    for t in ["Atul Bora Reaffirms AGP Commitment to Combating Illegal Infiltration", "Indore teacher Atul Patel paraded by police",
              "Wonderful appoints Atul Sharma as Head of Marketing for India",
              "The Year Music Went Multilingual as Vishal Mishra, Khesari Lal Yadav, Ajay–Atul and Noor Chahal Deliver Hits"]:
        assert not cn.mentions(t, "Atul Ltd", "ATUL"), t
    assert cn.mentions("Atul Q3 results: profit rises 20%", "Atul Ltd", "ATUL")
    assert cn.mentions("Atul shares jump 8% on new plant", "Atul Ltd", "ATUL")
    assert cn.mentions("Infosys shares rise", "Infosys Limited", "INFY")



def test_search_results_need_a_business_word_and_an_agency_as_source_is_not_its_news():
    for t in ["Blue Star Donuts Closes Four Portland Shops After 14 Years", "Blue Star vs UP Country Lions match preview",
              "Amazon's Black Box", "Wicklow Cheviot Sheep Owners Association elects officers at well-attended AGM"]:
        assert not cn.BUSINESS.search(t), t
    for t in ["Broker's Call: Coromandel International (Buy)", "Waaree Energies receives reclassification request from Waaree Semicon",
              "PVR INOX, LuLu add two Kerala cinemas", "Anant Raj gets regulatory nod to proceed with data centre restructuring process",
              "Blue Star Q3 results: profit rises 12%", "Better AI Stock for 2027: Black Box vs Netweb Technologies"]:
        assert cn.BUSINESS.search(t), t
    for t in ["OMC margins to rebound to $17-21 a barrel next fiscal after plunging to $1-2 this year: Crisil",
              "NTPC Green Energy Gets Crisil AAA/Stable Rating for ₹5,000 Crore NCDs, Existing Debt Ratings Reaffirmed",
              "Housing Finance Companies' Profitability Seen At 2% In FY28: Crisil", "Aditya Birla Sun Life CRISIL-IBX Financial Services Index Fund"]:
        assert not cn.mentions(t, "CRISIL Limited", "CRISIL") or cn.NOT_NEWS.search(t), t
    assert cn.mentions("Crisil Q3 results: net profit rises 9%", "CRISIL Limited", "CRISIL")
    for t in ["Algoquant Fintech Share Price, Stock Price Today - NSE/BSE Live", "CEAT Ltd. Company & People | 500878",
              "533303 | BF Investment Ltd. Stock Overview (India: Bombay)", "Dhanlaxmi Bank Managing Director & CEO Recruitment 2026 – Apply Online"]:
        assert cn.NOT_NEWS.search(t), t



def test_the_client_of_another_companys_order_is_not_its_story():
    assert not cn.mentions("Dilip Buildcon bags ₹579 crore EPC order from NBCC for Srinagar township project", "NBCC (India) Limited", "NBCC")
    assert cn.mentions("Dilip Buildcon bags ₹579 crore EPC order from NBCC for Srinagar township project", "Dilip Buildcon Limited", "DBL")
    assert not cn.mentions("ONGC Awards ₹1,200 Crore Contract to Deep Industries", "Oil and Natural Gas Corporation Limited", "ONGC")
    assert cn.mentions("ONGC Awards ₹1,200 Crore Contract to Deep Industries", "Deep Industries Limited", "DEEPINDS")
    assert not cn.mentions("NBCC India bags ₹207 crore orders from HAL, Mizoram government", "Hindustan Aeronautics Limited", "HAL")
    assert cn.mentions("NBCC India bags ₹207 crore orders from HAL, Mizoram government", "NBCC (India) Limited", "NBCC")
    assert cn.mentions("NBCC signs Mizoram deal for disaster-resilient projects, bags ₹207-crore orders", "NBCC (India) Limited", "NBCC")
    assert cn.mentions("HAL Q3 results: profit rises from a year earlier", "Hindustan Aeronautics Limited", "HAL")
    assert cn.mentions("Tata Power wins awards for its green projects", "Tata Power Company Limited", "TATAPOWER")
    h = "Dilip Buildcon shares rise after NBCC declares company as lowest bidder for ₹2,000 crore project"
    assert not cn.mentions(h, "NBCC (India) Limited", "NBCC") and cn.mentions(h, "Dilip Buildcon Limited", "DBL")
    h = "GPT Infraprojects declared lowest bidder for a ₹103 crore order by North Eastern Railway"
    assert cn.mentions(h, "GPT Infraprojects Limited", "GPTINFRA")
    h = "Deep Industries shares jump as ONGC awards ₹1,200 crore contract to it"
    assert not cn.mentions(h, "Oil and Natural Gas Corporation Limited", "ONGC") and cn.mentions(h, "Deep Industries Limited", "DEEPINDS")
