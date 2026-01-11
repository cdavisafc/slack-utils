#!/usr/bin/env python3
"""
Sync Slack thread links from a private channel to Obsidian weekly notes.

Usage:
    python sync_to_obsidian.py
"""

import os
import re
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv
from slack_sdk import WebClient
from slack_sdk.errors import SlackApiError

load_dotenv()

SLACK_BOT_TOKEN = os.getenv("SLACK_BOT_TOKEN")
SLACK_CHANNEL_ID = os.getenv("SLACK_CHANNEL_ID")
OBSIDIAN_VAULT_PATH = os.path.expanduser(os.getenv("OBSIDIAN_VAULT_PATH", ""))
WEEKLY_NOTES_FOLDER = os.getenv("WEEKLY_NOTES_FOLDER", "planning/weekly notes")
SYNCED_EMOJI = "inbox_tray"  # 📥


def get_slack_client() -> WebClient:
    """Create and return a Slack WebClient."""
    if not SLACK_BOT_TOKEN:
        raise ValueError("SLACK_BOT_TOKEN environment variable is not set")
    return WebClient(token=SLACK_BOT_TOKEN)


def get_unsynced_messages(client: WebClient) -> list[dict]:
    """Fetch messages from channel that don't have the synced emoji."""
    if not SLACK_CHANNEL_ID:
        raise ValueError("SLACK_CHANNEL_ID environment variable is not set")

    try:
        response = client.conversations_history(channel=SLACK_CHANNEL_ID)
        messages = response.get("messages", [])

        # Filter out messages that already have the synced emoji
        unsynced = []
        for msg in messages:
            # Skip system messages like joins
            if msg.get("subtype") in ("channel_join", "channel_leave", "bot_message"):
                continue
            reactions = msg.get("reactions", [])
            has_synced_emoji = any(r["name"] == SYNCED_EMOJI for r in reactions)
            # Include messages with text OR attachments (shared messages have attachments)
            if not has_synced_emoji and (msg.get("text") or msg.get("attachments")):
                unsynced.append(msg)

        return unsynced
    except SlackApiError as e:
        print(f"Error fetching messages: {e.response['error']}")
        raise


def extract_thread_links(messages: list[dict]) -> list[dict]:
    """Extract Slack thread URLs from messages."""
    links = []
    url_pattern = re.compile(r'<(https://[^|>]+\.slack\.com/archives/[^|>]+)(?:\|[^>]*)?>')

    for msg in messages:
        text = msg.get("text", "")
        ts = msg.get("ts")
        found_url = False

        # Check attachments first (shared/forwarded messages)
        attachments = msg.get("attachments", [])
        for att in attachments:
            from_url = att.get("from_url", "")
            if "slack.com/archives" in from_url:
                # Use the original message text as title if available
                title = att.get("text", "Slack thread")
                if len(title) > 50:
                    title = title[:47] + "..."
                links.append({
                    "url": from_url,
                    "title": title or "Slack thread",
                    "ts": ts
                })
                found_url = True

        # Fall back to checking message text for URLs
        if not found_url:
            matches = url_pattern.findall(text)
            for url in matches:
                links.append({
                    "url": url,
                    "title": "Slack thread",
                    "ts": ts
                })
                found_url = True

            # Try plain URL if no formatted URL found
            if not found_url and "slack.com/archives" in text:
                plain_pattern = re.compile(r'(https://[^\s]+\.slack\.com/archives/[^\s>]+)')
                plain_matches = plain_pattern.findall(text)
                for url in plain_matches:
                    links.append({
                        "url": url,
                        "title": "Slack thread",
                        "ts": ts
                    })

    return links


def find_most_recent_weekly_note() -> Path | None:
    """Find the most recent weekly note based on YYYY-MM-DD prefix in filename."""
    weekly_notes_path = Path(OBSIDIAN_VAULT_PATH) / WEEKLY_NOTES_FOLDER

    if not weekly_notes_path.exists():
        print(f"Weekly notes folder not found: {weekly_notes_path}")
        return None

    date_pattern = re.compile(r"^(\d{4}-\d{2}-\d{2})")
    notes_with_dates = []

    for file in weekly_notes_path.glob("*.md"):
        match = date_pattern.match(file.name)
        if match:
            try:
                date = datetime.strptime(match.group(1), "%Y-%m-%d")
                notes_with_dates.append((date, file))
            except ValueError:
                continue

    if not notes_with_dates:
        print("No weekly notes found with YYYY-MM-DD prefix")
        return None

    # Sort by date descending and return the most recent
    notes_with_dates.sort(key=lambda x: x[0], reverse=True)
    return notes_with_dates[0][1]


def append_links_to_note(note_path: Path, links: list[dict]) -> list[dict]:
    """Append links to the end of the note. Returns list of links that were added."""
    if not links:
        return []

    # Read existing content to check for duplicates
    existing_content = note_path.read_text(encoding="utf-8")

    new_links = []
    for link in links:
        # Skip if URL already exists in the note
        if link["url"] in existing_content:
            print(f"Skipping duplicate: {link['url']}")
            continue
        new_links.append(link)

    if not new_links:
        return []

    # Append links to the note
    with open(note_path, "a", encoding="utf-8") as f:
        f.write("\n")
        for link in new_links:
            f.write(f"- [{link['title']}]({link['url']})\n")

    return new_links


def mark_messages_synced(client: WebClient, timestamps: list[str]) -> None:
    """Add the synced emoji to processed messages."""
    for ts in timestamps:
        try:
            client.reactions_add(
                channel=SLACK_CHANNEL_ID,
                timestamp=ts,
                name=SYNCED_EMOJI
            )
            print(f"Marked message {ts} as synced")
        except SlackApiError as e:
            if e.response["error"] == "already_reacted":
                print(f"Message {ts} already marked as synced")
            else:
                print(f"Error marking message {ts}: {e.response['error']}")


def main():
    """Main sync function."""
    print("Starting Slack to Obsidian sync...")

    # Validate configuration
    if not OBSIDIAN_VAULT_PATH:
        print("Error: OBSIDIAN_VAULT_PATH environment variable is not set")
        return

    # Initialize Slack client
    client = get_slack_client()

    # Get unsynced messages from channel
    print(f"Fetching messages from channel: {SLACK_CHANNEL_ID}")
    messages = get_unsynced_messages(client)
    print(f"Found {len(messages)} unsynced messages")

    if not messages:
        print("No messages to sync")
        return

    # Extract thread links
    links = extract_thread_links(messages)
    print(f"Extracted {len(links)} thread links")

    if not links:
        print("No thread links found in messages")
        return

    # Find the most recent weekly note
    note_path = find_most_recent_weekly_note()
    if not note_path:
        print("Could not find a weekly note to update")
        return

    print(f"Target note: {note_path.name}")

    # Append links to the note
    added_links = append_links_to_note(note_path, links)
    print(f"Added {len(added_links)} new links to {note_path.name}")

    # Mark processed messages with the synced emoji
    if added_links:
        synced_timestamps = list(set(link["ts"] for link in added_links))
        print("Marking messages as synced...")
        mark_messages_synced(client, synced_timestamps)

    print("Sync complete!")


if __name__ == "__main__":
    main()
