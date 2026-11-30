import json
from pathlib import Path

import pytest

from src.a3 import MD_PATH, PDF_PATH, RECOMMENDED, a3_content, render_markdown
from src.vsm import (
    FUTURE_REPORT_PATH,
    FUTURE_TABLE_PATH,
    future_inputs,
    future_summary,
    render_future,
)

README = Path(__file__).resolve().parents[1] / "README.md"


def queues():
    return json.loads(FUTURE_TABLE_PATH.read_text(encoding="utf-8"))


def test_future_inventory_adds_targets_and_simulated_queues():
    q = {"replications": 1, "queue_wip": {"P1": 1.24, "P2": 2.0, "P3": 0.5, "P4": 0.04, "P5": 0}}
    inv = future_inputs(q).inventory_units
    assert inv == {
        "raw_kits": 16 + 1.2,
        "P1-P2": 2.0,
        "P2-P3": 0.5,
        "P3-P4": 0.0,
        "P4-P5": 0.0,
        "finished_goods": 8,
    }


def test_future_vsm_report_matches_the_saved_queues():
    assert FUTURE_REPORT_PATH.read_text(encoding="utf-8") == render_future(queues())


def test_future_value_stream_is_shorter_than_the_current_one():
    from src.line import load_line
    from src.vsm import load_vsm, summarize

    current = summarize(load_line(), load_vsm())
    future = future_summary(queues())
    assert future.lead_time_days < current.lead_time_days
    assert future.va_ratio > current.va_ratio
    assert future.value_added_min == current.value_added_min == 374


def test_a3_markdown_matches_the_generator_and_names_the_recommendation():
    content = a3_content()
    assert MD_PATH.read_text(encoding="utf-8") == render_markdown(content)
    assert f"**Scenario {RECOMMENDED}:" in MD_PATH.read_text(encoding="utf-8")
    assert PDF_PATH.exists()


def test_a3_has_no_dates():
    import re

    text = MD_PATH.read_text(encoding="utf-8")
    assert not re.search(r"\b20\d\d-\d\d-\d\d\b", text)
    for month in ("January", "February", "March", "April", "June", "July", "August",
                  "September", "October", "November", "December"):  # fmt: skip
        assert month not in text


def test_readme_quotes_the_future_state():
    future = future_summary(queues())
    readme = README.read_text(encoding="utf-8")
    assert f"{future.lead_time_days:.1f} working days" in readme
    assert f"{future.va_ratio:.1%}" in readme


@pytest.mark.parametrize("name", ["A3.md", "A3.pdf", "vsm_future.md", "figures/A3.png"])
def test_deliverables_exist(name):
    assert (Path(__file__).resolve().parents[1] / "reports" / name).exists()


def test_readme_shows_the_a3_image_linked_to_the_pdf():
    assert "[![One-page A3" in README.read_text(encoding="utf-8")
    assert "(reports/figures/A3.png)](reports/A3.pdf)" in README.read_text(encoding="utf-8")


def test_svg_polygons_reads_absolute_move_line_close_paths():
    from src.a3 import svg_polygons

    svg = '<svg><path fill="#0B302B" d="M0 0L10 0L10 10ZM2 2L3 2L3 3Z"/></svg>'
    assert svg_polygons(svg) == [
        ("#0B302B", [[(0, 0), (10, 0), (10, 10)], [(2, 2), (3, 2), (3, 3)]])
    ]


def test_svg_polygons_rejects_curves():
    from src.a3 import svg_polygons

    with pytest.raises(ValueError):
        svg_polygons('<svg><path fill="#000" d="M0 0C1 1 2 2 3 3Z"/></svg>')


def test_brand_mark_is_the_light_version_of_the_design_system():
    from src.a3 import MARK_PATH, svg_polygons

    fills = [fill for fill, _ in svg_polygons(MARK_PATH.read_text(encoding="utf-8"))]
    assert fills == ["#0B302B", "#A56B45"]  # forest 900 and copper accent
