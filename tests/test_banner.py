from pathlib import Path

from PIL import Image

from src.a3 import svg_polygons
from src.banner import MARK_DARK, OUT, SIZES

README = Path(__file__).resolve().parents[1] / "README.md"


def test_banners_have_the_platform_sizes():
    for name, size in SIZES.items():
        assert Image.open(OUT / name).size == size


def test_readme_opens_with_the_github_banner():
    lines = README.read_text(encoding="utf-8").splitlines()
    assert lines[2] == (
        "![Assembly line simulation for rate ramp-up](docs/media/banner-github-1280x640.png)"
    )


def test_dark_mark_is_the_ivory_version():
    fills = {fill for fill, _ in svg_polygons(MARK_DARK.read_text(encoding="utf-8"))}
    assert fills == {"#F5F4EC"}
