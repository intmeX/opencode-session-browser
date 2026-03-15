# OpenCode Session Browser

A lightweight web application for browsing and recovering OpenCode historical sessions.

## Features

- **Session List**: Display all historical sessions with project filtering, title search, and pagination
- **Session Recovery**: One-click copy Session ID with PowerShell commands for easy restoration
- **Statistics Dashboard**: Visualize token usage, model distribution, agent types, and time trends
- **Authentication**: Optional HTTP Basic Auth to protect access
- **LAN Access**: Access from any device on your local network

## Quick Start

### 1. Install Dependencies

```bash
pip install -r requirements.txt
```

### 2. Start the Server

**Basic usage:**
```bash
python app.py
```

**With authentication (recommended for LAN access):**
```bash
# Windows
set OPENCODE_SERVER_USERNAME=admin
set OPENCODE_SERVER_PASSWORD=your_password
python app.py

# Linux/macOS
export OPENCODE_SERVER_USERNAME=admin
export OPENCODE_SERVER_PASSWORD=your_password
python app.py
```

**Custom port:**
```bash
python app.py --port 8080
```

### 3. Open in Browser

- Local: http://127.0.0.1:5000
- LAN: http://YOUR_LOCAL_IP:5000

## Usage

### Browse Sessions

- View all historical sessions in the "Sessions" tab
- Filter by project using the dropdown
- Search by title keywords
- Toggle "Show sub-sessions" to include subagent sessions

### Recover Sessions

**Method 1: Copy ID**
1. Click "复制 ID" button
2. Run in terminal: `opencode --session <session_id>`

**Method 2: Copy PowerShell Command**
1. Click "复制 PS" button
2. Paste in PowerShell - automatically changes directory and opens session

### View Statistics

Switch to "Statistics" tab to see:
- Total sessions, messages, tokens, cache hit rate
- Token usage and cost breakdown by model
- Agent type distribution
- Daily session trends
- Session distribution by project

## Configuration

### Database Path

Default: `~/.local/share/opencode/opencode.db`

Custom path via environment variable:
```bash
export OPENCODE_DB_PATH=/path/to/opencode.db
python app.py
```

### Authentication

Set environment variables to enable HTTP Basic Auth:
- `OPENCODE_SERVER_USERNAME`: Username for login
- `OPENCODE_SERVER_PASSWORD`: Password for login

If not set, authentication is disabled.

### LAN Access

The server listens on `0.0.0.0:5000` by default, making it accessible from other devices on your network.

**Windows Firewall:**
If you can't access from other devices, allow port 5000:
```powershell
New-NetFirewallRule -DisplayName "Flask 5000" -Direction Inbound -Port 5000 -Protocol TCP -Action Allow
```

## Tech Stack

- **Backend**: Python + Flask
- **Frontend**: Tailwind CSS + Alpine.js + Chart.js
- **Database**: SQLite (read-only)

## Project Structure

```
opencode-session-browser/
├── app.py              # Flask backend + API
├── templates/
│   └── index.html      # Frontend UI
├── requirements.txt    # Dependencies
├── README.md           # English documentation
└── README_CN.md        # Chinese documentation
```

## Statistics Explained

- **Total Sessions**: Includes main sessions and sub-sessions (subagents)
- **Token Stats**: Extracted from `tokens` field in assistant messages
- **Cache Hit Rate**: `cache.read / total_input_tokens * 100%`
- **Cost**: Accumulated from `cost` field (in USD)

## Troubleshooting

### Database Not Found

Ensure `~/.local/share/opencode/opencode.db` exists, or set `OPENCODE_DB_PATH`.

### Page Won't Load

Check Flask started successfully and you're accessing the correct URL.

### Empty Statistics

Verify database contains assistant messages with `tokens` field.

### Can't Access from LAN

- Check firewall allows port 5000
- Verify both devices are on the same network
- Use your computer's local IP address, not 127.0.0.1

## License

MIT
