# Slack to Obsidian Thread Sync

Sync Slack thread links from a private channel to your Obsidian weekly notes.

## Architecture

```
Slack Thread → Share to Channel → sync script → Obsidian Note
                                      ↓
                              📥 emoji marks synced
```

## Setup

### 1. Create a Slack App

1. Go to [api.slack.com/apps](https://api.slack.com/apps)
2. Click **Create New App** → **From scratch**
3. Name it (e.g., "Obsidian Sync") and select your workspace

### 2. Configure Bot Permissions

1. Go to **OAuth & Permissions**
2. Under **Scopes → Bot Token Scopes**, add:
   - `groups:history` - read messages from private channels
   - `channels:read` - get channel names for public channels
   - `groups:read` - get channel names for private channels
   - `reactions:write` - add 📥 emoji to mark messages as synced
   - `reactions:read` - check existing reactions (for --clear flag)
3. Click **Install to Workspace** and authorize

### 3. Create a Private Channel

1. Create a private channel (e.g., `#obsidian-sync-queue`)
2. Invite your bot: `/invite @YourBotName`
3. Get the Channel ID:
   - Click the channel name → scroll to the bottom of the modal
   - Copy the Channel ID (starts with `C`)

### 4. Configure the Sync Script

1. Copy `.env.example` to `.env`:
   ```bash
   cp .env.example .env
   ```

2. Fill in your values:
   ```
   SLACK_BOT_TOKEN=xoxb-...    # From OAuth & Permissions page
   SLACK_CHANNEL_ID=C...       # Your Channel ID
   OBSIDIAN_VAULT_PATH=...     # Path to your vault
   WEEKLY_NOTES_FOLDER=...     # Folder within vault
   ```

### 5. Install Python Dependencies

```bash
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

## Usage

### Saving a Thread (in Slack)

1. Find a thread you want to save
2. Click **...** → **Copy link**
3. Paste it into your sync channel (or use **Share message** → select the channel)
4. Optionally add a keyword to categorize the link:
   - **"todo"** or **"inbox"** → goes to `## Inbox` section
   - **"watch"**, **"read"**, or **"view"** → goes to `# To watch/read` section
   - **No keyword** → goes to today's Journal subsection

Text after the keyword becomes the link title (e.g., "todo: review this PR").

### Syncing to Obsidian

Run the sync script when you want to transfer links:

```bash
python sync_to_obsidian.py
```

The script will:
1. Read unsynced messages from your channel (those without 📥)
2. Find the most recent weekly note (by YYYY-MM-DD prefix)
3. Categorize links and add them to appropriate sections
4. Add 📥 reaction to mark messages as synced

To clear synced emojis (for re-testing):

```bash
python sync_to_obsidian.py --clear
```

## File Format

Links are added to different sections based on keywords:

**Inbox section** (for todo/inbox keywords):
```markdown
## Inbox
- [ ] (channel-name) [link title](https://yourworkspace.slack.com/archives/C123/p456)
```

**To watch/read section** (for watch/read/view keywords):
```markdown
# To watch/read
- [ ] (watch) [link title](https://yourworkspace.slack.com/archives/C123/p456)
```

**Journal section** (no keyword):
```markdown
## Saturday 2026-01-11
- (channel-name) [your message text](https://yourworkspace.slack.com/archives/C123/p456)
```

## Troubleshooting

**"SLACK_BOT_TOKEN not set"**
- Ensure your `.env` file exists and contains the token

**"channel_not_found"**
- Make sure the bot is invited to the channel: `/invite @YourBotName`

**"missing_scope"**
- Add required scopes in OAuth & Permissions and reinstall the app

**"No weekly notes found"**
- Check that `WEEKLY_NOTES_FOLDER` path is correct
- Ensure notes have `YYYY-MM-DD` prefix in filename
