import json
import shutil

import pytest
import yaml

from graphqa import config as cfg
from graphqa.cli import analyze, init


def test_detect_finds_frontend_and_both_backends(fixtures):
    found = cfg.detect(fixtures)
    assert [f["path"].name for f in found["frontends"]] == ["shop-web"]
    kinds = {b["path"].name: b["framework"] for b in found["backends"]}
    assert kinds["shop-api"] == "spring" and "openapi" in kinds["orders-api"]


def test_backends_ranked_by_calls_they_serve(fixtures):
    found = cfg.detect(fixtures)
    ranked = cfg.score_backends(found["frontends"][0]["path"], found["backends"])
    assert ranked[0]["path"].name == "shop-api" and ranked[0]["matched"] >= 3
    assert next(b for b in ranked if b["path"].name == "orders-api")["matched"] == 0


def test_init_writes_a_config_that_loads(fixtures, tmp_path):
    root = tmp_path / "proj"
    shutil.copytree(fixtures / "shop-api", root / "shop-api")
    shutil.copytree(fixtures / "orders-api", root / "orders-api")
    shutil.copytree(fixtures / "shop-web", root / "shop-web")
    path = init(root)
    text = path.read_text()
    assert "# - path: ./orders-api" in text          # found, but serves none of the calls: offered, not chosen
    conf = cfg.load(path)
    assert conf["frontend_path"] == (root / "shop-web").resolve()
    assert conf["backend_paths"] == [(root / "shop-api").resolve()]
    assert conf["out_path"] == (root / ".graphqa").resolve()
    with pytest.raises(SystemExit):                   # never overwrite a config someone edited
        init(root)


@pytest.fixture(scope="module")
def configured(fixtures, tmp_path_factory):
    if not shutil.which("graphify"):
        pytest.skip("graphify not installed")
    calls_file = "src/app/products/product.service.ts"
    upload_line = next(i for i, l in enumerate((fixtures / "shop-web" / calls_file).read_text().splitlines(), 1) if "/image`" in l)
    settings = {
        "api": {"rewrites": [{"from": "/shop/api/products/{}/reviews", "to": "/shop/api/products/{}"}]},
        "links": [{"file": calls_file, "line": upload_line, "endpoint": "POST /shop/api/products/{id}/image"}],
    }
    out = tmp_path_factory.mktemp("cfg") / ".graphqa"
    analyze([fixtures / "shop-api", fixtures / "orders-api"], fixtures / "shop-web", out, log=lambda *_: None, settings=settings)
    return out


def test_several_backends_in_one_graph(configured):
    summary = json.loads((configured / "summary.json").read_text())
    assert summary["backends"] == ["shop-api", "orders-api"] and summary["endpoints"] == 7
    g = json.loads((configured / "graph.json").read_text())
    handlers = {e["source"].split("::")[0] for e in g["links"] if e["relation"] == "exposes_api"}
    assert handlers == {"shop-api", "orders-api"}


def test_gateway_rewrite_and_manual_link(configured):
    results = json.loads((configured / "contract.json").read_text())["results"]
    reviews = next(r for r in results if r["function"] == "reviews")
    assert reviews["status"] == "MATCHED" and reviews["path_before_rewrite"].endswith("/reviews")
    upload = next(r for r in results if r["function"] == "uploadImage")
    assert (upload["status"], upload["confidence"]) == ("MATCHED", "MANUAL")
