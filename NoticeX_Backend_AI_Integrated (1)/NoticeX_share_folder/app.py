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
import re
from datetime import datetime, timezone, date, timedelta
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
from push_service import (
    delete_subscription,
    get_public_key,
    notify_new_message,
    save_subscription,
    send_push,
    send_push_later,
    subscription_count,
)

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

    # Save to messages table (storing combined text so student UI sees circular content)
    stored_message = combined_text if attachment_text else text
    with get_db() as conn:
        cur = conn.execute("""
            INSERT INTO messages (group_name, message, received_time, source, source_message_id, sender_name, sender_role, has_attachment, attachment_name, attachment_url)
            VALUES (?, ?, ?, 'demo_messenger', ?, ?, ?, ?, ?, ?)
        """, (
            group_name,
            stored_message,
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

    # Notify subscribed NoticeX tabs/devices that a new demo message was ingested.
    # This is intentionally non-blocking and must never break the ingestion flow.
    try:
        notify_new_message(
            group_name=group_name,
            sender_name=sender_name,
            text=stored_message,
            message_id=message_id,
            attachment_name=attachment_name or "",
        )
    except Exception as exc:
        print(f"[NoticeX Push] Could not queue new-message notification: {exc}")

    return jsonify({
        "status": "success",
        "action": pipeline_result.get("action"),
        "message_id": message_id,
        "detail": pipeline_result.get("detail"),
        "pipeline": pipeline_result,
    }), 201


@app.get("/api/push/public-key")
def push_public_key():
    """Return the VAPID public key used by the NoticeX frontend."""
    try:
        return jsonify({"publicKey": get_public_key()})
    except Exception as exc:
        return jsonify({"error": f"Push notifications are unavailable: {exc}"}), 503


@app.post("/api/push/subscribe")
def push_subscribe():
    """Store or refresh a browser push subscription."""
    payload = request.get_json(silent=True) or {}
    subscription = payload.get("subscription") or payload
    try:
        save_subscription(subscription)
        return jsonify({
            "status": "success",
            "subscriptions": subscription_count(),
        }), 201
    except Exception as exc:
        return jsonify({"error": str(exc)}), 400


@app.post("/api/push/unsubscribe")
def push_unsubscribe():
    """Remove a browser push subscription."""
    payload = request.get_json(silent=True) or {}
    subscription = payload.get("subscription") or {}
    endpoint = payload.get("endpoint") or subscription.get("endpoint")
    if not endpoint:
        return jsonify({"error": "endpoint is required."}), 400
    delete_subscription(endpoint)
    return jsonify({
        "status": "success",
        "subscriptions": subscription_count(),
    })


@app.post("/api/push/test")
def push_test():
    """
    Send a test background notification. Add ?delay=10 to schedule it and
    close the NoticeX tab before the push arrives.
    """
    payload = request.get_json(silent=True) or {}
    title = str(payload.get("title") or "NoticeX test notification")
    body = str(payload.get("body") or "Background notifications are working.")
    delay = max(0, min(request.args.get("delay", 0, type=int) or 0, 60))
    tag = f"noticex-test-{uuid.uuid4().hex}"

    if delay:
        send_push_later(delay, title=title, body=body, url="/", tag=tag)
        return jsonify({
            "status": "scheduled",
            "delay": delay,
            "subscriptions": subscription_count(),
        }), 202

    result = send_push(title=title, body=body, url="/", tag=tag)
    return jsonify({"status": "sent", **result})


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


# =======================================================
# Srushti Frontend Bridge APIs
# These endpoints adapt the main SQLite/AI backend to
# match the API contract that Srushti's React frontend expects.
# =======================================================

# ---- Helper: Srushti-compatible notice analysis (rule-based, no AI import needed) ----

_CATEGORIES = ['Academic', 'Events', 'General', 'Examination', 'Placements', 'Scholarships']
_DATE_PATTERNS = [
    r'\b\d{1,2}[/-]\d{1,2}[/-]\d{2,4}\b',
    r'\b\d{1,2}(?:st|nd|rd|th)?\s+(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\s+\d{4}\b',
    r'\b(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\s+\d{1,2}(?:st|nd|rd|th)?,?\s+\d{4}\b'
]
_MONTHS = {m.lower(): i for i, m in enumerate(['January','February','March','April','May','June','July','August','September','October','November','December'], 1)}


def _parse_date_str(raw):
    raw = raw.strip().replace(',', '')
    raw = re.sub(r'(\d+)(?:st|nd|rd|th)\b', r'\1', raw, flags=re.I)
    for fmt in ('%d/%m/%Y', '%d-%m-%Y', '%m/%d/%Y', '%m-%d-%Y', '%d/%m/%y', '%d-%m-%y',
                '%d %B %Y', '%d %b %Y', '%B %d %Y', '%b %d %Y'):
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            pass
    return None


def _extract_dates_frontend(text):
    """Extract dates from notice text for the frontend (Srushti-compatible format)."""
    found = []
    seen = set()
    deadline_words = ('deadline', 'due', 'submit by', 'submission', 'last date',
                      'register by', 'before', 'on or before', 'no later than', 'till', 'until')
    for pattern in _DATE_PATTERNS:
        for match in re.finditer(pattern, text or '', flags=re.IGNORECASE):
            raw = match.group(0)
            parsed = _parse_date_str(raw)
            if not parsed:
                cleaned = re.sub(r'\s+', ' ', raw.replace(',', ' ')).strip()
                parsed = _parse_date_str(cleaned)
            if not parsed:
                continue
            iso = parsed.isoformat()
            if iso in seen:
                continue
            seen.add(iso)
            start = max(0, match.start() - 100)
            end = min(len(text), match.end() + 100)
            context = (text or '')[start:end].strip()
            is_deadline = any(word in context.lower() for word in deadline_words)
            found.append({
                'date': iso,
                'original_text': raw,
                'context': context,
                'is_deadline': is_deadline,
                'days_remaining': (parsed - date.today()).days
            })
    found.sort(key=lambda item: item['date'])
    return found


def _suggest_category(text):
    lower = (text or '').lower()
    mapping = {
        'Examination': ['exam', 'examination', 'hall ticket', 'timetable', 'semester', 'result', 'assessment'],
        'Placements': ['placement', 'campus drive', 'recruitment', 'job', 'company', 'interview', 'aptitude test'],
        'Scholarships': ['scholarship', 'financial aid', 'fellowship', 'stipend'],
        'Events': ['event', 'workshop', 'seminar', 'guest lecture', 'competition', 'fest', 'webinar', 'register'],
        'Academic': ['assignment', 'project', 'submit', 'submission', 'practical', 'lab', 'course', 'attendance', 'academic']
    }
    for category, keywords in mapping.items():
        if any(word in lower for word in keywords):
            return category
    return 'General'


def _extract_action_items(text):
    actions = []
    action_words = ('submit', 'complete', 'register', 'attend', 'bring', 'upload', 'download',
                    'verify', 'contact', 'pay', 'apply', 'prepare', 'report', 'visit', 'collect',
                    'fill', 'check', 'join')
    for sentence in re.split(r'(?<=[.!?])\s+|\n+', text or ''):
        sentence = re.sub(r'\s+', ' ', sentence).strip(' -•\t')
        if len(sentence) >= 12 and any(word in sentence.lower() for word in action_words):
            if sentence not in actions:
                actions.append(sentence[:350])
        if len(actions) >= 10:
            break
    return actions


def _analyze_notice_text(text):
    """Run rule-based notice analysis — compatible with Srushti's frontend response shape."""
    text = str(text or '').strip()
    detected_dates = _extract_dates_frontend(text)
    deadlines = [item for item in detected_dates if item['is_deadline']]
    actions = _extract_action_items(text)
    lower = text.lower()
    urgent_words = ['urgent', 'immediately', 'asap', 'final warning', 'mandatory', 'last date', 'deadline']
    near_deadline = any(0 <= item['days_remaining'] <= 3 for item in deadlines)
    if any(word in lower for word in urgent_words) or near_deadline:
        urgency, reason = 'High', 'Urgent wording or a deadline within the next three days was detected.'
    elif deadlines or actions:
        urgency, reason = 'Medium', 'The notice contains an action, deadline, or important academic keyword.'
    else:
        urgency, reason = 'Low', 'No urgent wording or clear near-term deadline was detected.'
    confidence = 0.55
    if len(text) > 80:
        confidence += 0.08
    if detected_dates:
        confidence += 0.12
    if actions:
        confidence += 0.10
    if any(word in lower for word in urgent_words):
        confidence += 0.08
    return {
        'category': _suggest_category(text),
        'urgency': urgency,
        'urgency_reason': reason,
        'detected_dates': detected_dates,
        'deadlines': deadlines,
        'action_items': actions,
        'confidence': round(min(confidence, 0.95), 2),
        'analysis_method': 'NoticeX AI + Rule-based text analysis'
    }


def _notice_normalize(value):
    return re.sub(r'[^a-z0-9]+', ' ', str(value or '').lower()).strip()


def _title_similarity(a, b):
    from difflib import SequenceMatcher
    a_norm, b_norm = _notice_normalize(a), _notice_normalize(b)
    if not a_norm or not b_norm:
        return 0.0
    return SequenceMatcher(None, a_norm, b_norm).ratio()


def _deadlines_for_notice(notice):
    analysis = notice.get('analysis') or {}
    values = set()
    for item in analysis.get('deadlines', []) or []:
        if item.get('date'):
            values.add(item['date'])
    if notice.get('deadline'):
        values.add(str(notice['deadline'])[:10])
    return values


def _find_related_notice(notices_list, title, description):
    combined = _notice_normalize(title + ' ' + description[:180])
    best, best_score = None, 0.0
    for notice in notices_list:
        score = _title_similarity(title, notice.get('title', ''))
        existing = _notice_normalize(notice.get('title', '') + ' ' + str(notice.get('description', ''))[:180])
        words_a, words_b = set(combined.split()), set(existing.split())
        overlap = len(words_a & words_b) / max(1, len(words_a | words_b))
        score = max(score, overlap)
        if score > best_score:
            best, best_score = notice, score
    return best if best_score >= 0.62 else None


# ---------- Notices Storage (in SQLite, a "notices" table) ----------

def _ensure_notices_table():
    """Create a notices table in the existing SQLite DB if it doesn't exist."""
    with get_db() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS notices (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                description TEXT,
                category TEXT DEFAULT 'General',
                deadline TEXT,
                analysis TEXT,
                created_at TEXT,
                updated_at TEXT,
                duplicate_match INTEGER DEFAULT 0,
                related_notice_id TEXT
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS notice_changes (
                id TEXT PRIMARY KEY,
                notice_id TEXT,
                title TEXT,
                type TEXT,
                change_type TEXT,
                old_value TEXT,
                new_value TEXT,
                details TEXT,
                created_at TEXT
            )
        """)
        conn.commit()


# Run once on startup
_ensure_notices_table()


def _db_notices_list():
    with get_db() as conn:
        notice_rows = conn.execute("SELECT * FROM notices ORDER BY created_at DESC").fetchall()
        # Also include messages that arrived from the demo messenger or API!
        msg_rows = conn.execute("""
            SELECT m.*, t.task_name, t.due_date, t.priority as task_priority, t.category as task_category, t.location
            FROM messages m
            LEFT JOIN tasks t ON t.message_id = m.id
            ORDER BY m.id DESC
        """).fetchall()

    result = []
    seen_titles = set()

    for r in notice_rows:
        d = dict(r)
        d['analysis'] = json.loads(d['analysis']) if d.get('analysis') else {}
        d['duplicate_match'] = bool(d.get('duplicate_match'))
        result.append(d)
        seen_titles.add(_notice_normalize(d.get('title', '')))

    for m in msg_rows:
        msg_dict = dict(m)
        text = msg_dict.get('message', '')
        created = msg_dict.get('received_time') or now_str()
        category = msg_dict.get('task_category') or _suggest_category(text)
        deadline = msg_dict.get('due_date')
        location = msg_dict.get('location')

        # If this message was matched to update an existing task or didn't directly spawn a task,
        # extract date & location from its text/OCR content so the notice hub shows full details!
        if not deadline:
            dates = _extract_dates_frontend(text)
            if dates:
                deadline = dates[0]['date']
        if not location:
            loc_match = re.search(r'(?:venue|location|room|hall|lab|auditorium|teams|zoom)[\s:]+([A-Za-z0-9\s\(\)]+?)(?:\.|\n|$)', text, re.I)
            if loc_match:
                location = loc_match.group(1).strip()[:40]

        title = msg_dict.get('task_name')
        if not title:
            # Generate a meaningful title from group and text content
            if 'keynote' in text.lower():
                title = "Keynote Session & Seminar"
            elif 'placement' in text.lower() or 'internship' in text.lower():
                title = "Placement & Internship Drive"
            elif 'scholarship' in text.lower():
                title = "Scholarship Document Submission"
            elif 'exam' in text.lower():
                title = "Examination Circular"
            else:
                title = f"Notice: {msg_dict.get('group_name', 'Campus Update')}"

        norm = _notice_normalize(title + str(msg_dict.get('id')))
        if norm in seen_titles:
            continue
        seen_titles.add(norm)

        if deadline and len(deadline) > 10:
            deadline = deadline[:10]

        analysis = _analyze_notice_text(text)
        analysis['category'] = category

        # Construct clear student-friendly description with full details
        desc_parts = [text]
        if deadline:
            desc_parts.append(f"📅 Deadline / Event Date: {deadline}")
        if location:
            desc_parts.append(f"📍 Venue / Location: {location}")
        if msg_dict.get('group_name'):
            desc_parts.append(f"👥 Source: {msg_dict.get('group_name')} ({msg_dict.get('sender_name', 'Teacher')})")
        full_description = "\n\n".join(desc_parts)

        result.append({
            'id': f"msg-notice-{msg_dict['id']}",
            'title': title,
            'description': full_description,
            'category': category,
            'deadline': deadline,
            'location': location,
            'analysis': analysis,
            'created_at': created,
            'updated_at': created,
            'duplicate_match': False,
            'source_group': msg_dict.get('group_name'),
            'sender_name': msg_dict.get('sender_name')
        })

    return result


def _db_changes_list():
    with get_db() as conn:
        rows = conn.execute("SELECT * FROM notice_changes ORDER BY created_at DESC LIMIT 200").fetchall()
        # Also include task_history changes so deadline updates show up in Srushti's UI!
        hist_rows = conn.execute("""
            SELECT h.*, t.task_name
            FROM task_history h
            JOIN tasks t ON h.task_id = t.id
            WHERE h.field_name IN ('due_date', 'task_created', 'created') OR h.change_reason LIKE '%deadline%' OR h.change_reason LIKE '%extend%'
            ORDER BY h.id DESC LIMIT 100
        """).fetchall()

    result = []
    for r in rows:
        d = dict(r)
        for field in ('old_value', 'new_value'):
            try:
                d[field] = json.loads(d[field]) if d.get(field) else d.get(field)
            except Exception:
                pass
        result.append(d)

    for h in hist_rows:
        hd = dict(h)
        old_val = [hd['old_value']] if hd.get('old_value') else []
        new_val = [hd['new_value']] if hd.get('new_value') else []
        result.append({
            'id': f"hist-{hd['id']}",
            'notice_id': str(hd['task_id']),
            'notice_title': hd.get('task_name') or 'Task deadline update',
            'title': hd.get('task_name') or 'Task deadline update',
            'change_type': 'deadline_changed',
            'type': 'deadline_changed',
            'old_deadlines': old_val,
            'new_deadlines': new_val,
            'message': hd.get('change_reason') or 'Deadline updated via NoticeX AI',
            'detected_at': hd.get('changed_at') or now_str(),
            'created_at': hd.get('changed_at') or now_str()
        })

    return result


def _db_add_notice(notice):
    with get_db() as conn:
        conn.execute("""
            INSERT INTO notices (id, title, description, category, deadline, analysis, created_at, updated_at, duplicate_match, related_notice_id)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            notice['id'], notice['title'], notice.get('description', ''),
            notice.get('category', 'General'), notice.get('deadline'),
            json.dumps(notice.get('analysis', {})),
            notice.get('created_at'), notice.get('updated_at'),
            1 if notice.get('duplicate_match') else 0,
            notice.get('related_notice_id')
        ))
        conn.commit()


def _db_update_notice(notice):
    with get_db() as conn:
        conn.execute("""
            UPDATE notices SET title=?, description=?, category=?, deadline=?, analysis=?, updated_at=?, duplicate_match=?, related_notice_id=?
            WHERE id=?
        """, (
            notice['title'], notice.get('description', ''),
            notice.get('category', 'General'), notice.get('deadline'),
            json.dumps(notice.get('analysis', {})),
            notice.get('updated_at'),
            1 if notice.get('duplicate_match') else 0,
            notice.get('related_notice_id'),
            notice['id']
        ))
        conn.commit()


def _db_add_change(notice_id, title, change_type, old_value, new_value, details):
    change_id = str(uuid.uuid4())
    created = datetime.now().isoformat(timespec='seconds')
    with get_db() as conn:
        conn.execute("""
            INSERT INTO notice_changes (id, notice_id, title, type, change_type, old_value, new_value, details, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            change_id, notice_id, title,
            change_type, change_type,
            json.dumps(sorted(old_value)) if isinstance(old_value, (list, set)) else json.dumps(old_value),
            json.dumps(sorted(new_value)) if isinstance(new_value, (list, set)) else json.dumps(new_value),
            details, created
        ))
        conn.commit()
    return {
        'id': change_id, 'notice_id': notice_id, 'title': title,
        'type': change_type, 'change_type': change_type,
        'old_value': sorted(old_value) if isinstance(old_value, (list, set)) else old_value,
        'new_value': sorted(new_value) if isinstance(new_value, (list, set)) else new_value,
        'details': details, 'created_at': created
    }


# ---------- Srushti Frontend Endpoints ----------

@app.get('/api/categories')
def bridge_get_categories():
    """Return available notice categories (Srushti frontend)."""
    return jsonify({'categories': _CATEGORIES})


@app.get('/api/notices')
def bridge_get_notices():
    """Return all saved notices (Srushti frontend)."""
    notices = _db_notices_list()
    return jsonify({'notices': notices})


@app.get('/api/notice-changes')
def bridge_get_notice_changes():
    """Return detected notice change history (Srushti frontend)."""
    changes = _db_changes_list()
    return jsonify({'changes': changes})


@app.post('/api/analyze-notice')
def bridge_analyze_notice():
    """
    Analyze notice text using the AI extractor and return Srushti-compatible result.
    """
    payload = request.get_json(silent=True) or {}
    text = str(payload.get('text') or payload.get('description') or '').strip()
    if not text:
        return jsonify({'error': 'Please provide notice text to analyze.'}), 400

    # Use main AI extractor for richer analysis
    try:
        ai_extracted = extractor.extract(text)
    except Exception:
        ai_extracted = {}

    # Merge with rule-based analysis for frontend-compatible shape
    analysis = _analyze_notice_text(text)

    # Overlay AI extraction results where available
    if ai_extracted.get('category') and ai_extracted['category'] in _CATEGORIES:
        analysis['category'] = ai_extracted['category']
    if ai_extracted.get('due_date'):
        deadline_date = ai_extracted['due_date'][:10]
        try:
            parsed_dl = date.fromisoformat(deadline_date)
            ai_deadline_item = {
                'date': deadline_date,
                'original_text': ai_extracted['due_date'],
                'context': text[:150],
                'is_deadline': True,
                'days_remaining': (parsed_dl - date.today()).days
            }
            if not any(d['date'] == deadline_date for d in analysis['deadlines']):
                analysis['deadlines'].insert(0, ai_deadline_item)
                analysis['detected_dates'].insert(0, ai_deadline_item)
        except Exception:
            pass
    if ai_extracted.get('action_items'):
        for item in ai_extracted['action_items']:
            if item and item not in analysis['action_items']:
                analysis['action_items'].insert(0, item)

    title = str(payload.get('title') or '').strip()
    related = None
    potential_changes = []
    if title:
        notices_list = _db_notices_list()
        related = _find_related_notice(notices_list, title, text)
        if related:
            old_deadlines = _deadlines_for_notice(related)
            new_deadlines = {d['date'] for d in analysis['deadlines']}
            if old_deadlines != new_deadlines and (old_deadlines or new_deadlines):
                potential_changes.append({
                    'type': 'deadline_changed',
                    'old_value': sorted(old_deadlines),
                    'new_value': sorted(new_deadlines),
                    'details': 'A possible deadline change was detected. Confirm against the original notice.'
                })

    return jsonify({
        **analysis,
        'analysis': analysis,
        'related_notice_id': related.get('id') if related else None,
        'potential_changes': potential_changes
    })


@app.post('/api/upload-pdf')
def bridge_upload_pdf():
    """
    Upload a PDF notice — uses the main AI OCR pipeline, returns Srushti-compatible response.
    """
    uploaded = request.files.get('file')
    if not uploaded:
        return jsonify({'error': 'Choose a PDF file first.'}), 400
    if not uploaded.filename.lower().endswith('.pdf'):
        return jsonify({'error': 'Only PDF files are supported.'}), 400

    # Save to uploads folder and use the main AI OCR engine
    original_name = secure_filename(uploaded.filename)
    saved_name = f"{uuid.uuid4()}.pdf"
    file_path = UPLOAD_FOLDER / saved_name
    uploaded.save(str(file_path))

    try:
        doc_res = process_document(str(file_path))
        extracted_text = doc_res.get('text', '').strip()
        page_count = doc_res.get('page_count', 1)
    except Exception as exc:
        return jsonify({'error': f'Could not read this PDF: {str(exc)}'}), 400

    if not extracted_text:
        return jsonify({'error': 'No readable text found in this PDF.'}), 422

    # Save to documents table
    with get_db() as conn:
        conn.execute("""
            INSERT INTO documents (original_filename, saved_filename, file_path, extracted_text, page_count, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (original_name, saved_name, str(file_path), extracted_text, page_count, now_str()))
        conn.commit()

    analysis = _analyze_notice_text(extracted_text)
    # Enrich with AI extractor
    try:
        ai_extracted = extractor.extract(extracted_text)
        if ai_extracted.get('category') and ai_extracted['category'] in _CATEGORIES:
            analysis['category'] = ai_extracted['category']
        if ai_extracted.get('due_date'):
            deadline_date = ai_extracted['due_date'][:10]
            try:
                parsed_dl = date.fromisoformat(deadline_date)
                ai_deadline_item = {
                    'date': deadline_date,
                    'original_text': ai_extracted['due_date'],
                    'context': extracted_text[:150],
                    'is_deadline': True,
                    'days_remaining': (parsed_dl - date.today()).days
                }
                if not any(d['date'] == deadline_date for d in analysis['deadlines']):
                    analysis['deadlines'].insert(0, ai_deadline_item)
                    analysis['detected_dates'].insert(0, ai_deadline_item)
            except Exception:
                pass
    except Exception:
        pass

    stem = Path(original_name).stem.replace('_', ' ').replace('-', ' ').strip()
    title = stem or 'Uploaded Notice'

    return jsonify({
        'text': extracted_text,
        'extracted_text': extracted_text,
        'title': title,
        'page_count': page_count,
        'analysis': analysis,
        **analysis
    })


@app.post('/api/notices')
def bridge_create_notice():
    """
    Save a notice (from Srushti's frontend). Detects duplicates and deadline changes.
    Also runs the AI pipeline to create a task if actionable.
    """
    payload = request.get_json(silent=True) or {}
    title = str(payload.get('title') or '').strip()
    description = str(payload.get('description') or payload.get('text') or '').strip()
    category = str(payload.get('category') or '').strip()
    deadline_raw = payload.get('deadline') or None

    if not title:
        return jsonify({'error': 'Notice title is required.'}), 400
    if not description:
        return jsonify({'error': 'Notice description is required.'}), 400
    if category not in _CATEGORIES:
        category = _suggest_category(title + ' ' + description)

    analysis = _analyze_notice_text(description)
    analysis['category'] = category

    deadline = None
    if deadline_raw:
        try:
            deadline = date.fromisoformat(str(deadline_raw)[:10]).isoformat()
            deadline_item = {
                'date': deadline,
                'original_text': 'Selected deadline',
                'context': description[:250],
                'is_deadline': True,
                'days_remaining': (date.fromisoformat(deadline) - date.today()).days
            }
            analysis['deadlines'] = [item for item in analysis.get('deadlines', []) if item.get('date') != deadline]
            analysis['deadlines'].insert(0, deadline_item)
            analysis['detected_dates'] = [item for item in analysis.get('detected_dates', []) if item.get('date') != deadline]
            analysis['detected_dates'].insert(0, deadline_item)
        except ValueError:
            return jsonify({'error': 'Deadline must be a valid date in YYYY-MM-DD format.'}), 400

    notices_list = _db_notices_list()
    norm_title = _notice_normalize(title)
    norm_description = _notice_normalize(description)

    # Exact duplicate check
    for existing in notices_list:
        same_title = _notice_normalize(existing.get('title', '')) == norm_title
        same_text = _notice_normalize(existing.get('description', '')) == norm_description
        if same_title and same_text:
            existing['duplicate_match'] = True
            return jsonify({
                'notice': existing,
                'duplicate_match': True,
                'message': 'This notice is already saved.',
                'changes': []
            })

    related = _find_related_notice(notices_list, title, description)
    changes = []
    if related:
        old_deadlines = _deadlines_for_notice(related)
        new_deadlines = _deadlines_for_notice({'deadline': deadline, 'analysis': analysis})
        if old_deadlines != new_deadlines and (old_deadlines or new_deadlines):
            change = _db_add_change(
                related.get('id'), related.get('title', title),
                'deadline_changed', old_deadlines, new_deadlines,
                'A related notice has a different deadline. Review the source notice to confirm the change.'
            )
            changes.append(change)
        old_actions = set(_notice_normalize(x) for x in (related.get('analysis') or {}).get('action_items', []))
        new_actions = set(_notice_normalize(x) for x in analysis.get('action_items', []))
        if old_actions != new_actions and (old_actions or new_actions):
            change = _db_add_change(
                related.get('id'), related.get('title', title),
                'instructions_updated', sorted(old_actions), sorted(new_actions),
                'Instructions or action items differ from a previously saved related notice.'
            )
            changes.append(change)

    created = datetime.now().isoformat(timespec='seconds')
    notice = {
        'id': str(uuid.uuid4()),
        'title': title,
        'description': description,
        'category': category,
        'deadline': deadline,
        'analysis': analysis,
        'created_at': created,
        'updated_at': created,
        'duplicate_match': False,
        'related_notice_id': related.get('id') if related else None
    }
    _db_add_notice(notice)

    # Also trigger the AI pipeline to extract tasks from this notice
    try:
        pipeline_text = description
        process_notice_pipeline(
            raw_text=pipeline_text,
            source_id=f"notice-{notice['id']}",
            source_title=title,
            sender_role="teacher",
            received_time=created
        )
    except Exception as exc:
        print(f"[NoticeX] AI pipeline on notice save failed (non-critical): {exc}")

    return jsonify({
        'notice': notice,
        'duplicate_match': False,
        'changes': changes,
        'message': 'Notice saved successfully.'
    }), 201


@app.errorhandler(413)
def file_too_large(_error):
    return jsonify({'error': 'File is too large. Maximum upload size is 10 MB.'}), 413


if __name__ == "__main__":
    port = int(os.getenv("PORT", "5000"))
    print(f"[NoticeX] Integrated Backend starting on port {port}...")
    app.run(host="127.0.0.1", port=port, debug=True)
