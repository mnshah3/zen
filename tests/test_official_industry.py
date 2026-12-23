"""Official monthly industry statistics (zen.data.official_industry, jobs.update_official_industry): the rules that
date each month, keep revisions, and read the sources' own layouts."""
from datetime import date, datetime, timezone

import pandas as pd

from jobs import update_official_industry as job
from zen.data import official_industry as oi

CAL = oi.Calendar(pd.bdate_range("2024-01-01", "2026-12-31"))


def test_release_dates_follow_mospis_calendar():
    # IIP before Mar 2025: the 12th of the second month after, or the working day before
    assert oi.calendar_release("iip_general", pd.Timestamp(2024, 8, 1), CAL) == date(2024, 10, 11)
    # from Mar 2025: the 28th of the next month, or the next working day (28 Nov 2026 is a Saturday)
    assert oi.calendar_release("iip_general", pd.Timestamp(2026, 10, 1), CAL) == date(2026, 11, 30)
    assert oi.calendar_release("iip_general", pd.Timestamp(2026, 4, 1), CAL) == date(2026, 6, 1)      # moved by MoSPI
    assert oi.calendar_release("cpi_general", pd.Timestamp(2026, 3, 1), CAL) == date(2026, 4, 13)     # 12 Apr: a Sunday
    assert oi.calendar_release("cpi_general", pd.Timestamp(2020, 4, 1), CAL) is None                  # lockdown: undated
    assert oi.calendar_release("ici_overall", pd.Timestamp(2026, 4, 1), CAL) is None                  # by its own release


def test_a_month_is_stored_once_and_a_revision_is_a_new_row():
    seen = datetime(2026, 12, 2, 13, tzinfo=timezone.utc)
    fresh = pd.DataFrame([{"series": "cpi_general", "base": "2024", "period": pd.Timestamp(2026, 10, 1), "value": 110.05, "yoy": 6.09,
                           "unit": "index", "status": "P", "source_url": "u"}])
    rel = lambda s, p: (date(2026, 11, 12), "calendar")                                              # noqa: E731
    first = oi.merge(pd.DataFrame(columns=oi.COLUMNS), fresh, seen, rel, backfill=True)
    assert len(first) == 1 and first["revision"].iloc[0] == 0 and first["release_date"].iloc[0] == pd.Timestamp(2026, 11, 12)
    assert len(oi.merge(first, fresh, seen, rel)) == 0                                               # unchanged: nothing
    later = fresh.assign(value=110.10, yoy=6.13)
    rev = oi.merge(first, later, seen, rel)
    assert rev["revision"].tolist() == [1] and rev["release_basis"].iloc[0] == "revision first seen by zen"
    # outside a backfill, a month first seen long after its calendar date takes the day zen saw it
    late = oi.merge(pd.DataFrame(columns=oi.COLUMNS), fresh, seen, rel)
    assert late["release_date"].iloc[0] == pd.Timestamp(2026, 12, 2) and late["release_basis"].iloc[0] == "first seen by zen"


def test_identical_duplicates_are_kept_once_and_differing_ones_left_out():
    row = {"series": "cpi_food", "base": "2012", "unit": "index", "status": "F", "source_url": "u"}
    rows = pd.DataFrame([{**row, "period": pd.Timestamp(2022, 6, 1), "value": 174.9, "yoy": 7.56},
                         {**row, "period": pd.Timestamp(2022, 6, 1), "value": 174.9, "yoy": 7.56},
                         {**row, "period": pd.Timestamp(2023, 8, 1), "value": 192.5, "yoy": 9.19},
                         {**row, "period": pd.Timestamp(2023, 8, 1), "value": 192.6, "yoy": 9.19},
                         {**row, "period": pd.Timestamp(2023, 9, 1), "value": 190.0, "yoy": 8.0}])
    out = job.dedupe(rows)
    assert out["period"].dt.strftime("%Y-%m").tolist() == ["2022-06", "2023-09"]


def test_the_core_industries_release_line_and_the_newest_release():
    assert oi.ici_release_date("embargoed against publication ... till 5.00 PM today i.e. 31st May 2021.") == date(2021, 5, 31)
    assert oi.ici_release_date("New Delhi, Dated: November 29th, 2024") == date(2024, 11, 29)
    assert oi.ici_release_date("Index of Eight Core Industries (Base: 2004-05=100) April 2012") is None
    page = '<a href="eight_core_infra/Press_Release_ICI_20261120.pdf">x</a><a href="eight_core_infra/Core_Industries_2011_12_20260720.xlsx">y</a>'
    assert oi.ici_latest_release(page)[1] == date(2026, 11, 20)
    assert set(oi.ici_workbooks(page)) == {"2011-12"}
    arc = '<a href="archive_data/ici_press_release/IPR_2026_09.pdf">Sep</a>'
    assert oi.ici_archive(arc)[0][0] == pd.Timestamp(2026, 9, 1)


def test_base_2011_12s_overall_growth_column_is_read(monkeypatch):
    heads = ["Months/Years", "Overall Growth rate", "Growth of Coal (%)", "Growth of  Crude Oil (%)", "Growth of  Natural Gas (%)",
             "Growth of  Petroleum Refinery Products (%)", "Growth of  Fertilizers  (%)", "Growth of  Steel  (%)", "Growth of  Cement (%)",
             "Growth of  Electricity  (%)"]
    idx = ["Months/Years", "Overall Index (Base:2011-12=100)", "Index of Coal", "Index of Crude Oil", "Index of Natural Gas",
           "Index of Petroleum Refinery Products", "Index of Fertilizers", "Index of Steel", "Index of Cement", "Index of Electricity"]
    may = 45047                                                         # 1 May 2023, an Excel serial day
    sheets = {"Index": [idx, [may] + [100.0 + i for i in range(9)]], "Growth (%)": [heads, [may] + [1.0 + i for i in range(9)]]}
    monkeypatch.setattr(oi, "xlsx_sheets", lambda data: sheets)
    got = oi.ici_points(b"", "2011-12", "u")
    o = got[got["series"] == "ici_overall"].iloc[0]
    assert (o["value"], o["yoy"]) == (100.0, 1.0) and len(got) == 9


def test_wpi_growth_is_the_index_against_a_year_before_in_the_same_base():
    rows = [{"base_year": "2022-23", "year": 2025, "month": "October", "major_group": "Wholesale Price Index", "group": None,
             "index_value": "110.0"},
            {"base_year": "2022-23", "year": 2026, "month": "October", "major_group": "Wholesale Price Index", "group": None,
             "index_value": "113.3"},
            {"base_year": "2022-23", "year": 2026, "month": "October", "major_group": "Wholesale Price Index",
             "group": "Food Articles", "index_value": "130.0"}]
    out = oi.wpi_points(rows, "wpi_all", "2022-23", "u").sort_values("period")
    assert out["value"].tolist() == [110.0, 113.3]                     # the group's row is not the headline
    assert pd.isna(out["yoy"].iloc[0]) and out["yoy"].iloc[1] == 3.0


def test_gdp_quarters_are_dated_by_their_first_month():
    rows = [{"base_year": "2022-23", "series": "Current", "year": "2026-27", "frequency": "Quarterly", "quarter": "Q2",
             "current_price": "12.5", "constant_price": "7.9"},
            {"base_year": "2022-23", "series": "Current", "year": "2025-26", "frequency": "Quarterly", "quarter": "Q4",
             "current_price": "9.2", "constant_price": "8.6"}]
    out = oi.gdp_points(rows, "2022-23", "u")
    got = {(r.series, r.period.strftime("%Y-%m")): r.yoy for r in out.itertuples()}
    assert got == {("gdp_real", "2026-07"): 7.9, ("gdp_nominal", "2026-07"): 12.5, ("gdp_real", "2026-01"): 8.6,
                   ("gdp_nominal", "2026-01"): 9.2}


def test_wpi_and_gdp_release_dates():
    assert oi.calendar_release("wpi_all", pd.Timestamp(2026, 10, 1), CAL) == date(2026, 11, 16)     # 14 Nov: a Saturday
    assert oi.calendar_release("gdp_real", pd.Timestamp(2026, 7, 1), CAL) == date(2026, 11, 30)     # Q2: end of November
    assert oi.calendar_release("gdp_real", pd.Timestamp(2026, 1, 1), CAL) == date(2026, 5, 29)      # Q4: 31 May a Sunday
