"""Workstream MCP server.

Exposes Arbisoft's Workstream ERP (people directory, team structures) as MCP
tools so Claude can answer org-chart questions in conversation.

Auth (two options):
  1. Interactive: call the ``authenticate`` tool — it opens a browser for
     Google login and stores the Workstream token at ``~/.workstream_credentials``.
  2. Manual: set WORKSTREAM_TOKEN in the environment.

Wire into Claude Code:
    claude mcp add workstream \\
      -- python /absolute/path/to/workstream_mcp/server.py
"""

from __future__ import annotations

import datetime
import html
import json
import mimetypes
import os
import pathlib
import re
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any
from urllib.parse import parse_qs, urlencode, urlparse

import requests
from mcp.server.fastmcp import FastMCP

CONFIG_PATH = pathlib.Path.home() / ".workstream_mcp.json"

DEFAULTS: dict[str, Any] = {
    "base_url": "https://erp.arbisoft.com",
    "api_timeout": 30,
    "auth_timeout": 300,
    "credentials_path": "~/.workstream_credentials",
    "session_transcripts_dir": "~/.claude/projects",
    "idle_gap_minutes": 10,
}


def _load_config() -> dict[str, Any]:
    cfg = dict(DEFAULTS)
    if CONFIG_PATH.exists():
        try:
            user = json.loads(CONFIG_PATH.read_text())
            cfg.update({k: v for k, v in user.items() if k in DEFAULTS})
        except (json.JSONDecodeError, OSError):
            pass
    env_base = os.environ.get("WORKSTREAM_BASE_URL")
    if env_base:
        cfg["base_url"] = env_base
    env_gap = os.environ.get("WORKSTREAM_IDLE_GAP_MINUTES")
    if env_gap:
        cfg["idle_gap_minutes"] = int(env_gap)
    return cfg


CONFIG = _load_config()

BASE_URL: str = CONFIG["base_url"]
TIMEOUT: int = CONFIG["api_timeout"]
CREDENTIALS_PATH = pathlib.Path(CONFIG["credentials_path"]).expanduser()
AUTH_TIMEOUT: int = CONFIG["auth_timeout"]

LOGIN_PAGE = """\
<!DOCTYPE html>
<html>
<head><title>Workstream Login</title>
<style>
  body {{ font-family: -apple-system, sans-serif; max-width: 620px; margin: 50px auto; padding: 20px; line-height: 1.6; }}
  h1 {{ margin-bottom: 24px; }}
  pre {{ background: #f4f4f4; padding: 12px; border-radius: 6px; cursor: pointer; overflow-x: auto; font-size: 13px; }}
  pre:hover {{ background: #e8e8e8; }}
  .step {{ margin: 12px 0; }}
  #status {{ font-size: 18px; margin-top: 24px; padding: 16px; border-radius: 8px; }}
  .waiting {{ background: #fff3cd; }}
  .done {{ background: #d4edda; }}
  .copy-hint {{ color: #888; font-size: 12px; margin-top: 4px; }}
</style>
</head>
<body>
<h1>Workstream Login</h1>
<div class="step"><b>Step 1:</b> <a href="https://erp.arbisoft.com/login" target="_blank">Open Workstream login</a> (new tab) and sign in with Google.</div>
<div class="step"><b>Step 2:</b> After you're logged in, press <b>F12</b> (or Cmd+Option+J on Mac) to open DevTools, go to the <b>Console</b> tab, paste the command below, and press Enter:</div>
<pre id="snippet" onclick="copy()">{snippet}</pre>
<p class="copy-hint" id="copyHint">Click to copy</p>
<div id="status" class="waiting">Waiting for token...</div>
<script>
function copy() {{
  navigator.clipboard.writeText(document.getElementById('snippet').textContent);
  document.getElementById('copyHint').textContent = 'Copied!';
  setTimeout(() => document.getElementById('copyHint').textContent = 'Click to copy', 2000);
}}
setInterval(() => {{
  fetch('/status').then(r => r.json()).then(d => {{
    if (d.done) {{
      document.getElementById('status').className = 'done';
      document.getElementById('status').textContent = 'Login successful! You can close this tab.';
    }}
  }}).catch(() => {{}});
}}, 1500);
</script>
</body>
</html>
"""

EMP_CODE_RE = re.compile(r"\s*-\s*(\d{4,})\s*$")
HTML_TAG_RE = re.compile(r"<[^>]+>")

# Workstream encodes the year as a 1-indexed offset from 2015
# (2026 -> 11, 2025 -> 10, 2024 -> 9, ...).
YEAR_EPOCH = 2015

WEEKDAY_ABBR = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]

EXPENSE_TYPES = {
    1: "Medical",
    2: "Food",
    3: "Travel",
    4: "Fee",
    5: "Fitness",
    7: "Miscellaneous",
    8: "Internet",
    9: "Chair",
    10: "Gift",
    11: "Work From Home",
}

EXPENSE_STATUSES = {
    1: "pending",
    2: "in_progress",
    3: "reimbursed",
    4: "disapproved",
    5: "draft",
}

MEDICAL_CLAIMED_FOR = {
    1: "Self",
    2: "Parent",
    3: "Spouse",
    4: "Children",
}

MEDICAL_PURPOSES = {
    1: "OPD",
    2: "Hospitalization",
    3: "Glasses",
    4: "Medical Equipment",
}

# Service details are scoped to a medical_purpose:
#   OPD (1): 1, 2, 3, 4, 5, 8
#   Hospitalization (2): 6, 7
MEDICAL_SERVICE_DETAILS = {
    1: "Prescribed Chronic Diseases Medicine",
    2: "Dental Procedure",
    3: "ENT",
    4: "Skin Treatment",
    5: "Therapy Session",
    6: "Maternity",
    7: "Surgery & Procedure",
    8: "Other",
}

FOOD_PURPOSES = {
    1: "Quarterly Lunch",
    2: "Late Sitting",
    3: "Client Sponsored Lunch",
}

TRAVEL_PURPOSES = {
    1: "Recreational Trip",
    2: "Official Trip",
    3: "Miscellaneous",
}

FEE_PURPOSES = {
    1: "Training/Online Course",
    2: "Certification",
    3: "Exam",
}

GIFT_PURPOSES = {
    1: "Work Anniversary",
    2: "Birthday",
}

DETAIL_ENUMS = {
    "medical_claimed_for": MEDICAL_CLAIMED_FOR,
    "medical_purpose": MEDICAL_PURPOSES,
    "medical_service_detail": MEDICAL_SERVICE_DETAILS,
    "travel_purpose": TRAVEL_PURPOSES,
    "food_purpose": FOOD_PURPOSES,
    "fee_purpose": FEE_PURPOSES,
    "gift_purpose": GIFT_PURPOSES,
}


def _load_token() -> str | None:
    if CREDENTIALS_PATH.exists():
        try:
            data = json.loads(CREDENTIALS_PATH.read_text())
            return data.get("token")
        except (json.JSONDecodeError, OSError):
            pass
    return os.environ.get("WORKSTREAM_TOKEN")


def _save_token(token: str) -> None:
    CREDENTIALS_PATH.write_text(json.dumps({"token": token}))
    CREDENTIALS_PATH.chmod(0o600)


def _headers() -> dict[str, str]:
    token = _load_token()
    if not token:
        raise RuntimeError(
            "Not authenticated. Call the 'authenticate' tool first, "
            "or set WORKSTREAM_TOKEN in the environment."
        )
    return {"Authorization": f"Token {token}"}


def _raise_with_body(resp: requests.Response) -> None:
    if resp.ok:
        return
    body = resp.text or ""
    if len(body) > 2000:
        body = body[:2000] + "...[truncated]"
    raise requests.HTTPError(
        f"{resp.status_code} {resp.reason} for {resp.request.method} {resp.url} :: {body}",
        response=resp,
    )


def _get(path: str) -> Any:
    resp = requests.get(f"{BASE_URL}{path}", headers=_headers(), timeout=TIMEOUT)
    _raise_with_body(resp)
    return resp.json()


def _post(path: str, payload: dict[str, Any]) -> Any:
    resp = requests.post(
        f"{BASE_URL}{path}",
        headers={**_headers(), "Content-Type": "application/json"},
        json=payload,
        timeout=TIMEOUT,
    )
    _raise_with_body(resp)
    if not resp.text:
        return {}
    try:
        return resp.json()
    except ValueError:
        return {"raw": resp.text}


def _patch(path: str, payload: dict[str, Any]) -> Any:
    resp = requests.patch(
        f"{BASE_URL}{path}",
        headers={**_headers(), "Content-Type": "application/json"},
        json=payload,
        timeout=TIMEOUT,
    )
    _raise_with_body(resp)
    if not resp.text:
        return {}
    try:
        return resp.json()
    except ValueError:
        return {"raw": resp.text}


def _delete(path: str) -> Any:
    resp = requests.delete(f"{BASE_URL}{path}", headers=_headers(), timeout=TIMEOUT)
    _raise_with_body(resp)
    if not resp.text:
        return {}
    try:
        return resp.json()
    except ValueError:
        return {"raw": resp.text}


def _upload_attachments(paths: list[str]) -> list[dict[str, Any]]:
    if not paths:
        return []
    files: list[tuple[str, tuple[str, Any, str]]] = []
    opened = []
    try:
        for i, p in enumerate(paths):
            mime, _ = mimetypes.guess_type(p)
            f = open(p, "rb")
            opened.append(f)
            files.append(
                (
                    f"file_{i}",
                    (os.path.basename(p), f, mime or "application/octet-stream"),
                )
            )
        resp = requests.post(
            f"{BASE_URL}/api/v1/core/upload-attachments/",
            headers=_headers(),
            files=files,
            timeout=TIMEOUT,
        )
        _raise_with_body(resp)
        return resp.json()
    finally:
        for f in opened:
            f.close()


def _split_name_and_code(full_name: str) -> tuple[str, str | None]:
    """'Aamir Ayub - 000971' -> ('Aamir Ayub', '000971')."""
    m = EMP_CODE_RE.search(full_name)
    if not m:
        return full_name.strip(), None
    return full_name[: m.start()].strip(), m.group(1)


def _strip_html(text: str | None) -> str:
    if not text:
        return ""
    return html.unescape(HTML_TAG_RE.sub("", text)).strip()


EXPENSE_DETAIL_KEYS = (
    "travel_purpose",
    "food_purpose",
    "fee_purpose",
    "gift_purpose",
    "number_of_children",
    "medical_claimed_for",
    "medical_service_detail",
    "medical_purpose",
    "person_training",
)


def _expand_details(raw: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key in EXPENSE_DETAIL_KEYS:
        value = raw.get(key)
        if value is None:
            continue
        out[key] = value
        enum = DETAIL_ENUMS.get(key)
        if enum is not None and value in enum:
            out[f"{key}_name"] = enum[value]
    return out


mcp = FastMCP("workstream")


@mcp.tool()
def get_config() -> dict[str, Any]:
    """Show the current MCP server configuration.

    The server reads config from `~/.workstream_mcp.json` on startup.
    Any field not present in the file uses the default value. Environment
    variables `WORKSTREAM_BASE_URL` and `WORKSTREAM_IDLE_GAP_MINUTES`
    override the config file.

    Configurable fields:
        - `base_url`: Workstream ERP URL. Default "https://erp.arbisoft.com".
        - `api_timeout`: HTTP request timeout in seconds. Default 30.
        - `auth_timeout`: Browser auth flow timeout in seconds. Default 300.
        - `credentials_path`: Where to store the auth token. Default "~/.workstream_credentials".
        - `session_transcripts_dir`: Directory containing session transcripts
          (JSONL files with timestamps). Defaults to "~/.claude/projects"
          (Claude Code). Point this to your tool's transcript directory if
          using a different MCP client (e.g., Cursor, Windsurf).
        - `idle_gap_minutes`: Gaps longer than this (in minutes) are excluded
          from active time in `estimate_session_time`. Default 10. Increase
          this if you work in longer bursts with pauses between interactions.

    Returns the active config (merged defaults + user overrides + env vars).
    """
    return {
        "config_path": str(CONFIG_PATH),
        "config_file_exists": CONFIG_PATH.exists(),
        "active_config": CONFIG,
        "defaults": DEFAULTS,
    }


@mcp.tool()
def authenticate(token: str | None = None) -> str:
    """Log in to Workstream.

    Two modes:
      1. Pass a token directly:  authenticate(token="abc123")
         Stores it and you're done.
      2. Call with no arguments:  authenticate()
         Opens a local page in your browser with step-by-step instructions.
         Follow the steps — the token is captured automatically.
    """
    if token:
        _save_token(token)
        return f"Token stored at {CREDENTIALS_PATH}. You're authenticated."

    captured_token: str | None = None

    class _Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            nonlocal captured_token
            parsed = urlparse(self.path)

            if parsed.path == "/token":
                qs = parse_qs(parsed.query)
                captured_token = (qs.get("t") or [None])[0]
                self.send_response(200)
                self.send_header("Access-Control-Allow-Origin", "https://erp.arbisoft.com")
                self.send_header("Content-Type", "text/plain")
                self.end_headers()
                self.wfile.write(b"ok")
                return

            if parsed.path == "/status":
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps({"done": captured_token is not None}).encode())
                return

            if parsed.path in ("/", "/login"):
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.end_headers()
                self.wfile.write(page_html.encode())
                return

            self.send_response(404)
            self.end_headers()

        def log_message(self, *_args: Any) -> None:
            pass

    server = HTTPServer(("127.0.0.1", 0), _Handler)
    port = server.server_address[1]

    snippet = (
        f"fetch('http://127.0.0.1:{port}/token?t='+localStorage.getItem('token'))"
    )
    page_html = LOGIN_PAGE.format(snippet=snippet)

    webbrowser.open(f"http://127.0.0.1:{port}/login")

    server.timeout = AUTH_TIMEOUT
    while not captured_token:
        server.handle_request()
        if captured_token:
            break
    server.server_close()

    if not captured_token:
        return "Timed out. Try again or pass the token directly: authenticate(token='...')"

    _save_token(captured_token)
    return f"Authenticated! Token stored at {CREDENTIALS_PATH}"


@mcp.tool()
def logout() -> str:
    """Log out by removing stored Workstream credentials."""
    if CREDENTIALS_PATH.exists():
        CREDENTIALS_PATH.unlink()
        return "Logged out. Credentials removed."
    return "No stored credentials found."


@mcp.tool()
def find_employee(query: str, limit: int = 10) -> list[dict[str, Any]]:
    """Search employees by name or employee code (case-insensitive substring).

    Returns up to `limit` matches as `{id, name, employee_code}`. Pass the `id`
    to `get_employee` for the full profile.
    """
    needle = query.strip().lower()
    if not needle:
        return []
    people = _get("/api/v1/core/people/list/all/")
    matches: list[dict[str, Any]] = []
    for p in people:
        name, code = _split_name_and_code(p["full_name"])
        if needle in name.lower() or (code and needle in code):
            matches.append({"id": p["id"], "name": name, "employee_code": code})
            if len(matches) >= limit:
                break
    return matches


@mcp.tool()
def get_employee(person_id: int) -> dict[str, Any]:
    """Fetch a full employee profile: designation, email, department, current
    and previous teams (with tenure), total/org experience."""
    raw = _get(f"/api/v1/core/person/{person_id}/basic-info/")

    def _team_summary(t: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": t.get("id"),
            "name": t.get("name"),
            "root_name": t.get("root_name"),
            "duration": t.get("duration"),
            "tenure": t.get("tenure"),
        }

    return {
        "name": raw.get("name"),
        "employee_code": raw.get("person_id"),
        "designation": raw.get("designation"),
        "email": raw.get("email"),
        "phone": raw.get("number"),
        "department": raw.get("department"),
        "total_experience": raw.get("total_experience"),
        "organization_experience": raw.get("organization_experience"),
        "is_new_joiner": raw.get("is_new_joiner"),
        "current_teams": [_team_summary(t) for t in raw.get("teams", [])],
        "previous_teams": [_team_summary(t) for t in raw.get("previous_teams", [])],
        "skills": raw.get("skills", []),
    }


@mcp.tool()
def list_teams() -> list[dict[str, Any]]:
    """List all active teams in the company as `{id, name}`. Excludes teams
    with an end_date (disbanded). Use `find_team` for substring search."""
    data = _get("/api/v1/teams/all-teams-list/")
    return [
        {"id": t["id"], "name": t["name"]}
        for t in data.get("teams", [])
        if not t.get("end_date")
    ]


@mcp.tool()
def find_team(query: str, limit: int = 10) -> list[dict[str, Any]]:
    """Find teams by name (case-insensitive substring). Returns `{id, name}`."""
    needle = query.strip().lower()
    if not needle:
        return []
    data = _get("/api/v1/teams/all-teams-list/")
    matches: list[dict[str, Any]] = []
    for t in data.get("teams", []):
        if t.get("end_date"):
            continue
        if needle in t["name"].lower():
            matches.append({"id": t["id"], "name": t["name"]})
            if len(matches) >= limit:
                break
    return matches


@mcp.tool()
def get_team_tree(team_id: int) -> dict[str, Any]:
    """Get the org structure of a team: subteams, members, designations, leads.

    Returns a nested tree where each node is either a subteam (with `children`)
    or a person. Also returns the team's `overall_lead`.
    """
    raw = _get(f"/api/v1/teams/team_tree_data/{team_id}/?subteam_id=-1")

    def _clean(node: dict[str, Any]) -> dict[str, Any]:
        if node.get("type") == 1:
            return {
                "kind": "person",
                "id": node.get("id"),
                "employee_code": node.get("uid"),
                "name": node.get("name"),
                "designation": node.get("designation"),
                "is_lead": node.get("is_lead", False),
                "tenure": node.get("tenure"),
            }
        return {
            "kind": "team",
            "id": node.get("uid"),
            "name": node.get("name"),
            "team_strength": node.get("team_strength"),
            "children": [_clean(c) for c in node.get("children", [])],
        }

    lead = raw.get("overall_lead") or None
    return {
        "id": raw.get("id"),
        "name": raw.get("name"),
        "overall_lead": {
            "id": lead.get("id"),
            "name": lead.get("name"),
            "designation": lead.get("designation"),
            "tenure": lead.get("tenure"),
        } if lead else None,
        "structure": [_clean(n) for n in raw.get("structure", [])],
    }


@mcp.tool()
def get_leaves(year: int | None = None) -> dict[str, Any]:
    """Get the authenticated user's leave summary for a fiscal year.

    Args:
        year: Calendar year (e.g., 2026). Defaults to the current year.

    Returns:
        - `year`, `fiscal_year_range`
        - `leaves`: applied / taken leaves with HTML stripped from `reason`.
          Status codes observed: 1 = pending, 2 = approved.
        - `balances`: per-leave-type allowance, filtered to types visible to
          the user (e.g., Casual, Sick, Annual, Compensatory, Unpaid).
          `count` is the yearly allowance (-1 = unlimited).
    """
    if year is None:
        year = datetime.date.today().year
    selected_year = year - YEAR_EPOCH
    raw = _get(f"/api/v1/leaves/leave_summary/get/?selected_year={selected_year}")

    visible = raw.get("visible", {}) or {}

    def _vis_key(name: str) -> str:
        return name.lower().replace(" ", "_")

    balances = [
        {
            "id": lt["id"],
            "name": lt["name"],
            "allowed": lt.get("allowed"),
            "count": lt.get("count"),
            "max_consecutive": lt.get("max_consecutive_leaves_allowed"),
            "half_day_allowed": lt.get("is_half_day_allowed"),
            "is_unpaid": lt.get("is_unpaid_leave"),
            "is_encashable": lt.get("is_encashable"),
        }
        for lt in raw.get("leave_types", [])
        if visible.get(_vis_key(lt.get("name", "")), False)
    ]

    leaves = [
        {
            "id": l["id"],
            "start": l.get("start"),
            "end": l.get("end"),
            "type": l.get("type_name"),
            "type_id": l.get("type"),
            "leave_days": l.get("leave_days"),
            "half_day": l.get("half_day"),
            "half_type": l.get("half_type"),
            "status": l.get("status"),
            "is_advance_leave": l.get("is_advance_leave"),
            "reason": _strip_html(l.get("reason")),
        }
        for l in raw.get("person_leaves", [])
    ]

    return {
        "year": year,
        "fiscal_year_range": raw.get("fiscal_year_range"),
        "leaves": leaves,
        "balances": balances,
    }


@mcp.tool()
def apply_leave(
    leave_type: int,
    start: str,
    end: str | None = None,
    reason: str = "",
    half_day: bool = False,
    half_type: int | None = None,
) -> dict[str, Any]:
    """Submit a new leave request for the authenticated user.

    Args:
        leave_type: Leave type id (the API's `type` field).
            Common ids: 1=Casual, 2=Sick, 3=Annual, 6=Unpaid, 7=Compensatory.
            Call `get_leaves` first to confirm available types and balances.
        start: Start date "YYYY-MM-DD".
        end: End date "YYYY-MM-DD". Defaults to `start` (single-day leave).
        reason: Reason for the leave. If plain text (no HTML tags), it is
            auto-wrapped in `<p>...</p>` to match the Workstream UI format.
        half_day: True when applying for a half day.
        half_type: 1 = first half, 2 = second half. Required when `half_day`
            is True; ignored otherwise.

    Returns the raw server response from Workstream.
    """
    if end is None:
        end = start
    if reason and "<" not in reason:
        reason = f"<p>{reason}</p>"
    payload = {
        "type": leave_type,
        "start": start,
        "end": end,
        "reason": reason,
        "half_day": half_day,
        "half_type": half_type,
    }
    return _post("/api/v1/leaves/request/apply/", payload)


@mcp.tool()
def get_expense_limits(year: int | None = None) -> dict[str, Any]:
    """Get the user's expense limits and amounts availed for a calendar year.

    Args:
        year: Calendar year (e.g., 2026). Defaults to the current year.

    Returns a list of `{expense_type, entitled_limit, availed, remaining,
    is_open, is_once_lifetime}`. When `is_open=True` and `entitled_limit=0`,
    the category has no preset cap. `remaining` is computed only when
    `entitled_limit > 0`.
    """
    if year is None:
        year = datetime.date.today().year
    raw = _get(f"/api/v1/expenses/limits-and-availed/?year={year}")
    items = []
    for it in raw:
        availed = it.get("availed") or 0
        limit = it.get("entitled_limit") or 0
        remaining = (limit - availed) if limit and limit > 0 else None
        etype = it.get("expense_type")
        items.append({
            "expense_type": etype,
            "expense_type_name": EXPENSE_TYPES.get(etype),
            "entitled_limit": it.get("entitled_limit"),
            "availed": it.get("availed"),
            "remaining": remaining,
            "is_open": it.get("is_open"),
            "is_once_lifetime": it.get("is_once_lifetime"),
        })
    return {"year": year, "limits": items}


@mcp.tool()
def get_expenses(
    from_date: str | None = None,
    to_date: str | None = None,
    limit: int = 20,
    offset: int = 0,
) -> dict[str, Any]:
    """List the authenticated user's expense claims in a date range.

    Args:
        from_date: Start date "YYYY-MM-DD". Defaults to Jan 1 of current year.
        to_date: End date "YYYY-MM-DD". Defaults to Dec 31 of current year.
        limit: Page size. Default 20.
        offset: Pagination offset. Default 0.

    Returns:
        - `count`: status bucket totals (pending, in_progress, reimbursed,
          disapproved, draft, total).
        - `expenses`: cleaned claim list with HTML stripped from `comments`.
          Type-specific fields (medical_*, gift_purpose, etc.) are grouped
          under `details` and included only when non-null.
          Status codes observed: 1 = pending, 2 = in_progress, 3 = reimbursed.
        - `next_offset`: next-page offset if more results exist, else None.
    """
    if from_date is None or to_date is None:
        year = datetime.date.today().year
        from_date = from_date or f"{year}-01-01"
        to_date = to_date or f"{year}-12-31"
    raw = _get(
        "/api/v1/expenses/person_expense/"
        f"?from_date={from_date}&to_date={to_date}&limit={limit}&offset={offset}"
    )

    expenses = []
    for r in raw.get("results", []):
        details = _expand_details(r)
        etype = r.get("expense_type")
        status = r.get("status")
        item: dict[str, Any] = {
            "id": r.get("id"),
            "title": r.get("title"),
            "description": r.get("description"),
            "expense_type": etype,
            "expense_type_name": EXPENSE_TYPES.get(etype),
            "expense_date": r.get("expense_date"),
            "applied_date": r.get("expense_applied_date"),
            "completion_date": r.get("completion_date"),
            "expense_month": r.get("expense_month"),
            "status": status,
            "status_name": EXPENSE_STATUSES.get(status),
            "amount_claimed": r.get("amount_claimed"),
            "amount_paid": r.get("amount_paid"),
            "comments": _strip_html(r.get("comments")),
            "rejection_reason": r.get("rejection_reason"),
        }
        if details:
            item["details"] = details
        expenses.append(item)

    next_offset = offset + limit if raw.get("next") else None

    return {
        "count": raw.get("count"),
        "expenses": expenses,
        "next_offset": next_offset,
    }


@mcp.tool()
def get_expense(expense_id: int) -> dict[str, Any]:
    """Get full details of a single expense claim.

    Compared to `get_expenses` list entries, this also returns:
        - `attachments`: receipts/proofs as `{id, name, url}` (S3 signed URLs).
        - `limits`: type-specific sub-limits (e.g., for medical:
          opd, hospitalization, glasses, medical_equipment).
        - `training_name`, `training_amount`: populated only for training
          expenses (omitted when null).

    Status codes observed: 1 = pending, 2 = in_progress, 3 = reimbursed.
    """
    raw = _get(f"/api/v1/expenses/person_expense/{expense_id}/")
    details = _expand_details(raw)
    etype = raw.get("expense_type")
    status = raw.get("status")

    item: dict[str, Any] = {
        "id": raw.get("id"),
        "title": raw.get("title"),
        "description": raw.get("description"),
        "expense_type": etype,
        "expense_type_name": EXPENSE_TYPES.get(etype),
        "expense_date": raw.get("expense_date"),
        "expense_month": raw.get("expense_month"),
        "completion_date": raw.get("completion_date"),
        "status": status,
        "status_name": EXPENSE_STATUSES.get(status),
        "amount_claimed": raw.get("amount_claimed"),
        "amount_paid": raw.get("amount_paid"),
        "comments": _strip_html(raw.get("comments")),
        "rejection_reason": raw.get("rejection_reason"),
        "attachments": [
            {"id": a.get("id"), "name": a.get("name"), "url": a.get("attachment")}
            for a in (raw.get("attachments") or [])
        ],
        "limits": raw.get("limits"),
        "people": raw.get("people") or [],
    }
    if raw.get("training_name") is not None:
        item["training_name"] = raw.get("training_name")
    if raw.get("training_amount") is not None:
        item["training_amount"] = raw.get("training_amount")
    if details:
        item["details"] = details
    return item


@mcp.tool()
def upload_attachment(paths: list[str]) -> list[dict[str, Any]]:
    """Upload local files as temporary attachments (e.g., expense receipts).

    The returned dicts can be passed into `apply_expense` as `attachments`.
    Alternatively, pass file paths to `apply_expense` directly via
    `attachment_paths` to upload and submit in one call.

    Args:
        paths: Absolute local file paths (images, PDFs, etc.).

    Returns:
        List of `{attachment, file_path, name}` dicts, one per file.
        `attachment` is a temporary signed S3 URL; `file_path` is the
        S3 key the server uses to attach the file to the claim.
    """
    return _upload_attachments(paths)


@mcp.tool()
def apply_expense(
    expense_type: int,
    amount_claimed: int,
    attachment_paths: list[str] | None = None,
    attachments: list[dict[str, Any]] | None = None,
    comments: str = "",
    status: int = 1,
    expense_month: str | None = None,
    medical_claimed_for: int | None = None,
    medical_purpose: int | None = None,
    medical_service_detail: int | None = None,
    gift_purpose: int | None = None,
    food_purpose: int | None = None,
    travel_purpose: int | None = None,
    fee_purpose: int | None = None,
    number_of_children: int | None = None,
    person_training: int | None = None,
) -> dict[str, Any]:
    """Submit a new expense claim. Returns `{expense_id}` on success.

    Args:
        expense_type: 1=Medical, 2=Food, 3=Travel, 4=Fee, 5=Fitness,
            7=Miscellaneous, 8=Internet, 9=Chair, 10=Gift, 11=Work From Home.
        amount_claimed: PKR amount claimed.
        attachment_paths: Local file paths to upload as receipts. Convenience
            shortcut; equivalent to calling `upload_attachment` first.
            If a SINGLE expense has more than 10 image attachments, first
            combine them into collages (multiple images tiled into one image)
            so that 10 or fewer files are uploaded for that expense. This
            limit is per-expense: do NOT start collaging just because many
            attachments were provided across several expenses — only collage
            when one expense on its own exceeds 10 images. Non-image files
            (e.g. PDFs) are not collaged.
        attachments: Pre-uploaded attachment dicts (from `upload_attachment`).
            If both `attachment_paths` and `attachments` are given, both are
            sent.
        comments: Free-text comment. Auto-wrapped in `<p>...</p>` if plain text.
        status: 1 = submit (default), 5 = save as draft.
        expense_month: "YYYY-MM-DD" (last day of the month).
            Required for Internet (8) and Work From Home (11).

        Type-specific fields (set only the ones that apply to the type):
        medical_claimed_for: 1=Self, 2=Parent, 3=Spouse, 4=Children.
            Required for Medical (1).
        medical_purpose: 1=OPD, 2=Hospitalization, 3=Glasses,
            4=Medical Equipment. Required for Medical (1).
        medical_service_detail: 1=Prescribed Chronic Diseases Medicine,
            2=Dental Procedure, 3=ENT, 4=Skin Treatment, 5=Therapy Session,
            6=Maternity, 7=Surgery & Procedure, 8=Other. Required for Medical.
            Note: details 1-5,8 are scoped to purpose=OPD; 6-7 to
            purpose=Hospitalization.
        gift_purpose: 1=Work Anniversary, 2=Birthday. Required for Gift (10).
        food_purpose: 1=Quarterly Lunch, 2=Late Sitting,
            3=Client Sponsored Lunch. Required for Food (2).
        travel_purpose: 1=Recreational Trip, 2=Official Trip,
            3=Miscellaneous. Required for Travel (3).
        fee_purpose: 1=Training/Online Course, 2=Certification, 3=Exam.
            Required for Fee (4).
    """
    if comments and "<" not in comments:
        comments = f"<p>{comments}</p>"

    merged: list[dict[str, Any]] = []
    if attachment_paths:
        merged.extend(_upload_attachments(attachment_paths))
    if attachments:
        merged.extend(attachments)

    payload: dict[str, Any] = {
        "expense_type": expense_type,
        "amount_claimed": amount_claimed,
        "status": status,
        "comments": comments,
        "attachments": merged,
    }
    for key, value in (
        ("expense_month", expense_month),
        ("medical_claimed_for", medical_claimed_for),
        ("medical_purpose", medical_purpose),
        ("medical_service_detail", medical_service_detail),
        ("gift_purpose", gift_purpose),
        ("food_purpose", food_purpose),
        ("travel_purpose", travel_purpose),
        ("fee_purpose", fee_purpose),
        ("number_of_children", number_of_children),
        ("person_training", person_training),
    ):
        if value is not None:
            payload[key] = value

    return _post("/api/v1/expenses/person_expense/", payload)


@mcp.tool()
def delete_expense(expense_id: int) -> dict[str, Any]:
    """Delete an expense claim.

    Args:
        expense_id: Claim id (from `get_expenses` -> `expenses[].id`, or
            returned by `apply_expense` as `expense_id`).
    """
    return _delete(f"/api/v1/expenses/person_expense/{expense_id}/")


@mcp.tool()
def cancel_leave(leave_id: int, reason: str = "") -> dict[str, Any]:
    """Cancel a previously applied leave request.

    Args:
        leave_id: The leave id (from `get_leaves` -> `leaves[].id`).
        reason: Why the leave is being cancelled. Auto-wrapped in
            `<p>...</p>` if plain text, matching the Workstream UI format.

    Returns the raw server response.
    """
    if reason and "<" not in reason:
        reason = f"<p>{reason}</p>"
    return _post("/api/v1/leaves/delete_leave/", {"id": leave_id, "reason": reason})


@mcp.tool()
def get_calendar_events(
    start: str,
    end: str | None = None,
) -> list[dict[str, Any]]:
    """Get Google Calendar events for a date range from Workstream.

    Workstream syncs with the user's Google Calendar. This is useful for
    auto-filling daily logs based on actual meetings and events.

    Args:
        start: Start date "YYYY-MM-DD".
        end: End date "YYYY-MM-DD". Defaults to `start` (single day).

    Returns a list of events with `{summary, start_time, end_time, id,
    duration_minutes}`, sorted by start time. All-day or multi-day events
    (e.g., "Out of office") are included but marked with `all_day=True`.
    """
    if end is None:
        end = start
    raw = _get(f"/api/v1/calendar/events/?start={start}&end={end}")

    events: list[dict[str, Any]] = []
    for person in raw:
        for ev in person.get("events", []):
            start_t = ev.get("start_time", "")
            end_t = ev.get("end_time", "")
            duration = None
            all_day = False
            try:
                s = datetime.datetime.fromisoformat(start_t)
                e = datetime.datetime.fromisoformat(end_t)
                duration = int((e - s).total_seconds() / 60)
                if duration >= 1440:
                    all_day = True
            except (ValueError, TypeError):
                pass
            events.append({
                "id": ev.get("id"),
                "summary": ev.get("summary"),
                "start_time": start_t,
                "end_time": end_t,
                "duration_minutes": duration,
                "all_day": all_day,
            })

    return events


@mcp.tool()
def get_log_labels() -> list[dict[str, Any]]:
    """Get all available labels for daily log entries.

    Returns a list of `{id, name, visible_in_other_logs}`. Labels marked
    `visible_in_other_logs=True` can be used in the "Other Tasks" project;
    the rest are only valid for team-specific projects.

    Common labels: Coding (34), Code Review (35), Meeting (37), Testing (39),
    Debugging (40), Training/Learning (41), Documentation (42), R&D (44),
    Interviewing (49), Deployment (60), Other (66).
    """
    raw = _get("/api/v1/project-logs/person/logs-labels-list/")
    return [
        {
            "id": lb["id"],
            "name": lb["name"],
            "visible_in_other_logs": lb.get("visible_in_other_logs", False),
        }
        for lb in raw
    ]


@mcp.tool()
def get_weekly_log_list(year: int | None = None) -> dict[str, Any]:
    """List all weekly logs for a year, grouped by month.

    Args:
        year: Calendar year (e.g., 2026). Defaults to the current year.

    Returns:
        - `year`
        - `weeks`: flat list of `{id, week_starting, week_ending, year,
          is_completed, calculated_total_hours, description}`, newest first.
          Pass `id` to `get_weekly_log` to fetch the full week.
    """
    if year is None:
        year = datetime.date.today().year
    raw = _get(f"/api/v1/project-logs/person/list/?year={year}")

    weeks: list[dict[str, Any]] = []
    for group in raw.get("person_week_logs", []):
        for wl in group.get("months_log", []):
            weeks.append({
                "id": wl["id"],
                "week_starting": wl.get("week_starting"),
                "week_ending": wl.get("week_ending"),
                "year": wl.get("year"),
                "is_completed": wl.get("is_completed"),
                "is_disabled": wl.get("is_disabled"),
                "calculated_total_hours": wl.get("calculated_total_hours"),
                "description": wl.get("description"),
            })
    return {"year": year, "weeks": weeks}


@mcp.tool()
def get_weekly_log(week_log_id: int | None = None, date: str | None = None) -> dict[str, Any]:
    """Get a weekly log with all projects, tasks, holidays, and leaves.

    Args:
        week_log_id: The week log id (from `get_weekly_log_list`).
        date: Alternative to week_log_id — a date string "YYYY-MM-DD".
            The week containing that date is returned. If both are given,
            week_log_id takes precedence.

    Returns the full week structure including:
        - `projects`: each with `tasks` (description, hours per day, labels).
        - `holidays`, `leaves`: days off during the week.
        - `total_logged_time`: aggregated hours for the week.
    """
    if week_log_id is None and date is None:
        date = datetime.date.today().isoformat()

    if week_log_id is None:
        target = datetime.date.fromisoformat(date)
        year_data = _get(f"/api/v1/project-logs/person/list/?year={target.year}")
        for group in year_data.get("person_week_logs", []):
            for wl in group.get("months_log", []):
                wl_year = wl.get("year", target.year)
                ws = wl.get("week_starting", "")
                we = wl.get("week_ending", "")
                try:
                    start = datetime.datetime.strptime(
                        f"{ws}, {wl_year}", "%a, %b %d, %Y"
                    ).date()
                except ValueError:
                    start = datetime.datetime.strptime(
                        f"{ws} {wl_year}", "%a, %b %d %Y"
                    ).date()
                try:
                    end = datetime.datetime.strptime(
                        f"{we}, {wl_year}", "%a, %b %d, %Y"
                    ).date()
                except ValueError:
                    end = datetime.datetime.strptime(
                        f"{we} {wl_year}", "%a, %b %d %Y"
                    ).date()
                if start <= target <= end:
                    week_log_id = wl["id"]
                    break
            if week_log_id is not None:
                break
        if week_log_id is None:
            raise ValueError(f"No weekly log found containing {date}")

    raw = _get(f"/api/v1/project-logs/person/get/{week_log_id}/")

    projects = []
    for proj in raw.get("projects", []):
        tasks = []
        for task in proj.get("tasks", []):
            days = []
            for day in task.get("days", []):
                d: dict[str, Any] = {
                    "date": day.get("date"),
                    "week_day": day.get("week_day"),
                    "hours": day.get("logged_time", {}).get("hours", 0),
                    "minutes": day.get("logged_time", {}).get("minutes", 0),
                    "is_work_from_home": day.get("is_work_from_home", False),
                }
                if day.get("label_option"):
                    d["label"] = day["label_option"].get("value")
                    d["label_name"] = day["label_option"].get("label")
                days.append(d)
            tasks.append({
                "id": task.get("id"),
                "description": task.get("description", ""),
                "total_hours": task.get("total_hours"),
                "days": days,
            })
        projects.append({
            "id": proj["id"],
            "team": proj.get("team"),
            "subteam": proj.get("subteam"),
            "mandatory_description": proj.get("mandatory_description"),
            "mandatory_label": proj.get("mandatory_label"),
            "is_day_wise": proj.get("is_day_wise"),
            "tasks": tasks,
        })

    return {
        "id": raw.get("id"),
        "person_name": raw.get("person_name"),
        "week_starting": raw.get("week_starting"),
        "week_ending": raw.get("week_ending"),
        "year": raw.get("year"),
        "is_completed": raw.get("is_completed"),
        "is_disabled": raw.get("is_disabled"),
        "total_logged_time": raw.get("total_logged_time"),
        "holidays": raw.get("holidays", []),
        "leaves": raw.get("leaves", []),
        "projects": projects,
    }


@mcp.tool()
def add_daily_log(
    date: str,
    hours: int,
    minutes: int = 0,
    label: int | None = None,
    description: str = "",
    project_index: int = 0,
    is_work_from_home: bool = False,
    week_log_id: int | None = None,
) -> dict[str, Any]:
    """Add a task entry to a daily log and save the week.

    IMPORTANT — follow these guidelines when logging work:

    1. ALWAYS call `get_calendar_events` for the target date first. Add
       relevant events (meetings, standups, 1:1s, interviews, check-ins,
       syncs, training sessions, demos) as separate log entries. Skip
       "Out of office", all-day events, and personal calendar blocks.

    2. Descriptions must include links when possible:
       - PR links: use `gh pr view <number>` or `gh pr list --author @me`
         to find GitHub PR URLs for work done that day.
       - Ticket links: if a ticketing MCP is available (Shortcut, Jira,
         Linear, etc.), search for relevant tickets. Also check git branch
         names for ticket IDs.
       - If no git/ticketing tools are available, prompt the user to add
         the relevant MCP for their tools.

    3. Link and description formatting:
       - NEVER use markdown. Always use bare plain-text URLs.
       - WRONG: "[PR#2806](https://github.com/.../pull/2806)"
       - RIGHT: "Renewal policy validation https://github.com/.../pull/2806"
       - Rewrite PR titles and commit messages into plain human-readable
         English. Do NOT paste raw commit messages like
         "chore(renewal): assert policyNumber matches parent lineage".

    4. Time estimation: call `estimate_session_time` to get accurate
       active working time from Claude Code transcripts. It scans today's
       sessions, skips idle gaps over 10 minutes, and groups time by
       project. Use these numbers instead of guessing hours. You should also
       cater for time according to the ticket description because some tasks might not require active coding time
       for example doing code reviews or designing or planning work. You can estimate from the ticket description
       or ask the user to provide an estimate based on the ticket description if you are not sure.

    5. Label rules: labels with `visible_in_other_logs=False` (e.g.,
       Coding=34) can only be used in team-specific projects, NOT in
       "Other Tasks". Use `get_log_labels` to check. For dev work under
       "Other Tasks", use R&D (44) instead.

    6. To fix an existing entry, use `update_daily_log` to modify
       in-place. Do NOT add a duplicate entry — that creates double hours.

    Args:
        date: The date to log for, "YYYY-MM-DD". Must fall within the week.
        hours: Hours worked (0-23).
        minutes: Minutes worked (0-59). Default 0.
        label: Label id for the task (e.g., 34=Coding, 37=Meeting).
            Call `get_log_labels` for the full list.
            Required when the project has `mandatory_label=True`.
        description: What you worked on. Required when the project has
            `mandatory_description=True`.
        project_index: Which project in the week to log under (0-based index
            into the `projects` list). Default 0 (usually your main team).
            Call `get_weekly_log` first to see available projects and their
            indices.
        is_work_from_home: Whether this was remote work. Default False.
        week_log_id: The week log id. If omitted, auto-resolved from `date`.

    Returns the server response with updated `total_logged_time`.
    """
    target = datetime.date.fromisoformat(date)
    week_day = WEEKDAY_ABBR[target.weekday()]

    if week_log_id is None:
        year_data = _get(f"/api/v1/project-logs/person/list/?year={target.year}")
        for group in year_data.get("person_week_logs", []):
            for wl in group.get("months_log", []):
                wl_year = wl.get("year", target.year)
                ws = wl.get("week_starting", "")
                we = wl.get("week_ending", "")
                try:
                    start = datetime.datetime.strptime(
                        f"{ws}, {wl_year}", "%a, %b %d, %Y"
                    ).date()
                except ValueError:
                    start = datetime.datetime.strptime(
                        f"{ws} {wl_year}", "%a, %b %d %Y"
                    ).date()
                try:
                    end = datetime.datetime.strptime(
                        f"{we}, {wl_year}", "%a, %b %d, %Y"
                    ).date()
                except ValueError:
                    end = datetime.datetime.strptime(
                        f"{we} {wl_year}", "%a, %b %d %Y"
                    ).date()
                if start <= target <= end:
                    week_log_id = wl["id"]
                    break
            if week_log_id is not None:
                break
        if week_log_id is None:
            raise ValueError(f"No weekly log found containing {date}")

    raw = _get(f"/api/v1/project-logs/person/get/{week_log_id}/")

    if raw.get("is_completed"):
        raise ValueError("This week is already marked as completed and cannot be edited.")
    if raw.get("is_disabled"):
        raise ValueError("This week's log is disabled and cannot be edited.")

    projects = raw.get("projects", [])
    if project_index < 0 or project_index >= len(projects):
        names = [f"  {i}: {p.get('team')}" for i, p in enumerate(projects)]
        raise ValueError(
            f"project_index {project_index} out of range. "
            f"Available projects:\n" + "\n".join(names)
        )

    proj = projects[project_index]

    decimal_hours = hours + minutes / 60.0
    day_entry: dict[str, Any] = {
        "is_work_from_home": is_work_from_home,
        "week_day": week_day,
        "decimal_hours": decimal_hours,
        "logged_time": {"hours": hours, "minutes": minutes},
        "hours": hours,
        "minutes": minutes,
        "date": date,
    }
    if label is not None:
        day_entry["label"] = label

    new_task: dict[str, Any] = {
        "index": len(proj.get("tasks", [])),
        "description": description,
        "week_day": week_day,
        "days": [day_entry],
        "person_week_project": proj["id"],
    }

    proj.setdefault("tasks", []).append(new_task)

    return _patch(
        f"/api/v1/project-logs/person/person-week-log/save/{week_log_id}/",
        raw,
    )


@mcp.tool()
def update_daily_log(
    week_log_id: int,
    project_index: int,
    task_index: int,
    description: str | None = None,
    hours: int | None = None,
    minutes: int | None = None,
    label: int | None = None,
    is_work_from_home: bool | None = None,
) -> dict[str, Any]:
    """Update an existing task entry in a weekly log.

    Use `get_weekly_log` first to find the `project_index` and `task_index`
    of the entry to update. Only the fields you provide will be changed;
    omitted fields keep their current values.

    Args:
        week_log_id: The week log id.
        project_index: Index of the project (0-based).
        task_index: Index of the task within that project (0-based).
        description: New description text (plain text, no markdown).
        hours: New hours value.
        minutes: New minutes value.
        label: New label id.
        is_work_from_home: New WFH flag.

    Returns the server response with updated `total_logged_time`.
    """
    raw = _get(f"/api/v1/project-logs/person/get/{week_log_id}/")

    if raw.get("is_completed"):
        raise ValueError("This week is already completed and cannot be edited.")

    projects = raw.get("projects", [])
    if project_index < 0 or project_index >= len(projects):
        raise ValueError(f"project_index {project_index} out of range (0-{len(projects)-1})")

    proj = projects[project_index]
    tasks = proj.get("tasks", [])
    if task_index < 0 or task_index >= len(tasks):
        raise ValueError(f"task_index {task_index} out of range (0-{len(tasks)-1})")

    task = tasks[task_index]

    if description is not None:
        task["description"] = description

    for day in task.get("days", []):
        if hours is not None or minutes is not None:
            h = hours if hours is not None else day.get("logged_time", {}).get("hours", 0)
            m = minutes if minutes is not None else day.get("logged_time", {}).get("minutes", 0)
            day["hours"] = h
            day["minutes"] = m
            day["logged_time"] = {"hours": h, "minutes": m}
            day["decimal_hours"] = h + m / 60.0
        if label is not None:
            day["label"] = label
        if is_work_from_home is not None:
            day["is_work_from_home"] = is_work_from_home

    return _patch(
        f"/api/v1/project-logs/person/person-week-log/save/{week_log_id}/",
        raw,
    )


@mcp.tool()
def delete_daily_log(
    week_log_id: int,
    project_index: int,
    task_index: int,
) -> dict[str, Any]:
    """Delete a task entry from a weekly log.

    Use `get_weekly_log` first to find the `project_index` and `task_index`
    of the entry to remove.

    Args:
        week_log_id: The week log id.
        project_index: Index of the project (0-based).
        task_index: Index of the task within that project (0-based).

    Returns the server response with updated `total_logged_time`.
    """
    raw = _get(f"/api/v1/project-logs/person/get/{week_log_id}/")

    if raw.get("is_completed"):
        raise ValueError("This week is already completed and cannot be edited.")

    projects = raw.get("projects", [])
    if project_index < 0 or project_index >= len(projects):
        raise ValueError(f"project_index {project_index} out of range (0-{len(projects)-1})")

    proj = projects[project_index]
    tasks = proj.get("tasks", [])
    if task_index < 0 or task_index >= len(tasks):
        raise ValueError(f"task_index {task_index} out of range (0-{len(tasks)-1})")

    tasks.pop(task_index)

    return _patch(
        f"/api/v1/project-logs/person/person-week-log/save/{week_log_id}/",
        raw,
    )


SESSION_TRANSCRIPTS_DIR = pathlib.Path(CONFIG["session_transcripts_dir"]).expanduser()
IDLE_GAP_THRESHOLD = datetime.timedelta(minutes=CONFIG["idle_gap_minutes"])


def _read_session_timestamps(filepath: pathlib.Path) -> list[datetime.datetime]:
    timestamps: list[datetime.datetime] = []
    with open(filepath) as f:
        for line in f:
            try:
                obj = json.loads(line)
                ts = obj.get("timestamp")
                if not ts and isinstance(obj.get("snapshot"), dict):
                    ts = obj["snapshot"].get("timestamp")
                if ts:
                    dt = datetime.datetime.fromisoformat(ts.replace("Z", "+00:00"))
                    timestamps.append(dt)
            except (json.JSONDecodeError, ValueError, TypeError):
                pass
    timestamps.sort()
    return timestamps


def _calc_active_minutes(timestamps: list[datetime.datetime]) -> int:
    if len(timestamps) < 2:
        return 0
    active = datetime.timedelta(0)
    for i in range(1, len(timestamps)):
        gap = timestamps[i] - timestamps[i - 1]
        if gap <= IDLE_GAP_THRESHOLD:
            active += gap
    return round(active.total_seconds() / 60)


@mcp.tool()
def estimate_session_time(date: str | None = None) -> dict[str, Any]:
    """Estimate working time from Claude Code session transcripts.

    Scans Claude Code conversation transcripts for the given date and
    calculates active working time per session. Idle gaps longer than
    the configured threshold (default 10 minutes) are excluded. Users
    can change this via `idle_gap_minutes` in `~/.workstream_mcp.json`.

    By default, scans Claude Code transcripts at `~/.claude/projects`.
    If using a different MCP client, set `session_transcripts_dir` in
    the config file to point to your tool's transcript directory.

    Use this when logging daily work to get accurate time estimates
    instead of guessing. The results are grouped by project directory
    so you can map them to the right Workstream project.

    Args:
        date: Date to scan, "YYYY-MM-DD". Defaults to today.

    Returns:
        - `date`
        - `sessions`: list of `{session_id, project, start, end,
          wall_clock_minutes, active_minutes}`, sorted by start time.
        - `totals`: per-project active time summaries.
        - `grand_total_minutes`: total active time across all sessions.
    """
    if date is None:
        date = datetime.date.today().isoformat()

    target_date = datetime.date.fromisoformat(date)
    sessions: list[dict[str, Any]] = []

    if not SESSION_TRANSCRIPTS_DIR.exists():
        return {"date": date, "sessions": [], "totals": {}, "grand_total_minutes": 0}

    for proj_dir in SESSION_TRANSCRIPTS_DIR.iterdir():
        if not proj_dir.is_dir():
            continue
        project_name = proj_dir.name.replace("-", "/").lstrip("/")
        for f in proj_dir.glob("*.jsonl"):
            mtime = datetime.datetime.fromtimestamp(
                f.stat().st_mtime, tz=datetime.timezone.utc
            )
            if mtime.date() != target_date:
                continue

            timestamps = _read_session_timestamps(f)
            if not timestamps:
                continue
            if timestamps[0].date() != target_date and timestamps[-1].date() != target_date:
                continue

            day_ts = [t for t in timestamps if t.date() == target_date]
            if len(day_ts) < 2:
                continue

            active = _calc_active_minutes(day_ts)
            wall = round((day_ts[-1] - day_ts[0]).total_seconds() / 60)

            sessions.append({
                "session_id": f.stem,
                "project": project_name,
                "start": day_ts[0].isoformat(),
                "end": day_ts[-1].isoformat(),
                "wall_clock_minutes": wall,
                "active_minutes": active,
            })

    sessions.sort(key=lambda s: s["start"])

    totals: dict[str, int] = {}
    for s in sessions:
        totals[s["project"]] = totals.get(s["project"], 0) + s["active_minutes"]

    return {
        "date": date,
        "sessions": sessions,
        "totals": totals,
        "grand_total_minutes": sum(totals.values()),
    }


if __name__ == "__main__":
    mcp.run()
