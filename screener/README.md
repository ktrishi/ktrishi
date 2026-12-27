# Stock screener (NSE)

Ranks a universe (default Nifty 500) and gives an entry plan per stock.

**Selection data points:** trend template (price vs 50/200 DMA, 200 DMA slope, distance from 52w high/low),
relative strength vs Nifty (weighted 3/6/9/12m), volume expansion, volatility contraction (ATR10/ATR50),
delivery % (NSE bhavcopy), liquidity gate (median turnover >= Rs 10 cr).

**Fundamentals gate** (Screener.in company page, cached in `fundamentals.csv`, refreshed weekly):
ROCE >= 12%, 3y ROE >= 12%, 3y sales and profit CAGR >= 8%, standalone debt/equity <= 1 (consolidated would count captive lending arms such as L&T Finance), promoter stake not cut > 5pp in 4 quarters.
Lenders (Nifty 500 industry "Financial Services") skip the ROCE and D/E checks. Missing data passes and shows as blank:
check it by hand. Higher ROCE adds up to 10 points to the score. Turn off with `--no-fundamentals`.

**Entry setups:** `BREAKOUT` (close above 60-day high on >=1.5x volume, strong close), `PRE-BREAKOUT`
(within 3% of resistance with a squeeze: buy-stop above it), `PULLBACK` (uptrend, price within 1 ATR of 20 EMA / 50 DMA).
Supports/resistances are clustered swing pivots. Stop is structure- or ATR-based; target is the next resistance, else 3R.
Only R:R >= 2 is printed; everything goes to the CSV.

```
pip install pandas numpy kiteconnect
export KITE_API_KEY=... KITE_ACCESS_TOKEN=...   # daily token; Kite historical data needs the paid add-on
python screener/screener.py --top 25
python screener/test_screener.py                # self-check, no network
```
### Trader scan with kite-cli (no API key)

Zerodha's [kite-cli](https://github.com/zerodha/kite-cli) signs in with your own Kite login, so the scan needs no
Kite Connect API key. It only reads: market LTP (to find instrument tokens) and daily candles.

```
kite auth login                      # once a day; the session ends around 06:00 IST
python screener/screener.py --source kite-cli --symbols portfolios --no-fundamentals
```

`--symbols portfolios` scans the 30 stocks in both model portfolios (`portfolios.json`); any comma list works too.
It prints breakout, pre-breakout and pull-back setups with entry, stop, target and reward-to-risk (R:R >= 2 only),
and writes every stock to `screen_<date>.csv`. Drop `--no-fundamentals` to apply the Screener.in quality gate as well.
About 15 seconds for 30 stocks (Kite allows 3 historical calls a second).

**Terminal mode** keeps the scan on screen as a live, Kite-style watchlist (PowerShell or any terminal):

```
python screener/screener.py --source kite-cli --symbols portfolios --no-fundamentals --terminal      # refresh every 15 s
python screener/screener.py --source kite-cli --symbols portfolios --no-fundamentals --terminal 30   # every 30 s
```

Each row shows LTP and day change (green/red), the setup, entry, stop, target, R:R, how far price is from the entry,
and a live status: `TRIGGERED` (pre-breakout price at or above its buy-stop), `AT ENTRY` (within 1% of a
breakout/pull-back entry), `STOP HIT` or `TARGET HIT`. Nifty 50 and its change sit in the header.
Keys: `s` sort (score, R:R, change, nearest to entry), `f` filter (all, R:R >= 2 setups), `r` rescan, `q` quit.
Prices refresh with one `kite market ohlc` call; levels come from daily candles and change only on `r`, which also
rewrites the CSV. Outside 09:15-15:30 IST the header says the market is closed and prices are the last traded ones.
If the Kite session expires mid-day the screen keeps the last prices and says so: run `kite auth login` in another window.

**Dashboard Entry timing tab.** Add `--dashboard` to any run to also write `dashboard_scan.json` (or `--dashboard FILE`):
each stock's setup, entry, stop, target, R:R, distance to entry and status. On the Buy/Hold/Sell dashboard, open
the Entry timing tab, pick the file and press Save; the next save replaces it. A plain run uses the scan close for status;
with `--terminal` the file is rewritten on every price refresh, so it carries the live status. It informs when to place a
tranche only: the dashboard's buy/hold/sell ratings never read it.

```
python screener/screener.py --source kite-cli --symbols portfolios --no-fundamentals --dashboard
python screener/screener.py --source kite-cli --symbols portfolios --no-fundamentals --terminal --dashboard
```

### Using the NSE MCP (nse-bhavcopy) instead of Kite
Claude calls the MCP, saves each JSON response to a file, then:
```
python screener/screener.py --ingest mcp_dump/*.json --csv-dir data/
python screener/screener.py --source csv --csv-dir data/ --symbols TITAN,TRENT,...
```
- Seed: `get_stock_history` (5 chunks of 3 months per stock) + `get_index_history` "Nifty 50" (2 chunks of 12 months).
- Daily top-up: `get_bulk_quote` (50 stocks per call). Re-ingesting is safe: duplicate dates are dropped.
- Prices are **unadjusted**: save `get_corporate_actions` per stock too; splits/bonuses are back-adjusted at load.
- MCP history leaves delivery quantity at 0, so delivery % still comes from the NSE archive.
- Seeding costs about 100 KB of MCP output per stock: fine for a 30-50 name shortlist, too costly for all 500.
  For the full universe use Kite (adjusted, one call per stock) on the PC.

Not investment advice. Screener.in fundamentals are scraped from the public page: a markup change breaks the parser
(the self-check will not catch that; a run with blank ROCE everywhere will).

## Buy/Hold/Sell dashboard: weekly fundamentals

`buyhold.py` feeds the Nifty 100 Buy/Hold/Sell dashboard (claude.ai artifact). Prices are pulled live
in the dashboard from Kite; only fundamentals come from here, refreshed by a weekly scheduled task.
Screener.in is fetched through Firecrawl (the cloud proxy blocks it), so the script writes the scrape
lists and parses the exports:

```
python3 buyhold.py ops1 > ops1.json                 # consolidated pages
python3 buyhold.py ops2 cons.jsonl > ops2.json      # standalone pages + 5-year P/E charts
python3 buyhold.py build cons.jsonl stand.jsonl fund_rows.json
```

`nifty100.json` is the universe with Kite instrument tokens (constituents as of 22 Dec 2026). Output
files are data: keep them out of git.

`consensus.py` feeds the dashboard's Broker consensus tab: each broker's latest call and target in the
past 12 months for the 15 model-portfolio stocks, from Trendlyne's research-report pages (via Firecrawl),
with the change in average target since the previous update. Refreshed on the 1st and 16th.

```
python3 consensus.py ops > ops.json                  # one Trendlyne page per stock
python3 consensus.py build pages.jsonl prev.json consensus.json   # prev.json: last published file, or a missing path
```
