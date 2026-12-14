"""PDF-звіт для інвесторів: титульна смуга, KPI, діаграми, показники, висновки, таблиця.

Використано reportlab (власна графіка, без додаткових залежностей) і шрифт DejaVu з кирилицею.
"""
import io
import math
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.graphics.charts.barcharts import VerticalBarChart
from reportlab.graphics.charts.linecharts import HorizontalLineChart
from reportlab.graphics.charts.piecharts import Pie
from reportlab.graphics.shapes import Drawing, String
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from . import money, pct

FONTS = Path(__file__).parent / "static" / "fonts"
GREEN, RED, AMBER, INK = "#10B981", "#DC2626", "#F59E0B", "#0A0A0A"
GRAY, LIGHT = "#71717A", "#E4E4E7"
PALETTE = [GREEN, "#52525B", "#A1A1AA", "#D4D4D8", "#3F3F46", "#E4E4E7"]
_registered = False


def _register_fonts():
    global _registered
    if not _registered:
        pdfmetrics.registerFont(TTFont("DejaVu", str(FONTS / "DejaVuSans.ttf")))
        pdfmetrics.registerFont(TTFont("DejaVu-Bold", str(FONTS / "DejaVuSans-Bold.ttf")))
        _registered = True


def _short(label):
    """2026-05 -> 05.26; інші підписи без змін."""
    if len(label) == 7 and label[4] == "-" and label[5:].isdigit():
        return f"{label[5:]}.{label[2:4]}"
    return label


def _names(labels, limit=12):
    step = max(1, math.ceil(len(labels) / limit))
    return [_short(l) if i % step == 0 else "" for i, l in enumerate(labels)]


def _style_axes(chart):
    for axis in (chart.categoryAxis, chart.valueAxis):
        axis.labels.fontName, axis.labels.fontSize = "DejaVu", 6
        axis.strokeColor = colors.HexColor(LIGHT)
    chart.valueAxis.gridStrokeColor = colors.HexColor("#F0F0F2")
    chart.valueAxis.visibleGrid = 1
    chart.valueAxis.labelTextFormat = lambda v: f"{v / 1000:.0f}k" if abs(v) >= 1000 else f"{v:.0f}"


def _title(drawing, text, y):
    drawing.add(String(0, y, text, fontName="DejaVu-Bold", fontSize=8, fillColor=colors.HexColor(INK)))


def _bars(chart_data, w, h):
    d = Drawing(w, h)
    _title(d, "Доходи та витрати", h - 8)
    c = VerticalBarChart()
    c.x, c.y, c.width, c.height = 26, 16, w - 30, h - 34
    c.data = [chart_data["income"], chart_data["expense"]]
    c.bars[0].fillColor, c.bars[1].fillColor = colors.HexColor(GREEN), colors.HexColor("#A1A1AA")
    c.bars.strokeWidth, c.bars.strokeColor = 0, None
    c.groupSpacing, c.barSpacing = 5, 1
    c.categoryAxis.categoryNames = _names(chart_data["labels"])
    c.valueAxis.valueMin = 0
    _style_axes(c)
    d.add(c)
    d.add(String(w - 78, h - 8, "■ доходи", fontName="DejaVu", fontSize=6.5, fillColor=colors.HexColor(GREEN)))
    d.add(String(w - 38, h - 8, "■ витрати", fontName="DejaVu", fontSize=6.5, fillColor=colors.HexColor("#A1A1AA")))
    return d


def _profit_line(chart_data, w, h):
    d = Drawing(w, h)
    _title(d, "Динаміка чистого прибутку", h - 8)
    c = HorizontalLineChart()
    c.x, c.y, c.width, c.height = 26, 16, w - 34, h - 34
    c.data = [chart_data["profit"]]
    c.lines[0].strokeColor, c.lines[0].strokeWidth = colors.HexColor(INK), 1.8
    c.categoryAxis.categoryNames = _names(chart_data["labels"], 16)
    c.valueAxis.valueMin = min(0, min(chart_data["profit"]))
    _style_axes(c)
    d.add(c)
    return d


def _donut(chart_data, w, h):
    d = Drawing(w, h)
    _title(d, "Структура витрат", h - 8)
    values = chart_data["cat_values"] or [1]
    p = Pie()
    p.x, p.y, p.width, p.height = (w - 78) / 2, 4, 78, 78
    p.data = values
    p.sideLabels = 0
    p.slices.strokeColor, p.slices.strokeWidth = colors.white, 1.5
    for i in range(len(values)):
        p.slices[i].fillColor = colors.HexColor(PALETTE[i % len(PALETTE)])
    d.add(p)
    return d


def _footer(today, recipient):
    def draw(canvas, doc):
        canvas.saveState()
        canvas.setFont("DejaVu", 7)
        canvas.setFillColor(colors.HexColor(GRAY))
        who = f" · для {recipient}" if recipient else ""
        canvas.drawString(18 * mm, 9 * mm, f"LedgerPro · звіт сформовано {today}{who} · показники розраховано автоматично")
        canvas.drawRightString(A4[0] - 18 * mm, 9 * mm, f"стор. {doc.page}")
        canvas.restoreState()
    return draw


def build_pdf(ctx, today, recipient=None):
    """Повертає байти PDF за контекстом інформаційної панелі (суми вже в обраній валюті)."""
    _register_fonts()
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm,
                            topMargin=14 * mm, bottomMargin=16 * mm, title="Фінансовий звіт для інвестора")
    st = lambda name, **kw: ParagraphStyle(name, fontName=kw.pop("font", "DejaVu"), **kw)
    body, small = st("b", fontSize=8.5, leading=12), st("s", fontSize=7, leading=9, textColor=colors.HexColor(GRAY))
    h2 = st("h2", font="DejaVu-Bold", fontSize=10, leading=13, spaceBefore=12, spaceAfter=5)
    f, chart, cur = ctx["f"], ctx["chart"], ctx["cur"]
    period = f"{f['date_from'] or 'початок'} — {f['date_to'] or 'сьогодні'}" if f["date_from"] or f["date_to"] else "весь доступний період"
    W = A4[0] - 36 * mm

    head = Table([[Paragraph('<font name="DejaVu-Bold" size="19" color="white">Фінансовий звіт</font><br/>'
                             f'<font size="8" color="#A1A1AA">Період: {escape(period)} · валюта: {cur}</font>', body),
                   Paragraph('<font size="7" color="#A1A1AA">ПІДГОТОВЛЕНО ДЛЯ</font><br/>'
                             f'<font name="DejaVu-Bold" size="11" color="white">{escape(recipient or "Інвестор")}</font><br/>'
                             f'<font size="7" color="#A1A1AA">{today}</font>', st("r", fontSize=8, leading=12, alignment=2))]],
                 colWidths=[W * 0.62, W * 0.38])
    head.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(INK)), ("LINEBELOW", (0, 0), (-1, -1), 2.5, colors.HexColor(GREEN)),
                              ("TOPPADDING", (0, 0), (-1, -1), 12), ("BOTTOMPADDING", (0, 0), (-1, -1), 12),
                              ("LEFTPADDING", (0, 0), (-1, -1), 12), ("RIGHTPADDING", (0, 0), (-1, -1), 12), ("VALIGN", (0, 0), (-1, -1), "MIDDLE")]))
    story = [head, Spacer(1, 10)]

    def delta_line(v, neutral=False):
        if v is None:
            return ""
        color = GRAY if neutral else (GREEN if v >= 0 else RED)
        return f'<font size="7.5" color="{color}">{v:+.1f} % до мин. періоду</font>'

    def card(label, value, note="", big=True):
        return Paragraph(f'<font size="6.5" color="{GRAY}">{escape(label.upper())}</font><br/>'
                         f'<font name="DejaVu-Bold" size="{13 if big else 11}">{escape(value)}</font><br/>{note}', body)

    plan, delta = ctx["plan"], ctx["delta"]
    plan_note = (f'<font size="7.5" color="{GRAY}">{plan["income_progress"]:.1f} % плану {plan["label"]}</font>'
                 if plan and plan["income_progress"] is not None else "")
    profit_note = delta_line(delta["profit"])
    if plan and plan["profit_gap"] is not None:
        profit_note += f'<br/><font size="7.5" color="{GRAY}">{plan["profit_gap"]:+.1f} % від плану</font>'
    runway = "—" if ctx["runway"] is None else f"{ctx['runway']:.1f} міс."
    cash_note = f'<font size="7.5" color="{AMBER if ctx["runway"] is not None and ctx["runway"] < 6 else GREEN}">Runway {runway}</font>'
    row1 = [card("Доходи", money(ctx["income"]), delta_line(delta["income"]) + ("<br/>" + plan_note if plan_note else "")),
            card("Витрати", money(ctx["expense"]), delta_line(delta["expense"], neutral=True)),
            card("Чистий прибуток", money(ctx["profit"]), profit_note),
            card("Залишок коштів", money(ctx["cash"]), cash_note)]
    row2 = [card("EBITDA", money(ctx["ebitda"]), big=False), card("Маржа EBITDA", pct(ctx["ebitda_margin"]), big=False),
            card("Операційна маржа", pct(ctx["operating_margin"]), big=False),
            card("Burn rate / міс.", "—" if ctx["burn"] is None else money(ctx["burn"]), f'<font size="7.5" color="{GRAY}">середні витрати за 3 міс.</font>', big=False)]
    for row in (row1, row2):
        t = Table([row], colWidths=[W / 4] * 4)
        t.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor(LIGHT)), ("INNERGRID", (0, 0), (-1, -1), 0.6, colors.HexColor(LIGHT)),
                               ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#FAFAFA")), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                               ("TOPPADDING", (0, 0), (-1, -1), 7), ("BOTTOMPADDING", (0, 0), (-1, -1), 7)]))
        story += [t, Spacer(1, 6)]

    # діаграми
    names, shares = chart["cat_labels"], chart["cat_values"]
    total = sum(shares) or 1
    legend = Table([[Paragraph(f'<font color="{PALETTE[i % len(PALETTE)]}">■</font> {escape(n)} — {v / total * 100:.1f} %', small)]
                    for i, (n, v) in enumerate(zip(names, shares))] or [[""]], colWidths=[W * 0.32])
    legend.setStyle(TableStyle([("TOPPADDING", (0, 0), (-1, -1), 1), ("BOTTOMPADDING", (0, 0), (-1, -1), 1)]))
    charts = Table([[_bars(chart, W * 0.64, 150), [_donut(chart, W * 0.34, 100), legend]]], colWidths=[W * 0.66, W * 0.34])
    charts.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
    story += [Spacer(1, 6), charts, Spacer(1, 6), _profit_line(chart, W, 105)]

    # ключові висновки
    story.append(Paragraph("Ключові висновки", h2))
    box = Table([[[Paragraph("• " + escape(t), body) for t in ctx["insights"]]]], colWidths=[W])
    box.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#FFFBEB")), ("LINEBEFORE", (0, 0), (0, -1), 3, colors.HexColor(AMBER)),
                             ("LEFTPADDING", (0, 0), (-1, -1), 10), ("TOPPADDING", (0, 0), (-1, -1), 7), ("BOTTOMPADDING", (0, 0), (-1, -1), 7)]))
    story.append(box)

    # таблиця періодів
    story.append(Paragraph("Динаміка за періодами", h2))
    rows = [["Період", "Доходи", "Витрати", "Прибуток", "Рентабельність"]]
    rows += [[r["label"], money(r["income"]), money(r["expense"]), money(r["profit"]), pct(r["margin"])] for r in ctx["table"]]
    table = Table(rows, repeatRows=1, colWidths=[W * 0.16, W * 0.21, W * 0.21, W * 0.21, W * 0.21])
    table.setStyle(TableStyle([("FONTNAME", (0, 0), (-1, -1), "DejaVu"), ("FONTSIZE", (0, 0), (-1, -1), 7.5),
                               ("FONTNAME", (0, 0), (-1, 0), "DejaVu-Bold"), ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#F4F4F5")),
                               ("ALIGN", (1, 0), (-1, -1), "RIGHT"), ("LINEBELOW", (0, 0), (-1, -1), 0.25, colors.HexColor(LIGHT)),
                               ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#FAFAFA")])]))
    story.append(table)
    foot = _footer(today, recipient)
    doc.build(story, onFirstPage=foot, onLaterPages=foot)
    return buf.getvalue()
