# The plan stage: how a repo opts in

`/implement` step 2a writes, reviews and locks a `## Plan` before the first edit of a change
that needs one. It ships with the `jarvis` plugin: the `jarvis:planner`
agent, its `jarvis:critic-goal-fit`, `jarvis:critic-state-fit` and `jarvis:critic-tiebreak`
panel (the plugin's `agents/`), and the Python step 2a runs (`plan_stage/` next to this file).
A repo needs none of them in its own tree.

**A repo opts in by committing `config/plan_review.yaml`.** Without it, `/implement` follows a
locked `## Plan` when the issue has one; else an issue labelled `afk:2-plan` still gets the
planner, with the models of this plugin's `plan_stage/config/plan_review.yaml`, and any other
issue follows the acceptance criteria. With it, every run
evaluates the trigger, and a config that cannot be read stops the run (`blocked — plan
config`) instead of skipping the plan.

## The two files

Both live in the target repo's `config/`, side by side.

### `config/plan_review.yaml`

```yaml
schema_version: "v2"

class_2:
  shared_surface_repo: "acme/widgets"   # this repo's entry in protected-paths.json
  churn_threshold: 400                  # estimated changed lines strictly above → plan
  min_prod_areas: 2                     # this many distinct areas touched or more → plan
  prod_areas:
    "acme/widgets":                     # required: an entry for shared_surface_repo
      app: ["src/**"]
      ci: [".github/**"]

exempt:
  mechanical_criteria:
    - "docs-only"

class_3:
  mechanical_criteria:
    - "admin-rights-required"

models:
  planner: "claude-opus-5"
  critic: "claude-sonnet-5"
```

- `class_2.prod_areas` — the repo's production areas: `owner/repo` → `{area name: [globs]}`.
  A path counts toward the first area whose globs match it; a path in no area (tests, docs)
  counts toward none. The entry for `shared_surface_repo` is required; each area is a non-empty
  list of non-empty globs. The glob dialect is `plan_stage/agents/path_policy.py`'s
  (case-insensitive; `x/**` also matches `x` itself).
- `class_2.shared_surface_repo` — names the entry in `protected-paths.json` (below) whose
  `guarded` globs are the shared surfaces: touching one needs a plan whatever the size.
- `class_2.churn_threshold`, `class_2.min_prod_areas` — integers; either one tripping needs a
  plan.
- `exempt.mechanical_criteria`, `class_3.mechanical_criteria` — lists, both keys required
  (`[]` is valid). Step 2a passes no criteria; the trigger derives one from the paths alone,
  `docs-only` (every path under `docs/` or a root `*.md` other than `AGENTS.md`/`CLAUDE.md`),
  and a change matching a criterion listed under `exempt` needs no plan, whatever else it
  touches.
- `models.planner`, `models.critic` — the models step 2a spawns the planner and the critics
  with (`claude-opus-*` → the `opus` alias, `claude-sonnet-*` → `sonnet`).
- `schema_version` must be `"v2"`; a YAML carrying `class_2.shared_surface_globs` is refused.

### `config/protected-paths.json`

The same file the jarvis tooling reads: per repo, buckets of globs. The plan stage reads only
the `shared_surface_repo` entry's `guarded` bucket, which must exist (an empty list is valid):

```json
{
  "acme/widgets": {
    "guarded": ["src/billing/**"]
  }
}
```

The repo's `afk:2-plan` label adds a plan on top of the trigger (step 2a); no label removes one.

## Check it before the first run

From the repo root, with the plugin's path in place of `<plugin>` (the `jarvis` plugin's
directory, e.g. its marketplace checkout):

```bash
python -X utf8 <plugin>/skills/implement/plan_stage/run.py trigger --config config/plan_review.yaml --churn 10 src/app/view.py
```

It prints `requires_plan=… classification=… planner=… critic=…`, or exits 2 with the reason.
It needs PyYAML (`plan_stage/requirements.txt`).

## Where the Python comes from

`plan_stage/agents/`, `plan_stage/config/` and `plan_stage/tests/plan_review/` are a
byte-identical copy of Osasuwu/jarvis's `agents/` plan-stage modules, their tests and the config
those tests read, at the commit `plan_stage/UPSTREAM.json` names. jarvis stays their source: its
own CI imports them. Never edit them here. After a jarvis change to them, the repo that vendors them (the one with
`scripts/sync_plan_stage.py`) copies them again from a fetched jarvis clone and commits the result:

```bash
python scripts/sync_plan_stage.py --jarvis <jarvis clone> --ref origin/main
python scripts/sync_plan_stage.py --jarvis <jarvis clone> --ref origin/main --check   # exit 1 lists drift
```

Its `tests/test_plan_stage.py` fails when a vendored file no longer matches `UPSTREAM.json`.

Step 2a runs them only through `plan_stage/run.py`, by path: that puts `plan_stage/` first on
`sys.path`, so a target repo's own `agents/` package (jarvis has one) is never imported in
their place, and `run.py` refuses a module that resolved outside its directory.
