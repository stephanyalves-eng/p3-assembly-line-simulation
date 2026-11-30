import json

import pytest

from src.costs import (
    COSTS_PATH,
    REPORT_PATH,
    cost_per_additional_unit,
    cost_table,
    intervention_costs,
    monthly_cost,
    overtime_hours,
    render_markdown,
)
from src.scenarios import TABLE_PATH


def test_monthly_cost_spreads_the_investment():
    assert monthly_cost(60_000, 0, 24) == 2_500
    assert monthly_cost(35_000, 1_500, 24) == pytest.approx(2_958.33, abs=0.01)


def test_cost_per_additional_unit_hand_values():
    # 2,500 a month for 12.5 more panels a month -> 200 per panel.
    assert cost_per_additional_unit(2_500, gain=12.5, gain_half_width=0.4) == 200


def test_no_cost_per_unit_when_the_gain_interval_includes_zero():
    assert cost_per_additional_unit(625, gain=-0.2, gain_half_width=0.5) is None
    assert cost_per_additional_unit(625, gain=0.3, gain_half_width=0.5) is None


def test_combined_intervention_adds_its_parts():
    costs = intervention_costs()
    assert costs["F"]["one_time"] == costs["B"]["one_time"] + costs["E"]["one_time"]
    assert costs["F"]["monthly"] == costs["B"]["monthly"] + costs["E"]["monthly"]
    assert costs["A"] == {"one_time": 0, "monthly": 0, "covers": "Current line"}


def test_approved_cost_figures():
    costs = intervention_costs(COSTS_PATH)
    assert {k: (c["one_time"], c["monthly"]) for k, c in costs.items()} == {
        "A": (0, 0),
        "B": (60_000, 0),
        "C": (15_000, 0),
        "D": (40_000, 2_000),
        "E": (35_000, 1_500),
        "F": (95_000, 1_500),
        "G": (80_000, 9_000),
    }


def test_committed_report_matches_the_generator_and_readme():
    from pathlib import Path

    table = cost_table(json.loads(TABLE_PATH.read_text(encoding="utf-8")))
    assert REPORT_PATH.read_text(encoding="utf-8") == render_markdown(table)
    readme = (Path(__file__).resolve().parents[1] / "README.md").read_text(encoding="utf-8")
    ranked = [r for r in table["rows"] if r["cost_per_unit"] is not None]
    assert ranked == sorted(ranked, key=lambda r: r["cost_per_unit"])
    for r in ranked:
        assert f"US$ {r['cost_per_unit']:,.0f}" in readme


def test_overtime_hours_hand_values():
    # 180 panels in 315 h -> 188 panels need 188 / (180 / 315) = 329 h, 14 more.
    assert overtime_hours(188, 180, 315) == pytest.approx(14.0)
    assert overtime_hours(188, 190, 315) == 0
