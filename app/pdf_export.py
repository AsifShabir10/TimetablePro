"""Makes the PDF: one landscape A4 page for each teacher, room or section."""
import io
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from storage import DAYS, TIMES

TITLE = ParagraphStyle("title", fontName="Helvetica-Bold", fontSize=16, leading=20)
SMALL = ParagraphStyle("small", fontName="Helvetica", fontSize=9, leading=12, textColor=colors.HexColor("#475569"))
HEAD = ParagraphStyle("head", fontName="Helvetica-Bold", fontSize=9.5, leading=12, textColor=colors.white)


def make_pdf(rows, view, groups, status):
    """view: teacher, room or section. groups: list of (id, title), one page for each."""
    longest = max([sum(r[view + "_id"] == g and r["day"] == d and r["slot_time"] == t for r in rows)
                   for g, _ in groups for d in DAYS for t in TIMES] or [1])
    size = 8.5 if longest <= 2 else 6.5
    cell = ParagraphStyle("cell", fontName="Helvetica", fontSize=size, leading=size + 2)
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4), leftMargin=12 * mm, rightMargin=12 * mm, topMargin=11 * mm,
                            bottomMargin=11 * mm, title="Class timetable", author="TimetablePro")
    story = []
    for n, (gid, title) in enumerate(groups):
        if n:
            story.append(PageBreak())
        mine = [r for r in rows if r[view + "_id"] == gid]
        story += [Paragraph(escape(f"{view.capitalize()}: {title}"), TITLE),
                  Paragraph(escape(f"{len(mine)} classes a week. {status}"), SMALL), Spacer(1, 3 * mm)]
        data = [[Paragraph("Time", HEAD)] + [Paragraph(d, HEAD) for d in DAYS]]
        for time in TIMES:
            line = [Paragraph(f"<b>{time}</b>", cell)]
            for day in DAYS:
                items = []
                for r in mine:
                    if r["day"] == day and r["slot_time"] == time:
                        extra = [r[c] for c in ("section_id", "teacher_id", "room_name")
                                 if c != ("room_name" if view == "room" else view + "_id")]
                        items.append(Paragraph(f"<b>{escape(r['course_id'])}</b> {escape(r['course_name'])}<br/>{escape(', '.join(extra))}", cell))
                line.append(items or "")
            data.append(line)
        table = Table(data, colWidths=[25 * mm] + [49 * mm] * 5, rowHeights=[8 * mm] + [None] * 6, minRowHeights=[8 * mm] + [22 * mm] * 6)
        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1e293b")),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#94a3b8")),
            ("LINEABOVE", (0, 5), (-1, 5), 1.6, colors.HexColor("#475569")),  # lunch break
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
        ]))
        story.append(table)
    doc.build(story)
    return buf.getvalue()
