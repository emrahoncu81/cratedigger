import json
import sqlite3
import time


class Onbellek:
    def __init__(self, path):
        self.db = sqlite3.connect(path)
        self.db.executescript('''
            CREATE TABLE IF NOT EXISTS cache (
                key TEXT PRIMARY KEY, value TEXT NOT NULL, timestamp REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS album_feedback (
                mbid TEXT PRIMARY KEY, status TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS album_shown (
                mbid TEXT PRIMARY KEY, first_seen TEXT NOT NULL, last_seen TEXT NOT NULL);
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

    def album_status(self, mbid, status):
        with self.db:
            self.db.execute('''INSERT INTO album_feedback VALUES (?, ?)
                ON CONFLICT(mbid) DO UPDATE SET status=CASE
                WHEN album_feedback.status='x' THEN 'x' ELSE excluded.status END''', (mbid, status))

    def shown(self, mbids, today):
        with self.db:
            for mbid in mbids:
                self.db.execute('''INSERT INTO album_shown VALUES (?, ?, ?)
                    ON CONFLICT(mbid) DO UPDATE SET last_seen=excluded.last_seen''',
                    (mbid, today.isoformat(), today.isoformat()))

    def blocked_albums(self, today, months):
        import calendar
        from datetime import date
        result = {r[0] for r in self.db.execute('SELECT mbid FROM album_feedback')}
        if months:
            for mbid, seen in self.db.execute('SELECT mbid,last_seen FROM album_shown'):
                shown = date.fromisoformat(seen)
                ordinal = shown.year * 12 + shown.month - 1 + months
                year, month = ordinal // 12, ordinal % 12 + 1
                if year > 9999:
                    result.add(mbid)
                    continue
                expires = date(year, month, min(shown.day, calendar.monthrange(year, month)[1]))
                if today < expires:
                    result.add(mbid)
        return result

    def legacy_rejected(self):
        return {r[0] for r in self.db.execute("SELECT name FROM feedback WHERE status='x'")}

    def album_prior(self, local):
        rows = self.db.execute('SELECT value FROM cache WHERE key LIKE ? AND timestamp>?',
                               ('album-v2:%', time.time() - 90*86400))
        values = [a['average'] for row in rows if (a := json.loads(row[0])) and a['local'] == local]
        return sum(values) / len(values) if values else 3.8
