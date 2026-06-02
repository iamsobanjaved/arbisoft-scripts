---
description: (personal example) Build my Workstream daily log from calendar, Claude sessions, Slack, GitHub & Shortcut, then confirm before submitting.
argument-hint: "[YYYY-MM-DD]"
---

<!--
EXAMPLE — a personalized version of /log-my-day.

The shipped commands/log-my-day.md is intentionally generic. This file shows how
far you can take it once you wire in your own tools and context: Slack scoped to
your user id and channels, Shortcut for tickets, your project-to-Workstream
mapping, etc.

To use it: copy to ~/.claude/commands/log-my-day.md and replace every
<PLACEHOLDER> with your real values:
  <MY_SLACK_USER_ID>    your Slack member id (Profile → ⋯ → Copy member ID)
  #<my-team-channel>     the channels where your work actually shows up
  #<my-internal-channel>
  <my client project>    the Workstream project name your work maps to
Do NOT commit your filled-in copy — keep real ids/channels out of the repo.
-->

This is **my personal end-of-day logging command**. Pull together everything I
did today from all my tools, draft my Workstream daily log, show it to me, and
**only submit after I approve**.

## Target date

Use `$ARGUMENTS` if I pass a date (`YYYY-MM-DD`); otherwise use **today**.
Call it `<DATE>` below.

## Step 1 — Gather my activity (run these in parallel where possible)

1. **Calendar (Workstream MCP)** — `get_calendar_events(start=<DATE>)`.
   Meetings, standups, 1:1s, check-ins, interviews, demos all count as work.
   **Skip** "Out of office", all-day blocks, and personal entries.

2. **Claude Code conversations** — `estimate_session_time(date=<DATE>)`. This
   scans my conversation transcript folder (`~/.claude/projects`) and returns
   active minutes per project (idle gaps excluded). Use these numbers as the
   basis for coding/dev time — don't guess. The `project` path tells me which
   Workstream project each session maps to.

3. **Slack (Slack MCP)** — capture work that only shows up in chat: decisions,
   debugging help, support I gave, coordination, async reviews, mentoring.
   - If only `mcp__claude_ai_Slack__authenticate` is available (not yet
     authorized), run the OAuth flow: call it, give me the URL, and after I
     authorize, finish with `mcp__claude_ai_Slack__complete_authentication`.
     The real Slack tools appear after that.
   - Search these scopes for `<DATE>` (my user id is `<MY_SLACK_USER_ID>`):
     - **My DMs and group DMs** — both directions:
       `from:<@MY_SLACK_USER_ID> on:<DATE>` and `to:me on:<DATE>`
       (`channel_types="im,mpim"`). DMs are where most uncaptured
       debugging/coordination/mentoring lives.
     - **`#<my-team-channel>`** — `in:#<my-team-channel> from:<@MY_SLACK_USER_ID> on:<DATE>`,
       and also scan the channel for threads I participated in that day.
     - **`#<my-internal-channel>`** — `in:#<my-internal-channel> from:<@MY_SLACK_USER_ID> on:<DATE>`,
       same — include threads I replied in, not just top-level posts.
   - Use `slack_read_thread` to expand any thread that looks like real work so I
     log the substance, not just the one-liner. If I'd rather skip Slack this
     time, proceed without it.

4. **GitHub (`gh` CLI)** — what I shipped and reviewed:
   - Authored PRs: `gh pr list --author @me --state all --json number,title,url,updatedAt`
     plus `git log --since=<DATE> --until=<DATE> --author=@me` in the relevant repo.
   - **Code reviews I did** (no coding-time trace — easy to miss):
     `gh search prs --reviewed-by @me --updated <DATE>..<DATE> --json number,title,url,repository`.
     Confirm I reviewed (not authored) each one.

5. **Shortcut (Shortcut MCP)** — for ticket links and non-coding time:
   - Authenticate if needed via `mcp__shortcut__authenticate` →
     `mcp__shortcut__complete_authentication` (same OAuth pattern as Slack).
   - Find the stories I worked on / am assigned / moved on `<DATE>`. Match them
     to my PRs and branches (branch names often contain `sc-XXXX`). Use story
     descriptions to estimate time on non-coding work (planning, design, review).

6. **Already logged** — `get_weekly_log(date=<DATE>)`. Read the existing tasks
   and project list so I **don't duplicate** entries and so I know each
   project's `project_index`.

## Step 2 — Build the draft

- **Deduplicate** against what `get_weekly_log` already shows. If an existing
  entry is wrong/incomplete, plan an `update_daily_log` instead of a new one.
- **One entry per distinct activity** — each meeting, each feature/PR, each
  review, each ticket.
- **Time:** from `estimate_session_time` for dev work; calendar duration for
  meetings; estimate review/planning/design from the PR/ticket or ask me.
- **Project mapping:** client work → the "<my client project>" project.
  Internal tooling / scripts / anything not a client project →
  **"Other – Other Tasks"**.
- **Labels:** Coding (34) only in team projects; in "Other Tasks" use **R&D
  (44)**. Code Review = **35**, Meeting = **37**. Call `get_log_labels()` if unsure.
- **Links (do this wherever a link applies):**
  - **Ticket link** from Shortcut (the story URL).
  - **PR link** from `gh` (the PR URL).
  - Bare plain-text URLs only — **never markdown**. Not `[PR#123](url)`;
    instead `Renewal validation https://github.com/org/repo/pull/123`.
  - Rewrite PR titles / commit messages into plain human-readable English.
  - A dev entry should ideally carry both its ticket and PR link when both exist.

## Step 3 — Confirm before submitting

Show the draft as a table — **date · project · label · hours · description** —
and **ask me to approve, edit, or cancel.** Do **not** call any write tool until
I approve. If I ask for changes, revise and show it again.

## Step 4 — Submit

On approval, call `add_daily_log` (or `update_daily_log` for fixes) once per
entry with the resolved `week_log_id`, `project_index`, `date`, `hours`,
`minutes`, `label`, and `description`. Report the updated `total_logged_time`
and a one-line summary.
