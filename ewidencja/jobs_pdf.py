"""PDF: zestawienie materiałowe i dziennik prac zlecenia."""
from __future__ import annotations

from collections import OrderedDict
from datetime import date, datetime

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .db import fmt_amount, fmt_date
from .jobs import JOB_STATUSES, fmt_qty
from .pdf_export import _append_pdf_scans, _fonts, _scan_flowables, logo_flowables

HEAD_BG = colors.HexColor("#2f4f6f")
SUM_BG = colors.HexColor("#dfe5ec")


def _esc(t) -> str:
    t = "" if t is None else str(t)
    return t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("\n", "<br/>")


def aggregate_materials(materials):
    """Sumuje pozycje o tej samej nazwie i jednostce."""
    agg: "OrderedDict[tuple, dict]" = OrderedDict()
    for m in sorted(materials, key=lambda m: m["name"].lower()):
        key = (m["name"].strip().lower(), m["unit"])
        a = agg.setdefault(key, {"name": m["name"].strip(), "unit": m["unit"], "quantity": 0.0, "value": 0.0,
                                 "priced": False, "dates": set()})
        a["quantity"] += float(m["quantity"] or 0)
        if m["unit_price"] is not None:
            a["value"] += float(m["quantity"] or 0) * float(m["unit_price"])
            a["priced"] = True
        if m["date"]:
            a["dates"].add(m["date"])
    return list(agg.values())


def work_by_day(work):
    days: "OrderedDict[str, dict]" = OrderedDict()
    for w in sorted(work, key=lambda w: (w["date"] or "", w["id"])):
        d = days.setdefault(w["date"] or "", {"people": 0, "man_hours": 0.0, "workers": [], "desc": []})
        d["people"] += int(w["people"] or 0)
        d["man_hours"] += float(w["people"] or 0) * float(w["hours"] or 0)
        if w["workers"]:
            d["workers"].append(w["workers"])
        if w["description"]:
            d["desc"].append(w["description"])
    return days


def export_job_pdf(path: str, db, job_id: int, *, materials_mode: str = "sum", include_prices: bool = False,
                   work_mode: str = "by_day", include_scans: bool = False, include_notes: bool = True,
                   title: str | None = None) -> None:
    job = db.job(job_id)
    client = db.client(job["client_id"]) if job["client_id"] else None
    materials = db.job_materials(job_id)
    work = db.job_work(job_id)

    font, bold = _fonts()
    ss = getSampleStyleSheet()
    s_title = ParagraphStyle("t", parent=ss["Title"], fontName=bold, fontSize=16, alignment=0, spaceAfter=2)
    s_h2 = ParagraphStyle("h2", parent=ss["Heading2"], fontName=bold, fontSize=12.5, spaceBefore=8, spaceAfter=4)
    s_cell = ParagraphStyle("c", parent=ss["Normal"], fontName=font, fontSize=8.8, leading=11)
    s_cell_r = ParagraphStyle("cr", parent=s_cell, alignment=2)
    s_head = ParagraphStyle("h", parent=s_cell, fontName=bold, textColor=colors.white)
    s_head_r = ParagraphStyle("hr", parent=s_head, alignment=2)
    s_lbl = ParagraphStyle("l", parent=s_cell, fontName=bold)
    s_sub = ParagraphStyle("s", parent=s_cell, textColor=colors.grey, fontSize=8)

    doc = SimpleDocTemplate(path, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=12 * mm,
                            bottomMargin=15 * mm, title=title or "Zestawienie materiałowe")
    W = A4[0] - 30 * mm

    def on_page(canvas, d):
        canvas.saveState()
        canvas.setFont(font, 7.5)
        canvas.setFillColor(colors.grey)
        canvas.drawString(15 * mm, 8 * mm, f"{job['name']} · wygenerowano {datetime.now().strftime('%d.%m.%Y %H:%M')}")
        canvas.drawRightString(A4[0] - 15 * mm, 8 * mm, f"Strona {d.page}")
        canvas.restoreState()

    def P(t, st=s_cell):
        return Paragraph(_esc(t), st)

    def table(data, widths, num_cols=(), sum_last=False):
        t = Table(data, colWidths=widths, repeatRows=1)
        st = [("BACKGROUND", (0, 0), (-1, 0), HEAD_BG), ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#9aa5b1")),
              ("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 0), (-1, -1), 2.5),
              ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5)]
        for i in range(1, len(data) - (1 if sum_last else 0)):
            if i % 2 == 0:
                st.append(("BACKGROUND", (0, i), (-1, i), colors.HexColor("#f3f5f7")))
        if sum_last:
            st.append(("BACKGROUND", (0, -1), (-1, -1), SUM_BG))
        t.setStyle(TableStyle(st))
        return t

    story = logo_flowables(W)
    story.append(Paragraph(_esc(title or "Zestawienie materiałowe zlecenia"), s_title))
    company = db.get_setting("company")
    story.append(Paragraph(_esc((company + " · " if company else "") +
                                f"stan na {date.today().strftime('%d.%m.%Y')}"), s_sub))
    story.append(Spacer(1, 4 * mm))

    # --- dane zlecenia
    info = [("Klient", client["name"] if client else "—")]
    if client and client["address"]:
        info.append(("Adres klienta", client["address"]))
    if client and client["nip"]:
        info.append(("NIP", client["nip"]))
    info.append(("Zlecenie / miejsce", job["name"]))
    if job["number"]:
        info.append(("Numer zlecenia", job["number"]))
    info.append(("Data rozpoczęcia", fmt_date(job["start_date"]) or "—"))
    info.append(("Data zakończenia", fmt_date(job["end_date"]) or "w toku"))
    info.append(("Status", JOB_STATUSES.get(job["status"], job["status"])))
    days = work_by_day(work)
    total_mh = sum(d["man_hours"] for d in days.values())
    info.append(("Dni pracy / roboczogodziny", f"{len([d for d in days if d])} dni · {fmt_qty(total_mh)} rbh"))
    if include_notes and job["notes"]:
        info.append(("Uwagi", job["notes"]))
    t = Table([[P(k, s_lbl), P(v)] for k, v in info], colWidths=[50 * mm, W - 50 * mm])
    t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#9aa5b1")),
                           ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#eef1f4")),
                           ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    story.append(t)

    # --- materiały
    if materials_mode != "none":
        story.append(Paragraph("Wykorzystane materiały" + (" (suma pozycji)" if materials_mode == "sum" else ""),
                               s_h2))
        if not materials:
            story.append(P("Brak pozycji.", s_sub))
        elif materials_mode == "sum":
            agg = aggregate_materials(materials)
            head = [P("Lp.", s_head), P("Nazwa materiału", s_head), P("Ilość", s_head_r), P("J.m.", s_head)]
            widths = [11 * mm, None, 25 * mm, 18 * mm]
            if include_prices:
                head += [P("Wartość netto", s_head_r)]
                widths += [30 * mm]
            fixed = sum(w for w in widths if w)
            widths = [w or (W - fixed) for w in widths]
            data = [head]
            for i, a in enumerate(agg, 1):
                row = [P(i), P(a["name"]), P(fmt_qty(a["quantity"]), s_cell_r), P(a["unit"])]
                if include_prices:
                    row.append(P(fmt_amount(a["value"]) if a["priced"] else "—", s_cell_r))
                data.append(row)
            if include_prices:
                total = sum(a["value"] for a in agg)
                data.append([P(""), P("Razem", s_lbl), P(""), P(""), P(fmt_amount(total), s_cell_r)])
            story.append(table(data, widths, sum_last=include_prices))
        else:
            head = [P("Data", s_head), P("Nazwa materiału", s_head), P("Ilość", s_head_r), P("J.m.", s_head)]
            widths = [25 * mm, None, 22 * mm, 16 * mm]
            if include_prices:
                head += [P("Cena jedn.", s_head_r), P("Wartość", s_head_r)]
                widths += [24 * mm, 26 * mm]
            head.append(P("Uwagi", s_head))
            widths.append(35 * mm)
            fixed = sum(w for w in widths if w)
            widths = [w or (W - fixed) for w in widths]
            data = [head]
            total = 0.0
            for m in materials:
                row = [P(fmt_date(m["date"])), P(m["name"]), P(fmt_qty(m["quantity"]), s_cell_r), P(m["unit"])]
                if include_prices:
                    price = m["unit_price"]
                    val = float(m["quantity"] or 0) * float(price) if price is not None else None
                    total += val or 0
                    row += [P(fmt_amount(price) if price is not None else "—", s_cell_r),
                            P(fmt_amount(val) if val is not None else "—", s_cell_r)]
                row.append(P(m["notes"]))
                data.append(row)
            if include_prices:
                data.append([P("")] * 4 + [P("Razem", s_lbl), P(fmt_amount(total), s_cell_r), P("")])
            story.append(table(data, widths, sum_last=include_prices))

    # --- dziennik prac
    if work_mode != "none":
        story.append(Paragraph("Dziennik prac – osoby i godziny", s_h2))
        if not work:
            story.append(P("Brak wpisów.", s_sub))
        elif work_mode == "by_day":
            head = [P("Data", s_head), P("Pracownicy", s_head), P("Osób", s_head_r), P("Rbh", s_head_r),
                    P("Zakres prac", s_head)]
            widths = [25 * mm, 50 * mm, 14 * mm, 16 * mm, None]
            widths[-1] = W - sum(w for w in widths if w)
            data = [head]
            for d, v in days.items():
                data.append([P(fmt_date(d)), P(", ".join(v["workers"])), P(v["people"], s_cell_r),
                             P(fmt_qty(v["man_hours"]), s_cell_r), P("; ".join(v["desc"]))])
            data.append([P(f"{len(days)} dni", s_lbl), P(""), P(""), P(fmt_qty(total_mh), s_cell_r), P("")])
            story.append(table(data, widths, sum_last=True))
        else:
            head = [P("Data", s_head), P("Pracownicy", s_head), P("Osób", s_head_r), P("Godz./os.", s_head_r),
                    P("Rbh", s_head_r), P("Opis", s_head)]
            widths = [25 * mm, 45 * mm, 13 * mm, 18 * mm, 16 * mm, None]
            widths[-1] = W - sum(w for w in widths if w)
            data = [head]
            for w in work:
                data.append([P(fmt_date(w["date"])), P(w["workers"]), P(w["people"], s_cell_r),
                             P(fmt_qty(w["hours"]), s_cell_r),
                             P(fmt_qty(float(w["people"] or 0) * float(w["hours"] or 0)), s_cell_r),
                             P(w["description"])])
            data.append([P(f"{len(days)} dni", s_lbl), P(""), P(""), P(""), P(fmt_qty(total_mh), s_cell_r), P("")])
            story.append(table(data, widths, sum_last=True))

    # --- skany faktur
    pdf_scans = []
    if include_scans:
        atts = db.job_attachments(job_id)
        if atts:
            fake = {"id": job_id, "type": "Faktury / dokumenty", "employee_name": job["name"], "vehicle_name": "",
                    "recipient": ""}

            class _DB:
                scan_dir = db.scan_dir

                @staticmethod
                def attachments(_):
                    return atts

                @staticmethod
                def attachment_path(a):
                    return db.scan_dir / a["stored_name"]
            story += _scan_flowables(_DB, fake, s_h2, s_sub, W, A4, pdf_scans, _esc, new_page=True)

    doc.build(story, onFirstPage=on_page, onLaterPages=on_page)
    if pdf_scans:
        _append_pdf_scans(path, pdf_scans)
