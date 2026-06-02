# Claude Code Helper Commands

Custom [slash commands](https://docs.claude.com/en/docs/claude-code/slash-commands)
for common Arbisoft workflows. They're plain prompt files that drive the agent
through a task end to end.

| Command | What it does |
| --- | --- |
| `/log-my-day [YYYY-MM-DD]` | Reviews your day — Claude Code sessions, calendar events, and GitHub activity (authored PRs **and** code reviews) — drafts your Workstream daily log, and asks for confirmation before submitting. |

> **`/log-my-day` is a general starting point.** It's deliberately tool-agnostic
> so it works for everyone out of the box. The real power comes from
> **personalizing it** for your own stack — wire in Slack scoped to your channels,
> a ticketing MCP (Shortcut/Jira/Linear) for ticket links, your project-to-Workstream
> mapping, and so on. See [`examples/log-my-day.personalized.md`](examples/log-my-day.personalized.md)
> for a worked example you can adapt. Edit your own copy in `~/.claude/commands/`
> — it's user-level, so changes there are personal and never touch this repo.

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

## Examples

The [`examples/`](examples/) folder holds personalized, tool-specific variants
of the commands above — reference material to copy and adapt, **not** meant to be
installed as-is (placeholders need filling in). Sensitive values (Slack ids,
internal channel names, client/project names) are replaced with `<PLACEHOLDER>`
markers; swap in your own and keep your filled-in copy in `~/.claude/commands/`,
out of the repo.

| Example | Personalizes |
| --- | --- |
| [`log-my-day.personalized.md`](examples/log-my-day.personalized.md) | `/log-my-day` with Slack (scoped to your user id + channels, thread expansion), Shortcut tickets, and a client-project mapping. |
