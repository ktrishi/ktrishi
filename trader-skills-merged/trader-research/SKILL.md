---
name: trader-research
description: 'US stock research for day trading: chart scans for setups (breakouts, bull flags, oversold), breaking news and 8-Ks on a watchlist, earnings from SEC EDGAR filings, and US Congress (STOCK Act) trade disclosures. Read-only, never trades. Use for "scan the market", "find setups", "build my watchlist", "any news on X", "why is this moving", "morning briefing", "analyze the earnings", "check the 10-Q", "what is Pelosi buying", "Congress trades".'
argument-hint: "[scanner|news|analyst|pelosi] [tickers or options]"
---

# trader-research

Step 1 of the day-trade pipeline: find and vet ideas. Nothing here places,
sizes or suggests an order. A setup on a chart is not a prediction.

## Pick ONE mode, then read only its reference file

| Mode | Read | Use when the user wants |
|---|---|---|
| scanner | `references/scanner.md` | market scans, setups, pre-market scan, opening-range breakouts, a watchlist |
| news | `references/news.md` | headlines, 8-Ks, why a stock is moving, morning or pre-market briefing |
| analyst | `references/analyst.md` | earnings, margins, EPS, 10-Q/10-K, earnings-call summary, "does it report this week" |
| pelosi | `references/pelosi.md` | Congress or politician stock trades, House PTR filings |

Rules:
- Load only the reference for the mode in play. Do not read the others
  "for context": that is what this split exists to avoid.
- If the request spans modes (e.g. "scan, then check news on the hits"),
  finish the first mode, then read the next reference.
- Follow the reference file exactly; it holds the data sources, file
  formats and refusals.

## Shared state (folder `trader/`)
`watchlist.json` (written by scanner, read by news and trader-plan),
`config.json`, `portfolio.json`, `prices.json`.

## Next step
Setups that survive the news check go to **trader-plan** (entry mode).
