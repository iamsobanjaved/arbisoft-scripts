# 🛠️ Scripts for the Modern (and Slightly Lazy) Professional

Welcome to the one-stop shop for automating all those tasks you wish your HR system did for you! This repo started with a single script to migrate self-review comments from Workstream to Sophia, but the sky's the limit. Got a repetitive task? Automate it! Got a script? Toss it in here! Contributions, wild ideas, and memes are all welcome. Let's make work a little less... worky. :p

## What's inside

Each tool lives in its own folder with its own README. Start there for setup and usage.

| Folder | What it does |
| --- | --- |
| [`workstream_mcp/`](workstream_mcp/README.md) | An MCP server exposing Arbisoft's Workstream ERP (org directory, daily logs, leaves, expenses) as tools for any MCP client — Claude Code, Cursor, Windsurf, or your own agentic flow. |
| [`commands/`](commands/README.md) | Claude Code helper slash commands for common workflows, e.g. `/log-my-day` to draft your Workstream daily log from your activity. |
| [`migrate_workstream_to_sophia/`](migrate_workstream_to_sophia/README.md) | A Python script that migrates your self-review competency comments from Workstream to Sophia. |

## Getting started

```bash
git clone https://github.com/ali-chishti/arbisoft-scripts.git
cd arbisoft-scripts
python3 -m venv venv
source venv/bin/activate   # on Windows: venv\Scripts\activate
pip install -r requirements.txt
```

Then open the README inside the folder for the tool you want to use — each one
has its own setup, configuration, and usage instructions.

## Conventions

- Tokens and secrets are read from environment variables, never hard-coded.
- Each script is self-contained in its own folder with a README.

## Contributing

Got a script or an improvement? Open an issue or submit a pull request. New
tools are welcome — drop them in a new folder with a short README describing
what they do and how to run them.
