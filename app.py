"""OpenCode Session Browser - lightweight webapp to browse and recover lost sessions."""

import argparse
import json
import os
import socket
import sqlite3
from datetime import datetime, timezone, timedelta
from functools import wraps
from pathlib import Path

from flask import Flask, jsonify, render_template, request, Response

app = Flask(__name__)
app.json.ensure_ascii = False  # type: ignore[attr-defined]

# --- Auth ---
AUTH_USERNAME = os.environ.get("OPENCODE_SERVER_USERNAME")
AUTH_PASSWORD = os.environ.get("OPENCODE_SERVER_PASSWORD")

def check_auth(username, password):
    """Check if username/password is valid."""
    if not AUTH_USERNAME or not AUTH_PASSWORD:
        return True  # No auth required if env vars not set
    return username == AUTH_USERNAME and password == AUTH_PASSWORD

def authenticate():
    """Send 401 response that enables basic auth."""
    return Response(
        'Authentication required', 401,
        {'WWW-Authenticate': 'Basic realm="OpenCode Session Browser"'}
    )

def requires_auth(f):
    """Decorator to require HTTP Basic Auth."""
    @wraps(f)
    def decorated(*args, **kwargs):
        if not AUTH_USERNAME or not AUTH_PASSWORD:
            return f(*args, **kwargs)  # Skip auth if not configured
        auth = request.authorization
        if not auth or not check_auth(auth.username, auth.password):
            return authenticate()
        return f(*args, **kwargs)
    return decorated

# --- Config ---

def _resolve_db_path() -> str:
    """Resolve the opencode database path across platforms."""
    env_path = os.environ.get("OPENCODE_DB_PATH")
    if env_path:
        return env_path
    home = Path.home()
    candidates = [
        home / ".local" / "share" / "opencode" / "opencode.db",
        home / "AppData" / "Local" / "opencode" / "opencode.db",
    ]
    for p in candidates:
        if p.exists():
            return str(p)
    return str(candidates[0])


DB_PATH = _resolve_db_path()
TZ = timezone(timedelta(hours=8))  # Asia/Shanghai


def get_db():
    """Open a read-only SQLite connection."""
    uri = f"file:{DB_PATH}?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def ts_to_str(ts_ms):
    """Convert millisecond timestamp to readable string."""
    if not ts_ms:
        return None
    try:
        dt = datetime.fromtimestamp(ts_ms / 1000, tz=TZ)
        return dt.strftime("%Y-%m-%d %H:%M:%S")
    except (OSError, ValueError):
        return None


# --- Routes ---

@app.route("/")
@requires_auth
def index():
    return render_template("index.html")


@app.route("/api/projects")
@requires_auth
def api_projects():
    db = get_db()
    try:
        rows = db.execute(
            """
            SELECT p.id, p.worktree, p.name, p.vcs,
                   COUNT(s.id) as session_count
            FROM project p
            LEFT JOIN session s ON s.project_id = p.id
            GROUP BY p.id
            ORDER BY session_count DESC
            """
        ).fetchall()
        projects = []
        for r in rows:
            projects.append({
                "id": r["id"],
                "worktree": r["worktree"],
                "name": r["name"] or os.path.basename(r["worktree"] or ""),
                "vcs": r["vcs"],
                "session_count": r["session_count"],
            })
        return jsonify(projects)
    finally:
        db.close()


@app.route("/api/sessions")
@requires_auth
def api_sessions():
    project_id = request.args.get("project_id", "")
    search = request.args.get("search", "")
    page = int(request.args.get("page", 1))
    per_page = int(request.args.get("per_page", 50))
    show_sub = request.args.get("show_sub", "false") == "true"

    db = get_db()
    try:
        where_clauses = []
        params = []

        if project_id:
            where_clauses.append("s.project_id = ?")
            params.append(project_id)
        if search:
            where_clauses.append("s.title LIKE ?")
            params.append(f"%{search}%")
        if not show_sub:
            where_clauses.append("s.parent_id IS NULL")

        where_sql = ("WHERE " + " AND ".join(where_clauses)) if where_clauses else ""

        # Count
        count = db.execute(
            f"SELECT COUNT(*) as c FROM session s {where_sql}", params
        ).fetchone()["c"]

        # Fetch page
        rows = db.execute(
            f"""
            SELECT s.id, s.title, s.slug, s.directory, s.project_id,
                   s.parent_id, s.version, s.time_created, s.time_updated,
                   s.summary_additions, s.summary_deletions, s.summary_files,
                   p.worktree as project_path, p.name as project_name,
                   (SELECT COUNT(*) FROM message m WHERE m.session_id = s.id) as message_count
            FROM session s
            LEFT JOIN project p ON s.project_id = p.id
            {where_sql}
            ORDER BY s.time_created DESC
            LIMIT ? OFFSET ?
            """,
            params + [per_page, (page - 1) * per_page],
        ).fetchall()

        sessions = []
        for r in rows:
            sessions.append({
                "id": r["id"],
                "title": r["title"],
                "slug": r["slug"],
                "directory": r["directory"],
                "project_id": r["project_id"],
                "project_name": r["project_name"] or os.path.basename(r["project_path"] or ""),
                "project_path": r["project_path"],
                "parent_id": r["parent_id"],
                "version": r["version"],
                "time_created": ts_to_str(r["time_created"]),
                "time_created_raw": r["time_created"],
                "time_updated": ts_to_str(r["time_updated"]),
                "message_count": r["message_count"],
                "summary_additions": r["summary_additions"] or 0,
                "summary_deletions": r["summary_deletions"] or 0,
                "summary_files": r["summary_files"] or 0,
                "is_subagent": r["parent_id"] is not None,
            })

        return jsonify({
            "sessions": sessions,
            "total": count,
            "page": page,
            "per_page": per_page,
            "total_pages": (count + per_page - 1) // per_page,
        })
    finally:
        db.close()


@app.route("/api/stats")
@requires_auth
def api_stats():
    db = get_db()
    try:
        # Basic counts
        total_sessions = db.execute("SELECT COUNT(*) as c FROM session").fetchone()["c"]
        total_messages = db.execute("SELECT COUNT(*) as c FROM message").fetchone()["c"]
        main_sessions = db.execute("SELECT COUNT(*) as c FROM session WHERE parent_id IS NULL").fetchone()["c"]
        sub_sessions = total_sessions - main_sessions

        # Token & cost stats from assistant messages
        rows = db.execute(
            "SELECT data FROM message WHERE json_extract(data, '$.role') = 'assistant'"
        ).fetchall()

        total_input_tokens = 0
        total_output_tokens = 0
        total_reasoning_tokens = 0
        total_cache_read = 0
        total_cache_write = 0
        total_cost = 0.0
        model_stats = {}  # modelID -> {requests, input, output, cost}
        agent_stats = {}  # agent -> count
        provider_stats = {}  # providerID -> count

        for r in rows:
            try:
                d = json.loads(r["data"])
            except (json.JSONDecodeError, TypeError):
                continue

            tokens = d.get("tokens", {})
            inp = tokens.get("input", 0) or 0
            out = tokens.get("output", 0) or 0
            reasoning = tokens.get("reasoning", 0) or 0
            cache = tokens.get("cache", {})
            cr = cache.get("read", 0) or 0
            cw = cache.get("write", 0) or 0
            cost = d.get("cost", 0) or 0

            total_input_tokens += inp
            total_output_tokens += out
            total_reasoning_tokens += reasoning
            total_cache_read += cr
            total_cache_write += cw
            total_cost += cost

            model_id = d.get("modelID", "unknown")
            if model_id not in model_stats:
                model_stats[model_id] = {"requests": 0, "input": 0, "output": 0, "reasoning": 0, "cost": 0}
            model_stats[model_id]["requests"] += 1
            model_stats[model_id]["input"] += inp
            model_stats[model_id]["output"] += out
            model_stats[model_id]["reasoning"] += reasoning
            model_stats[model_id]["cost"] += cost

            agent = d.get("agent", "unknown")
            agent_stats[agent] = agent_stats.get(agent, 0) + 1

            provider = d.get("providerID", "unknown")
            provider_stats[provider] = provider_stats.get(provider, 0) + 1

        # Sessions per day (last 30 days)
        sessions_per_day = db.execute(
            """
            SELECT date(time_created / 1000, 'unixepoch', '+8 hours') as day,
                   COUNT(*) as count
            FROM session
            WHERE parent_id IS NULL
            GROUP BY day
            ORDER BY day
            """
        ).fetchall()

        # Sessions per project
        sessions_per_project = db.execute(
            """
            SELECT COALESCE(p.name, p.worktree, 'unknown') as name,
                   COUNT(s.id) as count
            FROM session s
            LEFT JOIN project p ON s.project_id = p.id
            WHERE s.parent_id IS NULL
            GROUP BY s.project_id
            ORDER BY count DESC
            """
        ).fetchall()

        return jsonify({
            "overview": {
                "total_sessions": total_sessions,
                "main_sessions": main_sessions,
                "sub_sessions": sub_sessions,
                "total_messages": total_messages,
                "total_input_tokens": total_input_tokens,
                "total_output_tokens": total_output_tokens,
                "total_reasoning_tokens": total_reasoning_tokens,
                "total_cache_read": total_cache_read,
                "total_cache_write": total_cache_write,
                "total_cost": round(total_cost, 4),
                "cache_hit_rate": round(total_cache_read / max(total_input_tokens, 1) * 100, 1),
            },
            "model_stats": [
                {"model": k, **v} for k, v in sorted(model_stats.items(), key=lambda x: -x[1]["requests"])
            ],
            "agent_stats": [
                {"agent": k, "count": v} for k, v in sorted(agent_stats.items(), key=lambda x: -x[1])
            ],
            "provider_stats": [
                {"provider": k, "count": v} for k, v in sorted(provider_stats.items(), key=lambda x: -x[1])
            ],
            "sessions_per_day": [
                {"day": r["day"], "count": r["count"]} for r in sessions_per_day
            ],
            "sessions_per_project": [
                {"name": r["name"], "count": r["count"]} for r in sessions_per_project
            ],
        })
    finally:
        db.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="OpenCode Session Browser")
    parser.add_argument("--mdns-domain", help="mDNS domain name (e.g., intme-sessions.local)")
    parser.add_argument("--port", type=int, default=5000, help="Port to listen on")
    args = parser.parse_args()

    print(f"📂 Database: {DB_PATH}")
    
    # Auth status
    if AUTH_USERNAME and AUTH_PASSWORD:
        print(f"🔒 Auth enabled (user: {AUTH_USERNAME})")
    else:
        print("⚠️  No auth - set OPENCODE_SERVER_USERNAME and OPENCODE_SERVER_PASSWORD")
    
    # mDNS setup
    zeroconf_service = None
    if args.mdns_domain:
        try:
            from zeroconf import ServiceInfo, Zeroconf
            hostname = socket.gethostname()
            local_ip = socket.gethostbyname(hostname)
            
            service_type = "_http._tcp.local."
            service_name = f"{args.mdns_domain}.{service_type}"
            
            info = ServiceInfo(
                service_type,
                service_name,
                addresses=[socket.inet_aton(local_ip)],
                port=args.port,
                properties={"path": "/"},
            )
            
            zeroconf = Zeroconf()
            zeroconf.register_service(info)
            zeroconf_service = zeroconf
            
            print(f"🌐 mDNS: http://{args.mdns_domain}:{args.port}")
            print(f"🌐 LAN:  http://{local_ip}:{args.port}")
        except ImportError:
            print("⚠️  zeroconf not installed - run: pip install zeroconf")
            print(f"🌐 LAN:  http://0.0.0.0:{args.port}")
    else:
        print(f"🌐 LAN:  http://0.0.0.0:{args.port}")
    
    try:
        app.run(host="0.0.0.0", port=args.port, debug=True, use_reloader=False)
    finally:
        if zeroconf_service:
            zeroconf_service.unregister_all_services()
            zeroconf_service.close()
