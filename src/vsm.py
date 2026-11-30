"""Value stream maps (current and future state): inventory days, lead time, VA ratio."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml

from src.line import Line

VSM_CURRENT = Path(__file__).resolve().parents[1] / "data" / "vsm_current.yaml"


class VSMDefinitionError(ValueError):
    """Raised when the VSM inputs do not match the line definition."""


@dataclass(frozen=True)
class VSMInputs:
    demand_rate_aircraft_per_month: int
    operators_per_station_per_shift: dict[str, int]
    inventory_units: dict[str, float]
    necessary_non_value_added_tasks: tuple[str, ...]
    information_flow: dict[str, str]


@dataclass(frozen=True)
class VSMSummary:
    daily_demand: float
    working_minutes_per_day: float
    inventory_days: dict[str, float]
    total_inventory_days: float
    processing_min: float
    value_added_min: float
    necessary_non_value_added_min: float
    lead_time_min: float
    lead_time_days: float
    va_ratio: float
    processing_ratio: float


def load_vsm(path: Path | str = VSM_CURRENT) -> VSMInputs:
    with open(path, encoding="utf-8") as f:
        return parse_vsm(yaml.safe_load(f))


def parse_vsm(raw: dict) -> VSMInputs:
    return VSMInputs(
        demand_rate_aircraft_per_month=raw["demand_rate_aircraft_per_month"],
        operators_per_station_per_shift=dict(raw["operators_per_station_per_shift"]),
        inventory_units=dict(raw["inventory_units"]),
        necessary_non_value_added_tasks=tuple(raw["necessary_non_value_added_tasks"]),
        information_flow=dict(raw.get("information_flow") or {}),
    )


def summarize(line: Line, vsm: VSMInputs) -> VSMSummary:
    """Inventory days at daily demand; lead time = inventory time + processing time."""
    task_ids = {t.id for t in line.tasks}
    unknown = sorted(set(vsm.necessary_non_value_added_tasks) - task_ids)
    if unknown:
        raise VSMDefinitionError(f"unknown tasks in the VA classification: {unknown}")
    if vsm.demand_rate_aircraft_per_month not in line.aircraft_per_month:
        raise VSMDefinitionError("demand rate is not one of the line's aircraft rates")

    units_per_month = vsm.demand_rate_aircraft_per_month * line.units_per_aircraft
    daily_demand = units_per_month / line.working_days_per_month
    minutes_per_day = line.shifts_per_day * line.net_hours_per_shift * 60

    inventory_days = {k: v / daily_demand for k, v in vsm.inventory_units.items()}
    total_days = sum(inventory_days.values())

    processing = line.total_work_content()
    nnva = sum(t.mean_min for t in line.tasks if t.id in vsm.necessary_non_value_added_tasks)
    value_added = processing - nnva
    lead_time = total_days * minutes_per_day + processing

    return VSMSummary(
        daily_demand=daily_demand,
        working_minutes_per_day=minutes_per_day,
        inventory_days=inventory_days,
        total_inventory_days=total_days,
        processing_min=processing,
        value_added_min=value_added,
        necessary_non_value_added_min=nnva,
        lead_time_min=lead_time,
        lead_time_days=lead_time / minutes_per_day,
        va_ratio=value_added / lead_time,
        processing_ratio=processing / lead_time,
    )


REPORT_PATH = Path(__file__).resolve().parents[1] / "reports" / "vsm_current.md"


def _pct(x: float) -> str:
    return f"{x:.1%}"


def _num(x: float) -> str:
    return f"{x:g}" if float(x).is_integer() else f"{x:.1f}"


def _rate(x: float) -> str:
    return f"{x:g}" if float(x).is_integer() else f"{x:.2f}"


def _days(x: float) -> str:
    return f"{x:g}" if round(x, 3) == x else f"{x:.2f}"


def render_markdown(
    line: Line,
    vsm: VSMInputs,
    s: VSMSummary,
    title: str = "Current-state value stream map",
    intro: str = "Illustrative line (see `data/line_definition.yaml` and "
    "`data/vsm_current.yaml`). ",
) -> str:
    """VSM as Markdown: Mermaid map, timeline table and summary."""
    loads = line.station_loads()
    avail = line.station_availability()
    points = list(vsm.inventory_units)

    def inv(key: str) -> str:
        label = f"{_num(vsm.inventory_units[key])} units<br/>{_days(s.inventory_days[key])} d"
        return key.replace("-", "_") + '[/"' + label + '"\\]'  # trapezoid = inventory

    nodes = []
    for st in line.stations:
        ops = vsm.operators_per_station_per_shift.get(st.id, 0)
        nodes.append(
            f'  {st.id}["<b>{st.id} {st.name}</b><br/>CT {loads[st.id]:g} min<br/>'
            f"Uptime {_pct(avail[st.id])}<br/>Rework {_pct(st.rework_rate)}<br/>"
            f'Operators {ops} per shift<br/>C/O none"]'
        )
    flow = ["SUP", points[0]]
    for i, st in enumerate(line.stations):
        flow.append(st.id)
        if i + 1 < len(line.stations):
            flow.append(f"{st.id}-{line.stations[i + 1].id}")
    flow += [points[-1], "CUS"]
    edges = " --> ".join(p.replace("-", "_") for p in flow)
    info = vsm.information_flow

    mermaid = "\n".join(
        [
            "```mermaid",
            "flowchart LR",
            f'  SUP[["Supplier<br/>{info.get("supplier_delivery", "weekly delivery")}"]]',
            f'  CUS[["Final assembly<br/>{_rate(s.daily_demand)} panels/day"]]',
            f'  PC(["Production control<br/>{info.get("production_control", "")}"])',
            *[f"  {inv(k)}" for k in points],
            *nodes,
            f"  {edges}",
            f'  CUS -. "{info.get("customer", "")}" .-> PC',
            f'  PC -. "{info.get("supplier", "")}" .-> SUP',
            f'  PC -. "{info.get("release", "daily release (push)")}" .-> {line.stations[0].id}',
            "```",
        ]
    )

    timeline_rows = []
    station_iter = iter(line.stations)
    for key in points:
        timeline_rows.append(f"| Inventory {key} | {_days(s.inventory_days[key])} d | |")
        st = next(station_iter, None)
        if st is not None:
            timeline_rows.append(f"| {st.id} {st.name} | | {loads[st.id]:g} min |")

    return "\n".join(
        [
            f"# {title}",
            "",
            intro
            + f"Inventory days use the demand at {vsm.demand_rate_aircraft_per_month} aircraft "
            f"per month: {_rate(s.daily_demand)} panels per day over "
            f"{s.working_minutes_per_day:g} working minutes. "
            "Generated by `python -m src.vsm`; do not edit by hand.",
            "",
            mermaid,
            "",
            "## Timeline",
            "",
            "| Step | Waiting | Processing |",
            "|---|---|---|",
            *timeline_rows,
            f"| **Total** | **{_days(s.total_inventory_days)} d** | **{s.processing_min:g} min** |",
            "",
            "## Summary",
            "",
            "| Metric | Value |",
            "|---|---|",
            f"| Lead time | {s.lead_time_days:.1f} working days ({_num(s.lead_time_min)} min) |",
            f"| Processing time | {s.processing_min:g} min |",
            f"| Value-added time | {s.value_added_min:g} min "
            f"(excludes {s.necessary_non_value_added_min:g} min of kitting, tests, "
            "inspection and packing) |",
            f"| **Value-added ratio (headline)** | **{_pct(s.va_ratio)}** |",
            f"| Processing time / lead time | {_pct(s.processing_ratio)} |",
            "",
        ]
    )


# Future state: scenario F with simulated queues in front of each station.

ROOT = Path(__file__).resolve().parents[1]
VSM_FUTURE = ROOT / "data" / "vsm_future.yaml"
FUTURE_REPORT_PATH = ROOT / "reports" / "vsm_future.md"
FUTURE_TABLE_PATH = ROOT / "reports" / "tables" / "vsm_future.json"
FUTURE_SCENARIO = "F"


def _future_queue(args):
    from src.simulation import config_from_line, simulate

    line, aircraft, seed = args
    return simulate(config_from_line(aircraft, seed=seed, line=line)).queue_wip


def simulate_future_queues(replications: int = 30) -> dict:
    """Mean panels waiting in front of each station of scenario F, with the scenario seeds."""
    from concurrent.futures import ProcessPoolExecutor

    from src.scenarios import SEED, scenario_lines

    raw = yaml.safe_load(VSM_FUTURE.read_text(encoding="utf-8"))
    line = scenario_lines()[FUTURE_SCENARIO]
    jobs = [(line, raw["demand_rate_aircraft_per_month"], SEED + r) for r in range(replications)]
    with ProcessPoolExecutor() as pool:
        runs = list(pool.map(_future_queue, jobs))
    return {
        "scenario": FUTURE_SCENARIO,
        "replications": replications,
        "queue_wip": {sid: sum(r[sid] for r in runs) / len(runs) for sid in runs[0]},
    }


def future_inputs(queues: dict) -> VSMInputs:
    """Kit and finished-goods targets plus the simulated queues between stations."""
    raw = yaml.safe_load(VSM_FUTURE.read_text(encoding="utf-8"))
    q = queues["queue_wip"]
    ids = list(q)
    targets = raw["target_inventory_units"]
    inventory = {"raw_kits": targets["raw_kits"] + round(q[ids[0]], 1)}
    for a, b in zip(ids, ids[1:], strict=False):
        inventory[f"{a}-{b}"] = round(q[b], 1)
    inventory["finished_goods"] = targets["finished_goods"]
    return VSMInputs(
        demand_rate_aircraft_per_month=raw["demand_rate_aircraft_per_month"],
        operators_per_station_per_shift=dict(raw["operators_per_station_per_shift"]),
        inventory_units=inventory,
        necessary_non_value_added_tasks=tuple(raw["necessary_non_value_added_tasks"]),
        information_flow=dict(raw["information_flow"]),
    )


def future_summary(queues: dict) -> VSMSummary:
    from src.scenarios import scenario_lines

    return summarize(scenario_lines()[FUTURE_SCENARIO], future_inputs(queues))


def render_future(queues: dict) -> str:
    from src.scenarios import scenario_lines

    line = scenario_lines()[FUTURE_SCENARIO]
    vsm = future_inputs(queues)
    return render_markdown(
        line,
        vsm,
        summarize(line, vsm),
        title="Future-state value stream map",
        intro="Recommended line: scenario F (Ranked Positional Weight rebalance and shorter "
        "repairs on the work that came from S3), with kits released one per takt and pulled "
        "by final assembly. Kit and finished-goods inventories are targets "
        "(`data/vsm_future.yaml`); the panels between stations are time averages from "
        f"{queues['replications']} simulation replications of scenario F, and the kits "
        "figure adds the simulated queue at the first station to the 16-kit target. ",
    )


def main_future() -> None:
    import json

    queues = simulate_future_queues()
    FUTURE_TABLE_PATH.write_text(json.dumps(queues, indent=1), encoding="utf-8")
    FUTURE_REPORT_PATH.write_text(render_future(queues), encoding="utf-8")


def main() -> None:
    from src.line import load_line

    line, vsm = load_line(), load_vsm()
    REPORT_PATH.write_text(render_markdown(line, vsm, summarize(line, vsm)), encoding="utf-8")
    main_future()


if __name__ == "__main__":
    main()
