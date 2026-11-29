import pytest

from src.line import load_line
from src.vsm import VSM_CURRENT, load_vsm, summarize

# Approved hand calculation (42 aircraft/month, 8 panels/day, 900 working min/day):
# inventory days = 40/8 + 6/8 + 10/8 + 3/8 + 4/8 + 16/8 = 9.875
# processing = 457 min; value-added = 457 - (12 + 15 + 14 + 22 + 12 + 8) = 374 min
# lead time = 9.875 * 900 + 457 = 9344.5 min


@pytest.fixture(scope="module")
def summary():
    return summarize(load_line(), load_vsm(VSM_CURRENT))


def test_daily_demand_and_working_minutes_per_day(summary):
    assert summary.daily_demand == 8
    assert summary.working_minutes_per_day == 900


def test_inventory_days_per_point(summary):
    assert summary.inventory_days == {
        "raw_kits": 5,
        "S1-S2": 0.75,
        "S2-S3": 1.25,
        "S3-S4": 0.375,
        "S4-S5": 0.5,
        "finished_goods": 2,
    }
    assert summary.total_inventory_days == pytest.approx(9.875)


def test_processing_and_value_added_times(summary):
    assert summary.processing_min == 457
    assert summary.value_added_min == 374
    assert summary.necessary_non_value_added_min == 83


def test_lead_time_and_value_added_ratios(summary):
    assert summary.lead_time_min == pytest.approx(9344.5)
    assert summary.lead_time_days == pytest.approx(9344.5 / 900)
    assert summary.va_ratio == pytest.approx(374 / 9344.5)  # headline, about 4.0%
    assert summary.processing_ratio == pytest.approx(457 / 9344.5)  # about 4.9%


def test_rejects_unknown_task_in_value_added_classification():
    from src.vsm import VSMDefinitionError, parse_vsm

    raw = {
        "demand_rate_aircraft_per_month": 42,
        "operators_per_station_per_shift": {"S1": 1},
        "inventory_units": {"raw_kits": 1},
        "necessary_non_value_added_tasks": ["T99"],
    }
    with pytest.raises(VSMDefinitionError, match="T99"):
        summarize(load_line(), parse_vsm(raw))


def test_committed_report_matches_the_generator():
    from src.vsm import REPORT_PATH, render_markdown

    line, vsm = load_line(), load_vsm()
    expected = render_markdown(line, vsm, summarize(line, vsm))
    assert REPORT_PATH.read_text(encoding="utf-8") == expected


def test_readme_quotes_the_generated_headline_numbers():
    from pathlib import Path

    s = summarize(load_line(), load_vsm())
    readme = (Path(__file__).resolve().parents[1] / "README.md").read_text(encoding="utf-8")
    for figure in (f"{s.va_ratio:.1%}", f"{s.processing_ratio:.1%}", f"{s.lead_time_days:.1f}"):
        assert figure in readme
