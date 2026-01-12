# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

This is a Python utility that syncs Slack thread links from a private channel to Obsidian weekly notes. The workflow is:
1. User shares a thread link to a private Slack channel
2. Running `sync_to_obsidian.py` transfers links to the most recent weekly note
3. Synced messages are marked with a 📥 emoji to prevent re-processing

## Commands

```bash
# Setup
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt

# Run the sync
python sync_to_obsidian.py

# Clear synced emojis (for re-testing)
python sync_to_obsidian.py --clear
```

## Configuration

Copy `.env.example` to `.env` and set:
- `SLACK_BOT_TOKEN` - Bot token from Slack app OAuth page (xoxb-...)
- `SLACK_CHANNEL_ID` - ID of the private channel to read from (starts with C)
- `OBSIDIAN_VAULT_PATH` - Path to Obsidian vault (supports ~)
- `WEEKLY_NOTES_FOLDER` - Folder within vault containing weekly notes

Required bot scopes:
- `groups:history` - read messages from private channels
- `channels:read` - get channel names for public channels
- `groups:read` - get channel names for private channels
- `reactions:write` - add 📥 emoji to mark messages as synced
- `reactions:read` - check existing reactions (for --clear flag)

## Architecture

Single script (`sync_to_obsidian.py`) with these key functions:
- `get_unsynced_messages()` - Fetches channel messages without the 📥 emoji
- `extract_thread_links()` - Parses message text and attachments for Slack URLs
- `categorize_message()` - Categorizes by keywords (todo/inbox, watch/read/view, or journal)
- `get_channel_name()` - Resolves channel IDs to names (with caching)
- `find_most_recent_weekly_note()` - Finds note with latest `YYYY-MM-DD` prefix
- `add_links_to_note()` - Adds links to appropriate sections (Inbox, To watch/read, Journal)
- `mark_messages_synced()` - Adds 📥 reaction to processed messages

Weekly notes must have a `YYYY-MM-DD` prefix in their filename to be discovered.

## Message Categorization

When sharing a thread to the channel, include keywords to control where links are placed:
- **"todo"** or **"inbox"** → Added to `## Inbox` section as checklist item
- **"watch"**, **"read"**, or **"view"** → Added to `# To watch/read` section
- **No keyword** → Added to today's `## DayName YYYY-MM-DD` subsection under `# Journal`

Text after the keyword becomes the link title (e.g., "todo: review this PR" → link titled "review this PR").
