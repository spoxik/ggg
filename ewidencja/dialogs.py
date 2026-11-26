"""Okna dialogowe."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

from PySide6.QtCore import QDate, Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QCheckBox, QComboBox, QCompleter, QDialog, QDialogButtonBox, QDoubleSpinBox,
                               QFileDialog, QFormLayout, QGroupBox, QHBoxLayout, QInputDialog, QLabel,
                               QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit,
                               QPushButton, QRadioButton, QSpinBox, QVBoxLayout)

from .config import LocalConfig
from .db import (ConflictError, Database, DeletedError, account_valid, add_months, fmt_date, format_account,
                 parse_date, reminder_start)
from .kinds import DATE_FIELDS, KIND_CONTRACT, KIND_PAYMENT, KINDS
from .pdf_export import default_fields, field_label, fields_for_kind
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
        if btn:
            btn.setText(text)
    return bb


def split_owner(value) -> tuple | None:
    """'e:5' -> ('e', 5); None -> None."""
    if not value:
        return None
    k, _, i = str(value).partition(":")
    return (k, int(i))


def to_qdate(d: date) -> QDate:
    return QDate(d.year, d.month, d.day)


def save_with_conflict_check(parent, save_fn, version):
    """Zapis z kontrolą zmian dokonanych na innym komputerze. Zwraca id albo None."""
    try:
        return save_fn(version)
    except ConflictError:
        ans = QMessageBox.question(
            parent, "Konflikt zapisu",
            "Ten wpis został w międzyczasie zmieniony na innym komputerze.\n\n"
            "Tak – nadpisz zmiany z innego komputera Twoimi danymi\n"
            "Nie – anuluj (zamknij okno i odśwież listę, aby zobaczyć aktualne dane)")
        if ans == QMessageBox.Yes:
            return save_fn(None)
        return None
    except DeletedError:
        QMessageBox.warning(parent, "Wpis usunięty", "Ten wpis został w międzyczasie usunięty na innym komputerze.")
        return None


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
        self.version = None
        if row:
            self.version = row["version"]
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
        self.version = None
        if row:
            self.version = row["version"]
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
    """Dodawanie / edycja / odnawianie (powielanie) wpisu dowolnego rodzaju."""

    def __init__(self, parent, db: Database, kind: str, rec_id: int | None = None, renew_from: int | None = None,
                 owner: tuple | None = None):
        super().__init__(parent)
        self.db, self.kind, self.rec_id, self.renew_from = db, kind, rec_id, renew_from
        self.kd = kd = KINDS[kind]
        self.version = None
        self.pending_files: list[tuple[str, str]] = []
        self.pending_deletes: list[int] = []
        self.inputs: dict = {}
        title = kd.label + (" – " + kd.renew_label.split(" ", 1)[1].lower() if renew_from
                            else " – edycja" if rec_id else " – nowy wpis")
        self.setWindowTitle(title)
        self.setMinimumWidth(720)

        main = QVBoxLayout(self)
        form = QFormLayout()
        main.addLayout(form)

        # --- podmiot (pracownik / pojazd / dowolny) ---
        self.owner = QComboBox()
        owner_row = QHBoxLayout()
        owner_row.addWidget(self.owner, 1)
        if kd.owner in ("employee", "any"):
            b = QPushButton("Nowy pracownik…")
            b.clicked.connect(self._new_employee)
            owner_row.addWidget(b)
        if kd.owner in ("vehicle", "any"):
            b = QPushButton("Nowy pojazd…")
            b.clicked.connect(self._new_vehicle)
            owner_row.addWidget(b)
        owner_label = {"employee": "Pracownik", "vehicle": "Pojazd / urządzenie", "any": "Dotyczy"}[kd.owner]
        form.addRow(owner_label + (" *" if kd.owner_required else ""), owner_row)
        self._fill_owners(owner)
        self.owner.currentIndexChanged.connect(self._owner_changed)

        # --- pola rodzaju ---
        for key, label in kd.fields:
            if key in DATE_FIELDS:
                if key == "expiry_date":
                    form.addRow(label, self._build_expiry())
                else:
                    w = OptionalDate("podaj", checked=(key != "paid_date"))
                    self.inputs[key] = w
                    form.addRow(label, w)
                    if key == "paid_date":
                        w.check.setText("zapłacono")
                continue
            if key == "amount":
                w = QDoubleSpinBox()
                w.setRange(0, 100_000_000)
                w.setDecimals(2)
                w.setGroupSeparatorShown(True)
                w.setSuffix(" zł")
                w.setMinimumWidth(160)
                self.inputs[key] = w
                row = QHBoxLayout()
                row.addWidget(w)
                row.addStretch(1)
                form.addRow(label, row)
                continue
            presets = list(kd.presets.get(key, []))
            if key in ("type", "category", "extra", "issuer", "recipient"):
                for v in db.distinct_values(key, kind):
                    if v not in presets:
                        presets.append(v)
            if key in ("type", "extra") or (key == "category" and kd.presets.get("category")):
                w = QComboBox()
                w.setEditable(True)
                w.addItems(presets)
                w.setCurrentText("")
                w.setInsertPolicy(QComboBox.NoInsert)
                if key in kd.placeholders:
                    w.lineEdit().setPlaceholderText(kd.placeholders[key])
            else:
                w = QLineEdit()
                if presets:
                    comp = QCompleter(presets, w)
                    comp.setCaseSensitivity(Qt.CaseInsensitive)
                    comp.setFilterMode(Qt.MatchContains)
                    w.setCompleter(comp)
                if key in kd.placeholders:
                    w.setPlaceholderText(kd.placeholders[key])
            self.inputs[key] = w
            if key == "account":
                self.account_info = QLabel()
                row = QHBoxLayout()
                row.addWidget(w, 1)
                row.addWidget(self.account_info)
                w.textChanged.connect(self._check_account)
                w.editingFinished.connect(lambda w=w: w.setText(format_account(w.text())))
                form.addRow(label, row)
            else:
                form.addRow(label, w)
            if key == "recipient":
                w.editingFinished.connect(self._recipient_done)

        # --- przypomnienie ---
        grp = QGroupBox("Przypomnienie (ustawiane ręcznie)")
        g = QFormLayout(grp)
        self.remind_on = QCheckBox("Przypominaj o płatności" if kind == KIND_PAYMENT else
                                   "Przypominaj o końcu umowy" if kind == KIND_CONTRACT else
                                   "Przypominaj o odnowieniu")
        self.remind_on.setChecked(True)
        g.addRow(self.remind_on)
        self.remind_mode_days = QRadioButton("ile dni przed terminem:")
        self.remind_mode_date = QRadioButton("od konkretnej daty:")
        self.remind_mode_days.setChecked(True)
        self.remind_days = QSpinBox()
        self.remind_days.setRange(0, 3650)
        self.remind_days.setSuffix(" dni")
        self.remind_days.setValue(db.default_remind_days(kind))
        quick = QHBoxLayout()
        quick.addWidget(self.remind_days)
        for d in ((1, 3, 7, 14, 30) if kind == KIND_PAYMENT else (7, 14, 30, 60, 90, 180)):
            b = QPushButton(str(d))
            b.setFixedWidth(40)
            b.clicked.connect(lambda _=False, v=d: (self.remind_days.setValue(v),
                                                     self.remind_mode_days.setChecked(True)))
            quick.addWidget(b)
        quick.addStretch(1)
        g.addRow(self.remind_mode_days, quick)
        self.remind_date = DateEdit()
        g.addRow(self.remind_mode_date, self.remind_date)
        self.remind_info = QLabel()
        self.remind_info.setStyleSheet("color:#555")
        g.addRow(self.remind_info)
        main.addWidget(grp)
        for w in (self.remind_on, self.remind_mode_days, self.remind_mode_date, self.no_expiry):
            w.toggled.connect(self._update_reminder_ui)
        self.remind_days.valueChanged.connect(self._update_reminder_ui)
        self.remind_date.dateChanged.connect(self._update_reminder_ui)
        self.expiry.dateChanged.connect(self._update_reminder_ui)

        self.notes = QPlainTextEdit()
        self.notes.setFixedHeight(55)
        main.addWidget(QLabel("Uwagi"))
        main.addWidget(self.notes)

        # --- skany ---
        grp2 = QGroupBox("Skany dokumentów" + (" (faktura, potwierdzenie przelewu…)" if kind == KIND_PAYMENT else ""))
        v = QVBoxLayout(grp2)
        self.att_list = QListWidget()
        self.att_list.setFixedHeight(90)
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
        self.archive_old.setChecked(kd.renew_archives)
        if renew_from:
            main.addWidget(self.archive_old)

        bottom = QHBoxLayout()
        self.modified_info = QLabel()
        self.modified_info.setStyleSheet("color:#777; font-size:11px")
        bottom.addWidget(self.modified_info, 1)
        bb = pl_buttons(QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel))
        bb.accepted.connect(self._save)
        bb.rejected.connect(self.reject)
        bottom.addWidget(bb)
        main.addLayout(bottom)

        if rec_id:
            r = db.record(rec_id)
            self.version = r["version"]
            self._load(r)
            if r["modified"]:
                self.modified_info.setText(f"Ostatnia zmiana: {r['modified']} ({r['modified_by']})")
        elif renew_from:
            self._load_renewal(db.record(renew_from))
        self._refresh_atts()
        self._update_reminder_ui()

    # ---- budowa pola terminu
    def _build_expiry(self):
        box = QVBoxLayout()
        row = QHBoxLayout()
        row2 = QHBoxLayout()
        box.addLayout(row)
        box.addLayout(row2)
        self.expiry = DateEdit()
        self.expiry.setDate(QDate.currentDate().addYears(1) if self.kind != KIND_PAYMENT
                            else QDate.currentDate().addDays(14))
        self.no_expiry = QCheckBox(self.kd.no_expiry_text)
        row.addWidget(self.expiry)
        row.addWidget(self.no_expiry)
        for label, spec in self.kd.quick:
            b = QPushButton(label)
            b.setToolTip("Licz od daty rozpoczęcia / wydania (lub od dziś)")
            b.clicked.connect(lambda _=False, s=spec: self._expiry_plus(s))
            row2.addWidget(b)
        row.addStretch(1)
        row2.addStretch(1)
        self.no_expiry.toggled.connect(lambda on: self.expiry.setEnabled(not on))
        return box

    # ---- podmioty
    def _fill_owners(self, select=None):
        cur = select if select is not None else self.owner.currentData()
        self.owner.blockSignals(True)
        self.owner.clear()
        if not self.kd.owner_required:
            self.owner.addItem("— nie dotyczy —", None)
        if self.kd.owner in ("employee", "any"):
            for e in self.db.employees():
                label = f"{e['last_name']} {e['first_name']}".strip()
                if e["position"]:
                    label += f" ({e['position']})"
                if not e["active"]:
                    label += " – nieaktywny"
                if self.kd.owner == "any":
                    label = "👷 " + label
                self.owner.addItem(label, f"e:{e['id']}")
        if self.kd.owner in ("vehicle", "any"):
            for veh in self.db.vehicles():
                label = veh["registration"] + (f" – {veh['make_model']}" if veh["make_model"] else "")
                if not veh["active"]:
                    label += " (nieaktywny)"
                if self.kd.owner == "any":
                    label = "🚚 " + label
                self.owner.addItem(label, f"v:{veh['id']}")
        if cur is not None:
            idx = self.owner.findData(cur)
            if idx >= 0:
                self.owner.setCurrentIndex(idx)
        self.owner.blockSignals(False)

    def _owner_changed(self, *_):
        # umowa: podpowiedz stanowisko z kartoteki
        data = split_owner(self.owner.currentData())
        if self.kind == KIND_CONTRACT and data and data[0] == "e" and "category" in self.inputs:
            w = self.inputs["category"]
            if not self._text(w):
                emp = self.db.employee(data[1])
                if emp:
                    self._set_text(w, emp["position"])

    def _new_employee(self):
        dlg = EmployeeDialog(self)
        if dlg.exec():
            self._fill_owners(f"e:{self.db.save_employee(dlg.data())}")
            self._owner_changed()

    def _new_vehicle(self):
        dlg = VehicleDialog(self)
        if dlg.exec():
            self._fill_owners(f"v:{self.db.save_vehicle(dlg.data())}")

    # ---- pomocnicze pól
    @staticmethod
    def _text(w) -> str:
        return (w.currentText() if isinstance(w, QComboBox) else w.text()).strip()

    @staticmethod
    def _set_text(w, value):
        value = value or ""
        if isinstance(w, QComboBox):
            w.setCurrentText(value)
        else:
            w.setText(value)

    def _check_account(self, text):
        if not text.strip():
            self.account_info.setText("")
        elif account_valid(text):
            self.account_info.setText("<span style='color:#198754'>✔ poprawny</span>")
        else:
            self.account_info.setText("<span style='color:#b02a37'>✖ błędny numer</span>")

    def _recipient_done(self):
        acc = self.inputs.get("account")
        rec = self._text(self.inputs["recipient"])
        if acc is not None and rec and not acc.text().strip():
            last = self.db.last_account_for(rec)
            if last:
                acc.setText(format_account(last))

    # ---- daty
    def _expiry_plus(self, spec):
        base = None
        for key in ("start_date", "issue_date"):
            if key in self.inputs:
                base = base or parse_date(self.inputs[key].value())
        base = base or date.today()
        unit, n = spec
        d = add_months(base, n) if unit == "m" else base + timedelta(days=n)
        if self.kd.quick_minus_day and unit == "m":
            d -= timedelta(days=1)
        self.no_expiry.setChecked(False)
        self.expiry.setDate(to_qdate(d))

    def _current_expiry(self) -> str | None:
        return None if self.no_expiry.isChecked() else qdate_to_iso(self.expiry.date())

    def _update_reminder_ui(self, *_):
        on = self.remind_on.isChecked()
        self.remind_mode_days.setEnabled(on)
        self.remind_mode_date.setEnabled(on)
        self.remind_days.setEnabled(on and self.remind_mode_days.isChecked())
        self.remind_date.setEnabled(on and self.remind_mode_date.isChecked())
        if not on:
            self.remind_info.setText("Przypomnienie wyłączone.")
            return
        fake = {"remind_date": qdate_to_iso(self.remind_date.date()) if self.remind_mode_date.isChecked() else None,
                "expiry_date": self._current_expiry(), "remind_days": self.remind_days.value()}
        start = reminder_start(fake)
        if start is None:
            self.remind_info.setText("Brak terminu – ustaw konkretną datę przypomnienia.")
        else:
            self.remind_info.setText(f"Przypomnienie będzie pokazywane od: <b>{fmt_date(start)}</b>")

    # ---- wczytanie
    def _load(self, r):
        if r["employee_id"]:
            sel = f"e:{r['employee_id']}"
        elif r["vehicle_id"]:
            sel = f"v:{r['vehicle_id']}"
        else:
            sel = None
        idx = self.owner.findData(sel)
        if idx >= 0:
            self.owner.setCurrentIndex(idx)
        for key, w in self.inputs.items():
            if key in DATE_FIELDS:
                w.set_value(r[key])
            elif key == "amount":
                w.setValue(float(r["amount"] or 0))
            elif key == "account":
                w.setText(format_account(r["account"]))
            else:
                self._set_text(w, r[key])
        exp = parse_date(r["expiry_date"])
        self.no_expiry.setChecked(exp is None)
        if exp:
            self.expiry.setDate(to_qdate(exp))
        self.remind_on.setChecked(bool(r["remind_enabled"]))
        self.remind_days.setValue(int(r["remind_days"] or 0))
        rd = parse_date(r["remind_date"])
        if rd:
            self.remind_mode_date.setChecked(True)
            self.remind_date.setDate(to_qdate(rd))
        self.notes.setPlainText(r["notes"])

    def _load_renewal(self, r):
        self._load(r)
        self.remind_mode_days.setChecked(True)
        old_exp = parse_date(r["expiry_date"])
        if self.kind == KIND_PAYMENT:
            # kolejna płatność: te same dane, termin +1 miesiąc, niezapłacone
            self.inputs["number"].clear()
            self.inputs["paid_date"].set_value(None)
            self.inputs["issue_date"].set_value(None)
            if old_exp:
                self.expiry.setDate(to_qdate(add_months(old_exp, 1)))
            return
        if "number" in self.inputs:
            self.inputs["number"].clear()
        if self.kind == KIND_CONTRACT:
            start = (old_exp + timedelta(days=1)) if old_exp else date.today()
            self.inputs["start_date"].set_value(start.isoformat())
            self.inputs["issue_date"].set_value(date.today().isoformat())
            self.no_expiry.setChecked(False)
            self.expiry.setDate(to_qdate(add_months(start, 12) - timedelta(days=1)))
            return
        self.inputs["issue_date"].set_value(date.today().isoformat())
        old_issue = parse_date(r["issue_date"])
        if old_issue and old_exp and old_exp > old_issue:
            new_exp = date.today() + (old_exp - old_issue)
            self.expiry.setDate(to_qdate(new_exp))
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
                it.setData(Qt.UserRole, ("db", a["id"], str(self.db.attachment_path(a)), a["original_name"]))
                self.att_list.addItem(it)
        for i, (path, desc) in enumerate(self.pending_files):
            it = QListWidgetItem(f"➕ {Path(path).name}" + (f" – {desc}" if desc else "") + "   (nowy)")
            it.setData(Qt.UserRole, ("new", i, path, Path(path).name))
            self.att_list.addItem(it)

    def _add_att(self):
        files, _ = QFileDialog.getOpenFileNames(self, "Wybierz skan dokumentu", "", SCAN_FILTER)
        for f in files:
            desc, ok = QInputDialog.getText(self, "Opis skanu", f"Opis dla {Path(f).name} (opcjonalnie):")
            self.pending_files.append((f, desc.strip() if ok else ""))
        self._refresh_atts()

    def _selected_att(self):
        it = self.att_list.currentItem()
        return it.data(Qt.UserRole) if it else None

    def _open_att(self, *_):
        sel = self._selected_att()
        if sel:
            p = Path(sel[2])
            if p.exists():
                open_file(p)
            else:
                QMessageBox.warning(self, "Brak pliku", f"Nie znaleziono pliku skanu:\n{p}")

    def _save_att_as(self):
        sel = self._selected_att()
        if sel:
            target, _ = QFileDialog.getSaveFileName(self, "Zapisz skan", sel[3])
            if target:
                shutil.copy2(sel[2], target)

    def _del_att(self):
        sel = self._selected_att()
        if not sel or QMessageBox.question(self, "Usuń skan", "Usunąć zaznaczony skan?") != QMessageBox.Yes:
            return
        if sel[0] == "db":
            self.pending_deletes.append(sel[1])
        else:
            self.pending_files.pop(sel[1])
        self._refresh_atts()

    # ---- zapis
    def _save(self):
        owner = split_owner(self.owner.currentData())
        if self.kd.owner_required and owner is None:
            QMessageBox.warning(self, "Brak danych", "Wybierz pracownika / pojazd.")
            return
        for key in self.kd.required:
            if not self._text(self.inputs[key]):
                QMessageBox.warning(self, "Brak danych", f"Uzupełnij pole: {self.kd.label_for(key).rstrip(' *')}.")
                return
        if "account" in self.inputs:
            acc = self.inputs["account"].text().strip()
            if acc and not account_valid(acc) and QMessageBox.question(
                    self, "Numer konta", "Numer konta wygląda na błędny (suma kontrolna się nie zgadza).\n"
                    "Zapisać mimo to?") != QMessageBox.Yes:
                return
        data = {
            "kind": self.kind,
            "employee_id": owner[1] if owner and owner[0] == "e" else None,
            "vehicle_id": owner[1] if owner and owner[0] == "v" else None,
            "expiry_date": self._current_expiry(),
            "remind_enabled": int(self.remind_on.isChecked()),
            "remind_days": self.remind_days.value(),
            "remind_date": qdate_to_iso(self.remind_date.date()) if self.remind_mode_date.isChecked() else None,
            "notes": self.notes.toPlainText().strip(),
        }
        for key, w in self.inputs.items():
            if key in DATE_FIELDS:
                data[key] = w.value()
            elif key == "amount":
                data[key] = round(w.value(), 2)
            elif key == "account":
                data[key] = format_account(w.text())
            else:
                data[key] = self._text(w)
        if self.rec_id is None:
            data["archived"] = 0
        else:
            old = self.db.record(self.rec_id)
            if old and (old["expiry_date"] != data["expiry_date"] or old["remind_date"] != data["remind_date"]
                        or old["remind_days"] != data["remind_days"]):
                data["snooze_until"] = None
        rec_id = save_with_conflict_check(self, lambda v: self.db.save_record(data, self.rec_id, v), self.version)
        if rec_id is None:
            return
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
        self.setMinimumWidth(500)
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
        defaults = set(default_fields(kind))
        self.field_checks: dict[str, QCheckBox] = {}
        cols = QHBoxLayout()
        col1, col2 = QVBoxLayout(), QVBoxLayout()
        for key in fields_for_kind(kind):
            cb = QCheckBox(field_label(key, kind))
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
    def __init__(self, parent, db: Database, cfg: LocalConfig, autostart_supported: bool, autostart_on: bool):
        super().__init__(parent)
        self.db, self.cfg = db, cfg
        self.change_location_requested = False
        self.setWindowTitle("Ustawienia")
        v = QVBoxLayout(self)

        grp = QGroupBox("Baza danych")
        f = QFormLayout(grp)
        loc = QLabel(f"<b>{db.data_dir}</b>" + (" (folder sieciowy)" if db.is_network else ""))
        loc.setTextInteractionFlags(Qt.TextSelectableByMouse)
        loc.setWordWrap(True)
        f.addRow("Lokalizacja:", loc)
        b = QPushButton("Zmień lokalizację / połącz z bazą w sieci…")
        b.clicked.connect(self._change_location)
        f.addRow(b)
        v.addWidget(grp)

        grp = QGroupBox("Ustawienia wspólne (dla wszystkich komputerów korzystających z bazy)")
        f = QFormLayout(grp)
        self.company = QLineEdit(db.get_setting("company"))
        f.addRow("Nazwa firmy (nagłówek PDF)", self.company)
        self.days = {}
        for kind, kd in KINDS.items():
            sp = QSpinBox()
            sp.setRange(0, 3650)
            sp.setSuffix(" dni")
            sp.setValue(db.default_remind_days(kind))
            self.days[kind] = sp
            f.addRow(f"Domyślne wyprzedzenie przypomnienia – {kd.label.lower()}", sp)
        v.addWidget(grp)

        grp = QGroupBox("Ustawienia tego komputera")
        f = QFormLayout(grp)
        self.check_hours = QSpinBox()
        self.check_hours.setRange(1, 24)
        self.check_hours.setSuffix(" h")
        self.check_hours.setValue(int(cfg.get("check_hours", 4)))
        f.addRow("Sprawdzaj przypomnienia co", self.check_hours)
        self.tray = QCheckBox("Zamknięcie okna minimalizuje do zasobnika (program dalej przypomina)")
        self.tray.setChecked(bool(cfg.get("close_to_tray", True)))
        f.addRow(self.tray)
        self.startup_popup = QCheckBox("Pokazuj listę przypomnień przy uruchomieniu")
        self.startup_popup.setChecked(bool(cfg.get("startup_popup", True)))
        f.addRow(self.startup_popup)
        self.autostart = QCheckBox("Uruchamiaj automatycznie z systemem Windows (w zasobniku)")
        self.autostart.setChecked(autostart_on)
        self.autostart.setEnabled(autostart_supported)
        f.addRow(self.autostart)
        v.addWidget(grp)

        bb = pl_buttons(QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel))
        bb.accepted.connect(self._save)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)

    def _change_location(self):
        self.change_location_requested = True
        self._save()

    def _save(self):
        self.db.set_setting("company", self.company.text().strip())
        for kind, sp in self.days.items():
            self.db.set_setting(f"remind_days_{kind}", sp.value())
        self.cfg.set("check_hours", self.check_hours.value())
        self.cfg.set("close_to_tray", self.tray.isChecked())
        self.cfg.set("startup_popup", self.startup_popup.isChecked())
        self.accept()


# ----------------------------------------------------------------------------------------------
class DatePickDialog(QDialog):
    """Wybór daty z gotowymi opcjami (odkładanie przypomnienia, data zapłaty)."""

    def __init__(self, parent, title: str, prompt: str, options: list[tuple[str, int]], default_index: int = 0):
        super().__init__(parent)
        self.setWindowTitle(title)
        v = QVBoxLayout(self)
        v.addWidget(QLabel(prompt))
        self.combo = QComboBox()
        for label, days in options:
            self.combo.addItem(label, days)
        self.combo.addItem("w wybranym dniu…", None)
        self.combo.setCurrentIndex(default_index)
        v.addWidget(self.combo)
        self.date = DateEdit()
        self.date.setVisible(False)
        v.addWidget(self.date)
        self.combo.currentIndexChanged.connect(lambda *_: self.date.setVisible(self.combo.currentData() is None))
        bb = pl_buttons(QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel))
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)

    def value(self) -> date:
        days = self.combo.currentData()
        if days is None:
            d = self.date.date()
            return date(d.year(), d.month(), d.day())
        return date.today() + timedelta(days=days)


def snooze_dialog(parent) -> DatePickDialog:
    return DatePickDialog(parent, "Odłóż przypomnienie", "Przypomnij ponownie:",
                          [("jutro", 1), ("za 3 dni", 3), ("za tydzień", 7), ("za 2 tygodnie", 14),
                           ("za miesiąc", 30)], default_index=2)


def paid_dialog(parent) -> DatePickDialog:
    return DatePickDialog(parent, "Oznacz jako zapłacone", "Data przelewu:",
                          [("dziś", 0), ("wczoraj", -1)], default_index=0)
