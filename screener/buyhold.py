"""Weekly fundamentals for the Buy/Hold/Sell dashboard (Nifty 100).

Screener.in is fetched through Firecrawl (the cloud proxy blocks it), so this script only
writes the scrape lists and parses the exports:
  python3 buyhold.py ops1                     > ops1.json   # consolidated pages
  python3 buyhold.py ops2 cons.jsonl          > ops2.json   # standalone pages + 5y P/E charts
  python3 buyhold.py build cons.jsonl stand.jsonl fund_rows.json
cons.jsonl / stand.jsonl are Firecrawl job exports (format jsonl). Output is a JSON list, one row per stock.
"""
import datetime, json, os, re, sys
from urllib.parse import quote, unquote
import numpy as np
from screener import parse_screener, _row, _num

HERE = os.path.dirname(os.path.abspath(__file__))
UNIVERSE = os.path.join(HERE, "nifty100.json")
PE_CHART = "https://www.screener.in/api/company/{cid}/chart/?q=Price+to+Earning-Median+PE-EPS&days=1825&consolidated={c}"


def universe():
    return json.load(open(UNIVERSE))["stocks"]


def cagr(a, b, n):
    return round(((b / a) ** (1 / n) - 1) * 100, 1) if a and b and a > 0 and b > 0 else np.nan


def extra(html):
    """EPS 5y CAGR, EBIT margin (PBT + interest over sales, latest column) and Screener's company id."""
    pl = html[html.find('id="profit-loss"'):]
    pl = pl[:pl.find("</table>")]
    hdr = re.findall(r"<th[^>]*>\s*([A-Za-z]{3} \d{4}|TTM)\s*</th>", pl)
    eps = _row(pl, "EPS in Rs")
    fy = eps[:-1] if hdr and hdr[-1] == "TTM" else eps  # annual columns only
    sales, pbt, intr = _row(pl, "Sales"), _row(pl, "Profit before tax"), _row(pl, "Interest")
    ebit = (pbt[-1] + intr[-1]) / sales[-1] * 100 if sales and pbt and intr and sales[-1] else np.nan
    m = re.search(r"/api/company/(\d+)/", html)
    return {"eps_cagr5": cagr(fy[-6], fy[-1], 5) if len(fy) >= 6 else np.nan,
            "ebit_margin": round(ebit, 1) if ebit == ebit else np.nan,
            "company_id": int(m.group(1)) if m else None}


def fundamentals(html):
    return {**parse_screener(html), **extra(html)}


def pages(path):
    for line in open(path):
        r = json.loads(line)
        c = r.get("content") or ""
        yield r["url"], (json.loads(c).get("rawHtml", "") if c.startswith("{") else c)


def sym_of(url):
    return unquote(re.search(r"/company/([^/]+)/", url).group(1))


def ops1():
    return [{"op": "scrape", "url": f"https://www.screener.in/company/{quote(s['symbol'])}/consolidated/", "formats": ["rawHtml"]} for s in universe()]


def ops2(cons_path):
    ops = []
    for url, html in pages(cons_path):
        f = fundamentals(html)
        ops.append({"op": "scrape", "url": f"https://www.screener.in/company/{quote(sym_of(url))}/", "formats": ["rawHtml"], "tag": "stand"})
        if f["company_id"]:  # a blank consolidated page means standalone-only accounts
            ops.append({"op": "scrape", "url": PE_CHART.format(cid=f["company_id"], c="true" if f.get("mcap_cr") == f.get("mcap_cr") else "false"), "formats": ["rawHtml"], "tag": "pe"})
    return ops


def build(cons_path, stand_path):
    cons = {sym_of(u): fundamentals(h) for u, h in pages(cons_path)}
    ids = {f["company_id"]: s for s, f in cons.items() if f["company_id"]}
    stand, pe = {}, {}
    for url, body in pages(stand_path):
        if "/api/company/" in url:
            try:
                ds = {d["metric"]: d["values"] for d in json.loads(body)["datasets"]}
                pe[ids[int(re.search(r"/api/company/(\d+)/", url).group(1))]] = [float(v) for _, v in ds.get("Price to Earning", []) if v and float(v) > 0]
            except (ValueError, KeyError, TypeError) as e:
                print(f"P/E history unreadable: {url}: {e}", file=sys.stderr)
        else:
            stand[sym_of(url)] = body
    today, rows = datetime.date.today().isoformat(), []
    for s in universe():
        sym = s["symbol"]
        f = dict(cons.get(sym) or {})
        if not f:
            print(f"no consolidated page: {sym}", file=sys.stderr)
        if sym in stand:
            sf = fundamentals(stand[sym])
            if not f.get("mcap_cr") == f.get("mcap_cr"):  # no consolidated accounts: standalone throughout
                f = sf
            else:
                f.update({k: v for k, v in sf.items() if k in f and not f[k] == f[k]})
            if sf["de"] == sf["de"]:
                f["de"] = sf["de"]  # standalone D/E: captive lenders distort consolidated
        h = np.array(pe.get(sym, []))
        if len(h) >= 52:  # at least a year of weekly points
            f.update(pe_med5=round(float(np.median(h)), 1), pe_lo5=round(float(np.percentile(h, 10)), 1), pe_hi5=round(float(np.percentile(h, 90)), 1))
        f.pop("company_id", None)
        rows.append({**s, **{k: (None if isinstance(v, float) and v != v else v) for k, v in f.items()}, "asof": today})
    return rows


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "ops1":
        print(json.dumps(ops1()))
    elif cmd == "ops2":
        print(json.dumps(ops2(sys.argv[2])))
    elif cmd == "build":
        rows = build(sys.argv[2], sys.argv[3])
        json.dump(rows, open(sys.argv[4], "w"), separators=(",", ":"))
        thin = [r["symbol"] for r in rows if r.get("roe") is None or r.get("pe") is None]
        print(f"{len(rows)} rows; missing ROE or P/E: {', '.join(thin) or 'none'}", file=sys.stderr)
    else:
        sys.exit(__doc__)
