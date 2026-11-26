"""Pomocnicze widżety."""
from __future__ import annotations

from datetime import date

from PySide6.QtCore import QDate, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap, QFont
from PySide6.QtWidgets import QCheckBox, QDateEdit, QHBoxLayout, QWidget

STATUS_QCOLORS = {
    "expired": QColor("#f8d7da"),
    "due": QColor("#fff3cd"),
    "ok": QColor("#d4edda"),
    "none": QColor("#e2e3e5"),
    "archived": QColor("#eeeeee"),
    "open": QColor("#e7f1ff"),
    "paid": QColor("#eef7ee"),
}


def qdate_to_iso(d: QDate) -> str:
    return date(d.year(), d.month(), d.day()).isoformat()


def iso_to_qdate(s: str | None) -> QDate | None:
    if not s:
        return None
    d = QDate.fromString(s, "yyyy-MM-dd")
    return d if d.isValid() else None


class DateEdit(QDateEdit):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setCalendarPopup(True)
        self.setDisplayFormat("dd.MM.yyyy")
        self.setDate(QDate.currentDate())
        self.setMinimumWidth(125)


class OptionalDate(QWidget):
    """Pole daty z przełącznikiem włącz/wyłącz."""
    changed = Signal()

    def __init__(self, check_text: str, parent=None, checked: bool = True):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.check = QCheckBox(check_text)
        self.edit = DateEdit()
        lay.addWidget(self.check)
        lay.addWidget(self.edit)
        lay.addStretch(1)
        self.check.setChecked(checked)
        self.edit.setEnabled(checked)
        self.check.toggled.connect(self.edit.setEnabled)
        self.check.toggled.connect(lambda *_: self.changed.emit())
        self.edit.dateChanged.connect(lambda *_: self.changed.emit())

    def value(self) -> str | None:
        return qdate_to_iso(self.edit.date()) if self.check.isChecked() else None

    def set_value(self, iso: str | None) -> None:
        d = iso_to_qdate(iso)
        self.check.setChecked(d is not None)
        if d is not None:
            self.edit.setDate(d)


def app_icon() -> QIcon:
    pm = QPixmap(64, 64)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setBrush(QColor("#2f4f6f"))
    p.setPen(Qt.NoPen)
    p.drawRoundedRect(4, 8, 56, 52, 8, 8)
    p.setBrush(QColor("#ffffff"))
    p.drawRect(10, 22, 44, 32)
    p.setBrush(QColor("#d9534f"))
    p.drawRect(4, 8, 56, 12)
    p.setPen(QColor("#2f4f6f"))
    f = QFont("Arial", 16, QFont.Bold)
    p.setFont(f)
    p.drawText(10, 22, 44, 32, Qt.AlignCenter, "✓")
    p.end()
    return QIcon(pm)
