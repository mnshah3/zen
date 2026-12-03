"""The Brief page's data (zen/monitor/edition.py, intraday.py), the divergence against the Nifty 50
(insights.breadth_divergence), the wider dismissal rule and the backfill's read-back of the email."""
from __future__ import annotations

from datetime import date, datetime, timezone

import duckdb
import pandas as pd

from jobs import backfill_brief_data as bf
from jobs.daily_brief import IRRELEVANT
from zen.monitor import bridge, edition, insights, intraday

S = date(2026, 12, 1)


def _con(n50_pct=-0.98):
    con = duckdb.connect()
    rets = [(-12 + i * 0.1) for i in range(240)]          # -12% to +11.9%, one share exactly flat
    rets[120] = 0.0
    rows = []
    for i, r in enumerate(rets):
        rows.append((f"S{i:03d}", S, 100 * (1 + r / 100), 100.0, 1e7 * (i + 1), f"INE{i:06d}", "EQ", 1000 + i))
    con.execute("CREATE TABLE prices (symbol VARCHAR, date DATE, close DOUBLE, prev_close DOUBLE, turnover DOUBLE,"
                " isin_code VARCHAR, series VARCHAR, volume DOUBLE)")
    con.executemany("INSERT INTO prices VALUES (?, ?, ?, ?, ?, ?, ?, ?)", rows)
    con.execute("CREATE TABLE corpactions (ex_date DATE, symbol VARCHAR, isin VARCHAR, company VARCHAR, action VARCHAR,"
                " subject VARCHAR, factor DOUBLE)")
    con.execute("CREATE TABLE indices (date DATE, index_name VARCHAR, open DOUBLE, high DOUBLE, low DOUBLE, close DOUBLE,"
                " points_change DOUBLE, pct_change DOUBLE, volume DOUBLE, turnover DOUBLE, pe DOUBLE, pb DOUBLE, div_yield DOUBLE)")
    days = pd.bdate_range(end=S, periods=25)
    for k, d in enumerate(days):
        c = 26000 + k * 10 if d.date() != S else 26230.0 * (1 + n50_pct / 100)
        con.execute("INSERT INTO indices VALUES (?, 'Nifty 50', ?, ?, ?, ?, NULL, ?, NULL, NULL, 21.0, NULL, NULL)",
                    [d.date(), c, c + 50, c - 50, c, n50_pct if d.date() == S else 0.04])
    return con


def test_spread_bins_add_up_and_split_exact_zero():
    sp = edition.spread(_con(), S)
    assert sum(b[2] for b in sp["bins"]) == sp["n"] == 240
    zero = [b for b in sp["bins"] if b[0] == 0 and b[1] == 0]
    assert zero == [[0, 0, 1]]
    assert sp["bins"][0][:2] == [None, -10] and sp["bins"][-1][:2] == [10, None]


def test_divergence_uses_the_nifty_50_and_says_so():
    con = _con(-0.98)
    d = insights.breadth_divergence(con, S)
    assert d["basis"] == "Nifty 50" and d["large_cap_proxy"] == -0.98
    assert d["gap"] < 0 and d["direction"] == "the median stock did better than the index"
    text = bridge._breadth_vs_headlines({"divergence": d}, {})
    assert "Nifty 50" in text and "most traded" not in text


def test_divergence_falls_back_to_turnover_when_the_index_did_not_print():
    con = _con()
    con.execute("DELETE FROM indices WHERE date = ?", [S])
    d = insights.breadth_divergence(con, S)
    assert d["basis"] == "50 most traded"
    assert "fifty most traded" in (bridge._breadth_vs_headlines({"divergence": {**d, "diverging": True}}, {}) or "")


def test_indices_rows_carry_ohlc_and_moves():
    ix = edition.indices(_con(), S)
    n = ix["Nifty 50"]
    assert n["pct"] == -0.98 and n["prev"] == 26230.0 and len(n["spark"]) == 25
    assert n["high"] > n["close"] > n["low"]


def test_intraday_parse_keeps_the_session_in_ist():
    t0 = int(datetime(2026, 12, 1, 3, 45, tzinfo=timezone.utc).timestamp())   # 09:15 IST
    ts = [t0 - 86400, t0, t0 + 300, t0 + 6 * 3600 + 15 * 60]                     # the day before, 09:15, 09:20, 15:30
    payload = {"chart": {"result": [{"timestamp": ts, "indicators": {"quote": [{"close": [1, 2, None, 4]}]}}]}}
    assert intraday.parse(payload, S) == [["09:15", 2.0]]


def test_plain_makes_json_ready_values():
    out = edition.plain({"d": date(2026, 12, 1), "t": pd.Timestamp("2026-12-01 15:30"), "x": float("nan"),
                         "f": pd.DataFrame({"a": [1.23456]})})
    assert out == {"d": "2026-12-01", "t": "2026-12-01 15:30", "x": None, "f": [{"a": 1.2346}]}


def test_wider_rule_catches_dismissals_and_spares_explanations():
    for t in ["This global technology debt transaction has no direct financial impact on listed Indian equities.",
              "UK domestic budget politics carry no material transmission mechanism to Indian equity markets.",
              "European equity movements carry negligible direct influence on flows into India.",
              "Routine broker recommendation summaries provide no material fundamental information."]:
        assert IRRELEVANT.search(t), t
    for t in ["Margins widened on lower crude costs; refiners like BPCL benefit most.",
              "A rate cut lowers funding costs for NBFCs and lifts housing demand."]:
        assert not IRRELEVANT.search(t), t


def test_backfill_reads_the_email_back():
    h = ('<div style="x">Today&rsquo;s read</div><div style="y">First paragraph.<br><br>Second &amp; last.</div></div>'
         '<b>Overnight</b> <div style="font-size:9px;color:#9ca3af;text-transform:uppercase;letter-spacing:0.07em;font-weight:600;">S&amp;P 500</div>'
         '<div style="a">7,344.73</div><div style="b"><span style="c">+0.65%</span> <span style="d">30 Nov</span></div>')
    assert bf.read_paras(h) == ["First paragraph.", "Second & last."]
    o = bf.overnight(h, date(2026, 12, 2))
    assert o == [{"label": "S&P 500", "value": 7344.73, "change": 0.65, "kind": "index", "date": date(2026, 11, 30)}]
    assert bf.overnight(h.replace("30 Nov", "30 Dec"), date(2027, 1, 2))[0]["date"] == date(2026, 12, 30)


def test_stories_keep_order_explanations_and_set_asides():
    from zen.monitor.news import Article
    a = Article(title="Rates held", link="https://x", source="Reuters", trust=1.0,
                published=datetime(2026, 12, 1, 18, 0), section="Macro", symbols=["HDFCBANK"], themes=[("Rates", 0.9, [])])
    b = Article(title="Club news", link="https://y", source="BBC", trust=1.0, published=datetime(2026, 12, 1, 19, 0))
    fil = pd.DataFrame({"symbol": ["TCS"], "category": ["orders"], "subject": ["Order win"], "an_dt": [pd.Timestamp("2026-12-01 16:05")]})
    out = edition.plain(edition.stories({"Macro": [a]}, {1: "Lower for longer helps lenders."}, [(b, "no direct impact")],
                                        "One.\n\nTwo.", fil, []))
    assert out["news"] == [{"sec": "Macro", "title": "Rates held", "source": "Reuters", "at": "2026-12-01 18:00",
                            "exp": "Lower for longer helps lenders.", "symbols": ["HDFCBANK"], "themes": ["Rates"]}]
    assert out["dismissed"] == [{"title": "Club news", "source": "BBC", "exp": "no direct impact"}]
    assert out["read"] == ["One.", "Two."] and out["filings"] == [["TCS", "Order win", "Order win", "2026-12-01 16:05"]]
    assert "link" not in str(out) and "https" not in str(out)


def test_movers_and_breadth_adjust_for_a_bonus():
    from zen.monitor import market
    con = _con()
    # S000 fell 12% raw; make it a 1:1 bonus that went ex this session: raw close 52.8 against 100,
    # adjusted previous close 50, so it rose 5.6%
    con.execute("UPDATE prices SET close = 52.8 WHERE symbol = 'S000'")
    con.execute("INSERT INTO corpactions VALUES (?, 'S000', NULL, NULL, 'bonus', 'Bonus 1:1', 0.5)", [S])
    m = market.movers(con, S, n=240, min_turnover_cr=0)
    ret = {r["symbol"]: r["ret"] for r in m["gainers"]}
    assert ret["S000"] == 5.6
    b0 = market.breadth(con, S)
    con.execute("DELETE FROM corpactions")
    b1 = market.breadth(con, S)
    assert b0["advancers"] == b1["advancers"] + 1 and b0["decliners"] == b1["decliners"] - 1
