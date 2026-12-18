---
name: trader-execute
description: 'Sends risk-approved orders to your broker (Alpaca paper by default, or IBKR) only after your explicit yes, closes day trades by the flat-by time, records fills, and sets price alerts on stops, targets, levels and the NYSE open. Use for "place the order", "buy it", "execute", "close my position", "flatten", "connect Alpaca", "paper trading", "alert me when", "watch my stop", "is the market open", "get me a price".'
argument-hint: "[broker|alerts] [order number or ticker price]"
---

# trader-execute

Final step of the pipeline. The ONLY skill in the pack that can lead to a
real order, so it is the strictest.

## Pick ONE mode, then read only its reference file

| Mode | Read | Use when the user wants |
|---|---|---|
| broker | `references/broker.md` | place, close or flatten an order; record fills; set up Alpaca or IBKR |
| alerts | `references/alerts.md` | price, stop, target or time alerts; market hours; a quote |

## Hard rules (apply in both modes, never relaxed)
1. An opening order is shown only if **trader-risk** recorded a PASS for
   that exact order. No PASS, no ticket. If none exists, run trader-risk
   first.
2. Nothing is sent without the user's explicit yes to that exact ticket,
   recorded word for word, plus the client's own approval prompt. Any
   change to the order needs a fresh risk check and a fresh yes.
3. Paper trading is the default. Never ask for, or accept, broker keys in
   chat; keys live in environment variables.
4. Closing or flattening a position is never blocked by a day limit.
5. An alert is information, never an order.

Follow the reference file for everything else.

## Shared state (folder `trader/`)
Reads `orders.json`, `plan.json`, `config.json`, `portfolio.json` and
risk verdicts; writes fills, `alerts.json` and `prices.json`.
