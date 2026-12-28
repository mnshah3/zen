"""India's economy and the world's (zen.data.economy, jobs.update_economy): each source's own layout, core CPI computed
from MoSPI's indices and weights, and every value kept point in time."""
from datetime import date, datetime, timezone

import pandas as pd
import pytest

from zen.data import economy as ec
from zen.data import official_industry as oi

CAL = oi.Calendar(pd.bdate_range("2024-01-01", "2026-12-31"))
SEEN = datetime(2026, 12, 23, 10, tzinfo=timezone.utc)


def _cpi24_row(sector, division, group=None, code=None, index="100", inflation=None, klass=None):
    return {"base_year": "2024", "series": "Current", "year": "2026", "month": "November", "state": "All India",
            "sector": sector, "division": division, "group": group, "class": klass, "sub_class": None, "item": None,
            "code": code, "index": index, "inflation": inflation, "imputation": None}


def test_cpi_2024_keeps_the_combined_general_index_divisions_and_groups():
    rows = [_cpi24_row("Rural", "CPI (General)", index="111.18", inflation="6.74"),
            _cpi24_row("Combined", "CPI (General)", index="110.43", inflation="6.17"),
            _cpi24_row("Combined", "Food and beverages", code="01", index="113.44", inflation="8.64"),
            _cpi24_row("Combined", "Food and beverages", group="Food", code="01.1", index="113.89", inflation="9.04"),
            _cpi24_row("Combined", "Food and beverages", group="Food", code="01.1.1", klass="Cereals", index="99")]
    p = ec.cpi24_points(rows, "u")
    assert p["series"].tolist() == ["cpi24_00", "cpi24_01", "cpi24_01_1"]          # rural and the class are left out
    assert p.set_index("series").loc["cpi24_01_1", "yoy"] == 9.04
    assert (p["period"] == pd.Timestamp(2026, 11, 1)).all()


def test_cpi_2012_groups_sub_groups_and_the_food_price_index():
    base = {"baseyear": "2012", "year": 2025, "month": "December", "state": "All India", "sector": "Combined", "status": "F"}
    rows = [{**base, "group": "General", "subgroup": "General-Overall", "index": "198.0", "inflation": "1.33"},
            {**base, "group": "Consumer Food Price", "subgroup": "Consumer Food Price-Overall", "index": "201.1", "inflation": "-2.71"},
            {**base, "group": "Food and Beverages", "subgroup": "Vegetables", "index": "210.6", "inflation": "-18.47"},
            {**base, "sector": "Rural", "group": "General", "subgroup": "General-Overall", "index": "199", "inflation": "1"}]
    p = ec.cpi12_points(rows, "u").set_index("series")
    assert set(p.index) == {"cpi12_general", "cpi12_cfpi", "cpi12_food_bev__vegetables"}
    assert p.loc["cpi12_cfpi", "yoy"] == -2.71


def test_core_cpi_is_the_general_index_without_food_and_fuel_by_the_weights():
    # three parts of weight 50, 30 and 20 (out of 100): the general index is their weighted mean
    months = pd.date_range("2025-01-01", periods=13, freq="MS")
    food = pd.Series([100 + i for i in range(13)], index=months, dtype=float)
    fuel = pd.Series([100.0] * 13, index=months)
    rest = pd.Series([100 + 0.5 * i for i in range(13)], index=months)
    w = {"food": 50.0, "fuel": 20.0, "rest": 30.0}
    general = (50 * food + 20 * fuel + 30 * rest) / 100
    core = ec.core_index(general, {"food": food, "fuel": fuel}, w)
    assert core.round(9).equals(rest.round(9))                                         # what is left is the rest
    assert ec.rebuilt_general({"food": food, "fuel": fuel, "rest": rest}, w).round(9).equals(general.round(9))


def test_core_points_carry_their_label_and_a_year_on_year_in_their_own_base():
    months = pd.date_range("2025-01-01", periods=13, freq="MS")
    rows = []
    for i, m in enumerate(months):
        for s, v in (("cpi24_00", 100 + 0.6 * i), ("cpi24_01", 100 + i), ("cpi24_04_5", 100.0)):
            rows.append({"series": s, "base": "2024", "period": m, "value": v, "yoy": None, "revision": 0})
    w = pd.DataFrame({"series": ["cpi24_01", "cpi24_04_5"], "combined": [40.0, 10.0]})
    got = ec.core_points(pd.DataFrame(rows), pd.DataFrame(), w)
    assert set(got["status"]) == {ec.COMPUTED} and set(got["base"]) == {"2024"}
    jan26 = got[got["period"] == pd.Timestamp(2026, 1, 1)].iloc[0]
    # general 107.2, food 112, fuel 100 -> core (100*107.2 - 40*112 - 10*100) / 50 = 104.8; Jan 2025 core = 100
    assert jan26["value"] == 104.8 and jan26["yoy"] == 4.8
    assert got[got["period"] == pd.Timestamp(2025, 6, 1)]["yoy"].isna().all()         # no year before in this base


def test_isp_months_follow_the_financial_year():
    rows = [{"base_year": "2024-25", "year": "2026-27", "frequency": "Monthly", "month": "September",
             "broad_sub_sector": "All India ISP", "index": "131.2", "growth_rate": "4.4"},
            {"base_year": "2024-25", "year": "2025-26", "frequency": "Monthly", "month": "January",
             "broad_sub_sector": "Retail Trade", "index": "120.0", "growth_rate": None}]
    p = ec.isp_points(rows, "u").set_index("series")
    assert p.loc["isp_overall", "period"] == pd.Timestamp(2026, 9, 1)
    assert p.loc["isp_retail_trade", "period"] == pd.Timestamp(2026, 1, 1)


def test_gva_levels_and_growth_share_a_row_and_quarters_start_in_april():
    lvl = [{"base_year": "2022-23", "frequency": "Quarterly", "year": "2026-27", "quarter": "Q1", "industry": "Manufacturing",
            "subindustry": None, "institutional_sector": None, "current_price": "1500000", "constant_price": "1300000"}]
    gr = [{"base_year": "2022-23", "frequency": "Quarterly", "year": "2026-27", "quarter": "Q1", "industry": "Manufacturing",
           "subindustry": None, "current_price": "9.1", "constant_price": "7.7"}]
    gdp = [{"base_year": "2022-23", "frequency": "Quarterly", "year": "2025-26", "quarter": "Q4", "current_price": "9000000",
            "constant_price": "8000000"}]
    p = ec.nas_points({"1": lvl, "21": gr, "5": gdp}, "2022-23", "u").set_index("series")
    assert (p.loc["gva_manufacturing_real", "value"], p.loc["gva_manufacturing_real", "yoy"]) == (1300000.0, 7.7)
    assert p.loc["gva_manufacturing_real", "period"] == pd.Timestamp(2026, 4, 1)
    assert p.loc["gdp_level_nominal", "period"] == pd.Timestamp(2026, 1, 1)          # Q4 of 2025-26 is Jan-Mar 2026


def test_wpi_tree_keeps_groups_not_items_and_reads_both_bases_column_names():
    rows = [{"base_year": "2022-23", "year": 2026, "month": "November", "major_group": "Wholesale Price Index", "group": None,
             "sub_group": None, "sub_sub_group": None, "item": None, "index_value": "113.6"},
            {"base_year": "2022-23", "year": 2026, "month": "November", "major_group": "Primary Articles", "group": None,
             "sub_group": None, "sub_sub_group": None, "item": None, "index_value": "118.0"},
            {"base_year": "2022-23", "year": 2026, "month": "November", "major_group": "Primary Articles", "group": "Food Articles",
             "sub_group": "Milk", "sub_sub_group": None, "item": None, "index_value": "121.0"},
            {"base_year": "2022-23", "year": 2026, "month": "November", "major_group": "Primary Articles", "group": "Food Articles",
             "sub_group": "Milk", "sub_sub_group": None, "item": "Milk", "index_value": "121.0"}]
    p = ec.wpi_tree_points(rows, "2022-23", "u")
    assert p["series"].tolist() == ["wpi_primary_articles", "wpi_primary_articles__food_articles__milk"]
    old = [{"base_year": "2011-12", "year": 2019, "month": "November", "majorgroup": "Fuel & power", "group": None,
            "subgroup": None, "sub_subgroup": None, "item": None, "index_value": "102.0"}]
    assert ec.wpi_tree_points(old, "2011-12", "u")["series"].tolist() == ["wpi_fuel_power"]


def test_plfs_monthly_and_quarterly_rates():
    base = {"state": "All India", "gender": "person", "unit": "%"}
    rows = [{**base, "frequency": "Monthly", "indicator": "UR (Unemployment Rate, in per cent)", "year": "2026", "month": "November",
             "AgeGroup": "15 years and above", "sector": "rural + urban", "value": "4.7"},
            {**base, "frequency": "Monthly", "indicator": "UR (Unemployment Rate, in per cent)", "year": "2026", "month": "November",
             "AgeGroup": "15-29 years", "sector": "urban", "value": "17.0"},
            {**base, "frequency": "Quarterly", "indicator": "UR (Unemployment Rate, in per cent)", "year": "2026", "quarter": "Jul-Sep",
             "AgeGroup": "15 years and above", "sector": "rural + urban", "value": "5.1"},
            {**base, "gender": "male", "frequency": "Monthly", "indicator": "UR (Unemployment Rate, in per cent)", "year": "2026",
             "month": "November", "AgeGroup": "15 years and above", "sector": "rural + urban", "value": "4.1"}]
    p = ec.plfs_points(rows, "u").set_index("series")
    assert dict(p["value"]) == {"plfs_ur": 4.7, "plfs_ur_urban_youth": 17.0, "plfs_q_ur": 5.1}
    assert p.loc["plfs_q_ur", "period"] == pd.Timestamp(2026, 7, 1)
    assert ec.plfs_release(pd.Timestamp(2026, 10, 1), CAL) == date(2026, 11, 16)      # 15 Nov 2026 is a Sunday


WSS_2026 = """<table><tr><td>2. Foreign Exchange Reserves*</td></tr><tr><td>Item</td><td>As on December 4, 2026</td></tr>
<tr><td>1 Total Reserves</td><td>6495648</td><td>698588</td><td>-7716</td><td>-802</td></tr>
<tr><td>1.1 Foreign Currency Assets #</td><td>5389156</td><td>579590</td></tr>
<tr><td>1.2 Gold</td><td>892016</td><td>95934</td></tr></table>
<table><tr><td>4. Scheduled Commercial Banks - Business in India</td></tr><tr><td>(&#8377; Crore)</td></tr>
<tr><td>Outstanding as on Nov. 30, 2026</td></tr>
<tr><td>2.1 Aggregate Deposits</td><td>28335254</td><td>288328</td><td>1678898</td><td>2106467</td><td>2242033</td><td>4075755</td></tr>
<tr><td>2.1a Growth (Per cent)</td><td>1.0</td><td>7.4</td><td>8.0</td><td>10.2</td><td>16.8</td></tr>
<tr><td>7 Bank Credit</td><td>23488536</td><td>376995</td><td>1285471</td><td>2128639</td><td>2020488</td><td>3959093</td></tr>
<tr><td>7.1a Growth (Per cent)</td><td>1.6</td><td>7.0</td><td>10.0</td><td>11.5</td><td>20.3</td></tr></table>
<table><tr><td>6. Money Stock: Components and Sources</td></tr><tr><td>(&#8377; Crore)</td><td>Outstanding as on</td><td>2026</td>
<td>Mar. 31</td><td>Nov. 30</td></tr>
<tr><td>M3</td><td>31453126</td><td>33924024</td><td>279574</td><td>0.8</td><td>1849568</td><td>6.8</td><td>2470899</td><td>7.9</td>
<td>2618766</td><td>9.9</td><td>4787867</td><td>16.4</td></tr></table>
<p>Weekly Statistical Supplement</p>"""

WSS_2016 = """<table><tr><td>2. Foreign Exchange Reserves </td></tr><tr><td>As on January 22, 2016</td></tr>
<tr><td>1 Total Reserves</td><td>23,381.3</td><td>347,562.9</td></tr></table>
<table><tr><td>4. Scheduled Commercial Banks - Business in India</td></tr><tr><td>(&#8377; Billion)</td></tr>
<tr><td>Outstanding</td><td>as on Jan. 8,</td><td>2016 </td></tr>
<tr><td>7 Bank Credit</td><td>70,808.3</td><td>638.3</td><td>3,683.7</td><td>5,444.1</td><td>5,905.9</td><td>7,183.6</td></tr>
<tr><td>7.1a Growth (Per cent)</td><td>0.9</td><td>6.1</td><td>8.3</td><td>10.2</td><td>11.3</td></tr></table>"""


def test_the_weekly_supplement_reserves_banks_and_money():
    p = ec.wss_points(WSS_2026, date(2026, 12, 11), "u").set_index("series")
    assert p.loc["fx_total", "value"] == 698588 and p.loc["fx_total", "period"] == pd.Timestamp(2026, 12, 4)
    assert p.loc["fx_gold", "value"] == 95934
    assert (p.loc["scb_credit", "value"], p.loc["scb_credit", "yoy"]) == (23488536, 20.3)
    assert p.loc["scb_deposits", "period"] == pd.Timestamp(2026, 11, 30)
    assert (p.loc["m3", "value"], p.loc["m3", "yoy"], p.loc["m3", "period"]) == (33924024, 16.4, pd.Timestamp(2026, 11, 30))
    assert (p["release_date"] == pd.Timestamp(2026, 12, 11)).all()
    old = ec.wss_points(WSS_2016, date(2016, 1, 29), "u").set_index("series")
    assert old.loc["fx_total", "value"] == 347562.9
    assert old.loc["scb_credit", "value"] == pytest.approx(7080830.0)              # Rs billion x 100 = Rs crore
    assert old.loc["scb_credit", "period"] == pd.Timestamp(2016, 1, 8)


WSS_2019 = """<table><tr><td>4. Scheduled Commercial Banks - Business in India</td></tr><tr><td>(&#8377; Crore)</td></tr>
<tr><td>Outstanding</td><td>as on Aug. 16, 2019</td></tr>
<tr><td>2.1 Aggregate Deposits</td><td>126,802.0</td><td>&#8211;64,381.0</td><td>85,119.0</td><td>106,427.2</td><td>882,739.9</td><td>1,169,030.6</td></tr>
<tr><td>2.1a Growth (Per cent)</td><td>&#8211;0.5</td><td>0.7</td><td>0.8</td><td>8.3</td><td>10.2</td></tr>
<tr><td>2.1.1 Demand</td><td>1,315,924.0</td><td>&#8211;8,123.0</td><td>1</td><td>1</td><td>1</td><td>1</td></tr>
<tr><td>2.1.2 Time</td><td>11,364,264.0</td><td>&#8211;56,269.0</td><td>1</td><td>1</td><td>1</td><td>1</td></tr>
<tr><td>7 Bank Credit*</td><td>9,682,964.0</td><td>&#8211;46,041.0</td><td>47,738.3</td><td>&#8211;88,758.4</td><td>992,024.9</td><td>1,009,800.8</td></tr>
<tr><td>7.1a Growth (Per cent)</td><td>&#8211;0.5</td><td>0.5</td><td>&#8211;0.9</td><td>12.4</td><td>11.6</td></tr></table>
<p>Weekly Statistical Supplement</p>"""


def test_a_footnote_mark_and_a_total_that_does_not_add_up():
    # 8 Apr 2022 to 2023 printed "7 Bank Credit*"; 16 Aug 2019 printed deposits of 126,802.0 beside demand 1,315,924.0
    # and time 11,364,264.0: the sum of the parts is kept, and the status says so
    p = ec.wss_points(WSS_2019, date(2019, 9, 6), "u").set_index("series")
    assert (p.loc["scb_credit", "value"], p.loc["scb_credit", "yoy"]) == (9682964.0, 11.6)
    assert p.loc["scb_deposits", "value"] == 1315924.0 + 11364264.0 and p.loc["scb_deposits", "yoy"] == 10.2
    assert "does not add up" in p.loc["scb_deposits", "status"]
    q = ec.wss_points(WSS_2026, date(2026, 12, 11), "u").set_index("series")
    assert q.loc["scb_deposits", "status"] == "Aggregate Deposits"              # no parts printed: the total as printed


def test_wss_releases_are_found_by_title():
    t = [("Dec 11, 2026", 64180, "Reserve Bank of India – Bulletin Weekly Statistical Supplement – Extract"),
         ("Dec 11, 2026", 64181, "Money Market Operations as on December 10, 2026"),
         ("Jan 30, 2004", 9696, "Reserve Bank of India – Bulletin\r\nWeekly Statistical Supplement – Extract")]
    assert ec.wss_releases(t) == [(date(2004, 1, 30), 9696), (date(2026, 12, 11), 64180)]
    # the nightly run reads RBI's archive page, whose dates come as Timestamps (zen.data.macro.archive_rows)
    a = [(pd.Timestamp(2026, 12, 25), 64256, "Reserve Bank of India – Bulletin Weekly Statistical Supplement – Extract"),
         (pd.Timestamp(2026, 12, 28), 64264, "RBI releases ‘Statistical Tables Relating to Banks in India: 2025-26’")]
    assert ec.wss_releases(a) == [(date(2026, 12, 25), 64256)]


def test_mpc_schedule_and_the_next_releases():
    text = "will meet during the 2026-27 on the dates indicated below: April 6, 7 and 8, 2026 June 3, 4 and 5, 2026"
    assert ec.mpc_schedule(text) == [("2026-04-06", "2026-04-08"), ("2026-06-03", "2026-06-05")]
    nxt = ec.next_releases(date(2026, 12, 23), CAL, {"cpi": pd.Timestamp(2026, 11, 1), "gdp": pd.Timestamp(2026, 7, 1),
                                                     "plfs": pd.Timestamp(2026, 11, 1)})
    got = {x["key"]: x["date"] for x in nxt}
    assert got["cpi"] == "2027-01-12" and got["gdp"] == "2027-02-26" and got["mpc"] == "2027-02-05"
    assert got["plfs"] == "2027-01-15"
    assert [x["date"] for x in nxt] == sorted(x["date"] for x in nxt)


def test_bis_oecd_and_the_weo():
    bis = "FREQ,EER_TYPE,EER_BASKET,REF_AREA,TIME_PERIOD,OBS_VALUE\nM,R,B,IN,2026-09,101.5\nM,R,B,IN,2026-10,\n"
    p = ec.bis_eer_points(bis, "reer_bis", "u")
    assert p["value"].tolist() == [101.5] and p["period"].iloc[0] == pd.Timestamp(2026, 9, 1)
    cli = "REF_AREA,FREQ,TIME_PERIOD,OBS_VALUE\nIND,M,2026-11,99.71\nFRA,M,2026-11,98.0\n"
    assert ec.oecd_cli_points(cli, "u")["series"].tolist() == ["cli_india"]
    weo = ("COUNTRY,INDICATOR,FREQUENCY,TIME_PERIOD,OBS_VALUE,PUBLICATION_DATE,LATEST_ACTUAL_ANNUAL_DATA\n"
           "IND,NGDP_RPCH,A,2026,7.011559,2026-10-13T02:00:00Z,FY2025/26\nG001,PCPIPCH,A,2026,4.653909,2026-10-13T02:00:00Z,\n")
    w = ec.weo_points(weo, "u").set_index("series")
    assert w.loc["weo_gdp_india", "value"] == 7.012 and w.loc["weo_gdp_india", "base"] == "fiscal year"
    assert w.loc["weo_gdp_india", "status"].startswith("WEO Oct 2026")
    assert w.loc["weo_cpi_world", "release_date"] == pd.Timestamp(2026, 10, 13)


def test_h15_and_bls():
    h15 = ('"Series Description","Federal funds effective rate"\n"Unit:","Percent"\n"Multiplier:","1"\n"Currency:","NA"\n'
           '"Unique Identifier: ","H15/H15/RIFSPFF_N.D"\n"Time Period","RIFSPFF_N.D"\n2026-12-18,4.14\n2026-12-19,ND\n')
    p = ec.h15_points(h15, "u")
    assert p["series"].tolist() == ["us_fedfunds"] and p["value"].tolist() == [4.14]
    assert ec.release_rule("us", "us_fedfunds", pd.Timestamp(2026, 12, 18), CAL)[0] == date(2026, 12, 21)
    bls = {"status": "REQUEST_SUCCEEDED", "Results": {"series": [{"seriesID": "CUUR0000SA0", "data": [
        {"year": "2026", "period": "M11", "value": "336.040"}, {"year": "2025", "period": "M13", "value": "330"}]}]}}
    b = ec.bls_points(bls, "u")
    assert b["period"].tolist() == [pd.Timestamp(2026, 11, 1)] and b["value"].tolist() == [336.04]


def test_a_value_is_stored_once_a_revision_is_a_new_row_and_own_release_dates_are_kept(tmp_path):
    fresh = pd.DataFrame([{"series": "fx_total", "base": "RBI", "period": pd.Timestamp(2026, 12, 4), "value": 698588.0, "yoy": None,
                           "unit": "US$ million", "status": "Total Reserves", "source_url": "u", "release_date": pd.Timestamp(2026, 12, 11)}])
    add = ec.merge("rbi", ec.load("rbi", tmp_path), fresh, SEEN, CAL)
    assert add["release_date"].iloc[0] == pd.Timestamp(2026, 12, 11) and add["revision"].iloc[0] == 0
    assert ec.append("rbi", add, tmp_path) == 1
    assert ec.merge("rbi", ec.load("rbi", tmp_path), fresh, SEEN, CAL).empty
    rev = ec.merge("rbi", ec.load("rbi", tmp_path), fresh.assign(value=698600.0, release_date=pd.Timestamp(2026, 12, 18)), SEEN, CAL)
    assert rev["revision"].tolist() == [1] and rev["release_date"].iloc[0] == pd.Timestamp(2026, 12, 18)
    ec.append("rbi", rev, tmp_path)
    st = ec.load("rbi", tmp_path)
    assert len(st) == 2 and ec.as_of(st, "2026-12-12")["value"].tolist() == [698588.0]
    # a CPI month takes MoSPI's calendar in a backfill
    cpi = pd.DataFrame([{"series": "cpi24_01", "base": "2024", "period": pd.Timestamp(2026, 3, 1), "value": 104.0, "yoy": 3.0,
                         "unit": "index", "status": "Food and beverages", "source_url": "u"}])
    c = ec.merge("cpi24", ec.load("cpi24", tmp_path), cpi, SEEN, CAL, backfill=True)
    assert c["release_date"].iloc[0] == pd.Timestamp(2026, 4, 13)
