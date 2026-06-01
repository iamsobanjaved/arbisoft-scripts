"""People directory and team-structure tools."""

from __future__ import annotations

import re
from typing import Any

from core import _get, mcp

EMP_CODE_RE = re.compile(r"\s*-\s*(\d{4,})\s*$")


def _split_name_and_code(full_name: str) -> tuple[str, str | None]:
    """'Aamir Ayub - 000971' -> ('Aamir Ayub', '000971')."""
    m = EMP_CODE_RE.search(full_name)
    if not m:
        return full_name.strip(), None
    return full_name[: m.start()].strip(), m.group(1)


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
