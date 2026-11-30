import math

import pytest

from src.simulation import SimConfig, StationSpec, config_from_line, simulate
from src.validation import confidence_interval, mm1_closed_form, mm1_config, welch_moving_average

# M/M/1 closed form with arrival rate 0.1 and service rate 0.125 per minute (rho = 0.8):
# L = rho / (1 - rho) = 4, Lq = rho^2 / (1 - rho) = 3.2,
# W = 1 / (mu - lambda) = 40 min, Wq = rho / (mu - lambda) = 32 min.


def test_mm1_closed_form_hand_values():
    q = mm1_closed_form(arrival_rate=0.1, service_rate=0.125)
    assert q["rho"] == pytest.approx(0.8)
    assert q["L"] == pytest.approx(4)
    assert q["Lq"] == pytest.approx(3.2)
    assert q["W"] == pytest.approx(40)
    assert q["Wq"] == pytest.approx(32)


def test_mm1_closed_form_rejects_an_unstable_queue():
    with pytest.raises(ValueError):
        mm1_closed_form(arrival_rate=0.2, service_rate=0.1)


def test_confidence_interval_hand_values():
    # mean 3, s = 1.5811, t(0.975, 4) = 2.7764 -> half-width 2.7764 * 1.5811 / sqrt(5) = 1.9632
    mean, half = confidence_interval([1, 2, 3, 4, 5])
    assert mean == 3
    assert half == pytest.approx(1.9632, abs=1e-4)


def test_welch_moving_average_hand_values():
    # w = 1: first point alone, then centered means of 3 points, up to m - w points.
    assert welch_moving_average([1, 2, 3, 4, 5], window=1) == pytest.approx([1, 2, 3, 4])
    # w = 2 on [2, 4, 6, 8, 10, 12]: [2, (2+4+6)/3, (2+4+6+8+10)/5, (4+...+12)/5]
    assert welch_moving_average([2, 4, 6, 8, 10, 12], window=2) == pytest.approx([2, 4, 6, 8])


def test_mm1_simulation_matches_the_closed_form_within_the_95pct_ci():
    q = mm1_closed_form(0.1, 0.125)
    runs = [simulate(mm1_config(0.1, 0.125, seed=100 + k, run_min=100_000)) for k in range(10)]
    l_mean, l_half = confidence_interval([r.mean_wip for r in runs])
    w_mean, w_half = confidence_interval([r.mean_lead_time for r in runs])
    assert abs(l_mean - q["L"]) <= l_half
    assert abs(w_mean - q["W"]) <= w_half


def test_mm1_config_is_a_single_exponential_station():
    cfg = mm1_config(0.1, 0.125, seed=1)
    assert cfg.arrival == "exponential"
    assert cfg.release_interval == pytest.approx(10)
    (station,) = cfg.stations
    assert station.service == "exponential"
    assert station.tasks == ((8.0, 0.0),)
    assert math.isinf(station.mtbf_min)


def test_littles_law_holds_on_the_line_at_42_aircraft():
    r = simulate(config_from_line(42, seed=11))
    assert r.mean_wip == pytest.approx(r.throughput_per_min * r.mean_lead_time, rel=0.02)


def test_wip_trace_averages_match_the_hand_case():
    # Release every 10, process 8 (deterministic): WIP is 1 for 8 of every 10 minutes.
    cfg = SimConfig(
        stations=(StationSpec("S1", ((8.0, 0.0),), math.inf, 1.0, 0.0),),
        release_interval=10,
        buffer_capacities=(),
        warmup_min=0,
        run_min=100,
        seed=1,
        trace_bin_min=20,
    )
    assert simulate(cfg).wip_trace == pytest.approx((0.8,) * 5)


def test_committed_report_and_readme_agree_with_the_saved_results():
    import json
    from pathlib import Path

    from src.simulation import WARMUP_MONTHS
    from src.validation import REPORT_PATH, TABLE_PATH, render_markdown

    v = json.loads(TABLE_PATH.read_text(encoding="utf-8"))
    assert REPORT_PATH.read_text(encoding="utf-8") == render_markdown(v)
    assert v["welch"]["warmup_months"] == WARMUP_MONTHS
    assert all(r["covered"] for r in v["mm1"]["rows"])

    readme = (Path(__file__).resolve().parents[1] / "README.md").read_text(encoding="utf-8")
    l_row, w_row = v["mm1"]["rows"]
    for r in (l_row, w_row):
        assert f"{r['mean'] - r['half_width']:.2f} to {r['mean'] + r['half_width']:.2f}" in readme
    at42, at47 = v["little"]["rows"]
    assert f"({at42['wip']:.1f} and {at42['throughput_x_lead_time']:.1f} panels)" in readme
    assert f"{at47['relative_gap']:+.1%}" in readme
    assert f"{WARMUP_MONTHS}-month warm-up" in readme
