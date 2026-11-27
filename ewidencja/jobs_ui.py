"""Interfejs: zlecenia, klienci, materiały, dziennik prac, import z telefonu."""
from __future__ import annotations

import shutil
from datetime import date
from pathlib import Path

from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QCheckBox, QComboBox, QCompleter, QDialog,
                               QDialogButtonBox, QDoubleSpinBox, QFileDialog, QFormLayout, QGroupBox, QHBoxLayout,
                               QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox,
                               QPlainTextEdit, QPushButton, QRadioButton, QSpinBox, QTableWidget, QTabWidget,
                               QVBoxLayout, QWidget)

from . import APP_NAME
from .db import fmt_amount, fmt_date
from .dialogs import SCAN_FILTER, OptionalDate, open_file, pl_buttons, save_with_conflict_check
from .exchange import export_for_phone, import_data, load_file, preview
from .jobs import JOB_STATUSES, UNITS, fmt_qty
from .jobs_pdf import aggregate_materials, export_job_pdf, work_by_day
from .widgets import DateEdit, qdate_to_iso


def _item(text, sort_key=None):
    from .main_window import _item as base
    return base(text, sort_key)


def _table(cols, multi=True) -> QTableWidget:
    t = QTableWidget()
    t.setColumnCount(len(cols))
    t.setHorizontalHeaderLabels(cols)
    t.setSelectionBehavior(QAbstractItemView.SelectRows)
    t.setSelectionMode(QAbstractItemView.ExtendedSelection if multi else QAbstractItemView.SingleSelection)
    t.setSortingEnabled(True)
    t.verticalHeader().setVisible(False)
    t.horizontalHeader().setStretchLastSection(True)
    return t


def _selected_ids(t: QTableWidget) -> list[int]:
    rows = sorted({i.row() for i in t.selectedIndexes()})
    return [t.item(r, 0).data(Qt.UserRole) for r in rows if not t.isRowHidden(r)]


def _to_qdate(iso):
    d = QDate.fromString(iso or "", "yyyy-MM-dd")
    return d if d.isValid() else QDate.currentDate()


# ----------------------------------------------------------------------------------------------
class ClientDialog(QDialog):
    def __init__(self, parent, row=None):
        super().__init__(parent)
        self.setWindowTitle("Klient")
        self.setMinimumWidth(440)
        f = QFormLayout(self)
        self.name = QLineEdit()
        self.address = QLineEdit()
        self.nip = QLineEdit()
        self.phone = QLineEdit()
        self.notes = QPlainTextEdit()
        self.notes.setFixedHeight(60)
        f.addRow("Nazwa klienta *", self.name)
        f.addRow("Adres", self.address)
        f.addRow("NIP", self.nip)
        f.addRow("Telefon / kontakt", self.phone)
        f.addRow("Uwagi", self.notes)
        self.version = row["version"] if row else None
        if row:
            for w, k in ((self.name, "name"), (self.address, "address"), (self.nip, "nip"), (self.phone, "phone")):
                w.setText(row[k])
            self.notes.setPlainText(row["notes"])
        bb = pl_buttons(QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel))
        bb.accepted.connect(lambda: self.accept() if self.name.text().strip() else
                            QMessageBox.warning(self, "Brak danych", "Podaj nazwę klienta."))
        bb.rejected.connect(self.reject)
        f.addRow(bb)

    def data(self):
        return {"name": self.name.text().strip(), "address": self.address.text().strip(),
                "nip": self.nip.text().strip(), "phone": self.phone.text().strip(),
                "notes": self.notes.toPlainText().strip()}


class ClientsDialog(QDialog):
    """Kartoteka klientów."""

    def __init__(self, parent, db):
        super().__init__(parent)
        self.db = db
        self.setWindowTitle("Klienci")
        self.resize(760, 460)
        v = QVBoxLayout(self)
        self.table = _table(["Nazwa", "Adres", "NIP", "Telefon", "Zleceń", "Uwagi"], multi=False)
        self.table.doubleClicked.connect(lambda *_: self.edit())
        v.addWidget(self.table)
        h = QHBoxLayout()
        for text, fn in (("➕ Dodaj", self.add), ("✏️ Edytuj", self.edit), ("🗑 Usuń", self.delete)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            h.addWidget(b)
        h.addStretch(1)
        b = QPushButton("Zamknij")
        b.clicked.connect(self.accept)
        h.addWidget(b)
        v.addLayout(h)
        self.reload()

    def reload(self):
        counts = {}
        for j in self.db.jobs():
            counts[j["client_id"]] = counts.get(j["client_id"], 0) + 1
        rows = self.db.clients()
        self.table.setSortingEnabled(False)
        self.table.setRowCount(len(rows))
        for i, c in enumerate(rows):
            for j, val in enumerate([c["name"], c["address"], c["nip"], c["phone"], str(counts.get(c["id"], 0)),
                                     c["notes"]]):
                it = _item(val)
                if j == 0:
                    it.setData(Qt.UserRole, c["id"])
                self.table.setItem(i, j, it)
        self.table.setSortingEnabled(True)
        self.table.resizeColumnsToContents()

    def add(self):
        dlg = ClientDialog(self)
        if dlg.exec():
            self.db.save_client(dlg.data())
            self.reload()

    def edit(self):
        ids = _selected_ids(self.table)
        if not ids:
            return
        row = self.db.client(ids[0])
        dlg = ClientDialog(self, row)
        if dlg.exec():
            save_with_conflict_check(self, lambda v: self.db.save_client(dlg.data(), ids[0], v), dlg.version)
            self.reload()

    def delete(self):
        ids = _selected_ids(self.table)
        if not ids:
            return
        n = sum(1 for j in self.db.jobs() if j["client_id"] == ids[0])
        msg = "Usunąć klienta?" + (f"\nKlient ma {n} zleceń – zostaną zachowane, ale bez przypisanego klienta."
                                   if n else "")
        if QMessageBox.question(self, "Usuń", msg) == QMessageBox.Yes:
            self.db.delete_client(ids[0])
            self.reload()


# ----------------------------------------------------------------------------------------------
class JobHeaderDialog(QDialog):
    """Dane zlecenia: klient, nazwa, numer, daty, status."""

    def __init__(self, parent, db, row=None):
        super().__init__(parent)
        self.db = db
        self.setWindowTitle("Zlecenie")
        self.setMinimumWidth(520)
        f = QFormLayout(self)
        crow = QHBoxLayout()
        self.client = QComboBox()
        self._fill_clients()
        crow.addWidget(self.client, 1)
        b = QPushButton("Nowy klient…")
        b.clicked.connect(self._new_client)
        crow.addWidget(b)
        f.addRow("Klient *", crow)
        self.name = QLineEdit()
        self.name.setPlaceholderText("np. Czerniejewo – instalacja elektryczna hali")
        f.addRow("Nazwa zlecenia / miejsce *", self.name)
        self.number = QLineEdit()
        f.addRow("Numer zlecenia", self.number)
        self.start = DateEdit()
        f.addRow("Data rozpoczęcia", self.start)
        self.end = OptionalDate("zakończone", checked=False)
        f.addRow("Data zakończenia", self.end)
        self.status = QComboBox()
        for k, lbl in JOB_STATUSES.items():
            self.status.addItem(lbl, k)
        f.addRow("Status", self.status)
        self.end.check.toggled.connect(lambda on: on and self.status.setCurrentIndex(self.status.findData("done")))
        self.notes = QPlainTextEdit()
        self.notes.setFixedHeight(70)
        f.addRow("Uwagi", self.notes)
        self.version = None
        if row:
            self.version = row["version"]
            idx = self.client.findData(row["client_id"])
            self.client.setCurrentIndex(max(idx, 0))
            self.name.setText(row["name"])
            self.number.setText(row["number"])
            self.start.setDate(_to_qdate(row["start_date"]))
            self.end.set_value(row["end_date"])
            self.status.setCurrentIndex(max(self.status.findData(row["status"]), 0))
            self.notes.setPlainText(row["notes"])
        bb = pl_buttons(QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel))
        bb.accepted.connect(self._accept)
        bb.rejected.connect(self.reject)
        f.addRow(bb)

    def _fill_clients(self, select=None):
        self.client.clear()
        for c in self.db.clients():
            self.client.addItem(c["name"], c["id"])
        if select is not None:
            self.client.setCurrentIndex(max(self.client.findData(select), 0))

    def _new_client(self):
        dlg = ClientDialog(self)
        if dlg.exec():
            self._fill_clients(self.db.save_client(dlg.data()))

    def _accept(self):
        if self.client.currentData() is None:
            QMessageBox.warning(self, "Brak danych", "Wybierz lub dodaj klienta.")
        elif not self.name.text().strip():
            QMessageBox.warning(self, "Brak danych", "Podaj nazwę zlecenia.")
        else:
            self.accept()

    def data(self):
        return {"client_id": self.client.currentData(), "name": self.name.text().strip(),
                "number": self.number.text().strip(), "start_date": qdate_to_iso(self.start.date()),
                "end_date": self.end.value(), "status": self.status.currentData(),
                "notes": self.notes.toPlainText().strip()}


# ----------------------------------------------------------------------------------------------
class MaterialDialog(QDialog):
    def __init__(self, parent, db, row=None):
        super().__init__(parent)
        self.db = db
        self.setWindowTitle("Pozycja materiałowa")
        self.setMinimumWidth(460)
        f = QFormLayout(self)
        self.date = DateEdit()
        f.addRow("Data", self.date)
        self.names = db.material_names()
        self.name = QLineEdit()
        comp = QCompleter(sorted(self.names), self.name)
        comp.setCaseSensitivity(Qt.CaseInsensitive)
        comp.setFilterMode(Qt.MatchContains)
        self.name.setCompleter(comp)
        self.name.editingFinished.connect(self._name_done)
        f.addRow("Nazwa materiału *", self.name)
        qrow = QHBoxLayout()
        self.qty = QDoubleSpinBox()
        self.qty.setRange(0, 1_000_000)
        self.qty.setDecimals(3)
        self.qty.setValue(1)
        self.unit = QComboBox()
        self.unit.setEditable(True)
        self.unit.addItems(UNITS)
        qrow.addWidget(self.qty)
        qrow.addWidget(self.unit)
        qrow.addStretch(1)
        f.addRow("Ilość / j.m.", qrow)
        prow = QHBoxLayout()
        self.has_price = QCheckBox("podaj")
        self.price = QDoubleSpinBox()
        self.price.setRange(0, 10_000_000)
        self.price.setDecimals(2)
        self.price.setSuffix(" zł")
        self.price.setEnabled(False)
        self.has_price.toggled.connect(self.price.setEnabled)
        prow.addWidget(self.has_price)
        prow.addWidget(self.price)
        prow.addStretch(1)
        f.addRow("Cena jedn. netto", prow)
        self.notes = QLineEdit()
        f.addRow("Uwagi", self.notes)
        if row:
            self.date.setDate(_to_qdate(row["date"]))
            self.name.setText(row["name"])
            self.qty.setValue(float(row["quantity"] or 0))
            self.unit.setCurrentText(row["unit"])
            if row["unit_price"] is not None:
                self.has_price.setChecked(True)
                self.price.setValue(float(row["unit_price"]))
            self.notes.setText(row["notes"])
        bb = pl_buttons(QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel))
        bb.accepted.connect(lambda: self.accept() if self.name.text().strip() else
                            QMessageBox.warning(self, "Brak danych", "Podaj nazwę materiału."))
        bb.rejected.connect(self.reject)
        f.addRow(bb)

    def _name_done(self):
        hit = self.names.get(self.name.text().strip())
        if hit:
            self.unit.setCurrentText(hit[0])
            if hit[1] is not None and not self.has_price.isChecked():
                self.has_price.setChecked(True)
                self.price.setValue(float(hit[1]))

    def data(self):
        return {"date": qdate_to_iso(self.date.date()), "name": self.name.text().strip(),
                "quantity": self.qty.value(), "unit": self.unit.currentText().strip() or "szt",
                "unit_price": self.price.value() if self.has_price.isChecked() else None,
                "notes": self.notes.text().strip()}


class WorkDialog(QDialog):
    """Wpis dziennika prac: data, pracownicy, liczba osób, godziny."""

    def __init__(self, parent, db, row=None):
        super().__init__(parent)
        self.db = db
        self.setWindowTitle("Dziennik prac – wpis")
        self.setMinimumWidth(640)
        f = QFormLayout(self)
        self.date = DateEdit()
        f.addRow("Data", self.date)
        wrow = QHBoxLayout()
        self.workers = QLineEdit()
        self.workers.setPlaceholderText("np. Jan Kowalski, Adam Nowak (lub puste)")
        b = QPushButton("Wybierz z listy…")
        b.clicked.connect(self._pick)
        wrow.addWidget(self.workers, 1)
        wrow.addWidget(b)
        f.addRow("Pracownicy", wrow)
        self.people = QSpinBox()
        self.people.setRange(1, 200)
        self.people.setSuffix(" os.")
        self.hours = QDoubleSpinBox()
        self.hours.setRange(0, 24)
        self.hours.setDecimals(1)
        self.hours.setSingleStep(0.5)
        self.hours.setValue(8)
        self.hours.setSuffix(" h")
        hrow = QHBoxLayout()
        hrow.addWidget(self.people)
        hrow.addWidget(QLabel("×"))
        hrow.addWidget(self.hours)
        hrow.addWidget(QLabel("na osobę  ="))
        self.total = QLabel()
        hrow.addWidget(self.total)
        hrow.addStretch(1)
        f.addRow("Liczba osób × godziny", hrow)
        self.people.valueChanged.connect(self._update_total)
        self.hours.valueChanged.connect(self._update_total)
        self.desc = QPlainTextEdit()
        self.desc.setFixedHeight(70)
        self.desc.setPlaceholderText("Zakres wykonanych prac")
        f.addRow("Opis prac", self.desc)
        if row:
            self.date.setDate(_to_qdate(row["date"]))
            self.workers.setText(row["workers"])
            self.people.setValue(int(row["people"] or 1))
            self.hours.setValue(float(row["hours"] or 0))
            self.desc.setPlainText(row["description"])
        self._update_total()
        bb = pl_buttons(QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel))
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        f.addRow(bb)

    def _update_total(self, *_):
        self.total.setText(f"<b>{fmt_qty(self.people.value() * self.hours.value())} rbh</b>")

    def _pick(self):
        dlg = QDialog(self)
        dlg.setWindowTitle("Wybierz pracowników")
        v = QVBoxLayout(dlg)
        lst = QListWidget()
        current = {s.strip() for s in self.workers.text().split(",")}
        for e in self.db.employees(include_inactive=False):
            name = f"{e['first_name']} {e['last_name']}".strip()
            it = QListWidgetItem(name)
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked if name in current else Qt.Unchecked)
            lst.addItem(it)
        v.addWidget(lst)
        bb = pl_buttons(QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel))
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        v.addWidget(bb)
        if dlg.exec():
            names = [lst.item(i).text() for i in range(lst.count()) if lst.item(i).checkState() == Qt.Checked]
            if names:
                self.workers.setText(", ".join(names))
                self.people.setValue(len(names))

    def data(self):
        return {"date": qdate_to_iso(self.date.date()), "workers": self.workers.text().strip(),
                "people": self.people.value(), "hours": self.hours.value(),
                "description": self.desc.toPlainText().strip()}


# ----------------------------------------------------------------------------------------------
class JobExportDialog(QDialog):
    def __init__(self, parent, job_name):
        super().__init__(parent)
        self.setWindowTitle("Zestawienie zlecenia – PDF")
        v = QVBoxLayout(self)
        f = QFormLayout()
        self.title = QLineEdit(f"Zestawienie materiałowe – {job_name}")
        f.addRow("Tytuł", self.title)
        v.addLayout(f)
        g = QGroupBox("Materiały")
        gl = QVBoxLayout(g)
        self.m_sum = QRadioButton("Suma pozycji (ta sama nazwa i j.m. zsumowane)")
        self.m_detail = QRadioButton("Szczegółowo – każda pozycja z datą")
        self.m_none = QRadioButton("Nie dołączaj")
        self.m_sum.setChecked(True)
        self.prices = QCheckBox("Pokaż ceny i wartości")
        for w in (self.m_sum, self.m_detail, self.m_none, self.prices):
            gl.addWidget(w)
        v.addWidget(g)
        g = QGroupBox("Dziennik prac (osoby, godziny, dni)")
        gl = QVBoxLayout(g)
        self.w_day = QRadioButton("Podsumowanie dzienne")
        self.w_detail = QRadioButton("Wszystkie wpisy")
        self.w_none = QRadioButton("Nie dołączaj")
        self.w_day.setChecked(True)
        for w in (self.w_day, self.w_detail, self.w_none):
            gl.addWidget(w)
        v.addWidget(g)
        self.scans = QCheckBox("Dołącz skany faktur")
        self.notes = QCheckBox("Dołącz uwagi zlecenia")
        self.notes.setChecked(True)
        v.addWidget(self.scans)
        v.addWidget(self.notes)
        bb = pl_buttons(QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel))
        bb.button(QDialogButtonBox.Ok).setText("Eksportuj…")
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)

    def options(self):
        return {"materials_mode": "sum" if self.m_sum.isChecked() else "detail" if self.m_detail.isChecked()
                else "none",
                "include_prices": self.prices.isChecked(),
                "work_mode": "by_day" if self.w_day.isChecked() else "detail" if self.w_detail.isChecked()
                else "none",
                "include_scans": self.scans.isChecked(), "include_notes": self.notes.isChecked(),
                "title": self.title.text().strip() or None}


def export_job(parent, db, job_id):
    job = db.job(job_id)
    if job is None:
        return
    dlg = JobExportDialog(parent, job["name"])
    if not dlg.exec():
        return
    safe = "".join(c if c.isalnum() or c in " -_" else "_" for c in dlg.title.text()).strip() or "zestawienie"
    path, _ = QFileDialog.getSaveFileName(parent, "Zapisz PDF", str(Path.home() / f"{safe}.pdf"), "PDF (*.pdf)")
    if not path:
        return
    if not path.lower().endswith(".pdf"):
        path += ".pdf"
    QApplication.setOverrideCursor(Qt.WaitCursor)
    try:
        export_job_pdf(path, db, job_id, **dlg.options())
    except Exception as e:
        QApplication.restoreOverrideCursor()
        QMessageBox.critical(parent, "Błąd eksportu", f"Nie udało się utworzyć PDF:\n{e}")
        return
    QApplication.restoreOverrideCursor()
    if QMessageBox.question(parent, "Eksport", f"Zapisano:\n{path}\n\nOtworzyć plik?") == QMessageBox.Yes:
        open_file(Path(path))


# ----------------------------------------------------------------------------------------------
class JobWindow(QDialog):
    """Okno zlecenia: materiały, dziennik prac, faktury."""

    def __init__(self, parent, db, job_id):
        super().__init__(parent)
        self.db, self.job_id = db, job_id
        self.setWindowFlags(self.windowFlags() | Qt.WindowMaximizeButtonHint | Qt.WindowMinimizeButtonHint)
        self.resize(1100, 700)
        v = QVBoxLayout(self)

        top = QHBoxLayout()
        self.header = QLabel()
        self.header.setWordWrap(True)
        self.header.setTextFormat(Qt.RichText)
        top.addWidget(self.header, 1)
        for text, fn in (("✏️ Dane zlecenia", self.edit_header), ("📄 Zestawienie PDF…", self.export)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            top.addWidget(b)
        v.addLayout(top)

        self.tabs = QTabWidget()
        v.addWidget(self.tabs, 1)

        # --- materiały
        w = QWidget()
        lv = QVBoxLayout(w)
        self.sum_mode = QCheckBox("Pokaż sumy pozycji (zsumowane wg nazwy i j.m.)")
        self.sum_mode.toggled.connect(self.reload)
        lv.addWidget(self.sum_mode)
        self.mat = _table(["Data", "Nazwa materiału", "Ilość", "J.m.", "Cena jedn.", "Wartość", "Uwagi", "Źródło"])
        self.mat.doubleClicked.connect(lambda *_: self.edit_material())
        lv.addWidget(self.mat, 1)
        h = QHBoxLayout()
        for text, fn in (("➕ Dodaj pozycję", self.add_material), ("✏️ Edytuj", self.edit_material),
                         ("📑 Powiel", self.dup_material), ("🗑 Usuń", self.del_material)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            h.addWidget(b)
        h.addStretch(1)
        self.mat_info = QLabel()
        h.addWidget(self.mat_info)
        lv.addLayout(h)
        self.tabs.addTab(w, "🧱 Materiały")

        # --- dziennik prac
        w = QWidget()
        lv = QVBoxLayout(w)
        self.by_day = QCheckBox("Pokaż podsumowanie dzienne")
        self.by_day.toggled.connect(self.reload)
        lv.addWidget(self.by_day)
        self.work = _table(["Data", "Pracownicy", "Osób", "Godz./os.", "Roboczogodziny", "Opis prac", "Źródło"])
        self.work.doubleClicked.connect(lambda *_: self.edit_work())
        lv.addWidget(self.work, 1)
        h = QHBoxLayout()
        for text, fn in (("➕ Dodaj wpis", self.add_work), ("✏️ Edytuj", self.edit_work),
                         ("📑 Powiel na inny dzień", self.dup_work), ("🗑 Usuń", self.del_work)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            h.addWidget(b)
        h.addStretch(1)
        self.work_info = QLabel()
        h.addWidget(self.work_info)
        lv.addLayout(h)
        self.tabs.addTab(w, "👷 Dziennik prac (osoby / godziny)")

        # --- faktury
        w = QWidget()
        lv = QVBoxLayout(w)
        self.atts = QListWidget()
        self.atts.itemDoubleClicked.connect(lambda *_: self.open_att())
        lv.addWidget(self.atts, 1)
        h = QHBoxLayout()
        for text, fn in (("➕ Dodaj skan faktury…", self.add_att), ("Otwórz", self.open_att),
                         ("Zapisz jako…", self.save_att), ("🗑 Usuń", self.del_att)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            h.addWidget(b)
        h.addStretch(1)
        lv.addLayout(h)
        self.tabs.addTab(w, "🧾 Faktury / skany")

        bb = QHBoxLayout()
        bb.addStretch(1)
        b = QPushButton("Zamknij")
        b.clicked.connect(self.accept)
        bb.addWidget(b)
        v.addLayout(bb)
        self.reload()

    # ---- odświeżanie
    def reload(self, *_):
        job = self.db.job(self.job_id)
        if job is None:
            QMessageBox.warning(self, APP_NAME, "Zlecenie zostało usunięte.")
            self.reject()
            return
        self.setWindowTitle(f"Zlecenie: {job['client_name']} – {job['name']}")
        end = fmt_date(job["end_date"]) or "w toku"
        self.header.setText(
            f"<span style='font-size:16px'><b>{job['client_name']}</b> – {job['name']}</span>"
            + (f" &nbsp;(nr {job['number']})" if job["number"] else "")
            + f"<br>Start: <b>{fmt_date(job['start_date']) or '—'}</b> &nbsp; Koniec: <b>{end}</b> &nbsp; "
              f"Status: <b>{JOB_STATUSES.get(job['status'], job['status'])}</b>")
        mats = self.db.job_materials(self.job_id)
        t = self.mat
        t.setSortingEnabled(False)
        if self.sum_mode.isChecked():
            agg = aggregate_materials(mats)
            t.setRowCount(len(agg))
            for i, a in enumerate(agg):
                vals = [(f"{len(a['dates'])} dni", None), (a["name"], None), (fmt_qty(a["quantity"]), a["quantity"]),
                        (a["unit"], None), ("", None),
                        (fmt_amount(a["value"]) if a["priced"] else "", a["value"]), ("", None), ("", None)]
                for j, (txt, key) in enumerate(vals):
                    it = _item(txt, key)
                    if j == 0:
                        it.setData(Qt.UserRole, None)
                    t.setItem(i, j, it)
        else:
            t.setRowCount(len(mats))
            for i, m in enumerate(mats):
                val = float(m["quantity"] or 0) * float(m["unit_price"]) if m["unit_price"] is not None else None
                vals = [(fmt_date(m["date"]), m["date"] or ""), (m["name"], None),
                        (fmt_qty(m["quantity"]), float(m["quantity"] or 0)), (m["unit"], None),
                        (fmt_amount(m["unit_price"]) if m["unit_price"] is not None else "", m["unit_price"] or 0),
                        (fmt_amount(val) if val is not None else "", val or 0), (m["notes"], None),
                        ("📱 telefon" if m["source"] == "telefon" else "", None)]
                for j, (txt, key) in enumerate(vals):
                    it = _item(txt, key)
                    if j == 0:
                        it.setData(Qt.UserRole, m["id"])
                    t.setItem(i, j, it)
        t.setSortingEnabled(True)
        t.resizeColumnsToContents()
        total_val = sum(float(m["quantity"] or 0) * float(m["unit_price"]) for m in mats if m["unit_price"] is not None)
        self.mat_info.setText(f"Pozycji: {len(mats)}" + (f"  |  wartość: <b>{fmt_amount(total_val)}</b>"
                                                         if total_val else ""))

        work = self.db.job_work(self.job_id)
        days = work_by_day(work)
        t = self.work
        t.setSortingEnabled(False)
        if self.by_day.isChecked():
            t.setRowCount(len(days))
            for i, (d, v) in enumerate(days.items()):
                vals = [(fmt_date(d), d), (", ".join(v["workers"]), None), (str(v["people"]), v["people"]),
                        ("", None), (fmt_qty(v["man_hours"]), v["man_hours"]), ("; ".join(v["desc"]), None), ("", None)]
                for j, (txt, key) in enumerate(vals):
                    it = _item(txt, key)
                    if j == 0:
                        it.setData(Qt.UserRole, None)
                    t.setItem(i, j, it)
        else:
            t.setRowCount(len(work))
            for i, w in enumerate(work):
                mh = float(w["people"] or 0) * float(w["hours"] or 0)
                vals = [(fmt_date(w["date"]), w["date"] or ""), (w["workers"], None), (str(w["people"]), w["people"]),
                        (fmt_qty(w["hours"]), float(w["hours"] or 0)), (fmt_qty(mh), mh), (w["description"], None),
                        ("📱 telefon" if w["source"] == "telefon" else "", None)]
                for j, (txt, key) in enumerate(vals):
                    it = _item(txt, key)
                    if j == 0:
                        it.setData(Qt.UserRole, w["id"])
                    t.setItem(i, j, it)
        t.setSortingEnabled(True)
        t.resizeColumnsToContents()
        for c in range(t.columnCount()):
            t.setColumnWidth(c, min(t.columnWidth(c), 320))
        total_mh = sum(v["man_hours"] for v in days.values())
        self.work_info.setText(f"Dni pracy: <b>{len([d for d in days if d])}</b>  |  "
                               f"roboczogodziny razem: <b>{fmt_qty(total_mh)}</b>")

        self.atts.clear()
        for a in self.db.job_attachments(self.job_id):
            it = QListWidgetItem(f"🧾 {a['original_name']}" + (f" – {a['description']}" if a["description"] else "")
                                 + f"   ({a['added'][:10]})")
            it.setData(Qt.UserRole, a["id"])
            it.setData(Qt.UserRole + 1, str(self.db.scan_dir / a["stored_name"]))
            it.setData(Qt.UserRole + 2, a["original_name"])
            self.atts.addItem(it)
        self.tabs.setTabText(2, f"🧾 Faktury / skany ({self.atts.count()})")

    # ---- nagłówek
    def edit_header(self):
        row = self.db.job(self.job_id)
        dlg = JobHeaderDialog(self, self.db, row)
        if dlg.exec():
            save_with_conflict_check(self, lambda v: self.db.save_job(dlg.data(), self.job_id, v), dlg.version)
            self.reload()

    def export(self):
        export_job(self, self.db, self.job_id)

    # ---- materiały
    def _need_detail(self, table, checkbox):
        if checkbox.isChecked():
            QMessageBox.information(self, APP_NAME, "Wyłącz widok podsumowania, aby edytować pojedyncze wpisy.")
            return []
        ids = [i for i in _selected_ids(table) if i is not None]
        if not ids:
            QMessageBox.information(self, APP_NAME, "Zaznacz wiersz w tabeli.")
        return ids

    def add_material(self):
        dlg = MaterialDialog(self, self.db)
        if dlg.exec():
            self.db.save_material({**dlg.data(), "job_id": self.job_id})
            self.reload()

    def edit_material(self):
        ids = self._need_detail(self.mat, self.sum_mode)
        if ids:
            row = next((m for m in self.db.job_materials(self.job_id) if m["id"] == ids[0]), None)
            dlg = MaterialDialog(self, self.db, row)
            if row and dlg.exec():
                self.db.save_material(dlg.data(), ids[0])
                self.reload()

    def dup_material(self):
        ids = self._need_detail(self.mat, self.sum_mode)
        if ids:
            row = next((m for m in self.db.job_materials(self.job_id) if m["id"] == ids[0]), None)
            dlg = MaterialDialog(self, self.db, row)
            dlg.date.setDate(QDate.currentDate())
            if row and dlg.exec():
                self.db.save_material({**dlg.data(), "job_id": self.job_id})
                self.reload()

    def del_material(self):
        ids = self._need_detail(self.mat, self.sum_mode)
        if ids and QMessageBox.question(self, "Usuń", f"Usunąć pozycje ({len(ids)})?") == QMessageBox.Yes:
            for i in ids:
                self.db.delete_material(i)
            self.reload()

    # ---- dziennik prac
    def add_work(self):
        dlg = WorkDialog(self, self.db)
        if dlg.exec():
            self.db.save_work({**dlg.data(), "job_id": self.job_id})
            self.reload()

    def edit_work(self):
        ids = self._need_detail(self.work, self.by_day)
        if ids:
            row = next((w for w in self.db.job_work(self.job_id) if w["id"] == ids[0]), None)
            dlg = WorkDialog(self, self.db, row)
            if row and dlg.exec():
                self.db.save_work(dlg.data(), ids[0])
                self.reload()

    def dup_work(self):
        ids = self._need_detail(self.work, self.by_day)
        if ids:
            row = next((w for w in self.db.job_work(self.job_id) if w["id"] == ids[0]), None)
            dlg = WorkDialog(self, self.db, row)
            dlg.date.setDate(QDate.currentDate())
            if row and dlg.exec():
                self.db.save_work({**dlg.data(), "job_id": self.job_id})
                self.reload()

    def del_work(self):
        ids = self._need_detail(self.work, self.by_day)
        if ids and QMessageBox.question(self, "Usuń", f"Usunąć wpisy ({len(ids)})?") == QMessageBox.Yes:
            for i in ids:
                self.db.delete_work(i)
            self.reload()

    # ---- skany
    def add_att(self):
        files, _ = QFileDialog.getOpenFileNames(self, "Wybierz skan faktury", "", SCAN_FILTER)
        for f in files:
            desc, ok = QInputDialog.getText(self, "Opis", f"Opis dla {Path(f).name} (np. nr faktury, dostawca):")
            try:
                self.db.add_job_attachment(self.job_id, f, desc.strip() if ok else "")
            except OSError as e:
                QMessageBox.warning(self, "Błąd", f"Nie udało się skopiować pliku:\n{e}")
        self.reload()

    def _att(self):
        it = self.atts.currentItem()
        return it

    def open_att(self):
        it = self._att()
        if it:
            open_file(Path(it.data(Qt.UserRole + 1)))

    def save_att(self):
        it = self._att()
        if it:
            target, _ = QFileDialog.getSaveFileName(self, "Zapisz skan", it.data(Qt.UserRole + 2))
            if target:
                shutil.copy2(it.data(Qt.UserRole + 1), target)

    def del_att(self):
        it = self._att()
        if it and QMessageBox.question(self, "Usuń", "Usunąć skan?") == QMessageBox.Yes:
            self.db.delete_job_attachment(it.data(Qt.UserRole))
            self.reload()


# ----------------------------------------------------------------------------------------------
class JobsTab(QWidget):
    """Lista zleceń."""

    def __init__(self, main):
        super().__init__()
        self.main, self.db = main, main.db
        v = QVBoxLayout(self)
        bar = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Szukaj (klient, zlecenie, numer…)")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.apply_filter)
        bar.addWidget(self.search, 2)
        self.client_filter = QComboBox()
        self.client_filter.currentIndexChanged.connect(self.apply_filter)
        bar.addWidget(self.client_filter, 1)
        self.status_filter = QComboBox()
        self.status_filter.addItem("Wszystkie", None)
        for k, lbl in JOB_STATUSES.items():
            self.status_filter.addItem(lbl, k)
        self.status_filter.currentIndexChanged.connect(self.apply_filter)
        bar.addWidget(self.status_filter)
        v.addLayout(bar)
        self.table = _table(["Klient", "Zlecenie / miejsce", "Nr", "Rozpoczęcie", "Zakończenie", "Status",
                             "Pozycji mat.", "Wartość mat.", "Dni pracy", "Roboczogodziny", "Faktury", "Uwagi"])
        self.table.doubleClicked.connect(lambda *_: self.open_job())
        v.addWidget(self.table, 1)
        h = QHBoxLayout()
        for text, fn in (("➕ Nowe zlecenie", self.add), ("📂 Otwórz", self.open_job), ("✏️ Dane zlecenia", self.edit),
                         ("🗑 Usuń", self.delete), ("👥 Klienci…", self.clients)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            h.addWidget(b)
        h.addStretch(1)
        for text, fn in (("📥 Import z telefonu…", self.import_phone), ("📤 Eksport do telefonu…", self.export_phone),
                         ("📄 Zestawienie PDF…", self.export)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            h.addWidget(b)
        v.addLayout(h)
        self.rows = []
        self.reload()

    def reload(self):
        sel = set(_selected_ids(self.table)) if self.rows else set()
        self.rows = self.db.jobs()
        cur = self.client_filter.currentData()
        self.client_filter.blockSignals(True)
        self.client_filter.clear()
        self.client_filter.addItem("Wszyscy klienci", None)
        for c in self.db.clients():
            self.client_filter.addItem(c["name"], c["id"])
        self.client_filter.setCurrentIndex(max(self.client_filter.findData(cur), 0))
        self.client_filter.blockSignals(False)
        t = self.table
        t.setSortingEnabled(False)
        t.setRowCount(len(self.rows))
        colors = {"open": "#e7f1ff", "done": "#eef7ee", "paused": "#fff3cd"}
        from PySide6.QtGui import QColor
        for i, j in enumerate(self.rows):
            vals = [(j["client_name"], None), (j["name"], None), (j["number"], None),
                    (fmt_date(j["start_date"]), j["start_date"] or ""), (fmt_date(j["end_date"]), j["end_date"] or ""),
                    (JOB_STATUSES.get(j["status"], j["status"]), None), (str(j["material_count"]), j["material_count"]),
                    (fmt_amount(j["material_value"]) if j["material_value"] else "", j["material_value"]),
                    (str(j["work_days"]), j["work_days"]), (fmt_qty(j["man_hours"]), j["man_hours"]),
                    (str(j["attachment_count"] or ""), j["attachment_count"]), (j["notes"], None)]
            for c, (txt, key) in enumerate(vals):
                it = _item(txt, key)
                if c == 0:
                    it.setData(Qt.UserRole, j["id"])
                it.setBackground(QColor(colors.get(j["status"], "#ffffff")))
                it.setForeground(Qt.black)
                t.setItem(i, c, it)
        t.setSortingEnabled(True)
        t.resizeColumnsToContents()
        for c in range(t.columnCount()):
            t.setColumnWidth(c, min(t.columnWidth(c), 300))
        for i in range(t.rowCount()):
            if t.item(i, 0).data(Qt.UserRole) in sel:
                t.selectRow(i)
        self.apply_filter()

    def apply_filter(self, *_):
        text = self.search.text().strip().lower()
        cid = self.client_filter.currentData()
        st = self.status_filter.currentData()
        by_id = {j["id"]: j for j in self.rows}
        for i in range(self.table.rowCount()):
            j = by_id[self.table.item(i, 0).data(Qt.UserRole)]
            ok = (cid is None or j["client_id"] == cid) and (st is None or j["status"] == st)
            if ok and text:
                ok = text in " ".join([j["client_name"], j["name"], j["number"], j["notes"]]).lower()
            self.table.setRowHidden(i, not ok)

    def _one(self):
        ids = _selected_ids(self.table)
        if not ids:
            QMessageBox.information(self, APP_NAME, "Zaznacz zlecenie w tabeli.")
            return None
        return ids[0]

    def add(self):
        if not self.db.clients():
            QMessageBox.information(self, APP_NAME, "Najpierw dodaj klienta (np. „Czerniejewo”).")
            dlg = ClientDialog(self)
            if not dlg.exec():
                return
            self.db.save_client(dlg.data())
        dlg = JobHeaderDialog(self, self.db)
        cid = self.client_filter.currentData()
        if cid:
            dlg.client.setCurrentIndex(max(dlg.client.findData(cid), 0))
        if dlg.exec():
            jid = self.db.save_job(dlg.data())
            self.main.refresh_all()
            JobWindow(self, self.db, jid).exec()
            self.main.refresh_all()

    def open_job(self):
        jid = self._one()
        if jid is not None:
            JobWindow(self, self.db, jid).exec()
            self.main.refresh_all()

    def edit(self):
        jid = self._one()
        if jid is None:
            return
        row = self.db.job(jid)
        dlg = JobHeaderDialog(self, self.db, row)
        if row and dlg.exec():
            save_with_conflict_check(self, lambda v: self.db.save_job(dlg.data(), jid, v), dlg.version)
            self.main.refresh_all()

    def delete(self):
        jid = self._one()
        if jid is None:
            return
        j = self.db.job(jid)
        if QMessageBox.question(self, "Usuń", f"Usunąć zlecenie „{j['name']}” razem z materiałami ({j['material_count']}),"
                                f" dziennikiem prac i skanami faktur?") == QMessageBox.Yes:
            self.db.delete_job(jid)
            self.main.refresh_all()

    def clients(self):
        ClientsDialog(self, self.db).exec()
        self.main.refresh_all()

    def export(self):
        jid = self._one()
        if jid is not None:
            export_job(self, self.db, jid)

    def import_phone(self):
        path, _ = QFileDialog.getOpenFileName(self, "Wybierz plik z telefonu", str(Path.home()),
                                              "Plik dziennika (*.json);;Wszystkie pliki (*.*)")
        if not path:
            return
        try:
            data = load_file(path)
        except Exception as e:
            QMessageBox.critical(self, "Import", f"Nie można odczytać pliku:\n{e}")
            return
        if QMessageBox.question(self, "Import z telefonu",
                                preview(data) + "\n\nZaimportować? Wpisy wcześniej zaimportowane nie zostaną "
                                "zdublowane.") != QMessageBox.Yes:
            return
        try:
            res = import_data(self.db, data)
        except Exception as e:
            self.db.conn.rollback()
            QMessageBox.critical(self, "Import", f"Błąd importu:\n{e}")
            return
        self.main.refresh_all()
        QMessageBox.information(self, "Import zakończony", res.summary())

    def export_phone(self):
        name = f"nowel_zlecenia_{date.today().isoformat()}.json"
        path, _ = QFileDialog.getSaveFileName(self, "Plik dla telefonu", str(Path.home() / name), "JSON (*.json)")
        if not path:
            return
        n = export_for_phone(self.db, path)
        QMessageBox.information(self, "Eksport do telefonu",
                                f"Zapisano {n} otwartych zleceń wraz z listą klientów:\n{path}\n\n"
                                "Prześlij plik na telefon (e-mail, kabel USB, Dysk Google) i w aplikacji NOWEL "
                                "Dziennik wybierz Menu → Importuj z komputera.")
