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
