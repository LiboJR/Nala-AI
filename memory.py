"""
E.D.I.T.H. — Long-Term Memory System (Module 6)

SQLite-backed persistent memory. Categories match the spec exactly:
Personal Preferences, Projects, Tasks, Contacts, Knowledge Base.

Kept dependency-free (stdlib sqlite3) so this runs with zero setup —
swap in Postgres/Mongo/Chroma later without touching callers, since
everything goes through this one class.
"""

import sqlite3
import json
import time
from contextlib import contextmanager
from pathlib import Path

import config


SCHEMA = """
CREATE TABLE IF NOT EXISTS preferences (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS projects (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    description TEXT,
    status TEXT DEFAULT 'active',
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER,
    title TEXT NOT NULL,
    done INTEGER DEFAULT 0,
    due_at REAL,
    created_at REAL NOT NULL,
    FOREIGN KEY(project_id) REFERENCES projects(id)
);

CREATE TABLE IF NOT EXISTS contacts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    info TEXT,       -- free-form JSON: phone, email, notes, enrolled_face_id
    created_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS knowledge_base (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    topic TEXT,
    content TEXT NOT NULL,
    source TEXT,
    created_at REAL NOT NULL
);
"""


class Memory:
    def __init__(self, db_path: Path = config.MEMORY_DB_PATH):
        self.db_path = str(db_path)
        with self._conn() as c:
            c.executescript(SCHEMA)

    @contextmanager
    def _conn(self):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    # --- Preferences ---------------------------------------------------
    def set_preference(self, key: str, value):
        with self._conn() as c:
            c.execute(
                "INSERT INTO preferences (key, value, updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
                (key, json.dumps(value), time.time()),
            )

    def get_preference(self, key: str, default=None):
        with self._conn() as c:
            row = c.execute("SELECT value FROM preferences WHERE key=?", (key,)).fetchone()
            return json.loads(row["value"]) if row else default

    def all_preferences(self):
        with self._conn() as c:
            rows = c.execute("SELECT key, value FROM preferences").fetchall()
            return {r["key"]: json.loads(r["value"]) for r in rows}

    # --- Projects --------------------------------------------------------
    def add_project(self, name: str, description: str = ""):
        now = time.time()
        with self._conn() as c:
            cur = c.execute(
                "INSERT INTO projects (name, description, created_at, updated_at) VALUES (?, ?, ?, ?)",
                (name, description, now, now),
            )
            return cur.lastrowid

    def list_projects(self, status: str = None):
        with self._conn() as c:
            if status:
                rows = c.execute("SELECT * FROM projects WHERE status=?", (status,)).fetchall()
            else:
                rows = c.execute("SELECT * FROM projects").fetchall()
            return [dict(r) for r in rows]

    # --- Tasks -------------------------------------------------------------
    def add_task(self, title: str, project_id: int = None, due_at: float = None):
        with self._conn() as c:
            cur = c.execute(
                "INSERT INTO tasks (project_id, title, due_at, created_at) VALUES (?, ?, ?, ?)",
                (project_id, title, due_at, time.time()),
            )
            return cur.lastrowid

    def complete_task(self, task_id: int):
        with self._conn() as c:
            c.execute("UPDATE tasks SET done=1 WHERE id=?", (task_id,))

    def list_open_tasks(self):
        with self._conn() as c:
            rows = c.execute("SELECT * FROM tasks WHERE done=0 ORDER BY due_at IS NULL, due_at ASC").fetchall()
            return [dict(r) for r in rows]

    # --- Contacts ----------------------------------------------------------
    def add_contact(self, name: str, info: dict = None):
        with self._conn() as c:
            cur = c.execute(
                "INSERT INTO contacts (name, info, created_at) VALUES (?, ?, ?)",
                (name, json.dumps(info or {}), time.time()),
            )
            return cur.lastrowid

    def find_contact(self, name: str):
        with self._conn() as c:
            row = c.execute("SELECT * FROM contacts WHERE name LIKE ?", (f"%{name}%",)).fetchone()
            if not row:
                return None
            d = dict(row)
            d["info"] = json.loads(d["info"]) if d["info"] else {}
            return d

    # --- Knowledge base ------------------------------------------------------
    def add_note(self, content: str, topic: str = "", source: str = ""):
        with self._conn() as c:
            cur = c.execute(
                "INSERT INTO knowledge_base (topic, content, source, created_at) VALUES (?, ?, ?, ?)",
                (topic, content, source, time.time()),
            )
            return cur.lastrowid

    def search_notes(self, query: str, limit: int = 10):
        with self._conn() as c:
            rows = c.execute(
                "SELECT * FROM knowledge_base WHERE content LIKE ? OR topic LIKE ? "
                "ORDER BY created_at DESC LIMIT ?",
                (f"%{query}%", f"%{query}%", limit),
            ).fetchall()
            return [dict(r) for r in rows]


if __name__ == "__main__":
    # quick self-test
    m = Memory(":memory:" if False else config.MEMORY_DB_PATH)
    m.set_preference("wake_word_sensitivity", 0.6)
    print("preference:", m.get_preference("wake_word_sensitivity"))
    pid = m.add_project("N.A.L.A. convergence", "Merge fresh build with Mark-XXXIX")
    m.add_task("Wire vision_agent.py into fresh build", project_id=pid)
    print("open tasks:", m.list_open_tasks())
