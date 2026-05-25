# Workstream MCP Server

An MCP server that exposes Arbisoft's Workstream ERP as tools for Claude Code
(or any MCP client).

## Modules

| Module | What it covers |
| --- | --- |
| [Organogram](#organogram) | People directory, team structures, org charts |
| [Daily Logs](#daily-logs) | Activity logging, calendar events, labels |
| [Leaves](#leaves) | Leave balances, applications, cancellations |
| [Expense Claims](#expense-claims) | Expense limits, claims, receipts |

## Quick Setup

### 1. Clone and install

```bash
git clone https://github.com/ali-chishti/arbisoft-scripts.git
cd arbisoft-scripts
python3 -m venv venv
source venv/bin/activate   # on Windows: venv\Scripts\activate
pip install -r requirements.txt
```

### 2. Add to Claude Code

**Global (all sessions):**

```bash
claude mcp add --scope user workstream \
  -- /absolute/path/to/arbisoft-scripts/venv/bin/python3 \
    /absolute/path/to/arbisoft-scripts/workstream_mcp/server.py
```

**Project-only:**

```bash
claude mcp add --scope project workstream \
  -- /absolute/path/to/arbisoft-scripts/venv/bin/python3 \
    /absolute/path/to/arbisoft-scripts/workstream_mcp/server.py
```

Replace `/absolute/path/to/arbisoft-scripts` with your actual clone path.

### 3. Auto-approve tool calls (optional)

```bash
claude mcp add-permission --scope user workstream "mcp__workstream__*"
```

### 4. Authenticate

Say "authenticate with workstream" in Claude Code. A browser page opens with
instructions to grab your token. You only need to do this once — the token is
stored at `~/.workstream_credentials`.

Or pass a token directly via environment variable:

```bash
claude mcp add --scope user workstream \
  --env WORKSTREAM_TOKEN=your_token_here \
  -- /absolute/path/to/arbisoft-scripts/venv/bin/python3 \
    /absolute/path/to/arbisoft-scripts/workstream_mcp/server.py
```

---

## Organogram

Look up employees, browse teams, and explore org structures.

### Tools

| Tool | What it does |
| --- | --- |
| `find_employee(query)` | Search employees by name or employee code |
| `get_employee(person_id)` | Full profile: designation, email, teams, tenure, skills |
| `list_teams()` | All active teams |
| `find_team(query)` | Search teams by name |
| `get_team_tree(team_id)` | Nested org structure with leads and members |

### Try these prompts

> Who is Aamir Ayub and which teams is he on?

> Show me the Adaptive Insurance team structure.

> Find everyone in Product Management on the Edly team.

### API endpoints

| Endpoint | Tool |
| --- | --- |
| `GET /api/v1/core/people/list/all/` | `find_employee` |
| `GET /api/v1/core/person/{id}/basic-info/` | `get_employee` |
| `GET /api/v1/teams/all-teams-list/` | `list_teams`, `find_team` |
| `GET /api/v1/teams/team_tree_data/{id}/` | `get_team_tree` |

---

## Daily Logs

View, create, update, and delete daily activity log entries. Integrates with
Google Calendar to auto-fill meetings and standups.

### Tools

| Tool | What it does |
| --- | --- |
| `get_weekly_log_list(year)` | List all weekly logs for a year |
| `get_weekly_log(week_log_id, date)` | Get a week's log with tasks, holidays, leaves |
| `add_daily_log(date, hours, ...)` | Add a task entry for a specific day |
| `update_daily_log(week_log_id, ...)` | Update an existing task entry in-place |
| `delete_daily_log(week_log_id, ...)` | Remove a task entry |
| `get_log_labels()` | List all available labels (Coding, Meeting, etc.) |
| `get_calendar_events(start, end)` | Get Google Calendar events synced via Workstream |

### Try these prompts

> Log my work for today.

> What did I log last week?

> Add 2 hours of coding for Monday with this PR link: ...

### How smart logging works

When you say "log my work", Claude automatically:

1. Pulls your Google Calendar events and logs relevant meetings/standups
2. Looks for PR links (via `gh` CLI) and ticket links (via ticketing MCPs
   like Shortcut, Jira, or Linear) to include in descriptions
3. Writes human-readable descriptions — not raw commit messages
4. Uses correct labels based on the project type

For the best experience, make sure you have:

- **GitHub CLI (`gh`)** — so Claude can find your PRs automatically.
  Install: https://cli.github.com/
- **A ticketing MCP** — so Claude can link tickets. Add whichever your
  team uses (Shortcut, Jira, Linear, etc.)

### API endpoints

| Endpoint | Tool |
| --- | --- |
| `GET /api/v1/project-logs/person/list/` | `get_weekly_log_list` |
| `GET /api/v1/project-logs/person/get/{id}/` | `get_weekly_log` |
| `PATCH /api/v1/project-logs/person/person-week-log/save/{id}/` | `add/update/delete_daily_log` |
| `GET /api/v1/project-logs/person/logs-labels-list/` | `get_log_labels` |
| `GET /api/v1/calendar/events/` | `get_calendar_events` |

---

## Leaves

Check leave balances, apply for time off, or cancel existing requests.

### Tools

| Tool | What it does |
| --- | --- |
| `get_leaves(year)` | Leave summary: balances and applied/taken leaves |
| `apply_leave(leave_type, start, ...)` | Submit a new leave request |
| `cancel_leave(leave_id, reason)` | Cancel a leave request |

### Try these prompts

> How many casual leaves do I have left this year?

> Apply for a sick leave tomorrow.

> Cancel my leave on Friday — something came up.

### API endpoints

| Endpoint | Tool |
| --- | --- |
| `GET /api/v1/leaves/leave_summary/get/` | `get_leaves` |
| `POST /api/v1/leaves/request/apply/` | `apply_leave` |
| `POST /api/v1/leaves/delete_leave/` | `cancel_leave` |

---

## Expense Claims

Check expense budgets, submit claims with receipts, and track reimbursements.

### Tools

| Tool | What it does |
| --- | --- |
| `get_expense_limits(year)` | Expense limits and amounts availed |
| `get_expenses(from_date, to_date)` | List expense claims in a date range |
| `get_expense(expense_id)` | Full details of a single expense claim |
| `apply_expense(expense_type, ...)` | Submit a new expense claim |
| `delete_expense(expense_id)` | Delete an expense claim |
| `upload_attachment(paths)` | Upload receipts for expense claims |

### Try these prompts

> How much medical expense budget do I have remaining?

> Submit a food expense for 2500 PKR for a team quarterly lunch.

> Show me all my pending expense claims.

### API endpoints

| Endpoint | Tool |
| --- | --- |
| `GET /api/v1/expenses/limits-and-availed/` | `get_expense_limits` |
| `GET /api/v1/expenses/person_expense/` | `get_expenses` |
| `GET /api/v1/expenses/person_expense/{id}/` | `get_expense` |
| `POST /api/v1/expenses/person_expense/` | `apply_expense` |
| `DELETE /api/v1/expenses/person_expense/{id}/` | `delete_expense` |
| `POST /api/v1/core/upload-attachments/` | `upload_attachment` |

---

All endpoints use `Authorization: Token <WORKSTREAM_TOKEN>` header.
