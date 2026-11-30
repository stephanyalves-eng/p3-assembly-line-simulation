"""Write docs/CASE_STUDY.md from the saved results, so every number matches the reports.

Usage:
    python -m src.case_study
"""

from __future__ import annotations

import json
from pathlib import Path

from src.balancing import line_balancing_summary
from src.costs import cost_table
from src.line import load_line
from src.vsm import FUTURE_TABLE_PATH, future_summary, load_vsm, summarize

ROOT = Path(__file__).resolve().parents[1]
TABLES = ROOT / "reports" / "tables"
CASE_STUDY_PATH = ROOT / "docs" / "CASE_STUDY.md"


def _load(name: str) -> dict:
    return json.loads((TABLES / name).read_text(encoding="utf-8"))


def facts() -> dict:
    """Every figure the case study and the README result quote."""
    line = load_line()
    scen, oee, val = _load("scenarios.json"), _load("oee.json"), _load("validation.json")
    costs = cost_table(scen)
    bal = line_balancing_summary(line)
    S = {s["key"]: s for s in scen["scenarios"]}
    C = {r["key"]: r for r in costs["rows"]}
    cur = summarize(line, load_vsm())
    fut = future_summary(json.loads(FUTURE_TABLE_PATH.read_text(encoding="utf-8")))
    a, dbr = oee["lines"]["A"], oee["lines"]["A-DBR"]
    return {
        "demand": scen["demand"],
        "S": S,
        "C": C,
        "incremental_f_over_b": costs["incremental_f_over_b"],
        "takt42": bal["rates"][0]["takt"],
        "takt47": bal["rates"][-1]["takt"],
        "current_max": bal["current"]["max_load"],
        "rpw_max": bal["proposed"]["max_load"],
        "current_eff": bal["current"]["efficiency"],
        "rpw_eff": bal["proposed"]["efficiency"],
        "vsm_now": cur,
        "vsm_future": fut,
        "s3": a["stations"]["S3"],
        "dbr": dbr,
        "a_oee": a,
        "mm1": val["mm1"]["rows"],
        "little42": val["little"]["rows"][0],
    }


def render(f: dict) -> str:
    S, C = f["S"], f["C"]
    a, b, ff, g = S["A"], S["B"], S["F"], S["G"]
    s3 = f["s3"]
    m = s3["minutes_per_month"]
    gap = f["demand"] - a["throughput_mean"]
    ot = C["B+OT"]
    l_row, w_row = f["mm1"]

    def ci(s):
        return f"{s['throughput_mean']:.1f} ± {s['throughput_half_width']:.1f}"

    rows = "\n".join(
        f"| {s['key']} {s['name']} | {ci(s)} | "
        + ("–" if s["key"] == "A" else f"{s['gain_vs_a']:+.1f}")
        + " | "
        + (
            "–"
            if s["key"] == "A"
            else "no measurable gain"
            if C[s["key"]]["cost_per_unit"] is None
            else f"US$ {C[s['key']]['cost_per_unit']:,.0f}"
        )
        + " |"
        for s in S.values()
    )
    return f"""# Ramping a subassembly line from 42 to 47 aircraft a month

**Assembly line simulation for rate ramp-up** · Stephany Alves · Signal & Structure

One question, one model, one recommendation: the current line cannot make {f["demand"]} panels a month at 47 aircraft, and the recommended way to get there is to **rebalance the work and shorten repairs on the crimping work** (scenario F), after first releasing kits at the pace of the bottleneck, which costs almost nothing.

> The line is **fictional and illustrative**: tasks, times, failure rates, inventories and costs were written for this project. Only the aircraft rates are public (Boeing Q2 2026 10-Q). The method is the point; no number below is a plant measurement.

---

## 01 — Signal: can the line keep up?

An electrical distribution panel is fitted 4 times per aircraft, so the move from 42 to 47 aircraft a month takes demand from 168 to {f["demand"]} panels in 315 working hours. Takt falls from {f["takt42"]:.1f} to {f["takt47"]:.1f} minutes per panel.

- The bottleneck, S3 (main harness and crimping), needs {f["current_max"]:g} minutes per panel: it fits the 42-aircraft takt and not the 47.
- The current-state value stream has a lead time of {f["vsm_now"].lead_time_days:.1f} working days and a value-added ratio of {f["vsm_now"].va_ratio:.1%}; almost all of the lead time is inventory.
- Simulated at 47 aircraft, the current line makes **{ci(a)} panels a month**, {gap:.0f} short, and the queue of kits waiting to start never stops growing.

## 02 — Structure: how the line was examined

1. **Line data:** 25 tasks with mean, standard deviation and precedence; MTBF, MTTR and rework rate per station; buffers between stations.
2. **Takt and balancing:** the Ranked Positional Weight heuristic, checked against a published example, moves the largest station from {f["current_max"]:g} to {f["rpw_max"]:g} minutes with the same five stations (balance efficiency {f["current_eff"]:.1%} → {f["rpw_eff"]:.1%}).
3. **Discrete-event simulation in SimPy:** lognormal task times, finite buffers that block, breakdowns and repairs, rework sent back to the station that caused it, a 12-month warm-up and 30 replications per scenario with common random numbers.
4. **Validation:** reduced to M/M/1 the model puts the closed-form L = 4 and W = 40 min inside its 95% intervals ({l_row["mean"]:.2f} and {w_row["mean"]:.2f}); WIP equals throughput × lead time at 42 aircraft ({f["little42"]["wip"]:.1f} and {f["little42"]["throughput_x_lead_time"]:.1f}).
5. **Economics and constraints:** cost per additional panel for each intervention, OEE per station, and the five focusing steps of the Theory of Constraints.

## 03 — Decision: what the evidence says

| Scenario at 47 aircraft | Panels/month (95% CI) | Gain over A | Cost per extra panel |
|---|---|---|---|
{rows}
| B + {ot["overtime_hours"]:.1f} h overtime a month (estimate) | {f["demand"]} | {ot["gain"]:+.1f} | US$ {ot["cost_per_unit"]:,.0f} |

- **The gap is capacity, not waste.** S3's OEE is {s3["oee"]:.1%}. Breakdowns ({m["down"]:,.0f} min a month) and rework passes ({m["rework"]:,.0f} min) are almost all of its losses, worth about {(m["down"] + m["rework"]) / f["current_max"]:.0f} panels against a gap of {gap:.0f}.
- **A buffer and standard work do nothing here.** S3 is practically never starved or blocked, so protecting it or smoothing its input cannot raise its output.
- **Rebalancing is the big lever.** B reaches {b["throughput_mean"]:.1f} panels for US$ {C["B"]["cost_per_unit"]:,.0f} per extra panel; shorter repairs on top (F) close the last panel and reach the demand ({ci(ff)}).
- **A sixth station also works** ({ci(g)}) but costs US$ {C["G"]["cost_per_unit"]:,.0f} per extra panel, because it adds two operators for less than one panel beyond B.

**Recommendation (A3):**

1. Release kits at the pace the bottleneck actually delivers. On the current line this alone cuts lead time from {f["a_oee"]["lead_time_days"]:.1f} to {f["dbr"]["lead_time_days"]:.1f} working days at practically the same output.
2. Rebalance the work into five stations of 96 to 97 minutes.
3. Cut repair time on the crimping work by 40% (quick-change tooling, spare parts, repair standard).
4. Track output weekly against {f["demand"]}; if the thin margin is not enough, a little overtime closes the gap ({ot["overtime_hours"]:.1f} hours a month after B).

## 04 — Impact: what changes

| | Current line | Recommended line (F) |
|---|---|---|
| Panels per month at 47 aircraft | {a["throughput_mean"]:.1f} | {ff["throughput_mean"]:.1f} |
| Lead time in the line (working days) | {a["lead_time_mean"]:.1f} | {ff["lead_time_mean"]:.1f} |
| Value-stream lead time (working days) | {f["vsm_now"].lead_time_days:.1f} (at 42) | {f["vsm_future"].lead_time_days:.1f} (at 47) |
| Value-added ratio | {f["vsm_now"].va_ratio:.1%} | {f["vsm_future"].va_ratio:.1%} |
| Monthly cost of the change | – | US$ {C["F"]["monthly_cost"]:,.0f} |

Adding the shorter repairs on top of the rebalance costs US$ {f["incremental_f_over_b"]:,.0f} per extra panel: expensive per unit, but it is what turns "almost" into the demand.

## What I would do with real plant data

- Time-study the tasks and fit their distributions instead of assuming a lognormal with a fixed coefficient of variation.
- Take MTBF and MTTR from maintenance records per machine, not per station, and check whether failures depend on time or on cycles.
- Validate the model against a month of real output and WIP before trusting any scenario.
- Price the interventions with real quotes and labor rates, and add the cost of missed panels so the decision weighs both sides.

## Limitations

- Every input except the aircraft rates is illustrative.
- An earlier model version sent reworked panels back through every downstream station; it was fixed, the reports were regenerated, and the v0.1 release notes say so.
- Rework is assumed to fix the defect at the first attempt; failures are time-based; supplier shortages and shift patterns are not modeled.
- The overtime option is an estimate from the simulated hourly rate, not a simulation run.

## Sources and code

- Demand anchor: [Boeing Form 10-Q, Q2 2026](https://www.sec.gov/Archives/edgar/data/0000012927/000162828026050038/ba-20260630.htm).
- Reports: [VSM current](../reports/vsm_current.md), [balancing](../reports/balancing.md), [validation](../reports/validation.md), [scenarios](../reports/scenarios.md), [costs](../reports/costs.md), [OEE and TOC](../reports/oee_toc.md), [VSM future](../reports/vsm_future.md), [A3](../reports/A3.pdf).
- Generated by `python -m src.case_study` from the saved results; do not edit by hand.
"""


def main() -> None:
    CASE_STUDY_PATH.parent.mkdir(parents=True, exist_ok=True)
    CASE_STUDY_PATH.write_text(render(facts()), encoding="utf-8")


if __name__ == "__main__":
    main()
