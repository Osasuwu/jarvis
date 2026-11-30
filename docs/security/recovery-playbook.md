# Recovery Playbook

How to recover from common agent failures.

## Agent broke a file

```bash
# Restore specific file from main
git checkout main -- path/to/file

# Or revert entire commit
git revert <commit-hash>
```

## Agent corrupted memory

Memory is markdown files in the git-synced store at `~/.claude/memory-store`; every change is a
commit, so an overwritten or deleted file comes back from history.

```bash
# Find the commits that touched the file
git -C ~/.claude/memory-store log --oneline -- memory/<owner>/<repo>/<file>.md

# Restore it as it was before the bad commit
git -C ~/.claude/memory-store checkout <good-commit> -- memory/<owner>/<repo>/<file>.md
```

## Agent created bad PR

```bash
# Close PR without merging
gh pr close <N> --repo Osasuwu/jarvis

# Delete the remote branch
git push origin --delete feat/<N>-<slug>

# Delete local branch
git branch -D feat/<N>-<slug>
```

## Agent committed to wrong branch

```bash
# Note the commit hash
git log --oneline -5

# Switch to correct branch and cherry-pick
git checkout main && git pull
git checkout -b feat/<N>-correct-branch
git cherry-pick <commit-hash>

# Remove from wrong branch
git checkout wrong-branch
git reset --hard HEAD~1  # only if not pushed
# If pushed: revert instead
git revert <commit-hash>
```

## Agent left uncommitted changes

```bash
# Check what's there
git status
git diff

# If good — commit it
git add <files> && git commit -m "complete agent work"

# If bad — discard
git checkout -- .
```

## Agent created merge conflict

```bash
# See what's conflicting
git status

# For simple conflicts: resolve manually
# For complex conflicts: abort and retry
git merge --abort  # or git rebase --abort

# Start fresh
git checkout main && git pull
git checkout -b feat/<N>-retry
```
