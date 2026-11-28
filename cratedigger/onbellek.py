import json
import sqlite3
import time


class Onbellek:
    def __init__(self, path):
        self.db = sqlite3.connect(path)
        self.db.executescript('''
            CREATE TABLE IF NOT EXISTS cache (
                key TEXT PRIMARY KEY, value TEXT NOT NULL, timestamp REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS feedback (
                name TEXT PRIMARY KEY, status TEXT NOT NULL);
        ''')

    def get(self, key):
        row = self.db.execute(
            "SELECT value FROM cache WHERE key=? AND timestamp>?",
            (key, time.time() - 90 * 86400),
        ).fetchone()
        return (True, json.loads(row[0])) if row else (False, None)

    def set(self, key, value):
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO cache VALUES (?, ?, ?)",
                            (key, json.dumps(value, ensure_ascii=False), time.time()))

    def remember(self, name, status):
        with self.db:
            # Ret kararı daha sonraki [+] işaretleriyle silinmez.
            self.db.execute('''INSERT INTO feedback VALUES (?, ?)
                ON CONFLICT(name) DO UPDATE SET status=CASE
                WHEN feedback.status='x' THEN 'x' ELSE excluded.status END''',
                            (name, status))

    def excluded(self):
        return {row[0] for row in self.db.execute("SELECT name FROM feedback")}

    def close(self):
        self.db.close()
