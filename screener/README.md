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
past 12 months for the 30 stocks across both model portfolios (the first portfolio's 15, then the aggressive portfolio's other 15), from Trendlyne's research-report pages (via Firecrawl),
with the change in average target since the previous update. Refreshed on the 1st and 16th.

```
python3 consensus.py ops > ops.json                  # one Trendlyne page per stock
python3 consensus.py build pages.jsonl prev.json consensus.json   # prev.json: last published file, or a missing path
```
