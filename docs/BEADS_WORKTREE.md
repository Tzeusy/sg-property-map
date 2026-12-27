# Beads Worktree Note

When working in git worktrees, beads recommends disabling daemon mode to avoid
writing issue updates to the wrong branch:

```bash
export BEADS_NO_DAEMON=1
```

Set this for any worktree session in this repo.
