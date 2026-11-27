"""Warstwa danych – SQLite (lokalnie lub w folderze sieciowym współdzielonym przez kilka komputerów)."""
from __future__ import annotations

import calendar
import os
import shutil
import socket
import sqlite3
import uuid
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

from .config import configured_data_dir
from .jobs import JOBS_SCHEMA, JobsMixin
from .kinds import KIND_CONTRACT, KIND_PAYMENT, KINDS

DB_NAME = "ewidencja.db"


class ConflictError(Exception):
    """Wpis zmieniony w międzyczasie na innym komputerze."""


class DeletedError(Exception):
    """Wpis usunięty w międzyczasie na innym komputerze."""


def workstation() -> str:
    user = os.environ.get("USERNAME") or os.environ.get("USER") or ""
    host = socket.gethostname()
    return f"{user}@{host}" if user else host


# ---------------------------------------------------------------------------------------------- daty
def parse_date(value) -> date | None:
    if not value:
        return None
    if isinstance(value, date):
        return value
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError:
        return None


def fmt_date(value) -> str:
    value = parse_date(value)
    return value.strftime("%d.%m.%Y") if value else ""


def add_months(d: date, months: int) -> date:
    m = d.month - 1 + months
    y, m = d.year + m // 12, m % 12 + 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def fmt_amount(v) -> str:
    if v is None or v == "":
        return ""
    s = f"{float(v):,.2f}".replace(",", " ").replace(".", ",")
    return f"{s} zł"


def normalize_account(acc: str) -> str:
    return "".join(c for c in (acc or "").upper() if c.isalnum())


def format_account(acc: str) -> str:
    a = normalize_account(acc)
    if a.startswith("PL"):
        a = a[2:]
    if len(a) == 26 and a.isdigit():
        return a[:2] + " " + " ".join(a[i:i + 4] for i in range(2, 26, 4))
    return acc.strip()


def account_valid(acc: str) -> bool:
    """Walidacja polskiego NRB / IBAN (suma kontrolna mod 97)."""
    a = normalize_account(acc)
    if a.startswith("PL"):
        a = a[2:]
    if len(a) != 26 or not a.isdigit():
        return False
    return int(a[2:] + "2521" + a[:2]) % 97 == 1


# ---------------------------------------------------------------------------------------------- status
@dataclass
class Status:
    code: str          # expired / due / ok / open / paid / none / archived
    label: str
    days_left: int | None


def record_status(rec, today: date | None = None) -> Status:
    today = today or date.today()
    kd = KINDS.get(rec["kind"])
    words = kd.status_words if kd else {}
    if rec["archived"]:
        return Status("archived", "Archiwalne", None)
    if rec["kind"] == KIND_PAYMENT and _get(rec, "paid_date"):
        return Status("paid", f"Zapłacono {fmt_date(rec['paid_date'])}", None)
    exp = parse_date(rec["expiry_date"])
    if exp is None:
        txt = kd.no_expiry_text if kd else "bezterminowe"
        return Status("open" if rec["kind"] == KIND_PAYMENT else "none", txt[:1].upper() + txt[1:], None)
    days = (exp - today).days
    if days < 0:
        return Status("expired", f"{words.get('expired', 'Przeterminowane')} ({-days} dni temu)"
                      if rec["kind"] in (KIND_CONTRACT, KIND_PAYMENT)
                      else f"Przeterminowane ({-days} dni)", days)
    start = reminder_start(rec)
    if start and today >= start:
        return Status("due", f"{words.get('due', 'Do odnowienia')} ({days} dni)", days)
    code = "open" if rec["kind"] == KIND_PAYMENT else "ok"
    return Status(code, f"{words.get('ok', 'Ważne')} ({days} dni)", days)


def _get(rec, key):
    try:
        return rec[key]
    except (KeyError, IndexError):
        return None


def reminder_start(rec) -> date | None:
    custom = parse_date(rec["remind_date"])
    if custom:
        return custom
    exp = parse_date(rec["expiry_date"])
    if exp is None:
        return None
    return exp - timedelta(days=int(rec["remind_days"] or 0))


def reminder_active(rec, today: date | None = None) -> bool:
    today = today or date.today()
    if rec["archived"] or not rec["remind_enabled"]:
        return False
    if rec["kind"] == KIND_PAYMENT and _get(rec, "paid_date"):
        return False
    start = reminder_start(rec)
    if start is None or today < start:
        return False
    snooze = parse_date(rec["snooze_until"])
    if snooze and today < snooze:
        return False
    return True


# ---------------------------------------------------------------------------------------------- schemat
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

# kolumny dodane w wersji 2 (migracja istniejących baz)
MIGRATIONS = {
    "records": [("start_date", "TEXT"), ("paid_date", "TEXT"), ("amount", "REAL"),
                ("extra", "TEXT NOT NULL DEFAULT ''"), ("recipient", "TEXT NOT NULL DEFAULT ''"),
                ("account", "TEXT NOT NULL DEFAULT ''"), ("version", "INTEGER NOT NULL DEFAULT 0"),
                ("modified", "TEXT"), ("modified_by", "TEXT NOT NULL DEFAULT ''")],
    "employees": [("version", "INTEGER NOT NULL DEFAULT 0")],
    "vehicles": [("version", "INTEGER NOT NULL DEFAULT 0")],
}


class Database(JobsMixin):
    def __init__(self, data_dir: Path | str | None = None):
        self.data_dir = Path(data_dir) if data_dir else configured_data_dir()
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.scan_dir = self.data_dir / "skany"
        self.scan_dir.mkdir(parents=True, exist_ok=True)
        self.path = self.data_dir / DB_NAME
        self.is_network = str(self.data_dir).startswith(("\\\\", "//"))
        self.conn = sqlite3.connect(str(self.path), timeout=20)
        self.conn.row_factory = sqlite3.Row
        # WAL nie działa na udziałach sieciowych – klasyczny dziennik + oczekiwanie na blokadę
        self.conn.execute("PRAGMA journal_mode=DELETE")
        self.conn.execute("PRAGMA busy_timeout=20000")
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.executescript(SCHEMA)
        self.conn.executescript(JOBS_SCHEMA)
        self._migrate()
        self.conn.commit()
        self._data_version = self._read_data_version()

    def _migrate(self):
        for table, cols in MIGRATIONS.items():
            have = {r["name"] for r in self.conn.execute(f"PRAGMA table_info({table})")}
            for name, decl in cols:
                if name not in have:
                    self.conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {decl}")

    # ---------- wykrywanie zmian z innych komputerów ----------
    def _read_data_version(self) -> int:
        return self.conn.execute("PRAGMA data_version").fetchone()[0]

    def changed_externally(self) -> bool:
        try:
            v = self._read_data_version()
        except sqlite3.Error:
            return False
        if v != self._data_version:
            self._data_version = v
            return True
        return False

    # ---------- ustawienia wspólne ----------
    def get_setting(self, key: str, default: str = "") -> str:
        row = self.conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return row["value"] if row else default

    def set_setting(self, key: str, value) -> None:
        self.conn.execute("INSERT OR REPLACE INTO settings(key, value) VALUES(?, ?)", (key, str(value)))
        self.conn.commit()

    def default_remind_days(self, kind: str) -> int:
        try:
            return int(self.get_setting(f"remind_days_{kind}", str(KINDS[kind].default_remind)))
        except ValueError:
            return KINDS[kind].default_remind

    # ---------- pracownicy ----------
    def employees(self, include_inactive: bool = True):
        sql = "SELECT * FROM employees"
        if not include_inactive:
            sql += " WHERE active=1"
        return self.conn.execute(sql + " ORDER BY last_name COLLATE NOCASE, first_name COLLATE NOCASE").fetchall()

    def employee(self, emp_id):
        return self.conn.execute("SELECT * FROM employees WHERE id=?", (emp_id,)).fetchone()

    def save_employee(self, data: dict, emp_id: int | None = None, version: int | None = None) -> int:
        cols = ["last_name", "first_name", "position", "department", "notes", "active"]
        return self._save("employees", cols, data, emp_id, version)

    def delete_employee(self, emp_id: int) -> None:
        self.conn.execute("DELETE FROM employees WHERE id=?", (emp_id,))
        self.conn.commit()

    # ---------- pojazdy ----------
    def vehicles(self, include_inactive: bool = True):
        sql = "SELECT * FROM vehicles"
        if not include_inactive:
            sql += " WHERE active=1"
        return self.conn.execute(sql + " ORDER BY registration COLLATE NOCASE").fetchall()

    def vehicle(self, veh_id):
        return self.conn.execute("SELECT * FROM vehicles WHERE id=?", (veh_id,)).fetchone()

    def save_vehicle(self, data: dict, veh_id: int | None = None, version: int | None = None) -> int:
        cols = ["registration", "make_model", "vin", "year", "notes", "active"]
        return self._save("vehicles", cols, data, veh_id, version)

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
        "kind", "employee_id", "vehicle_id", "type", "category", "number", "issuer", "extra", "recipient",
        "account", "amount", "issue_date", "start_date", "expiry_date", "paid_date", "remind_enabled",
        "remind_days", "remind_date", "snooze_until", "notes", "archived",
    ]

    def save_record(self, data: dict, rec_id: int | None = None, version: int | None = None) -> int:
        data = dict(data)
        data["modified"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        data["modified_by"] = workstation()
        return self._save("records", self.RECORD_COLS + ["modified", "modified_by"], data, rec_id, version)

    def delete_record(self, rec_id: int) -> None:
        for att in self.attachments(rec_id):
            self._remove_scan_file(att["stored_name"])
        self.conn.execute("DELETE FROM records WHERE id=?", (rec_id,))
        self.conn.commit()

    def set_snooze(self, rec_id: int, until: date | None) -> None:
        self.save_record({"snooze_until": until.isoformat() if until else None}, rec_id)

    def set_paid(self, rec_id: int, paid: date | None) -> None:
        self.save_record({"paid_date": paid.isoformat() if paid else None}, rec_id)

    def active_reminders(self, today: date | None = None):
        return [r for r in self.records() if reminder_active(r, today)]

    def distinct_values(self, column: str, kind: str | None = None) -> list[str]:
        assert column in ("type", "category", "issuer", "recipient", "extra")
        sql = f"SELECT DISTINCT {column} FROM records WHERE {column} <> ''"
        params = []
        if kind:
            sql += " AND kind=?"
            params.append(kind)
        return [r[0] for r in self.conn.execute(sql + f" ORDER BY {column} COLLATE NOCASE", params)]

    def last_account_for(self, recipient: str) -> str:
        row = self.conn.execute(
            "SELECT account FROM records WHERE kind=? AND recipient=? AND account<>'' ORDER BY id DESC LIMIT 1",
            (KIND_PAYMENT, recipient)).fetchone()
        return row["account"] if row else ""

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

    # ---------- kopia zapasowa / przeniesienie ----------
    def backup(self, target_zip: str) -> None:
        import tempfile
        import zipfile
        self.conn.commit()
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir) / DB_NAME
            bck = sqlite3.connect(str(tmp))
            with bck:
                self.conn.backup(bck)
            bck.close()
            with zipfile.ZipFile(target_zip, "w", zipfile.ZIP_DEFLATED) as zf:
                zf.write(tmp, DB_NAME)
                for f in self.scan_dir.iterdir():
                    zf.write(f, f"skany/{f.name}")

    def copy_to(self, target_dir: Path) -> None:
        """Kopiuje bazę i skany do innego folderu (np. sieciowego)."""
        target_dir = Path(target_dir)
        (target_dir / "skany").mkdir(parents=True, exist_ok=True)
        self.conn.commit()
        bck = sqlite3.connect(str(target_dir / DB_NAME))
        with bck:
            self.conn.backup(bck)
        bck.execute("PRAGMA journal_mode=DELETE")
        bck.close()
        for f in self.scan_dir.iterdir():
            shutil.copy2(f, target_dir / "skany" / f.name)

    def close(self):
        try:
            self.conn.close()
        except sqlite3.Error:
            pass

    # ---------- pomocnicze ----------
    def _save(self, table: str, cols: list[str], data: dict, row_id: int | None,
              version: int | None = None) -> int:
        used = [c for c in cols if c in data]
        values = [data[c] for c in used]
        if row_id is None:
            sql = f"INSERT INTO {table}({','.join(used)}) VALUES({','.join('?' * len(used))})"
            cur = self.conn.execute(sql, values)
            row_id = cur.lastrowid
        else:
            sql = f"UPDATE {table} SET {', '.join(c + '=?' for c in used)}, version=version+1 WHERE id=?"
            params = values + [row_id]
            if version is not None:
                sql += " AND version=?"
                params.append(version)
            cur = self.conn.execute(sql, params)
            if cur.rowcount == 0:
                self.conn.rollback()
                exists = self.conn.execute(f"SELECT 1 FROM {table} WHERE id=?", (row_id,)).fetchone()
                raise ConflictError() if exists else DeletedError()
        self.conn.commit()
        return row_id
