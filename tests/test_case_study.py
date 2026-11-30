from pathlib import Path

from src.case_study import CASE_STUDY_PATH, facts, render

README = Path(__file__).resolve().parents[1] / "README.md"


def test_case_study_matches_the_saved_results():
    assert CASE_STUDY_PATH.read_text(encoding="utf-8") == render(facts())


def test_readme_result_quotes_the_saved_results():
    f = facts()
    readme = README.read_text(encoding="utf-8")
    s, c = f["S"], f["C"]
    for figure in (
        f"delivers {s['A']['throughput_mean']:.1f} panels",
        f"reaches {s['B']['throughput_mean']:.1f}",
        f"US$ {c['B']['cost_per_unit']:,.0f} per extra panel",
        f"({s['F']['throughput_mean']:.1f} ± {s['F']['throughput_half_width']:.1f})",
        f"US$ {c['G']['cost_per_unit']:,.0f} for a sixth station",
        f"from {f['a_oee']['lead_time_days']:.1f} to {f['dbr']['lead_time_days']:.1f} working days",
    ):
        assert figure in readme, figure
    assert "**Status: v1.0.**" in readme
