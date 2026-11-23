"""NSE Emerge (zen.data.sme, zen.universe.sme): the list, the quote facts, the half-yearly results
of both taxonomies, storage and the SME group, on real filings saved from NSE on 20 Nov 2026."""

from datetime import date
from pathlib import Path

import duckdb
import pandas as pd
import pytest

from zen.data import sme
from zen.universe import sme as sme_u

FIX = Path(__file__).parent / "fixtures" / "sme"


def _rows(name):
    return sme.parse_results((FIX / name).read_bytes())


def test_list_drops_rights_entitlements_and_reads_both_date_forms():
    df = sme.parse_list((FIX / "sme_equity_l_head.csv").read_text())
    assert "IEML-RE1" not in set(df["symbol"])                 # a rights entitlement, not a company
    assert {"VPFL", "MAXENGS", "HGSINDIALT"} <= set(df["symbol"])
    assert df.set_index("symbol").loc["VPFL", "listed"] == date(2026, 11, 9)      # 09-Nov-26
    assert df["series"].isin(sme.SERIES).all()


def test_quote_facts():
    import json
    q = sme.parse_quote(json.loads((FIX / "quote_aimtron.json").read_text()))
    assert q["symbol"] == "AIMTRON" and q["board"] == "SME"
    assert q["issued"] == 21452279 and q["market_lot"] == 100 and q["band_pct"] == 20
    assert (q["band_lo"], q["band_hi"]) == (1473.75, 2210.55)
    # NSE's own market cap is the issued shares times the day's close
    assert abs(q["issued"] * q["close_price"] - q["nse_mcap"]) < 1.0
    assert q["listed"] == date(2024, 6, 6) and q["basic_industry"] == "Other Industrial Products"


def test_half_year_indian_gaap_consolidated():
    rows = _rows("aimtron_h1_2026_consolidated_nonindas.xml")
    assert [r["kind"] for r in rows] == ["H"]
    h = rows[0]
    assert (h["period_start"], h["period_end"], h["days"]) == (date(2026, 4, 1), date(2026, 9, 30), 183)
    assert h["consolidated"] and not h["ind_as"] and not h["audited"]
    # as filed, in rupees: revenue 224.71 crore, profit 34.79 crore, EPS 16.75
    assert h["revenue"] == 2247116000 and h["profit"] == 347935000 and h["eps_basic"] == 16.75
    assert h["depreciation"] == 37305000 and h["tax"] == 124881000
    assert h["equity"] == 3142651000 and h["equity_owners"] == 3142651000       # shareholders' funds
    assert h["borrowings_long"] == 367301000 and h["borrowings_short"] == 215925000
    assert h["income_ties"] and h["pbt_ties"] and h["profit_ties"]


def test_march_filing_gives_the_half_and_the_year():
    rows = {r["kind"]: r for r in _rows("aimtron_h2_2026_standalone_nonindas.xml")}
    assert set(rows) == {"H", "Y"}
    h, y = rows["H"], rows["Y"]
    assert (h["period_start"], h["days"]) == (date(2025, 10, 1), 182)
    assert (y["period_start"], y["days"]) == (date(2025, 4, 1), 365)
    assert h["period_end"] == y["period_end"] == date(2026, 3, 31)
    assert h["revenue"] == 1615302000 and y["revenue"] == 2571341000
    assert h["eps_basic"] == 11.76 and y["eps_basic"] == 19.14
    assert h["bs_date"] == date(2026, 3, 31) and h["equity"] == y["equity"]
    assert all(r[k] for r in rows.values() for k in ("income_ties", "pbt_ties", "profit_ties"))


def test_half_year_ind_as():
    (h,) = _rows("neelam_h1_2026_standalone_indas.xml")
    assert h["ind_as"] and not h["consolidated"]
    assert h["revenue"] == 408470000 and h["profit"] == 5414000 and h["eps_basic"] == 0.27
    assert h["depreciation"] == 8961000                           # Ind AS's DepreciationDepletionAndAmortisationExpense
    assert h["equity"] == 412474000 and h["equity_owners"] == 412474000
    assert h["share_capital"] == 202180000
    assert h["income_ties"] and h["pbt_ties"] and h["profit_ties"]


def test_garbage_is_no_result():
    assert sme.parse_results(b"<not xbrl") == []
    assert sme.parse_results(b"<xbrl></xbrl>") == []


def test_results_round_trip_and_rebuild(tmp_path):
    rows = []
    for name in ("aimtron_h1_2026_consolidated_nonindas.xml", "aimtron_h2_2026_standalone_nonindas.xml"):
        for r in _rows(name):
            rows.append({**r, "broadcast_dt": pd.Timestamp("2026-11-04 18:46"), "xbrl_url": f"https://x/{name}"})
    df = pd.DataFrame(rows)
    sme.write_results(df, out_dir=tmp_path / "results")
    sme.write_results(df, out_dir=tmp_path / "results")          # written twice: no duplicate rows
    con = duckdb.connect()
    assert sme.rebuild(con, root=tmp_path) == 3
    got = con.execute("SELECT kind, period_end, revenue FROM sme_results ORDER BY period_end, kind").df()
    assert got["kind"].tolist() == ["H", "Y", "H"]
    assert "sme_facts" not in set(con.execute("SELECT table_name FROM information_schema.tables").df()["table_name"])


def _prices_db():
    con = duckdb.connect()
    cols = "date DATE, symbol VARCHAR, series VARCHAR, isin_code VARCHAR, open DOUBLE, high DOUBLE, low DOUBLE, close DOUBLE, " \
           "volume BIGINT, turnover DOUBLE, trades BIGINT"
    con.execute(f"CREATE TABLE prices ({cols})")
    con.execute(f"CREATE TABLE prices_other ({cols})")
    other = [("2026-11-18", "SMEA", "SM", 10, 100), ("2026-11-20", "SMEA", "SM", 11, 100),
             ("2026-11-20", "SMEA", "ST", 12, 50),                  # two series one day: the larger traded value wins
             ("2026-11-19", "MIGR", "SM", 20, 10),                  # moved to the main board on the 20th
             ("2026-11-02", "OLDS", "SM", 5, 10),                   # not traded in the last week
             ("2026-11-20", "BOND1", "N1", 100, 10)]                # not an SME series
    for d, s, ser, c, tv in other:
        con.execute("INSERT INTO prices_other VALUES (?, ?, ?, NULL, ?, ?, ?, ?, 1, ?, 1)", [d, s, ser, c, c, c, c, tv])
    con.execute("INSERT INTO prices VALUES ('2026-11-20', 'MIGR', 'EQ', NULL, 21, 21, 21, 21, 1, 99, 1)")
    con.execute("CREATE TABLE sme_corpactions (ex_date DATE, symbol VARCHAR, isin VARCHAR, company VARCHAR, action VARCHAR, "
                "subject VARCHAR, factor DOUBLE)")
    con.execute("INSERT INTO sme_corpactions VALUES ('2026-11-02', 'SMEA', NULL, NULL, 'bonus', 'BONUS 2:5', 0.7142857142857143), "
                "('2026-11-02', 'SMEA', NULL, NULL, 'bonus', 'BONUS 2:5', 0.7142857142857143), "
                "('2026-10-01', 'OLDS', NULL, NULL, 'dividend', 'DIVIDEND RS 1', NULL)")
    return con


def test_group_leaves_out_migrated_and_stale_and_other_series():
    con = _prices_db()
    assert sme_u.symbols(con, date(2026, 11, 20)) == ["SMEA"]


def test_prices_one_row_a_session_and_factors_once():
    con = _prices_db()
    px = sme_u.prices(con, ["SMEA"], date(2026, 11, 1), date(2026, 11, 20))
    assert px["close"].tolist() == [10, 11] and px["series"].tolist() == ["SM", "SM"]
    f = sme_u.split_factors(con)
    assert len(f) == 1 and f["factor"].iloc[0] == pytest.approx(5 / 7)     # a re-announced bonus applied once


def test_a_quarterly_filers_march_filing_gives_the_year():
    # NSE Emerge companies may report every quarter: the March filing then holds the quarter and the year, no half year
    rows = _rows("krishana_fy2026_quarterly_filer.xml")
    assert [r["kind"] for r in rows] == ["Y"]
    y = rows[0]
    assert (y["period_start"], y["period_end"], y["days"]) == (date(2025, 4, 1), date(2026, 3, 31), 365)
    assert y["revenue"] == 24180011000 and y["profit"] == 1801469000 and y["eps_basic"] == 29.14
    assert y["income_ties"] and y["pbt_ties"] and y["profit_ties"]


def test_minority_share_signed_either_way():
    base = {"revenue": 100.0, "other_income": 0.0, "total_income": 100.0, "total_expenses": 60.0, "pbt": 40e6, "tax": 10e6,
            "exceptional_items": 0.0, "extraordinary_items": 0.0, "associates": 0.0, "discontinued": 0.0}
    # ARVINDPORT's way (Sep 2025): the minority's share filed as -6.6 lakh and added; ALUWIND's: filed as 1.38 lakh and added
    assert sme.checks({**base, "minority_share": -6.6e5, "profit": 30e6 - 6.6e5}, False)[2]
    assert sme.checks({**base, "minority_share": 1.38e5, "profit": 30e6 + 1.38e5}, False)[2]
    assert not sme.checks({**base, "minority_share": 0.0, "profit": 25e6}, False)[2]
