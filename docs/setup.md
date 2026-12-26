# Setup — Jarvis

Setup guide for your own instance: clone, environment, `~/.claude/`, MCP servers, CI secrets. To
use the published skills and hooks as they are, the two commands in the [README](../README.md) are enough.
What each file is for, and the shortest way to a setup of your own: [How the files fit together](file-hierarchy.md).
§1, §2, §8 and §9 are for working on this repo itself or running its CI in a fork; a setup of your own needs §3 to §7.

> **Cost of entry:** Claude Code requires a paid Claude.ai plan (Pro, Max, or Team) or
> Anthropic API billing — there is no free tier that covers it. Budget this before
> starting.

## Prerequisites

- [Claude Code](https://claude.ai/code) installed and authenticated (`claude --version`)
- [GitHub CLI](https://cli.github.com) installed and authenticated (`gh auth status`)
- Python 3.11+ and [`uv`](https://docs.astral.sh/uv/) (`pip install uv`)
- Node.js 18+ only if you register the `obsidian` MCP server (it runs via `npx`)
- Windows 11 (primary, with [Git for Windows](https://git-scm.com/downloads/win): the plugin's hooks are shell commands), Linux/macOS also supported

## 1. Clone and configure

```bash
git clone https://github.com/Osasuwu/jarvis.git
cd jarvis
```

## 2. Create the Python environment

```bash
uv sync --project .
```

`uv sync` is idempotent and creates `.venv/` from the locked dependencies in `uv.lock`.

No script of this repo reads a local secret.

## 3. `~/.claude/` — make it your own private dotfiles repo

`~/.claude/` is *your own* private dotfiles repo, which you create and version yourself —
nothing in this repo syncs into it. The skills and hooks published here are a plugin you can install
beside your own, or copy into it. The reference
instance ([`Osasuwu/jarvis-private`](https://github.com/Osasuwu/jarvis-private), private) keeps
its skills, subagents, hooks, `CLAUDE.md`, `CONDUCT.md` (its `SOUL.md`), `reference/` docs and their tests in a
private repo that is **its own Claude Code plugin marketplace** — Claude Code clones and updates
it, so nothing is junctioned, symlinked or synced into `~/.claude/` by hand. The pattern:

- **The repo is a one-plugin marketplace.** `.claude-plugin/marketplace.json` lists a single
  plugin whose `source` is `"./"` (the repo root), and `.claude-plugin/plugin.json` gives it
  a name. Leave `version` out of both: Claude Code then versions the plugin by commit SHA, so
  every pushed commit is an update.
- **Skills, subagents and hooks live in the plugin** — `skills/<name>/SKILL.md`,
  `agents/<name>.md`, and `hooks/hooks.json` (same shape as the `hooks` object in
  `settings.json`; reference the plugin's own scripts as `${CLAUDE_PLUGIN_ROOT}/...`).
  Plugin skills are namespaced `/<plugin>:<name>`; the bare `/<name>` also works unless
  another command already uses that name. Plugin subagents are named `<plugin>:<agent>`.
- **Each device declares the marketplace** in `~/.claude/settings.json`:

  ```json
  {
    "extraKnownMarketplaces": {
      "<marketplace>": {
        "source": { "source": "github", "repo": "<you>/<dotfiles-repo>" },
        "autoUpdate": true
      }
    },
    "enabledPlugins": { "<plugin>@<marketplace>": true }
  }
  ```

  `autoUpdate` defaults to `false` for third-party marketplaces, so set it explicitly. A
  private repo is cloned with the device's normal git credentials (credential helper or SSH
  key).
- **`~/.claude/CLAUDE.md` stays a stub** of bare `@import` lines, each on its own line,
  pointing into the marketplace clone at
  `~/.claude/plugins/marketplaces/<marketplace>/` (e.g. its `CLAUDE.md` and `CONDUCT.md`).
  Claude Code doesn't load a `CLAUDE.md` at a plugin root, so the import is how rules ride
  the same auto-updated checkout.
- **Per-device settings stay per device.** A plugin's own `settings.json` applies only
  `agent` and `subagentStatusLine`; `permissions`, `env`, `autoMode`, `defaultMode` and the
  like stay in each device's `~/.claude/settings.json`.

Edit the rules and skills in a separate clone of the repo and push — never in
`~/.claude/plugins/marketplaces/`, which Claude Code updates in place. Use
[`config/SOUL.md`](../config/SOUL.md) as the starting point for your own `CONDUCT.md`, the name the skills use. Plugins enabled
only in user settings don't load in cloud sessions (see [§7](#7-cloud-scheduled-tasks)).

## 4. Memory shared between devices (optional)

Claude Code keeps a project's memory on one device, under `~/.claude/projects/<project>/memory/`.
The plugin's checks and `/decision-retro` work on that directory as it is. To have every device read
the same files, and to see the newest decisions at every session start, keep them in a **private** repo
of yours, the *config repo*:

1. Copy [`config/operator.example.json`](../config/operator.example.json) to `~/.claude/operator.json`
   and name the repo there. It needs at least one commit. The hook pushes your memory to it, `/retro`
   reports with quotes from your sessions included, so a public repo is refused.
2. Add these lines to the repo's `.gitattributes`, so that two devices can append to the same
   journal without a conflict:

   ```
   memory/**/decisions.md merge=union
   memory/**/decisions-archive.md merge=union
   memory/gaps.md merge=union
   memory/exp-check/log.md merge=union
   ```

3. For each project, the config repo's own checkout included, on each device. Run it as shown to see
   the plan, then again without `--dry-run`:

   ```bash
   python ~/.claude/plugins/marketplaces/jarvis/scripts/setup_memory_sync.py --repo <project> --migrate --dry-run
   ```

   It clones the repo to `~/.claude/memory-store` and points the project's `autoMemoryDirectory` into
   it, in `.claude/settings.local.json`, which it keeps out of git and lists in `.worktreeinclude`.
   `--migrate` copies the memory the project already has into the store. Run it yourself: in auto mode
   an agent may not change that setting.

From then on the `memory-sync` hook pulls at session start and commits and pushes `memory/` when
Claude stops. It pushes to the config repo's default branch and never forces; on a conflict it keeps
your commit and says where to resolve it.

The hooks check a format, and the agent has to know it. Put this in your user-level `CLAUDE.md`, under
the heading `## Memory`, which the skills point to:

```markdown
## Memory

The project's memory directory is the one the session's auto-memory section names.

- `MEMORY.md` is the index loaded every session: at most 150 lines and 20 000 bytes, one line per
  fact, each pointing at a topic file. A topic file stays under 8 000 bytes.
- `decisions.md` is the decision journal, one line per decision, at most 1 500 bytes, appended when
  the decision is made:

  `- YYYY-MM-DD — <answer> · why: <the reason I gave> · counter: <user|agent|critic>, <before lock|at journaling> — <strongest objection> → <how it was answered> · rejected: <alternative> (<reason>); … · predicts: <what you would see if it worked> by YYYY-MM-DD · reversible|hard|irreversible · confidence 0.0–1.0 · session <first 8 characters of the session id>`

  "Before lock" is an objection put to me before I decided; one first written into the entry is
  "at journaling", and no objection is `agent, at journaling — none raised`.
- An entry that undoes an earlier one ends `· revisits <its date> "<its first words>": reversed`
  (or `held`).
- `· scope: all` on an entry in the config repo's own journal (`memory/<owner>/<config repo>/decisions.md`
  in the store) makes it bind every project.
- A repo that keeps a decision journal in `docs/decisions/`, and that I can push to, gets its decisions
  there, in the PR they belong to and in the format its files have: `<year>-Q<n>.md` with a
  `## <date> — <title>` section per decision, or one `<date>-<slug>.md` per decision.
- Past 50 000 bytes, the oldest entries of `decisions.md` move to `decisions-archive.md`.
```

What each hook does with these files: [`hooks/`](../hooks/hooks.json). Where the sizes come from:
[`reference/memory-bounds.md`](../reference/memory-bounds.md).

## 5. MCP servers

Memory is files, with no server to run. Register these by hand, at user scope:

- [ ] **`github`** — HTTP transport, GitHub's own remote MCP endpoint:

  ```bash
  claude mcp add --transport http --scope user github https://api.githubcopilot.com/mcp \
    --header "Authorization: Bearer $(gh auth token)"
  ```

- [ ] **`obsidian`** — *device-gated*: only on a device where you keep an Obsidian vault.

  ```bash
  claude mcp add --transport stdio --scope user --env OBSIDIAN_VAULT_PATH="/path/to/your/vault" \
    obsidian -- npx -y @bitbonsai/mcpvault@latest "$OBSIDIAN_VAULT_PATH"
  ```

- [ ] Verify: `claude mcp list` shows `github` and (if registered) `obsidian` as connected.

## 6. Telegram (optional)

- **Chatting with Claude from Telegram** goes through
  [Claude Code Channels](https://code.claude.com/docs/en/channels), the official plugin:
  1. Create a bot via [@BotFather](https://t.me/BotFather) (`/newbot`); it gives you a token.
  2. Install the plugin: `/plugin install telegram@claude-plugins-official`, then
     `/reload-plugins`.
  3. Put the token in `~/.claude/channels/telegram/.env` as `TELEGRAM_BOT_TOKEN=...` (or export
     it as a shell variable, which takes precedence over the file).
  4. Start with Channels: `claude --channels plugin:telegram@claude-plugins-official`.
  5. Pair: `/telegram:access pair` in the session, send the code to your bot, then
     `/telegram:access policy allowlist` to lock access to your paired account.

  Channels answers only while that session runs; there is no always-on host.

## 7. Cloud scheduled tasks

Scheduled tasks on claude.ai use connectors only, not project-local MCP config. Task prompts
invoke skills via slash command (`Run /research`). Cloud sessions (routines) don't load plugins
enabled only in your user settings or skills from your machine's `~/.claude/`: a skill a cloud
task calls has to be enabled for your claude.ai account or committed to the repo's
`.claude/skills/`. Desktop scheduled tasks run locally and do load your plugin, so they pick up
each pushed skill change on its next update.

## 8. GitHub Actions secrets (if you run this repo's CI)

Settings → Secrets and variables → Actions:

| Secret | Used by | Purpose |
|--------|---------|---------|
| `CLAUDE_CODE_OAUTH_TOKEN` | `code-review.yml` | the reviewer behind `code-gate` |
| `GATE_APP_ID`, `GATE_APP_PRIVATE_KEY` | `code-gate-verdict.yml` | the CI GitHub App that posts the `code-gate` check run |

`GITHUB_TOKEN` is provisioned by GitHub Actions. Repo settings and branch protection:
[`docs/reference/github-repo-setup.md`](reference/github-repo-setup.md).

## 9. Lockfile regeneration

CI installs from `uv.lock`. When Dependabot bumps a range in `pyproject.toml`, the
`lockfile-check` job (`uv lock --check`) goes red until someone regenerates it:

```bash
uv lock --project .
```

Commit the regenerated `uv.lock`.

## Validation checklist

```bash
claude --version
gh auth status
claude mcp list
uv run python -m pytest -q
```

Then open a project of yours in Claude Code and run `/triage`.

## Key paths

| What | Path |
|------|------|
| Personality template | `config/SOUL.md` |
| Per-device config | `config/device.json` (gitignored, hand-written from `config/device.example.json`): `/weekly-release` and the scheduled CI reader read `routine_host` there |
| Scheduled workflows to watch | `config/scheduled-ci.conf` (gitignored, hand-written from `config/scheduled-ci.conf.example`); setup: `reference/scheduled-ci-reader.md` |
| Repos for the weekly release | `config/repos.conf`, hand-written from `config/repos.conf.example`: committed in the config repo, where the other skills read it too, with `/weekly-release` run from that checkout; gitignored in a clone of this one |
| Your own list of repos | `~/.claude/operator.json` (from `config/operator.example.json`) names the repo that holds it, and your memory (§4); `/implement`, `/orchestrate` and `/research` read it |
| Native memory | `~/.claude/projects/<project>/memory/`, or `~/.claude/memory-store/memory/<owner>/<repo>/` once [§4](#4-memory-shared-between-devices-optional) is done |
| User-level skills | your private dotfiles repo, delivered as a Claude Code plugin (clone at `~/.claude/plugins/marketplaces/<marketplace>/`); the ones published here come with this repo's own plugin |
