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

from .db import fmt_amount, fmt_date, format_account, record_status
from .kinds import GENERIC_LABELS, KIND_LABELS, KINDS

IMAGE_EXT = {".jpg", ".jpeg", ".png", ".bmp", ".gif", ".tif", ".tiff", ".webp"}

# (klucz, etykieta ogólna, funkcja zwracająca tekst)
FIELDS = [
    ("kind", "Rodzaj wpisu", lambda r: KIND_LABELS.get(r["kind"], r["kind"])),
    ("employee", "Pracownik", lambda r: r["employee_name"] or ""),
    ("position", "Stanowisko (kartoteka)", lambda r: r["employee_position"] or ""),
    ("department", "Dział", lambda r: r["employee_department"] or ""),
    ("vehicle", "Pojazd", lambda r: r["vehicle_name"] or ""),
    ("type", GENERIC_LABELS["type"], lambda r: r["type"]),
    ("recipient", GENERIC_LABELS["recipient"], lambda r: r["recipient"]),
    ("account", GENERIC_LABELS["account"], lambda r: format_account(r["account"])),
    ("amount", GENERIC_LABELS["amount"], lambda r: fmt_amount(r["amount"])),
    ("category", GENERIC_LABELS["category"], lambda r: r["category"]),
    ("extra", GENERIC_LABELS["extra"], lambda r: r["extra"]),
    ("number", GENERIC_LABELS["number"], lambda r: r["number"]),
    ("issuer", GENERIC_LABELS["issuer"], lambda r: r["issuer"]),
    ("issue_date", GENERIC_LABELS["issue_date"], lambda r: fmt_date(r["issue_date"])),
    ("start_date", GENERIC_LABELS["start_date"], lambda r: fmt_date(r["start_date"])),
    ("expiry_date", GENERIC_LABELS["expiry_date"],
     lambda r: fmt_date(r["expiry_date"]) or (KINDS[r["kind"]].no_expiry_text if r["kind"] in KINDS else "")),
    ("paid_date", GENERIC_LABELS["paid_date"], lambda r: fmt_date(r["paid_date"])),
    ("status", "Status", lambda r: record_status(r).label),
    ("reminder", "Przypomnienie", lambda r: _reminder_text(r)),
    ("notes", "Uwagi", lambda r: r["notes"]),
    ("attachments", "Liczba skanów", lambda r: str(r["attachment_count"])),
]
FIELD_GETTERS = {k: g for k, _, g in FIELDS}
RECORD_FIELD_KEYS = set(GENERIC_LABELS)


def field_label(key: str, kind: str | None = None) -> str:
    if kind in KINDS and key in RECORD_FIELD_KEYS:
        return KINDS[kind].label_for(key).rstrip(" *")
    return next(lbl for k, lbl, _ in FIELDS if k == key)


def fields_for_kind(kind: str | None) -> list[str]:
    """Pola dostępne do eksportu dla danego rodzaju (None = wszystkie)."""
    if kind not in KINDS:
        return [k for k, _, _ in FIELDS]
    kd = KINDS[kind]
    out = ["employee", "position", "department"] if kd.owner == "employee" else \
        ["vehicle"] if kd.owner == "vehicle" else ["employee", "vehicle"]
    out += kd.field_keys()
    return out + ["status", "reminder", "notes", "attachments"]


def default_fields(kind: str | None) -> list[str]:
    if kind in KINDS:
        return KINDS[kind].pdf_defaults
    return ["kind", "employee", "vehicle", "type", "category", "number", "expiry_date", "status"]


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
    "open": colors.HexColor("#e7f1ff"),
    "paid": colors.HexColor("#eef7ee"),
}


def export_pdf(path: str, records, fields: list[str], *, db=None, title: str = "Zestawienie", kind: str | None = None,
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
    story = logo_flowables(usable_w)
    story.append(Paragraph(esc(title), s_title))
    sub = f"Stan na dzień {date.today().strftime('%d.%m.%Y')} · liczba pozycji: {len(records)}"
    if company:
        sub = esc(company) + " · " + sub
    story += [Paragraph(sub, s_sub), Spacer(1, 6 * mm)]

    pdf_scans: list[tuple[str, Path]] = []

    if layout == "table":
        header = [Paragraph("Lp.", s_head)] + [Paragraph(esc(field_label(f, kind)), s_head) for f in fields]
        data = [header]
        for i, r in enumerate(records, 1):
            data.append([Paragraph(str(i), s_cell)] +
                        [Paragraph(esc(FIELD_GETTERS[f](r)), s_cell) for f in fields])
        lp_w = 11 * mm
        wmap = {"notes": 2.4, "type": 2.4, "employee": 1.8, "vehicle": 2.0, "category": 1.6, "status": 1.7,
                "issue_date": 1.25, "expiry_date": 1.35, "number": 1.4, "issuer": 1.4, "reminder": 1.3,
                "kind": 1.4, "position": 1.4, "department": 1.2, "attachments": 0.8,
                "recipient": 2.0, "account": 2.6, "amount": 1.4, "extra": 1.2, "start_date": 1.25,
                "paid_date": 1.25}
        weights = [wmap.get(f, 1.0) for f in fields]
        total = sum(weights) or 1
        col_w = [lp_w] + [(usable_w - lp_w) * w / total for w in weights]
        sum_row = None
        if "amount" in fields:
            total_amount = sum(float(r["amount"] or 0) for r in records)
            unpaid = sum(float(r["amount"] or 0) for r in records
                         if r["kind"] == "przelew" and not r["paid_date"])
            row = [Paragraph("", s_cell) for _ in range(len(fields) + 1)]
            idx = fields.index("amount") + 1
            row[0] = Paragraph("<b>Razem</b>", s_cell)
            txt = f"<b>{esc(fmt_amount(total_amount))}</b>"
            if unpaid:
                txt += f"<br/>w tym do zapłaty: {esc(fmt_amount(unpaid))}"
            row[idx] = Paragraph(txt, s_cell)
            data.append(row)
            sum_row = len(data) - 1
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
        if sum_row:
            st.append(("BACKGROUND", (0, sum_row), (-1, sum_row), colors.HexColor("#dfe5ec")))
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
            who = r["employee_name"] or r["vehicle_name"] or r["recipient"] or ""
            story.append(Paragraph(esc(f"{head}" + (f" – {who}" if who else "")), s_h2))
            rows = [[Paragraph(esc(field_label(f, kind or r["kind"])), s_lbl), Paragraph(esc(FIELD_GETTERS[f](r)), s_val)]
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


def logo_flowables(usable_w):
    """Logo firmy w nagłówku dokumentu."""
    from .config import logo_path
    p = logo_path()
    if not p:
        return []
    try:
        iw, ih = ImageReader(str(p)).getSize()
    except Exception:
        return []
    h = 14 * mm
    w = iw * h / ih
    img = Image(str(p), width=w, height=h)
    img.hAlign = "LEFT"
    return [img, Spacer(1, 3 * mm)]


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
        owner = r["employee_name"] or r["vehicle_name"] or r["recipient"] or ""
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
