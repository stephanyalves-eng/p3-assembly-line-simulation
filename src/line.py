"""Load and validate the assembly line definition (tasks, precedence, stations)."""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

import yaml

LINE_DEFINITION = Path(__file__).resolve().parents[1] / "data" / "line_definition.yaml"


class LineDefinitionError(ValueError):
    """Raised when the line definition is inconsistent."""


@dataclass(frozen=True)
class Task:
    id: str
    name: str
    mean_min: float
    sd_min: float
    predecessors: tuple[str, ...]
    station: str


@dataclass(frozen=True)
class Station:
    id: str
    name: str
    mtbf_min: float
    mttr_min: float
    rework_rate: float

    @property
    def availability(self) -> float:
        """Inherent availability MTBF / (MTBF + MTTR)."""
        return self.mtbf_min / (self.mtbf_min + self.mttr_min)


@dataclass(frozen=True)
class Line:
    working_days_per_month: float
    shifts_per_day: int
    net_hours_per_shift: float
    units_per_aircraft: int
    aircraft_per_month: tuple[int, ...]
    stations: tuple[Station, ...]
    tasks: tuple[Task, ...]
    buffer_capacities: tuple[int, ...] = ()  # between consecutive stations, in flow order

    def station(self, station_id: str) -> Station:
        return next(s for s in self.stations if s.id == station_id)

    def tasks_at(self, station_id: str) -> list[Task]:
        return [t for t in self.tasks if t.station == station_id]

    def total_work_content(self) -> float:
        """Sum of mean task times, in minutes per unit."""
        return sum(t.mean_min for t in self.tasks)

    def station_loads(self) -> dict[str, float]:
        """Mean work content per station in the current assignment, minutes per unit."""
        return {s.id: sum(t.mean_min for t in self.tasks_at(s.id)) for s in self.stations}

    def station_load_sd(self) -> dict[str, float]:
        """Standard deviation of station work content, assuming independent task times."""
        return {
            s.id: math.sqrt(sum(t.sd_min**2 for t in self.tasks_at(s.id))) for s in self.stations
        }

    def station_availability(self) -> dict[str, float]:
        return {s.id: s.availability for s in self.stations}

    def available_minutes_per_month(self) -> float:
        return self.working_days_per_month * self.shifts_per_day * self.net_hours_per_shift * 60

    def units_per_month(self) -> list[int]:
        """Unit demand for each aircraft rate in the definition."""
        return [rate * self.units_per_aircraft for rate in self.aircraft_per_month]


def load_line(path: Path | str = LINE_DEFINITION) -> Line:
    with open(path, encoding="utf-8") as f:
        return parse_line(yaml.safe_load(f))


def parse_line(raw: dict) -> Line:
    """Build a Line from its raw dictionary form and validate it."""
    stations = tuple(Station(**s) for s in raw["stations"])
    tasks = tuple(
        Task(**{**t, "predecessors": tuple(t.get("predecessors") or ())}) for t in raw["tasks"]
    )
    calendar, demand = raw["calendar"], raw["demand"]
    line = Line(
        working_days_per_month=calendar["working_days_per_month"],
        shifts_per_day=calendar["shifts_per_day"],
        net_hours_per_shift=calendar["net_hours_per_shift"],
        units_per_aircraft=demand["units_per_aircraft"],
        aircraft_per_month=tuple(demand["aircraft_per_month"]),
        stations=stations,
        tasks=tasks,
        buffer_capacities=_buffers(raw.get("buffer_capacities"), stations),
    )
    _validate(line)
    return line


def _buffers(raw: dict | None, stations: tuple[Station, ...]) -> tuple[int, ...]:
    """Buffer capacities keyed "S1-S2", ... returned in flow order."""
    if raw is None:
        return ()
    keys = [f"{a.id}-{b.id}" for a, b in zip(stations, stations[1:], strict=False)]
    if sorted(raw) != sorted(keys):
        raise LineDefinitionError(f"buffer_capacities must have exactly the keys {keys}")
    caps = tuple(raw[k] for k in keys)
    if any(not isinstance(c, int) or c < 1 for c in caps):
        raise LineDefinitionError("buffer capacities must be positive integers")
    return caps


def _validate(line: Line) -> None:
    station_ids = [s.id for s in line.stations]
    task_ids = [t.id for t in line.tasks]
    for kind, ids in (("station", station_ids), ("task", task_ids)):
        if len(set(ids)) != len(ids):
            raise LineDefinitionError(f"duplicate {kind} ids")

    for s in line.stations:
        if s.mtbf_min <= 0 or s.mttr_min <= 0:
            raise LineDefinitionError(f"{s.id}: MTBF and MTTR must be positive")
        if not 0 <= s.rework_rate < 1:
            raise LineDefinitionError(f"{s.id}: rework rate must be in [0, 1)")

    order = {sid: i for i, sid in enumerate(station_ids)}
    known = set(task_ids)
    for t in line.tasks:
        if t.mean_min <= 0 or t.sd_min < 0:
            raise LineDefinitionError(f"{t.id}: mean must be positive and sd non-negative")
        if t.station not in order:
            raise LineDefinitionError(f"{t.id}: unknown station {t.station}")
        for p in t.predecessors:
            if p not in known:
                raise LineDefinitionError(f"{t.id}: unknown predecessor {p}")

    for sid in station_ids:
        if not line.tasks_at(sid):
            raise LineDefinitionError(f"station {sid} has no tasks")

    _check_acyclic(line.tasks)

    by_id = {t.id: t for t in line.tasks}
    for t in line.tasks:
        for p in t.predecessors:
            if order[by_id[p].station] > order[t.station]:
                raise LineDefinitionError(
                    f"precedence broken: {p} ({by_id[p].station}) must not come after "
                    f"{t.id} ({t.station})"
                )


def _check_acyclic(tasks: tuple[Task, ...]) -> None:
    """Kahn's algorithm: every task must be removable in some topological order."""
    remaining = {t.id: set(t.predecessors) for t in tasks}
    while remaining:
        ready = [tid for tid, preds in remaining.items() if not preds]
        if not ready:
            raise LineDefinitionError(f"precedence cycle among {sorted(remaining)}")
        for tid in ready:
            del remaining[tid]
        for preds in remaining.values():
            preds.difference_update(ready)
