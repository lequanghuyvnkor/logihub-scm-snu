"""Generate styled PDF from outcome_sample_full.md using ReportLab."""
import re
from pathlib import Path
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import cm
from reportlab.lib import colors
from reportlab.platypus import (SimpleDocTemplate, Paragraph, Spacer, Table,
                                TableStyle, HRFlowable)
from reportlab.lib.enums import TA_JUSTIFY

# ── Colors ──────────────────────────────────────────────────────
DARK_BLUE   = colors.HexColor('#1a3a5c')
MID_BLUE    = colors.HexColor('#2c5282')
LIGHT_BLUE  = colors.HexColor('#cdd6e0')
BG_YELLOW   = colors.HexColor('#fff8e1')
BG_GRAY     = colors.HexColor('#f7fafc')
BG_HEADER   = colors.HexColor('#1a3a5c')
BORDER_GRAY = colors.HexColor('#e2e8f0')
TEXT_DARK   = colors.HexColor('#1a1a1a')

styles = getSampleStyleSheet()

H1 = ParagraphStyle('H1', parent=styles['Heading1'], fontSize=18,
                    textColor=DARK_BLUE, spaceAfter=6, spaceBefore=18)
H2 = ParagraphStyle('H2', parent=styles['Heading2'], fontSize=13,
                    textColor=DARK_BLUE, spaceAfter=4, spaceBefore=16)
H3 = ParagraphStyle('H3', parent=styles['Heading3'], fontSize=11,
                    textColor=MID_BLUE, spaceAfter=3, spaceBefore=12)
H4 = ParagraphStyle('H4', parent=styles['Heading4'], fontSize=10,
                    textColor=TEXT_DARK, spaceAfter=2, spaceBefore=8,
                    fontName='Helvetica-Bold')
NORMAL = ParagraphStyle('NORM', parent=styles['Normal'], fontSize=9.5,
                        leading=14, spaceAfter=4, alignment=TA_JUSTIFY)
BLOCKQUOTE = ParagraphStyle('BQ', parent=styles['Normal'], fontSize=9,
                            leading=13, leftIndent=12, rightIndent=12,
                            backColor=BG_YELLOW, borderPadding=8,
                            spaceAfter=8, spaceBefore=4,
                            textColor=colors.HexColor('#5d4037'),
                            fontName='Helvetica-Oblique')
BULLET = ParagraphStyle('BUL', parent=styles['Normal'], fontSize=9.5,
                        leading=13, leftIndent=16, spaceAfter=2)


def clean(text):
    text = re.sub(r'\*\*(.+?)\*\*', r'<b>\1</b>', text)
    text = re.sub(r'\*(.+?)\*', r'<i>\1</i>', text)
    text = re.sub(r'`(.+?)`',
                  r'<font face="Courier" size="8">\1</font>', text)
    # Fix & that aren't already entities
    text = re.sub(r'&(?!amp;|lt;|gt;|quot;)', '&amp;', text)
    return text


def flush_table(tbl_lines, usable_width):
    rows = []
    for ln in tbl_lines:
        if re.match(r'^\|[-| :]+\|$', ln.strip()):
            continue
        cols = [c.strip() for c in ln.strip().strip('|').split('|')]
        rows.append(cols)
    if not rows:
        return None
    max_cols = max(len(r) for r in rows)
    rows = [r + [''] * (max_cols - len(r)) for r in rows]
    col_w = usable_width / max_cols

    tdata = []
    for ri, row in enumerate(rows):
        trow = []
        for cell in row:
            cell_c = re.sub(r'\*\*(.+?)\*\*', r'<b>\1</b>', cell)
            cell_c = re.sub(r'&(?!amp;|lt;|gt;)', '&amp;', cell_c)
            ps = ParagraphStyle(
                f'tc{ri}',
                fontSize=8.2, leading=11,
                fontName='Helvetica-Bold' if ri == 0 else 'Helvetica',
                textColor=colors.white if ri == 0 else TEXT_DARK,
            )
            try:
                trow.append(Paragraph(cell_c, ps))
            except Exception:
                trow.append(Paragraph('', ps))
        tdata.append(trow)

    ts = TableStyle([
        ('BACKGROUND',   (0, 0), (-1, 0),  BG_HEADER),
        ('TEXTCOLOR',    (0, 0), (-1, 0),  colors.white),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, BG_GRAY]),
        ('GRID',         (0, 0), (-1, -1), 0.4, BORDER_GRAY),
        ('VALIGN',       (0, 0), (-1, -1), 'TOP'),
        ('TOPPADDING',   (0, 0), (-1, -1), 4),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
        ('LEFTPADDING',  (0, 0), (-1, -1), 5),
    ])
    t = Table(tdata, colWidths=[col_w] * max_cols, repeatRows=1)
    t.setStyle(ts)
    return t


def build_story(md_text, usable_width):
    story = []
    tbl_buffer = []
    lines = md_text.split('\n')

    for ln in lines:
        # ── Table ──────────────────────────────────────────────
        if ln.strip().startswith('|'):
            tbl_buffer.append(ln.strip())
            continue
        else:
            if tbl_buffer:
                t = flush_table(tbl_buffer, usable_width)
                if t:
                    story += [Spacer(1, 4), t, Spacer(1, 6)]
                tbl_buffer = []

        # ── Headings ───────────────────────────────────────────
        if re.match(r'^# [^#]', ln):
            story += [Spacer(1, 8),
                      Paragraph(clean(ln[2:]), H1),
                      HRFlowable(width='100%', thickness=2,
                                 color=DARK_BLUE, spaceAfter=6)]
        elif ln.startswith('## '):
            story += [Spacer(1, 6),
                      Paragraph(clean(ln[3:]), H2),
                      HRFlowable(width='100%', thickness=0.8,
                                 color=LIGHT_BLUE, spaceAfter=4)]
        elif ln.startswith('### '):
            story.append(Paragraph(clean(ln[4:]), H3))
        elif ln.startswith('#### '):
            story.append(Paragraph(clean(ln[5:]), H4))
        elif ln.startswith('---'):
            story.append(HRFlowable(width='100%', thickness=0.5,
                                    color=BORDER_GRAY,
                                    spaceBefore=6, spaceAfter=6))
        elif ln.startswith('> '):
            story.append(Paragraph(clean(ln[2:]), BLOCKQUOTE))
        elif re.match(r'^[-*] ', ln):
            story.append(Paragraph('&#8226; ' + clean(ln[2:]), BULLET))
        elif re.match(r'^\d+\. ', ln):
            m = re.match(r'^(\d+)\. (.*)', ln)
            story.append(Paragraph(f'{m.group(1)}. ' + clean(m.group(2)), BULLET))
        elif ln.strip() == '':
            story.append(Spacer(1, 4))
        else:
            if ln.strip():
                try:
                    story.append(Paragraph(clean(ln.strip()), NORMAL))
                except Exception:
                    story.append(Paragraph(ln.strip()[:200], NORMAL))

    if tbl_buffer:
        t = flush_table(tbl_buffer, usable_width)
        if t:
            story += [Spacer(1, 4), t, Spacer(1, 6)]

    return story


def on_page(canvas, doc):
    canvas.saveState()
    canvas.setFont('Helvetica', 7.5)
    canvas.setFillColor(colors.HexColor('#718096'))
    canvas.drawString(
        2.5 * cm, 1.2 * cm,
        'LogiHub Intelligence Engine v1.0  |  Proxy Mode  |  Korean Freight O/D 2023'
    )
    canvas.drawRightString(A4[0] - 2.5 * cm, 1.2 * cm, f'Page {doc.page}')
    # Top accent line
    canvas.setStrokeColor(DARK_BLUE)
    canvas.setLineWidth(3)
    canvas.line(2.5 * cm, A4[1] - 1.4 * cm, A4[0] - 2.5 * cm, A4[1] - 1.4 * cm)
    canvas.restoreState()


def main():
    base = Path(__file__).parent.parent
    md_path = base / 'output' / 'outcome_sample_full.md'
    out_path = base / 'output' / 'LogiHub_Outcome_Report.pdf'

    md_text = md_path.read_text(encoding='utf-8')

    left = right = 2.5 * cm
    top = bottom = 2 * cm
    usable_w = A4[0] - left - right

    doc = SimpleDocTemplate(
        str(out_path), pagesize=A4,
        leftMargin=left, rightMargin=right,
        topMargin=top + 0.5 * cm, bottomMargin=bottom + 0.5 * cm,
        title='LogiHub SCM Outcome Analysis',
        author='LogiHub Engine C — Group C Diagnosis & Outcome',
        subject='Korean Logistics Network Optimization — Midterm Report',
    )

    story = build_story(md_text, usable_w)
    doc.build(story, onFirstPage=on_page, onLaterPages=on_page)

    size_kb = out_path.stat().st_size / 1024
    print(f'PDF written: {out_path}  ({size_kb:.1f} KB)')
    return str(out_path)


if __name__ == '__main__':
    main()
