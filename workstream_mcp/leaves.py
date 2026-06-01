"""Leave summary and leave request tools."""

from __future__ import annotations

import datetime
from typing import Any

from core import _get, _post, _strip_html, mcp

# Workstream encodes the year as a 1-indexed offset from 2015
# (2026 -> 11, 2025 -> 10, 2024 -> 9, ...).
YEAR_EPOCH = 2015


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
