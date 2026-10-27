import sqlite3
import json
from pathlib import Path

db_path = Path(__file__).resolve().parent / "noticex.db"
conn = sqlite3.connect(str(db_path))
cursor = conn.cursor()

cursor.execute("""
    SELECT id, task_name, due_date, status, priority, location, required_documents, has_conflict
    FROM tasks
    ORDER BY id DESC
""")
tasks = cursor.fetchall()

print("=" * 80)
print("[TASKS] NOTICEX ACTIVE TASKS & DEADLINES")
print("=" * 80)
print(f"{'ID':<4} | {'PRIORITY':<10} | {'DUE DATE':<17} | {'LOCATION':<10} | {'TASK NAME'}")
print("-" * 80)
for t in tasks:
    task_id, name, due, status, priority, loc, docs, conflict = t
    badge = " [CONFLICT]" if conflict else ""
    print(f"{task_id:<4} | {str(priority):<10} | {str(due):<17} | {str(loc or '-'):<10} | {name}{badge}")

print("\n" + "=" * 80)
print("[AUDIT] RECENT TASK CHANGE AUDIT LOG (Cross-Source Traceability)")
print("=" * 80)
cursor.execute("""
    SELECT task_id, field_name, old_value, new_value, change_reason, source_title, changed_at
    FROM task_history
    ORDER BY id DESC LIMIT 8
""")
history = cursor.fetchall()
for h in history:
    tid, field, old_v, new_v, reason, source, ts = h
    print(f"Task #{tid} | {field}: '{old_v}' -> '{new_v}' | Reason: {reason} | Source: {source} [{ts}]")

conn.close()
