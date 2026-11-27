"""Zlecenia: klienci, zestawienia materiałowe, dziennik prac, skany faktur."""
from __future__ import annotations

import shutil
import uuid
from pathlib import Path

JOB_STATUSES = {"open": "W toku", "done": "Zakończone", "paused": "Wstrzymane"}
UNITS = ["szt", "m", "mb", "m2", "m3", "kg", "t", "l", "kpl", "opak", "rolka", "godz"]

JOBS_SCHEMA = """
CREATE TABLE IF NOT EXISTS clients (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    uid TEXT UNIQUE,
    name TEXT NOT NULL,
    address TEXT NOT NULL DEFAULT '',
    nip TEXT NOT NULL DEFAULT '',
    phone TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT '',
    version INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    uid TEXT UNIQUE,
    client_id INTEGER REFERENCES clients(id) ON DELETE SET NULL,
    name TEXT NOT NULL,
    number TEXT NOT NULL DEFAULT '',
    start_date TEXT,
    end_date TEXT,
    status TEXT NOT NULL DEFAULT 'open',
    notes TEXT NOT NULL DEFAULT '',
    version INTEGER NOT NULL DEFAULT 0,
    modified TEXT,
    modified_by TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS job_materials (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    uid TEXT UNIQUE,
    job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    date TEXT,
    name TEXT NOT NULL,
    unit TEXT NOT NULL DEFAULT 'szt',
    quantity REAL NOT NULL DEFAULT 0,
    unit_price REAL,
    notes TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS job_work (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    uid TEXT UNIQUE,
    job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    date TEXT,
    workers TEXT NOT NULL DEFAULT '',
    people INTEGER NOT NULL DEFAULT 1,
    hours REAL NOT NULL DEFAULT 0,
    description TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS job_attachments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    original_name TEXT NOT NULL,
    stored_name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    added TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
"""


def new_uid() -> str:
    return uuid.uuid4().hex


def fmt_qty(q) -> str:
    q = float(q or 0)
    s = f"{q:.3f}".rstrip("0").rstrip(".")
    return s.replace(".", ",")


class JobsMixin:
    """Metody bazy danych dla zleceń (dołączane do klasy Database)."""

    # ---------- klienci ----------
    def clients(self):
        return self.conn.execute("SELECT * FROM clients ORDER BY name COLLATE NOCASE").fetchall()

    def client(self, cid):
        return self.conn.execute("SELECT * FROM clients WHERE id=?", (cid,)).fetchone()

    def save_client(self, data: dict, cid: int | None = None, version: int | None = None) -> int:
        data = dict(data)
        if cid is None:
            data.setdefault("uid", new_uid())
        return self._save("clients", ["uid", "name", "address", "nip", "phone", "notes"], data, cid, version)

    def delete_client(self, cid: int) -> None:
        self.conn.execute("DELETE FROM clients WHERE id=?", (cid,))
        self.conn.commit()

    # ---------- zlecenia ----------
    JOB_SELECT = """
        SELECT j.*, COALESCE(c.name, '') AS client_name,
               (SELECT COUNT(*) FROM job_materials m WHERE m.job_id=j.id) AS material_count,
               (SELECT COALESCE(SUM(w.people * w.hours), 0) FROM job_work w WHERE w.job_id=j.id) AS man_hours,
               (SELECT COUNT(DISTINCT w.date) FROM job_work w WHERE w.job_id=j.id) AS work_days,
               (SELECT COALESCE(SUM(m.quantity * m.unit_price), 0) FROM job_materials m
                    WHERE m.job_id=j.id AND m.unit_price IS NOT NULL) AS material_value,
               (SELECT COUNT(*) FROM job_attachments a WHERE a.job_id=j.id) AS attachment_count
        FROM jobs j LEFT JOIN clients c ON c.id = j.client_id
    """

    def jobs(self):
        return self.conn.execute(self.JOB_SELECT + " ORDER BY (j.status='done'), j.start_date DESC, j.id DESC"
                                 ).fetchall()

    def job(self, jid):
        return self.conn.execute(self.JOB_SELECT + " WHERE j.id=?", (jid,)).fetchone()

    def save_job(self, data: dict, jid: int | None = None, version: int | None = None) -> int:
        from datetime import datetime

        from .db import workstation
        data = dict(data)
        if jid is None:
            data.setdefault("uid", new_uid())
        data["modified"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        data["modified_by"] = workstation()
        cols = ["uid", "client_id", "name", "number", "start_date", "end_date", "status", "notes",
                "modified", "modified_by"]
        return self._save("jobs", cols, data, jid, version)

    def delete_job(self, jid: int) -> None:
        for att in self.job_attachments(jid):
            self._remove_scan_file(att["stored_name"])
        self.conn.execute("DELETE FROM jobs WHERE id=?", (jid,))
        self.conn.commit()

    # ---------- materiały ----------
    def job_materials(self, jid):
        return self.conn.execute("SELECT * FROM job_materials WHERE job_id=? ORDER BY date, id", (jid,)).fetchall()

    def save_material(self, data: dict, mid: int | None = None) -> int:
        data = dict(data)
        if mid is None:
            data.setdefault("uid", new_uid())
        cols = ["uid", "job_id", "date", "name", "unit", "quantity", "unit_price", "notes", "source"]
        return self._save_plain("job_materials", cols, data, mid)

    def delete_material(self, mid: int) -> None:
        self.conn.execute("DELETE FROM job_materials WHERE id=?", (mid,))
        self.conn.commit()

    def material_names(self):
        """Podpowiedzi: nazwa -> ostatnio użyta jednostka i cena."""
        out = {}
        for r in self.conn.execute("SELECT name, unit, unit_price FROM job_materials ORDER BY id"):
            out[r["name"]] = (r["unit"], r["unit_price"])
        return out

    # ---------- dziennik prac ----------
    def job_work(self, jid):
        return self.conn.execute("SELECT * FROM job_work WHERE job_id=? ORDER BY date, id", (jid,)).fetchall()

    def save_work(self, data: dict, wid: int | None = None) -> int:
        data = dict(data)
        if wid is None:
            data.setdefault("uid", new_uid())
        cols = ["uid", "job_id", "date", "workers", "people", "hours", "description", "source"]
        return self._save_plain("job_work", cols, data, wid)

    def delete_work(self, wid: int) -> None:
        self.conn.execute("DELETE FROM job_work WHERE id=?", (wid,))
        self.conn.commit()

    # ---------- skany faktur ----------
    def job_attachments(self, jid):
        return self.conn.execute("SELECT * FROM job_attachments WHERE job_id=? ORDER BY id", (jid,)).fetchall()

    def add_job_attachment(self, jid: int, source: str, description: str = "") -> int:
        src = Path(source)
        stored = f"{uuid.uuid4().hex}{src.suffix.lower()}"
        shutil.copy2(src, self.scan_dir / stored)
        cur = self.conn.execute(
            "INSERT INTO job_attachments(job_id, original_name, stored_name, description) VALUES(?,?,?,?)",
            (jid, src.name, stored, description))
        self.conn.commit()
        return cur.lastrowid

    def delete_job_attachment(self, att_id: int) -> None:
        row = self.conn.execute("SELECT stored_name FROM job_attachments WHERE id=?", (att_id,)).fetchone()
        if row:
            self._remove_scan_file(row["stored_name"])
        self.conn.execute("DELETE FROM job_attachments WHERE id=?", (att_id,))
        self.conn.commit()

    # ---------- pomocnicze ----------
    def _save_plain(self, table, cols, data, row_id):
        used = [c for c in cols if c in data]
        values = [data[c] for c in used]
        if row_id is None:
            cur = self.conn.execute(
                f"INSERT INTO {table}({','.join(used)}) VALUES({','.join('?' * len(used))})", values)
            row_id = cur.lastrowid
        else:
            self.conn.execute(f"UPDATE {table} SET {', '.join(c + '=?' for c in used)} WHERE id=?",
                              values + [row_id])
        self.conn.commit()
        return row_id
