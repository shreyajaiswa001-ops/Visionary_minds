"""
NoticeX Integrated Backend Server
Combines:
- Pranjal's original REST APIs (Messages, Tasks, Status, Manual Updates, File Upload)
- AI Intelligence Pipeline (PyMuPDF OCR, Extraction, Semantic Matching, Deadline Change Detection)
- Traceable Change History & Cross-Source Conflict Resolution
- Dynamic Reminder Rescheduling
- NoticeX Demo Messenger Ingestion Bridge
"""

import os
import uuid
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional, Dict, Any, List
from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS
from werkzeug.utils import secure_filename
import requests

from database import get_db, init_db
from ai.ocr_engine import process_document
from ai.extractor import NoticeExtractor
from ai.matcher import NoticeMatcher
from reminder import check_reminders, reschedule_task

# Initialize App & Environment
app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 10 * 1024 * 1024  # 10 MB limit
CORS(app, resources={r"/*": {"origins": "*"}})

ROOT_DIR = Path(__file__).resolve().parent
UPLOAD_FOLDER = ROOT_DIR / "uploads"
UPLOAD_FOLDER.mkdir(exist_ok=True)

# Initialize AI Modules
extractor = NoticeExtractor()
matcher = NoticeMatcher()

# Run database setup & migration
init_db()


def now_str():
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def parse_json_safely(val):
    if not val:
        return []
    try:
        return json.loads(val)
    except Exception:
        return [val]


# ==========================================
# Pranjal's Original Routes (Full Compatibility)
# ==========================================

@app.route("/")
def home():
    return "NoticeX Backend is Running!"


@app.route("/messages", methods=["POST"])
def add_message():
    """
    Saves message and automatically triggers AI pipeline.
    """
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Send valid JSON data"}), 400

    group_name = data.get("group_name")
    message = data.get("message")
    received_time = data.get("received_time") or now_str()

    if not all([isinstance(v, str) and v.strip() for v in [group_name, message]]):
        return jsonify({"error": "group_name and message are required"}), 400

    # Save message in DB
    with get_db() as conn:
        cur = conn.execute("""
            INSERT INTO messages (group_name, message, received_time, source, sender_name, sender_role)
            VALUES (?, ?, ?, 'api', 'Teacher', 'teacher')
        """, (group_name, message, received_time))
        message_id = cur.lastrowid
        conn.commit()

    # Trigger AI Extraction & Matching
    result = process_notice_pipeline(
        raw_text=message,
        source_id=f"msg-{message_id}",
        source_title=group_name,
        sender_role="teacher",
        message_id=message_id,
        received_time=received_time
    )

    return jsonify({
        "status": "success",
        "message": "College message saved and processed by NoticeX AI!",
        "id": message_id,
        "ai_result": result,
    }), 201


@app.route("/tasks", methods=["POST"])
def create_task():
    """Manual task creation endpoint from Pranjal's API."""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Valid JSON required"}), 400

    task_name = data.get("task_name")
    due_date = data.get("due_date")
    message_id = data.get("message_id")
    priority = data.get("priority", "Important")
    location = data.get("location")
    req_docs = json.dumps(data.get("required_documents", []))

    if not isinstance(task_name, str) or not task_name.strip():
        return jsonify({"error": "Task name is required"}), 400
    if not isinstance(due_date, str) or not due_date.strip():
        return jsonify({"error": "Due date is required"}), 400
    if not isinstance(message_id, int) or isinstance(message_id, bool):
        return jsonify({"error": "Valid message ID required"}), 400

    with get_db() as conn:
        msg = conn.execute("SELECT id FROM messages WHERE id = ?", (message_id,)).fetchone()
        if msg is None:
            return jsonify({"error": "Message not found"}), 404

        cur = conn.execute("""
            INSERT INTO tasks (message_id, task_name, due_date, status, priority, location, required_documents, created_at)
            VALUES (?, ?, ?, 'Pending', ?, ?, ?, ?)
        """, (message_id, task_name.strip(), due_date.strip(), priority, location, req_docs, now_str()))
        task_id = cur.lastrowid

        # Record initial creation in history
        conn.execute("""
            INSERT INTO task_history (task_id, field_name, old_value, new_value, change_reason, source_id, changed_at)
            VALUES (?, 'task_created', NULL, ?, 'Task manually created', ?, ?)
        """, (task_id, due_date, f"msg-{message_id}", now_str()))
        conn.commit()

    return jsonify({
        "status": "success",
        "task_id": task_id,
        "message": "Task created successfully!",
    }), 201


@app.route("/tasks", methods=["GET"])
def view_tasks():
    """Retrieves all tasks with priority, documents, and conflict indicators."""
    status_filter = request.args.get("status")
    priority_filter = request.args.get("priority")

    query = """
        SELECT t.*, m.group_name, m.sender_name,
               (SELECT COUNT(*) FROM task_history h WHERE h.task_id = t.id) as history_count
        FROM tasks t
        LEFT JOIN messages m ON t.message_id = m.id
        WHERE 1=1
    """
    params = []
    if status_filter:
        query += " AND t.status = ?"
        params.append(status_filter)
    if priority_filter:
        query += " AND t.priority = ?"
        params.append(priority_filter)

    query += " ORDER BY t.id DESC"

    with get_db() as conn:
        rows = conn.execute(query, params).fetchall()
        tasks = []
        for r in rows:
            d = dict(r)
            d["required_documents"] = parse_json_safely(d.get("required_documents"))
            tasks.append(d)

    return jsonify(tasks)


@app.route("/tasks/<int:task_id>", methods=["GET"])
def get_task_details(task_id):
    """Fetches task details along with full audit change history."""
    with get_db() as conn:
        task = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        if not task:
            return jsonify({"error": "Task not found"}), 404

        history = conn.execute("""
            SELECT * FROM task_history WHERE task_id = ? ORDER BY id ASC
        """, (task_id,)).fetchall()

        conflicts = conn.execute("""
            SELECT * FROM conflicts WHERE task_id = ? ORDER BY id DESC
        """, (task_id,)).fetchall()

    task_dict = dict(task)
    task_dict["required_documents"] = parse_json_safely(task_dict.get("required_documents"))
    task_dict["history"] = [dict(h) for h in history]
    task_dict["conflicts"] = [dict(c) for c in conflicts]

    return jsonify(task_dict)


@app.route("/tasks/<int:task_id>/status", methods=["PUT"])
def update_task_status(task_id):
    data = request.get_json(silent=True) or {}
    status = data.get("status")
    if status not in ["Pending", "Completed"]:
        return jsonify({"error": "Status must be Pending or Completed"}), 400

    with get_db() as conn:
        cur = conn.execute("UPDATE tasks SET status = ?, updated_at = ? WHERE id = ?", (status, now_str(), task_id))
        if cur.rowcount == 0:
            return jsonify({"error": "Task not found"}), 404

        conn.execute("""
            INSERT INTO task_history (task_id, field_name, old_value, new_value, change_reason, source_id, changed_at)
            VALUES (?, 'status', NULL, ?, 'User marked status', 'manual', ?)
        """, (task_id, status, now_str()))
        conn.commit()

    return jsonify({
        "status": "success",
        "message": "Task status updated successfully!",
        "task_id": task_id,
        "status": status,
    })


@app.route("/tasks/<int:task_id>", methods=["PUT"])
def update_task(task_id):
    """
    Manual update of task details with history tracking and reminder rescheduling.
    """
    data = request.get_json(silent=True) or {}
    task_name = data.get("task_name")
    due_date = data.get("due_date")

    if not task_name or not task_name.strip():
        return jsonify({"error": "Task name is required"}), 400
    if not due_date or not due_date.strip():
        return jsonify({"error": "Due date is required"}), 400

    try:
        datetime.strptime(due_date.strip(), "%Y-%m-%d %H:%M")
    except ValueError:
        return jsonify({"error": "Date format must be YYYY-MM-DD HH:MM"}), 400

    with get_db() as conn:
        existing = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        if not existing:
            return jsonify({"error": "Task not found"}), 404

        old_due = existing["due_date"]
        cur = conn.execute("""
            UPDATE tasks
            SET task_name = ?, due_date = ?, updated_at = ?
            WHERE id = ?
        """, (task_name.strip(), due_date.strip(), now_str(), task_id))

        # Log change history
        conn.execute("""
            INSERT INTO task_history (task_id, field_name, old_value, new_value, change_reason, source_id, changed_at)
            VALUES (?, 'due_date', ?, ?, 'Manual update by user', 'manual', ?)
        """, (task_id, old_due, due_date.strip(), now_str()))
        conn.commit()

    # Reschedule reminders
    reschedule_task(task_id, due_date.strip())

    return jsonify({
        "status": "success",
        "message": "Task updated successfully!",
        "task_id": task_id,
        "task_name": task_name,
        "due_date": due_date,
    })


@app.route("/upload", methods=["POST"])
def upload_document():
    """
    Upload PDF circular or image with automatic PyMuPDF extraction and AI processing.
    """
    if "file" not in request.files:
        return jsonify({"error": "No file provided"}), 400

    file = request.files["file"]
    if file.filename == "":
        return jsonify({"error": "No file selected"}), 400

    allowed_extensions = {".pdf", ".png", ".jpg", ".jpeg", ".webp"}
    original_name = secure_filename(file.filename)
    extension = os.path.splitext(original_name)[1].lower()

    if extension not in allowed_extensions:
        return jsonify({"error": "Only PDF, PNG, JPG and JPEG files allowed"}), 400

    saved_name = f"{uuid.uuid4()}{extension}"
    file_path = UPLOAD_FOLDER / saved_name
    file.save(str(file_path))

    # Process Document with OCR / PyMuPDF
    doc_res = process_document(str(file_path))
    extracted_text = doc_res.get("text", "")

    # Save to documents table
    with get_db() as conn:
        conn.execute("""
            INSERT INTO documents (original_filename, saved_filename, file_path, extracted_text, page_count, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (original_name, saved_name, str(file_path), extracted_text, doc_res.get("page_count", 1), now_str()))
        conn.commit()

    ai_result = None
    if extracted_text:
        ai_result = process_notice_pipeline(
            raw_text=extracted_text,
            source_id=f"doc-{saved_name}",
            source_title=f"Circular: {original_name}",
            sender_role="teacher",
            attachment_name=original_name,
            attachment_url=f"/uploads/{saved_name}"
        )

    return jsonify({
        "status": "success",
        "message": "Document uploaded and processed successfully!",
        "original_filename": original_name,
        "saved_filename": saved_name,
        "extracted_text_preview": extracted_text[:300] if extracted_text else "",
        "ai_result": ai_result,
    }), 201


@app.route("/uploads/<path:filename>")
def serve_upload(filename):
    return send_from_directory(UPLOAD_FOLDER, filename)


# =======================================================
# Core Innovation: NoticeX Ingestion Bridge & AI Pipeline
# =======================================================

@app.route("/api/ingest/demo-message", methods=["POST"])
def ingest_demo_message():
    """
    Direct ingestion webhook for NoticeX Demo Messenger.
    Receives JSON messages or attachments, runs OCR + AI extraction + matching,
    detects deadline changes across sources, and reschedules reminders.
    """
    data = request.get_json(silent=True) or {}
    source_message_id = data.get("source_message_id")
    group_name = data.get("group_name", "College Announcements")
    text = data.get("text", "")
    sender_info = data.get("sender") or {}
    sender_name = sender_info.get("name", "Prof. Sharma")
    sender_role = sender_info.get("role", "teacher").lower()
    attachments = data.get("attachments", [])

    # Idempotency check: don't double process duplicate incoming request
    if source_message_id:
        with get_db() as conn:
            existing = conn.execute("SELECT id FROM messages WHERE source_message_id = ?", (source_message_id,)).fetchone()
            if existing:
                return jsonify({
                    "status": "success",
                    "action": "already_processed",
                    "message_id": existing["id"],
                    "note": "Message previously ingested and processed."
                }), 200

    # Handle attachments (PDF/Image)
    attachment_name = None
    attachment_url = None
    attachment_text = ""

    if attachments and len(attachments) > 0:
        att = attachments[0]
        attachment_name = att.get("name")
        attachment_url = att.get("url")
        local_path = att.get("local_path")

        # Extract text from attachment if available
        if local_path and os.path.exists(local_path):
            doc_res = process_document(local_path)
            attachment_text = doc_res.get("text", "")
        elif attachment_url:
            # Download temporarily if URL given
            try:
                r = requests.get(attachment_url, timeout=5)
                if r.status_code == 200:
                    temp_ext = Path(attachment_name or "temp.pdf").suffix
                    temp_path = UPLOAD_FOLDER / f"ingest_{uuid.uuid4().hex[:8]}{temp_ext}"
                    temp_path.write_bytes(r.content)
                    doc_res = process_document(str(temp_path))
                    attachment_text = doc_res.get("text", "")
            except Exception as e:
                print(f"[NoticeX] Could not fetch remote attachment: {e}")

    # Combine text for holistic AI extraction
    combined_text = text.strip()
    if attachment_text:
        combined_text = f"{combined_text}\n\n[Circular Attachment Content]:\n{attachment_text}".strip()

    # Save to messages table
    with get_db() as conn:
        cur = conn.execute("""
            INSERT INTO messages (group_name, message, received_time, source, source_message_id, sender_name, sender_role, has_attachment, attachment_name, attachment_url)
            VALUES (?, ?, ?, 'demo_messenger', ?, ?, ?, ?, ?, ?)
        """, (
            group_name,
            text,
            now_str(),
            source_message_id or str(uuid.uuid4()),
            sender_name,
            sender_role,
            1 if attachment_name else 0,
            attachment_name,
            attachment_url
        ))
        message_id = cur.lastrowid
        conn.commit()

    # Execute AI Intelligence Pipeline
    pipeline_result = process_notice_pipeline(
        raw_text=combined_text,
        source_id=source_message_id or f"msg-{message_id}",
        source_title=f"{group_name} ({sender_name})",
        sender_role=sender_role,
        message_id=message_id,
        received_time=now_str(),
        attachment_name=attachment_name,
        attachment_url=attachment_url
    )

    return jsonify({
        "status": "success",
        "action": pipeline_result.get("action"),
        "message_id": message_id,
        "detail": pipeline_result.get("detail"),
        "pipeline": pipeline_result,
    }), 201


def process_notice_pipeline(
    raw_text: str,
    source_id: str,
    source_title: str,
    sender_role: str,
    message_id: Optional[int] = None,
    received_time: Optional[str] = None,
    attachment_name: Optional[str] = None,
    attachment_url: Optional[str] = None
) -> Dict[str, Any]:
    """
    Executes the complete NoticeX AI intelligence workflow:
    1. Structured Extraction (Actionable task, deadline, location, docs, priority)
    2. Semantic Matching against active tasks
    3. Duplicate detection, deadline update, or conflict detection
    4. Database update, change history logging, and reminder rescheduling
    """
    # 1. AI Extraction
    extracted = extractor.extract(raw_text)

    if not extracted.get("is_actionable"):
        return {
            "action": "non_actionable",
            "detail": "Message classified as informational/non-actionable. No tasks required.",
            "extraction": extracted,
        }

    # 2. Retrieve existing pending tasks for matching
    with get_db() as conn:
        task_rows = conn.execute("SELECT * FROM tasks WHERE status = 'Pending'").fetchall()
        existing_tasks = [dict(r) for r in task_rows]

    # 3. Semantic Matcher Decision
    match_decision = matcher.match_notice(
        extracted=extracted,
        raw_text=raw_text,
        sender_role=sender_role,
        existing_tasks=existing_tasks
    )

    action = match_decision.get("action")

    # CASE A: DUPLICATE ANNOUNCEMENT
    if action == "duplicate":
        matched = match_decision["matched_task"]
        return {
            "action": "duplicate",
            "detail": f"Duplicate notice detected. Linked to existing Task #{matched['id']}: '{matched['task_name']}'.",
            "task_id": matched["id"],
            "similarity": match_decision["similarity_score"],
            "extraction": extracted,
        }

    # CASE B: CROSS-SOURCE DEADLINE EXTENSION OR UPDATE (Core Innovation)
    elif action == "update_deadline":
        matched = match_decision["matched_task"]
        task_id = matched["id"]
        change = match_decision["change_details"]
        field_changed = change["field"]
        old_val = change["old_value"]
        new_val = change["new_value"]
        reason = change["reason"]

        with get_db() as conn:
            # Update the task with new deadline/location
            conn.execute("""
                UPDATE tasks
                SET due_date = ?, location = coalesce(?, location), updated_at = ?
                WHERE id = ?
            """, (new_val, change.get("new_location"), now_str(), task_id))

            # Record in task change history
            conn.execute("""
                INSERT INTO task_history (task_id, field_name, old_value, new_value, change_reason, source_id, source_title, changed_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (task_id, field_changed, old_val, new_val, reason, source_id, source_title, now_str()))
            conn.commit()

        # Reschedule reminders
        reschedule_task(task_id, new_val)

        return {
            "action": "deadline_updated",
            "task_id": task_id,
            "task_name": matched["task_name"],
            "field": field_changed,
            "old_value": old_val,
            "new_value": new_val,
            "reason": reason,
            "source_title": source_title,
            "detail": f"Task #{task_id} deadline successfully updated from '{old_val}' to '{new_val}'. Reminders rescheduled.",
            "extraction": extracted,
        }

    # CASE C: CONFLICT DETECTED
    elif action == "conflict":
        matched = match_decision["matched_task"]
        task_id = matched["id"]
        conflict = match_decision["conflict_details"]

        with get_db() as conn:
            conn.execute("""
                INSERT INTO conflicts (task_id, field_name, value_a, value_b, source_a_id, source_b_id, details, status, detected_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, 'unresolved', ?)
            """, (task_id, conflict["field"], conflict["value_a"], conflict["value_b"], f"task-{task_id}", source_id, conflict["details"], now_str()))
            conn.execute("UPDATE tasks SET has_conflict = 1 WHERE id = ?", (task_id,))
            conn.commit()

        return {
            "action": "conflict_detected",
            "task_id": task_id,
            "conflict": conflict,
            "detail": f"Discrepancy detected: '{conflict['value_a']}' vs '{conflict['value_b']}'. Flagged for review.",
            "extraction": extracted,
        }

    # CASE D: CREATE NEW TASK
    else:
        task_name = extracted.get("task_name") or "New Academic Task"
        due_date = extracted.get("due_date") or (datetime.now() + timedelta(days=2)).strftime("%Y-%m-%d 17:00")
        priority = extracted.get("priority", "Important")
        location = extracted.get("location")
        docs_json = json.dumps(extracted.get("required_documents", []))
        category = extracted.get("category", "Assignment")
        confidence = extracted.get("confidence", 0.85)

        with get_db() as conn:
            cur = conn.execute("""
                INSERT INTO tasks (message_id, task_name, due_date, status, priority, category, location, required_documents, confidence, source_type, created_at)
                VALUES (?, ?, ?, 'Pending', ?, ?, ?, ?, ?, 'message', ?)
            """, (message_id, task_name, due_date, priority, category, location, docs_json, confidence, now_str()))
            task_id = cur.lastrowid

            # Initial creation record in history
            conn.execute("""
                INSERT INTO task_history (task_id, field_name, old_value, new_value, change_reason, source_id, source_title, changed_at)
                VALUES (?, 'created', NULL, ?, 'Extracted from notice announcement', ?, ?, ?)
            """, (task_id, due_date, source_id, source_title, now_str()))
            conn.commit()

        return {
            "action": "task_created",
            "task_id": task_id,
            "task_name": task_name,
            "due_date": due_date,
            "priority": priority,
            "location": location,
            "required_documents": extracted.get("required_documents", []),
            "detail": f"New actionable task #{task_id} '{task_name}' created with deadline {due_date}.",
            "extraction": extracted,
        }


# ==========================================
# Srushti's Frontend Supporting Endpoints
# ==========================================

@app.route("/api/tasks/<int:task_id>/history", methods=["GET"])
def get_task_history(task_id):
    """Returns chronological change history for a task."""
    with get_db() as conn:
        rows = conn.execute("SELECT * FROM task_history WHERE task_id = ? ORDER BY id ASC", (task_id,)).fetchall()
    return jsonify([dict(r) for r in rows])


@app.route("/api/conflicts", methods=["GET"])
def get_conflicts():
    """Lists all detected conflicts across sources."""
    with get_db() as conn:
        rows = conn.execute("""
            SELECT c.*, t.task_name
            FROM conflicts c
            LEFT JOIN tasks t ON c.task_id = t.id
            ORDER BY c.id DESC
        """).fetchall()
    return jsonify([dict(r) for r in rows])


@app.route("/api/conflicts/<int:conflict_id>/resolve", methods=["POST"])
def resolve_conflict(conflict_id):
    """Allows student/teacher to resolve a conflict by choosing the correct value."""
    data = request.get_json(silent=True) or {}
    chosen_value = data.get("chosen_value")
    if not chosen_value:
        return jsonify({"error": "chosen_value is required"}), 400

    with get_db() as conn:
        conflict = conn.execute("SELECT * FROM conflicts WHERE id = ?", (conflict_id,)).fetchone()
        if not conflict:
            return jsonify({"error": "Conflict not found"}), 404

        task_id = conflict["task_id"]
        field_name = conflict["field_name"]

        # Update task
        if field_name == "due_date":
            conn.execute("UPDATE tasks SET due_date = ?, has_conflict = 0 WHERE id = ?", (chosen_value, task_id))
            reschedule_task(task_id, chosen_value)
        elif field_name == "location":
            conn.execute("UPDATE tasks SET location = ?, has_conflict = 0 WHERE id = ?", (chosen_value, task_id))

        # Mark conflict as resolved
        conn.execute("""
            UPDATE conflicts SET status = 'resolved', resolved_at = ? WHERE id = ?
        """, (now_str(), conflict_id))

        # Log in history
        conn.execute("""
            INSERT INTO task_history (task_id, field_name, old_value, new_value, change_reason, source_id, changed_at)
            VALUES (?, ?, 'conflict_state', ?, 'Conflict manually resolved by user', 'user_resolution', ?)
        """, (task_id, field_name, chosen_value, now_str()))
        conn.commit()

    return jsonify({"status": "success", "message": "Conflict resolved successfully!"})


@app.route("/api/stats", methods=["GET"])
def get_dashboard_stats():
    """Summary statistics for the student dashboard."""
    with get_db() as conn:
        total_tasks = conn.execute("SELECT COUNT(*) n FROM tasks").fetchone()["n"]
        pending_tasks = conn.execute("SELECT COUNT(*) n FROM tasks WHERE status = 'Pending'").fetchone()["n"]
        completed_tasks = conn.execute("SELECT COUNT(*) n FROM tasks WHERE status = 'Completed'").fetchone()["n"]
        urgent_tasks = conn.execute("SELECT COUNT(*) n FROM tasks WHERE status = 'Pending' AND priority = 'Urgent'").fetchone()["n"]
        conflicts = conn.execute("SELECT COUNT(*) n FROM conflicts WHERE status = 'unresolved'").fetchone()["n"]
        total_messages = conn.execute("SELECT COUNT(*) n FROM messages").fetchone()["n"]

    return jsonify({
        "total_tasks": total_tasks,
        "pending_tasks": pending_tasks,
        "completed_tasks": completed_tasks,
        "urgent_tasks": urgent_tasks,
        "unresolved_conflicts": conflicts,
        "total_messages": total_messages,
    })


@app.route("/api/reminders", methods=["GET"])
def get_reminders_list():
    """Returns all logged reminders."""
    with get_db() as conn:
        rows = conn.execute("""
            SELECT r.*, t.task_name, t.priority
            FROM reminders r
            JOIN tasks t ON r.task_id = t.id
            ORDER BY r.id DESC LIMIT 50
        """).fetchall()
    return jsonify([dict(r) for r in rows])


if __name__ == "__main__":
    port = int(os.getenv("PORT", "5000"))
    print(f"[NoticeX] Integrated Backend starting on port {port}...")
    app.run(host="127.0.0.1", port=port, debug=True)
