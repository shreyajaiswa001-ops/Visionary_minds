from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS
from pathlib import Path
from datetime import datetime
from werkzeug.utils import secure_filename
import sqlite3
import threading
import requests as http_requests

BASE = Path(__file__).resolve().parent
DB = BASE / "noticex_demo.db"
UPLOADS = BASE / "uploads"
UPLOADS.mkdir(exist_ok=True)

app = Flask(__name__)
CORS(app)
app.config["MAX_CONTENT_LENGTH"] = 10 * 1024 * 1024

# ── AI Backend URL (change this if your AI backend runs on a different port) ──
AI_BACKEND = "http://127.0.0.1:5000"


def db():
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    return c


def init_db():
    with db() as c:
        c.execute(
            "CREATE TABLE IF NOT EXISTS messages("
            "id INTEGER PRIMARY KEY AUTOINCREMENT,"
            "group_name TEXT,"
            "sender TEXT,"
            "message TEXT,"
            "received_time TEXT,"
            "attachment_name TEXT)"
        )
        c.execute(
            "CREATE TABLE IF NOT EXISTS tasks("
            "id INTEGER PRIMARY KEY AUTOINCREMENT,"
            "message_id INTEGER,"
            "task_name TEXT,"
            "due_date TEXT,"
            "priority TEXT DEFAULT 'Normal',"
            "status TEXT DEFAULT 'Pending',"
            "created_at TEXT)"
        )


# ── Forward message to AI backend (runs in background thread so it never
#    blocks or crashes the demo messenger if the AI backend is unavailable) ──
def _forward_to_ai(group_name: str, text: str, sender: str,
                   attachment_name: str = None, attachment_url: str = None,
                   source_message_id: str = None):
    """
    Non-blocking: forward a demo message to the NoticeX AI ingestion endpoint.
    If the AI backend is down, this silently logs and returns — the demo
    messenger still works normally.
    """
    payload = {
        "source_message_id": source_message_id,
        "group_name": group_name,
        "text": text,
        "sender": {
            "name": sender,
            "role": "teacher" if sender not in ("Student",) else "student",
        },
        "attachments": (
            [{"name": attachment_name, "url": attachment_url}]
            if attachment_name else []
        ),
    }
    try:
        resp = http_requests.post(
            f"{AI_BACKEND}/api/ingest/demo-message",
            json=payload,
            timeout=8,
        )
        print(
            f"[NoticeX bridge] AI backend responded {resp.status_code}: "
            f"{resp.json().get('action', '?')}"
        )
    except Exception as exc:
        print(f"[NoticeX bridge] AI backend unavailable (demo still works): {exc}")


def forward_async(group_name, text, sender,
                  attachment_name=None, attachment_url=None,
                  source_message_id=None):
    """Launch _forward_to_ai in a daemon thread."""
    t = threading.Thread(
        target=_forward_to_ai,
        args=(group_name, text, sender, attachment_name,
              attachment_url, source_message_id),
        daemon=True,
    )
    t.start()


# ──────────────────────────────────────────────
# Routes (original logic preserved, forwarding added)
# ──────────────────────────────────────────────

@app.get("/")
def health():
    return jsonify(status="ok", service="NoticeX demo backend",
                   ai_backend=AI_BACKEND)


@app.get("/messages")
def messages():
    group = request.args.get("group")
    with db() as c:
        rows = c.execute(
            "SELECT * FROM messages"
            + (" WHERE group_name=?" if group else "")
            + " ORDER BY id",
            ((group,) if group else ()),
        ).fetchall()
    return jsonify([dict(r) for r in rows])


@app.post("/messages")
def add_message():
    d = request.get_json(silent=True) or {}
    msg = (d.get("message") or "").strip()
    if not msg:
        return jsonify(error="Message cannot be empty"), 400

    group_name = d.get("group_name", "General")
    sender = d.get("sender", "Student")
    received_time = datetime.now().isoformat(timespec="seconds")

    # 1. Save to local demo DB (original behaviour)
    with db() as c:
        cur = c.execute(
            "INSERT INTO messages(group_name,sender,message,received_time) "
            "VALUES(?,?,?,?)",
            (group_name, sender, msg, received_time),
        )
        row = c.execute(
            "SELECT * FROM messages WHERE id=?", (cur.lastrowid,)
        ).fetchone()
    saved = dict(row)

    # 2. Forward to AI backend asynchronously (non-blocking)
    source_id = f"demo-msg-{saved['id']}"
    forward_async(
        group_name=group_name,
        text=msg,
        sender=sender,
        source_message_id=source_id,
    )

    return jsonify(saved), 201


@app.post("/upload")
def upload():
    f = request.files.get("file")
    if not f or not f.filename:
        return jsonify(error="Choose a file first"), 400

    name = secure_filename(f.filename)
    if "." not in name or name.rsplit(".", 1)[1].lower() not in {
        "pdf", "png", "jpg", "jpeg", "txt"
    }:
        return jsonify(error="Allowed: PDF, PNG, JPG, JPEG, TXT"), 400

    saved_name = datetime.now().strftime("%Y%m%d%H%M%S%f") + "_" + name
    file_path = UPLOADS / saved_name
    f.save(file_path)

    group = request.form.get("group_name", "General")
    sender = request.form.get("sender", "Student")
    received_time = datetime.now().isoformat(timespec="seconds")

    # 1. Save to local demo DB (original behaviour)
    with db() as c:
        cur = c.execute(
            "INSERT INTO messages(group_name,sender,message,received_time,attachment_name) "
            "VALUES(?,?,?,?,?)",
            (group, sender, "Shared a file: " + name, received_time, saved_name),
        )
        row = c.execute(
            "SELECT * FROM messages WHERE id=?", (cur.lastrowid,)
        ).fetchone()
    saved_row = dict(row)

    # 2. Forward to AI backend with attachment info (non-blocking)
    attachment_url = f"{AI_BACKEND}/uploads/{saved_name}"
    # Also copy file to AI backend uploads so OCR can access it
    ai_upload_dir = Path(__file__).resolve().parents[2] / (
        "NoticeX_Backend_AI_Integrated (1)" +
        "/NoticeX_share_folder/uploads"
    )
    try:
        if ai_upload_dir.exists():
            import shutil
            shutil.copy2(str(file_path), str(ai_upload_dir / saved_name))
            # Use local path for OCR (faster than HTTP download)
            local_path = str(ai_upload_dir / saved_name)
        else:
            local_path = None
    except Exception:
        local_path = None

    def _forward_upload():
        payload = {
            "source_message_id": f"demo-upload-{saved_row['id']}",
            "group_name": group,
            "text": f"Uploaded notice: {name}",
            "sender": {
                "name": sender,
                "role": "teacher" if sender not in ("Student",) else "student",
            },
            "attachments": [{
                "name": name,
                "url": attachment_url,
                "local_path": local_path,
            }],
        }
        try:
            resp = http_requests.post(
                f"{AI_BACKEND}/api/ingest/demo-message",
                json=payload,
                timeout=15,
            )
            print(
                f"[NoticeX bridge] Upload forwarded, AI responded {resp.status_code}: "
                f"{resp.json().get('action', '?')}"
            )
        except Exception as exc:
            print(f"[NoticeX bridge] Upload forward failed (demo still works): {exc}")

    threading.Thread(target=_forward_upload, daemon=True).start()

    return jsonify(message=saved_row, filename=name), 201


@app.get("/uploads/<path:name>")
def get_upload(name):
    return send_from_directory(UPLOADS, name, as_attachment=True)


@app.get("/tasks")
def tasks():
    with db() as c:
        rows = c.execute("SELECT * FROM tasks ORDER BY id DESC").fetchall()
    return jsonify([dict(r) for r in rows])


@app.post("/tasks")
def add_task():
    d = request.get_json(silent=True) or {}
    name = (d.get("task_name") or "").strip()
    if not name:
        return jsonify(error="task_name is required"), 400
    with db() as c:
        cur = c.execute(
            "INSERT INTO tasks(message_id,task_name,due_date,priority,status,created_at) "
            "VALUES(?,?,?,?,?,?)",
            (
                d.get("message_id"),
                name,
                d.get("due_date"),
                d.get("priority", "Normal"),
                "Pending",
                datetime.now().isoformat(timespec="seconds"),
            ),
        )
        row = c.execute(
            "SELECT * FROM tasks WHERE id=?", (cur.lastrowid,)
        ).fetchone()
    return jsonify(dict(row)), 201


@app.put("/tasks/<int:task_id>")
def update_task(task_id):
    d = request.get_json(silent=True) or {}
    with db() as c:
        old = c.execute(
            "SELECT * FROM tasks WHERE id=?", (task_id,)
        ).fetchone()
        if not old:
            return jsonify(error="Task not found"), 404
        vals = (
            d.get("task_name", old["task_name"]),
            d.get("due_date", old["due_date"]),
            d.get("priority", old["priority"]),
            d.get("status", old["status"]),
            task_id,
        )
        c.execute(
            "UPDATE tasks SET task_name=?,due_date=?,priority=?,status=? WHERE id=?",
            vals,
        )
        row = c.execute(
            "SELECT * FROM tasks WHERE id=?", (task_id,)
        ).fetchone()
    return jsonify(dict(row))


@app.put("/tasks/<int:task_id>/status")
def status(task_id):
    d = request.get_json(silent=True) or {}
    with db() as c:
        cur = c.execute(
            "UPDATE tasks SET status=? WHERE id=?",
            (d.get("status", "Pending"), task_id),
        )
        if not cur.rowcount:
            return jsonify(error="Task not found"), 404
        row = c.execute(
            "SELECT * FROM tasks WHERE id=?", (task_id,)
        ).fetchone()
    return jsonify(dict(row))


# ── AI backend status check (used by frontend to show integration status) ──
@app.get("/ai-status")
def ai_status():
    try:
        r = http_requests.get(f"{AI_BACKEND}/", timeout=3)
        return jsonify(
            ai_backend=AI_BACKEND,
            connected=r.status_code == 200,
            message=r.text[:100],
        )
    except Exception as exc:
        return jsonify(
            ai_backend=AI_BACKEND,
            connected=False,
            error=str(exc),
        )


if __name__ == "__main__":
    init_db()
    print(f"NoticeX demo backend : http://127.0.0.1:5001")
    print(f"AI backend target    : {AI_BACKEND}")
    app.run(host="127.0.0.1", port=5001, debug=True)
