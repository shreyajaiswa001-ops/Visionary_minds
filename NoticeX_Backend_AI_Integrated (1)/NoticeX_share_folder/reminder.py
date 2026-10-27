"""
NoticeX Dynamic Reminder & Notification Engine
Features:
- Periodic checking of pending tasks
- Multi-tier alert windows (24h before, 2h before, 30m before)
- Automatic reminder cancellation and rescheduling when deadlines change
- Database persistence in `reminders` table
- Background non-blocking execution or standalone CLI execution
"""

import sqlite3
import os
import json
from pathlib import Path
from datetime import datetime, timedelta
from typing import List, Dict, Any, Optional

try:
    from apscheduler.schedulers.background import BackgroundScheduler
    from apscheduler.schedulers.blocking import BlockingScheduler
    HAS_APSCHEDULER = True
except ImportError:
    HAS_APSCHEDULER = False

DB_FILE = Path(__file__).resolve().parent / "noticex.db"

# In-memory tracking of delivered reminders to prevent spam
delivered_reminders = set()


def get_db_connection():
    conn = sqlite3.connect(str(DB_FILE))
    conn.row_factory = sqlite3.Row
    return conn


def send_notification(task_id: int, task_name: str, due_date: str, tier: str, priority: str = "Important"):
    """
    Dispatches a real notification (console, DB log, and web push ready).
    """
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    title = f"NoticeX Reminder [{priority.upper()}]: {task_name}"
    body = f"Due at {due_date} ({tier}). Don't forget to submit on time!"

    print("\n" + "=" * 55)
    print(f"[REMINDER] {title}")
    print(f"Deadline: {due_date}")
    print(f"Alert Tier: {tier}")
    print(f"Timestamp: {timestamp}")
    print("=" * 55 + "\n")

    # Record in database
    try:
        with get_db_connection() as conn:
            conn.execute("""
                INSERT INTO reminders (task_id, due_date, reminder_time, status, message, sent_at)
                VALUES (?, ?, ?, 'sent', ?, ?)
            """, (task_id, due_date, tier, body, timestamp))
            conn.commit()
    except Exception as exc:
        print(f"[NoticeX Reminder DB Error]: {exc}")


def check_reminders():
    """
    Evaluates all pending tasks against current time and triggers alerts.
    """
    try:
        with get_db_connection() as conn:
            tasks = conn.execute("""
                SELECT id, task_name, due_date, priority, status
                FROM tasks
                WHERE status = 'Pending' AND due_date IS NOT NULL
            """).fetchall()
    except Exception as exc:
        print(f"[NoticeX Reminder Error fetching tasks]: {exc}")
        return

    now = datetime.now()

    for row in tasks:
        task_id = row["id"]
        task_name = row["task_name"]
        due_date_str = row["due_date"]
        priority = row["priority"] or "Important"

        try:
            deadline = datetime.strptime(due_date_str, "%Y-%m-%d %H:%M")
        except (ValueError, TypeError):
            continue

        time_remaining = deadline - now

        # Tier 1: 30 minutes before
        if timedelta(seconds=0) < time_remaining <= timedelta(minutes=30):
            reminder_key = (task_id, due_date_str, "30m")
            if reminder_key not in delivered_reminders:
                send_notification(task_id, task_name, due_date_str, "Due in less than 30 minutes", priority)
                delivered_reminders.add(reminder_key)

        # Tier 2: 2 hours before
        elif timedelta(minutes=30) < time_remaining <= timedelta(hours=2):
            reminder_key = (task_id, due_date_str, "2h")
            if reminder_key not in delivered_reminders:
                send_notification(task_id, task_name, due_date_str, "Due within 2 hours", priority)
                delivered_reminders.add(reminder_key)

        # Tier 3: 24 hours before
        elif timedelta(hours=2) < time_remaining <= timedelta(hours=24):
            reminder_key = (task_id, due_date_str, "24h")
            if reminder_key not in delivered_reminders:
                send_notification(task_id, task_name, due_date_str, "Due tomorrow", priority)
                delivered_reminders.add(reminder_key)


def reschedule_task(task_id: int, new_due_date: str):
    """
    Called when an AI deadline-change is confirmed.
    Clears old reminders for this task and schedules new reminders.
    """
    # Remove previous delivery markers for this task
    keys_to_remove = [k for k in delivered_reminders if k[0] == task_id]
    for k in keys_to_remove:
        delivered_reminders.remove(k)

    try:
        with get_db_connection() as conn:
            conn.execute("""
                UPDATE reminders SET status = 'rescheduled'
                WHERE task_id = ? AND status = 'scheduled'
            """, (task_id,))
            conn.execute("""
                INSERT INTO reminders (task_id, due_date, reminder_time, status, message, sent_at)
                VALUES (?, ?, 'rescheduled_reset', 'scheduled', 'Reminder recalculated for new deadline', ?)
            """, (task_id, new_due_date, datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
            conn.commit()
    except Exception as exc:
        print(f"[NoticeX Reschedule Log Error]: {exc}")

    print(f"[RESCHEDULE] NoticeX: Rescheduled reminder for Task #{task_id} to new deadline: {new_due_date}")


# Standalone runner
if __name__ == "__main__":
    print("=" * 60)
    print("[SERVICE] NoticeX Background Reminder Service")
    print("Checking pending tasks every 10 seconds...")
    print("=" * 60)

    if HAS_APSCHEDULER:
        scheduler = BlockingScheduler()
        scheduler.add_job(check_reminders, "interval", seconds=10)
        check_reminders()
        try:
            scheduler.start()
        except (KeyboardInterrupt, SystemExit):
            print("\nReminder service stopped.")
    else:
        import time
        while True:
            check_reminders()
            time.sleep(10)
