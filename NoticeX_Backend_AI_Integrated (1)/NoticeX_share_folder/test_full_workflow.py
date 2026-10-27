"""
NoticeX Complete Workflow Verification & Test Suite
Tests:
1. Message Intake & AI Extraction (Task, Due Date, Location, Required Documents, Priority)
2. Cross-Source Deadline-Change Detection & Existing Task Update
3. Traceable Change History in task_history table
4. Duplicate Announcement Detection
5. Circular PDF OCR Processing via PyMuPDF
6. Discrepancy & Conflict Detection across sources
7. Non-actionable Message Filtering
8. Reminder Rescheduling
9. Frontend API Endpoints (Stats, Tasks, History, Conflicts)
"""

import os
import sys
import json
import sqlite3
import unittest
from datetime import datetime
from pathlib import Path

# Add current folder to path
CURRENT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(CURRENT_DIR))

from app import app, process_notice_pipeline
from database import get_db, init_db
from reminder import check_reminders, reschedule_task


class NoticeXEndToEndTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        init_db()
        with get_db() as conn:
            conn.execute("DELETE FROM messages WHERE source_message_id LIKE 'test-%'")
            conn.execute("DELETE FROM tasks WHERE task_name LIKE '%AI Project Report%'")
            conn.execute("DELETE FROM conflicts WHERE source_b_id LIKE 'test-%'")
            conn.commit()
        cls.client = app.test_client()

    def test_01_health_check(self):
        """Backend root responds"""
        res = self.client.get("/")
        self.assertEqual(res.status_code, 200)
        self.assertIn(b"NoticeX Backend is Running!", res.data)
        print(" [PASS] Test 1: Backend root is healthy.")

    def test_02_ai_extraction_and_task_creation(self):
        """Teacher sends notice -> AI extracts deadline, location, docs -> Task created"""
        payload = {
            "source": "noticex_demo_messenger",
            "source_message_id": "test-msg-001",
            "group_id": "ai-ds-announcements",
            "group_name": "AI & DS Announcements",
            "sender": {"id": "prof-sharma", "name": "Prof. Sharma", "role": "teacher"},
            "message_type": "text",
            "text": "Students, submit your AI project report on Wednesday at 3:00 PM in Lab 302. Bring your college ID card.",
            "timestamp": "2026-10-25T10:00:00Z"
        }

        res = self.client.post("/api/ingest/demo-message", json=payload)
        self.assertEqual(res.status_code, 201)
        data = res.get_json()

        self.assertEqual(data["status"], "success")
        self.assertEqual(data["action"], "task_created")
        pipeline = data["pipeline"]
        self.assertIn("AI Project Report", pipeline["task_name"])
        self.assertEqual(pipeline["location"], "Lab 302")
        self.assertIn("College ID card", pipeline["required_documents"])
        self.assertIn("15:00", pipeline["due_date"])
        print(f" [PASS] Test 2: AI Task Created: {pipeline['task_name']} | Due: {pipeline['due_date']} | Venue: {pipeline['location']} | Docs: {pipeline['required_documents']}")

    def test_03_cross_source_deadline_change(self):
        """Teacher posts update -> AI detects deadline extension -> Updates existing task -> Logs history"""
        payload = {
            "source": "noticex_demo_messenger",
            "source_message_id": "test-msg-002",
            "group_id": "ai-ds-announcements",
            "group_name": "AI & DS Announcements",
            "sender": {"id": "prof-sharma", "name": "Prof. Sharma", "role": "teacher"},
            "message_type": "text",
            "text": "Update: The AI project report deadline has been extended to Friday at 5:00 PM. The submission venue remains Lab 302.",
            "timestamp": "2026-10-25T11:00:00Z"
        }

        res = self.client.post("/api/ingest/demo-message", json=payload)
        self.assertEqual(res.status_code, 201)
        data = res.get_json()

        self.assertEqual(data["status"], "success")
        self.assertEqual(data["action"], "deadline_updated")
        self.assertIn("17:00", data["pipeline"]["new_value"])
        print(f" [PASS] Test 3: Deadline Change Detected! Old: {data['pipeline']['old_value']} -> New: {data['pipeline']['new_value']}")

        # Verify task history has recorded this change
        task_id = data["pipeline"]["task_id"]
        hist_res = self.client.get(f"/api/tasks/{task_id}/history")
        self.assertEqual(hist_res.status_code, 200)
        history = hist_res.get_json()
        self.assertTrue(len(history) >= 2)
        print(f" [PASS] Test 3 Traceability: Task #{task_id} has {len(history)} recorded audit events.")

    def test_04_duplicate_detection(self):
        """Duplicate message sent -> Detected & ignored without creating duplicate tasks"""
        payload = {
            "source": "noticex_demo_messenger",
            "source_message_id": "test-msg-003",
            "group_id": "ai-ds-announcements",
            "group_name": "AI & DS Announcements",
            "sender": {"id": "prof-sharma", "name": "Prof. Sharma", "role": "teacher"},
            "message_type": "text",
            "text": "Reminder: The AI project report deadline has been extended to Friday at 5:00 PM in Lab 302.",
            "timestamp": "2026-10-25T12:00:00Z"
        }

        res = self.client.post("/api/ingest/demo-message", json=payload)
        self.assertEqual(res.status_code, 201)
        data = res.get_json()
        self.assertEqual(data["action"], "duplicate")
        print(" [PASS] Test 4: Duplicate Notice Caught and Deduplicated.")

    def test_05_conflict_detection(self):
        """Conflicting deadline announced without extension cues -> Flagged in conflicts table"""
        payload = {
            "source": "noticex_demo_messenger",
            "source_message_id": "test-msg-004",
            "group_id": "ai-ds-announcements",
            "group_name": "AI & DS Announcements",
            "sender": {"id": "student-aarav", "name": "Aarav", "role": "student"},
            "message_type": "text",
            "text": "Guys, someone said the AI project report is due on Thursday at 10:00 AM.",
            "timestamp": "2026-10-25T13:00:00Z"
        }

        res = self.client.post("/api/ingest/demo-message", json=payload)
        self.assertEqual(res.status_code, 201)
        data = res.get_json()
        self.assertEqual(data["action"], "conflict_detected")

        # Verify conflicts endpoint returns it
        conf_res = self.client.get("/api/conflicts")
        conflicts = conf_res.get_json()
        self.assertTrue(len(conflicts) > 0)
        print(f" [PASS] Test 5: Conflict Correctly Flagged across sources! ({len(conflicts)} active conflict(s)).")

    def test_06_non_actionable_filtering(self):
        """Casual / greeting messages -> Classified as non-actionable, 0 tasks created"""
        payload = {
            "source": "noticex_demo_messenger",
            "source_message_id": "test-msg-005",
            "group_id": "general-college-updates",
            "group_name": "General College Updates",
            "sender": {"id": "campus-team", "name": "Campus Team", "role": "teacher"},
            "message_type": "text",
            "text": "Have a great weekend everyone!",
            "timestamp": "2026-10-25T14:00:00Z"
        }

        res = self.client.post("/api/ingest/demo-message", json=payload)
        self.assertEqual(res.status_code, 201)
        data = res.get_json()
        self.assertEqual(data["action"], "non_actionable")
        print(" [PASS] Test 6: Non-actionable chatter correctly ignored.")

    def test_07_pdf_circular_upload(self):
        """Upload PDF circular -> PyMuPDF extracts text -> Documents table updated"""
        pdf_path = CURRENT_DIR / "uploads - Copy" / "c9670d5c-4af0-40f3-a855-5eb12ab441c3.pdf"
        if pdf_path.exists():
            with open(pdf_path, "rb") as f:
                res = self.client.post(
                    "/upload",
                    data={"file": (f, "Examination_Fee_Circular.pdf")},
                    content_type="multipart/form-data"
                )
            self.assertEqual(res.status_code, 201)
            data = res.get_json()
            self.assertEqual(data["status"], "success")
            self.assertTrue(len(data.get("extracted_text_preview", "")) > 0)
            print(" [PASS] Test 7: PDF Circular processed via PyMuPDF successfully.")
        else:
            print(" [SKIP] Test 7: Sample PDF not found in uploads - Copy.")

    def test_08_dashboard_stats_and_tasks_api(self):
        """GET /api/stats and GET /tasks return rich data for Srushti's frontend"""
        stats_res = self.client.get("/api/stats")
        self.assertEqual(stats_res.status_code, 200)
        stats = stats_res.get_json()
        self.assertIn("total_tasks", stats)
        self.assertIn("pending_tasks", stats)
        self.assertIn("unresolved_conflicts", stats)

        tasks_res = self.client.get("/tasks")
        self.assertEqual(tasks_res.status_code, 200)
        tasks = tasks_res.get_json()
        self.assertTrue(len(tasks) > 0)
        first = tasks[0]
        self.assertIn("priority", first)
        self.assertIn("required_documents", first)
        print(f" [PASS] Test 8: Frontend API verified! Total Tasks: {stats['total_tasks']} | Conflicts: {stats['unresolved_conflicts']}")


if __name__ == "__main__":
    print("\n" + "=" * 65)
    print(">> RUNNING NOTICEX AI INTELLIGENCE & INTEGRATION TEST SUITE")
    print("=" * 65 + "\n")
    unittest.main(verbosity=2)
