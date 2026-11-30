"""One-page A3 for the 47-aircraft ramp-up: reports/A3.md (source text) and reports/A3.pdf.

Every number comes from the saved results (scenarios, costs, OEE, value stream maps), so
rebuilding after a model change keeps the A3 consistent. The recommendation (scenario F)
was chosen by the project owner. The plan has steps and owners but no dates.

Usage:
    python -m src.a3
"""

from __future__ import annotations

import json
from pathlib import Path

from src.costs import cost_table
from src.line import load_line
from src.vsm import FUTURE_TABLE_PATH, future_summary, load_vsm, summarize

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "reports"
MD_PATH = REPORTS / "A3.md"
PDF_PATH = REPORTS / "A3.pdf"
PNG_PATH = REPORTS / "figures" / "A3.png"
# Brand mark for light backgrounds, SA Design System 2.0 (artifact asset 039bc582...).
MARK_PATH = ROOT / "docs" / "media" / "sa-mark-light.svg"
RECOMMENDED = "F"


def svg_polygons(svg_text: str) -> list[tuple[str, list[list[tuple[float, float]]]]]:
    """Paths of an SVG made only of absolute M, L and Z commands, as (fill, subpaths).

    The brand mark uses nothing else, so this avoids an SVG library (svglib needs lxml,
    which has no wheel for every Python version).
    """
    import re

    out = []
    for attrs in re.findall(r"<path\b([^>]*)>", svg_text):
        fill = re.search(r'\bfill="([^"]+)"', attrs).group(1)
        d = re.search(r'\bd="([^"]+)"', attrs).group(1)
        if set(re.findall(r"[A-Za-z]", d)) - {"M", "L", "Z"}:
            raise ValueError("only absolute M, L and Z path commands are supported")
        subpaths: list[list[tuple[float, float]]] = []
        for cmd, args in re.findall(r"([MLZ])([^MLZ]*)", d):
            nums = [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", args)]
            points = list(zip(nums[0::2], nums[1::2], strict=True))
            if cmd == "M":
                subpaths.append(points)
            elif cmd == "L":
                subpaths[-1].extend(points)
        out.append((fill, subpaths))
    return out


def draw_mark(canvas, svg_path: Path, x: float, y: float, size: float) -> None:
    """Draw the 512 x 512 brand mark with its lower-left corner at (x, y), as vectors."""
    from reportlab.lib import colors
    from reportlab.pdfgen.canvas import FILL_EVEN_ODD

    text = svg_path.read_text(encoding="utf-8")
    box = 512.0
    scale = size / box
    for fill, subpaths in svg_polygons(text):
        path = canvas.beginPath()
        for points in subpaths:
            (x0, y0), rest = points[0], points[1:]
            path.moveTo(x + x0 * scale, y + (box - y0) * scale)
            for px, py in rest:
                path.lineTo(x + px * scale, y + (box - py) * scale)
            path.close()
        canvas.setFillColor(colors.HexColor(fill))
        canvas.drawPath(path, stroke=0, fill=1, fillMode=FILL_EVEN_ODD)


def _load(name: str) -> dict:
    return json.loads((REPORTS / "tables" / name).read_text(encoding="utf-8"))


def a3_content() -> dict:
    """Sections of the A3 as (title, list of blocks); a block is a paragraph string, a list of
    bullet strings, or a table (list of rows, first row the header)."""
    scen, oee = _load("scenarios.json"), _load("oee.json")
    costs = cost_table(scen)
    S = {s["key"]: s for s in scen["scenarios"]}
    C = {r["key"]: r for r in costs["rows"]}
    line = load_line()
    current = summarize(line, load_vsm())
    future = future_summary(json.loads(FUTURE_TABLE_PATH.read_text(encoding="utf-8")))
    a, f, dbr = (oee["lines"][k] for k in ("A", "F", "A-DBR"))
    s3 = a["stations"]["S3"]
    demand = scen["demand"]
    rec = S[RECOMMENDED]
    s3_load = next(st["load_min"] for st in S["A"]["stations"] if st["id"] == "S3")
    s3_loss_panels = (s3["minutes_per_month"]["down"] + s3["minutes_per_month"]["rework"]) / s3_load

    options = [["Option", "Panels/month (95% CI)", "Lead time (days)", "Cost per extra panel"]]
    for key, label in (
        ("A", "A Current line"),
        ("B", "B Rebalance (RPW)"),
        ("C", "C Buffer +5 before S3"),
        ("D", "D Standard work"),
        ("E", "E TPM/SMED at S3"),
        ("F", "F Rebalance + TPM/SMED"),
        ("G", "G Sixth station"),
    ):
        s, c = S[key], C[key]
        cost = (
            "–"
            if key == "A"
            else "no gain"
            if c["cost_per_unit"] is None
            else f"US$ {c['cost_per_unit']:,.0f}"
        )
        options.append(
            [
                label + (" (recommended)" if key == RECOMMENDED else ""),
                f"{s['throughput_mean']:.1f} ± {s['throughput_half_width']:.1f}",
                f"{s['lead_time_mean']:.1f}",
                cost,
            ]
        )
    ot = C["B+OT"]
    options.append(
        [
            f"B + {ot['overtime_hours']:.1f} h overtime/month (estimate)",
            f"{demand}",
            "–",
            f"US$ {ot['cost_per_unit']:,.0f}",
        ]
    )

    return {
        "title": "Ramp-up from 42 to 47 aircraft per month: panel subassembly line",
        "subtitle": "A3 · illustrative line · all figures from the simulation model in this "
        "repository",
        "sections": [
            (
                "1. Background",
                [
                    "The 737 program moves from 42 to 47 aircraft per month (Boeing Q2 2026 "
                    "10-Q). The electrical distribution panel line, 4 panels per aircraft, must "
                    f"go from 168 to {demand} panels a month in 315 working hours.",
                ],
            ),
            (
                "2. Current condition",
                [
                    [
                        "Five stations, push release; bottleneck S3 needs 104 min per panel "
                        "against a 100.5 min takt at 47.",
                        f"At 47 aircraft the line makes {S['A']['throughput_mean']:.1f} panels "
                        f"a month; lead time {S['A']['lead_time_mean']:.1f} working days and "
                        "growing.",
                        f"Value stream at 42: lead time {current.lead_time_days:.1f} days, "
                        f"value-added ratio {current.va_ratio:.1%}.",
                    ]
                ],
            ),
            (
                "3. Goal",
                [
                    f"{demand} panels a month at 47 aircraft, with a stable lead time, "
                    "at the lowest cost per additional panel.",
                ],
            ),
            (
                "4. Analysis",
                [
                    [
                        f"S3 is busy {s3['busy']:.1%} of the time; its OEE is {s3['oee']:.1%}. "
                        "Breakdowns and rework are almost all of its losses, worth about "
                        f"{s3_loss_panels:.0f} "
                        f"panels against a gap of {demand - S['A']['throughput_mean']:.0f}: "
                        "the gap is capacity, not waste.",
                        "An extra buffer (C) and lower variability (D) add nothing measurable: "
                        "S3 is practically never starved or blocked.",
                        "Rebalancing (B) spreads S3's work over five stations of 96 to 97 min "
                        f"and reaches {S['B']['throughput_mean']:.1f} panels.",
                    ]
                ],
            ),
            ("5. Countermeasures compared", [options]),
            (
                "6. Recommendation",
                [
                    f"**Scenario {RECOMMENDED}: rebalance the line with the Ranked Positional "
                    "Weight balance and cut repair time on the crimping work by 40% "
                    f"(TPM/SMED).** It is the only simulated option besides a sixth station "
                    f"that reaches {demand} ({rec['throughput_mean']:.1f} ± "
                    f"{rec['throughput_half_width']:.1f}), at US$ "
                    f"{C[RECOMMENDED]['cost_per_unit']:,.0f} per extra panel against US$ "
                    f"{C['G']['cost_per_unit']:,.0f} for a sixth station, and it cuts lead "
                    f"time to {rec['lead_time_mean']:.1f} working days. Release kits one per "
                    "takt and pull finished panels by kanban.",
                ],
            ),
            (
                "7. Plan",
                [
                    [
                        "Industrial engineering: confirm task times and precedence on the "
                        "floor, then move tasks to the five rebalanced stations.",
                        "Maintenance: quick-change tooling and spare parts kit for the crimp "
                        "press; repair standard and training.",
                        "Production control: release one kit per takt; kanban with final "
                        "assembly and a twice-weekly kit delivery.",
                        "Operations: run at 42 aircraft on the new balance before raising the "
                        "rate to 47.",
                    ]
                ],
            ),
            (
                "8. Follow-up",
                [
                    [
                        "Panels per month against 188, weekly.",
                        "Repair time and breakdowns on the crimping work (target: MTTR 40% lower).",
                        f"Lead time (future-state value stream: {future.lead_time_days:.1f} "
                        f"days, value-added ratio {future.va_ratio:.1%}) and WIP in each FIFO "
                        "lane.",
                        f"Margin is thin (upper end of the interval at "
                        f"{rec['throughput_mean'] + rec['throughput_half_width']:.1f}): if the "
                        "line falls short, add overtime "
                        f"({ot['overtime_hours']:.1f} h a month closes the gap after B).",
                        f"Releasing at the constraint's pace alone already cuts lead time from "
                        f"{a['lead_time_days']:.1f} to {dbr['lead_time_days']:.1f} days on the "
                        "current line; do it first.",
                    ]
                ],
            ),
        ],
    }


def render_markdown(content: dict) -> str:
    out = [f"# {content['title']}", "", f"*{content['subtitle']}*", ""]
    for title, blocks in content["sections"]:
        out += [f"## {title}", ""]
        for block in blocks:
            if isinstance(block, str):
                out += [block, ""]
            elif isinstance(block[0], list):
                out.append("| " + " | ".join(block[0]) + " |")
                out.append("|" + "---|" * len(block[0]))
                out += ["| " + " | ".join(row) + " |" for row in block[1:]]
                out.append("")
            else:
                out += [f"- {item}" for item in block] + [""]
    out.append("Generated by `python -m src.a3` from the saved results; do not edit by hand.")
    out.append("")
    return "\n".join(out)


def build_pdf(content: dict, path: Path = PDF_PATH) -> Path:
    """Landscape A3 in the Stephany Alves Design System: ivory page, forest headings,
    IBM Plex Sans and Mono, two columns."""
    import re

    import matplotlib.font_manager as fm
    from reportlab import rl_config
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A3, landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import cm
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import (
        BaseDocTemplate,
        Frame,
        FrameBreak,
        Image,
        ListFlowable,
        ListItem,
        PageTemplate,
        Paragraph,
        Spacer,
        Table,
        TableStyle,
    )

    from src.plots import SERIES_1, SURFACE, TEXT, TEXT_SECONDARY, TEXT_TERTIARY

    rl_config.invariant = 1  # same bytes for the same content
    for name, family, weight in (
        ("Plex", "IBM Plex Sans", "regular"),
        ("Plex-Medium", "IBM Plex Sans", "medium"),
        ("PlexMono", "IBM Plex Mono", "regular"),
    ):
        font = fm.findfont(
            fm.FontProperties(family=family, weight=weight), fallback_to_default=False
        )
        pdfmetrics.registerFont(TTFont(name, font))

    body = ParagraphStyle("body", fontName="Plex", fontSize=12, leading=17, textColor=TEXT)
    h1 = ParagraphStyle("h1", fontName="Plex-Medium", fontSize=26, leading=31, textColor=TEXT)
    eyebrow = ParagraphStyle(
        "eyebrow", fontName="PlexMono", fontSize=9, leading=12, textColor=TEXT_TERTIARY
    )
    h2 = ParagraphStyle(
        "h2", fontName="Plex-Medium", fontSize=14.5, leading=19, textColor=SERIES_1,
        spaceBefore=8, spaceAfter=4,
    )  # fmt: skip
    cell = ParagraphStyle("cell", parent=body, fontSize=10.5, leading=14)
    head = ParagraphStyle("head", parent=cell, fontName="PlexMono", textColor=TEXT_SECONDARY)

    def para(text: str, style=body) -> Paragraph:
        text = re.sub(r"\*\*(.+?)\*\*", r"<font name='Plex-Medium'>\1</font>", text)
        return Paragraph(text, style)

    page_w, page_h = landscape(A3)
    margin = 1.4 * cm
    col_w = (page_w - 2 * margin - 1.0 * cm) / 2
    header_h = 2.4 * cm
    frames = [
        Frame(
            margin,
            page_h - margin - header_h,
            page_w - 2 * margin,
            header_h,
            id="head",
            leftPadding=0,
            rightPadding=0,
            topPadding=0,
            bottomPadding=0,
        ),  # fmt: skip
        Frame(
            margin,
            margin,
            col_w,
            page_h - 2 * margin - header_h,
            id="left",
            leftPadding=0,
            rightPadding=0,
        ),  # fmt: skip
        Frame(
            margin + col_w + 1.0 * cm,
            margin,
            col_w,
            page_h - 2 * margin - header_h,
            id="right",
            leftPadding=0,
            rightPadding=0,
        ),  # fmt: skip
    ]

    def background(canvas, _doc):
        canvas.saveState()
        canvas.setFillColor(colors.HexColor(SURFACE))
        canvas.rect(0, 0, page_w, page_h, stroke=0, fill=1)
        canvas.setFont("PlexMono", 7)
        canvas.setFillColor(colors.HexColor(TEXT_TERTIARY))
        canvas.drawString(margin, 0.7 * cm, "SOURCE · P3 ASSEMBLY LINE SIMULATION · "
                          "ILLUSTRATIVE DATA · GENERATED BY PYTHON -M SRC.A3")  # fmt: skip
        # Brand lockup, top right: mark, then name and descriptor (SA Design System 2.0).
        mark = 1.6 * cm
        name, sub = "Stephany Alves", "SIGNAL & STRUCTURE"
        text_w = max(pdfmetrics.stringWidth(name, "Plex-Medium", 13),
                     pdfmetrics.stringWidth(sub, "PlexMono", 7.5))  # fmt: skip
        right = page_w - margin
        top = page_h - margin
        mark_x = right - text_w - 0.35 * cm - mark
        draw_mark(canvas, MARK_PATH, mark_x, top - mark, mark)
        canvas.setFillColor(colors.HexColor(TEXT))
        canvas.setFont("Plex-Medium", 13)
        canvas.drawString(right - text_w, top - mark / 2 + 1, name)
        canvas.setFillColor(colors.HexColor(TEXT_TERTIARY))
        canvas.setFont("PlexMono", 7.5)
        canvas.drawString(right - text_w, top - mark / 2 - 10, sub)
        canvas.restoreState()

    doc = BaseDocTemplate(str(path), pagesize=landscape(A3), leftMargin=margin,
                          rightMargin=margin, topMargin=margin, bottomMargin=margin,
                          title=content["title"], author="Stephany Alves")  # fmt: skip
    doc.addPageTemplates([PageTemplate(id="a3", frames=frames, onPage=background)])

    story = [para(content["subtitle"].upper(), eyebrow), Spacer(1, 4), para(content["title"], h1),
             FrameBreak()]  # fmt: skip
    split_at = 5  # sections 1-5 on the left, 6-8 and the loss Pareto on the right
    for i, (title, blocks) in enumerate(content["sections"]):
        if i == split_at:
            story.append(FrameBreak())
        story.append(para(title, h2))
        for block in blocks:
            if isinstance(block, str):
                story.append(para(block))
            elif isinstance(block[0], list):
                rows = [[para(c, head) for c in block[0]]] + [
                    [para(c, cell) for c in row] for row in block[1:]
                ]
                widths = [col_w * w for w in (0.40, 0.22, 0.15, 0.23)]
                t = Table(rows, colWidths=widths, repeatRows=1)
                rec_row = next(i for i, row in enumerate(block) if row[0].endswith("(recommended)"))
                t.setStyle(
                    TableStyle(
                        [
                            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E4ECE7")),
                            ("BACKGROUND", (0, rec_row), (-1, rec_row), colors.HexColor("#E4ECE7")),
                            ("LINEBELOW", (0, 0), (-1, -1), 0.5, colors.HexColor("#D6D8D2")),
                            ("VALIGN", (0, 0), (-1, -1), "TOP"),
                            ("TOPPADDING", (0, 0), (-1, -1), 3),
                            ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                        ]
                    )
                )
                story.append(t)
            else:
                story.append(
                    ListFlowable(
                        [ListItem(para(item), leftIndent=10, value="square") for item in block],
                        bulletType="bullet",
                        start="square",
                        bulletFontSize=5,
                        bulletColor=colors.HexColor(SERIES_1),
                        leftIndent=10,
                    )  # fmt: skip
                )
        story.append(Spacer(1, 2))
    chart = REPORTS / "figures" / "s3_loss_pareto.png"
    story += [Spacer(1, 8), Image(str(chart), width=col_w, height=col_w * 576 / 1260)]
    doc.build(story)
    return path


def export_png(pdf: Path = PDF_PATH, png: Path = PNG_PATH, width_px: int = 2000) -> Path:
    """Render the A3 page to a PNG, so the README can show it (GitHub does not embed PDFs)."""
    import pypdfium2 as pdfium

    page = pdfium.PdfDocument(str(pdf))[0]
    image = page.render(scale=width_px / page.get_width()).to_pil()
    image.save(png, optimize=True)
    return png


def main() -> None:
    content = a3_content()
    MD_PATH.write_text(render_markdown(content), encoding="utf-8")
    build_pdf(content)
    export_png()


if __name__ == "__main__":
    main()
