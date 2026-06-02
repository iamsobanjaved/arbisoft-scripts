# Workstream MCP Server

An MCP server that exposes Arbisoft's Workstream ERP as tools for any MCP
client — Claude Code, Cursor, Windsurf, Claude Desktop, or your own custom
agentic flow.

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

### 2. Connect a client

The server speaks MCP over **stdio** — your client launches it as a subprocess
(`python server.py`) and talks to it over stdin/stdout. Anything that speaks
MCP can use it. Pick the section that matches your setup.

In every command/config below, replace `/absolute/path/to/arbisoft-scripts`
with your actual clone path.

#### Claude Code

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

Auto-approve tool calls so Claude doesn't prompt on every call (optional).
There's no CLI flag for this — either run `/permissions` inside Claude Code
and add an allow rule, or add `mcp__workstream` (the bare server name matches
all of its tools) to the `permissions.allow` array in your `settings.json`:

```json
{
  "permissions": {
    "allow": ["mcp__workstream"]
  }
}
```

Use `~/.claude/settings.json` for all projects, or `.claude/settings.json` in
the repo for project scope.

#### Other MCP clients (Cursor, Windsurf, Claude Desktop, etc.)

Most clients configure MCP servers with a JSON entry. Add this to your client's
MCP config file (the exact location and top-level key vary by client — some use
`mcpServers`, some `servers`):

```json
{
  "mcpServers": {
    "workstream": {
      "command": "/absolute/path/to/arbisoft-scripts/venv/bin/python3",
      "args": ["/absolute/path/to/arbisoft-scripts/workstream_mcp/server.py"],
      "env": { "WORKSTREAM_TOKEN": "your_token_here" }
    }
  }
}
```

The `env` block is optional — if you omit it, use the interactive
[authentication](#3-authenticate) flow instead.

#### Your own agentic flow

Because it's a standard stdio MCP server, you can drive it from a custom agent
with any MCP client library — no Claude required. Example with the official
[Python MCP SDK](https://github.com/modelcontextprotocol/python-sdk):

```python
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

server = StdioServerParameters(
    command="/absolute/path/to/arbisoft-scripts/venv/bin/python3",
    args=["/absolute/path/to/arbisoft-scripts/workstream_mcp/server.py"],
    env={"WORKSTREAM_TOKEN": "your_token_here"},
)

async with stdio_client(server) as (read, write):
    async with ClientSession(read, write) as session:
        await session.initialize()
        tools = await session.list_tools()              # discover the 25 tools
        result = await session.call_tool("get_leaves", {"year": 2026})
```

The same `command` / `args` plug into framework MCP adapters too — e.g.
LangChain / LangGraph, the OpenAI Agents SDK, or PydanticAI. Point the adapter
at the venv Python and `server.py`, feed the discovered tool list to your LLM,
and route tool calls back through the session. Authenticate by setting the
`WORKSTREAM_TOKEN` env var (the interactive browser flow is convenient in an
interactive client, but any client can supply the token directly).

### 3. Authenticate

**Interactive (Claude Code and other interactive clients):** say
"authenticate with workstream". A browser page opens with instructions to grab
your token. You only need to do this once — the token is stored at
`~/.workstream_credentials`.

**Token via environment variable (any client, including headless agents):**
set `WORKSTREAM_TOKEN` in the server's environment — via the `--env` flag
(Claude Code), the `env` block (JSON config), or `StdioServerParameters`
(custom flows), as shown above.

---

## Configuration

The server works out of the box with sensible defaults. To customize behavior,
create `~/.workstream_mcp.json` with any of these fields:

```json
{
  "idle_gap_minutes": 15,
  "api_timeout": 60,
  "auth_timeout": 300,
  "base_url": "https://erp.arbisoft.com",
  "credentials_path": "~/.workstream_credentials",
  "session_transcripts_dir": "~/.claude/projects"
}
```

Only include the fields you want to change — everything else uses defaults.

| Field | Default | What it does |
| --- | --- | --- |
| `idle_gap_minutes` | `10` | Gaps longer than this are excluded from active time in `estimate_session_time`. Increase if you work in bursts with pauses (e.g., 15-20 for developers who think between prompts). |
| `api_timeout` | `30` | HTTP request timeout in seconds for Workstream API calls. |
| `auth_timeout` | `300` | How long the browser auth flow waits for a token (seconds). |
| `base_url` | `https://erp.arbisoft.com` | Workstream ERP base URL. |
| `credentials_path` | `~/.workstream_credentials` | Where the auth token is stored. |
| `session_transcripts_dir` | `~/.claude/projects` | Directory containing session transcripts (JSONL files with timestamps). Defaults to Claude Code's location. Point to your tool's transcript directory if using Cursor, Windsurf, or another MCP client. |

Environment variables `WORKSTREAM_BASE_URL` and `WORKSTREAM_IDLE_GAP_MINUTES`
override the config file if set.

Use the `get_config` tool to check your active configuration:

> What's my current Workstream MCP config?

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
| `estimate_session_time(date)` | Estimate active working time from Claude Code transcripts |
| `get_config()` | Show active server configuration |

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

## How to make it better

This server is most useful when paired with other tools your agent can reach.
None of these are required, but each one removes guesswork and makes logging,
linking, and reporting more accurate.

- **Add a ticketing MCP** (Shortcut, Jira, Linear, Asana, …). With one
  connected, the agent can resolve ticket IDs from branch names, link the
  right ticket in each log entry, and estimate time on non-coding tasks
  (planning, design, reviews) from the ticket description instead of guessing.

- **Install a repository CLI** so the agent can discover the work you actually
  did that day, including reviews:
  - **GitHub — [`gh`](https://cli.github.com/):** authored PRs
    (`gh pr list --author @me`) and code reviews you submitted
    (`gh search prs --reviewed-by @me`).
  - **GitLab — [`glab`](https://gitlab.com/gitlab-org/cli):** merge requests
    and review activity.
  - Bitbucket, Gerrit, etc. — use the equivalent CLI or an MCP if one exists.

  The `add_daily_log` tool already knows how to use these when present; without
  them it falls back to asking you.

- **Point `session_transcripts_dir` at your client's transcript folder**
  (see [Configuration](#configuration)). `estimate_session_time` reads those
  JSONL transcripts to compute active working time. The default is Claude
  Code's `~/.claude/projects`; set it to Cursor's, Windsurf's, or your own
  agent's transcript directory so time estimates reflect your real sessions.

- **Tune `idle_gap_minutes`** to match how you work. Longer if you think in
  bursts with pauses between prompts; shorter if your sessions are continuous.

- **Add your own tools.** Each domain lives in its own module
  (`directory.py`, `leaves.py`, `expenses.py`, `logs.py`) and registers tools
  via `@mcp.tool()` on the shared `mcp` instance from `core.py`. To add a
  capability, create a module, decorate your functions, and import it in
  `server.py` — that import is all it takes to register the tools.

---

All endpoints use `Authorization: Token <WORKSTREAM_TOKEN>` header.
