# CLAUDE.md

This repo hosts the master coordinator for Rishi's projects, schedules and Claude Code sessions.

## Layout
- `master/projects.yaml`: registry of projects, sessions, schedules, PRs, environments. Source of truth.
- `master/token-playbook.md`: token-saving rules and the digest format.
- `master/audit-prompt.md`: prompt for the weekly audit scheduled task.
- `master/digests/`: dated audit outputs.

## Conventions
- Address the user as Rishi. Be concise and direct; challenge weak assumptions before agreeing.
- The repo is public: never commit balances, holdings, credentials, client data or email addresses.
- Coordinator is read-only on schedules and sessions: recommend, then act only on Rishi's approval.
- No polling. Use PR subscriptions and one-shot reminders.
- Keep this file under about 100 lines.

## Wealth Dashboard (`dashboard/`)

`dashboard/` holds the consolidation layer for the Tiwari Family Wealth artifact
(https://claude.ai/artifact/JugU6z3ho2ceWqt9CfrTpC). The data pipeline itself (dash_data.json,
build_v4.js, tw4_app.js, tw4_engine.js) lives on Rishi's PC in `Knowledge Base\financial\reports`,
not here.

### Commands

- `node -c dashboard/tw5_consolidated.js`: syntax check.
- `python dashboard/patch_tw4_app.py <path/to/tw4_app.js>`: patch a copy of tw4_app.js (idempotent, backs up first).
- `python dashboard/patch_tw4_app.py --check <path>`: report patch state only.

### Architecture

- `tw5_consolidated.js` is prepended to `tw4_app.js` and defines `window.TW5`: the Update & Audit,
  Behavioural, History and Export tabs, the status bar, the live NSE overlay (cm-market connector)
  and the browser-side underlying audit.
- The patched `tw4_app.js` exposes helpers on `window.TWAPP.h` and routes the new tabs to `TW5`.
- Live prices never mutate `window.MODEL`; the headline must keep reconciling to the audited build.
- Republish the artifact without `capabilities`. The stored set is assets, db, user, downloads, plus mcp
  for `Claude Code Remote` (fire_trigger) and `cm-market` (cm_get_stock_quote, cm_get_index_quote).
