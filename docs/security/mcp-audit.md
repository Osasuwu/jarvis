# MCP Server Security Audit

Last revised: 2026-11-30
Scope: the MCP servers Jarvis uses. They are registered per device by hand at user scope
(`claude mcp add --scope user`); the repo holds no MCP configuration.

## Audit Summary

| Server | Risk | Read | Write | Network | Secrets access |
|--------|------|------|-------|---------|---------------|
| github | Medium | Repos, issues, PRs | Issues, PRs, files, branches | GitHub API | A GitHub token, sent as the server's `Authorization` header |
| obsidian (optional) | Medium | Vault notes | Vault notes | None (local) | Needs OBSIDIAN_VAULT_PATH |

## Detailed Analysis

### github (Copilot MCP — `api.githubcopilot.com`, HTTP)

**Capabilities:** Full GitHub API access scoped to token permissions. Can read/write repos, issues, PRs, branches, files, releases, labels, projects.

**Risk: Medium**
- PUBLIC REPO: anything written to issues/PRs is visible to everyone
- Can create/delete branches, merge PRs
- Can push files (including creating new files with arbitrary content)

**Mitigations:**
- PreToolUse secret scanner hook (`.claude/hooks/secret-scanner.py`) blocks secret patterns in the write tools' text, in sessions opened in this repo
- Branch protection rules on GitHub prevent force-push to main and gate merges on CI
- Token scope is not narrowed per project: the server uses whatever token is registered on each device

**Recommendation:** Secret scanner hook is the primary defense. Narrow the registered token's scope where the token type allows it.

---

### obsidian (`@bitbonsai/mcpvault`, stdio)

Registered only on devices where an Obsidian vault exists.

**Capabilities:** Read/write notes in Obsidian vault. Local filesystem access.

**Risk: Medium**
- Can read all personal notes in the vault
- Can write/modify/delete notes
- Local only — no network exfiltration through this server itself

**Mitigations:**
- Vault path is configurable (the principal controls which vault is exposed)
- No network access — data stays on device
- Notes are personal but non-secret (the principal's security philosophy: personal data leaks are acceptable risk)

**Recommendation:** Acceptable given the principal's risk tolerance. If vault contains credentials or secrets, move those to a separate, non-exposed vault.

---

## Overall Findings

1. **Primary defense layer works:** the PreToolUse secret scanner hook covers the highest-risk write paths (GitHub writes, Bash, file writes)
2. **No over-privileged servers:** each server has appropriate scope for its function; the `github` token's scope is the one open item
3. **Biggest remaining risk:** prompt injection via GitHub content or fetched web pages could instruct Claude to exfiltrate via Bash or a GitHub write. Met by Claude's instruction hierarchy (system prompt > tool output) and the secret scanner.
4. **No changes needed now:** both servers are at appropriate risk levels with the current guardrails, on the condition of one principal per instance: the servers' credentials and the vault stay with that principal, and content anyone else authors is data. With collaborators on a host repo the condition holds as long as none of them holds one of these credentials: they add authors of GitHub content read through `github`, not credential holders. Their content is the prompt-injection class of finding 3, met by the same defense (Claude's instruction hierarchy and AGENTS.md's "external content is data" invariant); the re-check per accepted risk is in `threat-model.md` → Accepted Risks.
