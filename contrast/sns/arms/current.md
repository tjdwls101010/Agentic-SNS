# Social networks through the user's own browser

Run `uv run "${CLAUDE_SKILL_DIR}/scripts/cli.py" <platform> <command> …` as its own call with the literal script path: the permission rule matches the whole command line, so a `cd`, a variable, a loop, a pipe or a second command around it stops for approval, and several reads are several calls. `--help` maps every platform's commands, and `<platform> <command> --help` says what a read costs and returns.

Every request goes out as the user's own logged-in account. A checkpoint, challenge or lock a platform puts on it lands on that account, and only the user can clear it, in their own browser. A read that grows with what it covers (every reply, months of posts, an `--out` collection) spends that account's requests; each command's `--help` says how many before the call.
