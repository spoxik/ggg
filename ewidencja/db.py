"""Warstwa danych – SQLite."""
from __future__ import annotations

import os
import shutil
import sqlite3
import sys
import uuid
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

KIND_INSPECTION = "przeglad"
KIND_MEDICAL = "badanie"
KIND_PERMIT = "uprawnienie"

KIND_LABELS = {
    KIND_INSPECTION: "Przegląd pojazdu",
    KIND_MEDICAL: "Badanie lekarskie",
    KIND_PERMIT: "Uprawnienie",
}

PRESET_TYPES = {
    KIND_INSPECTION: [
        "Okresowe badanie techniczne",
        "Ubezpieczenie OC",
        "Ubezpieczenie AC",
        "Legalizacja tachografu",
        "Przegląd serwisowy",
        "Badanie UDT (wózek / dźwig)",
        "Przegląd gaśnicy",
    ],
    KIND_MEDICAL: [
        "Badanie okresowe (medycyna pracy)",
        "Badanie wstępne",
        "Badanie kontrolne",
        "Badanie kierowcy",
        "Psychotesty kierowcy",
        "Orzeczenie sanitarno-epidemiologiczne",
        "Badanie do pracy na wysokości",
    ],
    KIND_PERMIT: [
        "Wózki jezdniowe podnośnikowe (UDT)",
        "Suwnice / wciągniki (UDT)",
        "Podesty ruchome (UDT)",
        "Żurawie (UDT)",
        "Świadectwo kwalifikacyjne SEP – E (eksploatacja)",
        "Świadectwo kwalifikacyjne SEP – D (dozór)",
        "Uprawnienia spawalnicze",
        "Prawo jazdy",
        "Kwalifikacja wstępna / szkolenie okresowe kierowców",
        "Karta kierowcy",
        "Szkolenie BHP okresowe",
        "Pierwsza pomoc",
        "Praca na wysokości",
        "ADR",
    ],
}

DEFAULT_REMIND_DAYS = {KIND_INSPECTION: 14, KIND_MEDICAL: 30, KIND_PERMIT: 60}


def app_data_dir() -> Path:
    """Katalog danych. Tryb przenośny: plik 'portable.txt' obok programu."""
    exe_dir = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent
    if (exe_dir / "portable.txt").exists():
        base = exe_dir / "dane"
    elif os.environ.get("EWIDENCJA_DATA"):
        base = Path(os.environ["EWIDENCJA_DATA"])
    elif os.name == "nt":
        base = Path(os.environ.get("APPDATA", Path.home())) / "EwidencjaTerminow"
    else:
        base = Path.home() / ".ewidencja_terminow"
    base.mkdir(parents=True, exist_ok=True)
    (base / "skany").mkdir(exist_ok=True)
    return base


def parse_date(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError:
        return None


def fmt_date(value: date | str | None) -> str:
    if isinstance(value, str):
        value = parse_date(value)
    return value.strftime("%d.%m.%Y") if value else ""


@dataclass
class Status:
    code: str          # expired / due / ok / none / archived
    label: str
    days_left: int | None


def record_status(rec: sqlite3.Row | dict, today: date | None = None) -> Status:
    today = today or date.today()
    if rec["archived"]:
        return Status("archived", "Archiwalne", None)
    exp = parse_date(rec["expiry_date"])
    if exp is None:
        return Status("none", "Bezterminowe", None)
    days = (exp - today).days
    if days < 0:
        return Status("expired", f"Przeterminowane ({-days} dni)", days)
    start = reminder_start(rec)
    if start and today >= start:
        return Status("due", f"Do odnowienia ({days} dni)", days)
    return Status("ok", f"Ważne ({days} dni)", days)


def reminder_start(rec) -> date | None:
    """Data, od której wpis jest sygnalizowany jako wymagający odnowienia."""
    custom = parse_date(rec["remind_date"])
    if custom:
        return custom
    exp = parse_date(rec["expiry_date"])
    if exp is None:
        return None
    return exp - timedelta(days=int(rec["remind_days"] or 0))


def reminder_active(rec, today: date | None = None) -> bool:
    """Czy dla wpisu należy dziś pokazać przypomnienie."""
    today = today or date.today()
    if rec["archived"] or not rec["remind_enabled"]:
        return False
    start = reminder_start(rec)
    if start is None or today < start:
        return False
    snooze = parse_date(rec["snooze_until"])
    if snooze and today < snooze:
        return False
    return True


SCHEMA = """
CREATE TABLE IF NOT EXISTS employees (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    last_name TEXT NOT NULL,
    first_name TEXT NOT NULL DEFAULT '',
    position TEXT NOT NULL DEFAULT '',
    department TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT '',
    active INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS vehicles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    registration TEXT NOT NULL,
    make_model TEXT NOT NULL DEFAULT '',
    vin TEXT NOT NULL DEFAULT '',
    year TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT '',
    active INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS records (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,
    employee_id INTEGER REFERENCES employees(id) ON DELETE SET NULL,
    vehicle_id INTEGER REFERENCES vehicles(id) ON DELETE SET NULL,
    type TEXT NOT NULL DEFAULT '',
    category TEXT NOT NULL DEFAULT '',
    number TEXT NOT NULL DEFAULT '',
    issuer TEXT NOT NULL DEFAULT '',
    issue_date TEXT,
    expiry_date TEXT,
    remind_enabled INTEGER NOT NULL DEFAULT 1,
    remind_days INTEGER NOT NULL DEFAULT 30,
    remind_date TEXT,
    snooze_until TEXT,
    notes TEXT NOT NULL DEFAULT '',
    archived INTEGER NOT NULL DEFAULT 0,
    created TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
CREATE TABLE IF NOT EXISTS attachments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    record_id INTEGER NOT NULL REFERENCES records(id) ON DELETE CASCADE,
    original_name TEXT NOT NULL,
    stored_name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    added TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT
);
"""


class Database:
    def __init__(self, path: Path | None = None):
        self.data_dir = app_data_dir() if path is None else Path(path).parent
        self.scan_dir = self.data_dir / "skany"
        self.scan_dir.mkdir(parents=True, exist_ok=True)
        self.path = path or (self.data_dir / "ewidencja.db")
        self.conn = sqlite3.connect(str(self.path))
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    # ---------- ustawienia ----------
    def get_setting(self, key: str, default: str = "") -> str:
        row = self.conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return row["value"] if row else default

    def set_setting(self, key: str, value) -> None:
        self.conn.execute("INSERT OR REPLACE INTO settings(key, value) VALUES(?, ?)", (key, str(value)))
        self.conn.commit()

    def default_remind_days(self, kind: str) -> int:
        try:
            return int(self.get_setting(f"remind_days_{kind}", str(DEFAULT_REMIND_DAYS[kind])))
        except ValueError:
            return DEFAULT_REMIND_DAYS[kind]

    # ---------- pracownicy ----------
    def employees(self, include_inactive: bool = True):
        sql = "SELECT * FROM employees"
        if not include_inactive:
            sql += " WHERE active=1"
        return self.conn.execute(sql + " ORDER BY last_name COLLATE NOCASE, first_name COLLATE NOCASE").fetchall()

    def save_employee(self, data: dict, emp_id: int | None = None) -> int:
        cols = ["last_name", "first_name", "position", "department", "notes", "active"]
        return self._save("employees", cols, data, emp_id)

    def delete_employee(self, emp_id: int) -> None:
        self.conn.execute("DELETE FROM employees WHERE id=?", (emp_id,))
        self.conn.commit()

    # ---------- pojazdy ----------
    def vehicles(self, include_inactive: bool = True):
        sql = "SELECT * FROM vehicles"
        if not include_inactive:
            sql += " WHERE active=1"
        return self.conn.execute(sql + " ORDER BY registration COLLATE NOCASE").fetchall()

    def save_vehicle(self, data: dict, veh_id: int | None = None) -> int:
        cols = ["registration", "make_model", "vin", "year", "notes", "active"]
        return self._save("vehicles", cols, data, veh_id)

    def delete_vehicle(self, veh_id: int) -> None:
        self.conn.execute("DELETE FROM vehicles WHERE id=?", (veh_id,))
        self.conn.commit()

    # ---------- wpisy ----------
    RECORD_SELECT = """
        SELECT r.*,
               TRIM(COALESCE(e.last_name,'') || ' ' || COALESCE(e.first_name,'')) AS employee_name,
               e.position AS employee_position,
               e.department AS employee_department,
               TRIM(COALESCE(v.registration,'') ||
                    CASE WHEN COALESCE(v.make_model,'') <> '' THEN ' – ' || v.make_model ELSE '' END) AS vehicle_name,
               (SELECT COUNT(*) FROM attachments a WHERE a.record_id = r.id) AS attachment_count
        FROM records r
        LEFT JOIN employees e ON e.id = r.employee_id
        LEFT JOIN vehicles v ON v.id = r.vehicle_id
    """

    def records(self, kind: str | None = None, include_archived: bool = False):
        where, params = [], []
        if kind:
            where.append("r.kind=?")
            params.append(kind)
        if not include_archived:
            where.append("r.archived=0")
        sql = self.RECORD_SELECT
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY (r.expiry_date IS NULL), r.expiry_date"
        return self.conn.execute(sql, params).fetchall()

    def record(self, rec_id: int):
        return self.conn.execute(self.RECORD_SELECT + " WHERE r.id=?", (rec_id,)).fetchone()

    RECORD_COLS = [
        "kind", "employee_id", "vehicle_id", "type", "category", "number", "issuer",
        "issue_date", "expiry_date", "remind_enabled", "remind_days", "remind_date",
        "snooze_until", "notes", "archived",
    ]

    def save_record(self, data: dict, rec_id: int | None = None) -> int:
        return self._save("records", self.RECORD_COLS, data, rec_id)

    def delete_record(self, rec_id: int) -> None:
        for att in self.attachments(rec_id):
            self._remove_scan_file(att["stored_name"])
        self.conn.execute("DELETE FROM records WHERE id=?", (rec_id,))
        self.conn.commit()

    def set_snooze(self, rec_id: int, until: date | None) -> None:
        self.conn.execute("UPDATE records SET snooze_until=? WHERE id=?",
                          (until.isoformat() if until else None, rec_id))
        self.conn.commit()

    def active_reminders(self, today: date | None = None):
        return [r for r in self.records() if reminder_active(r, today)]

    # ---------- załączniki / skany ----------
    def attachments(self, rec_id: int):
        return self.conn.execute(
            "SELECT * FROM attachments WHERE record_id=? ORDER BY id", (rec_id,)).fetchall()

    def add_attachment(self, rec_id: int, source: str, description: str = "",
                       original_name: str | None = None) -> int:
        src = Path(source)
        stored = f"{uuid.uuid4().hex}{src.suffix.lower()}"
        shutil.copy2(src, self.scan_dir / stored)
        cur = self.conn.execute(
            "INSERT INTO attachments(record_id, original_name, stored_name, description) VALUES(?,?,?,?)",
            (rec_id, original_name or src.name, stored, description))
        self.conn.commit()
        return cur.lastrowid

    def copy_attachments(self, from_rec: int, to_rec: int) -> None:
        for att in self.attachments(from_rec):
            path = self.attachment_path(att)
            if path.exists():
                self.add_attachment(to_rec, str(path), att["description"], att["original_name"])

    def attachment_path(self, att) -> Path:
        return self.scan_dir / att["stored_name"]

    def delete_attachment(self, att_id: int) -> None:
        row = self.conn.execute("SELECT stored_name FROM attachments WHERE id=?", (att_id,)).fetchone()
        if row:
            self._remove_scan_file(row["stored_name"])
        self.conn.execute("DELETE FROM attachments WHERE id=?", (att_id,))
        self.conn.commit()

    def _remove_scan_file(self, stored_name: str) -> None:
        try:
            (self.scan_dir / stored_name).unlink(missing_ok=True)
        except OSError:
            pass

    # ---------- kopia zapasowa ----------
    def backup(self, target_zip: str) -> None:
        import zipfile
        self.conn.commit()
        tmp = self.data_dir / "_backup.db"
        bck = sqlite3.connect(str(tmp))
        with bck:
            self.conn.backup(bck)
        bck.close()
        with zipfile.ZipFile(target_zip, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.write(tmp, "ewidencja.db")
            for f in self.scan_dir.iterdir():
                zf.write(f, f"skany/{f.name}")
        tmp.unlink(missing_ok=True)

    # ---------- pomocnicze ----------
    def _save(self, table: str, cols: list[str], data: dict, row_id: int | None) -> int:
        values = [data.get(c) for c in cols if c in data]
        used = [c for c in cols if c in data]
        if row_id is None:
            sql = f"INSERT INTO {table}({','.join(used)}) VALUES({','.join('?' * len(used))})"
            cur = self.conn.execute(sql, values)
            row_id = cur.lastrowid
        else:
            sql = f"UPDATE {table} SET {', '.join(c + '=?' for c in used)} WHERE id=?"
            self.conn.execute(sql, values + [row_id])
        self.conn.commit()
        return row_id
