"""Okna dialogowe."""
from __future__ import annotations

import os
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

from PySide6.QtCore import QDate, Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox,
                               QFileDialog, QFormLayout, QGroupBox, QHBoxLayout, QInputDialog, QLabel,
                               QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit,
                               QPushButton, QRadioButton, QSpinBox, QVBoxLayout)

from .db import (KIND_INSPECTION, KIND_LABELS, KIND_MEDICAL, KIND_PERMIT, PRESET_TYPES, Database, fmt_date,
                 parse_date, reminder_start)
from .pdf_export import DEFAULT_FIELDS, FIELDS
from .widgets import DateEdit, OptionalDate, qdate_to_iso

SCAN_FILTER = "Skany i dokumenty (*.pdf *.jpg *.jpeg *.png *.bmp *.tif *.tiff *.gif *.webp);;Wszystkie pliki (*.*)"


def open_file(path: Path) -> None:
    if sys.platform.startswith("win"):
        os.startfile(str(path))  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
    else:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))


def pl_buttons(bb: QDialogButtonBox) -> QDialogButtonBox:
    """Polskie napisy na standardowych przyciskach."""
    for std, text in ((QDialogButtonBox.Save, "Zapisz"), (QDialogButtonBox.Cancel, "Anuluj"),
                      (QDialogButtonBox.Ok, "OK")):
        btn = bb.button(std)
        if btn and btn.text() in ("Save", "Cancel", "OK", "&Save", "&Cancel", "&OK"):
            btn.setText(text)
    return bb


def add_years(d: date, years: int) -> date:
    try:
        return d.replace(year=d.year + years)
    except ValueError:  # 29 lutego
        return d.replace(year=d.year + years, day=28)


# ----------------------------------------------------------------------------------------------
class EmployeeDialog(QDialog):
    def __init__(self, parent, row=None):
        super().__init__(parent)
        self.setWindowTitle("Pracownik")
        self.setMinimumWidth(420)
        form = QFormLayout(self)
        self.last = QLineEdit()
        self.first = QLineEdit()
        self.position = QLineEdit()
        self.department = QLineEdit()
        self.notes = QPlainTextEdit()
        self.notes.setFixedHeight(70)
        self.active = QCheckBox("Aktywny (zatrudniony)")
        self.active.setChecked(True)
        form.addRow("Nazwisko *", self.last)
        form.addRow("Imię", self.first)
        form.addRow("Stanowisko", self.position)
        form.addRow("Dział", self.department)
        form.addRow("Uwagi", self.notes)
        form.addRow("", self.active)
        if row:
            self.last.setText(row["last_name"])
            self.first.setText(row["first_name"])
            self.position.setText(row["position"])
            self.department.setText(row["department"])
            self.notes.setPlainText(row["notes"])
            self.active.setChecked(bool(row["active"]))
        bb = pl_buttons(QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel))
        bb.accepted.connect(self._accept)
        bb.rejected.connect(self.reject)
        form.addRow(bb)

    def _accept(self):
        if not self.last.text().strip():
            QMessageBox.warning(self, "Brak danych", "Podaj nazwisko.")
            return
        self.accept()

    def data(self) -> dict:
        return {"last_name": self.last.text().strip(), "first_name": self.first.text().strip(),
                "position": self.position.text().strip(), "department": self.department.text().strip(),
                "notes": self.notes.toPlainText().strip(), "active": int(self.active.isChecked())}


class VehicleDialog(QDialog):
    def __init__(self, parent, row=None):
        super().__init__(parent)
        self.setWindowTitle("Pojazd / urządzenie")
        self.setMinimumWidth(420)
        form = QFormLayout(self)
        self.reg = QLineEdit()
        self.model = QLineEdit()
        self.vin = QLineEdit()
        self.year = QLineEdit()
        self.notes = QPlainTextEdit()
        self.notes.setFixedHeight(70)
        self.active = QCheckBox("Aktywny (w użytkowaniu)")
        self.active.setChecked(True)
        form.addRow("Nr rejestracyjny / ewid. *", self.reg)
        form.addRow("Marka i model", self.model)
        form.addRow("VIN / nr fabryczny", self.vin)
        form.addRow("Rok produkcji", self.year)
        form.addRow("Uwagi", self.notes)
        form.addRow("", self.active)
        if row:
            self.reg.setText(row["registration"])
            self.model.setText(row["make_model"])
            self.vin.setText(row["vin"])
            self.year.setText(row["year"])
            self.notes.setPlainText(row["notes"])
            self.active.setChecked(bool(row["active"]))
        bb = pl_buttons(QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel))
        bb.accepted.connect(self._accept)
        bb.rejected.connect(self.reject)
        form.addRow(bb)

    def _accept(self):
        if not self.reg.text().strip():
            QMessageBox.warning(self, "Brak danych", "Podaj numer rejestracyjny / ewidencyjny.")
            return
        self.accept()

    def data(self) -> dict:
        return {"registration": self.reg.text().strip().upper(), "make_model": self.model.text().strip(),
                "vin": self.vin.text().strip(), "year": self.year.text().strip(),
                "notes": self.notes.toPlainText().strip(), "active": int(self.active.isChecked())}


# ----------------------------------------------------------------------------------------------
class RecordDialog(QDialog):
    """Dodawanie / edycja / odnawianie wpisu (przegląd, badanie, uprawnienie)."""

    def __init__(self, parent, db: Database, kind: str, rec_id: int | None = None, renew_from: int | None = None):
        super().__init__(parent)
        self.db, self.kind, self.rec_id, self.renew_from = db, kind, rec_id, renew_from
        self.pending_files: list[tuple[str, str]] = []   # (ścieżka, opis)
        self.pending_deletes: list[int] = []
        title = KIND_LABELS[kind]
        if renew_from:
            title += " – odnowienie"
        elif rec_id:
            title += " – edycja"
        else:
            title += " – nowy wpis"
        self.setWindowTitle(title)
        self.setMinimumWidth(700)

        main = QVBoxLayout(self)
        form = QFormLayout()
        main.addLayout(form)

        # --- podmiot ---
        self.owner = QComboBox()
        self.owner.setEditable(False)
        owner_row = QHBoxLayout()
        owner_row.addWidget(self.owner, 1)
        btn_new_owner = QPushButton("Nowy…")
        owner_row.addWidget(btn_new_owner)
        if kind == KIND_INSPECTION:
            form.addRow("Pojazd / urządzenie *", owner_row)
            btn_new_owner.clicked.connect(self._new_vehicle)
        else:
            form.addRow("Pracownik *", owner_row)
            btn_new_owner.clicked.connect(self._new_employee)
        self._fill_owners()

        self.type = QComboBox()
        self.type.setEditable(True)
        self.type.addItems(PRESET_TYPES[kind])
        self.type.setCurrentText("")
        form.addRow("Rodzaj *", self.type)

        self.category = QLineEdit()
        if kind == KIND_PERMIT:
            self.category.setPlaceholderText("np. I WJO, II WJO, grupa 1 do 1 kV, kat. C+E…")
            form.addRow("Kategoria / zakres", self.category)
        elif kind == KIND_MEDICAL:
            self.category.setPlaceholderText("np. zdolny do pracy, z ograniczeniami…")
            form.addRow("Wynik / orzeczenie", self.category)
        else:
            self.category.setPlaceholderText("np. stacja kontroli, przebieg km…")
            form.addRow("Szczegóły", self.category)

        self.number = QLineEdit()
        form.addRow("Numer dokumentu", self.number)
        self.issuer = QLineEdit()
        self.issuer.setPlaceholderText("np. UDT, SEP, lekarz medycyny pracy, SKP…")
        form.addRow("Wystawca", self.issuer)

        # --- daty ---
        self.issue = OptionalDate("")
        self.issue.check.setText("podaj")
        form.addRow("Data wydania / wykonania", self.issue)

        exp_row = QHBoxLayout()
        self.expiry = DateEdit()
        self.expiry.setDate(QDate.currentDate().addYears(1))
        self.no_expiry = QCheckBox("bezterminowe")
        exp_row.addWidget(self.expiry)
        exp_row.addWidget(self.no_expiry)
        for label, years in (("+1 rok", 1), ("+2 lata", 2), ("+3 lata", 3), ("+5 lat", 5)):
            b = QPushButton(label)
            b.setToolTip("Licz od daty wydania (lub od dziś)")
            b.clicked.connect(lambda _=False, y=years: self._expiry_plus(y))
            exp_row.addWidget(b)
        exp_row.addStretch(1)
        self.no_expiry.toggled.connect(lambda on: self.expiry.setEnabled(not on))
        form.addRow("Ważne do *", exp_row)

        # --- przypomnienie ---
        grp = QGroupBox("Przypomnienie (ustawiane ręcznie)")
        g = QFormLayout(grp)
        self.remind_on = QCheckBox("Przypominaj o odnowieniu")
        self.remind_on.setChecked(True)
        g.addRow(self.remind_on)
        self.remind_mode_days = QRadioButton("ile dni przed upływem terminu:")
        self.remind_mode_date = QRadioButton("od konkretnej daty:")
        self.remind_mode_days.setChecked(True)
        self.remind_days = QSpinBox()
        self.remind_days.setRange(0, 3650)
        self.remind_days.setSuffix(" dni")
        self.remind_days.setValue(db.default_remind_days(kind))
        quick = QHBoxLayout()
        quick.addWidget(self.remind_days)
        for d in (7, 14, 30, 60, 90, 180):
            b = QPushButton(str(d))
            b.setFixedWidth(40)
            b.clicked.connect(lambda _=False, v=d: (self.remind_days.setValue(v), self.remind_mode_days.setChecked(True)))
            quick.addWidget(b)
        quick.addStretch(1)
        g.addRow(self.remind_mode_days, quick)
        self.remind_date = DateEdit()
        g.addRow(self.remind_mode_date, self.remind_date)
        self.remind_info = QLabel()
        self.remind_info.setStyleSheet("color:#555")
        g.addRow(self.remind_info)
        main.addWidget(grp)
        for w in (self.remind_on, self.remind_mode_days, self.remind_mode_date):
            w.toggled.connect(self._update_reminder_ui)
        self.remind_days.valueChanged.connect(self._update_reminder_ui)
        self.remind_date.dateChanged.connect(self._update_reminder_ui)
        self.expiry.dateChanged.connect(self._update_reminder_ui)
        self.no_expiry.toggled.connect(self._update_reminder_ui)

        self.notes = QPlainTextEdit()
        self.notes.setFixedHeight(60)
        main.addWidget(QLabel("Uwagi"))
        main.addWidget(self.notes)

        # --- skany ---
        grp2 = QGroupBox("Skany dokumentów")
        v = QVBoxLayout(grp2)
        self.att_list = QListWidget()
        self.att_list.setFixedHeight(100)
        self.att_list.itemDoubleClicked.connect(self._open_att)
        v.addWidget(self.att_list)
        h = QHBoxLayout()
        for text, fn in (("Dodaj skan…", self._add_att), ("Otwórz", self._open_att),
                         ("Zapisz jako…", self._save_att_as), ("Usuń", self._del_att)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            h.addWidget(b)
        h.addStretch(1)
        v.addLayout(h)
        main.addWidget(grp2)

        self.archive_old = QCheckBox("Przenieś poprzedni wpis do archiwum")
        self.archive_old.setChecked(True)
        if renew_from:
            main.addWidget(self.archive_old)

        bb = pl_buttons(QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel))
        bb.accepted.connect(self._save)
        bb.rejected.connect(self.reject)
        main.addWidget(bb)

        if rec_id:
            self._load(db.record(rec_id))
        elif renew_from:
            self._load_renewal(db.record(renew_from))
        self._refresh_atts()
        self._update_reminder_ui()

    # ---- podmioty
    def _fill_owners(self, select_id: int | None = None):
        cur = select_id if select_id is not None else self.owner.currentData()
        self.owner.clear()
        if self.kind == KIND_INSPECTION:
            for v in self.db.vehicles():
                label = v["registration"] + (f" – {v['make_model']}" if v["make_model"] else "")
                if not v["active"]:
                    label += " (nieaktywny)"
                self.owner.addItem(label, v["id"])
        else:
            for e in self.db.employees():
                label = f"{e['last_name']} {e['first_name']}".strip()
                if e["position"]:
                    label += f" ({e['position']})"
                if not e["active"]:
                    label += " – nieaktywny"
                self.owner.addItem(label, e["id"])
        if cur is not None:
            idx = self.owner.findData(cur)
            if idx >= 0:
                self.owner.setCurrentIndex(idx)

    def _new_employee(self):
        dlg = EmployeeDialog(self)
        if dlg.exec():
            self._fill_owners(self.db.save_employee(dlg.data()))

    def _new_vehicle(self):
        dlg = VehicleDialog(self)
        if dlg.exec():
            self._fill_owners(self.db.save_vehicle(dlg.data()))

    # ---- daty
    def _expiry_plus(self, years: int):
        base = parse_date(self.issue.value()) or date.today()
        d = add_years(base, years)
        self.no_expiry.setChecked(False)
        self.expiry.setDate(QDate(d.year, d.month, d.day))

    def _current_expiry(self) -> str | None:
        return None if self.no_expiry.isChecked() else qdate_to_iso(self.expiry.date())

    def _update_reminder_ui(self, *_):
        on = self.remind_on.isChecked()
        for w in (self.remind_mode_days, self.remind_mode_date, self.remind_days):
            w.setEnabled(on)
        self.remind_days.setEnabled(on and self.remind_mode_days.isChecked())
        self.remind_date.setEnabled(on and self.remind_mode_date.isChecked())
        if not on:
            self.remind_info.setText("Przypomnienie wyłączone.")
            return
        fake = {"remind_date": qdate_to_iso(self.remind_date.date()) if self.remind_mode_date.isChecked() else None,
                "expiry_date": self._current_expiry(), "remind_days": self.remind_days.value()}
        start = reminder_start(fake)
        if start is None:
            self.remind_info.setText("Brak terminu ważności – ustaw konkretną datę przypomnienia.")
        else:
            self.remind_info.setText(f"Przypomnienie będzie pokazywane od: <b>{fmt_date(start)}</b>")

    # ---- wczytanie
    def _load(self, r):
        owner_id = r["vehicle_id"] if self.kind == KIND_INSPECTION else r["employee_id"]
        idx = self.owner.findData(owner_id)
        if idx >= 0:
            self.owner.setCurrentIndex(idx)
        self.type.setCurrentText(r["type"])
        self.category.setText(r["category"])
        self.number.setText(r["number"])
        self.issuer.setText(r["issuer"])
        self.issue.set_value(r["issue_date"])
        exp = parse_date(r["expiry_date"])
        self.no_expiry.setChecked(exp is None)
        if exp:
            self.expiry.setDate(QDate(exp.year, exp.month, exp.day))
        self.remind_on.setChecked(bool(r["remind_enabled"]))
        self.remind_days.setValue(int(r["remind_days"] or 0))
        rd = parse_date(r["remind_date"])
        if rd:
            self.remind_mode_date.setChecked(True)
            self.remind_date.setDate(QDate(rd.year, rd.month, rd.day))
        self.notes.setPlainText(r["notes"])

    def _load_renewal(self, r):
        self._load(r)
        self.number.clear()
        self.remind_mode_days.setChecked(True)
        self.issue.set_value(date.today().isoformat())
        old_issue, old_exp = parse_date(r["issue_date"]), parse_date(r["expiry_date"])
        if old_issue and old_exp and old_exp > old_issue:
            new_exp = date.today() + (old_exp - old_issue)
            self.expiry.setDate(QDate(new_exp.year, new_exp.month, new_exp.day))
        elif old_exp:
            self.expiry.setDate(QDate.currentDate().addYears(1))

    # ---- załączniki
    def _refresh_atts(self):
        self.att_list.clear()
        if self.rec_id:
            for a in self.db.attachments(self.rec_id):
                if a["id"] in self.pending_deletes:
                    continue
                txt = a["original_name"] + (f" – {a['description']}" if a["description"] else "")
                it = QListWidgetItem(f"📄 {txt}   ({a['added'][:10]})")
                it.setData(Qt.UserRole, ("db", a["id"], str(self.db.attachment_path(a))))
                self.att_list.addItem(it)
        for i, (path, desc) in enumerate(self.pending_files):
            it = QListWidgetItem(f"➕ {Path(path).name}" + (f" – {desc}" if desc else "") + "   (nowy)")
            it.setData(Qt.UserRole, ("new", i, path))
            self.att_list.addItem(it)

    def _add_att(self):
        files, _ = QFileDialog.getOpenFileNames(self, "Wybierz skan dokumentu", "", SCAN_FILTER)
        for f in files:
            desc, ok = QInputDialog.getText(self, "Opis skanu", f"Opis dla {Path(f).name} (opcjonalnie):",
                                            text="")
            self.pending_files.append((f, desc.strip() if ok else ""))
        self._refresh_atts()

    def _selected_att(self):
        it = self.att_list.currentItem()
        return it.data(Qt.UserRole) if it else None

    def _open_att(self, *_):
        sel = self._selected_att()
        if sel:
            open_file(Path(sel[2]))

    def _save_att_as(self):
        sel = self._selected_att()
        if not sel:
            return
        src = Path(sel[2])
        name = src.name
        if sel[0] == "db":
            name = next((a["original_name"] for a in self.db.attachments(self.rec_id) if a["id"] == sel[1]), name)
        target, _ = QFileDialog.getSaveFileName(self, "Zapisz skan", name)
        if target:
            import shutil
            shutil.copy2(src, target)

    def _del_att(self):
        sel = self._selected_att()
        if not sel:
            return
        if QMessageBox.question(self, "Usuń skan", "Usunąć zaznaczony skan?") != QMessageBox.Yes:
            return
        if sel[0] == "db":
            self.pending_deletes.append(sel[1])
        else:
            self.pending_files.pop(sel[1])
        self._refresh_atts()

    # ---- zapis
    def _save(self):
        if self.owner.currentData() is None:
            QMessageBox.warning(self, "Brak danych",
                                "Wybierz pojazd." if self.kind == KIND_INSPECTION else "Wybierz pracownika.")
            return
        if not self.type.currentText().strip():
            QMessageBox.warning(self, "Brak danych", "Podaj rodzaj.")
            return
        data = {
            "kind": self.kind,
            "employee_id": None if self.kind == KIND_INSPECTION else self.owner.currentData(),
            "vehicle_id": self.owner.currentData() if self.kind == KIND_INSPECTION else None,
            "type": self.type.currentText().strip(),
            "category": self.category.text().strip(),
            "number": self.number.text().strip(),
            "issuer": self.issuer.text().strip(),
            "issue_date": self.issue.value(),
            "expiry_date": self._current_expiry(),
            "remind_enabled": int(self.remind_on.isChecked()),
            "remind_days": self.remind_days.value(),
            "remind_date": qdate_to_iso(self.remind_date.date()) if self.remind_mode_date.isChecked() else None,
            "notes": self.notes.toPlainText().strip(),
        }
        if self.rec_id is None:
            data["archived"] = 0
        else:
            # zmiana terminów kasuje odłożenie przypomnienia
            old = self.db.record(self.rec_id)
            if old["expiry_date"] != data["expiry_date"] or old["remind_date"] != data["remind_date"] \
                    or old["remind_days"] != data["remind_days"]:
                data["snooze_until"] = None
        rec_id = self.db.save_record(data, self.rec_id)
        for att_id in self.pending_deletes:
            self.db.delete_attachment(att_id)
        for path, desc in self.pending_files:
            try:
                self.db.add_attachment(rec_id, path, desc)
            except OSError as e:
                QMessageBox.warning(self, "Błąd", f"Nie udało się skopiować pliku {path}:\n{e}")
        if self.renew_from and self.archive_old.isChecked():
            self.db.save_record({"archived": 1}, self.renew_from)
        self.rec_id = rec_id
        self.accept()


# ----------------------------------------------------------------------------------------------
class ExportDialog(QDialog):
    """Wybór zawartości eksportu PDF."""

    def __init__(self, parent, kind: str | None, n_selected: int, n_visible: int, default_title: str):
        super().__init__(parent)
        self.setWindowTitle("Eksport do PDF")
        self.setMinimumWidth(480)
        v = QVBoxLayout(self)

        grp = QGroupBox("Zakres wpisów")
        g = QVBoxLayout(grp)
        self.only_selected = QRadioButton(f"Tylko zaznaczone wiersze ({n_selected})")
        self.all_visible = QRadioButton(f"Wszystkie widoczne w tabeli (po filtrach) ({n_visible})")
        (self.only_selected if n_selected > 0 else self.all_visible).setChecked(True)
        self.only_selected.setEnabled(n_selected > 0)
        g.addWidget(self.only_selected)
        g.addWidget(self.all_visible)
        v.addWidget(grp)

        grp = QGroupBox("Pola do ujęcia w dokumencie")
        g = QVBoxLayout(grp)
        defaults = set(DEFAULT_FIELDS.get(kind or "", [f[0] for f in FIELDS]))
        self.field_checks: dict[str, QCheckBox] = {}
        cols = QHBoxLayout()
        col1, col2 = QVBoxLayout(), QVBoxLayout()
        for i, (key, label, _) in enumerate(FIELDS):
            if kind == KIND_INSPECTION and key in ("employee", "position", "department"):
                continue
            if kind in (KIND_MEDICAL, KIND_PERMIT) and key == "vehicle":
                continue
            cb = QCheckBox(label)
            cb.setChecked(key in defaults)
            self.field_checks[key] = cb
            (col1 if len(self.field_checks) % 2 else col2).addWidget(cb)
        col1.addStretch(1)
        col2.addStretch(1)
        cols.addLayout(col1)
        cols.addLayout(col2)
        g.addLayout(cols)
        h = QHBoxLayout()
        b1, b2 = QPushButton("Zaznacz wszystkie"), QPushButton("Odznacz wszystkie")
        b1.clicked.connect(lambda: [c.setChecked(True) for c in self.field_checks.values()])
        b2.clicked.connect(lambda: [c.setChecked(False) for c in self.field_checks.values()])
        h.addWidget(b1)
        h.addWidget(b2)
        h.addStretch(1)
        g.addLayout(h)
        v.addWidget(grp)

        grp = QGroupBox("Układ i opcje")
        f = QFormLayout(grp)
        self.title = QLineEdit(default_title)
        f.addRow("Tytuł dokumentu", self.title)
        self.layout_table = QRadioButton("Tabela zbiorcza")
        self.layout_cards = QRadioButton("Karta dla każdego wpisu (osobna strona)")
        (self.layout_cards if n_selected == 1 else self.layout_table).setChecked(True)
        f.addRow(self.layout_table)
        f.addRow(self.layout_cards)
        self.include_scans = QCheckBox("Dołącz skany dokumentów (obrazy i pliki PDF)")
        self.color_status = QCheckBox("Koloruj według statusu")
        self.color_status.setChecked(True)
        self.landscape = QCheckBox("Orientacja pozioma")
        f.addRow(self.include_scans)
        f.addRow(self.color_status)
        f.addRow(self.landscape)
        v.addWidget(grp)

        bb = pl_buttons(QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel))
        bb.button(QDialogButtonBox.Ok).setText("Eksportuj…")
        bb.accepted.connect(self._accept)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)

    def _accept(self):
        if not self.fields():
            QMessageBox.warning(self, "Eksport", "Zaznacz co najmniej jedno pole.")
            return
        self.accept()

    def fields(self) -> list[str]:
        return [k for k, cb in self.field_checks.items() if cb.isChecked()]


# ----------------------------------------------------------------------------------------------
class SettingsDialog(QDialog):
    def __init__(self, parent, db: Database, autostart_supported: bool, autostart_on: bool):
        super().__init__(parent)
        self.db = db
        self.setWindowTitle("Ustawienia")
        f = QFormLayout(self)
        self.company = QLineEdit(db.get_setting("company"))
        f.addRow("Nazwa firmy (nagłówek PDF)", self.company)
        self.days = {}
        for kind in (KIND_INSPECTION, KIND_MEDICAL, KIND_PERMIT):
            sp = QSpinBox()
            sp.setRange(0, 3650)
            sp.setSuffix(" dni")
            sp.setValue(db.default_remind_days(kind))
            self.days[kind] = sp
            f.addRow(f"Domyślne wyprzedzenie – {KIND_LABELS[kind].lower()}", sp)
        self.check_hours = QSpinBox()
        self.check_hours.setRange(1, 24)
        self.check_hours.setSuffix(" h")
        self.check_hours.setValue(int(db.get_setting("check_hours", "4")))
        f.addRow("Sprawdzaj przypomnienia co", self.check_hours)
        self.tray = QCheckBox("Zamknięcie okna minimalizuje do zasobnika (program dalej przypomina)")
        self.tray.setChecked(db.get_setting("close_to_tray", "1") == "1")
        f.addRow(self.tray)
        self.startup_popup = QCheckBox("Pokazuj listę przypomnień przy uruchomieniu")
        self.startup_popup.setChecked(db.get_setting("startup_popup", "1") == "1")
        f.addRow(self.startup_popup)
        self.autostart = QCheckBox("Uruchamiaj automatycznie z systemem Windows (w zasobniku)")
        self.autostart.setChecked(autostart_on)
        self.autostart.setEnabled(autostart_supported)
        f.addRow(self.autostart)
        f.addRow(QLabel(f"Folder danych: {db.data_dir}"))
        bb = pl_buttons(QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel))
        bb.accepted.connect(self._save)
        bb.rejected.connect(self.reject)
        f.addRow(bb)

    def _save(self):
        self.db.set_setting("company", self.company.text().strip())
        for kind, sp in self.days.items():
            self.db.set_setting(f"remind_days_{kind}", sp.value())
        self.db.set_setting("check_hours", self.check_hours.value())
        self.db.set_setting("close_to_tray", "1" if self.tray.isChecked() else "0")
        self.db.set_setting("startup_popup", "1" if self.startup_popup.isChecked() else "0")
        self.accept()


# ----------------------------------------------------------------------------------------------
class SnoozeDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Odłóż przypomnienie")
        v = QVBoxLayout(self)
        v.addWidget(QLabel("Przypomnij ponownie:"))
        self.combo = QComboBox()
        for label, days in (("jutro", 1), ("za 3 dni", 3), ("za tydzień", 7), ("za 2 tygodnie", 14),
                            ("za miesiąc", 30)):
            self.combo.addItem(label, days)
        self.combo.addItem("w wybranym dniu…", -1)
        self.combo.setCurrentIndex(2)
        v.addWidget(self.combo)
        self.date = DateEdit()
        self.date.setDate(QDate.currentDate().addDays(7))
        self.date.setVisible(False)
        v.addWidget(self.date)
        self.combo.currentIndexChanged.connect(lambda *_: self.date.setVisible(self.combo.currentData() == -1))
        bb = pl_buttons(QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel))
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)

    def until(self) -> date:
        days = self.combo.currentData()
        if days == -1:
            d = self.date.date()
            return date(d.year(), d.month(), d.day())
        return date.today() + timedelta(days=days)
