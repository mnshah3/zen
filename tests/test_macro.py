"""India's macro series (zen.data.macro, jobs.update_macro): reading each source's own layout, keeping every value
point in time, and the rules that turn RBI's press releases into decisions."""
from datetime import datetime, timezone

import pandas as pd

from zen.data import macro

BIS_CSV = """FREQ,REF_AREA,UNIT_MEASURE,TIME_PERIOD,OBS_VALUE,OBS_STATUS
D,IN,368,2001-03-30,7,A
D,IN,368,2001-04-02,7,A
D,IN,368,2001-04-03,8.5,A
D,IN,368,2001-04-04,8.5,A
D,IN,368,2001-04-07,,M
D,IN,368,2001-04-27,9,A
"""


def test_bis_keeps_the_repo_era_and_skips_missing_days():
    p = macro.bis_points(BIS_CSV)
    assert p["date"].min() == pd.Timestamp(2001, 4, 3)                  # the bank rate before is left out
    assert p["value"].tolist() == [8.5, 8.5, 9.0]                        # the missing day has no row
    ch = macro.changes(p)
    assert ch[["value", "prev"]].values.tolist() == [[9.0, 8.5]]


H10_CSV = '''"Series Description","Euro-Area Euro","United Kingdom Pound","Indian Rupee","Japanese Yen"
"Unit:","Number","Number","Number","Number"
"Multiplier:","1","1","1","1"
"Currency:","NA","NA","NA","NA"
"Unique Identifier: ","H10/H10/RXI$US_N.B.EU","H10/H10/RXI$US_N.B.UK","H10/H10/RXI_N.B.IN","H10/H10/RXI_N.B.JA"
"Time Period","RXI$US_N.B.EU","RXI$US_N.B.UK","RXI_N.B.IN","RXI_N.B.JA"
2026-12-10,1.0805,1.2953,92.6700,161.4600
2026-12-11,1.0790,1.2918,ND,161.3300
'''
ECB_CSV = """KEY,FREQ,CURRENCY,CURRENCY_DENOM,EXR_TYPE,EXR_SUFFIX,TIME_PERIOD,OBS_VALUE
EXR.D.INR.EUR.SP00.A,D,INR,EUR,SP00,A,2026-12-15,98.7385
EXR.D.USD.EUR.SP00.A,D,USD,EUR,SP00,A,2026-12-15,1.0712
EXR.D.CHF.EUR.SP00.A,D,CHF,EUR,SP00,A,2026-12-15,0.93
"""


def test_the_rupee_from_h10_and_the_ecb():
    h = macro.h10_points(H10_CSV)
    inr = h[h["series"] == "usdinr_h10"]
    assert inr["value"].tolist() == [92.67]                              # "ND" is no rate, not zero
    assert set(h["series"]) == {"usdinr_h10", "eurusd_h10", "gbpusd_h10", "usdjpy_h10"}
    e = macro.ecb_points(ECB_CSV)
    assert dict(zip(e["series"], e["value"])) == {"eurinr_ecb": 98.7385, "eurusd_ecb": 1.0712}   # CHF not kept


NSE_CSV = """Index Name,Index Date,Open Index Value,High Index Value,Low Index Value,Closing Index Value,Points Change,Change(%),Volume,Turnover (Rs. Cr.),P/E,P/B,Div Yield
Nifty 50,16-12-2026,1,1,1,26000.5,1,1,1,1,22,3,1.2
Nifty 8-13 yr G-Sec,16-12-2026,3054.12,3055.48,3051.09,3052.27,-1.26,-.04,-,-,-,-,-
Nifty Composite G-sec Index,16-12-2026,3154.44,3154.65,3150.75,3151.62,-2.21,-.07,-,-,-,-,-
Nifty 10 yr Benchmark G-Sec,16-12-2026,2673.51,2673.91,2668.92,2670.51,-2.48,-.09,-,-,-,-,-
Nifty 10 yr Benchmark G-Sec (Clean Price),16-12-2026,854.06,854.19,852.59,853.1,-0.97,-.11,-,-,-,-,-
Nifty BHARAT Bond Index - April 2030,16-12-2026,1612.33,1612.35,1611.04,1611.04,-0.96,-.06,-,-,-,-,-
"""


def test_the_gsec_indices_from_nses_file():
    g = macro.gsec_points(NSE_CSV, "2026-12-16")
    assert dict(zip(g["series"], g["value"])) == {"gsec_8_13": 3052.27, "gsec_composite": 3151.62, "gsec10_tri": 2670.51,
                                                  "gsec10_clean": 853.1}
    assert (g["date"] == pd.Timestamp(2026, 12, 16)).all()


def test_a_day_is_stored_once_and_a_changed_value_is_a_new_revision(tmp_path):
    seen = datetime(2026, 12, 17, 10, tzinfo=timezone.utc)
    fresh = macro.bis_points(BIS_CSV)
    first = macro.merge(macro.load("policy_rate", tmp_path), fresh, seen)
    assert macro.append("policy_rate", first, tmp_path) == 3
    assert len(macro.merge(macro.load("policy_rate", tmp_path), fresh, seen)) == 0
    moved = fresh.copy()
    moved.loc[moved["date"] == pd.Timestamp(2001, 4, 27), "value"] = 8.75
    later = datetime(2026, 12, 18, 10, tzinfo=timezone.utc)
    rev = macro.merge(macro.load("policy_rate", tmp_path), moved, later)
    assert rev["revision"].tolist() == [1]
    macro.append("policy_rate", rev, tmp_path)
    st = macro.load("policy_rate", tmp_path)
    assert len(st) == 4 and macro.latest(st)["value"].tolist() == [8.5, 8.5, 8.75]
    # as zen held it at the end of 17 Dec, before the revision
    assert macro.as_of(st, "2026-12-17")["value"].tolist() == [8.5, 8.5, 9.0]


ARCHIVE = """<tr><td class="tableheader" colspan="4" align="left"><b>Dec 04, 2026<b></td></tr>
<tr><td><a class='link2' href=BS_PressReleaseDisplay.aspx?prid=64116>Monetary Policy Statement, 2026-27 Resolution of the Monetary Policy
 Committee December 2 to 4, 2026</a></td></tr>
<tr><td><a class='link2' href=BS_PressReleaseDisplay.aspx?prid=64117>Governor’s Statement: December 4, 2026</a></td></tr>
<tr><td class="tableheader" colspan="4" align="left"><b>Dec 03, 2026<b></td></tr>
<tr><td><a class='link2' href=BS_PressReleaseDisplay.aspx?prid=64100>Money Market Operations as on December 02, 2026</a></td></tr>"""


def test_the_archive_page_and_which_titles_are_decisions():
    rows = macro.archive_rows(ARCHIVE)
    assert [(d.strftime("%Y-%m-%d"), p) for d, p, _ in rows] == [("2026-12-04", 64116), ("2026-12-04", 64117), ("2026-12-03", 64100)]
    assert [macro.title_kind(t) for _, _, t in rows] == ["mpc", None, None]
    assert macro.title_kind("Mid-Quarter Monetary Policy Review: September 2010") == "review"
    assert macro.title_kind("First Bi-monthly Monetary Policy Statement, 2014-15 By Dr. Raghuram G. Rajan") == "review"
    assert macro.title_kind("RBI cuts Repo Rate") == "unscheduled"
    assert macro.title_kind("Reserve Bank Announces Monetary Policy Measures") == "unscheduled"
    # notices and other releases are not decisions
    assert macro.title_kind("Annual Policy Statement for 2008-09 on April 29, 2008") is None
    assert macro.title_kind("RBI Governor's Monetary Policy Statement to be telecast Live") is None
    assert macro.title_kind("Minutes of the Monetary Policy Committee Meeting, October 5 to 7, 2026") is None
    assert macro.title_kind("RBI hikes Interest Rates on NRE and FCNR(B) Deposits") is None


def test_the_rate_and_stance_an_mpc_resolution_states():
    hike = ("the MPC voted to increase the policy repo rate under the liquidity adjustment facility (LAF) by 50 bps to 6.00 per "
            "cent. Consequently, the SDF rate stands adjusted at 5.75 per cent. The MPC also decided to retain the stance of "
            "calibrated tightening.")
    assert macro.parse_resolution(hike) == {"rate": 6.0, "stance": "calibrated tightening"}
    cut = ("reduce the policy repo rate under the liquidity adjustment facility (LAF) by 25 basis points from 6.5 per cent to "
           "6.25 per cent with immediate effect. The decision of the MPC is consistent with an accommodative stance of monetary policy.")
    assert macro.parse_resolution(cut) == {"rate": 6.25, "stance": "accommodative"}
    change = "The MPC also decided to change the stance from withdrawal of accommodation to neutral."
    assert macro.parse_resolution(change)["stance"] == "neutral"
    assert macro.parse_resolution("Accordingly, the MPC unanimously voted to continue with a neutral stance.")["stance"] == "neutral"


def test_decisions_from_statements_and_the_rate_series(tmp_path):
    pts = pd.DataFrame({"series": "repo_bis", "date": pd.to_datetime(["2008-06-10", "2008-06-12", "2008-07-29", "2008-07-30",
                                                                       "2008-08-05", "2008-10-24"]),
                        "value": [7.75, 8.0, 8.0, 9.0, 9.0, 9.0], "source": "BIS"})
    titles = [(pd.Timestamp("2008-06-11"), 1, "RBI increases Repo Rate"),
              (pd.Timestamp("2008-07-22"), 2, "RBI's First Quarter Review of Annual Statement on Monetary Policy for 2008-09 on RBI Website at 12.00 Noon"),
              (pd.Timestamp("2008-07-29"), 3, "First Quarter Review of the Annual Statement on Monetary Policy for the Year 2008-09"),
              (pd.Timestamp("2008-10-24"), 4, "RBI Governor announces Mid-term Review of Annual Policy for 2008-09")]
    d = macro.build_decisions(titles, pts, pd.bdate_range("2008-01-01", "2008-12-31"))
    got = [(r.date.strftime("%m-%d"), r.kind, r.action, int(r.bp), r.rate) for r in d.itertuples()]
    assert got == [("06-11", "unscheduled", "hike", 25, 8.0), ("07-29", "review", "hike", 100, 9.0), ("10-24", "review", "hold", 0, 9.0)]
    assert d["in_session"].tolist()[1:] == [True, True] and pd.isna(d["in_session"].iloc[0])   # the hour of a move is not stated
    assert macro.check_decisions(d, pts) == []
    # stored once; an unchanged rebuild adds nothing, a changed one is a new revision
    seen = datetime(2026, 12, 17, tzinfo=timezone.utc)
    macro.append_decisions(macro.merge_decisions(macro.load_decisions_raw(tmp_path), d, seen), tmp_path)
    assert len(macro.merge_decisions(macro.load_decisions_raw(tmp_path), d, seen)) == 0
    d2 = d.copy()
    d2.loc[2, "stance"] = "neutral"
    add = macro.merge_decisions(macro.load_decisions_raw(tmp_path), d2, seen)
    assert add["revision"].tolist() == [1]
