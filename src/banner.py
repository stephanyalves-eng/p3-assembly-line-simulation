"""Project banners in the SA Design System 2.0 (dark link-preview style).

Usage:
    python -m src.banner

Writes docs/media/banner-github-1280x640.png (GitHub social preview) and
docs/media/banner-linkedin-1200x627.png (LinkedIn link or post image). The chart is the real
scenario result at 47 aircraft per month, read from reports/tables/scenarios.json. The page is
drawn with reportlab (the brand mark stays a vector) and rendered to PNG with pypdfium2.
"""

from __future__ import annotations

import json
from pathlib import Path

from src.a3 import draw_mark
from src.costs import cost_table

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "media"
MARK_DARK = OUT / "sa-mark-dark.svg"
SCENARIOS = ROOT / "reports" / "tables" / "scenarios.json"
REPO = "github.com/stephanyalves-eng/p3-assembly-line-simulation"

# SA Design System 2.0, dark theme
DEEP_FOREST = "#06402B"  # canvas
WARM_WHITE = "#FBF9F4"  # text
DARK_MUTED = "#C5D3CB"  # muted text
MUTED_SAGE = "#8FAF9E"  # accent, data in context
MINERAL_BRONZE = "#C97A3A"  # rule and the highlighted result
MIST = "#A6B0A9"
GRAPHITE = "#2B2F2E"

SIZES = {
    "banner-github-1280x640.png": (1280, 640),
    "banner-linkedin-1200x627.png": (1200, 627),
}
SHORT_NAMES = {
    "A": "Current line",
    "B": "Rebalance (RPW)",
    "C": "Buffer +5",
    "D": "Standard work",
    "E": "TPM/SMED at S3",
    "F": "Rebalance + TPM/SMED",
    "G": "Sixth station",
}


def _font_file(name: str) -> str:
    """Path of an installed font file by its file name (for example Newsreader-Regular.ttf)."""
    import matplotlib.font_manager as fm

    for path in fm.findSystemFonts():
        if Path(path).name.lower() == name.lower():
            return path
    raise FileNotFoundError(f"font {name} is not installed")


def _register_fonts() -> None:
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    for alias, file in (
        ("Serif", "Newsreader-Regular.ttf"),
        ("Sans", "IBMPlexSans-Regular.ttf"),
        ("Sans-Medium", "IBMPlexSans-Medium.ttf"),
        ("Mono", "IBMPlexMono-Regular.ttf"),
        ("Mono-Medium", "IBMPlexMono-Medium.ttf"),
    ):
        pdfmetrics.registerFont(TTFont(alias, _font_file(file)))


def draw_banner(c, width: float, height: float, scenarios: dict) -> None:
    """Draw one banner on a reportlab canvas whose page is width x height points."""
    from reportlab.lib import colors

    s = height / 640  # scale against the 1280 x 640 layout

    def y(top: float) -> float:  # top-left layout coordinates -> reportlab y
        return height - top * s

    def hexc(value: str, alpha: float = 1.0):
        col = colors.HexColor(value)
        return colors.Color(col.red, col.green, col.blue, alpha=alpha)

    c.setFillColor(hexc(DEEP_FOREST))
    c.rect(0, 0, width, height, stroke=0, fill=1)

    # Design-system arcs, bottom right, behind everything
    c.setLineWidth(2 * s)
    for radius, alpha in ((380, 0.35), (270, 0.25), (160, 0.2)):
        c.setStrokeColor(hexc(MUTED_SAGE, alpha * 0.6))
        c.circle(width + 150 * s, -110 * s, radius * s, stroke=1, fill=0)

    margin = 72
    # Brand lockup: mark, then name and descriptor
    mark = 56 * s
    draw_mark(c, MARK_DARK, margin * s, y(56) - mark, mark)
    c.setFillColor(hexc(WARM_WHITE))
    c.setFont("Sans-Medium", 20 * s)
    c.drawString(margin * s + mark + 16 * s, y(56) - mark / 2 + 2 * s, "Stephany Alves")
    c.setFillColor(hexc(DARK_MUTED))
    c.setFont("Mono-Medium", 10.5 * s)
    c.drawString(margin * s + mark + 16 * s, y(56) - mark / 2 - 15 * s, "SIGNAL & STRUCTURE")

    # Headline block
    c.setFont("Mono-Medium", 12 * s)
    c.drawString(margin * s, y(190), "OPERATIONS · DISCRETE-EVENT SIMULATION")
    c.setFillColor(hexc(WARM_WHITE))
    c.setFont("Serif", 46 * s)
    for k, line in enumerate(["Ramping a panel line", "from 42 to 47 aircraft", "a month"]):
        c.drawString(margin * s, y(250 + 52 * k), line)
    c.setFillColor(hexc(MINERAL_BRONZE))
    c.rect(margin * s, y(382), 64 * s, 3 * s, stroke=0, fill=1)
    c.setFillColor(hexc(DARK_MUTED))
    c.setFont("Sans", 15 * s)
    lead = [
        "SimPy model, RPW balancing, OEE and the Theory",
        "of Constraints: which intervention closes the gap",
        "at the lowest cost per extra panel.",
    ]
    for k, line in enumerate(lead):
        c.drawString(margin * s, y(420 + 23 * k), line)

    # Chart card: throughput by scenario with 95% CI and the demand line
    rows = scenarios["scenarios"]
    demand = scenarios["demand"]
    card_w, card_top, card_h = 532, 150, 380
    card_x = width / s - margin - card_w  # right edge on the margin at every size
    c.setStrokeColor(hexc(MUTED_SAGE, 0.35))
    c.setFillColor(hexc(GRAPHITE, 0.35))
    c.setLineWidth(1 * s)
    c.roundRect(card_x * s, y(card_top + card_h), card_w * s, card_h * s, 12 * s, stroke=1,
                fill=1)  # fmt: skip
    c.setFillColor(hexc(DARK_MUTED))
    c.setFont("Mono-Medium", 10 * s)
    c.drawString((card_x + 24) * s, y(card_top + 34), "PANELS PER MONTH AT 47 AIRCRAFT · 95% CI")

    label_w = 176
    x0, x1 = card_x + 24 + label_w, card_x + card_w - 40
    lo, hi = 168.0, float(demand) + 4

    def xv(value: float) -> float:
        return (x0 + (value - lo) / (hi - lo) * (x1 - x0)) * s

    row_top, row_h = card_top + 70, 38
    plot_bottom = row_top + row_h * len(rows)
    c.setStrokeColor(hexc(WARM_WHITE, 0.8))
    c.setDash(4 * s, 4 * s)
    c.line(xv(demand), y(row_top - 12), xv(demand), y(plot_bottom - 8))
    c.setDash()
    c.setFillColor(hexc(WARM_WHITE))
    c.setFont("Mono", 9.5 * s)
    c.drawRightString(xv(demand) - 6 * s, y(row_top - 4), f"demand {demand}")

    best = "F"
    for i, sc in enumerate(rows):
        cy = y(row_top + row_h * i + row_h / 2)
        color = MINERAL_BRONZE if sc["key"] == best else MIST if sc["key"] == "A" else MUTED_SAGE
        c.setFillColor(hexc(WARM_WHITE if sc["key"] == best else DARK_MUTED))
        c.setFont("Sans-Medium" if sc["key"] == best else "Sans", 12.5 * s)
        c.drawString((card_x + 24) * s, cy - 4.5 * s, f"{sc['key']}  {SHORT_NAMES[sc['key']]}")
        m, h = sc["throughput_mean"], sc["throughput_half_width"]
        c.setStrokeColor(hexc(color))
        c.setLineWidth(2.5 * s)
        c.line(xv(m - h), cy, xv(m + h), cy)
        size = 11 * s
        c.setFillColor(hexc(color))
        c.rect(xv(m) - size / 2, cy - size / 2, size, size, stroke=0, fill=1)
        c.setFont("Mono", 10 * s)
        label = f"{m:.1f}"
        if xv(m + h) + 48 * s > xv(demand):
            c.drawRightString(xv(m - h) - 8 * s, cy - 3.5 * s, label)
        else:
            c.drawString(xv(m + h) + 8 * s, cy - 3.5 * s, label)

    c.setFillColor(hexc(MINERAL_BRONZE))
    c.setFont("Mono-Medium", 10 * s)
    cost = next(r for r in cost_table(scenarios)["rows"] if r["key"] == best)["cost_per_unit"]
    c.drawString(
        (card_x + 24) * s,
        y(plot_bottom + 22),
        f"RECOMMENDED: {best} · US$ {cost:,.0f} PER EXTRA PANEL",
    )

    # Footer
    c.setFillColor(hexc(DARK_MUTED))
    c.setFont("Mono-Medium", 11 * s)
    c.drawString(margin * s, 44 * s, REPO)


def build(name: str, width: int, height: int) -> Path:
    import io

    import pypdfium2 as pdfium
    from reportlab import rl_config
    from reportlab.pdfgen import canvas

    rl_config.invariant = 1
    png = OUT / name
    scenarios = json.loads(SCENARIOS.read_text(encoding="utf-8"))
    buffer = io.BytesIO()
    c = canvas.Canvas(buffer, pagesize=(width, height))
    draw_banner(c, width, height, scenarios)
    c.showPage()
    c.save()
    doc = pdfium.PdfDocument(buffer.getvalue())
    page = doc[0]
    page.render(scale=width / page.get_width()).to_pil().convert("RGB").save(png, optimize=True)
    doc.close()
    return png


def main() -> None:
    _register_fonts()
    for name, (w, h) in SIZES.items():
        print("wrote", build(name, w, h).relative_to(ROOT))


if __name__ == "__main__":
    main()
