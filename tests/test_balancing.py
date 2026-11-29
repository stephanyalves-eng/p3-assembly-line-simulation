import math

import pytest

from src.balancing import (
    balance_efficiency,
    minimum_stations,
    positional_weights,
    rpw_balance,
    smoothness_index,
)
from src.line import load_line
from src.takt import takt_time

# Published example: "Assembly Line Balancing", POM/DS software documentation
# (home.zcu.cz/~preuss/UPPK/DS-install/HTMLfiles/BALANCE.HTM), Example 1, cycle time 10 s.
# Published: task times a=1, b=5, c=2, d=7, e=3, f=8; RPW(a) = 1+2+7+8 = 18,
# RPW(b) = 5+3+8 = 16; e ranks above c; a and b ready at the start; stations
# {b, e, a} = 9, {d, c} = 9, {f} = 8; minimum 26/10 -> 3 stations; efficiency 0.8667.
# The precedence diagram is an image that does not load, so the arcs below are the
# smallest graph consistent with the published weights and ready list.
ZCU_TIMES = {"a": 1, "b": 5, "c": 2, "d": 7, "e": 3, "f": 8}
ZCU_PREDS = {"a": [], "b": [], "c": ["a"], "d": ["a"], "e": ["b"], "f": ["d", "e"]}


def test_zcu_positional_weights_match_the_published_values():
    w = positional_weights(ZCU_TIMES, ZCU_PREDS)
    assert w["a"] == 18
    assert w["b"] == 16
    assert w["e"] > w["c"]


def test_zcu_rpw_balance_matches_the_published_assignment():
    stations = rpw_balance(ZCU_TIMES, ZCU_PREDS, cycle_time=10)
    assert [set(s) for s in stations] == [{"a", "b", "e"}, {"c", "d"}, {"f"}]
    loads = [sum(ZCU_TIMES[t] for t in s) for s in stations]
    assert loads == [9, 9, 8]


def test_zcu_minimum_stations_and_efficiency():
    assert minimum_stations(26, 10) == 3
    assert balance_efficiency([9, 9, 8], 10) == pytest.approx(0.8667, abs=1e-4)


# Hand-checked cases.


def test_weights_count_each_indirect_successor_once():
    # Diamond A -> B, A -> C, B -> D, C -> D: D is reached twice from A but counted once.
    times = {"A": 4, "B": 3, "C": 2, "D": 1}
    preds = {"A": [], "B": ["A"], "C": ["A"], "D": ["B", "C"]}
    assert positional_weights(times, preds) == {"A": 10, "B": 4, "C": 3, "D": 1}


def test_rpw_skips_a_task_that_does_not_fit_and_takes_the_next_feasible_one():
    # Weights: A 4+3+2+1 = 10, B 3+1 = 4, C 2+1 = 3, D 1. Cycle 6:
    # station 1: A (2 left), B does not fit, C fits (0 left); station 2: B, D.
    times = {"A": 4, "B": 3, "C": 2, "D": 1}
    preds = {"A": [], "B": ["A"], "C": ["A"], "D": ["B", "C"]}
    assert rpw_balance(times, preds, cycle_time=6) == [["A", "C"], ["B", "D"]]


def test_rpw_rejects_a_task_longer_than_the_cycle_time():
    with pytest.raises(ValueError, match="longer than the cycle time"):
        rpw_balance({"A": 12}, {"A": []}, cycle_time=10)


def test_smoothness_index_uses_the_largest_station_time():
    # max 9: sqrt(0 + 0 + 1) = 1
    assert smoothness_index([9, 9, 8]) == 1
    assert smoothness_index([80, 88, 104, 98, 87]) == pytest.approx(
        math.sqrt(24**2 + 16**2 + 0 + 6**2 + 17**2)
    )


def test_minimum_stations_rounds_up():
    assert minimum_stations(100, 30) == 4  # 3.33 -> 4
    assert minimum_stations(90, 30) == 3


# Takt for the committed line: 21 days x 2 shifts x 7.5 h = 18,900 min per month.


def test_takt_at_42_and_47_aircraft_per_month():
    line = load_line()
    assert takt_time(line.available_minutes_per_month(), 168) == pytest.approx(112.5)
    assert takt_time(line.available_minutes_per_month(), 188) == pytest.approx(18900 / 188)


def test_takt_rejects_zero_demand():
    with pytest.raises(ValueError):
        takt_time(18900, 0)


def test_rpw_balance_of_the_committed_line_respects_takt_and_precedence():
    line = load_line()
    times = {t.id: t.mean_min for t in line.tasks}
    preds = {t.id: list(t.predecessors) for t in line.tasks}
    takt = takt_time(line.available_minutes_per_month(), 188)
    stations = rpw_balance(times, preds, cycle_time=takt)
    position = {t: i for i, s in enumerate(stations) for t in s}
    assert sorted(position) == sorted(times)
    assert all(sum(times[t] for t in s) <= takt for s in stations)
    assert all(position[p] <= position[t] for t, ps in preds.items() for p in ps)


def test_committed_report_matches_the_generator():
    from src.balancing import REPORT_PATH, line_balancing_summary, render_markdown

    expected = render_markdown(line_balancing_summary(load_line()))
    assert REPORT_PATH.read_text(encoding="utf-8") == expected


def test_readme_quotes_the_generated_balancing_figures():
    from pathlib import Path

    from src.balancing import line_balancing_summary

    s = line_balancing_summary(load_line())
    readme = (Path(__file__).resolve().parents[1] / "README.md").read_text(encoding="utf-8")
    figures = [f"{r['takt']:.1f} min" for r in s["rates"]]
    for side in ("current", "proposed"):
        m = s[side]
        figures += [f"{m['efficiency']:.1%}", f"{m['smoothness']:.1f}", f"{m['max_load']:g}"]
    for figure in figures:
        assert figure in readme, figure
