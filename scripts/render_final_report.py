"""Render the submission report from its tracked text and verified release evidence."""

from __future__ import annotations

import argparse
import re
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.graphics.shapes import Drawing, Line, Polygon, Rect, String
from reportlab.lib.colors import HexColor
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import BaseDocTemplate, Frame, PageBreak, PageTemplate, Paragraph, Table, TableStyle

ROOT = Path(__file__).resolve().parents[1]
REPO = "https://github.com/Hind2102/shms"
BODY, BOLD = "TimesNewRoman", "TimesNewRomanBold"
MARGIN = 2.5 * cm
WIDTH, HEIGHT = A4
USABLE = WIDTH - 2 * MARGIN
INK = HexColor("#253742")
LIGHT = HexColor("#eef3f4")


def architecture() -> Drawing:
    figure = Drawing(USABLE, 72)

    def node(x: int, y: int, width: int, title: str) -> None:
        figure.add(Rect(x, y, width, 23, fillColor=LIGHT, strokeColor=INK, strokeWidth=0.65))
        figure.add(
            String(x + width / 2, y + 7, title, fontName=BODY, fontSize=10.5, textAnchor="middle", fillColor=INK)
        )

    def right(x: int, y: int) -> None:
        figure.add(Line(x, y, x + 18, y, strokeColor=INK))
        figure.add(Polygon([x + 18, y, x + 13, y + 2, x + 13, y - 2], fillColor=INK, strokeColor=INK))

    node(0, 46, 120, "Browser and API")
    node(140, 46, 140, "Case workflow services")
    node(300, 46, 150, "SQLite and evidence files")
    node(0, 6, 120, "Photo and text models")
    node(140, 6, 140, "Risk, controls and recurrence")
    node(300, 6, 150, "Role views and audit exports")
    right(120, 58)
    right(280, 58)
    figure.add(Line(60, 29, 60, 37, strokeColor=INK))
    figure.add(Line(60, 37, 170, 37, strokeColor=INK))
    figure.add(Line(170, 37, 170, 45, strokeColor=INK))
    figure.add(Polygon([170, 45, 168, 40, 172, 40], fillColor=INK, strokeColor=INK))
    figure.add(Line(210, 29, 210, 45, strokeColor=INK))
    figure.add(Polygon([210, 45, 208, 40, 212, 40], fillColor=INK, strokeColor=INK))
    figure.add(Line(375, 46, 375, 30, strokeColor=INK))
    figure.add(Polygon([375, 30, 373, 35, 377, 35], fillColor=INK, strokeColor=INK))
    return figure


def results_table(text: str, args: argparse.Namespace) -> Table:
    rows = [[cell.strip() for cell in line.strip("|").split("|")] for line in text.splitlines() if "---" not in line]
    objectives = rows[0][0] == "Objective"
    fractions = (0.19, 0.21, 0.19, 0.19, 0.22) if objectives else (0.44, 0.19, 0.17, 0.2)
    if objectives:
        dashboard = (
            f"Dashboard {args.dashboard_seconds:g} s"
            if args.dashboard_seconds is not None
            else "Dashboard count increased"
        )
        measurements = {
            "Return a suggestion within 20 s": f"{args.suggestion_seconds:g} s",
            "Show report within 5 min": f"{dashboard}. Heat map {args.map_seconds:g} s.",
        }
        for row in rows[1:]:
            if row[0] in measurements:
                row[3] = measurements[row[0]]
    cell = ParagraphStyle("Table cell", fontName=BODY, fontSize=10.5, leading=10.5)
    head = ParagraphStyle("Table header", parent=cell, fontName=BOLD)
    numeric = ParagraphStyle("Table number", parent=cell, alignment=TA_RIGHT)
    data = [
        [
            Paragraph(escape(value), head if not i else numeric if j and not objectives else cell)
            for j, value in enumerate(row)
        ]
        for i, row in enumerate(rows)
    ]
    table = Table(data, colWidths=[USABLE * part for part in fractions], repeatRows=1, hAlign="LEFT", spaceAfter=6)
    table.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 4),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ("BACKGROUND", (0, 0), (-1, 0), LIGHT),
                ("LINEBELOW", (0, 0), (-1, 0), 0.7, INK),
                ("INNERGRID", (0, 1), (-1, -1), 0.25, HexColor("#d5dbdd")),
                ("LINEBELOW", (0, -1), (-1, -1), 0.5, INK),
            ]
        )
    )
    return table


def render(args: argparse.Namespace) -> None:
    for name, file in [(BODY, args.regular_font), (BOLD, args.bold_font)]:
        pdfmetrics.registerFont(TTFont(name, str(file)))
    body = ParagraphStyle("Body", fontName=BODY, fontSize=12, leading=13.8, spaceAfter=6, alignment=TA_JUSTIFY)
    heading = ParagraphStyle(
        "Heading", fontName=BOLD, fontSize=14, leading=16.1, spaceBefore=12, spaceAfter=6, keepWithNext=True
    )
    subheading = ParagraphStyle("Subheading", parent=heading, fontSize=12, leading=13.8)
    caption = ParagraphStyle("Caption", fontName=BODY, fontSize=10, leading=10, spaceAfter=6)
    title = ParagraphStyle("Title", parent=body, fontName=BOLD, fontSize=16, leading=18.4, alignment=TA_CENTER)
    author = ParagraphStyle("Author", parent=body, alignment=TA_CENTER)
    doc = BaseDocTemplate(
        str(args.output), pagesize=A4, title="Site Hazard Management System (SHMS)", author="Hind Alhmoudi"
    )
    frame = Frame(
        MARGIN, MARGIN, USABLE, HEIGHT - 2 * MARGIN, leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0
    )

    def page_number(canvas, document):
        canvas.setFont(BODY, 10)
        canvas.drawRightString(WIDTH - MARGIN, MARGIN - 17, str(document.page))

    doc.addPageTemplates([PageTemplate("Main", [frame], onPage=page_number)])
    story = []
    for block in (ROOT / "docs/FINAL_REPORT_DRAFT.md").read_text().strip().split("\n\n"):
        if block.startswith("# "):
            story.append(Paragraph(escape(block[2:]), title))
        elif block == "Hind Alhmoudi":
            story.append(Paragraph(block, author))
        elif block.startswith("## "):
            if block.startswith(("## 3.", "## 4.")):
                story.append(PageBreak())
            story.append(Paragraph(escape(block[3:]), heading))
        elif block.startswith("### "):
            if block == "### Model evidence and limitations":
                story.append(PageBreak())
            story.append(Paragraph(escape(block[4:]), subheading))
        elif block.startswith("Figure 1."):
            story.extend([architecture(), Paragraph(escape(block), caption)])
        elif block.startswith(("Table 1.", "Table 2.")):
            story.append(Paragraph(escape(block), caption))
        elif block.startswith("|"):
            story.append(results_table(block, args))
        elif block == f"Repository: {REPO}":
            for label, url, value in (
                ("Project repository", REPO, REPO),
                ("Submitted source commit", f"{REPO}/commit/{args.commit}", args.commit),
            ):
                story.append(Paragraph(f'{label} · <link href="{url}" color="#21506a"><u>{value}</u></link>', body))
        else:
            text = re.sub(r"`([^`]+)`", r'<font name="Courier" size="10.5">\1</font>', escape(block))
            story.append(Paragraph(text, body))
            if block.startswith("Software verification covers"):
                story.append(
                    Paragraph(
                        f"The extracted release passed {args.tests} Python tests, Ruff lint and formatting, and five "
                        f"JavaScript harnesses. In a separate mock-assisted run, upload through automated confirmation "
                        f"and dashboard retrieval took {args.seconds:g} seconds.",
                        body,
                    )
                )
    doc.build(story)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    fonts = Path("/System/Library/Fonts/Supplemental")
    parser.add_argument("--regular-font", type=Path, default=fonts / "Times New Roman.ttf")
    parser.add_argument("--bold-font", type=Path, default=fonts / "Times New Roman Bold.ttf")
    parser.add_argument("--commit", required=True, help="Full submitted Git revision")
    parser.add_argument("--tests", type=int, required=True, help="Passing tests measured in the extracted release")
    parser.add_argument(
        "--seconds", type=float, required=True, help="Upload-to-dashboard time from its workflow smoke check"
    )
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--suggestion-seconds",
        type=float,
        required=True,
        help="Maximum of three warmed real uploads to first suggestion (seconds)",
    )
    parser.add_argument(
        "--map-seconds",
        type=float,
        required=True,
        help="Maximum of three confirmation requests to changed heat-map pixels (seconds)",
    )
    parser.add_argument(
        "--dashboard-seconds",
        type=float,
        help="Maximum of three confirmation requests to a changed dashboard count (seconds)",
    )
    args = parser.parse_args()
    times = (args.seconds, args.suggestion_seconds, args.map_seconds)
    if args.dashboard_seconds is not None:
        times += (args.dashboard_seconds,)
    if (
        not re.fullmatch("[0-9a-f]{40}", args.commit)
        or args.tests <= 0
        or not all(0 <= t < float("inf") for t in times)
    ):
        parser.error("Supply a full Git commit, a positive test count and a measured finite duration.")
    render(args)


if __name__ == "__main__":
    main()
