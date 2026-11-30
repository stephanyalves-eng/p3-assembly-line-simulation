"""Model validation: M/M/1 closed form, confidence intervals, Welch's warm-up method."""

from __future__ import annotations

import math
from collections.abc import Sequence
from pathlib import Path

import numpy as np
from scipy import stats

from src.simulation import SimConfig, StationSpec


def mm1_closed_form(arrival_rate: float, service_rate: float) -> dict[str, float]:
    """Steady-state M/M/1 results: utilization, numbers in system and queue, times."""
    if arrival_rate >= service_rate:
        raise ValueError("M/M/1 is stable only when the arrival rate is below the service rate")
    rho = arrival_rate / service_rate
    return {
        "rho": rho,
        "L": rho / (1 - rho),
        "Lq": rho**2 / (1 - rho),
        "W": 1 / (service_rate - arrival_rate),
        "Wq": rho / (service_rate - arrival_rate),
    }


def mm1_config(
    arrival_rate: float,
    service_rate: float,
    seed: int,
    warmup_min: float = 5_000,
    run_min: float = 100_000,
) -> SimConfig:
    """The line model reduced to one station with Poisson arrivals and exponential service,
    an unlimited queue, no failures and no rework."""
    station = StationSpec(
        id="Q",
        tasks=((1 / service_rate, 0.0),),
        mtbf_min=math.inf,
        mttr_min=1.0,
        rework_rate=0.0,
        service="exponential",
    )
    return SimConfig(
        stations=(station,),
        release_interval=1 / arrival_rate,
        buffer_capacities=(),
        warmup_min=warmup_min,
        run_min=run_min,
        seed=seed,
        arrival="exponential",
    )


def confidence_interval(values: Sequence[float], level: float = 0.95) -> tuple[float, float]:
    """Mean and t-based half-width over independent replications."""
    x = np.asarray(values, dtype=float)
    half = stats.t.ppf(0.5 + level / 2, len(x) - 1) * x.std(ddof=1) / math.sqrt(len(x))
    return float(x.mean()), float(half)


def welch_moving_average(series: Sequence[float], window: int) -> list[float]:
    """Welch's moving average (Law and Kelton) of a series averaged over replications.

    Point i (1-based) is the mean of the 2i - 1 points centred on it while i <= window,
    then of the 2 * window + 1 points centred on it, for i = 1 .. m - window.
    """
    y = list(series)
    m = len(y)
    out = []
    for i in range(1, m - window + 1):
        half = i - 1 if i <= window else window
        chunk = y[i - 1 - half : i + half]
        out.append(sum(chunk) / len(chunk))
    return out


# Validation report for the line model: python -m src.validation

ROOT = Path(__file__).resolve().parents[1]
REPORT_PATH = ROOT / "reports" / "validation.md"
TABLE_PATH = ROOT / "reports" / "tables" / "validation.json"
FIGURE_PATH = ROOT / "reports" / "figures" / "welch_wip.png"

SEED = 20261130
MM1_ARRIVAL, MM1_SERVICE, MM1_REPLICATIONS = 0.1, 0.125, 30
WELCH_REPLICATIONS, WELCH_MONTHS, WELCH_WINDOW_DAYS = 50, 24, 21
LITTLE_REPLICATIONS = 10


def run_validation() -> dict:
    from dataclasses import replace

    from src.line import load_line
    from src.simulation import WARMUP_MONTHS, config_from_line, simulate

    line = load_line()
    day = line.shifts_per_day * line.net_hours_per_shift * 60
    days_per_month = line.working_days_per_month

    q = mm1_closed_form(MM1_ARRIVAL, MM1_SERVICE)
    mm1_runs = [
        simulate(mm1_config(MM1_ARRIVAL, MM1_SERVICE, seed=SEED + k))
        for k in range(MM1_REPLICATIONS)
    ]
    mm1 = []
    for name, key, values in (
        ("Mean number in system L", "L", [r.mean_wip for r in mm1_runs]),
        ("Mean time in system W (min)", "W", [r.mean_lead_time for r in mm1_runs]),
    ):
        mean, half = confidence_interval(values)
        mm1.append(
            {
                "measure": name,
                "closed_form": q[key],
                "mean": mean,
                "half_width": half,
                "covered": bool(abs(mean - q[key]) <= half),
            }
        )

    traces = []
    for k in range(WELCH_REPLICATIONS):
        cfg = config_from_line(
            42, seed=SEED + 1000 + k, line=line, warmup_months=0, run_months=WELCH_MONTHS
        )
        traces.append(simulate(replace(cfg, trace_bin_min=day)).wip_trace)
    daily = np.mean(traces, axis=0)
    ma = welch_moving_average(daily, WELCH_WINDOW_DAYS)
    monthly = daily.reshape(WELCH_MONTHS, -1).mean(axis=1)
    per_run_quarters = np.asarray(traces).reshape(WELCH_REPLICATIONS, WELCH_MONTHS // 3, -1)
    quarter_se = per_run_quarters.mean(axis=2).std(axis=0, ddof=1) / np.sqrt(WELCH_REPLICATIONS)

    little = []
    for k, aircraft in enumerate(line.aircraft_per_month):
        runs = [
            simulate(config_from_line(aircraft, seed=SEED + 2000 + 100 * k + r, line=line))
            for r in range(LITTLE_REPLICATIONS)
        ]
        wip = float(np.mean([r.mean_wip for r in runs]))
        lam_w = float(np.mean([r.throughput_per_min * r.mean_lead_time for r in runs]))
        little.append(
            {
                "aircraft": aircraft,
                "wip": wip,
                "throughput_x_lead_time": lam_w,
                "relative_gap": (lam_w - wip) / wip,
            }
        )

    return {
        "mm1": {
            "arrival_rate": MM1_ARRIVAL,
            "service_rate": MM1_SERVICE,
            "replications": MM1_REPLICATIONS,
            "rows": mm1,
        },
        "welch": {
            "replications": WELCH_REPLICATIONS,
            "months": WELCH_MONTHS,
            "window_days": WELCH_WINDOW_DAYS,
            "warmup_months": WARMUP_MONTHS,
            "warmup_days": WARMUP_MONTHS * days_per_month,
            "monthly_mean_wip": [float(x) for x in monthly],
            "quarterly_mean_wip": [float(x) for x in per_run_quarters.mean(axis=(0, 2))],
            "quarterly_standard_error": [float(x) for x in quarter_se],
            "daily_mean_wip": [float(x) for x in daily],
            "moving_average": [float(x) for x in ma],
        },
        "little": {"replications": LITTLE_REPLICATIONS, "rows": little},
    }


def _signed_pct(x: float) -> str:
    """Signed percentage with one decimal, without a "-0.0%"."""
    text = f"{x:+.1%}"
    return "0.0%" if text in ("+0.0%", "-0.0%") else text


def render_markdown(v: dict) -> str:
    m, w, li = v["mm1"], v["welch"], v["little"]
    mm1_rows = [
        f"| {r['measure']} | {r['closed_form']:.2f} | {r['mean']:.2f} | "
        f"{r['mean'] - r['half_width']:.2f} to {r['mean'] + r['half_width']:.2f} | "
        f"{'yes' if r['covered'] else 'no'} |"
        for r in m["rows"]
    ]
    little_rows = [
        f"| {r['aircraft']} | {r['wip']:.1f} | {r['throughput_x_lead_time']:.1f} | "
        f"{_signed_pct(r['relative_gap'])} |"
        for r in li["rows"]
    ]
    quarters = w["quarterly_mean_wip"]
    quarter_head = " | ".join(f"Q{i + 1}" for i in range(len(quarters)))
    quarter_vals = " | ".join(f"{x:.1f}" for x in quarters)
    quarter_ses = " | ".join(f"{x:.1f}" for x in w["quarterly_standard_error"])
    return "\n".join(
        [
            "# Model validation",
            "",
            "Generated by `python -m src.validation`; do not edit by hand.",
            "",
            "## M/M/1 against its closed form",
            "",
            "The line model reduced to one station with Poisson arrivals (rate "
            f"{m['arrival_rate']:g} per min), exponential service (rate {m['service_rate']:g} "
            "per min), an unlimited queue, no failures and no rework. Closed form: "
            "L = rho / (1 - rho) and W = 1 / (mu - lambda). "
            f"{m['replications']} replications of 100,000 min after 5,000 min of warm-up.",
            "",
            "| Measure | Closed form | Simulation mean | 95% CI | Closed form inside CI |",
            "|---|---|---|---|---|",
            *mm1_rows,
            "",
            "## Warm-up (Welch's method)",
            "",
            f"Current line at 42 aircraft per month, started empty, {w['replications']} "
            f"replications of {w['months']} months. Daily time-average WIP is averaged across "
            f"replications and smoothed with a {w['window_days']}-day window.",
            "",
            "![Welch plot](figures/welch_wip.png)",
            "",
            f"| Quarter | {quarter_head} |",
            "|---|" + "---|" * len(quarters),
            f"| Mean WIP | {quarter_vals} |",
            f"| Standard error | {quarter_ses} |",
            "",
            f"Chosen warm-up: **{w['warmup_months']} months** ({w['warmup_days']:g} working "
            "days), discarded from every run. The line starts empty and WIP reaches its "
            "long-run level within the first months; after that the quarterly means stay "
            "within a few standard errors of each other. The 12 months are a conservative "
            "margin, chosen when an earlier version of the model (with a rework routing error, "
            "since fixed) showed a much slower approach to steady state.",
            "",
            "## Little's Law on the line",
            "",
            f"WIP against throughput x lead time from the same runs ({li['replications']} "
            f"replications, {w['warmup_months']} months of warm-up, 12 months measured).",
            "",
            "| Aircraft per month | Mean WIP | Throughput x lead time | Relative gap |",
            "|---|---|---|---|",
            *little_rows,
            "",
            "At 47 aircraft the line cannot keep up, so WIP keeps growing during the run; "
            "the gap there comes from panels still in the line at the end of the window, "
            "which count in WIP but not in the lead times of finished panels.",
            "",
        ]
    )


def main() -> None:
    import json

    from src.plots import welch_chart

    v = run_validation()
    TABLE_PATH.parent.mkdir(parents=True, exist_ok=True)
    TABLE_PATH.write_text(json.dumps(v, indent=1), encoding="utf-8")
    REPORT_PATH.write_text(render_markdown(v), encoding="utf-8")
    w = v["welch"]
    welch_chart(
        w["daily_mean_wip"],
        w["moving_average"],
        w["warmup_days"],
        FIGURE_PATH,
        title="From an empty line, WIP reaches its long-run level within the first months",
        eyebrow="Warm-up · Welch's method · 42 aircraft per month",
        source=f"P3 simulation model, {w['replications']} replications, "
        f"{w['window_days']}-day moving average",
    )


if __name__ == "__main__":
    main()
