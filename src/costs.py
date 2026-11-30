"""Cost per additional unit by scenario.

Monthly cost = one-time investment / amortization months + recurring monthly cost.
Cost per additional panel = monthly cost / extra panels per month over scenario A, where the
extra panels are the paired gain from the scenario runs. When the 95% interval of the gain
includes zero there is no measurable gain and no cost per unit is reported.
"""

from __future__ import annotations

import json
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
COSTS_PATH = ROOT / "data" / "intervention_costs.yaml"
REPORT_PATH = ROOT / "reports" / "costs.md"


def _load(path: Path | str = COSTS_PATH) -> dict:
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def intervention_costs(path: Path | str = COSTS_PATH) -> dict[str, dict]:
    """One-time and monthly cost per scenario; combined scenarios add their parts."""
    raw = _load(path)["interventions"]
    out: dict[str, dict] = {"A": {"one_time": 0, "monthly": 0, "covers": "Current line"}}
    for key, item in raw.items():
        if "combines" in item:
            parts = [raw[k] for k in item["combines"]]
            out[key] = {
                "one_time": sum(p["one_time"] for p in parts),
                "monthly": sum(p["monthly"] for p in parts),
                "covers": " + ".join(item["combines"]),
            }
        else:
            out[key] = {k: item[k] for k in ("one_time", "monthly", "covers")}
    return dict(sorted(out.items()))


def monthly_cost(one_time: float, monthly: float, amortization_months: int) -> float:
    return one_time / amortization_months + monthly


def cost_per_additional_unit(monthly: float, gain: float, gain_half_width: float) -> float | None:
    """Monthly cost per extra panel a month, or None if the gain is not above zero."""
    if gain - gain_half_width <= 0:
        return None
    return monthly / gain


def overtime_hours(demand: float, throughput: float, hours_per_month: float) -> float:
    """Extra line hours a month for a line making `throughput` in `hours_per_month` to
    reach `demand`, at the same hourly rate."""
    return max(0.0, demand / (throughput / hours_per_month) - hours_per_month)


def cost_table(scenarios: dict, path: Path | str = COSTS_PATH) -> dict:
    from src.line import load_line

    raw = _load(path)
    months = raw["amortization_months"]
    costs = intervention_costs(path)
    rows = []
    for s in scenarios["scenarios"]:
        c = costs[s["key"]]
        m = monthly_cost(c["one_time"], c["monthly"], months)
        rows.append(
            {
                "key": s["key"],
                "name": s["name"],
                "one_time": c["one_time"],
                "monthly": c["monthly"],
                "monthly_cost": m,
                "gain": s["gain_vs_a"],
                "gain_half_width": s["gain_half_width"],
                "throughput": s["throughput_mean"],
                "cost_per_unit": None
                if s["key"] == "A"
                else cost_per_additional_unit(m, s["gain_vs_a"], s["gain_half_width"]),
                "shortfall": scenarios["demand"] - s["throughput_mean"],
            }
        )
    ot = raw.get("overtime")
    if ot:
        by_key = {r["key"]: r for r in rows}
        base, a = by_key[ot["on_scenario"]], by_key["A"]
        src = next(s for s in scenarios["scenarios"] if s["key"] == ot["on_scenario"])
        hours = load_line().available_minutes_per_month() / 60
        extra_h = overtime_hours(scenarios["demand"], base["throughput"], hours)
        ot_cost = extra_h * len(src["stations"]) * ot["rate_per_operator_hour"]
        m = base["monthly_cost"] + ot_cost
        gain = scenarios["demand"] - a["throughput"]
        rows.append(
            {
                "key": f"{base['key']}+OT",
                "name": f"Rebalanced + overtime ({extra_h:.1f} h/month)",
                "one_time": base["one_time"],
                "monthly": base["monthly"] + ot_cost,
                "monthly_cost": m,
                "gain": gain,
                "gain_half_width": a.get("gain_half_width", 0.0),
                "throughput": float(scenarios["demand"]),
                "cost_per_unit": m / gain,
                "shortfall": 0.0,
                "overtime_hours": extra_h,
            }
        )
    ranked = sorted(
        (r for r in rows if r["cost_per_unit"] is not None), key=lambda r: r["cost_per_unit"]
    )
    rest = [r for r in rows if r["cost_per_unit"] is None]
    by_key = {r["key"]: r for r in rows}
    b, f = by_key["B"], by_key["F"]
    return {
        "amortization_months": months,
        "demand": scenarios["demand"],
        "rows": ranked + rest,
        # Adding E on top of B: extra monthly cost over extra panels a month.
        "incremental_f_over_b": (f["monthly_cost"] - b["monthly_cost"]) / (f["gain"] - b["gain"]),
    }


def render_markdown(t: dict) -> str:
    def cpu(r: dict) -> str:
        if r["key"] == "A":
            return "–"
        if r["cost_per_unit"] is None:
            return "no measurable gain"
        return f"US$ {r['cost_per_unit']:,.0f}"

    rows = [
        f"| {r['key']} | {r['name']} | {r['one_time']:,.0f} | {r['monthly']:,.0f} | "
        f"{r['monthly_cost']:,.0f} | "
        + (
            "–"
            if r["key"] == "A"
            else f"{r['gain']:+.1f} (to demand)"
            if r["key"].endswith("+OT")
            else f"{r['gain']:+.1f} ± {r['gain_half_width']:.1f}"
        )
        + f" | {cpu(r)} | {r['shortfall']:.1f} |"
        for r in t["rows"]
    ]
    return "\n".join(
        [
            "# Cost per additional unit",
            "",
            "Generated by `python -m src.costs` from `data/intervention_costs.yaml` "
            "(illustrative costs, USD) and the scenario results in "
            "`reports/tables/scenarios.json`; do not edit by hand.",
            "",
            f"Monthly cost = one-time investment / {t['amortization_months']} months + "
            "recurring monthly cost. Cost per additional panel = monthly cost / extra panels "
            "per month over scenario A (paired gain, 95% interval). Scenarios whose gain "
            "interval includes zero have no measurable gain. Ranked by cost per additional "
            "panel.",
            "",
            "| Scenario | Intervention | One-time (USD) | Recurring (USD/month) | "
            f"Monthly cost (USD) | Extra panels/month | Cost per additional panel | "
            f"Short of {t['demand']} (panels/month) |",
            "|---|---|---|---|---|---|---|---|",
            *rows,
            "",
            "The overtime row runs the rebalanced line B for the extra hours it needs to make "
            "the demand at its simulated hourly rate (an estimate, not a simulation run), "
            "paying every operator on the line at the overtime rate; its gain is the full gap "
            "between A and the demand.",
            "",
            f"Adding E on top of B (scenario F over B) costs "
            f"US$ {t['incremental_f_over_b']:,.0f} per extra panel a month.",
            "",
        ]
    )


def main() -> None:
    from src.scenarios import TABLE_PATH

    table = cost_table(json.loads(TABLE_PATH.read_text(encoding="utf-8")))
    REPORT_PATH.write_text(render_markdown(table), encoding="utf-8")


if __name__ == "__main__":
    main()
