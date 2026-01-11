# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

This is a Python utility that syncs Slack thread links from a Slack List to Obsidian weekly notes. The workflow is:
1. User saves a thread in Slack using `/save-thread` slash command
2. Thread link gets added to a Slack List
3. Running `sync_to_obsidian.py` transfers links to the most recent weekly note and removes them from the List

## Commands

```bash
# Setup
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt

# Run the sync
python sync_to_obsidian.py
```

## Configuration

Copy `.env.example` to `.env` and set:
- `SLACK_BOT_TOKEN` - Bot token from Slack app OAuth page (xoxb-...)
- `SLACK_LIST_ID` - ID of the Slack List to read from
- `OBSIDIAN_VAULT_PATH` - Path to Obsidian vault (supports ~)
- `WEEKLY_NOTES_FOLDER` - Folder within vault containing weekly notes

## Architecture

Single script (`sync_to_obsidian.py`) with these key functions:
- `get_list_items()` - Fetches items from Slack List via undocumented `slackLists.items.list` API
- `extract_thread_links()` - Parses list item fields to find Slack URLs
- `find_most_recent_weekly_note()` - Finds note with latest `YYYY-MM-DD` prefix
- `append_links_to_note()` - Appends markdown links, skipping duplicates
- `remove_processed_items()` - Cleans up processed items from Slack List

Weekly notes must have a `YYYY-MM-DD` prefix in their filename to be discovered.
