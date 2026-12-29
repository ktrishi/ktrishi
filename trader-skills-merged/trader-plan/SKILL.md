---
name: trader-plan
description: 'Plans a long day trade from setup to share count, placing nothing: times the entry (opening-range or level breakout on closed bars), sets stop and target (R multiples), simulates odds (10,000 Monte Carlo sessions plus history), and sizes the bracket order to your budget and max loss. Use for "tell me when to get in", "has it broken out", "set my stop and target", "what is my R", "run the time machine", "what are the odds", "how many shares", "size this trade", "set my rules".'
argument-hint: "[entry|exit|timemachine|budget] [TICKER or options]"
---

# trader-plan

Step 2 of the pipeline. Turns one setup into a sized bracket order
proposal. Long side only. It never places an order.

## Order of modes (each writes a file the next one reads)

| # | Mode | Read | Writes | Use when the user wants |
|---|---|---|---|---|
| 1 | entry | `references/entry.md` | `trader/entry.json` | the entry moment, breakout check, watch a ticker |
| 2 | exit | `references/exit.md` | `trader/plan.json` | stop, target, R, risk:reward |
| 3 | timemachine | `references/timemachine.md` | `trader/timemachine.json` | odds, simulation, backtest of the plan |
| 4 | budget | `references/budget.md` | `trader/orders.json` | share count, sizing, budget and risk rules |

Rules:
- Load only the reference for the mode in play. Do not pre-read the
  others.
- Run the mode the user asked for. Offer, don't auto-run, the next one:
  a full chain in one turn loads all four references.
- If a mode refuses (stop above entry, stop too wide for max loss, etc.),
  stop there and report why; do not continue down the chain.
- Follow the reference file exactly.

## Inputs and next step
Reads `trader/watchlist.json` from trader-research (scanner) and
`trader/config.json`. Every order in `trader/orders.json` must go
through **trader-risk** next. Never hand an order straight to
trader-execute.
