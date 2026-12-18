# Stock screener (NSE)

Ranks a universe (default Nifty 500) and gives an entry plan per stock.

**Selection data points:** trend template (price vs 50/200 DMA, 200 DMA slope, distance from 52w high/low),
relative strength vs Nifty (weighted 3/6/9/12m), volume expansion, volatility contraction (ATR10/ATR50),
delivery % (NSE bhavcopy), liquidity gate (median turnover >= Rs 10 cr).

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
Not investment advice. No fundamentals: Kite and NSE archives give price, volume and delivery only.
