# Claude Code Helper Commands

Custom [slash commands](https://docs.claude.com/en/docs/claude-code/slash-commands)
for common Arbisoft workflows. They're plain prompt files that drive the agent
through a task end to end.

| Command | What it does |
| --- | --- |
| `/log-my-day [YYYY-MM-DD]` | Reviews your day — Claude Code sessions, calendar events, and GitHub activity (authored PRs **and** code reviews) — drafts your Workstream daily log, and asks for confirmation before submitting. |

## Install

These are **user-level** commands, so they work in any project. Copy them into
your personal commands directory:

```bash
# from a clone of this repo
mkdir -p ~/.claude/commands
cp commands/*.md ~/.claude/commands/
```

Or symlink them so you get updates automatically when you `git pull`:

```bash
mkdir -p ~/.claude/commands
ln -sf "$(pwd)"/commands/*.md ~/.claude/commands/
```

Restart Claude Code (or start a new session) and type `/` to see them.

## Requirements

- **`/log-my-day`** needs the **Workstream MCP server** connected. See
  [`../workstream_mcp/README.md`](../workstream_mcp/README.md) for setup.
  For automatic GitHub activity (PRs and reviews), also install the
  [GitHub CLI (`gh`)](https://cli.github.com/) and run `gh auth login`.

## Adding a command

Drop a new `<name>.md` file in this folder. The filename becomes the command
name (`/<name>`). Use front matter for metadata:

```markdown
---
description: One-line summary shown in the command list.
argument-hint: "[optional-args]"
---

The prompt the agent runs. Reference user input with $ARGUMENTS.
```

Then add it to the table above and re-copy/symlink into `~/.claude/commands/`.
