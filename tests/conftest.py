import shutil
from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(scope="session")
def fixtures(tmp_path_factory) -> Path:
    """A private copy of the fixture projects (Graphify writes graphify-out/ inside each repo)."""
    dst = tmp_path_factory.mktemp("fixtures")
    for p in FIXTURES.iterdir():
        shutil.copytree(p, dst / p.name)
    return dst


@pytest.fixture(scope="session")
def analyzed(fixtures) -> Path:
    """Full pipeline on shop-api + shop-web, run once for the session."""
    from graphqa.cli import graphify_exe
    try: graphify_exe()
    except SystemExit:
        pytest.skip("graphify not installed")
    from graphqa.cli import analyze
    out = fixtures / ".graphqa"
    analyze(fixtures / "shop-api", fixtures / "shop-web", out, log=lambda *_: None)
    return out
