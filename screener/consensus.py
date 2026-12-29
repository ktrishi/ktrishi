"""Broker consensus for both model portfolios (first 15, then the aggressive one's other 15), from Trendlyne research-report pages.

CLI:
  consensus.py ops                       -> Firecrawl batch ops (JSON) for the 30 held stocks
  consensus.py build pages.jsonl prev.json out.json
     pages.jsonl: Firecrawl batch export (one op per line, tag = symbol with & as _)
     prev.json:   last published dataset (or a missing path) so changes since then show
"""
import json, re, sys
from datetime import date, datetime

# symbol -> Trendlyne id/slug (from Trendlyne's own stock URLs)
PAGES = {
    "ABB": "17/ABB/abb-india-ltd", "APOLLOHOSP": "93/APOLLOHOSP/apollo-hospitals-enterprise-ltd",
    "BSE": "52884/BSE/bse-ltd", "BAJFINANCE": "150/BAJFINANCE/bajaj-finance-ltd",
    "CHOLAFIN": "262/CHOLAFIN/cholamandalam-investment-finance-company-ltd", "EICHERMOT": "360/EICHERMOT/eicher-motors-ltd",
    "ICICIBANK": "584/ICICIBANK/icici-bank-ltd", "SOLARINDS": "1263/SOLARINDS/solar-industries-india-ltd",
    "TVSMOTOR": "1430/TVSMOTOR/tvs-motor-company-ltd", "TITAN": "1403/TITAN/titan-company-ltd",
    "TRENT": "1412/TRENT/trent-ltd", "UNIONBANK": "1447/UNIONBANK/union-bank-of-india",
    "BHARTIARTL": "187/BHARTIARTL/bharti-airtel-ltd", "M&M": "807/M&M/mahindra-mahindra-ltd",
    "BEL": "175/BEL/bharat-electronics-ltd",
    # aggressive portfolio, the 15 stocks not already above (25 Dec 2026)
    "PFC": "1026/PFC/power-finance-corporation-ltd", "POLYCAB": "139599/POLYCAB/polycab-india-ltd",
    "SHRIRAMFIN": "1288/SHRIRAMFIN/shriram-finance-ltd", "APLAPOLLO": "91/APLAPOLLO/apl-apollo-tubes-ltd",
    "HYUNDAI": "2710663/HYUNDAI/hyundai-motor-india-ltd", "LGEINDIA": "3280897/LGEINDIA/lg-electronics-india-ltd",
    "GODREJPROP": "478/GODREJPROP/godrej-properties-ltd", "LTF": "777/LTF/l-t-finance-ltd",
    "HINDALCO": "549/HINDALCO/hindalco-industries-ltd", "CUMMINSIND": "297/CUMMINSIND/cummins-india-ltd",
    "ENRIN": "3145560/ENRIN/siemens-energy-india-ltd", "AXISBANK": "140/AXISBANK/axis-bank-ltd",
    "DIXON": "60393/DIXON/dixon-technologies-india-ltd", "SBIN": "1193/SBIN/state-bank-of-india",
    "MARUTI": "842/MARUTI/maruti-suzuki-india-ltd",
}
MAX_AGE = 365  # days: a call older than this no longer counts
TOP = 10       # most recent brokers per stock
BUY = {"buy", "strong buy", "accumulate", "add", "outperform", "overweight", "positive"}
SELL = {"sell", "reduce", "underperform", "underweight", "negative", "strong sell"}


def ops():
    return [{"op": "scrape", "url": f"https://trendlyne.com/research-reports/stock/{p}/", "formats": ["markdown"],
             "onlyMainContent": True, "tag": s.replace("&", "_")} for s, p in PAGES.items()]


def num(s):
    s = re.sub(r"[^\d.\-]", "", s or "")
    try: return float(s)
    except ValueError: return None


def calls(md, today):
    """Latest call per broker from a Trendlyne report table: [{broker, date, call, target}] newest first."""
    out, seen = [], set()
    for line in md.splitlines():
        c = [x.strip() for x in line.strip().strip("|").split("|")]
        if len(c) < 9 or not re.match(r"\d{2} \w{3} \d{4}$", c[1]): continue
        broker = re.sub(r"<br>.*", "", re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", c[3])).strip()
        if "Consensus" in broker or broker in seen: continue
        d = datetime.strptime(c[1], "%d %b %Y").date()
        if (today - d).days > MAX_AGE: continue
        rating = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", c[8]).strip().lower()
        seen.add(broker)
        out.append({"broker": broker, "date": d.isoformat(), "call": rating.title(), "target": num(c[5])})
    return out[:TOP]


def street(md):
    """Trendlyne's wider consensus target row (draws on more analysts than the free report list)."""
    for line in md.splitlines():
        c = [x.strip() for x in line.strip().strip("|").split("|")]
        if len(c) > 5 and "Consensus Share Price Target" in c[3]: return num(c[5])
    return None


def ltp(md):
    """Last traded price as Trendlyne printed it in the report table (LTP column)."""
    for line in md.splitlines():
        c = [x.strip() for x in line.strip().strip("|").split("|")]
        if len(c) > 5 and re.match(r"\d{2} \w{3} \d{4}$", c[1]) and num(c[4]): return num(c[4])
    return None


def summarise(sym, md, today):
    cs = calls(md, today)
    t = [c["target"] for c in cs if c["target"]]
    price = ltp(md)
    avg = round(sum(t) / len(t), 1) if t else None
    k = lambda s: sum(1 for c in cs if c["call"].lower() in s)
    buy, sell = k(BUY), k(SELL)
    return {"symbol": sym, "brokers": len(cs), "buy": buy, "hold": len(cs) - buy - sell, "sell": sell,
            "avg_target": avg, "hi_target": max(t) if t else None, "lo_target": min(t) if t else None,
            "price": price, "upside": round((avg / price - 1) * 100, 1) if avg and price else None,
            "latest": cs[0]["date"] if cs else None, "street_target": street(md), "calls": json.dumps(cs)}


def build(pages_path, prev_path, out_path, today=None):
    today = today or date.today()
    md = {}
    for line in open(pages_path):
        r = json.loads(line)
        tag = (r.get("tag") or "").replace("_", "&")
        body = r.get("content") or r.get("markdown") or ""
        if tag in PAGES and body: md[tag] = body
    try: prev = {p["symbol"]: p for p in json.load(open(prev_path))}
    except (OSError, ValueError): prev = {}
    rows = []
    for sym in PAGES:
        r = summarise(sym, md.get(sym, ""), today)
        p = prev.get(sym, {})
        r["asof"] = today.isoformat()
        r["prev_asof"] = p.get("asof")
        r["prev_avg_target"] = p.get("avg_target")
        r["prev_buy"] = p.get("buy")
        r["target_chg"] = round((r["avg_target"] / p["avg_target"] - 1) * 100, 1) if r["avg_target"] and p.get("avg_target") else None
        rows.append(r)
    json.dump(rows, open(out_path, "w"))
    return rows


if __name__ == "__main__":
    if sys.argv[1] == "ops": print(json.dumps(ops()))
    else:
        rows = build(*sys.argv[2:5])
        for r in rows: print(r["symbol"], r["brokers"], r["buy"], r["hold"], r["sell"], r["avg_target"], r["upside"])
