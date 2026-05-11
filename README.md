# 🛠️ Scripts for the Modern (and Slightly Lazy) Professional

Welcome to the one-stop shop for automating all those tasks you wish your HR system did for you! This repo started with a single script to migrate your self-review comments from Workstream to Sophia, but the sky’s the limit. Got a repetitive task? Automate it! Got a script? Toss it in here! Contributions, wild ideas, and memes are all welcome. Let’s make work a little less... worky. :p

# Workstream to Sophia Competency Migration

This repository provides a Python script to migrate your self-review competency comments from Workstream (ERP) to Sophia.

## Features
- Fetches your self-review comments from Workstream
- Maps and posts them to the correct categories in Sophia
- No manual mapping required if category names match

## Usage
1. Clone this repository.
2. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
3. Set your API tokens as environment variables:
   ```bash
   export WORKSTREAM_TOKEN=your_workstream_token
   export SOPHIA_TOKEN=your_sophia_token
   ```
4. Run the migration script:
   ```bash
   python migrate_workstream_to_sophia.py
   ```

## Configuration
- The script reads tokens from environment variables for security.
- Only your own ("Self") competencies are migrated.

## Contribution
Feel free to open issues or submit pull requests for improvements.