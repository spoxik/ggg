"""Główne okno aplikacji."""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

from PySide6.QtCore import QItemSelectionModel, QProcess, QTimer, Qt
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QCheckBox, QComboBox, QFileDialog, QHBoxLayout,
                               QHeaderView, QLabel, QLineEdit, QMainWindow, QMenu, QMessageBox, QPushButton,
                               QSystemTrayIcon, QTableWidget, QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget)

from . import APP_NAME, __version__
from .config import LocalConfig
from .db import (DB_NAME, Database, fmt_amount, fmt_date, format_account, record_status, reminder_active,
                 reminder_start)
from .dialogs import (EmployeeDialog, ExportDialog, RecordDialog, SettingsDialog, VehicleDialog, open_file,
                      paid_dialog, save_with_conflict_check, snooze_dialog, split_owner)
from .kinds import (DATE_FIELDS, KIND_CONTRACT, KIND_INSPECTION, KIND_LABELS, KIND_MEDICAL, KIND_PAYMENT,
                    KIND_PERMIT, KINDS)
from .pdf_export import export_pdf
from .widgets import STATUS_QCOLORS, app_icon

STATUS_FILTERS = [("Wszystkie", None), ("Przeterminowane", {"expired"}), ("Do odnowienia", {"due"}),
                  ("Ważne", {"ok"}), ("Bezterminowe", {"none"})]
CONTRACT_FILTERS = [("Wszystkie", None), ("Zakończone", {"expired"}), ("Kończą się", {"due"}),
                    ("Obowiązujące", {"ok", "none"}), ("Na czas nieokreślony", {"none"})]
PAYMENT_FILTERS = [("Wszystkie", None), ("Do zapłaty (wszystkie)", {"open", "due", "expired"}),
                   ("Po terminie", {"expired"}), ("Zbliża się termin", {"due"}), ("Zapłacone", {"paid"})]


class SortItem(QTableWidgetItem):
    sort_key = None

    def __lt__(self, other):
        a, b = self.sort_key, getattr(other, "sort_key", None)
        if a is not None and b is not None:
            return a < b
        return self.text().lower() < other.text().lower()


def _item(text, sort_key=None) -> QTableWidgetItem:
    it = SortItem(str(text if text is not None else ""))
    it.sort_key = sort_key
    it.setFlags(it.flags() & ~Qt.ItemIsEditable)
    return it


def owner_text(r) -> str:
    return r["employee_name"] or r["vehicle_name"] or ""


# ----------------------------------------------------------------------------------------------
class RecordTab(QWidget):
    """Lista wpisów jednego rodzaju (kind=None – zestawienie mieszane)."""

    def __init__(self, main: "MainWindow", kind: str | None):
        super().__init__()
        self.main, self.db, self.kind = main, main.db, kind
        self.kd = KINDS.get(kind)
        v = QVBoxLayout(self)
        self.top = v

        bar = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Szukaj (nazwisko, rodzaj, numer, odbiorca, uwagi…)")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.apply_filter)
        bar.addWidget(self.search, 2)
        self.owner_filter = QComboBox()
        self.owner_filter.currentIndexChanged.connect(self.apply_filter)
        bar.addWidget(self.owner_filter, 1)
        self.status_filter = QComboBox()
        filters = PAYMENT_FILTERS if kind == KIND_PAYMENT else CONTRACT_FILTERS if kind == KIND_CONTRACT \
            else STATUS_FILTERS
        self.filters = filters
        for label, _ in filters:
            self.status_filter.addItem(label)
        self.status_filter.currentIndexChanged.connect(self.apply_filter)
        bar.addWidget(self.status_filter)
        self.show_archived = QCheckBox("Pokaż archiwalne")
        self.show_archived.toggled.connect(self.reload)
        bar.addWidget(self.show_archived)
        v.addLayout(bar)

        self.table = QTableWidget()
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.table.setSortingEnabled(True)
        self.table.verticalHeader().setVisible(False)
        self.table.doubleClicked.connect(lambda *_: self.edit())
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._context_menu)
        self.table.itemSelectionChanged.connect(self._update_summary)
        v.addWidget(self.table, 1)

        btns = QHBoxLayout()
        if kind:
            self._btn(btns, "➕ Dodaj", self.add)
        self._btn(btns, "✏️ Edytuj", self.edit)
        self._btn(btns, self.kd.renew_label if self.kd else "🔄 Odnów", self.renew)
        if kind == KIND_PAYMENT:
            self._btn(btns, "✅ Zapłacone", self.mark_paid)
            self._btn(btns, "📋 Kopiuj dane do przelewu", self.copy_transfer)
        self._btn(btns, "⏰ Odłóż przypomnienie", self.snooze)
        self._btn(btns, "🗑 Usuń", self.delete)
        btns.addStretch(1)
        self.counter = QLabel()
        self.counter.setTextFormat(Qt.RichText)
        btns.addWidget(self.counter)
        self._btn(btns, "📄 Eksport do PDF…", self.export)
        v.addLayout(btns)

        # kolumny: (nagłówek, funkcja -> tekst lub (tekst, klucz sortowania))
        self.columns = self._make_columns()
        self.table.setColumnCount(len(self.columns))
        self.table.setHorizontalHeaderLabels([c[0] for c in self.columns])
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(QHeaderView.Interactive)
        hh.setStretchLastSection(True)
        self.rows = []
        self.reload()

    def _make_columns(self):
        cols = []
        kd = self.kd
        if kd is None:
            cols += [("Rodzaj", lambda r: KIND_LABELS.get(r["kind"], "")),
                     ("Dotyczy", lambda r: owner_text(r) or r["recipient"]),
                     ("Nazwa / tytuł", lambda r: r["type"]),
                     ("Nr dokumentu", lambda r: r["number"]),
                     ("Termin", lambda r: (fmt_date(r["expiry_date"]) or "—", r["expiry_date"] or "9999"))]
        else:
            if kd.owner == "employee":
                cols += [("Pracownik", lambda r: r["employee_name"]),
                         ("Stanowisko", lambda r: r["employee_position"])]
                if self.kind == KIND_CONTRACT:
                    cols.pop()
            elif kd.owner == "vehicle":
                cols.append(("Pojazd", lambda r: r["vehicle_name"]))
            for key, label in kd.fields:
                label = label.rstrip(" *")
                if key == "recipient":
                    cols.append((label, lambda r: r["recipient"]))
                elif key == "expiry_date":
                    cols.append((label, lambda r, kd=kd: (fmt_date(r["expiry_date"]) or kd.no_expiry_text,
                                                          r["expiry_date"] or "9999")))
                elif key in DATE_FIELDS:
                    cols.append((label, lambda r, k=key: (fmt_date(r[k]), r[k] or "")))
                elif key == "amount":
                    cols.append((label, lambda r: (fmt_amount(r["amount"]), float(r["amount"] or 0))))
                elif key == "account":
                    cols.append((label, lambda r: format_account(r["account"])))
                else:
                    cols.append((label, lambda r, k=key: r[k]))
            if kd.owner == "any":
                cols.append(("Dotyczy", owner_text))
        cols += [("Status", lambda r: (record_status(r).label, self._status_sort(r))),
                 ("Przypomnienie od", self._remind_cell),
                 ("Skany", lambda r: (str(r["attachment_count"] or ""), r["attachment_count"])),
                 ("Uwagi", lambda r: r["notes"])]
        return cols

    @staticmethod
    def _status_sort(r):
        st = record_status(r)
        return st.days_left if st.days_left is not None else 10 ** 6

    @staticmethod
    def _remind_cell(r):
        if not r["remind_enabled"]:
            return ("wył.", "9999")
        if r["kind"] == KIND_PAYMENT and r["paid_date"]:
            return ("—", "9999")
        rs = reminder_start(r)
        txt = fmt_date(rs) if rs else ""
        if r["snooze_until"] and reminder_active({**dict(r), "snooze_until": None}):
            txt += f" (odłożone do {fmt_date(r['snooze_until'])})"
        return (txt, rs.isoformat() if rs else "9999")

    def _btn(self, lay, text, fn):
        b = QPushButton(text)
        b.clicked.connect(fn)
        lay.addWidget(b)
        return b

    def _context_menu(self, pos):
        m = QMenu(self)
        actions = [("Edytuj", self.edit), (self.kd.renew_label if self.kd else "Odnów", self.renew)]
        if self.kind == KIND_PAYMENT:
            actions += [("Oznacz jako zapłacone", self.mark_paid), ("Cofnij oznaczenie zapłaty", self.unmark_paid),
                        ("Kopiuj dane do przelewu", self.copy_transfer)]
        actions += [("Odłóż przypomnienie", self.snooze), ("Eksport zaznaczonych do PDF…", self.export),
                    ("Usuń", self.delete)]
        for text, fn in actions:
            m.addAction(text, fn)
        m.exec(self.table.viewport().mapToGlobal(pos))

    # ---- dane
    def load_rows(self):
        return self.db.records(self.kind, include_archived=self.show_archived.isChecked())

    def reload(self):
        selected = set(self.selected_ids()) if self.rows else set()
        scroll = self.table.verticalScrollBar().value()
        self.rows = self.load_rows()
        cur = self.owner_filter.currentData()
        self.owner_filter.blockSignals(True)
        self.owner_filter.clear()
        owner = self.kd.owner if self.kd else "any"
        self.owner_filter.addItem({"vehicle": "Wszystkie pojazdy", "employee": "Wszyscy pracownicy"}.get(
            owner, "Wszyscy / wszystko"), None)
        if owner in ("employee", "any"):
            for e in self.db.employees():
                self.owner_filter.addItem(("👷 " if owner == "any" else "") +
                                          f"{e['last_name']} {e['first_name']}".strip(), f"e:{e['id']}")
        if owner in ("vehicle", "any"):
            for veh in self.db.vehicles():
                self.owner_filter.addItem(("🚚 " if owner == "any" else "") + veh["registration"],
                                          f"v:{veh['id']}")
        idx = self.owner_filter.findData(cur)
        self.owner_filter.setCurrentIndex(max(idx, 0))
        self.owner_filter.blockSignals(False)
        self._fill_table()
        if selected:
            sm = self.table.selectionModel()
            for i in range(self.table.rowCount()):
                if self.table.item(i, 0).data(Qt.UserRole) in selected:
                    sm.select(self.table.model().index(i, 0),
                              QItemSelectionModel.Select | QItemSelectionModel.Rows)
        self.table.verticalScrollBar().setValue(scroll)
        self._update_summary()

    def _fill_table(self):
        self.table.setSortingEnabled(False)
        self.table.clearSelection()
        self.table.setRowCount(len(self.rows))
        for i, r in enumerate(self.rows):
            color = STATUS_QCOLORS.get(record_status(r).code)
            for j, (_, fn) in enumerate(self.columns):
                val = fn(r)
                it = _item(*val) if isinstance(val, tuple) else _item(val)
                if j == 0:
                    it.setData(Qt.UserRole, r["id"])
                if color:
                    it.setBackground(color)
                    it.setForeground(Qt.black)
                self.table.setItem(i, j, it)
        self.table.setSortingEnabled(True)
        self.table.resizeColumnsToContents()
        for c in range(self.table.columnCount()):
            if self.table.columnWidth(c) > 260:
                self.table.setColumnWidth(c, 260)
        self.apply_filter()

    def apply_filter(self, *_):
        text = self.search.text().strip().lower()
        owner = split_owner(self.owner_filter.currentData())
        codes = self.filters[max(self.status_filter.currentIndex(), 0)][1]
        by_id = {r["id"]: r for r in self.rows}
        for i in range(self.table.rowCount()):
            r = by_id[self.table.item(i, 0).data(Qt.UserRole)]
            ok = True
            if owner:
                ok = (r["vehicle_id"] if owner[0] == "v" else r["employee_id"]) == owner[1]
            if ok and codes:
                ok = record_status(r).code in codes
            if ok and text:
                hay = " ".join(str(r[k] or "") for k in (
                    "employee_name", "vehicle_name", "type", "category", "number", "issuer", "notes",
                    "recipient", "account", "extra")).lower()
                ok = text in hay
            self.table.setRowHidden(i, not ok)
        self._update_summary()

    def _update_summary(self):
        vis = self.visible_ids()
        txt = f"Pozycji: {len(vis)}"
        if self.kind == KIND_PAYMENT:
            by_id = {r["id"]: r for r in self.rows}
            rows = [by_id[i] for i in vis]
            unpaid = sum(float(r["amount"] or 0) for r in rows if not r["paid_date"])
            paid = sum(float(r["amount"] or 0) for r in rows if r["paid_date"])
            txt += f"  |  do zapłaty: <b>{fmt_amount(unpaid)}</b>  |  zapłacono: {fmt_amount(paid)}"
            sel = self.selected_ids()
            if len(sel) > 1:
                txt += f"  |  zaznaczone: {fmt_amount(sum(float(by_id[i]['amount'] or 0) for i in sel))}"
        self.counter.setText(txt + "  ")

    def selected_ids(self) -> list[int]:
        rows = sorted({i.row() for i in self.table.selectedIndexes()})
        return [self.table.item(r, 0).data(Qt.UserRole) for r in rows if not self.table.isRowHidden(r)]

    def visible_ids(self) -> list[int]:
        return [self.table.item(i, 0).data(Qt.UserRole) for i in range(self.table.rowCount())
                if not self.table.isRowHidden(i)]

    def _one(self) -> int | None:
        ids = self.selected_ids()
        if not ids:
            QMessageBox.information(self, APP_NAME, "Zaznacz wpis w tabeli.")
            return None
        return ids[0]

    def _record_or_warn(self, rid):
        rec = self.db.record(rid)
        if rec is None:
            QMessageBox.warning(self, APP_NAME, "Wpis został usunięty (np. na innym komputerze).")
            self.main.refresh_all()
        return rec

    # ---- akcje
    def add(self):
        owner = self.owner_filter.currentData()
        if RecordDialog(self, self.db, self.kind, owner=owner).exec():
            self.main.refresh_all()

    def edit(self):
        rid = self._one()
        rec = rid and self._record_or_warn(rid)
        if rec and RecordDialog(self, self.db, rec["kind"], rec_id=rid).exec():
            self.main.refresh_all()

    def renew(self):
        rid = self._one()
        rec = rid and self._record_or_warn(rid)
        if rec and RecordDialog(self, self.db, rec["kind"], renew_from=rid).exec():
            self.main.refresh_all()

    def snooze(self):
        ids = self.selected_ids()
        if not ids:
            QMessageBox.information(self, APP_NAME, "Zaznacz wpis w tabeli.")
            return
        dlg = snooze_dialog(self)
        if dlg.exec():
            for rid in ids:
                self.db.set_snooze(rid, dlg.value())
            self.main.refresh_all()

    def mark_paid(self):
        ids = self.selected_ids()
        if not ids:
            QMessageBox.information(self, APP_NAME, "Zaznacz przelewy w tabeli.")
            return
        dlg = paid_dialog(self)
        if dlg.exec():
            for rid in ids:
                self.db.set_paid(rid, dlg.value())
            self.main.refresh_all()

    def unmark_paid(self):
        for rid in self.selected_ids():
            self.db.set_paid(rid, None)
        self.main.refresh_all()

    def copy_transfer(self):
        rid = self._one()
        r = rid and self._record_or_warn(rid)
        if not r:
            return
        lines = [f"Odbiorca: {r['recipient']}", f"Nr konta: {format_account(r['account'])}",
                 f"Kwota: {fmt_amount(r['amount'])}", f"Tytułem: {r['type']}" +
                 (f" (dok. {r['number']})" if r["number"] else "")]
        if r["expiry_date"]:
            lines.append(f"Termin płatności: {fmt_date(r['expiry_date'])}")
        QApplication.clipboard().setText("\n".join(lines))
        self.main.statusBar().showMessage("Skopiowano dane do przelewu do schowka.", 5000)

    def delete(self):
        ids = self.selected_ids()
        if not ids:
            return
        if QMessageBox.question(self, "Usuń", f"Usunąć trwale zaznaczone wpisy ({len(ids)}) wraz ze skanami?"
                                ) != QMessageBox.Yes:
            return
        for rid in ids:
            self.db.delete_record(rid)
        self.main.refresh_all()

    def export(self):
        sel, vis = self.selected_ids(), self.visible_ids()
        if not vis:
            QMessageBox.information(self, APP_NAME, "Brak wpisów do eksportu.")
            return
        title = self.kd.export_title if self.kd else "Zestawienie terminów"
        if self.owner_filter.currentData():
            title += f" – {self.owner_filter.currentText().lstrip('👷🚚 ')}"
        run_export(self, self.db, self.kind, sel, vis, title)


def run_export(parent, db: Database, kind, sel: list[int], vis: list[int], title: str):
    dlg = ExportDialog(parent, kind, len(sel), len(vis), title)
    if not dlg.exec():
        return
    ids = sel if dlg.only_selected.isChecked() else vis
    default_name = "".join(c if c.isalnum() or c in " -_" else "_" for c in dlg.title.text()).strip()
    path, _ = QFileDialog.getSaveFileName(parent, "Zapisz PDF", str(Path.home() / f"{default_name or 'eksport'}.pdf"),
                                          "PDF (*.pdf)")
    if not path:
        return
    if not path.lower().endswith(".pdf"):
        path += ".pdf"
    records = [r for r in (db.record(i) for i in ids) if r is not None]
    QApplication.setOverrideCursor(Qt.WaitCursor)
    try:
        export_pdf(path, records, dlg.fields(), db=db, kind=kind, title=dlg.title.text().strip() or "Zestawienie",
                   layout="cards" if dlg.layout_cards.isChecked() else "table",
                   include_scans=dlg.include_scans.isChecked(), company=db.get_setting("company"),
                   landscape_mode=True if dlg.landscape.isChecked() else None,
                   color_status=dlg.color_status.isChecked())
    except Exception as e:
        QApplication.restoreOverrideCursor()
        QMessageBox.critical(parent, "Błąd eksportu", f"Nie udało się utworzyć PDF:\n{e}")
        return
    QApplication.restoreOverrideCursor()
    if QMessageBox.question(parent, "Eksport", f"Zapisano:\n{path}\n\nOtworzyć plik?") == QMessageBox.Yes:
        open_file(Path(path))


# ----------------------------------------------------------------------------------------------
class ReminderTab(RecordTab):
    """Pulpit – wpisy z aktywnym przypomnieniem lub po terminie."""

    def __init__(self, main):
        self.header = QLabel()
        super().__init__(main, None)
        self.header.setWordWrap(True)
        self.header.setStyleSheet("font-size:14px; padding:6px;")
        self.top.insertWidget(0, self.header)
        self.show_archived.setVisible(False)
        self.status_filter.setVisible(False)

    def load_rows(self):
        today = date.today()
        self.all_rows = self.db.records()
        return [r for r in self.all_rows if reminder_active(r, today) or record_status(r, today).code == "expired"]

    def reload(self):
        super().reload()
        rows = self.all_rows
        exp = sum(record_status(r).code == "expired" for r in rows)
        due = sum(record_status(r).code == "due" for r in rows)
        unpaid = sum(float(r["amount"] or 0) for r in rows if r["kind"] == KIND_PAYMENT and not r["paid_date"])
        self.header.setText(
            f"<b>Dziś: {date.today().strftime('%d.%m.%Y')}</b> &nbsp;|&nbsp; "
            f"<span style='color:#b02a37'>Po terminie: <b>{exp}</b></span> &nbsp;|&nbsp; "
            f"<span style='color:#997404'>Zbliża się termin: <b>{due}</b></span> &nbsp;|&nbsp; "
            f"Aktywne przypomnienia: <b>{len(self.rows)}</b> &nbsp;|&nbsp; "
            f"Przelewy do zapłaty: <b>{fmt_amount(unpaid)}</b>")


# ----------------------------------------------------------------------------------------------
class PeopleTab(QWidget):
    """Kartoteka pracowników lub pojazdów."""

    def __init__(self, main: "MainWindow", vehicles: bool):
        super().__init__()
        self.main, self.db, self.vehicles = main, main.db, vehicles
        v = QVBoxLayout(self)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Szukaj…")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._filter)
        v.addWidget(self.search)
        self.table = QTableWidget()
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setSortingEnabled(True)
        self.table.verticalHeader().setVisible(False)
        self.table.doubleClicked.connect(lambda *_: self.edit())
        v.addWidget(self.table, 1)
        h = QHBoxLayout()
        for text, fn in (("➕ Dodaj", self.add), ("✏️ Edytuj", self.edit), ("🗑 Usuń", self.delete)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            h.addWidget(b)
        h.addStretch(1)
        b = QPushButton("📄 Karta pracownika (PDF)…" if not vehicles else "📄 Karta pojazdu (PDF)…")
        b.clicked.connect(self.export_card)
        h.addWidget(b)
        v.addLayout(h)
        if vehicles:
            self.cols = ["Nr rejestracyjny", "Marka i model", "VIN / nr fabr.", "Rok", "Aktywny",
                         "Przeglądy", "Najbliższy termin", "Uwagi"]
        else:
            self.cols = ["Nazwisko", "Imię", "Stanowisko", "Dział", "Aktywny", "Umowa", "Badania", "Uprawnienia",
                         "Najbliższy termin", "Uwagi"]
        self.table.setColumnCount(len(self.cols))
        self.table.setHorizontalHeaderLabels(self.cols)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.reload()

    def _owned(self, recs, rid):
        key = "vehicle_id" if self.vehicles else "employee_id"
        return [r for r in recs if r[key] == rid]

    def reload(self):
        sel = self._sel()
        recs = [r for r in self.db.records() if r["kind"] != KIND_PAYMENT]
        rows = self.db.vehicles() if self.vehicles else self.db.employees()
        self.table.setSortingEnabled(False)
        self.table.setRowCount(len(rows))
        for i, row in enumerate(rows):
            mine = self._owned(recs, row["id"])
            if self.vehicles:
                vals = [row["registration"], row["make_model"], row["vin"], row["year"]]
            else:
                vals = [row["last_name"], row["first_name"], row["position"], row["department"]]
            vals.append("tak" if row["active"] else "nie")
            if self.vehicles:
                vals.append(str(len(mine)))
            else:
                contracts = [r for r in mine if r["kind"] == KIND_CONTRACT]
                c = contracts[0] if contracts else None
                vals.append((f"{c['type']} – {'do ' + fmt_date(c['expiry_date']) if c['expiry_date'] else 'na czas nieokreślony'}"
                             if c else "brak"))
                vals.append(str(sum(r["kind"] == KIND_MEDICAL for r in mine)))
                vals.append(str(sum(r["kind"] == KIND_PERMIT for r in mine)))
            dated = sorted((r for r in mine if r["expiry_date"]), key=lambda r: r["expiry_date"])
            nearest = dated[0] if dated else None
            vals.append((f"{fmt_date(nearest['expiry_date'])} – {nearest['type']}" if nearest else "",
                         nearest["expiry_date"] if nearest else "9999"))
            vals.append(row["notes"])
            color = STATUS_QCOLORS.get(record_status(nearest).code) if nearest else None
            for j, val in enumerate(vals):
                it = _item(*val) if isinstance(val, tuple) else _item(val)
                if j == 0:
                    it.setData(Qt.UserRole, row["id"])
                if color and j == len(vals) - 2:
                    it.setBackground(color)
                    it.setForeground(Qt.black)
                self.table.setItem(i, j, it)
        self.table.setSortingEnabled(True)
        self.table.resizeColumnsToContents()
        for c in range(self.table.columnCount()):
            if self.table.columnWidth(c) > 300:
                self.table.setColumnWidth(c, 300)
        if sel is not None:
            for i in range(self.table.rowCount()):
                if self.table.item(i, 0).data(Qt.UserRole) == sel:
                    self.table.selectRow(i)
        self._filter()

    def _filter(self, *_):
        t = self.search.text().lower()
        for i in range(self.table.rowCount()):
            txt = " ".join(self.table.item(i, j).text() for j in range(self.table.columnCount())).lower()
            self.table.setRowHidden(i, t not in txt)

    def _sel(self):
        r = self.table.currentRow()
        if r < 0 or not self.table.selectedIndexes():
            return None
        return self.table.item(r, 0).data(Qt.UserRole)

    def _row(self, rid):
        return self.db.vehicle(rid) if self.vehicles else self.db.employee(rid)

    def add(self):
        dlg = VehicleDialog(self) if self.vehicles else EmployeeDialog(self)
        if dlg.exec():
            (self.db.save_vehicle if self.vehicles else self.db.save_employee)(dlg.data())
            self.main.refresh_all()

    def edit(self):
        rid = self._sel()
        if rid is None:
            return
        row = self._row(rid)
        if row is None:
            QMessageBox.warning(self, APP_NAME, "Pozycja została usunięta (np. na innym komputerze).")
            self.main.refresh_all()
            return
        dlg = VehicleDialog(self, row) if self.vehicles else EmployeeDialog(self, row)
        if dlg.exec():
            fn = self.db.save_vehicle if self.vehicles else self.db.save_employee
            save_with_conflict_check(self, lambda v: fn(dlg.data(), rid, v), dlg.version)
            self.main.refresh_all()

    def delete(self):
        rid = self._sel()
        if rid is None:
            return
        owned = self._owned(self.db.records(include_archived=True), rid)
        msg = "Usunąć zaznaczoną pozycję?"
        if owned:
            msg += (f"\n\nUWAGA: jest powiązana z {len(owned)} wpisami, które również zostaną usunięte "
                    "(razem ze skanami).\nJeśli pracownik odszedł / pojazd sprzedano, lepiej oznacz go jako nieaktywny.")
        if QMessageBox.question(self, "Usuń", msg) != QMessageBox.Yes:
            return
        for r in owned:
            self.db.delete_record(r["id"])
        (self.db.delete_vehicle if self.vehicles else self.db.delete_employee)(rid)
        self.main.refresh_all()

    def export_card(self):
        rid = self._sel()
        if rid is None:
            QMessageBox.information(self, APP_NAME, "Zaznacz pozycję w tabeli.")
            return
        row = self._row(rid)
        recs = self._owned(self.db.records(), rid)
        order = [KIND_CONTRACT, KIND_MEDICAL, KIND_PERMIT, KIND_INSPECTION, KIND_PAYMENT]
        recs.sort(key=lambda r: (order.index(r["kind"]) if r["kind"] in order else 9, r["expiry_date"] or "9999"))
        if not recs:
            QMessageBox.information(self, APP_NAME, "Brak wpisów dla tej pozycji.")
            return
        name = row["registration"] if self.vehicles else f"{row['last_name']} {row['first_name']}".strip()
        title = ("Karta pojazdu – " if self.vehicles else "Karta pracownika – ") + name
        run_export(self, self.db, None, [], [r["id"] for r in recs], title)


# ----------------------------------------------------------------------------------------------
class MainWindow(QMainWindow):
    def __init__(self, db: Database, cfg: LocalConfig, start_hidden: bool = False):
        super().__init__()
        self.db, self.cfg = db, cfg
        self._really_quit = False
        self._restart_requested = False
        self._pending_refresh = False
        self._notified_ids: set[int] = set()
        self.setWindowTitle(f"{APP_NAME} {__version__}")
        self.setWindowIcon(app_icon())
        self.resize(1300, 740)

        self.tabs = QTabWidget()
        self.reminders = ReminderTab(self)
        self.record_tabs = {k: RecordTab(self, k) for k in
                            (KIND_INSPECTION, KIND_MEDICAL, KIND_PERMIT, KIND_CONTRACT, KIND_PAYMENT)}
        self.employees = PeopleTab(self, vehicles=False)
        self.vehicles = PeopleTab(self, vehicles=True)
        from .jobs_ui import JobsTab
        self.jobs = JobsTab(self)
        self.tabs.addTab(self.reminders, "🔔 Przypomnienia")
        self.tabs.addTab(self.jobs, "🏗 Zlecenia")
        for k, tab in self.record_tabs.items():
            self.tabs.addTab(tab, KINDS[k].tab)
        self.tabs.addTab(self.employees, "👷 Pracownicy")
        self.tabs.addTab(self.vehicles, "🚚 Pojazdy / urządzenia")
        central = QWidget()
        cl = QVBoxLayout(central)
        cl.setContentsMargins(6, 4, 6, 4)
        cl.addWidget(self._build_header())
        cl.addWidget(self.tabs, 1)
        self.setCentralWidget(central)
        self._build_menu()
        self._build_tray()

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.check_reminders)
        self._restart_timer()
        self.day_timer = QTimer(self)
        self.day_timer.timeout.connect(self._day_tick)
        self.day_timer.start(10 * 60 * 1000)
        self._today = date.today()
        # odświeżanie zmian wprowadzonych na innym komputerze
        self.sync_timer = QTimer(self)
        self.sync_timer.timeout.connect(self._sync_tick)
        self.sync_timer.start(15 * 1000)

        self.refresh_all()
        self.db_label = QLabel()
        self.statusBar().addPermanentWidget(self.db_label)
        self.db_label.setText(("🌐 Baza sieciowa: " if db.is_network else "💾 Baza: ") + str(db.data_dir))
        if not start_hidden:
            self.show()
            if cfg.get("startup_popup", True):
                QTimer.singleShot(400, lambda: self.check_reminders(popup=True))
        else:
            QTimer.singleShot(3000, self.check_reminders)

    def _build_header(self) -> QWidget:
        from PySide6.QtGui import QPixmap

        from .config import logo_path
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(4, 2, 4, 2)
        p = logo_path()
        if p:
            logo = QLabel()
            pm = QPixmap(str(p))
            logo.setPixmap(pm.scaledToHeight(52, Qt.SmoothTransformation))
            h.addWidget(logo)
        title = QLabel(f"<span style='font-size:18px; font-weight:600; color:#2f2f2f'>{APP_NAME}</span><br>"
                       "<span style='color:#666'>terminy · uprawnienia · umowy · przelewy · zlecenia</span>")
        title.setTextFormat(Qt.RichText)
        h.addSpacing(14)
        h.addWidget(title)
        h.addStretch(1)
        company = self.db.get_setting("company")
        if company:
            lbl = QLabel(f"<span style='color:#555'>{company}</span>")
            h.addWidget(lbl)
        return w

    # ---- menu
    def _build_menu(self):
        m = self.menuBar().addMenu("&Plik")
        for text, fn in (("Kopia zapasowa (ZIP)…", self.backup),
                         ("Otwórz folder danych", lambda: open_file(self.db.data_dir)),
                         (None, None),
                         ("Lokalizacja bazy danych / baza w sieci…", self.change_data_location),
                         ("Ustawienia…", self.settings), (None, None)):
            if text is None:
                m.addSeparator()
                continue
            a = QAction(text, self)
            a.triggered.connect(fn)
            m.addAction(a)
        a = QAction("Zakończ", self)
        a.setShortcut(QKeySequence("Ctrl+Q"))
        a.triggered.connect(self.quit_app)
        m.addAction(a)

        m = self.menuBar().addMenu("&Dodaj")
        for kind, tab in self.record_tabs.items():
            a = QAction(KINDS[kind].label + "…", self)
            a.triggered.connect(lambda _=False, t=tab: (self.tabs.setCurrentWidget(t), t.add()))
            m.addAction(a)
        a = QAction("Zlecenie…", self)
        a.triggered.connect(lambda: (self.tabs.setCurrentWidget(self.jobs), self.jobs.add()))
        m.addAction(a)
        m.addSeparator()
        a = QAction("Pracownik…", self)
        a.triggered.connect(self.employees.add)
        m.addAction(a)
        a = QAction("Pojazd / urządzenie…", self)
        a.triggered.connect(self.vehicles.add)
        m.addAction(a)

        m = self.menuBar().addMenu("P&rzypomnienia")
        a = QAction("Odśwież i sprawdź teraz", self)
        a.setShortcut(QKeySequence("F5"))
        a.triggered.connect(lambda: self.check_reminders(popup=True))
        m.addAction(a)

        m = self.menuBar().addMenu("Pomo&c")
        a = QAction("O programie", self)
        a.triggered.connect(lambda: QMessageBox.about(
            self, APP_NAME,
            f"<b>{APP_NAME}</b> {__version__}<br>Ewidencja terminów przeglądów pojazdów, badań lekarskich, "
            f"uprawnień, umów pracowników, przelewów oraz zleceń (materiały, dziennik prac).<br><br>Baza danych:<br>{self.db.data_dir}"))
        m.addAction(a)

    def _build_tray(self):
        self.tray = None
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        self.tray = QSystemTrayIcon(app_icon(), self)
        self.tray.setToolTip(APP_NAME)
        menu = QMenu(self)
        menu.addAction("Pokaż okno", self.show_window)
        menu.addAction("Sprawdź przypomnienia", lambda: self.check_reminders(popup=True))
        menu.addSeparator()
        menu.addAction("Zakończ", self.quit_app)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(
            lambda reason: self.show_window() if reason in (QSystemTrayIcon.Trigger,
                                                            QSystemTrayIcon.DoubleClick) else None)
        self.tray.messageClicked.connect(self.show_window)
        self.tray.show()

    def show_window(self):
        self.tabs.setCurrentWidget(self.reminders)
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def _restart_timer(self):
        self.timer.start(int(self.cfg.get("check_hours", 4) or 4) * 3600 * 1000)

    def _day_tick(self):
        if date.today() != self._today:
            self._today = date.today()
            self._notified_ids.clear()
            self.check_reminders()

    def _sync_tick(self):
        if self.db.changed_externally():
            self._pending_refresh = True
        if self._pending_refresh and QApplication.activeModalWidget() is None:
            self._pending_refresh = False
            self.check_reminders()
            self.statusBar().showMessage("Odświeżono – dane zmienione na innym komputerze.", 5000)

    # ---- logika
    def refresh_all(self):
        for t in [self.reminders, self.jobs, *self.record_tabs.values(), self.employees, self.vehicles]:
            t.reload()
        n = len(self.reminders.rows)
        self.tabs.setTabText(0, f"🔔 Przypomnienia ({n})" if n else "🔔 Przypomnienia")
        if self.tray:
            self.tray.setToolTip(f"{APP_NAME} – wymaga uwagi: {n}")

    def check_reminders(self, popup: bool = False):
        self.refresh_all()
        due = self.db.active_reminders()
        if not due:
            if popup and self.isVisible():
                self.statusBar().showMessage("Brak aktywnych przypomnień.", 5000)
            return
        lines = []
        for r in due[:15]:
            st = record_status(r)
            who = owner_text(r) or r["recipient"]
            extra = f", {fmt_amount(r['amount'])}" if r["kind"] == KIND_PAYMENT else ""
            lines.append(f"• {who}: {r['type']}{extra} – termin {fmt_date(r['expiry_date']) or '—'} ({st.label})")
        if len(due) > 15:
            lines.append(f"… oraz {len(due) - 15} innych")
        text = "\n".join(lines)
        if popup and self.isVisible():
            box = QMessageBox(self)
            box.setIcon(QMessageBox.Warning)
            box.setWindowTitle("Przypomnienia")
            box.setText(f"Terminy wymagające uwagi: {len(due)}")
            box.setInformativeText(text)
            show = box.addButton("Pokaż listę", QMessageBox.AcceptRole)
            box.addButton("Zamknij", QMessageBox.RejectRole)
            box.exec()
            if box.clickedButton() is show:
                self.tabs.setCurrentWidget(self.reminders)
        else:
            new = [r for r in due if r["id"] not in self._notified_ids]
            if new and self.tray:
                self.tray.showMessage(f"{APP_NAME}: {len(due)} terminów wymaga uwagi", text,
                                      QSystemTrayIcon.Warning, 20000)
            elif new:
                self.statusBar().showMessage(f"Terminy wymagające uwagi: {len(due)} – zobacz zakładkę Przypomnienia",
                                             15000)
        self._notified_ids.update(r["id"] for r in due)

    def settings(self):
        from .autostart import autostart_enabled, autostart_supported, set_autostart
        dlg = SettingsDialog(self, self.db, self.cfg, autostart_supported(), autostart_enabled())
        if dlg.exec():
            if autostart_supported():
                try:
                    set_autostart(dlg.autostart.isChecked())
                except OSError as e:
                    QMessageBox.warning(self, APP_NAME, f"Nie udało się zmienić autostartu:\n{e}")
            self._restart_timer()
            self.refresh_all()
            if dlg.change_location_requested:
                self.change_data_location()

    def change_data_location(self):
        QMessageBox.information(
            self, "Baza danych w sieci",
            "Aby korzystać z jednej bazy na kilku komputerach:\n\n"
            "1. Na serwerze / jednym z komputerów utwórz folder i udostępnij go w sieci z prawem zapisu "
            "(np. \\\\SERWER\\Ewidencja lub dysk sieciowy Z:\\Ewidencja).\n"
            "2. Na pierwszym komputerze wskaż ten folder i skopiuj do niego obecne dane.\n"
            "3. Na drugim komputerze wskaż ten sam folder – program połączy się z istniejącą bazą.\n\n"
            "Wskazówka: zamiast litery dysku bezpieczniej wpisać ścieżkę \\\\SERWER\\folder.")
        target = QFileDialog.getExistingDirectory(self, "Wybierz folder bazy danych (lokalny lub sieciowy)",
                                                  str(self.db.data_dir))
        if not target:
            return
        target_p = Path(target)
        try:
            if target_p.resolve() == self.db.data_dir.resolve():
                return
        except OSError:
            pass
        if (target_p / DB_NAME).exists():
            if QMessageBox.question(
                    self, APP_NAME, f"W folderze\n{target}\nznajduje się już baza danych.\n\n"
                    "Połączyć się z nią? (Obecne dane pozostaną nienaruszone w dotychczasowym folderze.)"
            ) != QMessageBox.Yes:
                return
        else:
            ans = QMessageBox.question(
                self, APP_NAME, f"Folder\n{target}\nnie zawiera bazy.\n\n"
                "Tak – skopiuj tam obecne dane (baza + skany)\nNie – utwórz tam nową, pustą bazę",
                QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel)
            if ans == QMessageBox.Cancel:
                return
            if ans == QMessageBox.Yes:
                QApplication.setOverrideCursor(Qt.WaitCursor)
                try:
                    self.db.copy_to(target_p)
                except Exception as e:
                    QApplication.restoreOverrideCursor()
                    QMessageBox.critical(self, APP_NAME, f"Nie udało się skopiować danych:\n{e}")
                    return
                QApplication.restoreOverrideCursor()
        self.cfg.set("data_dir", str(target_p))
        QMessageBox.information(self, APP_NAME, "Program zostanie uruchomiony ponownie z nową lokalizacją bazy.")
        self.restart()

    def restart(self):
        self._restart_requested = True
        self.quit_app()

    def backup(self):
        name = f"ewidencja_kopia_{date.today().isoformat()}.zip"
        path, _ = QFileDialog.getSaveFileName(self, "Kopia zapasowa", str(Path.home() / name), "ZIP (*.zip)")
        if path:
            try:
                self.db.backup(path)
                QMessageBox.information(self, APP_NAME, f"Zapisano kopię:\n{path}\n\n"
                                        "Aby odtworzyć dane, rozpakuj archiwum do folderu bazy "
                                        f"({self.db.data_dir}) przy zamkniętym programie na wszystkich komputerach.")
            except Exception as e:
                QMessageBox.critical(self, APP_NAME, f"Błąd kopii zapasowej:\n{e}")

    def closeEvent(self, event):
        if not self._really_quit and self.tray and self.cfg.get("close_to_tray", True):
            event.ignore()
            self.hide()
            if not self.cfg.get("tray_hint_shown"):
                self.tray.showMessage(APP_NAME, "Program działa w tle i będzie przypominał o terminach. "
                                      "Aby zakończyć, kliknij prawym przyciskiem ikonę w zasobniku.",
                                      QSystemTrayIcon.Information, 8000)
                self.cfg.set("tray_hint_shown", True)
            return
        event.accept()
        QApplication.quit()

    def quit_app(self):
        self._really_quit = True
        if self.tray:
            self.tray.hide()
        self.close()
        QApplication.quit()


def restart_process():
    """Uruchamia program ponownie (po zmianie lokalizacji bazy)."""
    if getattr(sys, "frozen", False):
        QProcess.startDetached(sys.executable, ["--restart"])
    else:
        QProcess.startDetached(sys.executable, ["-m", "ewidencja", "--restart"],
                               str(Path(__file__).resolve().parent.parent))
