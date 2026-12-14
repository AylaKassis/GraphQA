import io
import shutil

import pytest

from graphqa.stories.files import StoryFiles, parse, render
from graphqa.stories.match import suggest
from graphqa.stories.standards import check

GOOD = {"id": "US-1", "title": "Register a new pet", "value": "high", "priority": "must", "role": "receptionist",
        "goal": "register a new pet for an owner", "benefit": "the vet can see the pet's medical history",
        "criteria": ["Given an owner's page is open, when I save a pet with a name, birth date and type, then the pet appears in the list.",
                     "Given the name is empty, when I save, then I see 'Name is required' and nothing is saved."],
        "wireframes": ["w.png"], "journeys": []}


def test_markdown_round_trip(tmp_path):
    sf = StoryFiles(tmp_path / "stories")
    saved = sf.save({**GOOD, "id": ""})
    assert saved["id"] == "US-1" and saved["file"] == "US-1-register-a-new-pet.md"
    again = parse((tmp_path / "stories" / saved["file"]).read_text())
    assert (again["role"], again["goal"], again["benefit"]) == (GOOD["role"], GOOD["goal"], GOOD["benefit"])
    assert again["criteria"] == GOOD["criteria"] and again["value"] == "high"
    assert sf.next_id() == "US-2"
    assert render(again).startswith("---\nid: US-1\n")


def test_a_good_story_is_ready():
    r = check(GOOD)
    assert r["ready"] and r["score"] == 100 and r["findings"] == []


def test_a_bad_story_is_explained():
    bad = {"title": "Owner management", "role": "user", "goal": "click a button to add and delete owners quickly",
           "criteria": ["The page should be fast and user-friendly"]}
    r = check(bad)
    codes = {f["code"] for f in r["findings"]}
    assert not r["ready"]
    assert {"S2", "S3", "S4", "S5", "S6", "A2", "A3.1", "A4", "M1"} <= codes
    assert all(f["why"] and f["fix"] for f in r["findings"])          # every finding explains itself


def test_no_criteria_is_a_must_fix_and_rules_can_be_switched_off():
    r = check({**GOOD, "criteria": []})
    assert r["errors"] == 1 and not r["ready"]
    assert check({**GOOD, "benefit": ""}, rules={"disable": ["S3"]})["findings"] == []


def test_unhappy_path_with_no_and_not():
    st = {**GOOD, "criteria": ["Given the owner has no mobile number, when the job runs, then no SMS is sent."]}
    assert "A4" not in {f["code"] for f in check(st)["findings"]}


FLOWS = [
    {"id": "FL-1", "name": "Add pet for owner", "entities": ["pet", "owner"], "goal": {"fields": ["Name", "Birth Date", "Type"]}},
    {"id": "FL-2", "name": "Add visit for pet", "entities": ["visit", "pet"], "goal": {"fields": ["Date", "Description"]}},
    {"id": "FL-3", "name": "Delete vet", "entities": ["vet"], "goal": {"fields": []}},
]


def test_story_to_journey_suggestions():
    assert [s["flow"] for s in suggest(GOOD, FLOWS)] == ["FL-1"]
    sms = {"title": "Send appointment reminders", "goal": "receive an SMS reminder the day before a visit", "criteria": []}
    assert suggest(sms, FLOWS) == []                          # mentions 'visit' but does not want to add one: not built
    assert suggest({"title": "Remove a vet", "goal": "remove a vet who left", "criteria": []}, FLOWS)[0]["flow"] == "FL-3"


@pytest.fixture
def client(fixtures, tmp_path):
    from graphqa.cli import graphify_exe
    try: graphify_exe()
    except SystemExit: pytest.skip("graphify not installed")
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


def test_stories_api(client):
    c, root = client
    story = {"title": "Change a product", "role": "shop manager", "goal": "edit a product's name", "benefit": "the catalogue stays correct",
             "value": "high", "criteria": ["Given a product, when I save a new name, then the list shows it."]}
    live = c.post("/api/stories/check", json=story).json()
    assert live["suggestions"][0]["name"] == "Edit product"          # matched to the journey in the fixture
    saved = c.put("/api/stories", json=story).json()
    assert saved["id"] == "US-1" and (root / "stories" / "US-1-change-a-product.md").exists()
    assert c.put("/api/stories", json={**story, "id": "../../etc"}).status_code == 400


def test_wireframe_upload_limits(client):
    c, root = client
    c.put("/api/stories", json={"title": "x", "role": "r", "goal": "edit a product"})
    png = b"\x89PNG\r\n\x1a\n" + b"0" * 100
    r = c.post("/api/stories/US-1/wireframes", files={"file": ("US-1 screen.png", io.BytesIO(png), "image/png")})
    assert r.status_code == 200 and r.json()["wireframes"] == ["US-1-screen.png"]
    assert c.get("/api/wireframes/US-1-screen.png").content == png
    svg = b"<svg onload='alert(1)'/>"
    assert c.post("/api/stories/US-1/wireframes", files={"file": ("x.svg", io.BytesIO(svg), "image/svg+xml")}).status_code == 400
    big = io.BytesIO(b"0" * (10 * 1024 * 1024 + 1))
    assert c.post("/api/stories/US-1/wireframes", files={"file": ("big.png", big, "image/png")}).status_code == 400
    assert c.get("/api/wireframes/..%2F..%2Fgraphqa.yml").status_code == 404
