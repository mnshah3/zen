"""Every country's economy (zen.data.world) and economic headlines by country (zen.data.world_news), on small files."""
import io
import json
import zipfile
from datetime import date, datetime, timedelta, timezone

import pandas as pd
import pytest

from zen.data import world as w
from zen.data import world_news as wn


def zipped(files: dict) -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for n, t in files.items():
            z.writestr(n, t)
    return b.getvalue()


def test_weo_keeps_countries_and_the_world_and_not_the_groups():
    text = ("COUNTRY,INDICATOR,TIME_PERIOD,OBS_VALUE\nIND,NGDP_RPCH,2026,6.4\nG001,NGDP_RPCH,2026,3.1\nG119,NGDP_RPCH,2026,1.5\n"
            "KOS,NGDP_RPCH,2026,3.9\nIND,POILBRE,2026,70\nIND,PCPIPCH,2026,\n")
    d = w.weo_points(text)
    assert d.to_dict("records") == [{"country": "IND", "indicator": "NGDP_RPCH", "year": 2026, "value": 6.4},
                                    {"country": "WLD", "indicator": "NGDP_RPCH", "year": 2026, "value": 3.1},
                                    {"country": "XKX", "indicator": "NGDP_RPCH", "year": 2026, "value": 3.9}]


def test_a_month_that_has_not_happened_is_dropped():
    text = "COUNTRY,TIME_PERIOD,OBS_VALUE\nZWE,2026-M12,26.1\nZWE,2027-M03,26.4\nG163,2026-M11,0.89\nG110,2026-M11,0.9\nIND,2026-M11,93.8\nIND,2026-M10,0\n"
    d = w.monthly_points("fx", text, date(2026, 12, 29))
    assert list(zip(d["country"], d["period"])) == [("EMU", "2026-11"), ("IND", "2026-11"), ("ZWE", "2026-12")]


def test_trade_joins_the_two_directions_by_partner_and_month():
    ex = "COUNTERPART_COUNTRY,COUNTRY,TIME_PERIOD,OBS_VALUE\nUSA,IND,2026-M08,8.3\nG001,IND,2026-M08,40\nTX799,IND,2026-M08,1\n"
    im = "COUNTERPART_COUNTRY,COUNTRY,TIME_PERIOD,OBS_VALUE\nUSA,IND,2026-M08,4.0\nWBG,IND,2026-M08,0.1\n"
    d = w.trade_points(ex, im, date(2026, 12, 29)).set_index("partner")
    assert list(d.index) == ["PSE", "USA", "WLD"] and d.at["WLD", "exports"] == 40      # every partner together: shares are of this
    assert d.at["USA", "exports"] == 8.3 and d.at["USA", "imports"] == 4.0 and pd.isna(d.at["PSE", "exports"])


def test_policy_keeps_the_days_a_rate_changed_and_the_last_day_held():
    head = "STRUCTURE,FREQ:Frequency,REF_AREA:Reference area,TIME_PERIOD:Time period or range,OBS_VALUE:Observation Value\n"
    rows = [("D: Daily", "IN: India", f"2026-01-0{i}", v) for i, v in ((1, 5.5), (2, 5.5), (3, 5.25), (4, 5.25))] + [("M: Monthly", "IN: India", "2026-01", 5.5),
            ("D: Daily", "AR: Argentina", "2025-07-10", 29.0)]
    d, last = w.policy_points(zipped({"x.csv": head + "".join("dataflow," + ",".join(map(str, r)) + "\n" for r in rows)}))
    assert d.to_dict("records") == [{"country": "AR", "date": "2025-07-10", "rate": 29.0}, {"country": "IN", "date": "2026-01-01", "rate": 5.5},
                                    {"country": "IN", "date": "2026-01-03", "rate": 5.25}]
    assert last == {"IN": "2026-01-04", "AR": "2025-07-10"}


def test_baci_adds_headings_and_the_partners_imports_from_everyone(tmp_path):
    p = tmp_path / "b.zip"
    p.write_bytes(zipped({"BACI_HS22_Y2024_V1.csv": "t,i,j,k,v,q\n2024,699,842,300490,900,1\n2024,699,842,300420,100,1\n2024,276,842,300490,3000,1\n2024,490,699,854231,500,1\n2024,699,842,010121,50,1\n",
                          "country_codes_V1.csv": "country_code,country_name,country_iso2,country_iso3\n699,India,IN,IND\n842,USA,US,USA\n276,Germany,DE,DEU\n490,Other Asia,,S19\n"}))
    d = w.baci_points(p)
    assert d[d["flow"] == "exports"].drop(columns="flow").to_dict("records") == [{"year": 2024, "partner": "USA", "hs4": "3004", "value": 1000.0, "world": 4000.0}]
    assert d[d["flow"] == "imports"][["partner", "hs4", "value"]].to_dict("records") == [{"partner": "TWN", "hs4": "8542", "value": 500.0}]


def test_a_store_is_written_only_when_it_changed_and_a_short_read_is_refused(tmp_path):
    d = pd.DataFrame({"country": ["IND"] * 10, "period": [f"2026-{i:02d}" for i in range(1, 11)], "value": [float(i) for i in range(10)]})
    assert w.save("cpi", d, tmp_path) is True and w.save("cpi", d, tmp_path) is False
    assert w.save("cpi", d.assign(value=1.0), tmp_path) is True
    with pytest.raises(ValueError, match="refused"):
        w.save("cpi", d.head(5), tmp_path)
    with pytest.raises(ValueError, match="repeated"):
        w.tidy("cpi", pd.concat([d, d]))


@pytest.mark.parametrize("title,where,what", [
    ("Brazil GDP Fell 0.4%, Recession Risk Rising | Rio Times", ["BRA"], "growth"),
    ("Zimbabwe's trade deficit surges to US$554 million this year", ["ZWE"], "trade"),
    ("Traders price January Fed rate rise, with another by March", ["USA"], "rates"),
    ("China's rare-earth exports to Japan drop 45% nearly 1 year after new curbs", ["CHN", "JPN"], "trade"),
    ("Bangkok Post - Trump tensions, economy loom large as Brazil's Lula begins fourth term", ["BRA"], "growth"),
    ("South Korean Won Strengthens as Dollar Closes at 1,330.3 Won", ["KOR"], "currency"),
    ("Pakistan's rupee slips against the dollar for a third day running", ["PAK"], "currency"),
    ("ECB holds rates as euro zone inflation nears its target again", ["EMU"], "rates")])
def test_a_headline_goes_to_the_countries_it_names(title, where, what):
    t, c, k = wn.keep(title, "example.com")
    assert (c, k) == (where, what)
    assert "Rio Times" not in t and not t.startswith("Bangkok Post")


@pytest.mark.parametrize("title,domain", [
    ("Pakistan sets industrial electricity tariff at Rs25.20 per unit from January", "samaa.tv"),        # not a trade tariff
    ("Uproar in RS as CPI(M)'s Brittas raises issue of US attack on Cuba", "dailyexcelsior.com"),        # a party, not a price index
    ("China remains an anchor of stability for global economic growth", "en.people.cn"),                 # a government's own outlet
    ("President condemns violations of state sovereignty following US attack on Cuba", "cyprus-mail.com"),
    ("PSL CEO hits back at ECB over criticism of big-money player signings", "geo.tv"),                  # the cricket board
    ("New Ireland prioritises a stronger economy in its next plan", "thenational.com.pg"),               # a province of Papua New Guinea
    ("Best mortgage rates in the United States today as Fed holds", "example.com"),
    ("New Mexico economy grows faster than any state in the region", "example.com"),
    ("Is the US economy heading for a recession in the new year?", "example.com")])
def test_what_is_left_out(title, domain):
    assert wn.keep(title, domain) is None


def test_stories_are_kept_once_for_two_weeks_and_twelve_to_a_country():
    now = datetime(2026, 12, 29, 12, tzinfo=timezone.utc)
    at = lambda h: (now - timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M:%SZ")      # noqa: E731
    row = lambda h, t, c=("BRA",): {"dt": at(h), "c": list(c), "k": "growth", "t": t, "src": "x", "u": "https://x"}      # noqa: E731
    out = wn.merge([row(5, "Brazil GDP falls 0.4% in the third quarter")], [row(1, "Brazil GDP falls 0.4% in the third quarter!"), row(15 * 24, "Brazil inflation eases")], now)
    assert [r["dt"] for r in out] == [at(5)]
    many = wn.merge([], [row(i, f"Brazil story number {i} about growth and prices") for i in range(30)], now)
    assert len(many) == wn.PER_COUNTRY and many[0]["dt"] == at(0)


def test_the_quarter_hours_since_the_last_file():
    t = wn.stamp("20261229120000")
    assert [f"{x:%H%M}" for x in wn.slots(t - timedelta(minutes=45), t, 50)] == ["1130", "1145", "1200"]
    assert len(wn.slots(None, t, 8)) == 8


def test_the_job_publishes_columns_and_rows(tmp_path, monkeypatch):
    from jobs import world_news as job
    line = "\t".join(["x", "20261229120000", "1", "riotimesonline.com", "https://riotimesonline.com/a"] + [""] * 21 + ["<PAGE_TITLE>Brazil Inflation Gauge Tops 5% After GDP Dip</PAGE_TITLE>"])

    class R:
        status_code, content = 200, zipped({"a.csv": line})
        text = "1 2 http://data.gdeltproject.org/gdeltv2/20261229120000.gkg.csv.zip\n"

    monkeypatch.setattr(job.requests, "Session", lambda: type("S", (), {"get": lambda *a, **k: R()})())
    assert job.main(["--out", str(tmp_path / "o.json"), "--hours", "0.5"]) == 0
    j = json.loads((tmp_path / "o.json").read_text(encoding="utf-8"))
    assert j["cols"] == ["dt", "c", "k", "t", "src", "u"] and j["upto"] == "20261229120000"
    assert j["rows"] == [["2026-12-29T12:00:00Z", ["BRA"], "prices", "Brazil Inflation Gauge Tops 5% After GDP Dip", "riotimesonline.com", "https://riotimesonline.com/a"]]


def test_a_share_is_kept_every_year_with_what_the_partner_bought_from_everyone(tmp_path):
    p = tmp_path / "b.zip"
    head = "t,i,j,k,v,q\n"
    y1 = head + "2012,699,842,300490,400,1\n2012,156,842,300410,600,1\n2012,156,699,300410,50,1\n2012,699,276,300490,3,1\n2012,276,842,300490,4,1\n"
    y2 = head + "2013,699,842,300490,1500,1\n2013,156,842,300490,1500,1\n2013,276,842,300490,10,1\n"
    y3 = head + "2014,156,842,300490,2000,1\n"
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("country_codes_V202601.csv", "country_code,country_name,country_iso2,country_iso3\n699,India,IN,IND\n842,USA,US,USA\n156,China,CN,CHN\n276,Germany,DE,DEU\n")
        for y, t in ((2012, y1), (2013, y2), (2014, y3)):
            z.writestr(f"BACI_HS12_Y{y}_V202601.csv", t)
    d, r = w.share_points(p, chunk=2)
    assert d.values.tolist() == [[2012, "USA", "3004", 400.0, 1004.0], [2013, "USA", "3004", 1500.0, 3010.0], [2014, "USA", "3004", 0.0, 2000.0]]      # Germany never bought enough
    got = {(a, c): v for a, _, c, v in r.values.tolist()}
    assert got[(2012, "WLD")] == 1007 and got[(2012, "CHN")] == 600 and got[(2012, "IND")] == 403      # what India itself buys is in none of them
    assert (2012, "DEU") not in got and (2013, "DEU") not in got and (2014, "IND") not in got


def test_the_workflow_reads_every_source_when_none_is_named():
    from pathlib import Path
    y = (Path(__file__).resolve().parents[1] / ".github" / "workflows" / "world_data.yml").read_text(encoding="utf-8")
    assert '--only "$ONLY"' in y and "ONLY: ${{ inputs.only }}" in y
