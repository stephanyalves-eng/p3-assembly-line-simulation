"""Line balancing: Ranked Positional Weight heuristic and balance measures."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from pathlib import Path


def successors(preds: Mapping[str, Sequence[str]]) -> dict[str, set[str]]:
    """All tasks reachable from each task through the precedence graph."""
    children: dict[str, set[str]] = {t: set() for t in preds}
    for task, ps in preds.items():
        for p in ps:
            children[p].add(task)

    memo: dict[str, set[str]] = {}

    def reach(task: str) -> set[str]:
        if task not in memo:
            found: set[str] = set()
            for child in children[task]:
                found |= {child} | reach(child)
            memo[task] = found
        return memo[task]

    return {t: reach(t) for t in preds}


def positional_weights(
    times: Mapping[str, float], preds: Mapping[str, Sequence[str]]
) -> dict[str, float]:
    """Task time plus the times of all its direct and indirect successors."""
    succ = successors(preds)
    return {t: times[t] + sum(times[s] for s in succ[t]) for t in times}


def rpw_balance(
    times: Mapping[str, float],
    preds: Mapping[str, Sequence[str]],
    cycle_time: float,
) -> list[list[str]]:
    """Ranked Positional Weight (Helgeson and Birnie, 1961).

    Tasks are ranked by decreasing positional weight (ties keep input order). Each
    station is filled by repeatedly taking the highest-ranked unassigned task whose
    predecessors are all assigned and whose time fits the time left; when none fits,
    a new station is opened.
    """
    too_long = [t for t, x in times.items() if x > cycle_time]
    if too_long:
        raise ValueError(f"tasks longer than the cycle time: {too_long}")

    weights = positional_weights(times, preds)
    ranked = sorted(times, key=lambda t: -weights[t])  # sorted() is stable
    assigned: set[str] = set()
    stations: list[list[str]] = []

    while len(assigned) < len(times):
        station: list[str] = []
        time_left = cycle_time
        placed = True
        while placed:
            placed = False
            for task in ranked:
                if (
                    task not in assigned
                    and all(p in assigned for p in preds[task])
                    and times[task] <= time_left + 1e-9
                ):
                    station.append(task)
                    assigned.add(task)
                    time_left -= times[task]
                    placed = True
                    break
        stations.append(station)
    return stations


def minimum_stations(total_work_content: float, cycle_time: float) -> int:
    """Theoretical minimum number of stations, rounded up."""
    return math.ceil(total_work_content / cycle_time - 1e-9)


def balance_efficiency(station_times: Sequence[float], cycle_time: float) -> float:
    """Sum of station times / (number of stations x cycle time)."""
    return sum(station_times) / (len(station_times) * cycle_time)


def smoothness_index(station_times: Sequence[float]) -> float:
    """sqrt(sum((max station time - station time)^2)); 0 is a perfectly even line."""
    peak = max(station_times)
    return math.sqrt(sum((peak - s) ** 2 for s in station_times))


# Report for the committed line: current balance vs RPW at the 47-aircraft takt.


def line_balancing_summary(line) -> dict:
    """Takt per rate, current balance and the RPW balance at the highest rate's takt."""
    from src.takt import takt_time

    times = {t.id: t.mean_min for t in line.tasks}
    preds = {t.id: list(t.predecessors) for t in line.tasks}
    work = line.total_work_content()
    rates = []
    for aircraft, units in zip(line.aircraft_per_month, line.units_per_month(), strict=True):
        takt = takt_time(line.available_minutes_per_month(), units)
        rates.append(
            {
                "aircraft": aircraft,
                "units": units,
                "takt": takt,
                "min_stations": minimum_stations(work, takt),
            }
        )
    target = rates[-1]["takt"]
    current = {s.id: [t.id for t in line.tasks_at(s.id)] for s in line.stations}
    proposed = {f"P{i + 1}": s for i, s in enumerate(rpw_balance(times, preds, target))}

    def measures(assignment: dict[str, list[str]]) -> dict:
        loads = {k: sum(times[t] for t in v) for k, v in assignment.items()}
        peak = max(loads.values())
        return {
            "assignment": assignment,
            "loads": loads,
            "stations": len(loads),
            "max_load": peak,
            "efficiency": balance_efficiency(list(loads.values()), peak),
            "smoothness": smoothness_index(list(loads.values())),
            "fits_target_takt": peak <= target,
        }

    return {
        "work_content": work,
        "rates": rates,
        "weights": positional_weights(times, preds),
        "current": measures(current),
        "proposed": measures(proposed),
    }


REPORT_PATH = Path(__file__).resolve().parents[1] / "reports" / "balancing.md"


def render_markdown(summary: dict) -> str:
    rates = summary["rates"]
    cur, prop = summary["current"], summary["proposed"]
    target = rates[-1]
    lines = [
        "# Takt and line balancing",
        "",
        "Generated by `python -m src.balancing` from `data/line_definition.yaml`; "
        "do not edit by hand. Times in minutes per panel (mean task times).",
        "",
        "## Takt",
        "",
        "| Aircraft per month | Panels per month | Takt (min) | Minimum stations |",
        "|---|---|---|---|",
        *[
            f"| {r['aircraft']} | {r['units']} | {r['takt']:.1f} | {r['min_stations']} |"
            for r in rates
        ],
        "",
        f"Total work content: {summary['work_content']:g} min.",
        "",
        f"## Current balance vs RPW at the {target['aircraft']}-aircraft takt "
        f"({target['takt']:.1f} min)",
        "",
        "| Measure | Current | RPW proposal |",
        "|---|---|---|",
        f"| Stations | {cur['stations']} | {prop['stations']} |",
        f"| Largest station time (min) | {cur['max_load']:g} | {prop['max_load']:g} |",
        f"| Balance efficiency (vs largest station time) | {cur['efficiency']:.1%} | "
        f"{prop['efficiency']:.1%} |",
        f"| Smoothness index | {cur['smoothness']:.1f} | {prop['smoothness']:.1f} |",
        f"| Fits the {target['takt']:.1f} min takt | "
        f"{'yes' if cur['fits_target_takt'] else 'no'} | "
        f"{'yes' if prop['fits_target_takt'] else 'no'} |",
        "",
        "### Station assignment",
        "",
        "| Station | Tasks | Time (min) |",
        "|---|---|---|",
        *[
            f"| {k} (current) | {', '.join(v)} | {cur['loads'][k]:g} |"
            for k, v in cur["assignment"].items()
        ],
        *[
            f"| {k} (RPW) | {', '.join(v)} | {prop['loads'][k]:g} |"
            for k, v in prop["assignment"].items()
        ],
        "",
        "## Positional weights",
        "",
        "| Task | Weight (min) |",
        "|---|---|",
        *[f"| {t} | {w:g} |" for t, w in sorted(summary["weights"].items(), key=lambda kv: -kv[1])],
        "",
    ]
    return "\n".join(lines)


def main() -> None:
    from src.line import load_line

    REPORT_PATH.write_text(render_markdown(line_balancing_summary(load_line())), encoding="utf-8")


if __name__ == "__main__":
    main()
