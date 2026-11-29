"""Current-state value stream map metrics: inventory days, lead time, value-added ratio."""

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


def render_markdown(line: Line, vsm: VSMInputs, s: VSMSummary) -> str:
    """Current-state VSM as Markdown: Mermaid map, timeline table and summary."""
    loads = line.station_loads()
    avail = line.station_availability()
    points = list(vsm.inventory_units)

    def inv(key: str) -> str:
        label = f"{vsm.inventory_units[key]:g} units<br/>{s.inventory_days[key]:g} d"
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
            '  SUP[["Supplier<br/>weekly delivery"]]',
            f'  CUS[["Final assembly<br/>{s.daily_demand:g} panels/day"]]',
            f'  PC(["Production control<br/>{info.get("production_control", "")}"])',
            *[f"  {inv(k)}" for k in points],
            *nodes,
            f"  {edges}",
            f'  CUS -. "{info.get("customer", "")}" .-> PC',
            f'  PC -. "{info.get("supplier", "")}" .-> SUP',
            '  PC -. "daily release (push)" .-> S1',
            "```",
        ]
    )

    timeline_rows = []
    station_iter = iter(line.stations)
    for key in points:
        timeline_rows.append(f"| Inventory {key} | {s.inventory_days[key]:g} d | |")
        st = next(station_iter, None)
        if st is not None:
            timeline_rows.append(f"| {st.id} {st.name} | | {loads[st.id]:g} min |")

    return "\n".join(
        [
            "# Current-state value stream map",
            "",
            "Illustrative line (see `data/line_definition.yaml` and `data/vsm_current.yaml`). "
            f"Inventory days use the demand at {vsm.demand_rate_aircraft_per_month} aircraft "
            f"per month: {s.daily_demand:g} panels per day over "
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
            f"| **Total** | **{s.total_inventory_days:g} d** | **{s.processing_min:g} min** |",
            "",
            "## Summary",
            "",
            "| Metric | Value |",
            "|---|---|",
            f"| Lead time | {s.lead_time_days:.1f} working days ({s.lead_time_min:g} min) |",
            f"| Processing time | {s.processing_min:g} min |",
            f"| Value-added time | {s.value_added_min:g} min "
            f"(excludes {s.necessary_non_value_added_min:g} min of kitting, tests, "
            "inspection and packing) |",
            f"| **Value-added ratio (headline)** | **{_pct(s.va_ratio)}** |",
            f"| Processing time / lead time | {_pct(s.processing_ratio)} |",
            "",
        ]
    )


def main() -> None:
    from src.line import load_line

    line, vsm = load_line(), load_vsm()
    REPORT_PATH.write_text(render_markdown(line, vsm, summarize(line, vsm)), encoding="utf-8")


if __name__ == "__main__":
    main()
