# NoticeX — Complete Backend & AI API Contract

## Base URL
`http://127.0.0.1:5000`

## Database
SQLite — `noticex.db` (with automatic schema migration)

## Standard Date & Time Format
`YYYY-MM-DD HH:MM`  
*Example:* `2026-10-30 17:00`

---

## 🎨 Theme Colors (For Srushti's Frontend)
- **Primary Background:** `#0B1220`
- **Card Background:** `#142137`
- **Secondary Surface:** `#172338`
- **Primary Accent:** `#55E6C1` (Mint green)
- **Main Text:** `#F2F7FF`
- **Secondary Text:** `#A9B8CC`
- **Borders:** `#26364B`
- **Urgent Badge:** `#FF647C`
- **Important Badge:** `#FFB86B`
- **Normal Badge:** `#55E6C1`

---

## 🧠 Core AI Intelligence Endpoints

### 1. Ingest Message / Attachment (NoticeX Demo Messenger Bridge)
`POST /api/ingest/demo-message`

Used by NoticeX Demo Messenger (and any connected chat stream) to ingest notices, attachments, and run OCR, AI extraction, duplicate detection, and cross-source deadline updates.

#### Request JSON:
```json
{
  "source": "noticex_demo_messenger",
  "source_message_id": "demo-msg-1234",
  "group_id": "ai-ds-announcements",
  "group_name": "AI & DS Announcements",
  "sender": {
    "id": "prof-sharma",
    "name": "Prof. Sharma",
    "role": "teacher"
  },
  "message_type": "text",
  "text": "Students, submit your AI project report on Wednesday at 3:00 PM in Lab 302. Bring your college ID card.",
  "timestamp": "2026-10-25T10:00:00Z",
  "attachments": [
    {
      "name": "circular.pdf",
      "url": "http://127.0.0.1:5001/uploads/xyz.pdf",
      "local_path": "C:/path/to/uploads/xyz.pdf"
    }
  ]
}
```

#### Response (HTTP 201):
```json
{
  "status": "success",
  "action": "task_created",
  "message_id": 12,
  "detail": "New actionable task #7 'Submit AI Project Report' created with deadline 2026-10-28 15:00.",
  "pipeline": {
    "action": "task_created",
    "task_id": 7,
    "task_name": "Submit AI Project Report",
    "due_date": "2026-10-28 15:00",
    "priority": "Important",
    "location": "Lab 302",
    "required_documents": ["College ID card"]
  }
}
```

*When a subsequent update message or PDF circular arrives (e.g. "Deadline extended to Friday at 5:00 PM"):*
```json
{
  "status": "success",
  "action": "deadline_updated",
  "message_id": 13,
  "detail": "Task #7 deadline successfully updated from '2026-10-28 15:00' to '2026-10-30 17:00'. Reminders rescheduled.",
  "pipeline": {
    "action": "deadline_updated",
    "task_id": 7,
    "old_value": "2026-10-28 15:00",
    "new_value": "2026-10-30 17:00",
    "reason": "Deadline update detected: 'extended'"
  }
}
```

---

### 2. Get Task Audit & Change History (Traceability)
`GET /api/tasks/<task_id>/history`

Returns the complete chronological audit log of all changes, deadline extensions, and sources that modified this task.

#### Response (HTTP 200):
```json
[
  {
    "id": 1,
    "task_id": 7,
    "field_name": "created",
    "old_value": null,
    "new_value": "2026-10-28 15:00",
    "change_reason": "Extracted from notice announcement",
    "source_title": "AI & DS Announcements (Prof. Sharma)",
    "changed_at": "2026-10-25 03:55"
  },
  {
    "id": 2,
    "task_id": 7,
    "field_name": "due_date",
    "old_value": "2026-10-28 15:00",
    "new_value": "2026-10-30 17:00",
    "change_reason": "Deadline update detected: 'extended'",
    "source_title": "AI & DS Announcements (Prof. Sharma)",
    "changed_at": "2026-10-25 03:56"
  }
]
```

---

### 3. Get Discrepancies & Conflicts
`GET /api/conflicts`

Returns all cross-source conflicts (e.g., Teacher announcement says Friday 5 PM, but circular or another message claims Thursday 10 AM).

#### Response (HTTP 200):
```json
[
  {
    "id": 1,
    "task_id": 7,
    "task_name": "Submit AI Project Report",
    "field_name": "due_date",
    "value_a": "2026-10-30 17:00",
    "value_b": "2026-10-29 10:00",
    "details": "Notice announced deadline '2026-10-29 10:00', conflicting with existing deadline '2026-10-30 17:00'.",
    "status": "unresolved",
    "detected_at": "2026-10-25 03:56",
    "resolved_at": null
  }
]
```

---

### 4. Resolve Conflict
`POST /api/conflicts/<conflict_id>/resolve`

Allows student or teacher to select the verified correct value and log the resolution.

#### Request JSON:
```json
{
  "chosen_value": "2026-10-30 17:00"
}
```

#### Response (HTTP 200):
```json
{
  "status": "success",
  "message": "Conflict resolved successfully!"
}
```

---

### 5. Dashboard Summary Statistics
`GET /api/stats`

Returns aggregated counters for the student dashboard.

#### Response (HTTP 200):
```json
{
  "total_tasks": 7,
  "pending_tasks": 5,
  "completed_tasks": 2,
  "urgent_tasks": 2,
  "unresolved_conflicts": 1,
  "total_messages": 16
}
```

---

## 📋 Task & Message Management Endpoints (Pranjal's Base)

### 6. View All Tasks
`GET /tasks`  
Optional filters: `?status=Pending` or `?priority=Urgent`

#### Response (HTTP 200):
```json
[
  {
    "id": 7,
    "message_id": 12,
    "task_name": "Submit AI Project Report",
    "due_date": "2026-10-30 17:00",
    "priority": "Important",
    "category": "Assignment",
    "location": "Lab 302",
    "required_documents": ["College ID card"],
    "status": "Pending",
    "confidence": 0.95,
    "has_conflict": 1,
    "history_count": 2,
    "created_at": "2026-10-25 03:55"
  }
]
```

---

### 7. View Task By ID
`GET /tasks/<task_id>`

Returns task details, complete history timeline, and attached conflicts.

---

### 8. Update Task Status
`PUT /tasks/<task_id>/status`

#### Request JSON:
```json
{
  "status": "Completed"
}
```

---

### 9. Update Task Details
`PUT /tasks/<task_id>`

#### Request JSON:
```json
{
  "task_name": "Submit AI Project Report",
  "due_date": "2026-11-02 17:00"
}
```
*Automatically records change history and recalculates reminders.*

---

### 10. Upload Circular / Document
`POST /upload`  
Content-Type: `multipart/form-data`  
Form field: `file` (.pdf, .png, .jpg, .jpeg)

*Automatically runs PyMuPDF text extraction, registers the circular in the documents table, and parses actionable circular notices.*

---

## 🚀 How to Run the System

### 1. Run NoticeX Backend (Port 5000)
```powershell
python app.py
```

### 2. Run NoticeX Reminder Engine (Optional standalone process)
```powershell
python reminder.py
```

### 3. Run NoticeX Demo Messenger
```powershell
# In NoticeX_Demo_Messenger/noticex_demo_messenger/backend:
python app.py

# In NoticeX_Demo_Messenger/noticex_demo_messenger/frontend:
npm run dev
```

### 4. Run Test Suite
```powershell
python test_full_workflow.py
```
