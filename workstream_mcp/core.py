"""Shared infrastructure for the Workstream MCP server.

Holds the FastMCP instance, config loading, token/auth handling, and the
HTTP helpers used by every tool module. Also defines the auth/config tools
(`get_config`, `authenticate`, `logout`) since they live closest to the
config and token helpers they operate on.
"""

from __future__ import annotations

import html
import json
import mimetypes
import os
import pathlib
import re
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any
from urllib.parse import parse_qs, urlparse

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

HTML_TAG_RE = re.compile(r"<[^>]+>")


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


def _strip_html(text: str | None) -> str:
    if not text:
        return ""
    return html.unescape(HTML_TAG_RE.sub("", text)).strip()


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
