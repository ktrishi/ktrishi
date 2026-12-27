"""Stock selection + entry-point screener for NSE equities.

Data:  daily OHLCV from Kite Connect (historical API add-on needed), or CSVs (seeded from the NSE MCP via --ingest).
       Universe (Nifty 500 list) and delivery % from NSE public archives. Fundamentals from Screener.in pages.
Usage: python screener.py --source kite --top 25
       python screener.py --ingest mcp_dump/*.json --csv-dir data/   (saved nse-bhavcopy MCP responses -> CSVs)
       python screener.py --source kite-cli --symbols portfolios --no-fundamentals   (kite-cli session, no API key)
       python screener.py --source kite-cli --symbols portfolios --no-fundamentals --terminal   (live Kite-style view)
       python screener.py --source csv --csv-dir data/   (files: SYMBOL.csv with date,open,high,low,close,volume; NIFTY.csv as benchmark)
Env:   KITE_API_KEY, KITE_ACCESS_TOKEN (never commit them).
Not investment advice: a ranked shortlist with levels, for a human to review.
"""
import argparse, datetime as dt, io, json, os, re, sys, time, urllib.request
import numpy as np
import pandas as pd

NSE_HEADERS = {"User-Agent": "Mozilla/5.0", "Accept": "*/*"}
UNIVERSE_URL = "https://nsearchives.nseindia.com/content/indices/ind_nifty500list.csv"
BHAV_URL = "https://nsearchives.nseindia.com/products/content/sec_bhavdata_full_{d}.csv"
MIN_TURNOVER_CR = 10  # median daily traded value; below this, slippage eats the edge
SCREENER_URL = "https://www.screener.in/company/{s}/consolidated/"
STANDALONE_URL = "https://www.screener.in/company/{s}/"  # D/E from here: consolidated adds captive NBFC books (L&T, M&M)
QUALITY_MIN = {"roce": 12, "roe_3y": 12, "sales_g3": 8, "profit_g3": 8}  # % floors
MAX_DE, MAX_PROMOTER_CUT = 1.0, 5.0  # debt/equity cap; promoter stake fall over 4 quarters, pp
FIN_INDUSTRY = "Financial Services"  # ROCE and D/E are meaningless for lenders


# ---------- data ----------
def nse_csv(url):
    req = urllib.request.Request(url, headers=NSE_HEADERS)
    with urllib.request.urlopen(req, timeout=20) as r:
        return pd.read_csv(io.BytesIO(r.read()))


def load_universe(path=None):
    df = pd.read_csv(path) if path else nse_csv(UNIVERSE_URL)
    df.columns = [c.strip() for c in df.columns]
    return df[["Symbol", "Industry"]].rename(columns={"Symbol": "symbol", "Industry": "industry"})


def load_delivery(days_back=7):
    """Latest available delivery % per symbol from NSE full bhavcopy (walks back over holidays)."""
    for i in range(days_back):
        d = dt.date.today() - dt.timedelta(days=i)
        try:
            df = nse_csv(BHAV_URL.format(d=d.strftime("%d%m%Y")))
        except Exception:
            continue
        df.columns = [c.strip() for c in df.columns]
        df = df[df["SERIES"].str.strip() == "EQ"]
        return pd.to_numeric(df.set_index(df["SYMBOL"].str.strip())["DELIV_PER"], errors="coerce")
    return pd.Series(dtype=float)


def kite_loader():
    from kiteconnect import KiteConnect
    kite = KiteConnect(api_key=os.environ["KITE_API_KEY"])
    kite.set_access_token(os.environ["KITE_ACCESS_TOKEN"])
    tokens = {i["tradingsymbol"]: i["instrument_token"] for i in kite.instruments("NSE")}
    tokens["NIFTY"] = tokens.get("NIFTY 50", 256265)
    frm, to = dt.date.today() - dt.timedelta(days=420), dt.date.today()

    def load(sym):
        if sym not in tokens:
            return None
        time.sleep(0.35)  # Kite historical limit is 3 req/s
        rows = kite.historical_data(tokens[sym], frm, to, "day")
        return pd.DataFrame(rows).set_index("date") if rows else None
    return load


def kite_cli(*args, kite="kite"):
    """One read-only kite-cli call, JSON out. Exits with the CLI's error (usually an expired session)."""
    import subprocess
    r = subprocess.run([kite, "--json", *args], capture_output=True, text=True, timeout=60)
    if r.returncode:
        sys.exit(f"kite {' '.join(args[:2])} failed: {r.stderr.strip() or r.stdout.strip()}\nRun `kite auth login` (or `kite doctor`) first.")
    return json.loads(r.stdout)


def kite_cli_loader(symbols, kite="kite"):
    """Daily candles through Zerodha's kite-cli (read-only), signed in with `kite auth login`; no API key needed."""
    call = lambda *args: kite_cli(*args, kite=kite)
    quotes = call("market", "ltp", *[f"NSE:{s}" for s in symbols])
    tokens = {k.split(":", 1)[1]: v["instrument_token"] for k, v in quotes.items()}
    tokens["NIFTY"] = 256265  # NIFTY 50 index
    frm, to = dt.date.today() - dt.timedelta(days=420), dt.date.today()

    def load(sym):
        if sym not in tokens:
            return None
        time.sleep(0.35)  # Kite historical limit is 3 req/s
        rows = call("historical", "candles", "--instrument-token", str(tokens[sym]), "--interval", "day",
                    "--from", f"{frm} 00:00:00", "--to", f"{to} 23:59:59")["candles"]
        if not rows:
            return None
        df = pd.DataFrame([r[:6] for r in rows], columns=["date", "open", "high", "low", "close", "volume"])
        df["date"] = pd.to_datetime(df["date"].str[:10])
        return df.set_index("date")
    return load


def csv_loader(folder):
    def load(sym):
        p = os.path.join(folder, f"{sym}.csv")
        if not os.path.exists(p):
            return None
        df = pd.read_csv(p, parse_dates=["date"]).set_index("date")
        ca = os.path.join(folder, f"{sym}.ca.json")
        return adjust(df, json.load(open(ca))["actions"]) if os.path.exists(ca) else df
    return load


def adjust(df, actions):
    """Back-adjust unadjusted bhavcopy prices for splits/bonuses (NSE MCP get_corporate_actions format)."""
    df = df.copy()
    for a in actions:
        f = a.get("adjustmentFactor")
        if a.get("actionType") in ("SPLIT", "BONUS") and f:
            before = df.index < pd.Timestamp(a["exDate"])
            df.loc[before, ["open", "high", "low", "close"]] *= f
            df.loc[before, "volume"] /= f
    return df


def ingest_mcp(files, folder):
    """Merge saved nse-bhavcopy MCP responses (get_stock_history, get_bulk_quote, get_index_history,
    get_corporate_actions) into folder/SYMBOL.csv. Nifty 50 index history is stored as NIFTY."""
    os.makedirs(folder, exist_ok=True)
    rows = []
    for f in files:
        d = json.load(open(f))
        if "actions" in d:
            json.dump(d, open(os.path.join(folder, f"{d['symbol']}.ca.json"), "w"))
            continue
        for r in d.get("data") or d.get("quotes") or []:
            sym = "NIFTY" if d.get("index", "").upper() == "NIFTY 50" else r.get("symbol")
            if sym and r.get("close"):
                rows.append({"symbol": sym, **{k: r.get(k, 0) for k in ("date", "open", "high", "low", "close", "volume")}})
    for sym, g in pd.DataFrame(rows).groupby("symbol"):
        p = os.path.join(folder, f"{sym}.csv")
        g = g.drop(columns="symbol")
        if os.path.exists(p):
            g = pd.concat([pd.read_csv(p), g])
        g.drop_duplicates("date", keep="last").sort_values("date").to_csv(p, index=False)
    return len(rows)


# ---------- fundamentals ----------
def _num(x):
    try:
        return float(x.replace(",", "").replace("%", "").strip())
    except (ValueError, AttributeError):
        return np.nan


def _row(html, label):
    """Numeric cells of the first table row whose label cell starts with `label`."""
    m = re.search(r'<td class="text">\s*(?:<button[^>]*>\s*)?' + re.escape(label) + r'(?=&nbsp;|\s*<).*?</td>(.*?)</tr>', html, re.S)
    return [_num(v) for v in re.findall(r"<td[^>]*>\s*([^<]*?)\s*</td>", m.group(1))] if m else []


def parse_screener(html, standalone_html=None):
    """Consolidated figures; D/E from the standalone balance sheet when given, else consolidated."""
    f = {}
    top = html[html.find('id="top-ratios"'):]
    top = top[:top.find("</ul>")]
    names = {"Market Cap": "mcap_cr", "Stock P/E": "pe", "ROCE": "roce", "ROE": "roe"}
    for li in top.split("<li")[1:]:
        m = re.search(r'<span class="name">\s*(.*?)\s*</span>.*?<span class="number">([^<]*)</span>', li, re.S)
        if m and m.group(1) in names:
            f[names[m.group(1)]] = _num(m.group(2))
    for title, key in (("Compounded Sales Growth", "sales_g3"), ("Compounded Profit Growth", "profit_g3"), ("Return on Equity", "roe_3y")):
        m = re.search(re.escape(title) + r"</th>.*?3 Years:</td>\s*<td>([^<]*)</td>", html, re.S)
        f[key] = _num(m.group(1)) if m else np.nan
    debt, eq, res = _row(html, "Borrowings"), _row(html, "Equity Capital"), _row(html, "Reserves")
    f["de"] = round(debt[-1] / (eq[-1] + res[-1]), 2) if debt and eq and res and eq[-1] + res[-1] > 0 else np.nan
    if standalone_html:
        sde = parse_screener(standalone_html)["de"]
        f["de"] = sde if sde == sde else f["de"]  # NaN-safe fallback
    prom = _row(html[html.find('id="shareholding"'):], "Promoters")
    has = bool(prom) and prom[-1] > 0  # 0% = promoter declassified (e.g. HDFC Bank), not a sell-off
    f["promoter"] = prom[-1] if has else np.nan
    f["promoter_chg_1y"] = round(prom[-1] - prom[-5], 2) if has and len(prom) >= 5 else np.nan
    return f


def load_fundamentals(symbols, cache="fundamentals.csv", max_age_days=7):
    """Screener.in fundamentals per symbol, cached; they change quarterly so a weekly refresh is plenty."""
    old = pd.read_csv(cache, index_col="symbol") if os.path.exists(cache) else pd.DataFrame()
    fresh = old[pd.to_datetime(old["asof"]) > pd.Timestamp.now() - pd.Timedelta(days=max_age_days)] if len(old) else old
    rows = []
    for s in [s for s in symbols if s not in fresh.index]:
        try:
            get = lambda u: urllib.request.urlopen(urllib.request.Request(u.format(s=s), headers=NSE_HEADERS), timeout=20).read().decode("utf-8", "ignore")
            rows.append({"symbol": s, **parse_screener(get(SCREENER_URL), get(STANDALONE_URL))})
        except Exception as e:
            print(f"fundamentals {s}: {e}", file=sys.stderr)
        time.sleep(1)  # be polite; Screener rate-limits bursts
    new = pd.DataFrame(rows).set_index("symbol") if rows else pd.DataFrame()
    if len(new):
        new["asof"] = dt.date.today().isoformat()
    out = pd.concat([old.drop(new.index, errors="ignore"), new])
    if len(out):
        out.to_csv(cache, index_label="symbol")
    return out


def quality_fails(f, industry=""):
    """List of failed quality checks. Missing data is not a fail (shown as NaN, judge by hand)."""
    fin = industry == FIN_INDUSTRY
    fails = [k for k, lo in QUALITY_MIN.items() if not (fin and k == "roce") and f.get(k, np.nan) < lo]
    if not fin and f.get("de", np.nan) > MAX_DE:
        fails.append("de")
    if f.get("promoter_chg_1y", np.nan) < -MAX_PROMOTER_CUT:
        fails.append("promoter_cut")
    return fails


# ---------- indicators ----------
def indicators(df):
    df = df.copy()
    c, h, l = df["close"], df["high"], df["low"]
    for n in (20, 50, 200):
        df[f"sma{n}"] = c.rolling(n).mean()
    df["ema20"] = c.ewm(span=20, adjust=False).mean()
    d = c.diff()
    rs = d.clip(lower=0).ewm(alpha=1 / 14, adjust=False).mean() / (-d.clip(upper=0)).ewm(alpha=1 / 14, adjust=False).mean()
    df["rsi"] = 100 - 100 / (1 + rs)
    tr = pd.concat([h - l, (h - c.shift()).abs(), (l - c.shift()).abs()], axis=1).max(axis=1)
    df["atr"] = tr.ewm(alpha=1 / 14, adjust=False).mean()
    df["atr10"], df["atr50"] = tr.rolling(10).mean(), tr.rolling(50).mean()
    df["vol50"] = df["volume"].rolling(50).mean()
    df["hi252"], df["lo252"] = h.rolling(252, min_periods=200).max(), l.rolling(252, min_periods=200).min()
    return df


def levels(df, lookback=250, k=5, tol=0.015):
    """Support/resistance = clusters of swing highs/lows (k-bar fractals) within tol of each other."""
    d = df.tail(lookback)
    h, l = d["high"].values, d["low"].values
    piv = [h[i] for i in range(k, len(d) - k) if h[i] == h[i - k:i + k + 1].max()]
    piv += [l[i] for i in range(k, len(d) - k) if l[i] == l[i - k:i + k + 1].min()]
    zones = []
    for p in sorted(piv):
        if zones and p <= zones[-1][-1] * (1 + tol):
            zones[-1].append(p)
        else:
            zones.append([p])
    return [(float(np.mean(z)), len(z)) for z in zones]  # (price, touches)


# ---------- analysis ----------
def analyse(df, bench):
    df = indicators(df)
    if len(df) < 210 or df["close"].iloc[-1] <= 0:
        return None
    x = df.iloc[-1]
    c, atr = x["close"], x["atr"]
    lv = levels(df.iloc[:-1])  # exclude today so a breakout bar doesn't define its own level
    res = sorted(p for p, _ in lv if p > c)
    sup = sorted((p for p, _ in lv if p < c), reverse=True)
    prior_hi = df["high"].iloc[-61:-1].max()

    trend = {
        "above_200": c > x["sma200"],
        "50_over_200": x["sma50"] > x["sma200"],
        "200_rising": x["sma200"] > df["sma200"].iloc[-22],
        "above_50": c > x["sma50"],
        "near_52wh": c >= 0.85 * x["hi252"],
        "off_52wl": c >= 1.3 * x["lo252"],
    }
    ret = lambda s, n: s.iloc[-1] / s.iloc[-n - 1] - 1
    b = bench["close"].reindex(df.index).ffill()
    rs = sum(w * (ret(df["close"], n) - ret(b, n)) for w, n in ((0.4, 63), (0.2, 126), (0.2, 189), (0.2, 250)))
    vol_x = x["volume"] / x["vol50"]
    turnover_cr = (df["close"] * df["volume"]).tail(50).median() / 1e7
    rng = x["high"] - x["low"]
    close_pos = (c - x["low"]) / rng if rng else 0.5
    squeeze = x["atr10"] / x["atr50"]

    # setup + entry plan
    if c > prior_hi and vol_x >= 1.5 and close_pos >= 0.6:
        setup, entry, stop = "BREAKOUT", c, max(prior_hi - atr, c - 2.5 * atr)
    elif sum(trend.values()) >= 5 and 0 < (prior_hi - c) / c <= 0.03 and squeeze < 0.85:
        setup, entry, stop = "PRE-BREAKOUT", prior_hi + 0.25 * atr, df["low"].tail(10).min()
    elif trend["above_200"] and trend["50_over_200"] and min(abs(c - x["ema20"]), abs(c - x["sma50"])) <= atr:
        floor = max(sup + ([x["sma50"]] if c > x["sma50"] else []), default=c - 2 * atr)
        setup, entry, stop = "PULLBACK", c, min(floor, c - atr) - 0.5 * atr
    elif not trend["above_200"]:
        setup, entry, stop = "AVOID", np.nan, np.nan
    else:
        setup, entry, stop = "WATCH", np.nan, np.nan

    target = next((r for r in res if not np.isnan(entry) and r > entry + atr), None)
    if target is None and not np.isnan(entry):
        target = entry + 3 * (entry - stop)  # no overhead supply (at highs): project 3R
    rr = (target - entry) / (entry - stop) if not np.isnan(entry) and entry > stop else np.nan

    score = (sum(trend.values()) / 6 * 40 + np.clip(rs * 100, -20, 30)
             + min(vol_x, 3) * 5 + (10 if squeeze < 0.8 else 0)
             + {"BREAKOUT": 15, "PRE-BREAKOUT": 12, "PULLBACK": 10}.get(setup, 0))
    return {
        "close": round(c, 2), "setup": setup, "score": round(score, 1),
        "entry": round(entry, 2), "stop": round(stop, 2), "target": round(target, 2) if target else np.nan,
        "risk_pct": round((entry - stop) / entry * 100, 1) if not np.isnan(entry) else np.nan,
        "rr": round(rr, 2), "rs_vs_nifty": round(rs * 100, 1), "trend_pts": sum(trend.values()),
        "rsi": round(x["rsi"], 1), "vol_x": round(vol_x, 2), "squeeze": round(squeeze, 2),
        "sma50": round(x["sma50"], 2), "sma200": round(x["sma200"], 2),
        "support": round(sup[0], 2) if sup else np.nan, "resistance": round(res[0], 2) if res else np.nan,
        "pct_from_52wh": round((c / x["hi252"] - 1) * 100, 1), "turnover_cr": round(turnover_cr, 1),
    }


def run(symbols, load, delivery=None, fund=None, industry=None):
    bench = load("NIFTY")
    if bench is None:
        sys.exit("No benchmark data (NIFTY).")
    out = []
    for s in symbols:
        try:
            df = load(s)
            r = analyse(df, bench) if df is not None else None
        except Exception as e:  # one bad symbol must not kill the scan
            print(f"skip {s}: {e}", file=sys.stderr)
            continue
        if r and r["turnover_cr"] >= MIN_TURNOVER_CR:
            r["symbol"] = s
            out.append(r)
    res = pd.DataFrame(out)
    if res.empty:
        return res
    if delivery is not None and not delivery.empty:
        res["deliv_pct"] = res["symbol"].map(delivery)
        res["score"] += (res["deliv_pct"].fillna(40).clip(30, 70) - 40) / 3  # institutional-accumulation tilt
    if fund is not None and len(fund):
        res = res.join(fund.drop(columns="asof", errors="ignore"), on="symbol")
        res["fund_fails"] = [",".join(quality_fails(r, (industry or {}).get(r["symbol"], ""))) for r in res.to_dict("records")]
        for sym, why in res.loc[res["fund_fails"] != "", ["symbol", "fund_fails"]].values:
            print(f"fundamentals gate dropped {sym}: {why}", file=sys.stderr)
        res = res[res["fund_fails"] == ""]  # hard gate: technicals only on quality businesses
        res["score"] += np.clip(res["roce"].fillna(res["roe"]).fillna(12) - 12, 0, 20) / 2  # up to +10 for high returns on capital
    res["rs_rank"] = res["rs_vs_nifty"].rank(pct=True).mul(100).round()
    return res.sort_values("score", ascending=False).set_index("symbol")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", choices=["kite", "kite-cli", "csv"], default="kite")
    ap.add_argument("--csv-dir", default="data")
    ap.add_argument("--universe", help="CSV with Symbol,Industry (default: NSE Nifty 500 list)")
    ap.add_argument("--symbols", help="comma list, overrides universe; 'portfolios' = both model portfolios (portfolios.json)")
    ap.add_argument("--top", type=int, default=25)
    ap.add_argument("--no-delivery", action="store_true")
    ap.add_argument("--out", default="screen_{d}.csv")
    ap.add_argument("--no-fundamentals", action="store_true")
    ap.add_argument("--terminal", type=int, nargs="?", const=15, metavar="SECONDS",
                    help="live terminal view (needs --source kite-cli): refresh prices every SECONDS (default 15)")
    ap.add_argument("--dashboard", nargs="?", const="dashboard_scan.json", metavar="FILE",
                    help="also write the scan for the dashboard's Entry timing tab (default dashboard_scan.json)")
    ap.add_argument("--ingest", nargs="+", metavar="JSON", help="merge saved NSE MCP responses into --csv-dir and exit")
    a = ap.parse_args()

    if a.ingest:
        sys.exit(f"ingested {ingest_mcp(a.ingest, a.csv_dir)} rows into {a.csv_dir}")
    if a.symbols == "portfolios":
        p = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "portfolios.json")))
        a.symbols = ",".join(dict.fromkeys(p["first"] + p["aggressive"]))
    if a.terminal is not None and a.source != "kite-cli":
        sys.exit("--terminal needs --source kite-cli (live prices come from your kite-cli session).")
    uni = load_universe(a.universe) if a.universe or not a.symbols else None
    syms = a.symbols.split(",") if a.symbols else uni["symbol"].tolist()
    industry = dict(zip(uni["symbol"], uni["industry"])) if uni is not None else {}
    load = kite_loader() if a.source == "kite" else kite_cli_loader(syms) if a.source == "kite-cli" else csv_loader(a.csv_dir)
    deliv = None if a.no_delivery else load_delivery()
    fund = None if a.no_fundamentals else load_fundamentals(syms)

    def scan():
        res = run(syms, load, deliv, fund, industry)
        if not res.empty:
            res.to_csv(a.out.format(d=dt.date.today().isoformat()))
            if a.dashboard:
                import terminal
                res.attrs["scanned_at"] = dt.datetime.now(terminal.IST).isoformat(timespec="seconds")
                terminal.save_dashboard(res, a.dashboard)
        return res
    res = scan()
    if res.empty:
        sys.exit("Nothing passed the liquidity/data gates.")
    if a.terminal is not None:
        import terminal
        return terminal.watch(res, scan, max(a.terminal, 5), dashboard=a.dashboard)  # Kite allows 1 quote request a second
    actionable = res[res["setup"].isin(["BREAKOUT", "PRE-BREAKOUT", "PULLBACK"]) & (res["rr"] >= 2)]
    pd.set_option("display.width", 200)
    cols = ["setup", "score", "close", "entry", "stop", "target", "risk_pct", "rr", "rs_rank", "trend_pts", "vol_x", "rsi"]
    print(actionable[cols].head(a.top).to_string() if len(actionable) else "No actionable setup with R:R >= 2 today; full table in the CSV.")


if __name__ == "__main__":
    main()
