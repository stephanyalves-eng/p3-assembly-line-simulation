import pytest

from src.line import load_line, parse_line
from src.scenarios import (
    SCENARIOS,
    add_buffer_before,
    bottleneck,
    paired_difference,
    rebalance,
    scale_mttr,
    scale_task_sd,
    scenario_lines,
)

# Hand-made line: S1 = A(10), B(5), MTBF 100, MTTR 10, no defects;
# S2 = C(7), D(3), MTBF 200, MTTR 40, 5% defects.
SMALL = {
    "calendar": {"working_days_per_month": 20, "shifts_per_day": 1, "net_hours_per_shift": 8},
    "demand": {"units_per_aircraft": 2, "aircraft_per_month": [10, 12]},
    "stations": [
        {"id": "S1", "name": "One", "mtbf_min": 100, "mttr_min": 10, "rework_rate": 0.0},
        {"id": "S2", "name": "Two", "mtbf_min": 200, "mttr_min": 40, "rework_rate": 0.05},
    ],
    "buffer_capacities": {"S1-S2": 2},
    "tasks": [
        {"id": "A", "name": "a", "mean_min": 10, "sd_min": 1, "predecessors": [], "station": "S1"},
        {
            "id": "B",
            "name": "b",
            "mean_min": 5,
            "sd_min": 1,
            "predecessors": ["A"],
            "station": "S1",
        },
        {
            "id": "C",
            "name": "c",
            "mean_min": 7,
            "sd_min": 2,
            "predecessors": ["A"],
            "station": "S2",
        },
        {
            "id": "D",
            "name": "d",
            "mean_min": 3,
            "sd_min": 1,
            "predecessors": ["C"],
            "station": "S2",
        },
    ],
}


def test_rebalance_makes_failures_and_defects_follow_the_work():
    # New N1 = {A}: all S1 work -> MTBF 100, MTTR 10, no defects.
    # New N2 = {B, C, D}: failures per min 5/100 + 10/200 = 0.1 over 15 min -> MTBF 150;
    # MTTR weighted by failures (0.05 x 10 + 0.05 x 40) / 0.1 = 25;
    # defects 0 x 5/15 + 0.05 x (7 + 3)/10 = 0.05.
    line = rebalance(parse_line(SMALL), {"N1": ["A"], "N2": ["B", "C", "D"]})
    n1, n2 = line.stations
    assert (n1.mtbf_min, n1.mttr_min, n1.rework_rate) == pytest.approx((100, 10, 0))
    assert (n2.mtbf_min, n2.mttr_min, n2.rework_rate) == pytest.approx((150, 25, 0.05))
    assert line.station_loads() == {"N1": 10, "N2": 15}
    assert line.buffer_capacities == (2,)


def test_rebalance_keeps_line_totals_on_the_committed_line():
    base = load_line()
    b = scenario_lines(base)["B"]

    def failures_per_unit(line):
        return sum(load / line.station(sid).mtbf_min for sid, load in line.station_loads().items())

    def defects_per_unit(line):
        return sum(s.rework_rate for s in line.stations)

    assert failures_per_unit(b) == pytest.approx(failures_per_unit(base))
    assert defects_per_unit(b) == pytest.approx(defects_per_unit(base))
    assert list(b.station_loads().values()) == [97, 96, 96, 96, 72]


def test_bottleneck_is_the_station_with_the_most_work():
    assert bottleneck(load_line()) == "S3"


def test_buffer_is_added_in_front_of_the_bottleneck():
    assert add_buffer_before(load_line(), "S3", 5).buffer_capacities == (6, 15, 3, 4)


def test_scaling_task_sd_and_mttr():
    line = load_line()
    d = scale_task_sd(line, 0.7)
    assert [t.sd_min for t in d.tasks] == pytest.approx([t.sd_min * 0.7 for t in line.tasks])
    e = scale_mttr(line, 0.6, ["S3"])
    assert [s.mttr_min for s in e.stations] == pytest.approx([20, 30, 27, 30, 40])


def test_scenario_set_matches_the_approved_definitions():
    base = load_line()
    lines = scenario_lines(base)
    assert list(lines) == list(SCENARIOS) == ["A", "B", "C", "D", "E", "F", "G"]
    assert lines["A"] == base
    assert lines["C"].buffer_capacities == (6, 15, 3, 4)
    assert lines["D"].tasks[11].sd_min == pytest.approx(7.2 * 0.7)
    assert lines["E"].station("S3").mttr_min == pytest.approx(27)
    # F = B built on E: only the share of failures that came from S3 gets the shorter repair.
    f, b = lines["F"], lines["B"]
    assert [s.mtbf_min for s in f.stations] == pytest.approx([s.mtbf_min for s in b.stations])
    assert f.station("P1").mttr_min == pytest.approx(b.station("P1").mttr_min)
    assert f.station("P2").mttr_min < b.station("P2").mttr_min
    g = lines["G"]
    assert list(g.station_loads().values()) == [75, 82, 74, 72, 82, 72]
    assert g.buffer_capacities == (6, 10, 3, 4, 4)


def test_paired_difference_hand_values():
    # Differences 1, 2, 3, 4, 5: mean 3, half-width 2.7764 x 1.5811 / sqrt(5) = 1.9632.
    mean, half = paired_difference([11, 12, 13, 14, 15], [10, 10, 10, 10, 10])
    assert mean == 3
    assert half == pytest.approx(1.9632, abs=1e-4)


def test_committed_report_and_readme_agree_with_the_saved_results():
    import json
    from pathlib import Path

    from src.scenarios import REPORT_PATH, TABLE_PATH, render_markdown

    v = json.loads(TABLE_PATH.read_text(encoding="utf-8"))
    assert REPORT_PATH.read_text(encoding="utf-8") == render_markdown(v)
    assert [s["key"] for s in v["scenarios"]] == list(SCENARIOS)
    assert all(len(s["replications"]) == v["replications"] for s in v["scenarios"])

    readme = (Path(__file__).resolve().parents[1] / "README.md").read_text(encoding="utf-8")
    for s in v["scenarios"]:
        tp = f"{s['throughput_mean']:.1f} ± {s['throughput_half_width']:.1f}"
        assert f"| {s['key']} {s['name']} | {tp} |" in readme


def test_saved_scenario_lines_match_the_definitions():
    import json

    from src.scenarios import TABLE_PATH

    v = json.loads(TABLE_PATH.read_text(encoding="utf-8"))
    lines = scenario_lines(load_line())
    for s in v["scenarios"]:
        line = lines[s["key"]]
        assert [st["id"] for st in s["stations"]] == [x.id for x in line.stations]
        assert s["buffer_capacities"] == list(line.buffer_capacities)
        for st in s["stations"]:
            assert st["mttr_min"] == pytest.approx(line.station(st["id"]).mttr_min)
