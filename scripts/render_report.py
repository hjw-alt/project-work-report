#!/usr/bin/env python3
"""Render a project work report from UTF-8 JSON as a landscape A4 PDF."""

import argparse
import json
import os
from pathlib import Path
import re
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFError, TTFont
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import (
    BaseDocTemplate, Frame, LongTable, PageBreak, PageTemplate, Paragraph, Spacer, Table, TableStyle,
)
from reportlab.platypus.doctemplate import LayoutError


PAGE_W, PAGE_H = landscape(A4)
MARGIN = 36
WIDTH = PAGE_W - 2 * MARGIN
TOP = 23
BOTTOM = 44
INK = colors.HexColor('#172B39')
BODY = colors.HexColor('#253948')
MUTED = colors.HexColor('#4A5E6A')
ACCENT = colors.HexColor('#17665D')
NAVY = colors.HexColor('#213E50')
RULE = colors.HexColor('#CAD8DD')
TINT = colors.HexColor('#EEF5F4')
PALE = colors.HexColor('#F5F8F9')
REGULAR = 'WorkReportSans'
BOLD = 'WorkReportSans-Bold'


def register_fonts(regular, bold):
    if regular:
        candidates = [(regular, bold or regular)]
    else:
        windows = Path(os.environ.get('WINDIR', 'C:/Windows')) / 'Fonts'
        mac = Path('/System/Library/Fonts')
        linux = Path('/usr/share/fonts/truetype')
        candidates = [
            (windows / 'msyh.ttc', windows / 'msyhbd.ttc'),
            (windows / 'Deng.ttf', windows / 'Dengb.ttf'),
            (mac / 'PingFang.ttc', mac / 'PingFang.ttc'),
            (linux / 'noto/NotoSansSC-Regular.ttf', linux / 'noto/NotoSansSC-Bold.ttf'),
            (linux / 'wqy/wqy-zenhei.ttc', linux / 'wqy/wqy-zenhei.ttc'),
        ]
    for regular_path, bold_path in candidates:
        if not regular_path.is_file():
            continue
        if not bold_path.is_file() and not bold:
            bold_path = regular_path
        try:
            regular_font = TTFont(REGULAR, str(regular_path))
            bold_font = TTFont(BOLD, str(bold_path))
        except (OSError, TTFError):
            continue
        pdfmetrics.registerFont(regular_font)
        pdfmetrics.registerFont(bold_font)
        pdfmetrics.registerFontFamily(REGULAR, normal=REGULAR, bold=BOLD)
        return
    raise ValueError('No usable Chinese TrueType font. Specify --font and optionally --bold-font.')


def text_style(name, size, leading, color=BODY, bold=False, **options):
    return ParagraphStyle(
        name, fontName=BOLD if bold else REGULAR, fontSize=size, leading=leading,
        wordWrap='CJK', textColor=color, **options,
    )


TITLE = text_style('title', 24, 30, INK, bold=True)
PERIOD = text_style('period', 10.15, 14, MUTED, alignment=TA_RIGHT)
SUMMARY = text_style('summary', 11.35, 16.2, INK)
HEADER = text_style('header', 10.6, 13, colors.white, bold=True)
NAME = text_style('name', 11.2, 17, INK, bold=True)
WORK = text_style('work', 10.3, 13, leftIndent=15, bulletIndent=0,
                  bulletFontName=REGULAR, bulletFontSize=10.3, bulletColor=ACCENT, spaceAfter=0.7)
WORK_WIDE = ParagraphStyle('work-wide', parent=WORK, leftIndent=26)
RESULT = text_style('result', 10.4, 13.55, spaceAfter=4)
NOTE = text_style('note', 9.15, 12.2, MUTED)
NOTE_LABEL = text_style('note-label', 9.15, 12.2, ACCENT, bold=True)


def require(value, kind, field):
    if not isinstance(value, kind) or not value or (kind is str and not value.strip()):
        raise ValueError(f'{field} must be a non-empty {kind.__name__}.')
    return value.strip() if kind is str else value


def paragraph(value, style, field, emphasis=False, bullet=None):
    markup = escape(require(value, str, field)).replace('\n', '<br/>')
    if emphasis:
        markup = re.sub(r'\*\*([^*]+)\*\*', r'<b>\1</b>', markup)
    return Paragraph(markup, style, bulletText=bullet)


def paint_title_rule(_table, canvas, x, y, _width, _height):
    canvas.setFillColor(ACCENT)
    canvas.rect(x, y, 36, 2.4, fill=1, stroke=0)


def title_block(title, period):
    return Table(
        [['', ''], [paragraph(title, TITLE, 'title'), paragraph(period, PERIOD, 'period')]],
        colWidths=(WIDTH - 171, 171), rowHeights=[8, None],
        style=TableStyle([
            ('BACKGROUND', (0, 0), (0, 0), paint_title_rule),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('LEFTPADDING', (0, 0), (-1, -1), 0),
            ('RIGHTPADDING', (0, 0), (-1, -1), 0),
            ('RIGHTPADDING', (0, 1), (0, 1), 14),
            ('TOPPADDING', (0, 0), (-1, -1), 0),
            ('TOPPADDING', (1, 1), (1, 1), 13.85),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 0),
        ]),
    )


def paint_summary(_table, canvas, x, y, width, height):
    canvas.setFillColor(TINT)
    canvas.rect(x, y + height, width, -height, stroke=0, fill=1)
    canvas.setFillColor(ACCENT)
    canvas.rect(x, y + height, 2.2, -height, stroke=0, fill=1)


class ReportTable(LongTable):
    def split(self, available_width, available_height):
        parts = super().split(available_width, available_height)
        if len(parts) == 2:
            # Continue on a fresh page so the repeated header occurs once per page.
            return [parts[0], PageBreak(), parts[1]]
        return parts


def report_table(section):
    require(section, dict, 'section')
    rows = require(section.get('rows'), list, 'rows')
    first_column = section.get('first_column', '系统' if len(rows) > 1 else None)
    with_names = first_column is not None
    if not with_names and len(rows) != 1:
        raise ValueError('Set first_column for a table with multiple rows.')
    headers = ['核心工作清单', '主要成果']
    widths = (WIDTH * 0.575, WIDTH * 0.425)
    if with_names:
        headers.insert(0, require(first_column, str, 'first_column'))
        widths = (118, 374, WIDTH - 492)

    # Keep the summary with the start of its table and repeat only the header.
    summary = paragraph(section.get('summary'), SUMMARY, 'summary', emphasis=True)
    blank_cells = [''] * (len(headers) - 1)
    data = [[summary, *blank_cells], [''] * len(headers),
            [paragraph(label, HEADER, 'header') for label in headers]]
    names = set()
    glyphs = pdfmetrics.getFont(REGULAR).face.charToGlyph
    for row in rows:
        require(row, dict, 'row')
        work = require(row.get('work'), list, 'work')
        results = require(row.get('results'), list, 'results')
        labels = []
        for number in range(1, len(work) + 1):
            circled = 0x245F + number
            labels.append(chr(circled) if number <= 20 and glyphs.get(circled) else f'({number})')
        work_style = WORK_WIDE if any(label.startswith('(') for label in labels) else WORK
        items = [paragraph(item, work_style, 'work item', bullet=label) for item, label in zip(work, labels)]
        cells = [items, [paragraph(result, RESULT, 'result', emphasis=True) for result in results]]
        if with_names:
            name = require(row.get('name'), str, 'row.name')
            name_key = re.sub(r'\s+', '', name)
            if name_key in names:
                raise ValueError(f'Duplicate row name in a table: {name}')
            names.add(name_key)
            cells.insert(0, paragraph(name, NAME, 'row.name'))
        data.append(cells)

    style = [
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('LEFTPADDING', (0, 0), (-1, -1), 11),
        ('RIGHTPADDING', (0, 0), (-1, -1), 11),
        ('TOPPADDING', (0, 0), (-1, -1), 6.5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 6.5),
        ('SPAN', (0, 0), (-1, 0)),
        ('BACKGROUND', (0, 0), (-1, 0), paint_summary),
        ('LEFTPADDING', (0, 0), (-1, 0), 12),
        ('RIGHTPADDING', (0, 0), (-1, 0), 17),
        ('TOPPADDING', (0, 0), (-1, 0), 6),
        ('BOTTOMPADDING', (0, 0), (-1, 0), 6),
        ('TOPPADDING', (0, 1), (-1, 1), 0),
        ('BOTTOMPADDING', (0, 1), (-1, 1), 0),
        ('TOPPADDING', (0, 2), (-1, 2), 5.5),
        ('BOTTOMPADDING', (0, 2), (-1, 2), 5.5),
        ('BACKGROUND', (0, 2), (-1, 2), NAVY),
        ('GRID', (0, 3), (-1, -1), 0.55, RULE),
    ]
    if with_names:
        style.append(('BACKGROUND', (0, 3), (0, -1), PALE))
    return ReportTable(data, colWidths=widths, rowHeights=[None, 8, 24] + [None] * len(rows),
                       style=TableStyle(style), repeatRows=(2,), splitInRow=1)


def notes_block(notes):
    return Table(
        [[paragraph(label, NOTE_LABEL, 'note label'), paragraph(value, NOTE, 'note')]
         for label, value in require(notes, dict, 'notes').items()],
        colWidths=(83, WIDTH - 83), splitInRow=1,
        style=TableStyle([
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('LEFTPADDING', (0, 0), (-1, -1), 0),
            ('RIGHTPADDING', (1, 0), (1, -1), 0),
            ('TOPPADDING', (0, 0), (-1, -1), 1.5),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 1.5),
        ]),
    )


def page_decoration(canvas, _doc):
    canvas.setStrokeColor(RULE)
    canvas.setLineWidth(0.55)
    canvas.line(MARGIN, 35, PAGE_W - MARGIN, 35)


class NumberedCanvas(Canvas):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.report_pages = []

    def showPage(self):
        self.report_pages.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        count = len(self.report_pages)
        for page in self.report_pages:
            self.__dict__.update(page)
            self.setFont(REGULAR, 9)
            self.setFillColor(MUTED)
            self.drawRightString(PAGE_W - MARGIN, 19, f'第 {self.getPageNumber()} 页 / 共 {count} 页')
            super().showPage()
        super().save()


def render(report, output):
    require(report, dict, 'report')
    title = require(report.get('title'), str, 'title')
    period = report.get('period')
    story = []
    for index, section in enumerate(require(report.get('sections'), list, 'sections')):
        table = report_table(section)
        if index:
            story.append(PageBreak())
        story.extend((title_block(section.get('title', title), section.get('period', period)),
                      Spacer(1, 8), table))
        if section.get('notes'):
            story.extend((Spacer(1, 6.5), notes_block(section['notes'])))
    if report.get('notes'):
        story.extend((Spacer(1, 6.5), notes_block(report['notes'])))

    frame = Frame(MARGIN, BOTTOM, WIDTH, PAGE_H - TOP - BOTTOM,
                  leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
    output.parent.mkdir(parents=True, exist_ok=True)
    doc = BaseDocTemplate(str(output), pagesize=(PAGE_W, PAGE_H), title=title, lang='zh-CN',
                          pageTemplates=[PageTemplate(id='report', frames=[frame], onPage=page_decoration)])
    doc.build(story, canvasmaker=NumberedCanvas)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input', type=Path, help='UTF-8 JSON report; see references/report-data.json')
    parser.add_argument('output', type=Path, help='Destination PDF')
    parser.add_argument('--font', type=Path, help='Regular Chinese TrueType font (.ttf or .ttc)')
    parser.add_argument('--bold-font', type=Path, help='Matching bold TrueType font')
    args = parser.parse_args()
    if args.bold_font and not args.font:
        parser.error('--bold-font requires --font')
    if args.input.resolve() == args.output.resolve():
        parser.error('The input JSON and output PDF must be different files.')
    try:
        report = json.loads(args.input.read_text(encoding='utf-8-sig'))
        register_fonts(args.font, args.bold_font)
        render(report, args.output)
    except (OSError, ValueError, LayoutError) as error:
        parser.exit(1, f'Cannot render report: {error}\n')


if __name__ == '__main__':
    main()
