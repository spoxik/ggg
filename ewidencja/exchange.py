"""Wymiana danych z aplikacją na Androida (plik JSON).

Format (wersja 1):
{
  "format": "nowel-dziennik", "version": 1, "exported": "...", "device": "...",
  "clients":   [{"uid","name","address","phone","nip","notes"}],
  "jobs":      [{"uid","client_uid","name","number","start_date","end_date","status","notes"}],
  "materials": [{"uid","job_uid","date","name","unit","quantity","notes"}],
  "work":      [{"uid","job_uid","date","workers","people","hours","description"}]
}
Rekordy są dopasowywane po "uid" – ponowny import tego samego pliku nie tworzy duplikatów,
a zmienione na telefonie wpisy są aktualizowane.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime

from .jobs import JOB_STATUSES, new_uid

FORMAT = "nowel-dziennik"


@dataclass
class ImportResult:
    clients_new: int = 0
    clients_matched: int = 0
    jobs_new: int = 0
    jobs_updated: int = 0
    materials_new: int = 0
    materials_updated: int = 0
    work_new: int = 0
    work_updated: int = 0
    skipped: list = field(default_factory=list)

    def summary(self) -> str:
        lines = [
            f"Klienci: nowi {self.clients_new}, dopasowani {self.clients_matched}",
            f"Zlecenia: nowe {self.jobs_new}, zaktualizowane {self.jobs_updated}",
            f"Materiały: nowe pozycje {self.materials_new}, zaktualizowane {self.materials_updated}",
            f"Dziennik prac: nowe wpisy {self.work_new}, zaktualizowane {self.work_updated}",
        ]
        if self.skipped:
            lines.append(f"Pominięto: {len(self.skipped)}")
            lines += [f"  • {s}" for s in self.skipped[:10]]
        return "\n".join(lines)


def _s(v) -> str:
    return "" if v is None else str(v).strip()


def _date(v):
    v = _s(v)[:10]
    try:
        datetime.strptime(v, "%Y-%m-%d")
        return v
    except ValueError:
        return None


def _num(v, default=0.0) -> float:
    try:
        return float(str(v).replace(",", "."))
    except (TypeError, ValueError):
        return default


def load_file(path: str) -> dict:
    with open(path, encoding="utf-8-sig") as f:
        data = json.load(f)
    if not isinstance(data, dict) or data.get("format") != FORMAT:
        raise ValueError("To nie jest plik eksportu z aplikacji NOWEL Dziennik (nieprawidłowy format).")
    return data


def preview(data: dict) -> str:
    return (f"Plik z urządzenia: {data.get('device') or '—'}\n"
            f"Data eksportu: {_s(data.get('exported'))[:16].replace('T', ' ')}\n\n"
            f"Klienci: {len(data.get('clients', []))}\n"
            f"Zlecenia: {len(data.get('jobs', []))}\n"
            f"Pozycje materiałowe: {len(data.get('materials', []))}\n"
            f"Wpisy dziennika prac: {len(data.get('work', []))}")


def import_data(db, data: dict) -> ImportResult:
    res = ImportResult()
    conn = db.conn
    client_map: dict[str, int] = {}
    job_map: dict[str, int] = {}

    for c in data.get("clients", []):
        uid, name = _s(c.get("uid")), _s(c.get("name"))
        if not name:
            continue
        row = conn.execute("SELECT id FROM clients WHERE uid=?", (uid,)).fetchone() if uid else None
        if row is None:
            row = conn.execute("SELECT id FROM clients WHERE name=? COLLATE NOCASE", (name,)).fetchone()
        if row:
            client_map[uid] = row["id"]
            res.clients_matched += 1
            # uzupełnij puste dane
            cur = db.client(row["id"])
            upd = {k: _s(c.get(k)) for k in ("address", "phone", "nip", "notes") if _s(c.get(k)) and not cur[k]}
            if upd:
                db.save_client(upd, row["id"])
        else:
            client_map[uid] = db.save_client({"uid": uid or new_uid(), "name": name, "address": _s(c.get("address")),
                                              "phone": _s(c.get("phone")), "nip": _s(c.get("nip")),
                                              "notes": _s(c.get("notes"))})
            res.clients_new += 1

    for j in data.get("jobs", []):
        uid, name = _s(j.get("uid")), _s(j.get("name"))
        if not uid or not name:
            res.skipped.append(f"zlecenie bez nazwy/uid: {name or uid}")
            continue
        client_id = client_map.get(_s(j.get("client_uid")))
        status = _s(j.get("status")) if _s(j.get("status")) in JOB_STATUSES else "open"
        fields = {"client_id": client_id, "name": name, "start_date": _date(j.get("start_date")),
                  "end_date": _date(j.get("end_date")), "status": status}
        if _s(j.get("number")):
            fields["number"] = _s(j.get("number"))
        row = conn.execute("SELECT id, notes FROM jobs WHERE uid=?", (uid,)).fetchone()
        if row is None and client_id:
            row = conn.execute("SELECT id, notes FROM jobs WHERE client_id=? AND name=? COLLATE NOCASE",
                               (client_id, name)).fetchone()
        if row:
            if _s(j.get("notes")) and _s(j.get("notes")) not in row["notes"]:
                fields["notes"] = (row["notes"] + "\n" + _s(j.get("notes"))).strip()
            if fields["start_date"] is None:
                fields.pop("start_date")
            db.save_job(fields, row["id"])
            job_map[uid] = row["id"]
            res.jobs_updated += 1
        else:
            fields.update({"uid": uid, "notes": _s(j.get("notes"))})
            job_map[uid] = db.save_job(fields)
            res.jobs_new += 1

    def job_id_for(entry):
        jid = job_map.get(_s(entry.get("job_uid")))
        if jid is None:
            row = conn.execute("SELECT id FROM jobs WHERE uid=?", (_s(entry.get("job_uid")),)).fetchone()
            jid = row["id"] if row else None
        return jid

    for m in data.get("materials", []):
        jid, name = job_id_for(m), _s(m.get("name"))
        if jid is None or not name:
            res.skipped.append(f"materiał bez zlecenia: {name}")
            continue
        uid = _s(m.get("uid")) or new_uid()
        fields = {"job_id": jid, "date": _date(m.get("date")), "name": name, "unit": _s(m.get("unit")) or "szt",
                  "quantity": _num(m.get("quantity")), "notes": _s(m.get("notes")), "source": "telefon"}
        row = conn.execute("SELECT id FROM job_materials WHERE uid=?", (uid,)).fetchone()
        if row:
            db.save_material(fields, row["id"])
            res.materials_updated += 1
        else:
            fields["uid"] = uid
            db.save_material(fields)
            res.materials_new += 1

    for w in data.get("work", []):
        jid = job_id_for(w)
        if jid is None:
            res.skipped.append(f"wpis dziennika bez zlecenia: {_s(w.get('date'))}")
            continue
        uid = _s(w.get("uid")) or new_uid()
        fields = {"job_id": jid, "date": _date(w.get("date")), "workers": _s(w.get("workers")),
                  "people": max(int(_num(w.get("people"), 1)), 1), "hours": _num(w.get("hours")),
                  "description": _s(w.get("description")), "source": "telefon"}
        row = conn.execute("SELECT id FROM job_work WHERE uid=?", (uid,)).fetchone()
        if row:
            db.save_work(fields, row["id"])
            res.work_updated += 1
        else:
            fields["uid"] = uid
            db.save_work(fields)
            res.work_new += 1
    return res


def export_for_phone(db, path: str, only_open: bool = True) -> int:
    """Eksport klientów i zleceń (bez wpisów) – do wczytania w telefonie."""
    jobs = [j for j in db.jobs() if not only_open or j["status"] != "done"]
    clients = db.clients()
    uid_by_client = {}
    for c in clients:
        if not c["uid"]:
            db.save_client({"uid": new_uid()}, c["id"])
        uid_by_client[c["id"]] = db.client(c["id"])["uid"]
    out_jobs = []
    for j in jobs:
        uid = j["uid"]
        if not uid:
            uid = new_uid()
            db.save_job({"uid": uid}, j["id"])
        out_jobs.append({"uid": uid, "client_uid": uid_by_client.get(j["client_id"]), "name": j["name"],
                         "number": j["number"], "start_date": j["start_date"], "end_date": j["end_date"],
                         "status": j["status"], "notes": j["notes"]})
    data = {
        "format": FORMAT, "version": 1, "exported": datetime.now().isoformat(timespec="seconds"),
        "device": "Windows",
        "clients": [{"uid": uid_by_client[c["id"]], "name": c["name"], "address": c["address"], "phone": c["phone"],
                     "nip": c["nip"], "notes": c["notes"]} for c in clients],
        "jobs": out_jobs, "materials": [], "work": [],
        "employees": [f"{e['first_name']} {e['last_name']}".strip() for e in db.employees(include_inactive=False)],
        "material_names": [{"name": n, "unit": u} for n, (u, _) in db.material_names().items()],
    }
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    return len(out_jobs)
