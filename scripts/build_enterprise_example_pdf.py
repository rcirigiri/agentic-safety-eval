"""Build docs/enterprise_end_to_end_example.pdf from the sibling .md file.

Minimal Markdown -> PDF via reportlab Platypus. Supports the subset of
Markdown used in this repo's docs: #/## headings, paragraphs, bold,
inline code, fenced code blocks, tables, bullet lists, --- rules.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import (
    Paragraph,
    Preformatted,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "docs" / "enterprise_end_to_end_example.md"
OUT = (
    Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "docs" / "enterprise_end_to_end_example.pdf"
)


def inline(text: str) -> str:
    text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)
    text = re.sub(r"\*(.+?)\*", r"<i>\1</i>", text)
    text = re.sub(r"`([^`]+)`", r'<font face="Courier" size="8">\1</font>', text)
    return text


def main() -> None:
    styles = getSampleStyleSheet()
    s_title = ParagraphStyle("t", parent=styles["Title"], fontSize=19, leading=23, spaceAfter=14)
    s_h2 = ParagraphStyle(
        "h2",
        parent=styles["Heading2"],
        fontSize=13,
        leading=16,
        spaceBefore=14,
        spaceAfter=6,
        textColor=colors.HexColor("#1a3a5c"),
    )
    s_body = ParagraphStyle(
        "b", parent=styles["BodyText"], fontSize=9.8, leading=13.5, spaceAfter=7
    )
    s_bullet = ParagraphStyle("bul", parent=s_body, leftIndent=14, bulletIndent=4, spaceAfter=4)
    s_code = ParagraphStyle(
        "c",
        parent=styles["Code"],
        fontSize=7.8,
        leading=10,
        leftIndent=8,
        textColor=colors.HexColor("#222222"),
    )
    s_cell = ParagraphStyle("cell", parent=s_body, fontSize=8.6, leading=11, spaceAfter=0)
    s_cell_h = ParagraphStyle("cellh", parent=s_cell, textColor=colors.white)

    story: list = []
    lines = SRC.read_text(encoding="utf-8").splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        if line.strip().startswith("```"):
            block = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith("```"):
                block.append(lines[i])
                i += 1
            story.append(Preformatted("\n".join(block), s_code, maxLineLength=95))
            story.append(Spacer(1, 6))
        elif line.startswith("# "):
            story.append(Paragraph(inline(line[2:].strip()), s_title))
        elif line.startswith("## "):
            story.append(Paragraph(inline(line[3:].strip()), s_h2))
        elif line.strip() == "---":
            story.append(Spacer(1, 4))
        elif line.strip().startswith("|") and i + 1 < len(lines) and "---" in lines[i + 1]:
            rows = []
            header = [c.strip() for c in line.strip().strip("|").split("|")]
            rows.append([Paragraph(inline(c), s_cell_h) for c in header])
            i += 2
            while i < len(lines) and lines[i].strip().startswith("|"):
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                rows.append([Paragraph(inline(c), s_cell) for c in cells])
                i += 1
            tbl = Table(
                rows, colWidths=[(LETTER[0] - 1.4 * inch) / len(header)] * len(header), repeatRows=1
            )
            tbl.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1a3a5c")),
                        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#9db3cc")),
                        (
                            "ROWBACKGROUNDS",
                            (0, 1),
                            (-1, -1),
                            [colors.white, colors.HexColor("#eef3f9")],
                        ),
                        ("VALIGN", (0, 0), (-1, -1), "TOP"),
                        ("TOPPADDING", (0, 0), (-1, -1), 4),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                    ]
                )
            )
            story.append(tbl)
            story.append(Spacer(1, 8))
            continue
        elif line.strip().startswith("- "):
            story.append(Paragraph(inline(line.strip()[2:]), s_bullet, bulletText="•"))
        elif re.match(r"^\d+\.\s", line.strip()):
            story.append(Paragraph(inline(line.strip()), s_bullet))
        elif line.strip():
            story.append(Paragraph(inline(line.strip()), s_body))
        i += 1

    doc = SimpleDocTemplate(
        str(OUT),
        pagesize=LETTER,
        leftMargin=0.7 * inch,
        rightMargin=0.7 * inch,
        topMargin=0.7 * inch,
        bottomMargin=0.7 * inch,
        title="How an Enterprise Uses AgenticSafetyEval — End to End",
        author="Rammohan Srikanth Showri Cirigiri",
    )
    doc.build(story)
    print(f"Wrote {OUT} ({OUT.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
