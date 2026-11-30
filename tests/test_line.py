import copy

import pytest

from src.line import LINE_DEFINITION, Line, LineDefinitionError, load_line, parse_line

# Hand-made line, small enough to check by hand:
# A(10) -> B(5), A -> C(7), B and C -> D(3); S1 = A, B; S2 = C, D.
SMALL = {
    "calendar": {"working_days_per_month": 20, "shifts_per_day": 1, "net_hours_per_shift": 8},
    "demand": {"units_per_aircraft": 2, "aircraft_per_month": [10, 12]},
    "stations": [
        {"id": "S1", "name": "One", "mtbf_min": 90, "mttr_min": 10, "rework_rate": 0.0},
        {"id": "S2", "name": "Two", "mtbf_min": 190, "mttr_min": 10, "rework_rate": 0.05},
    ],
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
            "sd_min": 1,
            "predecessors": ["A"],
            "station": "S2",
        },
        {
            "id": "D",
            "name": "d",
            "mean_min": 3,
            "sd_min": 0.5,
            "predecessors": ["B", "C"],
            "station": "S2",
        },
    ],
}


def small(**changes):
    raw = copy.deepcopy(SMALL)
    for key, value in changes.items():
        raw[key] = value
    return raw


def test_small_line_totals_match_hand_calculation():
    line = parse_line(SMALL)
    assert line.total_work_content() == 25
    assert line.station_loads() == {"S1": 15, "S2": 10}
    assert line.station_availability() == {"S1": pytest.approx(0.9), "S2": pytest.approx(0.95)}
    assert line.available_minutes_per_month() == 20 * 8 * 60
    assert line.units_per_month() == [20, 24]


def test_station_load_sd_adds_variances_of_its_tasks():
    line = parse_line(SMALL)
    assert line.station_load_sd()["S2"] == pytest.approx((1 + 0.25) ** 0.5)


def test_rejects_a_precedence_cycle():
    raw = small()
    raw["tasks"][0]["predecessors"] = ["D"]
    with pytest.raises(LineDefinitionError, match="cycle"):
        parse_line(raw)


def test_rejects_an_unknown_predecessor():
    raw = small()
    raw["tasks"][1]["predecessors"] = ["Z"]
    with pytest.raises(LineDefinitionError, match="unknown predecessor"):
        parse_line(raw)


def test_rejects_a_task_placed_before_its_predecessor_station():
    raw = small()
    raw["tasks"][0]["station"] = "S2"  # A in S2, but its successor B stays in S1
    with pytest.raises(LineDefinitionError, match="precedence"):
        parse_line(raw)


def test_rejects_an_unknown_station():
    raw = small()
    raw["tasks"][2]["station"] = "S9"
    with pytest.raises(LineDefinitionError, match="unknown station"):
        parse_line(raw)


def test_rejects_duplicate_task_ids():
    raw = small()
    raw["tasks"][1]["id"] = "A"
    with pytest.raises(LineDefinitionError, match="duplicate"):
        parse_line(raw)


@pytest.mark.parametrize(
    ("field", "value"),
    [("mean_min", 0), ("sd_min", -1)],
)
def test_rejects_non_positive_task_times(field, value):
    raw = small()
    raw["tasks"][0][field] = value
    with pytest.raises(LineDefinitionError):
        parse_line(raw)


@pytest.mark.parametrize(
    ("field", "value"),
    [("mtbf_min", 0), ("mttr_min", -5), ("rework_rate", 1.2)],
)
def test_rejects_invalid_station_parameters(field, value):
    raw = small()
    raw["stations"][1][field] = value
    with pytest.raises(LineDefinitionError):
        parse_line(raw)


def test_rejects_a_station_without_tasks():
    raw = small()
    raw["stations"].append(
        {"id": "S3", "name": "Empty", "mtbf_min": 100, "mttr_min": 1, "rework_rate": 0}
    )
    with pytest.raises(LineDefinitionError, match="no tasks"):
        parse_line(raw)


# The committed illustrative line, checked against the approved hand totals.


@pytest.fixture(scope="module")
def line() -> Line:
    return load_line(LINE_DEFINITION)


def test_committed_line_has_25_tasks_and_5_stations(line):
    assert len(line.tasks) == 25
    assert [s.id for s in line.stations] == ["S1", "S2", "S3", "S4", "S5"]


def test_committed_line_work_content_and_current_balance(line):
    assert line.total_work_content() == 457
    assert line.station_loads() == {"S1": 80, "S2": 88, "S3": 104, "S4": 98, "S5": 87}


def test_committed_line_calendar_and_demand(line):
    assert line.available_minutes_per_month() == 21 * 2 * 7.5 * 60
    assert line.units_per_month() == [168, 188]


def test_committed_line_availability_of_the_bottleneck(line):
    assert line.station_availability()["S3"] == pytest.approx(1200 / 1245)


def test_committed_line_inspection_station_has_no_rework(line):
    assert line.station("S5").rework_rate == 0


def test_buffer_capacities_follow_flow_order(line):
    assert line.buffer_capacities == (6, 10, 3, 4)


def test_rejects_buffers_that_do_not_match_the_station_gaps():
    raw = small(buffer_capacities={"S1-S3": 2})
    with pytest.raises(LineDefinitionError, match="buffer_capacities"):
        parse_line(raw)
