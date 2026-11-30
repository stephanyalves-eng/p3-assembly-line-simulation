"""OEE per station from the simulation, loss Pareto at the bottleneck, and the five focusing
steps of the Theory of Constraints with numbers from the model.

Approved OEE definition, per station over the measured window T:
- availability A = (T - down time) / T
- performance P = passes x ideal time / (T - down time), where the ideal time is the
  station's mean work content and passes count first passes and rework passes; blocked,
  starved and speed losses lower P
- quality Q = good passes / passes, where every rework pass is a quality loss
- OEE = A x P x Q = good passes x ideal time / T
"""

from __future__ import annotations

import json
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path

import numpy as np

from src.line import Line
from src.scenarios import AIRCRAFT_PER_MONTH, SEED, scenario_lines

ROOT = Path(__file__).resolve().parents[1]
TABLE_PATH = ROOT / "reports" / "tables" / "oee.json"
REPORT_PATH = ROOT / "reports" / "oee_toc.md"
FIGURE_PATH = ROOT / "reports" / "figures" / "s3_loss_pareto.png"
REPLICATIONS = 30
LOSS_LABELS = {
    "down": "Breakdowns (availability)",
    "blocked": "Blocked by the next buffer (performance)",
    "starved": "Starved, no panel waiting (performance)",
    "speed": "Slower than mean work content (performance)",
    "rework": "Rework passes (quality)",
}


def station_oee(
    states: dict[str, float], processed: int, rework: int, ideal_min: float, run_min: float
) -> dict[str, float]:
    """A, P, Q, OEE and the time breakdown (minutes) for one station and one run."""
    down = states["down"] * run_min
    operating = run_min - down
    good = processed - rework
    availability = operating / run_min
    performance = processed * ideal_min / operating
    quality = good / processed if processed else 0.0
    minutes = {
        "value": good * ideal_min,
        "down": down,
        "blocked": states["blocked"] * run_min,
        "starved": states["starved"] * run_min,
        "speed": states["busy"] * run_min - processed * ideal_min,
        "rework": rework * ideal_min,
    }
    return {
        "availability": availability,
        "performance": performance,
        "quality": quality,
        "oee": availability * performance * quality,
        "minutes": minutes,
    }


def _run(args: tuple[str, Line, int, float | None]) -> dict:
    from src.simulation import config_from_line, simulate

    key, line, seed, release = args
    cfg = config_from_line(AIRCRAFT_PER_MONTH, seed=seed, line=line)
    if release is not None:
        cfg = replace(cfg, release_interval=release)
    r = simulate(cfg)
    loads = line.station_loads()
    month = line.available_minutes_per_month()
    day = line.shifts_per_day * line.net_hours_per_shift * 60
    return {
        "key": key,
        "throughput": r.throughput_per_month(month),
        "lead_time_days": r.mean_lead_time / day,
        "wip": r.mean_wip,
        "busy": {sid: st["busy"] for sid, st in r.station_states.items()},
        "oee": {
            s.id: station_oee(
                r.station_states[s.id],
                r.station_counts[s.id]["processed"],
                r.station_counts[s.id]["rework"],
                loads[s.id],
                cfg.run_min,
            )
            for s in line.stations
        },
        "months_measured": cfg.run_min / month,
    }


def _mean_oee(runs: list[dict], line: Line) -> dict:
    out = {}
    for s in line.stations:
        per = [r["oee"][s.id] for r in runs]
        out[s.id] = {k: float(np.mean([p[k] for p in per])) for k in
                     ("availability", "performance", "quality", "oee")}  # fmt: skip
        months = runs[0]["months_measured"]
        out[s.id]["minutes_per_month"] = {
            k: float(np.mean([p["minutes"][k] for p in per])) / months for k in per[0]["minutes"]
        }
        out[s.id]["busy"] = float(np.mean([r["busy"][s.id] for r in runs]))
    return out


def run_oee(replications: int = REPLICATIONS) -> dict:
    from src.validation import confidence_interval

    lines = scenario_lines()
    scen = json.loads((ROOT / "reports" / "tables" / "scenarios.json").read_text("utf-8"))
    a_tp = next(s["throughput_mean"] for s in scen["scenarios"] if s["key"] == "A")
    month = lines["A"].available_minutes_per_month()
    drum = month / a_tp  # release at the pace the bottleneck actually delivers
    jobs = [(k, lines[k], SEED + r, None) for k in ("A", "B", "F") for r in range(replications)]
    jobs += [("A-DBR", lines["A"], SEED + r, drum) for r in range(replications)]
    with ProcessPoolExecutor() as pool:
        runs = list(pool.map(_run, jobs))

    def summary(key: str, line: Line) -> dict:
        rs = [r for r in runs if r["key"] == key]
        tp, tp_h = confidence_interval([r["throughput"] for r in rs])
        lt, lt_h = confidence_interval([r["lead_time_days"] for r in rs])
        stations = _mean_oee(rs, line)
        neck = max(stations, key=lambda sid: stations[sid]["busy"])
        return {
            "key": key,
            "throughput": tp,
            "throughput_half_width": tp_h,
            "lead_time_days": lt,
            "lead_time_half_width": lt_h,
            "wip": float(np.mean([r["wip"] for r in rs])),
            "bottleneck": neck,
            "stations": stations,
        }

    return {
        "aircraft_per_month": AIRCRAFT_PER_MONTH,
        "replications": replications,
        "drum_release_min": drum,
        "takt_min": month / (AIRCRAFT_PER_MONTH * lines["A"].units_per_aircraft),
        "lines": {
            "A": summary("A", lines["A"]),
            "B": summary("B", lines["B"]),
            "F": summary("F", lines["F"]),
            "A-DBR": summary("A-DBR", lines["A"]),
        },
    }


def loss_pareto(station: dict) -> list[tuple[str, float]]:
    """Loss categories of one station in minutes per month, largest first (positive only)."""
    m = station["minutes_per_month"]
    losses = [(LOSS_LABELS[k], m[k]) for k in LOSS_LABELS if m[k] > 0]
    return sorted(losses, key=lambda x: -x[1])


def render_markdown(v: dict, costs: dict, scen: dict) -> str:
    a, b, f, dbr = (v["lines"][k] for k in ("A", "B", "F", "A-DBR"))
    S = {s["key"]: s for s in scen["scenarios"]}
    C = {r["key"]: r for r in costs["rows"]}
    neck = a["bottleneck"]
    ns = a["stations"][neck]

    def oee_rows(line: dict) -> list[str]:
        return [
            f"| {sid} | {st['availability']:.1%} | {st['performance']:.1%} | "
            f"{st['quality']:.1%} | {st['oee']:.1%} |"
            for sid, st in line["stations"].items()
        ]

    pareto = loss_pareto(ns)
    ideal = S["A"]["stations"][[x["id"] for x in S["A"]["stations"]].index(neck)]["load_min"]
    mins = ns["minutes_per_month"]
    total_loss = sum(m for _, m in pareto)
    cum, pareto_rows = 0.0, []
    for label, minutes in pareto:
        cum += minutes
        pareto_rows.append(f"| {label} | {minutes:,.0f} | {minutes / total_loss:.0%} | "
                           f"{cum / total_loss:.0%} |")  # fmt: skip
    ot = C["B+OT"]
    new_neck = f["bottleneck"]
    return "\n".join(
        [
            "# OEE, loss Pareto and the Theory of Constraints",
            "",
            "Generated by `python -m src.oee` (simulation runs) from the same model, seeds and "
            f"warm-up as `reports/scenarios.md`: {v['aircraft_per_month']} aircraft per month, "
            f"{v['replications']} replications, 12 months measured. Do not edit by hand.",
            "",
            "OEE per station: availability = time not down / total time; performance = passes "
            "x mean work content / time not down (blocked, starved and speed losses); quality "
            "= good passes / passes (rework passes are the loss). OEE = A x P x Q.",
            "",
            "## OEE per station, current line (A)",
            "",
            "| Station | Availability | Performance | Quality | OEE |",
            "|---|---|---|---|---|",
            *oee_rows(a),
            "",
            "## OEE per station, rebalanced line (B)",
            "",
            "| Station | Availability | Performance | Quality | OEE |",
            "|---|---|---|---|---|",
            *oee_rows(b),
            "",
            f"## Loss Pareto at the bottleneck {neck} (current line)",
            "",
            "![Loss Pareto](figures/s3_loss_pareto.png)",
            "",
            "| Loss | Minutes per month | Share of losses | Cumulative |",
            "|---|---|---|---|",
            *pareto_rows,
            "",
            f"{neck}'s OEE is {ns['oee']:.1%}: its losses add up to {total_loss:,.0f} minutes "
            f"a month, worth about {total_loss / ideal:.0f} panels at its "
            f"{ideal:g}-minute work content, while the {scen['demand']}-panel demand needs "
            f"{scen['demand'] - S['A']['throughput_mean']:.0f} more. The gap is capacity, "
            "not waste.",
            "",
            "## The five focusing steps",
            "",
            f"1. **Identify the constraint.** {neck} is busy {ns['busy']:.1%} of the time, "
            f"blocked {mins['blocked']:,.0f} and starved {mins['starved']:,.0f} minutes a "
            "month; the stations before it are blocked behind it and the ones after it wait "
            "for its panels.",
            f"2. **Exploit it.** Shorter repairs at {neck} (scenario E) add "
            f"{S['E']['gain_vs_a']:+.1f} panels a month at US$ {C['E']['cost_per_unit']:,.0f} "
            "per panel; an extra buffer (C) and standard work (D) add nothing measurable.",
            "3. **Subordinate everything else.** Releasing kits at the pace the bottleneck "
            f"actually delivers (every {v['drum_release_min']:.1f} min instead of every "
            f"{v['takt_min']:.1f} min takt, drum-buffer-rope) keeps throughput at "
            f"{dbr['throughput']:.1f} panels a month (push: {a['throughput']:.1f}) and cuts "
            f"lead time from {a['lead_time_days']:.1f} to {dbr['lead_time_days']:.1f} working "
            f"days and WIP from {a['wip']:.0f} to {dbr['wip']:.0f} panels, at almost no cost.",
            "4. **Elevate it.** Rebalancing (B) spreads the bottleneck's work and reaches "
            f"{S['B']['throughput_mean']:.1f} panels a month for US$ "
            f"{C['B']['cost_per_unit']:,.0f} per extra panel. To close the last "
            f"{scen['demand'] - S['B']['throughput_mean']:.1f} panels: "
            f"{ot['overtime_hours']:.1f} hours of "
            f"overtime a month on B (US$ {ot['cost_per_unit']:,.0f} per extra panel), "
            f"shorter repairs on top of B (F, US$ {C['F']['cost_per_unit']:,.0f}) or a sixth "
            f"station (G, US$ {C['G']['cost_per_unit']:,.0f}).",
            f"5. **Go back to step 1.** In the rebalanced line with shorter repairs (F) the "
            f"busiest station is {new_neck} ({f['stations'][new_neck]['busy']:.1%} busy, OEE "
            f"{f['stations'][new_neck]['oee']:.1%}); with every station near "
            f"{min(st['busy'] for sid, st in f['stations'].items() if sid != 'P5'):.0%} busy "
            "except the test station, the line has no single constraint left, so the next "
            "gain needs more capacity (a sixth station) rather than another local fix.",
            "",
        ]
    )


def _pareto_title(pareto: list[tuple[str, float]], neck: str, oee: float) -> str:
    label, minutes = pareto[0]
    share = minutes / sum(m for _, m in pareto)
    short = label.split(" (")[0]
    return f"{short} are {share:.0%} of {neck}'s losses; its OEE is {oee:.0%}"


def main() -> None:
    from src.costs import cost_table
    from src.plots import loss_pareto_chart

    v = run_oee()
    TABLE_PATH.write_text(json.dumps(v, indent=1), encoding="utf-8")
    scen = json.loads((ROOT / "reports" / "tables" / "scenarios.json").read_text("utf-8"))
    REPORT_PATH.write_text(render_markdown(v, cost_table(scen), scen), encoding="utf-8")
    a = v["lines"]["A"]
    neck = a["bottleneck"]
    loss_pareto_chart(
        loss_pareto(a["stations"][neck]),
        FIGURE_PATH,
        title=_pareto_title(loss_pareto(a["stations"][neck]), neck, a["stations"][neck]["oee"]),
        eyebrow=f"Loss Pareto · {neck} · current line at 47 aircraft per month",
        source=f"P3 simulation model, {v['replications']} replications, minutes per month",
    )


if __name__ == "__main__":
    main()
