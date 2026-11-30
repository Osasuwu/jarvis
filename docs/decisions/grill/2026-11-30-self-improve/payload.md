# Payload — self-improve system (grill 2026-11-30)

Common payload forwarded to the sampling critic, the coverage critic and the grounding pass.

## Problem statement

A solo developer runs a personal AI agent ("Jarvis", built on Claude Code) across several projects. Today every new idea and every improvement to the agent and its projects starts with the principal: the agent does not look for work that is not already written down in issues. The principal also names a second pain: he starts many things in parallel and does not finish them. Both pains are to be addressed together.

Goal: at least one new direction per month that the principal did not bring himself. The ceiling is unknown; the first ticket measures the baseline (the principal's own new directions per month over the last 3 months).

Two earlier self-improvement loops in this project died: `/ideate` and `/self-improve v2` (ran 2026-03-29..04-09, deleted for zero calls), and a "strategic ideation" capability (deleted with the removal of its substrate). Recorded causes: proposals were invisible or never consumed; generation collapsed into small increments on already-observed problems; dependence on a database substrate that was later removed.

### Constraints from outside (not up for change in this design)

- Subscription only: no metered API spend; ask before any other spend.
- Principal time: 2–6 h/day, median 4.
- Two Windows machines plus a phone via Remote Control; no always-on host.
- Other people's data only with their consent.
- Consent rule already in force: internal changes need no yes; a change aimed at the principal gets a notice in a channel he reads plus a check that his behaviour changed; money, the irreversible and messages to people keep the yes.
- Existing rule: scheduled/unattended runs act only from a pre-approved whitelist of actions (no human present to catch a bad call or an injection); one named exception exists today (a scheduled CI fixer).
- Repos: `Osasuwu/jarvis` (gated merges: required checks incl. a human-review hold and a risk tier), `Osasuwu/jarvis-private` (private, free plan: no auto-merge; user-level skills live here), plus project repos listed in jarvis `config/repos.conf`.

## The principal's proposed direction (verbatim, Russian)

Original request (2026-11-28):

> И можно тогда вернуть Ideate штуку, агент сам находит себе задачи, которые не записаны в issues, но которые стоит сделать, предлагает мне через канал, я смотрю, принимаю, дальше он сам идёт пробовать по обычным правилам. И будет растить самого себя. […] Только в этот раз надо прям хорошо его написать. […] И это должно закрывать именно новое направление, не брать то, что уже известно. закрывать должен unknown-unknowns. Сейчас оно закрывается только моими ручными идеями и запросами.

On what counts as new:

> новый способ делать уже известное я имею ввиду более масштабные изменения. например у нас есть шаг ревью, мы его делаем на CI, промптом, дали данные, подключили нужные инструменты и тд. Новый подход тут будет изменить движок, на котором гоняется ревью, а не поправить промпт. Или память вместо файловой md с синхронизацией через git, сделать файловую json mongo и поднять сервак, чтобы обойти гит как систему синхронизации. Память как модуль осталась, но работает на другом механизме. […] Но изменить формат, в котором пишутся md файлы или изменить способ подтягивания с гита и на гит, не засчитается, потому что это подпадает под улучшение уже написанного.

On the bottleneck and the two subsystems:

> Слишком много всего, не успеваю доделать одно, как хочется второе, не доделываю первое, начинаю делать параллельно второе […] Мне на самом деле важно и внутреннее улучшать. […] Нужно сделать 2 подсистемы, одна для внешки, а вторая для улучшения внутренностей, но оперируемые одной системой. Потому что у меня нет времени и на поиск внутри тоже. А внутри искать надо по другому. Должны быть по идее уже готовые вещи, которые обычно ищут в проектах, делают аудиты, анализы, ретроспективы, диагностики и тд. […] Но что искать по идее должно приходить снаружи. То есть поиск снаружи ищет сразу 2 вещи, то, что искать внутри, и что-то новое, что стоит попробовать. […] Получится пул скиллов, которые регулярно гоняются в цикле self-improve, и retro, retro-decisions, improve-codebase-architecture и новое направления поиска и улучшения внешних возможностей будут все под одной системой self-improve. И подсистемы смогут расширяться этой же системой новой подсистемой поиска новых возможностей.

On the channel:

> Telegram - место, которое я себе специально выделил, где я 100% прочитаю всё, что придёт […] Но нужно регулировать сколько всего туда идёт, чтобы не случилось перенагрузки канала. То есть только важное, для чего нет другого канала.

## The design as settled with the principal

**Shape.** Not a new system: a registry of members inside the existing weekly local routine (a scheduled task on one machine, the one that already runs everything; jarvis-private#153 today runs `retro`, `decision-retro`, `review-retro` unattended and writes one report per repo to a git-synced private memory store). Each member has its own frequency, its own success signal and its own removal condition.

**Members at start.** `retro`, `decision-retro`, `review-retro` (existing); `improve-codebase-architecture` per project every 1–2 weeks (frequency tuned by findings rate), skipping paths touched by open issues of the current milestone; `security-review`; a new external-search skill.

**External search — the chain.**
1. Weekly scan of sources the principal does not read: tool catalogs and changelogs (Claude Code, plugin and MCP directories), what others build (GitHub, HN, blogs), research (arXiv, lab blogs), technology radars, curated lists (awesome-*). Overlaps between source kinds are consolidated during implementation.
2. Each candidate is matched against friction (output of `retro`, session transcripts) OR against the principal's areas of life (from the README of his personal-data hub). No match → dropped.
3. Dedup against issues (open and closed) of the repos in `config/repos.conf`, the decision journal, the memory store, `.out-of-scope/`, and previous reports. Already known → dropped.
4. Novelty test: a new capability, or a replacement of the mechanism under an existing module (old mechanism removed and replaced) → "new direction". An edit inside the same mechanism → improvement. Otherwise the candidate goes to the internal side as "what to look for inside" (e.g. a new audit method becomes a candidate member of the pool). The loop classifies; the principal checks the classification in the report.
5. One probe per run, without the principal's yes: anything reversible, third-party plugins and MCP servers included. Guard for third-party code: the agent reads the code of hooks and server before installing, pins the version (no auto-update), removes it after the probe unless kept.
6. Probe met its own success signal → made permanent without a yes, through the normal rules: a repo change goes as a PR through that repo's gates, and the agent merges only what the gates let an agent merge alone; anything the gates hold for a human lands in the principal's queue. Probe failed → removed, one line in the report.
7. Unfinished → an issue in the principal's queue.

**Output.** Telegram: at most one message a week, only finished probes; a quiet week sends nothing. Unfinished findings (external or internal) → issues labelled `origin:self-improve`, at most 3 open per repo; at the cap the system files nothing new — it finishes the work itself or drops the weakest finding.

**Self-extension.** Adding a member to the pool is itself a probe, no yes. On adding, the member declares its success signal and removal condition; default: 0 kept changes in 4 runs → removed, one line in Telegram.

**Budget.** One probe per run; scanning on a cheaper model (Sonnet), the probe on a stronger one (Opus); one run = one session.

**Unattended whitelist** (a second named exception to the unattended-runs rule, written into the rules files like the CI-fixer one). Allowed: read the web and repos; install and remove plugins and MCP servers under the guard; branch and PR; merge only what repo gates let an agent merge alone; issues under the cap; at most one Telegram message. Forbidden: secrets from the secrets manager, push to a default branch, messages to people, money, deleting data.

## Acceptance criteria (draft, milestone level)

- [ ] Baseline measured and recorded: the principal's own new directions per month over the last 3 months, classified by the novelty test.
- [ ] The weekly routine reads a member registry; each entry names frequency, success signal and removal condition.
- [ ] Members at start run from the registry: retro, decision-retro, review-retro, improve-codebase-architecture (every 1–2 weeks, skipping paths of open current-milestone issues), security-review, external search.
- [ ] The external-search skill runs the 7-step chain and writes a report per run.
- [ ] A third-party probe reads hook/server code before install, pins the version, and removes it after the probe unless kept.
- [ ] Telegram receives at most one self-improve message per week, only for finished probes; nothing on a quiet week.
- [ ] Unfinished findings become `origin:self-improve` issues; never more than 3 open per repo.
- [ ] A member with 0 kept changes in its last 4 runs (or its own declared condition) is removed, with one Telegram line.
- [ ] The unattended whitelist is written as a named exception in the rules files.
- [ ] Prediction, read on 2027-01-31 by `/decision-retro`: ≥1 kept new direction AND ≥1 closed `origin:self-improve` issue; both zero → the loop is wrong.
