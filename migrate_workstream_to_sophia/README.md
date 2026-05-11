# migrate_workstream_to_sophia

This script migrates your self-review competency comments from Workstream (ERP) to Sophia.

## Features
- Fetches your self-review comments from Workstream
- Maps and posts them to the correct categories in Sophia
- No manual mapping required if category names match

## Usage
1. **Clone this repository** (if you haven't already):
	```bash
	git clone <repo-url>
	cd arbisoft-scripts/migrate_workstream_to_sophia
	```
2. **Install dependencies:**
	```bash
	pip install -r ../requirements.txt
	```
3. **Set your API tokens as environment variables:**
	```bash
	export WORKSTREAM_TOKEN=your_workstream_token
	export SOPHIA_TOKEN=your_sophia_token
	```
4. **Run the migration script:**
	```bash
	python migrate_workstream_to_sophia.py
	```

The script will fetch your self-review comments from Workstream and post them to Sophia under the correct categories.
