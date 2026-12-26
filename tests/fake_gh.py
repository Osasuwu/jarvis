"""Stand-in for the `gh` CLI in the stack-merge-guard and merge-push-guard tests.

Reads a scenario from the JSON file named by FAKE_GH_STATE and appends every call
(argv and cwd) as one JSON line to the scenario's `log` file. Answers only the lookups
the guards make: `gh pr view [<selector>] --json ...`, `gh pr list --base <branch> ...`,
`gh issue view <n> --repo <o>/<r> --json ...` and `gh api --paginate repos/<o>/<r>/pulls/<n>/files`.
Scenario keys:
- mode: "ok" (default), "fail" (exit 1 like a network error), "garbage" (non-JSON stdout)
- prs: selector -> the PR's JSON fields ("" is the current branch's PR)
- children: base branch -> list of open PRs targeting it
- issues: "<owner>/<repo>#<n>" -> the issue's JSON fields (the exp-closure PR check)
- files: "<owner>/<repo>#<n>" -> list of pages, each a list of file entries; printed back to back
- aliases: alias name -> expansion, answered by `gh alias list`
- api: endpoint (query string included) -> stdout for any other `gh api` call, already filtered
  the way its --jq would; an endpoint in neither table fails like a 404
- api_errors: endpoint -> the stderr of a call that fails some other way
"""

import json
import os
import sys

VALUE_FLAGS = {
    "--repo",
    "-R",
    "--json",
    "--jq",
    "-q",
    "--template",
    "-t",
    "--base",
    "-B",
    "--state",
    "-s",
    "--limit",
    "-L",
}


def positionals(args):
    out, skip = [], False
    for arg in args:
        if skip:
            skip = False
        elif arg in VALUE_FLAGS:
            skip = True
        elif not arg.startswith("-"):
            out.append(arg)
    return out


def main() -> int:
    with open(os.environ["FAKE_GH_STATE"], encoding="utf-8") as fh:
        state = json.load(fh)
    args = sys.argv[1:]
    with open(state["log"], "a", encoding="utf-8") as fh:
        fh.write(json.dumps({"argv": args, "cwd": os.getcwd()}) + "\n")

    mode = state.get("mode", "ok")
    if mode == "fail":
        print("error connecting to api.github.com", file=sys.stderr)
        return 1
    if mode == "garbage":
        print("<html>rate limited</html>")
        return 0

    if args[:2] == ["pr", "view"]:
        rest = positionals(args[2:])
        selector = rest[0] if rest else ""
        pr = state.get("prs", {}).get(selector)
        if pr is None:
            print(f"no pull requests found for {selector!r}", file=sys.stderr)
            return 1
        print(json.dumps(pr))
        return 0
    if args[:2] == ["issue", "view"]:
        number = positionals(args[2:])[0]
        repo = next((args[i + 1] for i, arg in enumerate(args[:-1]) if arg in ("--repo", "-R")), "")
        issue = state.get("issues", {}).get(f"{repo}#{number}")
        if issue is None:
            print(f"no issue {repo}#{number}", file=sys.stderr)
            return 1
        print(json.dumps(issue))
        return 0
    if args[:2] == ["alias", "list"]:
        for name, expansion in state.get("aliases", {}).items():
            print(
                f"{name}: {expansion}"
            )  # the format `gh alias list` prints when stdout is not a terminal
        return 0
    if args[:2] == ["pr", "list"]:
        base = args[args.index("--base") + 1]
        print(json.dumps(state.get("children", {}).get(base, [])))
        return 0
    if args[:1] == ["api"]:
        full = positionals(args[1:])[0]
        if full in state.get("api", {}):
            sys.stdout.write(state["api"][full])
            return 0
        if full in state.get("api_errors", {}):
            print(state["api_errors"][full], file=sys.stderr)
            return 1
        endpoint = full.split("?")[0]
        parts = endpoint.split("/")  # repos/<owner>/<repo>/pulls/<n>/files
        if len(parts) != 6 or parts[3] != "pulls":
            print(
                f"gh: Not Found (HTTP 404) [fake gh: no api answer for {full}]", file=sys.stderr
            )  # as gh says it
            return 1
        key = f"{parts[1]}/{parts[2]}#{parts[4]}"
        pages = state.get("files", {}).get(key)
        if pages is None:
            print(f"fake gh: no files scenario for {key}", file=sys.stderr)
            return 1
        sys.stdout.write(
            "".join(json.dumps(page) for page in pages)
        )  # --paginate prints pages back to back
        return 0
    print(f"fake gh: unexpected call {args}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
