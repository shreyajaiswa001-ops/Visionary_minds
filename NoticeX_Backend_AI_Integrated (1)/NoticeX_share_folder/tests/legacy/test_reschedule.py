import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

db_path = Path(__file__).resolve().parent / "noticex.db"
conn = sqlite3.connect(str(db_path))
cursor = conn.cursor()

cursor.execute("""
    SELECT id FROM tasks
    WHERE task_name = ?
    ORDER BY id DESC
    LIMIT 1
""", ("NoticeX Rescheduling Test",))

task = cursor.fetchone()

if task is None:
    print("Test task not found!")
else:
    task_id = task[0]
    new_deadline = datetime.now() + timedelta(minutes=10)
    new_due_date = new_deadline.strftime("%Y-%m-%d %H:%M")

    cursor.execute("""
        UPDATE tasks
        SET due_date = ?
        WHERE id = ?
    """, (new_due_date, task_id))

    conn.commit()

    print("Task ID:", task_id)
    print("Deadline Updated Successfully!")
    print("New Deadline:", new_due_date)

conn.close()
