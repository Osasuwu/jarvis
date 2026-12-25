# MCP servers & environment — pull-only reference

Situational facts: pull this file when an MCP server misbehaves, when a token or GitHub App grant
is in question, or when someone starts investigating what gets replayed after a compaction.

## Metered billing needs explicit consent

No silent tier move or subscription-OAuth fallback; billing vars never reach containers.

## A stdio MCP server's stdout is the JSON-RPC transport

Anything a server's launcher prints — install progress, diagnostics, a banner — corrupts the
handshake and produces the silent-tools-missing symptom. The launcher also runs under Claude Code's
startup timeout, so long work there is killed mid-flight. Do setup outside the launcher
([#1312](https://github.com/Osasuwu/jarvis/issues/1312)).

## App permissions are installation-wide

GitHub App permissions apply across the whole installation, so a grant made for jarvis also hits
every other repo in it. Scope tokens per workflow via `create-github-app-token` rather than widening the app.

## Post-compact context replay is harness-level, not jarvis-influenceable

Claude Code re-injects invoked skill bodies (capped 5,000 tok/skill, 25,000 total, truncated from
the file start) and the recently-read tool-result tail after a compaction, by design, for
behavioural continuity. No settings key, hook or env var filters or suppresses the replay; the only
upstream lever, a `PostCompact` hook, is an open feature request (`anthropics/claude-code#14258`).
**Don't re-litigate this as a jarvis bug**
([#1451](https://github.com/Osasuwu/jarvis/issues/1451)). The pointer in `GLOSSARY.md` →
*Context delivery* is the route in.
