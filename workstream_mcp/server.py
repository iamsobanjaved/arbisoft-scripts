"""Workstream MCP server.

Exposes Arbisoft's Workstream ERP (people directory, team structures, leaves,
expenses, daily logs) as MCP tools so Claude can answer org-chart questions and
fill timesheets in conversation.

The implementation is split across sibling modules, each importing the shared
`mcp` instance from `core` and registering its tools via `@mcp.tool()`:
  - core      — config, auth/token handling, HTTP helpers, auth/config tools
  - directory — employee & team lookup
  - leaves    — leave summary and requests
  - expenses  — expense limits, claims, attachments
  - logs      — calendar, daily/weekly logs, session-time estimation
Importing those modules here is what registers their tools on `mcp`.

Auth (two options):
  1. Interactive: call the ``authenticate`` tool — it opens a browser for
     Google login and stores the Workstream token at ``~/.workstream_credentials``.
  2. Manual: set WORKSTREAM_TOKEN in the environment.

Wire into Claude Code:
    claude mcp add workstream \\
      -- python /absolute/path/to/workstream_mcp/server.py
"""

from __future__ import annotations

from core import mcp

# Importing these modules registers their @mcp.tool() functions on `mcp`.
import directory  # noqa: F401
import expenses  # noqa: F401
import leaves  # noqa: F401
import logs  # noqa: F401

if __name__ == "__main__":
    mcp.run()
