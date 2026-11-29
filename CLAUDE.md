# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Repository status

This repository (`ktrishi/ktrishi`) is currently empty — no commits, source files, or configuration exist yet. There is no build system, test suite, or code architecture to document.

Once code is added to this repository, update this file to cover:

- **Commands** — how to install dependencies, build, lint, run tests (including a single test), and run the project locally.
- **Architecture** — the high-level structure of the codebase: major modules/services, how they interact, and any non-obvious design decisions that span multiple files.
- **Conventions** — project-specific conventions not already obvious from the code itself.

Until then, there is nothing further for an AI assistant to infer about this project.

## Tooling: CodeGraph

CodeGraph (`@colbymchenry/codegraph`, pinned to 1.6.5) is wired in at project level, so it works in fresh cloud containers without a global install:

- `.mcp.json` — registers the `codegraph` MCP server, launched via `npx` (telemetry off).
- `.claude/settings.json` — auto-allows `mcp__codegraph__*` tools and adds a `UserPromptSubmit` hook that only runs once an index exists.
- `.claude/CLAUDE.md` — usage guidance for agents (managed by `codegraph install`; keep the marker comments).
- `.codegraph/` — the local index; git-ignored. Build it once code exists: `npx -y @colbymchenry/codegraph@1.6.5 init`.

To upgrade, bump the version string in `.mcp.json` and `.claude/settings.json` together.
