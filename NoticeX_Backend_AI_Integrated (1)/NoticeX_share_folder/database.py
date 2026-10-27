"""
NoticeX Database Layer
Maintains full backward compatibility with Pranjal's schema while adding:
- Traceable change history (task_history)
- Cross-source conflict logging (conflicts)
- Priority, location, and required documents
- Reminder tracking and documents storage
"""

import sqlite3
import os
from contextlib import contextmanager
from pathlib import Path
from datetime import datetime

DB_FILE = Path(__file__).resolve().parent / "noticex.db"


@contextmanager
def get_db():
    conn = sqlite3.connect(str(DB_FILE))
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()


def _ensure_column(cursor, table: str, column_name: str, column_def: str):
    """Safely adds a column if it doesn't already exist."""
    cursor.execute(f"PRAGMA table_info({table})")
    columns = [row[1] for row in cursor.fetchall()]
    if column_name not in columns:
        cursor.execute(f"ALTER TABLE {table} ADD COLUMN {column_name} {column_def}")


def init_db():
    conn = sqlite3.connect(str(DB_FILE))
    cursor = conn.cursor()

    # 1. Messages table (Pranjal's base)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS messages (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        group_name TEXT,
        message TEXT,
        received_time TEXT
    )
    """)

    # Extend messages table for integration
    _ensure_column(cursor, "messages", "source", "TEXT DEFAULT 'manual'")
    _ensure_column(cursor, "messages", "source_message_id", "TEXT")
    _ensure_column(cursor, "messages", "sender_name", "TEXT DEFAULT 'Teacher'")
    _ensure_column(cursor, "messages", "sender_role", "TEXT DEFAULT 'teacher'")
    _ensure_column(cursor, "messages", "has_attachment", "INTEGER DEFAULT 0")
    _ensure_column(cursor, "messages", "attachment_url", "TEXT")
    _ensure_column(cursor, "messages", "attachment_name", "TEXT")

    # 2. Tasks table (Pranjal's base)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS tasks (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        message_id INTEGER,
        task_name TEXT NOT NULL,
        due_date TEXT,
        status TEXT DEFAULT 'Pending',
        FOREIGN KEY (message_id) REFERENCES messages(id)
    )
    """)

    # Extend tasks table for AI metadata
    _ensure_column(cursor, "tasks", "priority", "TEXT DEFAULT 'Important'")
    _ensure_column(cursor, "tasks", "category", "TEXT DEFAULT 'Assignment'")
    _ensure_column(cursor, "tasks", "location", "TEXT")
    _ensure_column(cursor, "tasks", "required_documents", "TEXT DEFAULT '[]'")
    _ensure_column(cursor, "tasks", "confidence", "REAL DEFAULT 0.85")
    _ensure_column(cursor, "tasks", "source_type", "TEXT DEFAULT 'message'")
    _ensure_column(cursor, "tasks", "has_conflict", "INTEGER DEFAULT 0")
    _ensure_column(cursor, "tasks", "created_at", "TEXT")
    _ensure_column(cursor, "tasks", "updated_at", "TEXT")

    # 3. Task Change History (Core Innovation: traceability & deadline updates)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS task_history (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        task_id INTEGER NOT NULL,
        field_name TEXT NOT NULL,
        old_value TEXT,
        new_value TEXT,
        change_reason TEXT,
        source_id TEXT,
        source_title TEXT,
        changed_at TEXT NOT NULL,
        FOREIGN KEY (task_id) REFERENCES tasks(id)
    )
    """)

    # 4. Conflicts Table (Cross-source disagreement detection)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS conflicts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        task_id INTEGER,
        field_name TEXT NOT NULL,
        value_a TEXT,
        value_b TEXT,
        source_a_id TEXT,
        source_b_id TEXT,
        details TEXT,
        status TEXT DEFAULT 'unresolved',
        detected_at TEXT NOT NULL,
        resolved_at TEXT,
        FOREIGN KEY (task_id) REFERENCES tasks(id)
    )
    """)

    # 5. Reminders Table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS reminders (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        task_id INTEGER NOT NULL,
        due_date TEXT NOT NULL,
        reminder_time TEXT NOT NULL,
        status TEXT DEFAULT 'scheduled',
        message TEXT,
        sent_at TEXT,
        FOREIGN KEY (task_id) REFERENCES tasks(id)
    )
    """)

    # 6. Documents & Circulars Table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS documents (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        original_filename TEXT,
        saved_filename TEXT,
        file_path TEXT,
        extracted_text TEXT,
        page_count INTEGER DEFAULT 1,
        created_at TEXT
    )
    """)

    conn.commit()
    conn.close()
    print("NoticeX Database Initialized & Updated Successfully!")


if __name__ == "__main__":
    init_db()
