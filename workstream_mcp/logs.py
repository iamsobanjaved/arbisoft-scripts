"""Calendar, daily/weekly log, and session-time-estimation tools."""

from __future__ import annotations

import datetime
import json
import pathlib
from typing import Any

from core import CONFIG, _get, _patch, mcp

WEEKDAY_ABBR = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]

SESSION_TRANSCRIPTS_DIR = pathlib.Path(CONFIG["session_transcripts_dir"]).expanduser()
IDLE_GAP_THRESHOLD = datetime.timedelta(minutes=CONFIG["idle_gap_minutes"])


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


def _get_month_weeks(month: int, year: int) -> list[dict[str, Any]]:
    """Fetch weekly logs for a specific month via the month-list endpoint."""
    raw = _get(f"/api/v1/project-logs/person/month-list/?month={month:02d}&year={year}")
    weeks = []
    for wl in raw:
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
    return weeks


@mcp.tool()
def get_weekly_log_list(year: int | None = None, month: int | None = None) -> dict[str, Any]:
    """List all weekly logs for a year (or a single month), newest first.

    Args:
        year: Calendar year (e.g., 2026). Defaults to the current year.
        month: Month number 1-12. If given, only that month is returned.
            If omitted, all months up to the current month are fetched.

    Returns:
        - `year`
        - `weeks`: flat list of `{id, week_starting, week_ending, year,
          is_completed, calculated_total_hours, description}`, newest first.
          Pass `id` to `get_weekly_log` to fetch the full week.
    """
    today = datetime.date.today()
    if year is None:
        year = today.year

    if month is not None:
        months = [month]
    else:
        last_month = today.month if year == today.year else 12
        months = list(range(1, last_month + 1))

    weeks: list[dict[str, Any]] = []
    for m in months:
        weeks.extend(_get_month_weeks(m, year))

    weeks.sort(key=lambda w: w["id"], reverse=True)
    return {"year": year, "weeks": weeks}


def _parse_week_date(label: str, year: int) -> datetime.date:
    for fmt in ("%a, %b %d, %Y", "%a, %b %d %Y"):
        try:
            return datetime.datetime.strptime(f"{label}, {year}", fmt).date()
        except ValueError:
            pass
    raise ValueError(f"Cannot parse week date: {label!r}")


def _resolve_week_log_id(date: str) -> int | None:
    """Find the week log id whose week range contains `date` ("YYYY-MM-DD")."""
    target = datetime.date.fromisoformat(date)
    for wl in _get_month_weeks(target.month, target.year):
        wl_year = wl.get("year", target.year)
        try:
            start = _parse_week_date(wl.get("week_starting", ""), wl_year)
            end = _parse_week_date(wl.get("week_ending", ""), wl_year)
        except ValueError:
            continue
        if start <= target <= end:
            return wl["id"]
    return None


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
        week_log_id = _resolve_week_log_id(date)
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

    3. Code reviews count as work — log them too, not just authored PRs.
       Reviewing others' code leaves no coding-time footprint in the
       transcripts, so it is easy to miss. Check for it explicitly:
       - GitHub + `gh` CLI: find PRs the user reviewed that day with
         `gh search prs --reviewed-by @me --updated YYYY-MM-DD..YYYY-MM-DD`
         (or inspect a specific PR via `gh pr view <number> --json reviews`
         and match the author to the user). Add each reviewed PR as its own
         entry with the Code Review label (35) and a bare plain-text link,
         e.g. "Reviewed billing retry logic https://github.com/.../pull/2810".
       - Other platforms (GitLab, Bitbucket, Gerrit, etc.): use the
         equivalent MCP/CLI if one is connected.
       - If no such tool is available, ASK the user whether they did any
         code reviews and add them manually. Code reviews usually have no
         active coding time, so estimate duration from the PR size and
         discussion, or ask the user.

    4. Link and description formatting:
       - NEVER use markdown. Always use bare plain-text URLs.
       - WRONG: "[PR#2806](https://github.com/.../pull/2806)"
       - RIGHT: "Renewal policy validation https://github.com/.../pull/2806"
       - Rewrite PR titles and commit messages into plain human-readable
         English. Do NOT paste raw commit messages like
         "chore(renewal): assert policyNumber matches parent lineage".

    5. Time estimation: call `estimate_session_time` to get accurate
       active working time from Claude Code transcripts. It scans today's
       sessions, skips idle gaps over 10 minutes, and groups time by
       project. Use these numbers instead of guessing hours. You should also
       cater for time according to the ticket description because some tasks might not require active coding time
       for example doing code reviews or designing or planning work. You can estimate from the ticket description
       or ask the user to provide an estimate based on the ticket description if you are not sure.

    6. Label rules: labels with `visible_in_other_logs=False` (e.g.,
       Coding=34) can only be used in team-specific projects, NOT in
       "Other Tasks". Use `get_log_labels` to check. For dev work under
       "Other Tasks", use R&D (44) instead.

    7. To fix an existing entry, use `update_daily_log` to modify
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
        week_log_id = _resolve_week_log_id(date)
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
