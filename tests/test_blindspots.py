import shutil

import pytest
import yaml

from graphqa.config import set_link


def test_set_link_keeps_comments_and_other_settings(tmp_path):
    p = tmp_path / "graphqa.yml"
    p.write_text("# my notes about this project\nproject: x\napi:\n  rewrites: []   # gateway\n\nlinks: []\n\nout: .graphqa\n")
    set_link(p, "src/a.ts", 10, "GET /x")
    set_link(p, "src/b.ts", 20, "EXTERNAL")
    set_link(p, "src/a.ts", 10, "POST /y")                      # replaces, does not duplicate
    data = yaml.safe_load(p.read_text())
    assert data["links"] == [{"file": "src/b.ts", "line": 20, "endpoint": "EXTERNAL"},
                             {"file": "src/a.ts", "line": 10, "endpoint": "POST /y"}]
    assert data["out"] == ".graphqa" and "# my notes about this project" in p.read_text()
    set_link(p, "src/a.ts", 10, None); set_link(p, "src/b.ts", 20, None)
    assert yaml.safe_load(p.read_text())["links"] == []


@pytest.fixture
def app(fixtures, tmp_path):
    if not shutil.which("graphify"):
        pytest.skip("graphify not installed")
    from fastapi.testclient import TestClient
    from graphqa import config as cfg
    from graphqa.cli import analyze, init
    from graphqa.web.server import create_app
    root = tmp_path / "proj"
    for name in ("shop-api", "shop-web"):
        shutil.copytree(fixtures / name, root / name, ignore=shutil.ignore_patterns("graphify-out", ".graphqa"))
    conf = cfg.load(init(root))
    analyze(conf["backend_paths"], conf["frontend_path"], conf["out_path"], log=lambda *_: None, settings=conf)
    return TestClient(create_app(conf["out_path"], config=root / "graphqa.yml")), root


def test_blind_spots_listed_with_suggestions(app):
    client, _ = app
    items = {x["status"]: x for x in client.get("/api/blindspots").json()["items"]}
    assert set(items) == {"UNRESOLVED", "WRONG_METHOD", "NO_ENDPOINT"}
    assert items["UNRESOLVED"]["suggestions"][0] == "GET /shop/api/products/{id}"
    assert items["WRONG_METHOD"]["backend_methods"] == ["POST"]


def test_fix_is_saved_and_applied_without_reanalysis(app):
    client, root = app
    spot = next(x for x in client.get("/api/blindspots").json()["items"] if x["status"] == "UNRESOLVED")
    r = client.put("/api/links", json={"file": spot["file"], "line": spot["line"], "endpoint": "GET /shop/api/products/{id}"})
    assert r.status_code == 200 and r.json()["contract"]["MATCHED"] == 5
    assert yaml.safe_load((root / "graphqa.yml").read_text())["links"][0]["endpoint"] == "GET /shop/api/products/{id}"
    fixed = [x for x in client.get("/api/blindspots").json()["items"] if x["fixed"]]
    assert len(fixed) == 1
    # "another service" and undo
    other = next(x for x in client.get("/api/blindspots").json()["items"] if x["status"] == "NO_ENDPOINT")
    assert client.put("/api/links", json={"file": other["file"], "line": other["line"], "endpoint": "EXTERNAL"}).json()["contract"].get("EXTERNAL") == 1
    client.put("/api/links", json={"file": other["file"], "line": other["line"], "endpoint": None})
    assert client.get("/api/contract").json()["summary"].get("NO_ENDPOINT") == 1


def test_unknown_endpoint_rejected(app):
    client, _ = app
    assert client.put("/api/links", json={"file": "x.ts", "line": 1, "endpoint": "GET /nope"}).status_code == 400


def test_contract_error_becomes_a_bug_draft(app):
    client, _ = app
    wrong = next(x for x in client.get("/api/blindspots").json()["items"] if x["status"] == "WRONG_METHOD")
    d = client.get(f"/api/bugs/draft-call?file={wrong['file']}&line={wrong['line']}").json()
    assert "backend accepts POST" in d["title"] and "405" in d["actual"]
