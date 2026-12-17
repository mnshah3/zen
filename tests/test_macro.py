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
