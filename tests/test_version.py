"""One version number, everywhere: pyproject.toml is the source; CHANGELOG and README must agree."""
import re
from pathlib import Path

ROOT = Path(__file__).parent.parent
VERSION = re.search(r'^version = "([^"]+)"', (ROOT / "pyproject.toml").read_text(), re.M).group(1)   # tomllib needs 3.11


def test_changelog_starts_with_this_version():
    first = next(l for l in (ROOT / "CHANGELOG.md").read_text().splitlines() if l.startswith("## "))
    assert first.startswith(f"## v{VERSION} ") or first.startswith("## Unreleased"), first


def test_readme_badge_shows_this_version():
    assert f"badge/version-{VERSION}-" in (ROOT / "README.md").read_text()


def test_installed_package_reports_it():
    import graphqa
    assert graphqa.__version__ in (VERSION, "0.0.0+source")
    assert re.fullmatch(r"\d+\.\d+\.\d+", VERSION)
