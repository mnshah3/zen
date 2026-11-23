"""BSE's bhavcopy and list of scrips (zen.data.bse_prices), on a synthetic file in BSE's layout: BSE's
terms prohibit redistributing its data, so no real rows are kept in this public repository."""

import pandas as pd

from zen.data import bse_prices as bp

HEAD = ("TradDt,BizDt,Sgmt,Src,FinInstrmTp,FinInstrmId,ISIN,TckrSymb,SctySrs,XpryDt,FininstrmActlXpryDt,StrkPric,OptnTp,"
        "FinInstrmNm,OpnPric,HghPric,LwPric,ClsPric,LastPric,PrvsClsgPric,UndrlygPric,SttlmPric,OpnIntrst,ChngInOpnIntrst,"
        "TtlTradgVol,TtlTrfVal,TtlNbOfTxsExctd,SsnId,NewBrdLotQty,Rmks,Rsvd1,Rsvd2,Rsvd3,Rsvd4")


def _line(code, isin, sym, grp, name, o, h, l, c, prev, vol, val, n, lot):
    return f"2026-11-20,2026-11-20,CM,BSE,STK,{code},{isin},{sym},{grp},,,,,{name},{o},{h},{l},{c},{c},{prev},,{c},,,{vol},{val},{n},F1,{lot},,,,,"


TEXT = "\n".join([HEAD,
                  _line(900001, "INE000A01011", "MAINCO", "B", "MAIN CO LTD", 10, 12, 9.5, 11, 10.5, 1000, 11000.0, 12, 1),
                  _line(900002, "INE000B01012", "SMECO", "M", "SME CO LTD", 50, 52, 49, 51, 50, 6000, 306000.0, 3, 2000),
                  _line(900003, "INE000C01013", "NOTRADE", "X", "NO TRADE LTD", 0, 0, 0, 0, 7, 0, 0.0, 0, 1)]) + "\n"


def test_bhavcopy_parse():
    df = bp.parse_bhavcopy(TEXT)
    assert df["symbol"].tolist() == ["MAINCO", "SMECO"]                 # a zero close is no session
    s = df.set_index("symbol")
    assert s.loc["SMECO", "group"] == "M" and s.loc["SMECO", "lot"] == 2000
    assert s.loc["MAINCO", "close"] == 11 and s.loc["MAINCO", "prev_close"] == 10.5 and s.loc["MAINCO", "turnover"] == 11000
    assert s.loc["SMECO", "scrip_cd"] == 900002 and df["date"].iloc[0] == pd.Timestamp("2026-11-20")


def test_boards():
    assert bp.board("A") == "main" and bp.board("XT") == "main" and bp.board("ZP") == "main"
    assert all(bp.board(g) == "sme" for g in ("M", "MT", "MS", "TS", "IP"))
    assert bp.board("R") is None and bp.board("F") is None
    assert bp.board("A", "IN9123A01014") is None                       # a partly paid line, not a company


def test_scrips_and_not_on_nse():
    rows = [{"SCRIP_CD": "900001", "scrip_id": "MAINCO", "Issuer_Name": "Main Co Limited", "GROUP": "B", "ISIN_NUMBER": "INE000A01011",
             "FACE_VALUE": "10.00", "Mktcap": "1,234.50", "Status": "Active"},
            {"SCRIP_CD": "900002", "scrip_id": "SMECO", "Issuer_Name": "SME Co Limited", "GROUP": "M", "ISIN_NUMBER": "INE000B01012",
             "FACE_VALUE": "10.00", "Mktcap": "45.10", "Status": "Active"},
            {"SCRIP_CD": "900009", "scrip_id": "MAINCO-RE", "Issuer_Name": "Main Co Limited", "GROUP": "R", "ISIN_NUMBER": "INE000A20011",
             "FACE_VALUE": "", "Mktcap": "", "Status": "Active"}]
    s = bp.parse_scrips(rows)
    assert s.set_index("symbol").loc["MAINCO", "mcap_cr"] == 1234.5
    left = bp.not_on_nse(s, {"INE000A01011"})
    assert left["symbol"].tolist() == ["SMECO"] and left["board"].tolist() == ["sme"]


def test_proxy_route(monkeypatch):
    monkeypatch.delenv("BSE_PROXY", raising=False)
    url, h = bp.routed(bp.SCRIPS)
    assert url == bp.SCRIPS and "X-Proxy-Key" not in h
    monkeypatch.setenv("BSE_PROXY", "https://bse-proxy.example.workers.dev/")
    monkeypatch.setenv("BSE_PROXY_KEY", "k")
    url, h = bp.routed(bp.BHAV.format(d=pd.Timestamp("2026-11-20")))
    assert url == "https://bse-proxy.example.workers.dev/download/BhavCopy/Equity/BhavCopy_BSE_CM_0_0_0_20261120_F_0000.CSV"
    assert h["X-Proxy-Key"] == "k" and h["Referer"] == "https://www.bseindia.com/"
    url, _ = bp.routed(bp.SCRIPS)
    assert url.startswith("https://bse-proxy.example.workers.dev/BseIndiaAPI/api/ListofScripData/w?")
