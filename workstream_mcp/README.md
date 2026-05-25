# Workstream MCP Server

An MCP server that exposes Arbisoft's Workstream ERP (people directory, team
structure) as tools any MCP client (Claude Code, Claude Desktop) can call.

This is the **organogram-first** slice — read-only people and team tools. Daily
logs, leaves, and expenses can be added as separate tools later.

## Tools

| Tool | Side effect | What it does |
| --- | --- | --- |
| `find_employee(query, limit=10)` | read | Substring search on name or employee code → list of `{id, name, employee_code}` |
| `get_employee(person_id)` | read | Full profile: designation, email, dept, current/previous teams, tenure |
| `list_teams()` | read | All active teams as `{id, name}` |
| `find_team(query, limit=10)` | read | Substring search on team name |
| `get_team_tree(team_id)` | read | Nested team structure + overall lead |

## Setup

```bash
# from the repo root, with your existing venv activated
pip install -r requirements.txt
```

## Wire into Claude Code

```bash
claude mcp add workstream \
  --env WORKSTREAM_TOKEN=your_token_here \
  -- python /Users/ali.chishti/Documents/Projects/arbisoft-scripts/workstream_mcp/server.py
```

After restarting Claude Code, the tools appear as `mcp__workstream__*`.

## Try these prompts

> Who is Aamir Ayub and which teams is he on?

Claude chains `find_employee("Aamir Ayub")` → `get_employee(1597)`.

> Show me the AEE team structure and who leads it.

Claude chains `find_team("AEE")` → `get_team_tree(70)`.

> Find everyone in Product Management currently on the Edly team tree.

Claude chains `find_team("Edly")` → `get_team_tree(154)` and filters by designation.

## API endpoints used

| Endpoint | Tool |
| --- | --- |
| `GET /api/v1/core/people/list/all/` | `find_employee` |
| `GET /api/v1/core/person/{id}/basic-info` | `get_employee` |
| `GET /api/v1/teams/all-teams-list` | `list_teams`, `find_team` |
| `GET /api/v1/teams/team_tree_data/{id}/?subteam_id=-1` | `get_team_tree` |

Auth header: `Authorization: Token <WORKSTREAM_TOKEN>`.

## Notes & future improvements

- **No caching yet.** Every `find_employee` / `find_team` call refetches the
  full list. If Claude makes several lookups in a conversation, that's several
  HTTP calls. Easy to add a TTL cache when it matters.
- **Response cleaning.** `get_employee` and `get_team_tree` strip out heavy
  fields (S3 presigned URLs, avatars, logos) before returning, so the model's
  context doesn't get polluted with kilobytes of URL noise.
- **Adding more tools.** Daily logs, leaves, expenses, etc. can each be a new
  `@mcp.tool()` function in `server.py`. Split into multiple files (e.g.
  `tools_logs.py`) once `server.py` outgrows one screen.
