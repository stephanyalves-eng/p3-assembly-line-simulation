"""Static charts (matplotlib) in the visual identity of the Stephany Alves Design System.

Light-theme tokens: ivory surface, near-black ink, `--dv-cat-1` for the highlighted series,
context gray for everything else, unfavorable red for problems. IBM Plex Sans for titles and
labels, IBM Plex Mono uppercase for eyebrows, axis titles and the source line. Rows-only
gridlines, a visible baseline, square data nodes and a source line under every chart.
"""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

SURFACE = "#F5F4EC"
TEXT = "#101714"
TEXT_SECONDARY = "#454C48"
TEXT_TERTIARY = "#5E6561"
GRID = "#E8E9E5"
AXIS = "#5E6561"
SERIES_1 = "#1E5246"
SERIES_2 = "#8FA99D"
CONTEXT = "#D6D8D2"
UNFAVORABLE = "#A63A2A"

SANS = ["IBM Plex Sans", "Segoe UI", "Arial", "DejaVu Sans"]
MONO = ["IBM Plex Mono", "Consolas", "DejaVu Sans Mono"]

plt.rcParams.update(
    {
        "font.family": SANS,
        "font.size": 9,
        "axes.edgecolor": AXIS,
        "axes.labelcolor": TEXT_TERTIARY,
        "xtick.color": TEXT_TERTIARY,
        "ytick.color": TEXT_TERTIARY,
        "figure.facecolor": SURFACE,
        "axes.facecolor": SURFACE,
        "savefig.facecolor": SURFACE,
        "svg.hashsalt": "p3",
    }
)

HEADER_IN = 0.78
FOOTER_IN = 0.36


def style_axes(ax: plt.Axes) -> None:
    """Rows-only gridlines, baseline in the axis color, no frame, mono tick labels."""
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(AXIS)
    ax.grid(True, axis="y", color=GRID, linewidth=1)
    ax.set_axisbelow(True)
    ax.tick_params(colors=TEXT_TERTIARY, labelsize=8, length=0, pad=6)
    for label in ax.get_xticklabels() + ax.get_yticklabels():
        label.set_fontfamily(MONO)


def axis_titles(ax: plt.Axes, x: str | None = None, y: str | None = None) -> None:
    kw = {"fontfamily": MONO, "fontsize": 7.5, "color": TEXT_TERTIARY, "labelpad": 8}
    if x:
        ax.set_xlabel(x.upper(), **kw)
    if y:
        ax.set_ylabel(y.upper(), **kw)


def legend_above(ax: plt.Axes, handles: list) -> None:
    leg = ax.legend(
        handles=handles,
        loc="lower left",
        bbox_to_anchor=(0.0, 1.01),
        fontsize=8,
        frameon=False,
        ncol=len(handles),
        handlelength=1.4,
        columnspacing=1.6,
        borderaxespad=0.0,
    )
    for text in leg.get_texts():
        text.set_color(TEXT_SECONDARY)


def finish(fig: plt.Figure, title: str, path: Path, eyebrow: str, source: str) -> Path:
    """Eyebrow and title above the plot, source line below, then save as PNG."""
    width, height = fig.get_size_inches()
    fig.tight_layout(rect=(0, FOOTER_IN / height, 1, 1 - HEADER_IN / height))
    left = 0.18 / width
    fig.text(left, 1 - 0.22 / height, eyebrow.upper(), fontfamily=MONO, fontsize=7.5,
             fontweight="medium", color=TEXT_TERTIARY, va="top")  # fmt: skip
    fig.text(left, 1 - 0.40 / height, title, fontsize=12.5, fontweight="medium", color=TEXT,
             va="top")  # fmt: skip
    fig.text(left, 0.12 / height, f"SOURCE · {source.upper()}", fontfamily=MONO, fontsize=6.5,
             color=TEXT_TERTIARY, va="bottom")  # fmt: skip
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=150, metadata={"Software": None})
    plt.close(fig)
    return path


def welch_chart(
    daily_mean: list[float],
    moving_average: list[float],
    warmup_days: float,
    path: Path,
    title: str,
    eyebrow: str,
    source: str,
) -> Path:
    """Daily WIP averaged over replications (context) with Welch's moving average (highlight)
    and the chosen warm-up marked."""
    fig, ax = plt.subplots(figsize=(8.4, 3.4 + HEADER_IN + FOOTER_IN))
    days = range(1, len(daily_mean) + 1)
    ax.plot(days, daily_mean, color=CONTEXT, linewidth=1)
    ax.plot(range(1, len(moving_average) + 1), moving_average, color=SERIES_1, linewidth=2)
    ax.axvline(warmup_days, color=TEXT, linewidth=1, linestyle=(0, (3, 3)))
    ax.text(warmup_days, ax.get_ylim()[1], f"  warm-up ends, day {warmup_days:g}",
            fontfamily=MONO, fontsize=7.5, color=TEXT, va="top")  # fmt: skip
    ax.set_xlim(0, len(daily_mean) + 1)
    ax.set_ylim(bottom=0)
    axis_titles(ax, x="Working day", y="Panels in the line")
    style_axes(ax)
    legend_above(
        ax,
        [
            plt.Line2D([], [], color=CONTEXT, lw=1.5, label="Daily WIP, mean of replications"),
            plt.Line2D([], [], color=SERIES_1, lw=2, label="Welch moving average"),
        ],
    )
    return finish(fig, title, path, eyebrow, source)


def scenario_chart(
    scenarios: list[dict],
    demand: float,
    path: Path,
    title: str,
    eyebrow: str,
    source: str,
) -> Path:
    """Mean throughput with its 95% CI per scenario (square node + whisker), the demand as a
    target line. The best scenario is highlighted, the base is context, the rest are sage."""
    best = max(scenarios, key=lambda s: s["throughput_mean"])["key"]
    fig, ax = plt.subplots(figsize=(8.4, 0.5 * len(scenarios) + 1.4 + HEADER_IN + FOOTER_IN))
    labels = [f"{s['key']}  {s['name']}" for s in scenarios][::-1]
    for y, s in enumerate(scenarios[::-1]):
        color = SERIES_1 if s["key"] == best else CONTEXT if s["key"] == "A" else SERIES_2
        m, h = s["throughput_mean"], s["throughput_half_width"]
        ax.plot([m - h, m + h], [y, y], color=color, linewidth=2, solid_capstyle="butt")
        ax.scatter([m], [y], color=color, marker="s", s=48, zorder=3, linewidth=0)
        left = m + h + 2.5 > demand  # keep the label clear of the demand line
        ax.text(m - h - 0.4 if left else m + h + 0.4, y, f"{m:.1f}", va="center",
                ha="right" if left else "left", fontfamily=MONO, fontsize=8,
                color=TEXT_SECONDARY)  # fmt: skip
    ax.axvline(demand, color=TEXT, linewidth=1, linestyle=(0, (3, 3)))
    ax.text(demand, len(scenarios) - 0.4, f" demand {demand:g}", fontfamily=MONO, fontsize=7.5,
            color=TEXT, va="bottom", ha="right")  # fmt: skip
    ax.set_yticks(range(len(scenarios)), labels)
    lo = min(s["throughput_mean"] - s["throughput_half_width"] for s in scenarios)
    ax.set_xlim(lo - 3, demand + 3)
    ax.set_ylim(-0.6, len(scenarios) - 0.1)
    axis_titles(ax, x="Panels completed per month")
    style_axes(ax)
    ax.grid(False)
    ax.grid(True, axis="x", color=GRID, linewidth=1)
    for label in ax.get_yticklabels():
        label.set_fontfamily(SANS)
        label.set_color(TEXT)
    return finish(fig, title, path, eyebrow, source)


def loss_pareto_chart(
    losses: list[tuple[str, float]], path: Path, title: str, eyebrow: str, source: str
) -> Path:
    """Horizontal Pareto of loss minutes per month, largest at the top; the largest loss is
    highlighted, the rest are sage. Minutes and share are written next to each bar."""
    total = sum(m for _, m in losses)
    rows = losses[::-1]
    fig, ax = plt.subplots(figsize=(8.4, 0.5 * len(rows) + 1.2 + HEADER_IN + FOOTER_IN))
    colors = [SERIES_1 if i == len(rows) - 1 else SERIES_2 for i in range(len(rows))]
    ax.barh([label for label, _ in rows], [m for _, m in rows], color=colors, height=0.6)
    peak = max(m for _, m in rows)
    for y, (_, m) in enumerate(rows):
        ax.text(m + peak * 0.015, y, f"{m:,.0f} min  ·  {m / total:.0%}", va="center",
                fontfamily=MONO, fontsize=8, color=TEXT_SECONDARY)  # fmt: skip
    ax.set_xlim(0, peak * 1.35)
    axis_titles(ax, x="Minutes per month")
    style_axes(ax)
    ax.grid(False)
    ax.grid(True, axis="x", color=GRID, linewidth=1)
    for label in ax.get_yticklabels():
        label.set_fontfamily(SANS)
        label.set_color(TEXT)
    return finish(fig, title, path, eyebrow, source)
