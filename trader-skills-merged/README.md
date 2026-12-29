# Merged trader skills (11 → 4)

| New skill | Replaces |
|---|---|
| trader-research | trader-scanner, trader-news, trader-analyst, trader-pelosi |
| trader-plan | trader-entry, trader-exit, trader-timemachine, trader-budget |
| trader-risk | trader-risk (kept standalone as the mandatory gate) |
| trader-execute | trader-broker, trader-alerts |

Each merged skill has a short SKILL.md that picks a mode and loads only that
mode's `references/<mode>.md`. The original skill bodies are kept word for
word; only cross-references were renamed (e.g. `/trader-exit` → `trader-plan (exit)`).
Shared state files under `trader/*.json` are unchanged, so existing data still works.

## Install
1. In Claude, Settings → Capabilities → Skills: delete the 11 old trader-* skills.
2. Upload the four zips: trader-research.zip, trader-plan.zip, trader-risk.zip, trader-execute.zip.
