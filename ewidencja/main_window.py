"""Główne okno aplikacji."""
from __future__ import annotations

from datetime import date
from pathlib import Path

from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QCheckBox, QComboBox, QFileDialog, QHBoxLayout,
                               QHeaderView, QLabel, QLineEdit, QMainWindow, QMenu, QMessageBox, QPushButton,
                               QSystemTrayIcon, QTableWidget, QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget)

from . import APP_NAME, __version__
from .db import (KIND_INSPECTION, KIND_LABELS, KIND_MEDICAL, KIND_PERMIT, Database, fmt_date, record_status,
                 reminder_active, reminder_start)
from .dialogs import (EmployeeDialog, ExportDialog, RecordDialog, SettingsDialog, SnoozeDialog, VehicleDialog)
from .pdf_export import export_pdf
from .widgets import STATUS_QCOLORS, app_icon

STATUS_FILTERS = [("Wszystkie", None), ("Przeterminowane", "expired"), ("Do odnowienia", "due"),
                  ("Ważne", "ok"), ("Bezterminowe", "none")]


def _item(text, sort_key=None) -> QTableWidgetItem:
    it = SortItem(str(text if text is not None else ""))
    it.sort_key = sort_key
    it.setFlags(it.flags() & ~Qt.ItemIsEditable)
    return it


class SortItem(QTableWidgetItem):
    sort_key = None

    def __lt__(self, other):
        a, b = self.sort_key, getattr(other, "sort_key", None)
        if a is not None and b is not None:
            return a < b
        return self.text().lower() < other.text().lower()


# ----------------------------------------------------------------------------------------------
class RecordTab(QWidget):
    """Lista wpisów jednego rodzaju (przeglądy / badania / uprawnienia) lub wszystkich."""

    def __init__(self, main: "MainWindow", kind: str | None):
        super().__init__()
        self.main, self.db, self.kind = main, main.db, kind
        v = QVBoxLayout(self)

        bar = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Szukaj (nazwisko, rodzaj, numer, uwagi…)")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.apply_filter)
        bar.addWidget(self.search, 2)
        self.owner_filter = QComboBox()
        self.owner_filter.currentIndexChanged.connect(self.apply_filter)
        bar.addWidget(self.owner_filter, 1)
        self.status_filter = QComboBox()
        for label, code in STATUS_FILTERS:
            self.status_filter.addItem(label, code)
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
        self.table.setAlternatingRowColors(False)
        self.table.doubleClicked.connect(lambda *_: self.edit())
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._context_menu)
        v.addWidget(self.table, 1)

        btns = QHBoxLayout()
        if kind:
            self._btn(btns, "➕ Dodaj", self.add)
        self._btn(btns, "✏️ Edytuj", self.edit)
        self._btn(btns, "🔄 Odnów", self.renew)
        self._btn(btns, "⏰ Odłóż przypomnienie", self.snooze)
        self._btn(btns, "🗑 Usuń", self.delete)
        btns.addStretch(1)
        self.counter = QLabel()
        btns.addWidget(self.counter)
        self._btn(btns, "📄 Eksport do PDF…", self.export)
        v.addLayout(btns)

        if kind == KIND_INSPECTION:
            self.columns = ["Pojazd", "Rodzaj", "Szczegóły", "Nr dokumentu", "Wystawca", "Data wykonania",
                            "Ważne do", "Status", "Przypomnienie od", "Skany", "Uwagi"]
        elif kind == KIND_MEDICAL:
            self.columns = ["Pracownik", "Stanowisko", "Rodzaj badania", "Orzeczenie", "Nr", "Wystawca",
                            "Data badania", "Ważne do", "Status", "Przypomnienie od", "Skany", "Uwagi"]
        elif kind == KIND_PERMIT:
            self.columns = ["Pracownik", "Stanowisko", "Uprawnienie", "Kategoria / zakres", "Nr dokumentu",
                            "Wystawca", "Data wydania", "Ważne do", "Status", "Przypomnienie od", "Skany",
                            "Uwagi"]
        else:
            self.columns = ["Rodzaj", "Dotyczy", "Nazwa", "Nr dokumentu", "Ważne do", "Status",
                            "Przypomnienie od", "Skany"]
        self.table.setColumnCount(len(self.columns))
        self.table.setHorizontalHeaderLabels(self.columns)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(QHeaderView.Interactive)
        hh.setStretchLastSection(True)
        self.rows = []
        self.reload()

    def _btn(self, lay, text, fn):
        b = QPushButton(text)
        b.clicked.connect(fn)
        lay.addWidget(b)
        return b

    def _context_menu(self, pos):
        m = QMenu(self)
        for text, fn in (("Edytuj", self.edit), ("Odnów", self.renew), ("Odłóż przypomnienie", self.snooze),
                         ("Eksport zaznaczonych do PDF…", self.export), ("Usuń", self.delete)):
            m.addAction(text, fn)
        m.exec(self.table.viewport().mapToGlobal(pos))

    # ---- dane
    def reload(self):
        self.rows = self.db.records(self.kind, include_archived=self.show_archived.isChecked())
        # filtr podmiotów
        cur = self.owner_filter.currentData()
        self.owner_filter.blockSignals(True)
        self.owner_filter.clear()
        if self.kind == KIND_INSPECTION:
            self.owner_filter.addItem("Wszystkie pojazdy", None)
            for veh in self.db.vehicles():
                self.owner_filter.addItem(veh["registration"], ("v", veh["id"]))
        else:
            self.owner_filter.addItem("Wszyscy pracownicy", None)
            for e in self.db.employees():
                self.owner_filter.addItem(f"{e['last_name']} {e['first_name']}".strip(), ("e", e["id"]))
        idx = self.owner_filter.findData(cur)
        self.owner_filter.setCurrentIndex(max(idx, 0))
        self.owner_filter.blockSignals(False)
        self._fill_table()

    def _row_values(self, r):
        st = record_status(r)
        exp = r["expiry_date"]
        rs = reminder_start(r) if r["remind_enabled"] else None
        remind = fmt_date(rs) if rs else ("wył." if not r["remind_enabled"] else "")
        if r["snooze_until"] and reminder_active({**dict(r), "snooze_until": None}):
            remind += f" (odłożone do {fmt_date(r['snooze_until'])})"
        exp_cell = (fmt_date(exp) or "bezterminowo", exp or "9999")
        status_cell = (st.label, (st.days_left if st.days_left is not None else 10 ** 6))
        remind_cell = (remind, rs.isoformat() if rs else "9999")
        att = (str(r["attachment_count"] or "") , r["attachment_count"])
        if self.kind == KIND_INSPECTION:
            return [r["vehicle_name"], r["type"], r["category"], r["number"], r["issuer"],
                    (fmt_date(r["issue_date"]), r["issue_date"] or ""), exp_cell, status_cell, remind_cell, att,
                    r["notes"]]
        if self.kind in (KIND_MEDICAL, KIND_PERMIT):
            return [r["employee_name"], r["employee_position"], r["type"], r["category"], r["number"],
                    r["issuer"], (fmt_date(r["issue_date"]), r["issue_date"] or ""), exp_cell, status_cell,
                    remind_cell, att, r["notes"]]
        return [KIND_LABELS[r["kind"]], r["employee_name"] or r["vehicle_name"], r["type"], r["number"],
                exp_cell, status_cell, remind_cell, att]

    def _fill_table(self):
        self.table.setSortingEnabled(False)
        self.table.setRowCount(len(self.rows))
        for i, r in enumerate(self.rows):
            color = STATUS_QCOLORS.get(record_status(r).code)
            for j, val in enumerate(self._row_values(r)):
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
        owner = self.owner_filter.currentData()
        code = self.status_filter.currentData()
        by_id = {r["id"]: r for r in self.rows}
        visible = 0
        for i in range(self.table.rowCount()):
            rid = self.table.item(i, 0).data(Qt.UserRole)
            r = by_id[rid]
            ok = True
            if owner:
                ok = (r["vehicle_id"] if owner[0] == "v" else r["employee_id"]) == owner[1]
            if ok and code:
                ok = record_status(r).code == code
            if ok and text:
                hay = " ".join(str(r[k] or "") for k in ("employee_name", "vehicle_name", "type", "category",
                                                           "number", "issuer", "notes")).lower()
                ok = text in hay
            self.table.setRowHidden(i, not ok)
            visible += ok
        self.counter.setText(f"Pozycji: {visible}  ")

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

    # ---- akcje
    def add(self):
        if RecordDialog(self, self.db, self.kind).exec():
            self.main.refresh_all()

    def edit(self):
        rid = self._one()
        if rid is None:
            return
        rec = self.db.record(rid)
        if RecordDialog(self, self.db, rec["kind"], rec_id=rid).exec():
            self.main.refresh_all()

    def renew(self):
        rid = self._one()
        if rid is None:
            return
        rec = self.db.record(rid)
        if RecordDialog(self, self.db, rec["kind"], renew_from=rid).exec():
            self.main.refresh_all()

    def snooze(self):
        ids = self.selected_ids()
        if not ids:
            QMessageBox.information(self, APP_NAME, "Zaznacz wpis w tabeli.")
            return
        dlg = SnoozeDialog(self)
        if dlg.exec():
            for rid in ids:
                self.db.set_snooze(rid, dlg.until())
            self.main.refresh_all()

    def delete(self):
        ids = self.selected_ids()
        if not ids:
            return
        if QMessageBox.question(self, "Usuń", f"Usunąć trwale zaznaczone wpisy ({len(ids)}) wraz ze skanami?\n"
                                "Wskazówka: zamiast usuwać możesz użyć „Odnów” – stary wpis trafi do archiwum."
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
        title = {KIND_INSPECTION: "Ewidencja przeglądów pojazdów", KIND_MEDICAL: "Ewidencja badań lekarskich",
                 KIND_PERMIT: "Ewidencja uprawnień"}.get(self.kind, "Zestawienie terminów")
        if self.owner_filter.currentData():
            title += f" – {self.owner_filter.currentText()}"
        dlg = ExportDialog(self, self.kind, len(sel), len(vis), title)
        if not dlg.exec():
            return
        ids = sel if dlg.only_selected.isChecked() else vis
        default_name = "".join(c if c.isalnum() or c in " -_" else "_" for c in dlg.title.text()).strip()
        path, _ = QFileDialog.getSaveFileName(self, "Zapisz PDF",
                                              str(Path.home() / f"{default_name or 'eksport'}.pdf"),
                                              "PDF (*.pdf)")
        if not path:
            return
        if not path.lower().endswith(".pdf"):
            path += ".pdf"
        records = [self.db.record(i) for i in ids]
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            export_pdf(path, records, dlg.fields(), db=self.db, title=dlg.title.text().strip() or "Zestawienie",
                       layout="cards" if dlg.layout_cards.isChecked() else "table",
                       include_scans=dlg.include_scans.isChecked(), company=self.db.get_setting("company"),
                       landscape_mode=True if dlg.landscape.isChecked() else None,
                       color_status=dlg.color_status.isChecked())
        except Exception as e:
            QApplication.restoreOverrideCursor()
            QMessageBox.critical(self, "Błąd eksportu", f"Nie udało się utworzyć PDF:\n{e}")
            return
        QApplication.restoreOverrideCursor()
        if QMessageBox.question(self, "Eksport", f"Zapisano:\n{path}\n\nOtworzyć plik?") == QMessageBox.Yes:
            from .dialogs import open_file
            open_file(Path(path))


# ----------------------------------------------------------------------------------------------
class ReminderTab(RecordTab):
    """Pulpit – wpisy z aktywnym przypomnieniem lub przeterminowane."""

    def __init__(self, main):
        self.header = QLabel()
        super().__init__(main, None)
        self.header.setWordWrap(True)
        self.header.setStyleSheet("font-size:14px; padding:6px;")
        self.layout().insertWidget(0, self.header)
        self.show_archived.setVisible(False)
        self.status_filter.setVisible(False)

    def reload(self):
        all_rows = self.db.records()
        today = date.today()
        self.rows = [r for r in all_rows if reminder_active(r, today) or record_status(r, today).code == "expired"]
        self.owner_filter.blockSignals(True)
        self.owner_filter.clear()
        self.owner_filter.addItem("Wszystko", None)
        self.owner_filter.blockSignals(False)
        self.owner_filter.setVisible(False)
        exp = sum(record_status(r).code == "expired" for r in all_rows)
        due = sum(record_status(r).code == "due" for r in all_rows)
        active = len([r for r in all_rows if reminder_active(r, today)])
        self.header.setText(
            f"<b>Dziś: {today.strftime('%d.%m.%Y')}</b> &nbsp;|&nbsp; "
            f"<span style='color:#b02a37'>Przeterminowane: <b>{exp}</b></span> &nbsp;|&nbsp; "
            f"<span style='color:#997404'>Do odnowienia: <b>{due}</b></span> &nbsp;|&nbsp; "
            f"Aktywne przypomnienia: <b>{active}</b> &nbsp;|&nbsp; Wszystkich wpisów: {len(all_rows)}")
        self._fill_table()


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
        v.addLayout(h)
        if vehicles:
            self.cols = ["Nr rejestracyjny", "Marka i model", "VIN / nr fabr.", "Rok", "Aktywny",
                         "Przeglądy", "Najbliższy termin", "Uwagi"]
        else:
            self.cols = ["Nazwisko", "Imię", "Stanowisko", "Dział", "Aktywny", "Badania", "Uprawnienia",
                         "Najbliższy termin", "Uwagi"]
        self.table.setColumnCount(len(self.cols))
        self.table.setHorizontalHeaderLabels(self.cols)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.reload()

    def reload(self):
        recs = self.db.records()
        rows = self.db.vehicles() if self.vehicles else self.db.employees()
        self.table.setSortingEnabled(False)
        self.table.setRowCount(len(rows))
        for i, row in enumerate(rows):
            if self.vehicles:
                mine = [r for r in recs if r["vehicle_id"] == row["id"]]
                vals = [row["registration"], row["make_model"], row["vin"], row["year"]]
            else:
                mine = [r for r in recs if r["employee_id"] == row["id"]]
                vals = [row["last_name"], row["first_name"], row["position"], row["department"]]
            vals.append("tak" if row["active"] else "nie")
            if self.vehicles:
                vals.append(str(len(mine)))
            else:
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
        self._filter()

    def _filter(self, *_):
        t = self.search.text().lower()
        for i in range(self.table.rowCount()):
            txt = " ".join(self.table.item(i, j).text() for j in range(self.table.columnCount())).lower()
            self.table.setRowHidden(i, t not in txt)

    def _sel(self):
        r = self.table.currentRow()
        return self.table.item(r, 0).data(Qt.UserRole) if r >= 0 else None

    def add(self):
        dlg = VehicleDialog(self) if self.vehicles else EmployeeDialog(self)
        if dlg.exec():
            (self.db.save_vehicle if self.vehicles else self.db.save_employee)(dlg.data())
            self.main.refresh_all()

    def edit(self):
        rid = self._sel()
        if rid is None:
            return
        rows = self.db.vehicles() if self.vehicles else self.db.employees()
        row = next(r for r in rows if r["id"] == rid)
        dlg = VehicleDialog(self, row) if self.vehicles else EmployeeDialog(self, row)
        if dlg.exec():
            (self.db.save_vehicle if self.vehicles else self.db.save_employee)(dlg.data(), rid)
            self.main.refresh_all()

    def delete(self):
        rid = self._sel()
        if rid is None:
            return
        n = len([r for r in self.db.records(include_archived=True)
                 if (r["vehicle_id"] if self.vehicles else r["employee_id"]) == rid])
        msg = "Usunąć zaznaczoną pozycję?"
        if n:
            msg += (f"\n\nUWAGA: jest powiązana z {n} wpisami, które również zostaną usunięte (razem ze skanami)."
                    "\nJeśli pracownik odszedł / pojazd sprzedano, lepiej oznacz go jako nieaktywny.")
        if QMessageBox.question(self, "Usuń", msg) != QMessageBox.Yes:
            return
        for r in self.db.records(include_archived=True):
            if (r["vehicle_id"] if self.vehicles else r["employee_id"]) == rid:
                self.db.delete_record(r["id"])
        (self.db.delete_vehicle if self.vehicles else self.db.delete_employee)(rid)
        self.main.refresh_all()


# ----------------------------------------------------------------------------------------------
class MainWindow(QMainWindow):
    def __init__(self, db: Database, start_hidden: bool = False):
        super().__init__()
        self.db = db
        self._really_quit = False
        self._notified_ids: set[int] = set()
        self.setWindowTitle(f"{APP_NAME} {__version__}")
        self.setWindowIcon(app_icon())
        self.resize(1250, 720)

        self.tabs = QTabWidget()
        self.reminders = ReminderTab(self)
        self.inspections = RecordTab(self, KIND_INSPECTION)
        self.medical = RecordTab(self, KIND_MEDICAL)
        self.permits = RecordTab(self, KIND_PERMIT)
        self.employees = PeopleTab(self, vehicles=False)
        self.vehicles = PeopleTab(self, vehicles=True)
        self.tabs.addTab(self.reminders, "🔔 Przypomnienia")
        self.tabs.addTab(self.inspections, "🚗 Przeglądy pojazdów")
        self.tabs.addTab(self.medical, "🩺 Badania lekarskie")
        self.tabs.addTab(self.permits, "🎓 Uprawnienia")
        self.tabs.addTab(self.employees, "👷 Pracownicy")
        self.tabs.addTab(self.vehicles, "🚚 Pojazdy / urządzenia")
        self.setCentralWidget(self.tabs)
        self._build_menu()
        self._build_tray()

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.check_reminders)
        self._restart_timer()
        # odświeżenie statusów po północy
        self.day_timer = QTimer(self)
        self.day_timer.timeout.connect(self._day_tick)
        self.day_timer.start(10 * 60 * 1000)
        self._today = date.today()

        self.refresh_all()
        self.statusBar().showMessage(f"Dane: {db.data_dir}")
        if not start_hidden:
            self.show()
            if db.get_setting("startup_popup", "1") == "1":
                QTimer.singleShot(400, lambda: self.check_reminders(popup=True))
        else:
            QTimer.singleShot(3000, self.check_reminders)

    # ---- menu
    def _build_menu(self):
        m = self.menuBar().addMenu("&Plik")
        a = QAction("Kopia zapasowa (ZIP)…", self)
        a.triggered.connect(self.backup)
        m.addAction(a)
        a = QAction("Otwórz folder danych", self)
        a.triggered.connect(lambda: __import__("ewidencja.dialogs", fromlist=["open_file"]).open_file(self.db.data_dir))
        m.addAction(a)
        m.addSeparator()
        a = QAction("Ustawienia…", self)
        a.triggered.connect(self.settings)
        m.addAction(a)
        m.addSeparator()
        a = QAction("Zakończ", self)
        a.setShortcut(QKeySequence("Ctrl+Q"))
        a.triggered.connect(self.quit_app)
        m.addAction(a)

        m = self.menuBar().addMenu("&Dodaj")
        for kind, tab in ((KIND_INSPECTION, self.inspections), (KIND_MEDICAL, self.medical),
                          (KIND_PERMIT, self.permits)):
            a = QAction(KIND_LABELS[kind] + "…", self)
            a.triggered.connect(lambda _=False, t=tab: (self.tabs.setCurrentWidget(t), t.add()))
            m.addAction(a)
        m.addSeparator()
        a = QAction("Pracownik…", self)
        a.triggered.connect(self.employees.add)
        m.addAction(a)
        a = QAction("Pojazd / urządzenie…", self)
        a.triggered.connect(self.vehicles.add)
        m.addAction(a)

        m = self.menuBar().addMenu("P&rzypomnienia")
        a = QAction("Sprawdź teraz", self)
        a.setShortcut(QKeySequence("F5"))
        a.triggered.connect(lambda: (self.refresh_all(), self.check_reminders(popup=True)))
        m.addAction(a)

        m = self.menuBar().addMenu("Pomo&c")
        a = QAction("O programie", self)
        a.triggered.connect(lambda: QMessageBox.about(
            self, APP_NAME,
            f"<b>{APP_NAME}</b> {__version__}<br>Ewidencja terminów przeglądów pojazdów, badań lekarskich "
            f"i uprawnień pracowników.<br><br>Folder danych:<br>{self.db.data_dir}"))
        m.addAction(a)

    def _build_tray(self):
        self.tray = None
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        self.tray = QSystemTrayIcon(app_icon(), self)
        self.tray.setToolTip(APP_NAME)
        menu = QMenu()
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
        hours = int(self.db.get_setting("check_hours", "4") or 4)
        self.timer.start(hours * 3600 * 1000)

    def _day_tick(self):
        if date.today() != self._today:
            self._today = date.today()
            self._notified_ids.clear()
            self.refresh_all()
            self.check_reminders()

    # ---- logika
    def refresh_all(self):
        for t in (self.reminders, self.inspections, self.medical, self.permits, self.employees, self.vehicles):
            t.reload()
        n = len(self.reminders.rows)
        self.tabs.setTabText(0, f"🔔 Przypomnienia ({n})" if n else "🔔 Przypomnienia")
        if self.tray:
            self.tray.setToolTip(f"{APP_NAME} – do odnowienia / po terminie: {n}")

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
            who = r["employee_name"] or r["vehicle_name"] or ""
            lines.append(f"• {who}: {r['type']} – do {fmt_date(r['expiry_date']) or '—'} ({st.label})")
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
                self.show_window()
                QMessageBox.warning(self, "Przypomnienia", text)
        self._notified_ids.update(r["id"] for r in due)

    def settings(self):
        from .autostart import autostart_enabled, autostart_supported, set_autostart
        dlg = SettingsDialog(self, self.db, autostart_supported(), autostart_enabled())
        if dlg.exec():
            if autostart_supported():
                try:
                    set_autostart(dlg.autostart.isChecked())
                except OSError as e:
                    QMessageBox.warning(self, APP_NAME, f"Nie udało się zmienić autostartu:\n{e}")
            self._restart_timer()
            self.refresh_all()

    def backup(self):
        name = f"ewidencja_kopia_{date.today().isoformat()}.zip"
        path, _ = QFileDialog.getSaveFileName(self, "Kopia zapasowa", str(Path.home() / name), "ZIP (*.zip)")
        if path:
            try:
                self.db.backup(path)
                QMessageBox.information(self, APP_NAME, f"Zapisano kopię:\n{path}\n\n"
                                        "Aby odtworzyć dane, rozpakuj archiwum do folderu danych "
                                        f"({self.db.data_dir}) przy zamkniętym programie.")
            except Exception as e:
                QMessageBox.critical(self, APP_NAME, f"Błąd kopii zapasowej:\n{e}")

    def closeEvent(self, event):
        if not self._really_quit and self.tray and self.db.get_setting("close_to_tray", "1") == "1":
            event.ignore()
            self.hide()
            if self.db.get_setting("tray_hint_shown") != "1":
                self.tray.showMessage(APP_NAME, "Program działa w tle i będzie przypominał o terminach. "
                                      "Aby zakończyć, kliknij prawym przyciskiem ikonę w zasobniku.",
                                      QSystemTrayIcon.Information, 8000)
                self.db.set_setting("tray_hint_shown", "1")
            return
        event.accept()
        QApplication.quit()

    def quit_app(self):
        self._really_quit = True
        if self.tray:
            self.tray.hide()
        self.close()
        QApplication.quit()
