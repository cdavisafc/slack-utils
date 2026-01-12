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


# Cache for channel names to avoid repeated API calls
_channel_name_cache: dict[str, str] = {}


def get_channel_name(client: WebClient, channel_id: str) -> str:
    """Get channel name from channel ID, with caching."""
    if channel_id in _channel_name_cache:
        return _channel_name_cache[channel_id]

    try:
        response = client.conversations_info(channel=channel_id)
        name = response["channel"]["name"]
        _channel_name_cache[channel_id] = name
        return name
    except SlackApiError as e:
        print(f"Could not get channel name for {channel_id}: {e.response['error']}")
        _channel_name_cache[channel_id] = channel_id  # Fall back to ID
        return channel_id


def extract_channel_id_from_url(url: str) -> str | None:
    """Extract channel ID from a Slack URL."""
    match = re.search(r'/archives/([A-Z0-9]+)/', url)
    return match.group(1) if match else None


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


def extract_text_after_keyword(text: str, keyword: str) -> str | None:
    """Extract and clean text after a keyword."""
    text_lower = text.lower()
    idx = text_lower.find(keyword)
    if idx == -1:
        return None
    # Extract text after the keyword
    after_keyword = text[idx + len(keyword):].strip()
    # Remove leading punctuation/whitespace like ":" or "-"
    after_keyword = after_keyword.lstrip(":- \t")
    # Remove URLs from the extracted text
    after_keyword = re.sub(r'<https?://[^>]+>', '', after_keyword)  # Slack-formatted URLs
    after_keyword = re.sub(r'https?://\S+', '', after_keyword)  # Plain URLs
    after_keyword = after_keyword.strip()
    return after_keyword if after_keyword else None


def categorize_message(text: str) -> tuple[str, str | None, str | None]:
    """Categorize message based on keywords.

    Returns: tuple of (category, extracted_text, matched_keyword)
        - category: 'inbox', 'watch', or 'journal'
        - extracted_text: text after the keyword for inbox/watch items; None otherwise
        - matched_keyword: the keyword that was matched (e.g., 'watch', 'read'); None for journal
    """
    text_lower = text.lower()

    # Check for todo/inbox and extract following text
    for keyword in ["todo", "inbox"]:
        extracted = extract_text_after_keyword(text, keyword)
        if extracted is not None or keyword in text_lower:
            return "inbox", extracted, keyword

    # Check for watch/read/view and extract following text
    for keyword in ["watch", "read", "view"]:
        extracted = extract_text_after_keyword(text, keyword)
        if extracted is not None or keyword in text_lower:
            # Normalize "view" to "watch" for display
            display_keyword = "watch" if keyword == "view" else keyword
            return "watch", extracted, display_keyword

    return "journal", None, None


def extract_title_from_text(text: str) -> str:
    """Extract a title from message text by removing URLs and cleaning up."""
    # Remove Slack-formatted URLs
    clean = re.sub(r'<https?://[^>]+>', '', text)
    # Remove plain URLs
    clean = re.sub(r'https?://\S+', '', clean)
    # Remove common keywords we use for categorization
    clean = re.sub(r'\b(todo|inbox|watch|view)\b:?\s*', '', clean, flags=re.IGNORECASE)
    # Clean up whitespace
    clean = ' '.join(clean.split()).strip()
    # Truncate if too long
    if len(clean) > 50:
        clean = clean[:47] + "..."
    return clean if clean else "Slack thread"


def extract_thread_links(client: WebClient, messages: list[dict]) -> list[dict]:
    """Extract Slack thread URLs from messages with category and channel name."""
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
                # Use the original message text as title if available, fall back to channel message
                title = att.get("text", "")
                if not title:
                    title = extract_title_from_text(text)
                elif len(title) > 50:
                    title = title[:47] + "..."
                # Categorize based on channel message only (user's typed text)
                category, extracted_text, keyword = categorize_message(text)
                # For journal entries, use the channel message text (what user typed when sharing)
                channel_message_text = extract_title_from_text(text) if text.strip() else None
                # Get channel name from URL
                channel_id = extract_channel_id_from_url(from_url)
                channel_name = get_channel_name(client, channel_id) if channel_id else "unknown"
                links.append({
                    "url": from_url,
                    "title": title,
                    "ts": ts,
                    "category": category,
                    "extracted_text": extracted_text,
                    "keyword": keyword,
                    "channel_name": channel_name,
                    "channel_message": channel_message_text
                })
                found_url = True

        # Fall back to checking message text for URLs
        if not found_url:
            matches = url_pattern.findall(text)
            for url in matches:
                category, extracted_text, keyword = categorize_message(text)
                channel_id = extract_channel_id_from_url(url)
                channel_name = get_channel_name(client, channel_id) if channel_id else "unknown"
                channel_message_text = extract_title_from_text(text) if text.strip() else None
                links.append({
                    "url": url,
                    "title": extract_title_from_text(text),
                    "ts": ts,
                    "category": category,
                    "extracted_text": extracted_text,
                    "keyword": keyword,
                    "channel_name": channel_name,
                    "channel_message": channel_message_text
                })
                found_url = True

            # Try plain URL if no formatted URL found
            if not found_url and "slack.com/archives" in text:
                plain_pattern = re.compile(r'(https://[^\s]+\.slack\.com/archives/[^\s>]+)')
                plain_matches = plain_pattern.findall(text)
                for url in plain_matches:
                    category, extracted_text, keyword = categorize_message(text)
                    channel_id = extract_channel_id_from_url(url)
                    channel_name = get_channel_name(client, channel_id) if channel_id else "unknown"
                    channel_message_text = extract_title_from_text(text) if text.strip() else None
                    links.append({
                        "url": url,
                        "title": extract_title_from_text(text),
                        "ts": ts,
                        "category": category,
                        "extracted_text": extracted_text,
                        "keyword": keyword,
                        "channel_name": channel_name,
                        "channel_message": channel_message_text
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


def get_today_journal_heading() -> str:
    """Generate today's journal subsection heading."""
    today = datetime.now()
    day_name = today.strftime("%A")
    date_str = today.strftime("%Y-%m-%d")
    return f"## {day_name} {date_str}"


def remove_empty_checklist_item(content: str, section_pattern: str) -> str:
    """Remove a single empty checklist item (- [ ] followed by newline) from a section."""
    match = re.search(section_pattern, content, re.MULTILINE)
    if not match:
        return content

    section_start = match.end()
    # Look for empty checklist item pattern right after the section heading
    remaining = content[section_start:]
    empty_pattern = re.compile(r'^\s*- \[ \]\s*$', re.MULTILINE)
    empty_match = empty_pattern.search(remaining)

    if empty_match:
        # Remove the empty item
        remove_start = section_start + empty_match.start()
        remove_end = section_start + empty_match.end()
        content = content[:remove_start] + content[remove_end:]

    return content


def find_section_end(content: str, section_pattern: str) -> int | None:
    """Find the position where a section ends (before the next section of same or higher level).

    Returns the position to insert content, or None if section not found.
    """
    match = re.search(section_pattern, content, re.MULTILINE)
    if not match:
        return None

    section_start = match.end()
    # Determine heading level from the pattern (count #s)
    heading_level = section_pattern.count('#')

    # Find the next heading of same or higher level
    next_section_pattern = rf'^#{{{1},{heading_level}}}\s'
    remaining_content = content[section_start:]
    next_match = re.search(next_section_pattern, remaining_content, re.MULTILINE)

    if next_match:
        return section_start + next_match.start()
    return len(content)


def find_or_create_today_journal(content: str) -> tuple[str, int]:
    """Find today's journal subsection or determine where to create it.

    Journal subsections are ordered oldest to newest.
    Returns tuple of (updated_content, insert_position).
    """
    today_heading = get_today_journal_heading()
    today = datetime.now().date()

    # Check if today's section already exists
    if today_heading in content:
        # Find the end of today's section
        pattern = rf'^{re.escape(today_heading)}$'
        match = re.search(pattern, content, re.MULTILINE)
        if match:
            section_start = match.end()
            # Find next ## heading or # heading
            remaining = content[section_start:]
            next_heading = re.search(r'^##?\s', remaining, re.MULTILINE)
            if next_heading:
                insert_pos = section_start + next_heading.start()
            else:
                insert_pos = len(content)
            return content, insert_pos

    # Need to create today's section - find where Journal section starts
    journal_match = re.search(r'^# Journal\s*$', content, re.MULTILINE)
    if not journal_match:
        # No Journal section, append at end
        new_content = content + f"\n# Journal\n\n{today_heading}\n\n"
        return new_content, len(new_content)

    # Find the end of the Journal section (next # heading or end of file)
    journal_start = journal_match.end()
    remaining_after_journal = content[journal_start:]
    next_h1 = re.search(r'^# ', remaining_after_journal, re.MULTILINE)
    if next_h1:
        journal_end = journal_start + next_h1.start()
    else:
        journal_end = len(content)

    # Find the ## TODOs subsection within Journal (day sections go before it)
    todos_match = re.search(r'^## TODOs\s*$', remaining_after_journal, re.MULTILINE)
    todos_pos = journal_start + todos_match.start() if todos_match else journal_end

    # Find all existing day subsections (## DayName YYYY-MM-DD) within Journal, before ## TODOs
    day_pattern = re.compile(r'^## \w+ (\d{4}-\d{2}-\d{2})$', re.MULTILINE)
    journal_content = content[journal_start:todos_pos]

    existing_days = []
    for match in day_pattern.finditer(journal_content):
        try:
            date = datetime.strptime(match.group(1), "%Y-%m-%d").date()
            # Position relative to journal_start
            existing_days.append((date, journal_start + match.start()))
        except ValueError:
            continue

    # Sort by date (should already be in order, but ensure it)
    existing_days.sort(key=lambda x: x[0])

    # Find where to insert today (oldest to newest order, but before ## TODOs)
    insert_pos = todos_pos  # Default: right before ## TODOs

    for date, pos in existing_days:
        if today < date:
            # Insert before this date
            insert_pos = pos
            break

    # Insert the new day section
    new_content = content[:insert_pos].rstrip() + f"\n\n{today_heading}\n\n" + content[insert_pos:].lstrip()

    # Recalculate position (now points after the new heading)
    new_heading_end = len(content[:insert_pos].rstrip()) + len(f"\n\n{today_heading}\n\n")
    return new_content, new_heading_end


def add_links_to_note(note_path: Path, links: list[dict]) -> list[dict]:
    """Add links to appropriate sections in the note. Returns list of links that were added."""
    if not links:
        return []

    content = note_path.read_text(encoding="utf-8")

    # Filter duplicates
    new_links = []
    for link in links:
        if link["url"] in content:
            print(f"Skipping duplicate: {link['url']}")
            continue
        new_links.append(link)

    if not new_links:
        return []

    # Group links by category
    inbox_links = [l for l in new_links if l["category"] == "inbox"]
    watch_links = [l for l in new_links if l["category"] == "watch"]
    journal_links = [l for l in new_links if l["category"] == "journal"]

    # Remove empty checklist items from sections we're about to add to
    if inbox_links:
        content = remove_empty_checklist_item(content, r'^## Inbox\s*$')
    if watch_links:
        content = remove_empty_checklist_item(content, r'^# To watch/read\s*$')

    # Process inbox links - add to ## Inbox section
    for link in inbox_links:
        inbox_end = find_section_end(content, r'^## Inbox\s*$')
        if inbox_end:
            # Use extracted text after keyword as link title, fall back to attachment title
            link_text = link.get("extracted_text") or link["title"]
            channel = link.get("channel_name", "unknown")
            line = f"- [ ] ({channel}) [{link_text}]({link['url']})\n"
            content = content[:inbox_end].rstrip() + "\n" + line + "\n" + content[inbox_end:].lstrip()
        print(f"Added to Inbox: ({link.get('channel_name', 'unknown')}) {link.get('extracted_text') or link['title']}")

    # Process watch links - add to # To watch/read section
    for link in watch_links:
        watch_end = find_section_end(content, r'^# To watch/read\s*$')
        if watch_end:
            # Use extracted text after keyword as link title, fall back to attachment title
            link_text = link.get("extracted_text") or link["title"]
            keyword = link.get("keyword", "watch")
            line = f"- [ ] ({keyword}) [{link_text}]({link['url']})\n"
            content = content[:watch_end].rstrip() + "\n" + line + "\n" + content[watch_end:].lstrip()
        print(f"Added to To watch/read: ({link.get('keyword', 'watch')}) {link.get('extracted_text') or link['title']}")

    # Process journal links and inbox notifications - add to today's Journal subsection
    content, journal_insert_pos = find_or_create_today_journal(content)

    journal_entries = []
    # Add inbox items as notifications in journal
    for link in inbox_links:
        link_text = link.get("extracted_text") or link["title"]
        channel = link.get("channel_name", "unknown")
        journal_entries.append(f"- ({channel}) Added TODO: [{link_text}]({link['url']})")
    # Add regular journal links - use channel message (what user typed when sharing), fall back to attachment title
    for link in journal_links:
        channel = link.get("channel_name", "unknown")
        link_text = link.get("channel_message") or link["title"]
        journal_entries.append(f"- ({channel}) [{link_text}]({link['url']})")

    if journal_entries:
        entries_text = "\n".join(journal_entries) + "\n"
        content = content[:journal_insert_pos].rstrip() + "\n" + entries_text + "\n" + content[journal_insert_pos:].lstrip()

    # Write updated content
    note_path.write_text(content, encoding="utf-8")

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


def clear_synced_emojis(client: WebClient) -> None:
    """Remove the synced emoji from all messages in the channel (for testing)."""
    if not SLACK_CHANNEL_ID:
        raise ValueError("SLACK_CHANNEL_ID environment variable is not set")

    try:
        response = client.conversations_history(channel=SLACK_CHANNEL_ID)
        messages = response.get("messages", [])

        cleared = 0
        for msg in messages:
            reactions = msg.get("reactions", [])
            has_synced_emoji = any(r["name"] == SYNCED_EMOJI for r in reactions)
            if has_synced_emoji:
                try:
                    client.reactions_remove(
                        channel=SLACK_CHANNEL_ID,
                        timestamp=msg["ts"],
                        name=SYNCED_EMOJI
                    )
                    print(f"Cleared emoji from message {msg['ts']}")
                    cleared += 1
                except SlackApiError as e:
                    print(f"Error clearing emoji from {msg['ts']}: {e.response['error']}")

        print(f"Cleared {cleared} synced emojis")
    except SlackApiError as e:
        print(f"Error fetching messages: {e.response['error']}")
        raise


def main():
    """Main sync function."""
    import sys

    # Check for --clear flag
    if "--clear" in sys.argv:
        print("Clearing synced emojis from channel messages...")
        client = get_slack_client()
        clear_synced_emojis(client)
        return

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
    links = extract_thread_links(client, messages)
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

    # Add links to appropriate sections in the note
    added_links = add_links_to_note(note_path, links)
    print(f"Added {len(added_links)} new links to {note_path.name}")

    # Mark processed messages with the synced emoji
    if added_links:
        synced_timestamps = list(set(link["ts"] for link in added_links))
        print("Marking messages as synced...")
        mark_messages_synced(client, synced_timestamps)

    print("Sync complete!")


if __name__ == "__main__":
    main()
