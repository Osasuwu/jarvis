# Weekly Release: registering the weekly Routine

Step 6 of [`SKILL.md`](SKILL.md), moved out of it to keep it under the re-attach size bound. Step 6's gate stays in SKILL.md and runs first: register nothing on a device where `release.py gate` refuses.

## Gate rationale

This is deliberate defense-in-depth, not redundancy — Step 0 protects a routine invocation that somehow reaches the wrong device (a stale cron copied off-host) from actually running; this gate protects *registration itself* from happening on the wrong device in the first place.

## Registration

**Registration surface**: the local `create_scheduled_task` MCP tool (`mcp__scheduled-tasks__create_scheduled_task`, on the routine host only, per SKILL.md Step 6's gate) — confirmed callable in-session. This is explicitly **not** the cloud `/schedule` Routines surface: that surface runs on Anthropic's hosted infrastructure with no access to this device's `gh` auth, `config/device.json` or `.env`, so it cannot execute this skill.

Register the row below, verbatim:

| Task ID | Cron | Prompt |
|---|---|---|
| weekly-release | `0 6 * * 6` | `/weekly-release` on the first line, then: Routine invocation from the weekly-release scheduled task, registered by the user (skill Step 6). Working folder is the jarvis main checkout. Run Step 0 (device gate) and Step 5 (Telegram notify). Surface any `gh` error or `notify_telegram: FAILED` line verbatim in the final report. |

**Why the skill carries no `disable-model-invocation`.** The desktop app wraps a task prompt in a `<scheduled-task>` block, so `/weekly-release` there is never expanded as a command: the run reaches the skill only through the Skill tool, and that flag refuses it, by design (code.claude.com/docs/en/skills, "session-scoped scheduled task"). Set the task's working folder to the jarvis checkout: its settings are the ones the run gets. The cron is an example, Saturday 06:00 local; a missed slot runs on the next app launch.

**Idempotent registration**: call `list_scheduled_tasks` first — present and `enabled=true` → skip (already registered); present and `enabled=false` → `update_scheduled_task(taskId, enabled=true)`; absent → `create_scheduled_task` with the cron + prompt above.
