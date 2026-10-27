import sqlite3
from pathlib import Path

db_path = Path(__file__).resolve().parent / "noticex.db"
conn = sqlite3.connect(str(db_path))
cursor = conn.cursor()

cursor.execute("SELECT id, group_name, message, received_time, sender_name, sender_role FROM messages ORDER BY id DESC LIMIT 10")
messages = cursor.fetchall()

print(f"{'ID':<4} | {'GROUP':<25} | {'SENDER':<15} | {'MESSAGE'}")
print("-" * 75)
for msg in messages:
    print(f"{msg[0]:<4} | {str(msg[1])[:24]:<25} | {str(msg[4])[:14]:<15} | {str(msg[2])[:30]}")

conn.close()
