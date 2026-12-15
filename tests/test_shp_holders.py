"""Who holds a company by name, from each shareholding filing's document (zen.data.shp_holders)."""

from __future__ import annotations

import duckdb
import pandas as pd

from zen.data import shareholding_detail as detail
from zen.data import shp_holders as H

HEAD = """<?xml version="1.0" encoding="UTF-8"?>
<xbrli:xbrl xmlns:xbrli="http://www.xbrl.org/2003/instance" xmlns:xbrldi="http://xbrl.org/2006/xbrldi"
            xmlns:in-bse-shp="http://www.bseindia.com/xbrl/shp">"""


def _ctx(cid: str, axis: str, member: str, typed: bool) -> str:
    if typed:
        dim = (f'<xbrldi:typedMember dimension="in-bse-shp:{axis}"><in-bse-shp:Domain>{member}</in-bse-shp:Domain>'
               "</xbrldi:typedMember>")
    else:
        dim = f'<xbrldi:explicitMember dimension="in-bse-shp:{axis}">in-bse-shp:{member}</xbrldi:explicitMember>'
    return (f'<xbrli:context id="{cid}"><xbrli:entity><xbrli:identifier scheme="s">X</xbrli:identifier></xbrli:entity>'
            f"<xbrli:period><xbrli:instant>2026-09-30</xbrli:instant></xbrli:period><xbrli:scenario>{dim}</xbrli:scenario></xbrli:context>")


def _fact(tag: str, ref: str, value) -> str:
    return f'<in-bse-shp:{tag} contextRef="{ref}">{value}</in-bse-shp:{tag}>'


def _doc(whole_pct, promoter_pct, lines: list[tuple[str, str, dict, dict]], current: bool = True) -> bytes:
    """lines: (line id, holder axis, text facts, number facts). The current format splits a line over `D_<id>` (text)
    and `<id>` (numbers); the older one over `<id>D` and `<id>I`."""
    parts = [HEAD, _ctx("W", "CategoryOfShareholdersAxis", "ShareholdingPatternMember", False),
             _fact("ShareholdingAsAPercentageOfTotalNumberOfShares", "W", whole_pct), _fact("NumberOfShares", "W", "1000000"),
             _ctx("P", "CategoryOfShareholdersAxis", "ShareholdingOfPromoterAndPromoterGroupMember", False),
             _fact("ShareholdingAsAPercentageOfTotalNumberOfShares", "P", promoter_pct)]
    for line, axis, text, numbers in lines:
        t_id, n_id = (f"D_{line}", line) if current else (f"{line}D", f"{line}I")
        parts += [_ctx(t_id, axis, t_id, True), _ctx(n_id, axis, n_id, True)]
        parts += [_fact(k, t_id, v) for k, v in text.items()] + [_fact(k, n_id, v) for k, v in numbers.items()]
    parts.append("</xbrli:xbrl>")
    return "".join(parts).encode("utf-8")


PCT = "ShareholdingAsAPercentageOfTotalNumberOfShares"
# The current format (2023 on): fractions; promoter lines carry TypeOfPromoterShareholding, public ones do not.
CURRENT = _doc("1", "0.529", [
    ("CentralGovernmentOrStateGovernments_Context1", "DetailsSharesHeldByCentralGovernmentOrStateGovernmentsAxis",
     {"NameOfTheShareholder": "Tamilnadu Industrial Development Corporation Ltd", "TypeOfPromoterShareholding": "Promoter"},
     {"NumberOfShares": "278800", PCT: "0.2788", "NumberOfSharesEncumberedUnderPledged": "0"}),
    ("OthersIndianShareholders_Context2", "DetailsOfSharesHeldByOthersIndianShareholdersAxis",
     {"NameOfTheShareholder": "Tata Sons Pvt. Ltd.", "TypeOfPromoterShareholding": "Promoter",
      "CategoryOfOtherIndianShareholders": "Bodies Corporate"},
     {"NumberOfShares": "250200", PCT: "0.2502"}),
    ("InsuranceCompanies_Context3", "DetailsOfSharesHeldByInsuranceCompaniesAxis",
     {"NameOfTheShareholder": "Life Insurance Corporation of India"}, {"NumberOfShares": "21600", PCT: "0.0216"}),
    ("OtherNonInstitutions_Context4", "DetailsOfSharesHeldByOtherNonInstitutionsAxis",
     {"NameOfTheShareholder": "Clearing Members", "CategoryOfOtherNonInstitutions": "Clearing Members",
      "WhetherACategoryOrMoreThan1PercentageOfShareholding": "Category"},
     {"NumberOfShares": "300", PCT: "0.0003", "NumberOfShareholders": "12"}),
    ("Unclaimed_Context5", "DetailsOfSharesWhichRemainUnclaimedForPublicShareholdersAxis",
     {"NameOfTheShareholder": "Unclaimed suspense account"}, {"NumberOfShares": "900", PCT: "0.0009"}),
    ("Sbo_Context6", "SignificantBeneficialOwnersAxis",
     {"NameOfSignificantBeneficialOwners": "Arpit Khandelwal", "NameOfRegisteredOwner": "Plutus Wealth Management LLP"},
     {H.SBO_SHARE_TAG: "0.1768"}),
])

# Before 2023: percentages, no promoter tag (the axis decides), the name of a category line is the category's own.
OLDER = _doc("100", "52.9", [
    ("DetailsOfSharesHeldByOthersIndianShareholders001", "DetailsOfSharesHeldByOthersIndianShareholdersAxis",
     {"NameOfTheShareholder": "TATA SONS LIMITED", "CategoryOfOtherIndianShareholders": "Bodies Corporate"},
     {"NumberOfShares": "250200", PCT: "25.02"}),
    ("DetailsOfSharesHeldByOthersIndianShareholders002", "DetailsOfSharesHeldByOthersIndianShareholdersAxis",
     {"NameOfTheShareholder": "TAMILNADU INDUSTRIAL DEVELOPMENT CORPORATION LTD"}, {"NumberOfShares": "278800", PCT: "27.88"}),
    ("DetailsOfSharesHeldByIndividualShareholdersHoldingNominalShareCapitalInExcessOfRsTwoLakh001",
     "DetailsOfSharesHeldByIndividualShareholdersHoldingNominalShareCapitalInExcessOfRsTwoLakhAxis",
     {"NameOfTheShareholder": "JHUNJHUNWALA RAKESH RADHESHYAM"}, {"NumberOfShares": "52600", PCT: "5.26"}),
    ("DetailsOfSharesHeldByOtherNonInstitutions001", "DetailsOfSharesHeldByOtherNonInstitutionsAxis",
     {"NameOfTheShareholder": "Trusts", "CategoryOfOtherNonInstitutions": "Trusts"}, {"NumberOfShares": "80", PCT: "0.008"}),
], current=False)


def _by(rows):
    return {r["name_raw"]: r for r in rows}


def test_the_current_format_names_the_promoter_group_by_its_own_tag():
    rows = _by(H.parse(CURRENT))
    tidco, tata, lic = rows["Tamilnadu Industrial Development Corporation Ltd"], rows["Tata Sons Pvt. Ltd."], rows["Life Insurance Corporation of India"]
    assert tidco["table"] == tata["table"] == "promoter" and lic["table"] == "public"
    assert tidco["pct"] == 27.88 and lic["pct"] == 2.16 and tidco["shares"] == 278800       # fractions, kept in percent
    assert tata["name_norm"] == "TATA SONS PRIVATE LIMITED" and tata["category_raw"] == "Bodies Corporate"
    assert tidco["pledged_shares"] == 0 and lic["pledged_shares"] is None                   # zero is not silence
    assert tidco["promoter_agrees"] is True                                                  # 27.88 + 25.02 = 52.9


def test_category_lines_are_kept_but_never_taken_for_a_holder():
    rows = _by(H.parse(CURRENT))
    clearing = rows["Clearing Members"]
    assert clearing["is_category"] is True and clearing["n_holders"] == 12
    assert rows["Life Insurance Corporation of India"]["is_category"] is False


def test_unclaimed_shares_are_left_out_and_beneficial_owners_are_their_own_table():
    rows = H.parse(CURRENT)
    assert not any("Unclaimed" in (r["name_raw"] or "") for r in rows)
    sbo = [r for r in rows if r["table"] == "sbo"]
    assert len(sbo) == 1 and sbo[0]["name_raw"] == "Arpit Khandelwal" and sbo[0]["via"] == "Plutus Wealth Management LLP"
    assert sbo[0]["pct"] == 17.68


def test_the_older_format_reads_the_same_way_by_its_axes():
    rows = _by(H.parse(OLDER))
    assert rows["TATA SONS LIMITED"]["table"] == rows["TAMILNADU INDUSTRIAL DEVELOPMENT CORPORATION LTD"]["table"] == "promoter"
    jj = rows["JHUNJHUNWALA RAKESH RADHESHYAM"]
    assert jj["table"] == "public" and jj["pct"] == 5.26                                     # percents stay percents
    assert rows["Trusts"]["is_category"] is True                                              # named for its category
    assert rows["TATA SONS LIMITED"]["line"] == "DetailsOfSharesHeldByOthersIndianShareholders001"   # D and I joined
    assert rows["TATA SONS LIMITED"]["promoter_agrees"] is True


def test_a_promoter_group_that_does_not_add_up_is_marked():
    rows = H.parse(OLDER.replace(b">52.9<", b">60<"))
    assert rows and all(r["promoter_agrees"] is False for r in rows)


def test_a_document_with_no_named_holder_or_not_a_document_gives_nothing():
    assert H.parse(b"<not xml") == []
    assert H.parse(_doc("1", "0.5", [])) == []


def test_names_are_spelt_one_way_for_matching():
    assert H.norm_name("Mr. Rakesh  Jhunjhunwala") == "RAKESH JHUNJHUNWALA"
    assert H.norm_name("M/S. Smt. A & B Pvt Ltd") == "A AND B PRIVATE LIMITED"
    assert H.norm_name(None) == ""


def test_rows_are_written_by_year_read_again_once_and_rebuilt(tmp_path):
    meta = {"record_id": "77", "symbol": "TITAN", "period_end": "2026-09-30", "broadcast_dt": "2026-10-15 18:00:00"}
    empty = {"record_id": "78", "symbol": "NONAME", "period_end": "2026-09-30", "broadcast_dt": "2026-10-16 18:00:00"}
    rows = H.rows_for(meta, CURRENT) + H.rows_for(empty, _doc("1", "0.5", []))
    assert H.write(rows, tmp_path) == [tmp_path / "2026.parquet"]
    H.write(H.rows_for(meta, CURRENT), tmp_path)                       # the same filing again replaces, never doubles
    df = pd.read_parquet(tmp_path / "2026.parquet")
    assert (df["record_id"] == "77").sum() == len(H.parse(CURRENT)) and (df["record_id"] == "78").sum() == 1
    assert H.stored_ids(tmp_path) == {"77", "78"}                     # the filing with none is counted as read
    con = duckdb.connect()
    assert H.rebuild(con, tmp_path) == len(H.parse(CURRENT))           # its empty row stays out of the table
    assert con.execute("SELECT count(*) FROM shp_holders WHERE \"table\" = 'promoter'").fetchone()[0] == 2


def test_the_fetch_keeps_the_holders_from_the_same_download(monkeypatch):
    todo = pd.DataFrame([{"record_id": "77", "symbol": "TITAN", "period_end": "2026-09-30",
                          "broadcast_dt": "2026-10-15 18:00:00", "xbrl_url": "https://x/77.xml"}])
    calls = []
    monkeypatch.setattr(detail, "_download", lambda s, url: calls.append(url) or CURRENT)
    named: list = []
    rows, failed = detail.fetch(todo, session=object(), pause=0, holders=named)
    assert failed == 0 and len(rows) == 1 and calls == ["https://x/77.xml"]
    assert {r["name_raw"] for r in named} >= {"Tata Sons Pvt. Ltd.", "Arpit Khandelwal"}
    plain, _ = detail.fetch(todo, session=object(), pause=0)            # without the list: the same rows as before
    assert plain.equals(rows)


def test_a_holders_only_run_keeps_its_rows_and_they_merge_again(tmp_path, monkeypatch):
    from jobs import update_shareholding_detail as job
    docs = pd.DataFrame([{"record_id": f"R{i}", "symbol": "TITAN", "period_end": "2026-09-30",
                          "broadcast_dt": "2026-10-15 18:00:00", "xbrl_url": f"https://x/{i}.xml"} for i in range(3)])
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(detail, "documents", lambda: docs)
    monkeypatch.setattr(detail, "_download", lambda s, url: CURRENT)
    assert job.main(["--holders-only", "--no-archive", "--since", "2026-01-01", "--pause", "0",
                     "--rows-out", str(tmp_path / "kept.parquet")]) == 0
    first = pd.read_parquet(tmp_path / "data/shp_holders/2026.parquet")
    assert set(first["record_id"]) == {"R0", "R1", "R2"} and len(first) == 3 * len(H.parse(CURRENT))
    (tmp_path / "data/shp_holders/2026.parquet").unlink()                 # as after a reset to GitHub's copy
    assert job.main(["--merge-holders", str(tmp_path / "kept.parquet")]) == 0
    again = pd.read_parquet(tmp_path / "data/shp_holders/2026.parquet")
    assert len(again) == len(first)
    assert job.main(["--merge-holders", str(tmp_path / "kept.parquet")]) == 0   # twice: nothing doubles
    assert len(pd.read_parquet(tmp_path / "data/shp_holders/2026.parquet")) == len(first)
