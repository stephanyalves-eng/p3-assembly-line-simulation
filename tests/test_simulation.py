import math

import numpy as np
import pytest

from src.simulation import (
    SimConfig,
    StationSpec,
    config_from_line,
    lognormal_params,
    simulate,
)

NO_FAILURES = math.inf


def station(sid, mean, sd=0.0, mtbf=NO_FAILURES, mttr=1.0, rework=0.0):
    return StationSpec(sid, ((mean, sd),), mtbf, mttr, rework)


def config(stations, release, buffers=None, warmup=1_000, run=50_000, seed=1):
    buffers = buffers if buffers is not None else [100] * (len(stations) - 1)
    return SimConfig(
        stations=tuple(stations),
        release_interval=release,
        buffer_capacities=tuple(buffers),
        warmup_min=warmup,
        run_min=run,
        seed=seed,
    )


def test_lognormal_parameters_reproduce_mean_and_sd():
    mu, sigma = lognormal_params(36, 7.2)
    x = np.random.default_rng(0).lognormal(mu, sigma, 400_000)
    assert x.mean() == pytest.approx(36, rel=0.01)
    assert x.std() == pytest.approx(7.2, rel=0.02)


def test_single_deterministic_station_below_capacity():
    # Release every 10, process 8: throughput 0.1/min, lead time 8, WIP 0.8 (Little).
    r = simulate(config([station("S1", 8)], release=10))
    assert r.throughput_per_min == pytest.approx(0.1, rel=1e-3)
    assert r.mean_lead_time == pytest.approx(8)
    assert r.mean_wip == pytest.approx(0.8, rel=1e-3)


def test_saturated_line_runs_at_the_bottleneck_rate():
    # Release faster than the bottleneck (12), so it never starves -> 1/12 per min.
    r = simulate(config([station("S1", 5), station("S2", 12), station("S3", 7)], release=8))
    assert r.throughput_per_min == pytest.approx(1 / 12, rel=1e-3)


def test_full_buffer_blocks_the_upstream_station():
    # S1 needs 5, S2 needs 10, buffer of 1: S1 works 5 and is blocked 5 of every 10 min.
    r = simulate(config([station("S1", 5), station("S2", 10)], release=4, buffers=[1]))
    assert r.throughput_per_min == pytest.approx(0.1, rel=1e-3)
    s1 = r.station_states["S1"]
    assert s1["busy"] == pytest.approx(0.5, abs=0.01)
    assert s1["blocked"] == pytest.approx(0.5, abs=0.01)


def test_failures_cut_capacity_by_the_availability():
    # Saturated station, 10 min per unit, MTBF 90 and MTTR 10 -> availability 0.9.
    cfg = config([station("S1", 10, mtbf=90, mttr=10)], release=9, run=600_000)
    r = simulate(cfg)
    assert r.throughput_per_min == pytest.approx(0.09, rel=0.02)
    assert r.station_states["S1"]["down"] == pytest.approx(0.1, rel=0.05)


def test_rework_returns_units_to_the_station_that_caused_the_defect():
    # S1 5 min with 20% defects, S2 (inspection) 5 min. Each good unit costs
    # 5 x 1.2 = 6 min at both stations -> throughput 1/6 per min.
    cfg = config(
        [station("S1", 5, rework=0.2), station("S2", 5)],
        release=5,
        run=200_000,
    )
    r = simulate(cfg)
    assert r.throughput_per_min == pytest.approx(1 / 6, rel=0.02)
    assert r.rework_fraction == pytest.approx(0.2, abs=0.01)


def test_fixed_seed_gives_identical_results():
    cfg = config([station("S1", 8, sd=2, mtbf=200, mttr=15, rework=0.05)], release=10, run=20_000)
    assert simulate(cfg) == simulate(cfg)


def test_station_states_add_up_to_one():
    cfg = config(
        [station("S1", 8, sd=2, mtbf=300, mttr=20), station("S2", 9, sd=2, rework=0.0)],
        release=10,
        buffers=[2],
        run=50_000,
    )
    r = simulate(cfg)
    for states in r.station_states.values():
        assert sum(states.values()) == pytest.approx(1, abs=1e-9)


def test_config_from_the_committed_line():
    cfg = config_from_line(aircraft_per_month=42, seed=7)
    assert [s.id for s in cfg.stations] == ["S1", "S2", "S3", "S4", "S5"]
    assert cfg.release_interval == pytest.approx(112.5)
    assert cfg.buffer_capacities == (6, 10, 3, 4)
    assert sum(m for m, _ in cfg.stations[2].tasks) == 104
    assert cfg.warmup_min == 12 * 18_900
    assert cfg.run_min == 12 * 18_900


def test_committed_pilot_report_matches_the_generator():
    from src.simulation import REPORT_PATH, pilot_summary, render_markdown

    assert REPORT_PATH.read_text(encoding="utf-8") == render_markdown(pilot_summary())


def test_readme_quotes_the_pilot_figures():
    from pathlib import Path

    from src.simulation import REPORT_PATH

    root = Path(__file__).resolve().parents[1]
    report = REPORT_PATH.read_text(encoding="utf-8")
    readme = (root / "README.md").read_text(encoding="utf-8")
    for row in ("Throughput, mean (panels/month)", "Lead time, mean (working days)"):
        line = next(x for x in report.splitlines() if x.startswith(f"| {row} |"))
        assert line in readme
    s3_busy_42 = next(x for x in report.splitlines() if x.startswith("| S3 |")).split("|")[2]
    assert f"busy {s3_busy_42.strip()}" in readme


def test_a_reworked_unit_skips_the_stations_between_its_defect_and_the_retest():
    # Defects come only from S1. After the S1 repeat the unit goes straight to the S3
    # retest, so the bottleneck S2 (10 min) sees each unit once: throughput 1/10 per min.
    # Sending it back through S2 would cut throughput to 1/12.
    r = simulate(
        config(
            [station("S1", 4, rework=0.2), station("S2", 10), station("S3", 4)],
            release=8,
            run=200_000,
        )
    )
    assert r.throughput_per_min == pytest.approx(1 / 10, rel=0.01)


def test_station_counts_split_first_passes_and_rework():
    # S1 5 min with 20% defects, S2 inspection 5 min, saturated: per good unit S1 and S2
    # each see 1.2 passes, 0.2 of them rework (S1 repeats, S2 retests).
    r = simulate(config([station("S1", 5, rework=0.2), station("S2", 5)], release=5, run=200_000))
    for sid in ("S1", "S2"):
        c = r.station_counts[sid]
        assert c["processed"] / r.completed == pytest.approx(1.2, rel=0.02)
        assert c["rework"] / c["processed"] == pytest.approx(0.2 / 1.2, rel=0.03)


def test_station_counts_show_the_retest_route():
    # Defects come only from S1; after the S1 repeat the unit goes straight to the S3
    # retest, so S2 sees each unit exactly once while S1 and S3 see 1.2 passes per unit.
    r = simulate(
        config(
            [station("S1", 4, rework=0.2), station("S2", 4), station("S3", 4)],
            release=5,
            run=200_000,
        )
    )
    per_unit = {k: v["processed"] / r.completed for k, v in r.station_counts.items()}
    assert per_unit["S2"] == pytest.approx(1.0, abs=0.005)
    assert per_unit["S1"] == pytest.approx(1.2, rel=0.02)
    assert per_unit["S3"] == pytest.approx(1.2, rel=0.02)
    assert r.station_counts["S2"]["rework"] == 0


def test_queue_wip_matches_littles_law_in_front_of_the_bottleneck():
    # Deterministic: release every 10, S1 5, S2 5 -> nothing ever waits.
    r = simulate(config([station("S1", 5), station("S2", 5)], release=10))
    assert r.queue_wip == pytest.approx({"S1": 0.0, "S2": 0.0}, abs=1e-9)
    # Queue + in-service units add up to the line WIP.
    r = simulate(config([station("S1", 4, sd=2), station("S2", 8, sd=3)], release=9, run=100_000))
    in_service = sum(st["busy"] + st["down"] + st["blocked"] for st in r.station_states.values())
    assert sum(r.queue_wip.values()) + in_service == pytest.approx(r.mean_wip, rel=0.01)
