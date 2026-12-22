# Setup — Jarvis

Setup guide for a new device: clone, environment, `~/.claude/`, MCP servers, CI secrets.

> **Cost of entry:** Claude Code requires a paid Claude.ai plan (Pro, Max, or Team) or
> Anthropic API billing — there is no free tier that covers it. Budget this before
> starting.

## Prerequisites

- [Claude Code](https://claude.ai/code) installed and authenticated (`claude --version`)
- [GitHub CLI](https://cli.github.com) installed and authenticated (`gh auth status`)
- Python 3.11+ and [`uv`](https://docs.astral.sh/uv/) (`pip install uv`)
- Node.js 18+ only if you register the `obsidian` MCP server (it runs via `npx`)
- Windows 11 (primary), Linux/macOS also supported

## 1. Clone and configure

```bash
git clone https://github.com/Osasuwu/jarvis.git
cd jarvis
```

**Write `config/repos.conf`** (gitignored): the repos you track, `owner/repo`, one per line. The
optional tokens after the name, like `releases=weekly`, are in `scripts/repos_conf.py`. To keep the
list elsewhere, pass its path: `--repos-conf <path>` to `scripts.weekly_release_gather`,
`JARVIS_REPOS_CONF` to `token-refresh.py`.

## 2. Create the Python environment

```bash
uv sync --project .
```

`uv sync` is idempotent and creates `.venv/` from the locked dependencies in `uv.lock`.

The only local secret this repo's scripts read is the Telegram notice that
`/weekly-release` sends (`scripts/notify_telegram.py`): copy `.env.example` to `.env` and fill
in `TELEGRAM_BOT_TOKEN` and `TELEGRAM_ALLOW_USER_ID` (your chat id). Skip it if you don't want
the notice.

## 3. `~/.claude/` — make it your own private dotfiles repo

`~/.claude/` is *your own* private dotfiles repo, which you create and version yourself —
nothing in this repo syncs into it, and this repo ships no user-level skills. The reference
instance ([`Osasuwu/jarvis-private`](https://github.com/Osasuwu/jarvis-private), private) keeps
its skills, subagents, hooks, `CLAUDE.md`, `SOUL.md`, `reference/` docs and their tests in a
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
  `~/.claude/plugins/marketplaces/<marketplace>/` (e.g. its `CLAUDE.md` and `SOUL.md`).
  Claude Code doesn't load a `CLAUDE.md` at a plugin root, so the import is how rules ride
  the same auto-updated checkout.
- **Per-device settings stay per device.** A plugin's own `settings.json` applies only
  `agent` and `subagentStatusLine`; `permissions`, `env`, `autoMode`, `defaultMode` and the
  like stay in each device's `~/.claude/settings.json`.

Edit the rules and skills in a separate clone of the repo and push — never in
`~/.claude/plugins/marketplaces/`, which Claude Code updates in place. The reference
repo's README (*Per-device setup*) has the one-command install for a new device. Use
[`config/SOUL.md`](../config/SOUL.md) as the template for your own `SOUL.md`. Plugins enabled
only in user settings don't load in cloud sessions (see [§6](#6-cloud-scheduled-tasks)).

## 4. MCP servers

Memory is native and file-based — no server to run. Register these by hand, at user scope:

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

## 5. Telegram (optional)

Two separate uses:

- **The weekly-release notice** is sent by `scripts/notify_telegram.py` from the keys in `.env`
  ([§2](#2-create-the-python-environment)). No session needs to be running.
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

## 6. Cloud scheduled tasks

Scheduled tasks on claude.ai use connectors only, not project-local MCP config. Task prompts
invoke skills via slash command (`Run /research`). Cloud sessions (routines) don't load plugins
enabled only in your user settings or skills from your machine's `~/.claude/`: a skill a cloud
task calls has to be enabled for your claude.ai account or committed to the repo's
`.claude/skills/`. Desktop scheduled tasks run locally and do load your plugin, so they pick up
each pushed skill change on its next update.

## 7. GitHub Actions secrets (if you run this repo's CI)

Settings → Secrets and variables → Actions:

| Secret | Used by | Purpose |
|--------|---------|---------|
| `CLAUDE_CODE_OAUTH_TOKEN` | `code-review.yml` | the reviewer behind `code-gate` |
| `GATE_APP_ID`, `GATE_APP_PRIVATE_KEY` | `code-gate-verdict.yml` | the CI GitHub App that posts the `code-gate` check run |

`GITHUB_TOKEN` is provisioned by GitHub Actions. Repo settings and branch protection:
[`docs/reference/github-repo-setup.md`](reference/github-repo-setup.md).

## 8. Lockfile regeneration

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

Then open the project in Claude Code and run `/triage`.

## Key paths

| What | Path |
|------|------|
| Personality template | `config/SOUL.md` |
| Tracked repos | `config/repos.conf` (gitignored, hand-written), or a path you pass |
| Per-device config | `config/device.json` (gitignored, hand-written): `{"routine_host": true}` on the one device that runs `/weekly-release` and the scheduled CI reader |
| Native memory | `~/.claude/projects/<project>/memory/`, or a synced memory store if your plugin sets one up |
| User-level skills | your private dotfiles repo, delivered as a Claude Code plugin (clone at `~/.claude/plugins/marketplaces/<marketplace>/`) — not in this repo |
