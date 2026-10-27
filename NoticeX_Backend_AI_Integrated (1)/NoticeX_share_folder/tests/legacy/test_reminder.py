
import sqlite3
from datetime import datetime, timedelta

deadline = datetime.now() + timedelta(minutes=2)

conn = sqlite3.connect("noticex.db")
cursor = conn.cursor()

cursor.execute("""
    INSERT INTO tasks
    (message_id, task_name, due_date, status)
    VALUES (?, ?, ?, ?)
""", (
    1,
    "NoticeX Rescheduling Test",
    deadline.strftime("%Y-%m-%d %H:%M"),
    "Pending"
))

conn.commit()

print("New Task ID:", cursor.lastrowid)
print("Task Created Successfully!")
print("Deadline:", deadline.strftime("%Y-%m-%d %H:%M"))

conn.close()
