"""Discrete-event simulation of the assembly line in SimPy.

Model (choices approved for the base model):
- Clock in working minutes only; time outside shifts is not simulated, so everything,
  failure clocks included, is frozen between shifts.
- A kit is released to the queue in front of the first station every release interval
  (push at takt). That queue is unlimited.
- Each task time is lognormal with the task's mean and standard deviation; a station's
  time for a unit is the sum of its task times.
- Finite buffers between stations: a station that finishes a unit waits (blocked) until
  the next buffer has a free slot.
- Time between failures is exponential with the station's MTBF and runs only while the
  station works; repair time is exponential with its MTTR. Work resumes after repair.
- At the end of the last station each unit is defective for station i with probability
  rework_rate[i]. A defective unit goes back, on a priority rework cart outside the
  buffers, to each station that caused a defect, repeats that station's work and then
  returns to the last station for a full retest. Rework is assumed to fix the defect.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import simpy

# Warm-up discarded from every run, chosen from the Welch plot in reports/validation.md.
WARMUP_MONTHS = 12


@dataclass(frozen=True)
class StationSpec:
    id: str
    tasks: tuple[tuple[float, float], ...]  # (mean, sd) per task, minutes
    mtbf_min: float
    mttr_min: float
    rework_rate: float
    service: str = "lognormal"  # or "exponential": each task exponential with its mean


@dataclass(frozen=True)
class SimConfig:
    stations: tuple[StationSpec, ...]
    release_interval: float
    buffer_capacities: tuple[int, ...]  # one per gap between consecutive stations
    warmup_min: float
    run_min: float
    seed: int
    arrival: str = "fixed"  # or "exponential": Poisson releases with mean release_interval
    trace_bin_min: float | None = None  # if set, record time-average WIP per bin


@dataclass(frozen=True)
class SimResult:
    completed: int
    throughput_per_min: float
    mean_lead_time: float
    mean_wip: float
    rework_fraction: float
    station_states: dict[str, dict[str, float]] = field(compare=True)
    wip_trace: tuple[float, ...] = ()  # time-average WIP per trace bin, from time 0
    # Per station, passes finished inside the window: all passes and rework passes.
    station_counts: dict[str, dict[str, int]] = field(default_factory=dict)
    # Per station, time-average number of units waiting in front of it (queue or buffer).
    queue_wip: dict[str, float] = field(default_factory=dict)

    def throughput_per_month(self, minutes_per_month: float) -> float:
        return self.throughput_per_min * minutes_per_month


def lognormal_params(mean: float, sd: float) -> tuple[float, float]:
    """(mu, sigma) of the underlying normal for a lognormal with this mean and sd."""
    sigma2 = math.log(1 + (sd / mean) ** 2)
    return math.log(mean) - sigma2 / 2, math.sqrt(sigma2)


@dataclass
class _Unit:
    released: float
    rework_route: list[int] = field(default_factory=list)
    reworked: bool = False


class _Window:
    """Accumulates time inside the measurement window [start, end]."""

    def __init__(self, start: float, end: float):
        self.start, self.end = start, end

    def overlap(self, t0: float, t1: float) -> float:
        return max(0.0, min(t1, self.end) - max(t0, self.start))


class _Line:
    def __init__(self, cfg: SimConfig):
        self.cfg = cfg
        self.env = simpy.Environment()
        self.rng = np.random.default_rng(cfg.seed)
        self.window = _Window(cfg.warmup_min, cfg.warmup_min + cfg.run_min)
        n = len(cfg.stations)
        if len(cfg.buffer_capacities) != n - 1:
            raise ValueError("need one buffer capacity per gap between stations")
        # inbox[i]: units waiting for station i; priority 0 = rework, 1 = normal flow.
        self.inbox = [simpy.PriorityStore(self.env) for _ in range(n)]
        # slots[i]: free places in the buffer in front of station i (i >= 1).
        self.slots = [None] + [
            simpy.Container(self.env, capacity=c, init=c) for c in cfg.buffer_capacities
        ]
        self.params = [
            [lognormal_params(m, s) if s > 0 else None for m, s in st.tasks] for st in cfg.stations
        ]
        self.states = {
            st.id: dict.fromkeys(("busy", "down", "blocked", "starved"), 0.0) for st in cfg.stations
        }
        self.current = {st.id: ("starved", 0.0) for st in cfg.stations}
        self.counts = {st.id: {"processed": 0, "rework": 0} for st in cfg.stations}
        self.queue = [0] * len(cfg.stations)
        self.queue_area = [0.0] * len(cfg.stations)
        self.queue_since = [0.0] * len(cfg.stations)
        self.lead_times: list[float] = []
        self.reworked = 0
        self.wip = 0
        self.wip_area = 0.0
        self.wip_since = 0.0
        self.seq = 0
        total = cfg.warmup_min + cfg.run_min
        self.bin = cfg.trace_bin_min
        self.trace = np.zeros(math.ceil(total / self.bin)) if self.bin else None
        for spec in cfg.stations:
            if spec.service not in ("lognormal", "exponential"):
                raise ValueError(f"unknown service distribution {spec.service}")
        if cfg.arrival not in ("fixed", "exponential"):
            raise ValueError(f"unknown arrival process {cfg.arrival}")

    # time accounting
    def _enter(self, sid: str, state: str) -> None:
        """Close the station's current state at now and start a new one."""
        prev, t0 = self.current[sid]
        self.states[sid][prev] += self.window.overlap(t0, self.env.now)
        self.current[sid] = (state, self.env.now)

    def _wip_change(self, delta: int) -> None:
        self.wip_area += self.wip * self.window.overlap(self.wip_since, self.env.now)
        if self.trace is not None and self.wip:
            t0, t1 = self.wip_since, self.env.now
            while t0 < t1:
                k = min(int(t0 // self.bin), len(self.trace) - 1)
                edge = min(t1, (k + 1) * self.bin)
                self.trace[k] += self.wip * (edge - t0)
                t0 = edge
        self.wip += delta
        self.wip_since = self.env.now

    def _queue_change(self, i: int, delta: int) -> None:
        self.queue_area[i] += self.queue[i] * self.window.overlap(self.queue_since[i], self.env.now)
        self.queue[i] += delta
        self.queue_since[i] = self.env.now

    def _put(self, i: int, unit: _Unit, priority: int):
        self._queue_change(i, +1)
        self.seq += 1
        return self.inbox[i].put(simpy.PriorityItem((priority, self.seq), unit))

    def _work_time(self, i: int) -> float:
        spec = self.cfg.stations[i]
        if spec.service == "exponential":
            return float(sum(self.rng.exponential(mean) for mean, _ in spec.tasks))
        total = 0.0
        for (mean, _), p in zip(spec.tasks, self.params[i], strict=True):
            total += mean if p is None else self.rng.lognormal(*p)
        return total

    def release(self):
        while True:
            self._wip_change(+1)
            yield self._put(0, _Unit(self.env.now), 1)
            gap = self.cfg.release_interval
            if self.cfg.arrival == "exponential":
                gap = self.rng.exponential(gap)
            yield self.env.timeout(gap)

    def station(self, i: int):
        spec = self.cfg.stations[i]
        last = i == len(self.cfg.stations) - 1
        ttf = self.rng.exponential(spec.mtbf_min) if math.isfinite(spec.mtbf_min) else math.inf
        while True:
            self._enter(spec.id, "starved")
            item = yield self.inbox[i].get()
            self._queue_change(i, -1)
            unit: _Unit = item.item
            is_rework = item.priority[0] == 0
            if i > 0 and not is_rework:
                yield self.slots[i].put(1)  # the unit leaves the buffer

            remaining = self._work_time(i)
            while remaining > 0:
                step = min(remaining, ttf)
                self._enter(spec.id, "busy")
                yield self.env.timeout(step)
                remaining -= step
                ttf -= step
                if ttf <= 0:
                    self._enter(spec.id, "down")
                    yield self.env.timeout(self.rng.exponential(spec.mttr_min))
                    ttf = self.rng.exponential(spec.mtbf_min)

            if self.window.start <= self.env.now <= self.window.end:
                self.counts[spec.id]["processed"] += 1
                self.counts[spec.id]["rework"] += is_rework
            if last:
                yield from self._inspect(unit)
            elif is_rework:  # back on the rework cart: next defective station, then retest
                yield from self._next_rework_stop(unit)
            else:
                self._enter(spec.id, "blocked")
                yield self.slots[i + 1].get(1)
                yield self._put(i + 1, unit, 1)

    def _inspect(self, unit: _Unit):
        if not unit.reworked:
            route = [
                j
                for j, st in enumerate(self.cfg.stations)
                if st.rework_rate > 0 and self.rng.random() < st.rework_rate
            ]
            if route:
                unit.reworked = True
                unit.rework_route = route
                yield from self._next_rework_stop(unit)
                return
        self._wip_change(-1)
        if self.window.start <= self.env.now <= self.window.end:
            self.lead_times.append(self.env.now - unit.released)
            self.reworked += unit.reworked

    def _next_rework_stop(self, unit: _Unit):
        target = unit.rework_route.pop(0) if unit.rework_route else len(self.cfg.stations) - 1
        yield self._put(target, unit, 0)


def simulate(cfg: SimConfig) -> SimResult:
    line = _Line(cfg)
    env = line.env
    env.process(line.release())
    for i in range(len(cfg.stations)):
        env.process(line.station(i))
    env.run(until=line.window.end)
    line._wip_change(0)

    for i, st in enumerate(cfg.stations):
        line._enter(st.id, "starved")  # flush the state open at the end of the run
        line._queue_change(i, 0)
    fractions = {
        sid: {k: v / cfg.run_min for k, v in states.items()} for sid, states in line.states.items()
    }
    done = len(line.lead_times)
    return SimResult(
        completed=done,
        throughput_per_min=done / cfg.run_min,
        mean_lead_time=float(np.mean(line.lead_times)) if done else math.nan,
        mean_wip=line.wip_area / cfg.run_min,
        rework_fraction=line.reworked / done if done else math.nan,
        station_states=fractions,
        wip_trace=tuple(line.trace / cfg.trace_bin_min) if line.trace is not None else (),
        station_counts=line.counts,
        queue_wip={st.id: line.queue_area[i] / cfg.run_min for i, st in enumerate(cfg.stations)},
    )


def config_from_line(
    aircraft_per_month: int,
    seed: int,
    line=None,
    warmup_months: float | None = None,
    run_months: float = 12,
) -> SimConfig:
    """Base-model configuration for the committed line at a given aircraft rate."""
    from src.line import load_line
    from src.takt import takt_time

    line = line or load_line()
    warmup_months = WARMUP_MONTHS if warmup_months is None else warmup_months
    units = aircraft_per_month * line.units_per_aircraft
    month = line.available_minutes_per_month()
    stations = tuple(
        StationSpec(
            id=s.id,
            tasks=tuple((t.mean_min, t.sd_min) for t in line.tasks_at(s.id)),
            mtbf_min=s.mtbf_min,
            mttr_min=s.mttr_min,
            rework_rate=s.rework_rate,
        )
        for s in line.stations
    )
    return SimConfig(
        stations=stations,
        release_interval=takt_time(month, units),
        buffer_capacities=line.buffer_capacities,
        warmup_min=warmup_months * month,
        run_min=run_months * month,
        seed=seed,
    )


# Pilot run of the base model: a few replications to check that the model behaves.

PILOT_SEED = 20261129
PILOT_REPLICATIONS = 5
REPORT_PATH = Path(__file__).resolve().parents[1] / "reports" / "simulation_pilot.md"


def pilot_summary(replications: int = PILOT_REPLICATIONS, seed: int = PILOT_SEED) -> dict:
    """Base model at each aircraft rate of the line, `replications` runs each."""
    from src.line import load_line

    line = load_line()
    month = line.available_minutes_per_month()
    day = line.shifts_per_day * line.net_hours_per_shift * 60
    out = {"month_min": month, "replications": replications, "rates": []}
    for k, (aircraft, units) in enumerate(
        zip(line.aircraft_per_month, line.units_per_month(), strict=True)
    ):
        runs = [
            simulate(config_from_line(aircraft, seed=seed + 1000 * k + r, line=line))
            for r in range(replications)
        ]
        tp = [r.throughput_per_month(month) for r in runs]
        states = {
            s.id: {
                state: float(np.mean([r.station_states[s.id][state] for r in runs]))
                for state in ("busy", "down", "blocked", "starved")
            }
            for s in line.stations
        }
        out["rates"].append(
            {
                "aircraft": aircraft,
                "demand": units,
                "throughput_mean": float(np.mean(tp)),
                "throughput_min": float(min(tp)),
                "throughput_max": float(max(tp)),
                "lead_time_days": float(np.mean([r.mean_lead_time for r in runs])) / day,
                "wip": float(np.mean([r.mean_wip for r in runs])),
                "rework": float(np.mean([r.rework_fraction for r in runs])),
                "states": states,
            }
        )
    return out


def render_markdown(summary: dict) -> str:
    rates = summary["rates"]
    head = " | ".join(f"{r['aircraft']} aircraft (demand {r['demand']})" for r in rates)
    rows = [
        ("Throughput, mean (panels/month)", [f"{r['throughput_mean']:.1f}" for r in rates]),
        (
            "Throughput, range over replications",
            [f"{r['throughput_min']:.1f} to {r['throughput_max']:.1f}" for r in rates],
        ),
        ("Lead time, mean (working days)", [f"{r['lead_time_days']:.1f}" for r in rates]),
        ("WIP, mean (panels released and not finished)", [f"{r['wip']:.1f}" for r in rates]),
        ("Panels reworked", [f"{r['rework']:.1%}" for r in rates]),
    ]
    lines = [
        "# Base simulation model: pilot run",
        "",
        "Generated by `python -m src.simulation`; do not edit by hand. Current line "
        f"(`data/line_definition.yaml`), {summary['replications']} replications per rate, "
        f"seed {PILOT_SEED}, {WARMUP_MONTHS} months of warm-up discarded and 12 months measured "
        f"({summary['month_min']:g} working minutes per month). A pilot checks that the "
        "model behaves; the 30-replication scenario runs come later.",
        "",
        f"| Measure | {head} |",
        "|---|" + "---|" * len(rates),
        *[f"| {name} | " + " | ".join(vals) + " |" for name, vals in rows],
        "",
        "## Share of time per station state (mean over replications)",
        "",
    ]
    for r in rates:
        lines += [
            f"### {r['aircraft']} aircraft per month",
            "",
            "| Station | Busy | Down | Blocked | Starved |",
            "|---|---|---|---|---|",
            *[
                f"| {sid} | "
                + " | ".join(f"{v[s]:.1%}" for s in ("busy", "down", "blocked", "starved"))
                + " |"
                for sid, v in r["states"].items()
            ],
            "",
        ]
    return "\n".join(lines)


def main() -> None:
    REPORT_PATH.write_text(render_markdown(pilot_summary()), encoding="utf-8")


if __name__ == "__main__":
    main()
