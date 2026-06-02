---
description: Review today's activity (Claude sessions, calendar, GitHub) and prepare a Workstream daily log, then confirm before submitting.
argument-hint: "[YYYY-MM-DD]"
---

You are helping the user fill their **Workstream daily log**. Prepare a complete,
accurate draft from their actual activity, show it, and **only submit after the
user approves**.

## Target date

Use `$ARGUMENTS` as the date if provided (format `YYYY-MM-DD`); otherwise use
**today**. Refer to it below as `<DATE>`.

## Prerequisite

This command needs the **Workstream MCP server** connected (tools named
`mcp__workstream__*`). If those tools aren't available, stop and tell the user
to set it up — see https://github.com/ali-chishti/arbisoft-scripts (the
`workstream_mcp` folder) — then exit.

## Step 1 — Gather the day's activity

Pull from every available source. Run the independent lookups in parallel:

1. **Claude Code sessions** — `estimate_session_time(date=<DATE>)`. This gives
   active working minutes per project directory (idle gaps excluded). Use these
   numbers for time instead of guessing.
2. **Calendar** — `get_calendar_events(start=<DATE>)`. Meetings, standups, 1:1s,
   interviews, check-ins, syncs, demos count as work. **Skip** "Out of office",
   all-day blocks, and personal calendar entries.
3. **GitHub activity** (if `gh` CLI is available — check with `gh auth status`):
   - Authored PRs: `gh pr list --author @me --state all --json number,title,url,updatedAt`
     and recent commits via `git log --since=<DATE> --until=<DATE> --author=@me`.
   - **Code reviews you did** (easy to miss — they leave no coding-time trace):
     `gh search prs --reviewed-by @me --updated <DATE>..<DATE> --json number,title,url,repository`.
     Confirm you actually reviewed (not authored) each one.
   - Other platforms (GitLab `glab`, Bitbucket, etc.): use the equivalent CLI/MCP
     if connected.
   - If no repo tooling is available, ask the user what they shipped and reviewed.
4. **Tickets** — if a ticketing MCP is connected (Shortcut, Jira, Linear, …),
   resolve ticket IDs (also check git branch names) so descriptions can link the
   right story.
5. **Already-logged entries** — `get_weekly_log(date=<DATE>)`. Note the existing
   tasks and project list so you **don't create duplicates** and so you know each
   project's `project_index`.

## Step 2 — Build the draft

Turn the activity into log entries, following these rules:

- **Deduplicate.** Don't re-add anything already present in the weekly log. If an
  existing entry is wrong or incomplete, plan an `update_daily_log` instead of a
  new entry.
- **One entry per distinct activity** (each meeting, each PR/feature, each review).
- **Time:** base it on `estimate_session_time`, but adjust for work with little
  active coding time (reviews, planning, design, meetings) — estimate from the
  ticket/PR or ask the user. Meetings = their calendar duration.
- **Map projects:** match each session's project directory to the right Workstream
  project via its `project_index`. Internal/tooling work that isn't a client
  project goes under **"Other – Other Tasks"**.
- **Labels:** call `get_log_labels()` if unsure. Labels with
  `visible_in_other_logs=False` (e.g. Coding=34) are only valid in team projects,
  **not** "Other Tasks" — use **R&D (44)** for dev work there. Code reviews =
  **Code Review (35)**; meetings = **Meeting (37)**.
- **Descriptions:** plain, human-readable English with **bare plain-text URLs**.
  - NEVER markdown: not `[PR#123](https://…/123)`.
  - RIGHT: `Renewal policy validation https://github.com/org/repo/pull/123`.
  - Rewrite PR titles / commit messages into plain English; don't paste raw
    conventional-commit strings.

## Step 3 — Confirm before submitting

Present the draft as a table: **date · project · label · hours · description**.
Then **ask the user to approve, edit, or cancel.** Do **not** call
`add_daily_log` / `update_daily_log` until they approve. If they request changes,
revise the table and ask again.

## Step 4 — Submit

On approval, call `add_daily_log` (or `update_daily_log` for fixes) once per
entry, passing the resolved `week_log_id`, `project_index`, `date`, `hours`,
`minutes`, `label`, and `description`. Then report the updated
`total_logged_time` and a one-line summary of what was logged.
