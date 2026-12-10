"""Local SQLite store: applicants, approved portal maps, and the audit log.

The audit log never stores full personal numbers: values are masked before writing.
"Forget" deletes an applicant and scrubs their audit entries.
"""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path

from .profile import Applicant

SCHEMA = """
CREATE TABLE IF NOT EXISTS applicants (id TEXT PRIMARY KEY, data TEXT NOT NULL, updated REAL NOT NULL);
CREATE TABLE IF NOT EXISTS maps (portal TEXT PRIMARY KEY, data TEXT NOT NULL, approved_by TEXT, created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS audit (
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, session TEXT, applicant TEXT,
  event TEXT NOT NULL, data TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS audit_session ON audit(session);
CREATE INDEX IF NOT EXISTS audit_applicant ON audit(applicant);
"""


class Store:
    def __init__(self, path: str):
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.executescript(SCHEMA)
        self.db.commit()

    # ------------------------------------------------------------ applicants
    def save_applicant(self, a: Applicant) -> None:
        with self._lock:
            self.db.execute("INSERT OR REPLACE INTO applicants VALUES (?,?,?)",
                            (a.id, json.dumps(a.to_dict(), ensure_ascii=False), time.time()))
            self.db.commit()

    def get_applicant(self, aid: str) -> Applicant | None:
        row = self.db.execute("SELECT data FROM applicants WHERE id=?", (aid,)).fetchone()
        return Applicant.from_dict(json.loads(row[0])) if row else None

    def list_applicants(self) -> list[Applicant]:
        rows = self.db.execute("SELECT data FROM applicants ORDER BY updated DESC").fetchall()
        return [Applicant.from_dict(json.loads(r[0])) for r in rows]

    def forget_applicant(self, aid: str) -> bool:
        with self._lock:
            cur = self.db.execute("DELETE FROM applicants WHERE id=?", (aid,))
            self.db.execute("UPDATE audit SET data='{\"scrubbed\": true}', applicant=NULL WHERE applicant=?", (aid,))
            self.db.commit()
            return cur.rowcount > 0

    # ------------------------------------------------------------ learned maps
    def save_map(self, m: dict, approved_by: str) -> None:
        with self._lock:
            self.db.execute("INSERT OR REPLACE INTO maps VALUES (?,?,?,?)",
                            (m["portal"], json.dumps(m, ensure_ascii=False), approved_by, time.time()))
            self.db.commit()

    def list_maps(self) -> list[dict]:
        return [json.loads(r[0]) for r in self.db.execute("SELECT data FROM maps ORDER BY created").fetchall()]

    def delete_map(self, portal: str) -> bool:
        with self._lock:
            cur = self.db.execute("DELETE FROM maps WHERE portal=?", (portal,))
            self.db.commit()
            return cur.rowcount > 0

    # ------------------------------------------------------------ audit
    def audit(self, event: str, data: dict, session: str | None = None, applicant: str | None = None) -> None:
        with self._lock:
            self.db.execute("INSERT INTO audit (ts, session, applicant, event, data) VALUES (?,?,?,?,?)",
                            (time.time(), session, applicant, event, json.dumps(data, ensure_ascii=False, default=str)))
            self.db.commit()

    def audit_log(self, session: str | None = None, applicant: str | None = None, limit: int = 200) -> list[dict]:
        q, args = "SELECT ts, session, applicant, event, data FROM audit", []
        conds = []
        if session:
            conds.append("session=?")
            args.append(session)
        if applicant:
            conds.append("applicant=?")
            args.append(applicant)
        if conds:
            q += " WHERE " + " AND ".join(conds)
        q += " ORDER BY id DESC LIMIT ?"
        args.append(limit)
        return [{"ts": r[0], "session": r[1], "applicant": r[2], "event": r[3], "data": json.loads(r[4])}
                for r in self.db.execute(q, args).fetchall()]
