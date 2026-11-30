import json

import pytest

from src.oee import REPORT_PATH, TABLE_PATH, loss_pareto, render_markdown, station_oee


def test_station_oee_hand_values():
    # 1,000 min: down 10%, busy 70%, blocked 10%, starved 10%; 7 passes of a 100-min
    # station, 1 of them rework. A = 0.9, P = 700 / 900, Q = 6 / 7, OEE = 600 / 1,000.
    r = station_oee(
        {"busy": 0.7, "down": 0.1, "blocked": 0.1, "starved": 0.1},
        processed=7,
        rework=1,
        ideal_min=100,
        run_min=1_000,
    )
    assert r["availability"] == pytest.approx(0.9)
    assert r["performance"] == pytest.approx(700 / 900)
    assert r["quality"] == pytest.approx(6 / 7)
    assert r["oee"] == pytest.approx(0.6)
    assert r["minutes"] == pytest.approx(
        {"value": 600, "down": 100, "blocked": 100, "starved": 100, "speed": 0, "rework": 100}
    )
    assert sum(r["minutes"].values()) == pytest.approx(1_000)


def test_loss_pareto_orders_positive_losses():
    station = {
        "minutes_per_month": {
            "value": 900,
            "down": 30,
            "blocked": 0,
            "starved": 50,
            "speed": -4,
            "rework": 10,
        }
    }
    labels = [label for label, _ in loss_pareto(station)]
    assert labels == [
        "Starved, no panel waiting (performance)",
        "Breakdowns (availability)",
        "Rework passes (quality)",
    ]


def test_committed_report_matches_the_saved_results_and_readme():
    from pathlib import Path

    from src.costs import cost_table
    from src.scenarios import TABLE_PATH as SCENARIOS

    v = json.loads(TABLE_PATH.read_text(encoding="utf-8"))
    scen = json.loads(SCENARIOS.read_text(encoding="utf-8"))
    assert REPORT_PATH.read_text(encoding="utf-8") == render_markdown(v, cost_table(scen), scen)

    a, dbr = v["lines"]["A"], v["lines"]["A-DBR"]
    assert a["bottleneck"] == "S3"
    readme = (Path(__file__).resolve().parents[1] / "README.md").read_text(encoding="utf-8")
    assert f"OEE is {a['stations']['S3']['oee']:.1%}" in readme
    assert f"from {a['lead_time_days']:.1f} to {dbr['lead_time_days']:.1f} working days" in readme
