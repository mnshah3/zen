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
