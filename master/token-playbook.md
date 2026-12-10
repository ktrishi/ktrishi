# Token-saving playbook

Rules the coordinator applies when auditing. Ordered by typical payoff.

1. **Schedules**
   - Fresh session per fire (`persist_session: false`). Never resume a long session on a timer.
   - Fire only as often as the output changes. Weekday-only for market jobs.
   - Attach only the connectors the prompt uses. Every connector adds tool schemas to every turn.
   - Disable, don't delete, a schedule you may want back.
   - A run that "succeeds" in about 1 second did nothing. Treat as a failure to investigate.
2. **Model routing:** Haiku for lookups and digests, Sonnet default, Opus only for hard reasoning. Set `model` on every schedule.
3. **Context hygiene**
   - `/compact` or restart a session past about 100 turns or when switching topic.
   - Keep CLAUDE.md under about 100 lines; link to files instead of inlining.
   - Send big outputs (logs, searches, scrapes) to a subagent and keep only the conclusion.
   - Read file ranges, not whole files.
4. **No polling:** use `subscribe_pr_activity` and one-shot reminders. Never loop on status.
5. **Avoid rework:** read prior sessions' summaries before starting a similar task.
6. **Prompts in schedules:** state the end condition. Long runbooks belong in a repo file the run reads, not in the prompt, so edits don't need re-pasting.

## Audit output format (digest)
Top 3 savings, each: finding, evidence (session or trigger id), action, estimated impact (high/med/low, no fake numbers).
Then: blocked items needing Rishi, stale sessions, schedule conflicts. Max one phone screen.
