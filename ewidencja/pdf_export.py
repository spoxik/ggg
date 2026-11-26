"""Eksport wybranych wpisów do PDF (reportlab) z opcjonalnym dołączeniem skanów."""
from __future__ import annotations

import io
import os
from datetime import date, datetime
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (Image, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table,
                                TableStyle)

from .db import KIND_LABELS, fmt_date, record_status

IMAGE_EXT = {".jpg", ".jpeg", ".png", ".bmp", ".gif", ".tif", ".tiff", ".webp"}

# (klucz, etykieta, funkcja zwracająca tekst)
FIELDS = [
    ("kind", "Rodzaj", lambda r: KIND_LABELS.get(r["kind"], r["kind"])),
    ("employee", "Pracownik", lambda r: r["employee_name"] or ""),
    ("position", "Stanowisko", lambda r: r["employee_position"] or ""),
    ("department", "Dział", lambda r: r["employee_department"] or ""),
    ("vehicle", "Pojazd", lambda r: r["vehicle_name"] or ""),
    ("type", "Rodzaj / nazwa", lambda r: r["type"]),
    ("category", "Kategoria / zakres", lambda r: r["category"]),
    ("number", "Numer dokumentu", lambda r: r["number"]),
    ("issuer", "Wystawca", lambda r: r["issuer"]),
    ("issue_date", "Data wydania / wykonania", lambda r: fmt_date(r["issue_date"])),
    ("expiry_date", "Ważne do", lambda r: fmt_date(r["expiry_date"]) or "bezterminowo"),
    ("status", "Status", lambda r: record_status(r).label),
    ("reminder", "Przypomnienie", lambda r: _reminder_text(r)),
    ("notes", "Uwagi", lambda r: r["notes"]),
    ("attachments", "Liczba skanów", lambda r: str(r["attachment_count"])),
]
FIELD_LABELS = {k: lbl for k, lbl, _ in FIELDS}
FIELD_GETTERS = {k: g for k, _, g in FIELDS}

DEFAULT_FIELDS = {
    "przeglad": ["vehicle", "type", "number", "issuer", "issue_date", "expiry_date", "status"],
    "badanie": ["employee", "position", "type", "issuer", "issue_date", "expiry_date", "status"],
    "uprawnienie": ["employee", "type", "category", "number", "issuer", "issue_date", "expiry_date", "status"],
}


def _reminder_text(r) -> str:
    if not r["remind_enabled"]:
        return "wyłączone"
    if r["remind_date"]:
        return f"od {fmt_date(r['remind_date'])}"
    return f"{r['remind_days']} dni przed"


_FONT_CACHE: tuple[str, str] | None = None


def _fonts() -> tuple[str, str]:
    """Rejestruje czcionkę TTF z polskimi znakami."""
    global _FONT_CACHE
    if _FONT_CACHE:
        return _FONT_CACHE
    windir = os.environ.get("WINDIR", r"C:\Windows")
    candidates = [
        (Path(windir) / "Fonts" / "arial.ttf", Path(windir) / "Fonts" / "arialbd.ttf"),
        (Path(windir) / "Fonts" / "calibri.ttf", Path(windir) / "Fonts" / "calibrib.ttf"),
        (Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
         Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")),
        (Path("/Library/Fonts/Arial.ttf"), Path("/Library/Fonts/Arial Bold.ttf")),
    ]
    for regular, bold in candidates:
        if regular.exists():
            try:
                pdfmetrics.registerFont(TTFont("AppFont", str(regular)))
                pdfmetrics.registerFont(TTFont("AppFont-Bold", str(bold if bold.exists() else regular)))
                _FONT_CACHE = ("AppFont", "AppFont-Bold")
                return _FONT_CACHE
            except Exception:
                continue
    _FONT_CACHE = ("Helvetica", "Helvetica-Bold")
    return _FONT_CACHE


STATUS_COLORS = {
    "expired": colors.HexColor("#f8d7da"),
    "due": colors.HexColor("#fff3cd"),
    "ok": colors.HexColor("#d4edda"),
    "none": colors.HexColor("#e2e3e5"),
    "archived": colors.HexColor("#e2e3e5"),
}


def export_pdf(path: str, records, fields: list[str], *, db=None, title: str = "Zestawienie",
               layout: str = "table", include_scans: bool = False, company: str = "",
               landscape_mode: bool | None = None, color_status: bool = True) -> None:
    """layout: 'table' – tabela zbiorcza, 'cards' – osobna karta dla każdego wpisu."""
    font, font_bold = _fonts()
    styles = getSampleStyleSheet()
    s_title = ParagraphStyle("t", parent=styles["Title"], fontName=font_bold, fontSize=16, spaceAfter=4)
    s_sub = ParagraphStyle("s", parent=styles["Normal"], fontName=font, fontSize=9, textColor=colors.grey)
    s_cell = ParagraphStyle("c", parent=styles["Normal"], fontName=font, fontSize=8.5, leading=10.5,
                            alignment=TA_LEFT)
    s_head = ParagraphStyle("h", parent=s_cell, fontName=font_bold, textColor=colors.white)
    s_h2 = ParagraphStyle("h2", parent=styles["Heading2"], fontName=font_bold, fontSize=13)
    s_lbl = ParagraphStyle("l", parent=s_cell, fontName=font_bold, fontSize=9.5, leading=12)
    s_val = ParagraphStyle("v", parent=s_cell, fontSize=9.5, leading=12)

    if landscape_mode is None:
        landscape_mode = layout == "table" and len(fields) > 6
    pagesize = landscape(A4) if landscape_mode else A4

    def esc(t) -> str:
        t = "" if t is None else str(t)
        return t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("\n", "<br/>")

    def on_page(canvas, doc):
        canvas.saveState()
        canvas.setFont(font, 7.5)
        canvas.setFillColor(colors.grey)
        w, _ = pagesize
        canvas.drawString(15 * mm, 8 * mm, f"Wygenerowano: {datetime.now().strftime('%d.%m.%Y %H:%M')}")
        canvas.drawRightString(w - 15 * mm, 8 * mm, f"Strona {doc.page}")
        canvas.restoreState()

    doc = SimpleDocTemplate(path, pagesize=pagesize, leftMargin=15 * mm, rightMargin=15 * mm,
                            topMargin=15 * mm, bottomMargin=15 * mm, title=title)
    usable_w = pagesize[0] - 30 * mm
    story = [Paragraph(esc(title), s_title)]
    sub = f"Stan na dzień {date.today().strftime('%d.%m.%Y')} · liczba pozycji: {len(records)}"
    if company:
        sub = esc(company) + " · " + sub
    story += [Paragraph(sub, s_sub), Spacer(1, 6 * mm)]

    pdf_scans: list[tuple[str, Path]] = []

    if layout == "table":
        header = [Paragraph("Lp.", s_head)] + [Paragraph(esc(FIELD_LABELS[f]), s_head) for f in fields]
        data = [header]
        for i, r in enumerate(records, 1):
            data.append([Paragraph(str(i), s_cell)] +
                        [Paragraph(esc(FIELD_GETTERS[f](r)), s_cell) for f in fields])
        lp_w = 11 * mm
        wmap = {"notes": 2.4, "type": 2.4, "employee": 1.8, "vehicle": 2.0, "category": 1.6, "status": 1.7,
                "issue_date": 1.25, "expiry_date": 1.35, "number": 1.4, "issuer": 1.4, "reminder": 1.3,
                "kind": 1.4, "position": 1.4, "department": 1.2, "attachments": 0.8}
        weights = [wmap.get(f, 1.0) for f in fields]
        total = sum(weights) or 1
        col_w = [lp_w] + [(usable_w - lp_w) * w / total for w in weights]
        tbl = Table(data, colWidths=col_w, repeatRows=1)
        st = [
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#2f4f6f")),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#9aa5b1")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("TOPPADDING", (0, 0), (-1, -1), 3),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ]
        for i, r in enumerate(records, 1):
            if color_status:
                st.append(("BACKGROUND", (0, i), (-1, i), STATUS_COLORS.get(record_status(r).code, colors.white)))
            elif i % 2 == 0:
                st.append(("BACKGROUND", (0, i), (-1, i), colors.HexColor("#f3f5f7")))
        tbl.setStyle(TableStyle(st))
        story.append(tbl)
        if include_scans and db is not None:
            for r in records:
                story += _scan_flowables(db, r, s_h2, s_sub, usable_w, pagesize, pdf_scans, esc, new_page=True)
    else:
        for idx, r in enumerate(records):
            if idx:
                story.append(PageBreak())
            head = r["type"] or KIND_LABELS.get(r["kind"], "")
            who = r["employee_name"] or r["vehicle_name"] or ""
            story.append(Paragraph(esc(f"{head}" + (f" – {who}" if who else "")), s_h2))
            rows = [[Paragraph(esc(FIELD_LABELS[f]), s_lbl), Paragraph(esc(FIELD_GETTERS[f](r)), s_val)]
                    for f in fields]
            tbl = Table(rows, colWidths=[55 * mm, usable_w - 55 * mm])
            st = [
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#9aa5b1")),
                ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#eef1f4")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]
            if color_status and "status" in fields:
                row = fields.index("status")
                st.append(("BACKGROUND", (1, row), (1, row),
                           STATUS_COLORS.get(record_status(r).code, colors.white)))
            tbl.setStyle(TableStyle(st))
            story.append(tbl)
            if include_scans and db is not None:
                story += _scan_flowables(db, r, s_h2, s_sub, usable_w, pagesize, pdf_scans, esc, new_page=False)

    doc.build(story, onFirstPage=on_page, onLaterPages=on_page)

    if pdf_scans:
        _append_pdf_scans(path, pdf_scans)


def _scan_flowables(db, r, s_h2, s_sub, usable_w, pagesize, pdf_scans, esc, new_page: bool):
    out = []
    atts = db.attachments(r["id"])
    if not atts:
        return out
    max_h = pagesize[1] - 60 * mm
    first = True
    for att in atts:
        p = db.attachment_path(att)
        if not p.exists():
            continue
        ext = p.suffix.lower()
        caption = f"Skan: {att['original_name']}"
        if att["description"]:
            caption += f" – {att['description']}"
        owner = r["employee_name"] or r["vehicle_name"] or ""
        if ext in IMAGE_EXT:
            try:
                iw, ih = ImageReader(str(p)).getSize()
            except Exception:
                continue
            scale = min(usable_w / iw, max_h / ih, 1.0 if iw > 600 else 2.0)
            img = Image(str(p), width=iw * scale, height=ih * scale)
            if new_page:
                out.append(PageBreak())
                out.append(Paragraph(esc(f"{r['type']} – {owner}"), s_h2))
            elif first:
                out.append(Spacer(1, 6 * mm))
            out.append(KeepTogether([Paragraph(esc(caption), s_sub), Spacer(1, 2 * mm), img, Spacer(1, 4 * mm)]))
            first = False
        elif ext == ".pdf":
            pdf_scans.append((f"{r['type']} – {owner}: {att['original_name']}", p))
            out.append(Paragraph(esc(f"{caption} (dołączony na końcu dokumentu)"), s_sub))
    return out


def _append_pdf_scans(path: str, pdf_scans) -> None:
    try:
        from pypdf import PdfWriter
    except ImportError:
        return
    writer = PdfWriter()
    writer.append(path)
    for label, p in pdf_scans:
        try:
            writer.append(str(p), outline_item=label)
        except Exception:
            continue
    buf = io.BytesIO()
    writer.write(buf)
    with open(path, "wb") as f:
        f.write(buf.getvalue())
