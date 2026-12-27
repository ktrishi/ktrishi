"""Self-check on synthetic data: python -m pytest screener/ (or python screener/test_screener.py)."""
import numpy as np
import pandas as pd
import json, os, tempfile
from screener import analyse, csv_loader, ingest_mcp, levels, parse_screener, quality_fails, run

# Trimmed to the structure of a Screener.in company page (Dec 2026), numbers invented.
SCREENER_HTML = """
<ul id="top-ratios">
<li><span class="name"> Market Cap </span><span class="nowrap value">Rs <span class="number">12,500</span> Cr.</span></li>
<li><span class="name"> Stock P/E </span><span class="nowrap value"><span class="number">32.4</span></span></li>
<li><span class="name"> ROCE </span><span class="nowrap value"><span class="number">24.1</span> %</span></li>
<li><span class="name"> ROE </span><span class="nowrap value"><span class="number">19.5</span> %</span></li>
</ul>
<table class="ranges-table"><tr><th colspan="2">Compounded Sales Growth</th></tr><tr><td>5 Years:</td><td>14%</td></tr><tr><td>3 Years:</td><td>18%</td></tr></table>
<table class="ranges-table"><tr><th colspan="2">Compounded Profit Growth</th></tr><tr><td>3 Years:</td><td>22%</td></tr></table>
<table class="ranges-table"><tr><th colspan="2">Return on Equity</th></tr><tr><td>3 Years:</td><td>20%</td></tr></table>
<table><tr class="stripe"><td class="text"> Equity Capital </td><td class=""> 100 </td><td class=""> 100 </td></tr>
<tr><td class="text"> Reserves </td><td class=""> 1,800 </td><td class=""> 1,900 </td></tr>
<tr><td class="text"><button class="button-plain"> Borrowings&nbsp;<span class="blue-icon">+</span></button></td><td class=""> 500 </td><td class=""> 600 </td></tr></table>
<section id="shareholding"><table><tr><td class="text"><button class="button-plain"> Promoters&nbsp;<span>+</span></button></td>
<td>60.00%</td><td>59.00%</td><td>58.00%</td><td>57.00%</td><td>53.50%</td></tr></table></section>
"""

def frame(close, vol=1e6):
    close = np.asarray(close, float)
    idx = pd.bdate_range("2025-01-01", periods=len(close))
    v = np.full(len(close), vol)
    return pd.DataFrame({"open": close, "high": close * 1.01, "low": close * 0.99, "close": close, "volume": v}, idx)

def test_breakout_detected_with_sane_plan():
    rng = np.random.default_rng(0)
    up = np.linspace(100, 160, 240) + rng.normal(0, 1, 240)
    base = 160 + rng.normal(0, 1.5, 40)  # 2-month base under ~163
    c = np.r_[up, base, 170]
    df = frame(c)
    df.iloc[-1, df.columns.get_loc("volume")] = 3e6   # 3x volume on breakout
    df.iloc[-1, df.columns.get_loc("low")] = 163       # closes near day high
    r = analyse(df, frame(np.linspace(100, 110, len(c))))
    assert r["setup"] == "BREAKOUT", r
    assert r["stop"] < r["entry"] < r["target"]
    assert r["rs_vs_nifty"] > 0 and r["trend_pts"] >= 5

def test_downtrend_is_avoid():
    r = analyse(frame(np.linspace(200, 100, 300)), frame(np.linspace(100, 110, 300)))
    assert r["setup"] == "AVOID" and np.isnan(r["entry"])

def test_levels_cluster_repeated_tops():
    c = np.tile(np.r_[np.linspace(90, 100, 10), np.linspace(100, 90, 10)], 6)
    zones = levels(frame(c))
    assert any(abs(p - 101) < 1.5 and n >= 4 for p, n in zones), zones

def test_run_applies_liquidity_gate():
    c = np.linspace(100, 150, 300)
    data = {"NIFTY": frame(c), "LIQ": frame(c, 1e6), "ILLIQ": frame(c, 1e3)}
    res = run(["LIQ", "ILLIQ", "MISSING"], data.get)
    assert list(res.index) == ["LIQ"]

def test_parse_screener():
    f = parse_screener(SCREENER_HTML)
    assert f == {"mcap_cr": 12500, "pe": 32.4, "roce": 24.1, "roe": 19.5, "sales_g3": 18, "profit_g3": 22,
                 "roe_3y": 20, "de": 0.3, "promoter": 53.5, "promoter_chg_1y": -6.5}, f

def test_quality_gate():
    f = parse_screener(SCREENER_HTML)
    assert quality_fails(f) == ["promoter_cut"]  # 6.5pp promoter selling in a year
    assert quality_fails({"roce": 7, "de": 6, "roe_3y": 15, "sales_g3": 10, "profit_g3": 10}, "Financial Services") == []
    assert quality_fails({"roce": 7, "de": 6}) == ["roce", "de"]  # missing data is not a fail
    assert quality_fails({}) == []
    standalone = SCREENER_HTML.replace("> 600 <", "> 3,000 <")  # standalone borrowings 3000 -> D/E 1.5
    assert parse_screener(SCREENER_HTML, standalone)["de"] == 1.5
    assert quality_fails(parse_screener(SCREENER_HTML, standalone)) == ["de", "promoter_cut"]
    assert parse_screener(SCREENER_HTML, "<html></html>")["de"] == 0.3  # no standalone data -> consolidated
    declassified = SCREENER_HTML.replace("53.50%", "0.00%")
    assert quality_fails(parse_screener(declassified)) == []  # promoter stake -> 0 is declassification, not selling

def test_ingest_mcp_and_bonus_adjustment():
    d = tempfile.mkdtemp()
    hist = {"symbol": "ABC", "data": [{"symbol": "ABC", "date": "2024-10-25", "open": 200, "high": 210, "low": 190, "close": 200, "volume": 10},
                                      {"symbol": "ABC", "date": "2024-10-28", "open": 101, "high": 105, "low": 99, "close": 102, "volume": 20}]}
    bulk = {"quotes": [{"symbol": "ABC", "date": "2024-10-29", "open": 102, "high": 104, "low": 100, "close": 103, "volume": 30}]}
    idx = {"index": "Nifty 50", "data": [{"date": "2024-10-28", "open": 1, "high": 1, "low": 1, "close": 1, "volume": 1}]}
    ca = {"symbol": "ABC", "actions": [{"exDate": "2024-10-28", "actionType": "BONUS", "adjustmentFactor": 0.5}]}
    paths = []
    for i, obj in enumerate((hist, bulk, idx, ca, hist)):  # hist twice: re-ingest must not duplicate
        paths.append(os.path.join(d, f"r{i}.json")); json.dump(obj, open(paths[-1], "w"))
    ingest_mcp(paths, d)
    df = csv_loader(d)("ABC")
    assert list(df["close"]) == [100, 102, 103] and df["volume"].iloc[0] == 20
    assert csv_loader(d)("NIFTY") is not None

def test_run_fundamental_gate_drops_weak_business():
    c = np.linspace(100, 150, 300)
    data = {"NIFTY": frame(c), "GOOD": frame(c), "WEAK": frame(c)}
    fund = pd.DataFrame({"roce": [25, 6], "roe": [20, 5], "asof": "2026-12-18"}, index=["GOOD", "WEAK"])
    res = run(["GOOD", "WEAK"], data.get, fund=fund)
    assert list(res.index) == ["GOOD"]

def test_buyhold_extra_eps_cagr_and_ebit():
    from buyhold import extra
    cells = lambda vals: "".join(f"<td>{v}</td>" for v in vals)
    html = ('<a href="/api/company/42/add/">' '<section id="profit-loss"><table><tr>' + "".join(f"<th>Mar {y}</th>" for y in range(2020, 2026)) + "<th>TTM</th></tr>"
            f'<tr><td class="text">Sales&nbsp;</td>{cells([0,0,0,0,0,1000,1100])}</tr>'
            f'<tr><td class="text">\n  Interest\n</td>{cells([0,0,0,0,0,10,20])}</tr>'
            f'<tr><td class="text">\n  Profit before tax\n</td>{cells([0,0,0,0,0,100,200])}</tr>'
            f'<tr><td class="text">\n  EPS in Rs\n</td>{cells([10,11,12,13,14,16.1,99])}</tr></table></section>')
    e = extra(html)
    assert e["company_id"] == 42
    assert e["eps_cagr5"] == 10.0  # 10 -> 16.1 over five fiscal years; TTM column ignored
    assert e["ebit_margin"] == 20.0  # (200 + 20) / 1100 on the latest column


if __name__ == "__main__":
    for name, f in list(globals().items()):
        if name.startswith("test_"):
            f(); print("ok", name)


def test_consensus_latest_call_per_broker():
    from datetime import date
    import consensus
    md = """| Summary | Date | Stock | Author | LTP | Target | Price at reco | Upside(%) | Type | Report |
|  | 24 Dec 2026 | [X](u) | [Consensus Share Price Target](u) | 100.00 | 130.00 | - | 30 | [buy](u) | pdf |
|  | 10 Sep 2026 | [X](u) | [Broker A](u) | 100.00 | 120.00 | 90 | 20 | Buy | pdf |
|  | 07 Aug 2026 | [X](u) | [Broker A](u)<br>Target | 100.00 | 110.00 | 90 | 10 | Buy | pdf |
|  | 01 Jun 2026 | [X](u) | [Broker B](u) | 100.00 | 95.00 | 90 | -5 | Sell | pdf |
|  | 01 Jan 2025 | [X](u) | [Broker C](u) | 100.00 | 200.00 | 90 | 100 | Buy | pdf |"""
    r = consensus.summarise("X", md, date(2026, 12, 24))
    assert (r["brokers"], r["buy"], r["sell"]) == (2, 1, 1)  # A once (latest), B, C too old
    assert r["avg_target"] == 107.5 and r["price"] == 100.0 and r["street_target"] == 130.0


def test_kite_cli_loader_reads_cli_json(tmp_path):
    """A stand-in `kite` that answers in kite-cli's --json shapes (see its tests/fixtures/cli-output)."""
    import os, stat
    fake = tmp_path / "kite"
    fake.write_text("""#!/usr/bin/env python3
import json, sys
a = sys.argv[1:]
if a[1:3] == ["market", "ltp"]:
    print(json.dumps({i: {"instrument_token": 408065, "last_price": 100} for i in a[3:]}))
else:
    print(json.dumps({"candles": [["2026-12-%02dT00:00:00+0530" % d, 1, 2, 0.5, 1.5, 10] for d in (22, 23, 24)]}))
""")
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    import screener
    load = screener.kite_cli_loader(["INFY"], kite=str(fake))
    df = load("INFY")
    assert list(df.columns) == ["open", "high", "low", "close", "volume"] and len(df) == 3
    assert str(df.index[-1].date()) == "2026-12-24" and df["close"].iloc[-1] == 1.5
    assert load("NOPE") is None and load("NIFTY") is not None


def test_terminal_status_and_frame(tmp_path):
    """Terminal view: live status rules, and one screen drawn from a stand-in `kite market ohlc`."""
    import stat, terminal
    nan = float("nan")
    assert terminal.status("PRE-BREAKOUT", 101, 100, 95, 110) == "TRIGGERED"
    assert terminal.status("PRE-BREAKOUT", 99, 100, 95, 110) == ""
    assert terminal.status("PULLBACK", 94, 100, 95, 110) == "STOP HIT"
    assert terminal.status("BREAKOUT", 111, 100, 95, 110) == "TARGET HIT"
    assert terminal.status("PULLBACK", 100.5, 100, 95, nan) == "AT ENTRY"
    assert terminal.status("WATCH", 100, nan, nan, nan) == ""

    fake = tmp_path / "kite"  # answers like kite-cli's tests/fixtures/cli-output/json-ohlc.stdout
    fake.write_text("""#!/usr/bin/env python3
import json, sys
px = {"NSE:NIFTY 50": (24000, 24240), "NSE:AAA": (101, 100), "NSE:BBB": (90, 100)}
print(json.dumps({i: {"instrument_token": 1, "last_price": px[i][0], "ohlc": {"close": px[i][1]}} for i in sys.argv[4:]}))
""")
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    q = terminal.quotes(["AAA", "BBB"], kite=str(fake))
    assert q == {"NIFTY 50": (24000, 24240), "AAA": (101, 100), "BBB": (90, 100)}
    res = pd.DataFrame([
        dict(symbol="AAA", close=99.0, setup="PRE-BREAKOUT", score=80.0, entry=100.0, stop=95.0, target=110.0, rr=2.0),
        dict(symbol="BBB", close=95.0, setup="WATCH", score=90.0, entry=nan, stop=nan, target=nan, rr=nan),
    ]).set_index("symbol")
    assert [r["sym"] for r in terminal.rows(res, q)] == ["BBB", "AAA"]  # by score
    assert [r["sym"] for r in terminal.rows(res, q, sort="rr")] == ["AAA", "BBB"]  # NaN last
    assert [r["sym"] for r in terminal.rows(res, q, filt="setups")] == ["AAA"]
    out = terminal.frame(res, q, color=False)
    aaa = next(l for l in out.splitlines() if l.startswith("AAA"))
    assert "+1.00%" in aaa and "TRIGGERED" in aaa and "-1.0%" in aaa  # entry is 1% below LTP
    assert "-10.00%" in out and "-0.99%" in out.splitlines()[0]  # BBB change, Nifty change

    import json  # dashboard file: valid JSON (no NaN), live status, scan close when no quotes
    path = str(tmp_path / "dash.json")
    terminal.save_dashboard(res, path, q)
    d = json.loads(open(path).read(), parse_constant=lambda c: (_ for _ in ()).throw(ValueError(c)))
    assert d["kind"] == "screener-scan" and d["prices"] == "live"
    aaa = next(r for r in d["rows"] if r["symbol"] == "AAA")
    assert aaa["status"] == "TRIGGERED" and aaa["price"] == 101 and aaa["rr"] == 2.0
    assert next(r for r in d["rows"] if r["symbol"] == "BBB")["entry"] is None
    terminal.save_dashboard(res, path)
    d = json.load(open(path))
    assert d["prices"] == "scan close" and next(r for r in d["rows"] if r["symbol"] == "AAA")["status"] == ""
