"""Stock selection + entry-point screener for NSE equities.

Data:  daily OHLCV from Kite Connect (historical API add-on needed), or CSVs for offline use.
       Universe (Nifty 500 list) and delivery % from NSE public archives.
Usage: python screener.py --source kite --top 25
       python screener.py --source csv --csv-dir data/   (files: SYMBOL.csv with date,open,high,low,close,volume; NIFTY.csv as benchmark)
Env:   KITE_API_KEY, KITE_ACCESS_TOKEN (never commit them).
Not investment advice: a ranked shortlist with levels, for a human to review.
"""
import argparse, datetime as dt, io, os, sys, time, urllib.request
import numpy as np
import pandas as pd

NSE_HEADERS = {"User-Agent": "Mozilla/5.0", "Accept": "*/*"}
UNIVERSE_URL = "https://nsearchives.nseindia.com/content/indices/ind_nifty500list.csv"
BHAV_URL = "https://nsearchives.nseindia.com/products/content/sec_bhavdata_full_{d}.csv"
MIN_TURNOVER_CR = 10  # median daily traded value; below this, slippage eats the edge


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


def csv_loader(folder):
    def load(sym):
        p = os.path.join(folder, f"{sym}.csv")
        return pd.read_csv(p, parse_dates=["date"]).set_index("date") if os.path.exists(p) else None
    return load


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


def run(symbols, load, delivery=None):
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
    res["rs_rank"] = res["rs_vs_nifty"].rank(pct=True).mul(100).round()
    return res.sort_values("score", ascending=False).set_index("symbol")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", choices=["kite", "csv"], default="kite")
    ap.add_argument("--csv-dir", default="data")
    ap.add_argument("--universe", help="CSV with Symbol,Industry (default: NSE Nifty 500 list)")
    ap.add_argument("--symbols", help="comma list, overrides universe")
    ap.add_argument("--top", type=int, default=25)
    ap.add_argument("--no-delivery", action="store_true")
    ap.add_argument("--out", default="screen_{d}.csv")
    a = ap.parse_args()

    syms = a.symbols.split(",") if a.symbols else load_universe(a.universe)["symbol"].tolist()
    load = kite_loader() if a.source == "kite" else csv_loader(a.csv_dir)
    deliv = None if a.no_delivery else load_delivery()
    res = run(syms, load, deliv)
    if res.empty:
        sys.exit("Nothing passed the liquidity/data gates.")
    res.to_csv(a.out.format(d=dt.date.today().isoformat()))
    actionable = res[res["setup"].isin(["BREAKOUT", "PRE-BREAKOUT", "PULLBACK"]) & (res["rr"] >= 2)]
    pd.set_option("display.width", 200)
    cols = ["setup", "score", "close", "entry", "stop", "target", "risk_pct", "rr", "rs_rank", "trend_pts", "vol_x", "rsi"]
    print(actionable[cols].head(a.top).to_string() if len(actionable) else "No actionable setup with R:R >= 2 today; full table in the CSV.")


if __name__ == "__main__":
    main()
