"""Scenarios A to F at the 47-aircraft rate, with replications and confidence intervals.

Approved definitions:
- A base: the current line.
- B rebalanced: the Ranked Positional Weight balance at the 47-aircraft takt. Failures and
  defects follow the work: each task keeps the failure intensity per working minute of the
  station it came from, a new station's MTTR is the failure-weighted mean of its sources,
  and each station's defect rate is shared among its tasks by time.
- C extra buffer: 5 more places in the buffer in front of the bottleneck.
- D standard work: every task's standard deviation 30% lower.
- E TPM/SMED: MTTR 40% lower at the bottleneck.
- F rebalanced + TPM/SMED: B built on E.
- G six stations: the Ranked Positional Weight balance at an 82-minute cycle, which needs a
  sixth station (one more operator per shift), with the same rule as B and a new 4-place
  buffer in front of the added station.
All scenarios use the same seeds per replication (common random numbers).
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path

import numpy as np

from src.line import Line, Station, Task, load_line
from src.validation import confidence_interval

SCENARIOS = {
    "A": "Base (current line)",
    "B": "Rebalanced (RPW)",
    "C": "Extra buffer before the bottleneck (+5)",
    "D": "Standard work (task SD -30%)",
    "E": "TPM/SMED at the bottleneck (MTTR -40%)",
    "F": "Rebalanced + TPM/SMED (B + E)",
    "G": "Six stations (RPW at 82 min)",
}
AIRCRAFT_PER_MONTH = 47
REPLICATIONS = 30
SEED = 20261201
EXTRA_BUFFER = 5
SD_FACTOR = 0.7
MTTR_FACTOR = 0.6
SIX_STATION_CYCLE = 82
NEW_BUFFER = 4

ROOT = Path(__file__).resolve().parents[1]
TABLE_PATH = ROOT / "reports" / "tables" / "scenarios.json"
REPORT_PATH = ROOT / "reports" / "scenarios.md"
FIGURE_PATH = ROOT / "reports" / "figures" / "scenarios_throughput.png"


# Line transformations


def bottleneck(line: Line) -> str:
    loads = line.station_loads()
    return max(loads, key=loads.get)


def add_buffer_before(line: Line, station_id: str, extra: int) -> Line:
    ids = [s.id for s in line.stations]
    gap = ids.index(station_id) - 1
    if gap < 0:
        raise ValueError("the first station has no buffer in front of it")
    caps = list(line.buffer_capacities)
    caps[gap] += extra
    return replace(line, buffer_capacities=tuple(caps))


def scale_task_sd(line: Line, factor: float) -> Line:
    return replace(line, tasks=tuple(replace(t, sd_min=t.sd_min * factor) for t in line.tasks))


def scale_mttr(line: Line, factor: float, station_ids: Sequence[str]) -> Line:
    stations = tuple(
        replace(s, mttr_min=s.mttr_min * factor) if s.id in station_ids else s
        for s in line.stations
    )
    return replace(line, stations=stations)


def rebalance(line: Line, assignment: Mapping[str, Sequence[str]]) -> Line:
    """Reassign tasks to new stations; failures and defects follow the work."""
    task = {t.id: t for t in line.tasks}
    origin = {s.id: s for s in line.stations}
    load = line.station_loads()
    stations = []
    for sid, tids in assignment.items():
        work = sum(task[t].mean_min for t in tids)
        failures = {t: task[t].mean_min / origin[task[t].station].mtbf_min for t in tids}
        rate = sum(failures.values())  # expected failures per unit at this station
        mttr = sum(failures[t] * origin[task[t].station].mttr_min for t in tids) / rate
        rework = sum(
            origin[task[t].station].rework_rate * task[t].mean_min / load[task[t].station]
            for t in tids
        )
        stations.append(Station(sid, f"Rebalanced station {sid}", work / rate, mttr, rework))
    new_station = {t: sid for sid, tids in assignment.items() for t in tids}
    tasks = tuple(
        Task(t.id, t.name, t.mean_min, t.sd_min, t.predecessors, new_station[t.id])
        for t in line.tasks
    )
    return replace(line, stations=tuple(stations), tasks=tasks)


def scenario_lines(base: Line | None = None) -> dict[str, Line]:
    from src.balancing import line_balancing_summary, rpw_balance

    base = base or load_line()
    proposal = line_balancing_summary(base)["proposed"]["assignment"]
    times = {t.id: t.mean_min for t in base.tasks}
    preds = {t.id: list(t.predecessors) for t in base.tasks}
    six = {f"P{i + 1}": s for i, s in enumerate(rpw_balance(times, preds, SIX_STATION_CYCLE))}
    g = rebalance(base, six)
    g = replace(g, buffer_capacities=base.buffer_capacities + (NEW_BUFFER,))
    neck = bottleneck(base)
    e = scale_mttr(base, MTTR_FACTOR, [neck])
    return {
        "A": base,
        "B": rebalance(base, proposal),
        "C": add_buffer_before(base, neck, EXTRA_BUFFER),
        "D": scale_task_sd(base, SD_FACTOR),
        "E": e,
        "F": rebalance(e, proposal),
        "G": g,
    }


# Statistics


def paired_difference(
    x: Sequence[float], y: Sequence[float], level: float = 0.95
) -> tuple[float, float]:
    """Mean and t half-width of x - y, replication by replication (common random numbers)."""
    return confidence_interval(np.asarray(x, float) - np.asarray(y, float), level)


# Runs


def _run_one(args: tuple[str, Line, int]) -> dict:
    from src.simulation import config_from_line, simulate

    key, line, seed = args
    r = simulate(config_from_line(AIRCRAFT_PER_MONTH, seed=seed, line=line))
    month = line.available_minutes_per_month()
    day = line.shifts_per_day * line.net_hours_per_shift * 60
    return {
        "scenario": key,
        "seed": seed,
        "throughput": r.throughput_per_month(month),
        "lead_time_days": r.mean_lead_time / day,
        "wip": r.mean_wip,
        "rework": r.rework_fraction,
        "station_states": r.station_states,
    }


def run_scenarios(replications: int = REPLICATIONS) -> dict:
    lines = scenario_lines()
    jobs = [(k, line, SEED + r) for k, line in lines.items() for r in range(replications)]
    with ProcessPoolExecutor() as pool:
        runs = list(pool.map(_run_one, jobs))
    base = lines["A"]
    demand = AIRCRAFT_PER_MONTH * base.units_per_aircraft
    a_tp = [r["throughput"] for r in runs if r["scenario"] == "A"]
    out = {
        "aircraft_per_month": AIRCRAFT_PER_MONTH,
        "demand": demand,
        "replications": replications,
        "seed": SEED,
        "scenarios": [],
    }
    for key, line in lines.items():
        rs = [r for r in runs if r["scenario"] == key]
        tp = [r["throughput"] for r in rs]
        tp_mean, tp_half = confidence_interval(tp)
        lt_mean, lt_half = confidence_interval([r["lead_time_days"] for r in rs])
        gain, gain_half = paired_difference(tp, a_tp) if key != "A" else (0.0, 0.0)
        out["scenarios"].append(
            {
                "key": key,
                "name": SCENARIOS[key],
                "throughput_mean": tp_mean,
                "throughput_half_width": tp_half,
                "lead_time_mean": lt_mean,
                "lead_time_half_width": lt_half,
                "wip_mean": float(np.mean([r["wip"] for r in rs])),
                "gain_vs_a": gain,
                "gain_half_width": gain_half,
                # Kits are released at the demand rate, so throughput cannot exceed demand:
                # a scenario meets it when its interval reaches the demand.
                "meets_demand": bool(tp_mean + tp_half >= demand),
                "stations": [
                    {
                        "id": s.id,
                        "load_min": line.station_loads()[s.id],
                        "mtbf_min": s.mtbf_min,
                        "mttr_min": s.mttr_min,
                        "rework_rate": s.rework_rate,
                    }
                    for s in line.stations
                ],
                "buffer_capacities": list(line.buffer_capacities),
                "station_states": {
                    s.id: {
                        state: float(np.mean([r["station_states"][s.id][state] for r in rs]))
                        for state in ("busy", "down", "blocked", "starved")
                    }
                    for s in line.stations
                },
                "replications": [
                    {k: r[k] for k in ("seed", "throughput", "lead_time_days", "wip", "rework")}
                    for r in rs
                ],
            }
        )
    return out


# Report


def render_markdown(v: dict) -> str:
    rows = [
        f"| {s['key']} | {s['name']} | {s['throughput_mean']:.1f} ± "
        f"{s['throughput_half_width']:.1f} | "
        + ("–" if s["key"] == "A" else f"{s['gain_vs_a']:+.1f} ± {s['gain_half_width']:.1f}")
        + f" | {s['lead_time_mean']:.1f} ± {s['lead_time_half_width']:.1f} | "
        f"{s['wip_mean']:.0f} | {'yes' if s['meets_demand'] else 'no'} |"
        for s in v["scenarios"]
    ]
    b = next(s for s in v["scenarios"] if s["key"] == "B")
    station_rows = [
        f"| {st['id']} | {st['load_min']:g} | {st['mtbf_min']:.0f} | {st['mttr_min']:.1f} | "
        f"{st['rework_rate']:.2%} |"
        for st in b["stations"]
    ]
    return "\n".join(
        [
            "# Scenarios at 47 aircraft per month",
            "",
            "Generated by `python -m src.scenarios`; do not edit by hand. Demand "
            f"{v['demand']} panels per month (kit released every takt). "
            f"{v['replications']} replications per scenario with the same seeds in every "
            "scenario (common random numbers), 12 months of warm-up and 12 months measured. "
            "Intervals are 95% t intervals; the gain over A is computed replication by "
            "replication. Kits are released at the demand rate, so a scenario "
            "meets the demand when the upper end of its throughput interval reaches it.",
            "",
            "![Throughput by scenario](figures/scenarios_throughput.png)",
            "",
            "| Scenario | Intervention | Throughput (panels/month) | Gain over A | "
            "Lead time (working days) | Mean WIP | Meets 188 |",
            "|---|---|---|---|---|---|---|",
            *rows,
            "",
            "## Scenario definitions",
            "",
            "- **B:** tasks reassigned by the Ranked Positional Weight balance at the "
            "47-aircraft takt (`reports/balancing.md`). Failures and defects follow the work: "
            "each task keeps the failure intensity per working minute of its original station, "
            "a station's MTTR is the failure-weighted mean of its sources, and each original "
            "station's defect rate is shared among its tasks by time.",
            f"- **C:** {EXTRA_BUFFER} more places in the buffer in front of the bottleneck S3.",
            f"- **D:** every task's standard deviation multiplied by {SD_FACTOR:g}.",
            f"- **E:** S3's MTTR multiplied by {MTTR_FACTOR:g} (45 to 27 min).",
            "- **F:** B applied to the line of E, so only failures that come from S3's work "
            "get the shorter repair.",
            f"- **G:** the Ranked Positional Weight balance at a {SIX_STATION_CYCLE}-minute "
            "cycle, which needs six stations (one more operator per shift); same rule as B, "
            f"and a new {NEW_BUFFER}-place buffer in front of the added station.",
            "",
            "Rebalanced stations (B):",
            "",
            "| Station | Work (min) | MTBF (min) | MTTR (min) | Defect rate |",
            "|---|---|---|---|---|",
            *station_rows,
            "",
        ]
    )


def _meets_title(keys: list[str], demand: int) -> str:
    verb = "reaches" if len(keys) == 1 else "reach"
    return f"Only {' and '.join(keys)} {verb} the {demand}-panel demand"


def main() -> None:
    from src.plots import scenario_chart

    v = run_scenarios()
    TABLE_PATH.parent.mkdir(parents=True, exist_ok=True)
    TABLE_PATH.write_text(json.dumps(v, indent=1), encoding="utf-8")
    REPORT_PATH.write_text(render_markdown(v), encoding="utf-8")
    best = max(v["scenarios"], key=lambda s: s["throughput_mean"])
    scenario_chart(
        v["scenarios"],
        v["demand"],
        FIGURE_PATH,
        title=(
            f"No scenario reaches {v['demand']}; the best, {best['key']}, gives "
            f"{best['throughput_mean']:.0f} panels a month"
            if not any(s["meets_demand"] for s in v["scenarios"])
            else _meets_title([s["key"] for s in v["scenarios"] if s["meets_demand"]], v["demand"])
        ),
        eyebrow="Scenarios · 47 aircraft per month · throughput with 95% CI",
        source=f"P3 simulation model, {v['replications']} replications per scenario",
    )


if __name__ == "__main__":
    main()
