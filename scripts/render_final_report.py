"""Render the submission report from its tracked text and verified release evidence."""

from __future__ import annotations

import argparse
import re
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.graphics.shapes import Drawing, Line, Polygon, Rect, String
from reportlab.lib.colors import HexColor
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY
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

    node(0, 46, 120, "Browser / API")
    node(140, 46, 140, "Case workflow")
    node(300, 46, 150, "SQLite and evidence")
    node(0, 6, 120, "Photo check / proposal")
    node(140, 6, 140, "Supervisor label review")
    node(300, 6, 150, "Approved labels and photos")
    for y in (18, 58):
        right(120, y)
        right(280, y)
    figure.add(Line(205, 46, 205, 30, strokeColor=INK))
    figure.add(Polygon([205, 30, 203, 35, 207, 35], fillColor=INK, strokeColor=INK))
    return figure


def results_table(text: str) -> Table:
    rows = [[cell.strip() for cell in line.strip("|").split("|")] for line in text.splitlines() if "---" not in line]
    table = Table(rows, colWidths=[USABLE * size for size in (0.44, 0.19, 0.17, 0.2)])
    table.setStyle(
        TableStyle(
            [
                ("FONTNAME", (0, 0), (-1, -1), BODY),
                ("FONTNAME", (0, 0), (-1, 0), BOLD),
                ("FONTSIZE", (0, 0), (-1, -1), 10.5),
                ("LEADING", (0, 0), (-1, -1), 10.5),
                ("BACKGROUND", (0, 0), (-1, 0), LIGHT),
                ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
                ("LINEBELOW", (0, 0), (-1, 0), 0.7, INK),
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
        elif block.startswith("|"):
            story.append(
                Paragraph("Table 1. YOLOv9e image-level results on SH17 and the external hard-hat set.", caption)
            )
            story.append(results_table(block))
        elif block == f"Repository: {REPO}":
            for label, url, value in (
                ("Project repository", REPO, REPO),
                ("Submitted source commit", f"{REPO}/commit/{args.commit}", args.commit),
            ):
                story.append(Paragraph(f'{label} · <link href="{url}" color="#21506a"><u>{value}</u></link>', body))
        else:
            text = re.sub(r"`([^`]+)`", r'<font name="Courier" size="10.5">\1</font>', escape(block))
            story.append(Paragraph(text, body))
            if block.startswith("FastAPI serves"):
                story.extend(
                    [
                        architecture(),
                        Paragraph(
                            "Figure 1. Case and photo evidence share a report. Supervisors review proposed labels separately.",
                            caption,
                        ),
                    ]
                )
            if block.startswith("The Python suite"):
                story.append(
                    Paragraph(
                        f"The extracted release passed {args.tests} Python tests, Ruff lint and formatting, and four JavaScript harnesses. "
                        f"One mock-assisted upload reached the dashboard in {args.seconds:g} s. On a separate real YOLOv9e "
                        f"upload, the suggestion appeared in {args.suggestion_seconds:g} s (target 20 s); the confirmed case and "
                        f"changed heat map were visible within {args.map_seconds:g} s (target 5 min). These loopback timings "
                        "include automated confirmation where applicable. Human task time remains unmeasured.",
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
    parser.add_argument("--suggestion-seconds", type=float, required=True, help="Real upload to first suggestion")
    parser.add_argument(
        "--map-seconds", type=float, required=True, help="Real upload to confirmed dashboard and heat map"
    )
    args = parser.parse_args()
    times = (args.seconds, args.suggestion_seconds, args.map_seconds)
    if (
        not re.fullmatch("[0-9a-f]{40}", args.commit)
        or args.tests <= 0
        or not all(0 <= t < float("inf") for t in times)
    ):
        parser.error("Supply a full Git commit, a positive test count and a measured finite duration.")
    render(args)


if __name__ == "__main__":
    main()
