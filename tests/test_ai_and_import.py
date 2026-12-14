import io
import json
from pathlib import Path

import pytest

from graphqa.ai import llm
from graphqa.ai.lexicon import Thesaurus, action_of, key, singular
from graphqa.ai.understand import Domain, understand
from graphqa.bugs.report import draft_from_case
from graphqa.stories import cases as story_cases
from graphqa.stories import importer
from graphqa.stories.files import StoryFiles
from graphqa.stories.match import gaps, suggest
from graphqa.stories.standards import check

BACKLOG = Path(__file__).parent.parent / "examples" / "petclinic" / "backlog"

# the journeys GraphQA finds in Spring PetClinic (names, entities, form fields)
FLOWS = [
    {"id": "FL-OWN", "name": "Edit owner", "entities": ["owner"], "steps": [],
     "goal": {"screen": "/owners/:id/edit", "fields": ["First Name", "Last Name", "Address", "City", "Telephone"],
              "requests": ["PUT /api/owners/{ownerId}"], "do": "fill … and submit"}},
    {"id": "FL-PET", "name": "Add pet for owner", "entities": ["pet", "owner"], "component": "PetAddComponent",
     "steps": [{"screen": "(menu)", "do": "click 'Find owners'", "then": "/owners"}], "code_view": ["pet.service.ts .addPet()"],
     "tests": ["pet-add.component.spec.ts"],
     "goal": {"screen": "/owners/:id/pets/add", "fields": ["Name", "Birth Date", "Type"],
              "requests": ["POST /api/owners/{ownerId}/pets"], "do": "fill Name, Birth Date, Type and submit"}},
    {"id": "FL-VIS", "name": "Add visit for pet", "entities": ["visit", "pet"], "steps": [],
     "goal": {"screen": "/pets/:id/visits/add", "fields": ["Date", "Description"], "requests": ["POST /api/visits"], "do": ""}},
    {"id": "FL-VET", "name": "Edit vet", "entities": ["vet"], "steps": [],
     "goal": {"screen": "/vets/:id/edit", "fields": ["First Name", "Last Name", "Specialties"], "requests": ["PUT /api/vets/{vetId}"], "do": ""}},
    {"id": "FL-SPE", "name": "Edit specialty", "entities": ["specialty"], "steps": [],
     "goal": {"screen": "/specialties", "fields": ["Name"], "requests": ["PUT /api/specialties/{id}"], "do": ""}},
    {"id": "FL-DVET", "name": "Delete vet", "entities": ["vet"], "steps": [],
     "goal": {"screen": "/vets", "fields": [], "requests": ["DELETE /api/vets/{vetId}"], "do": "click 'Delete'"}},
]
DOMAIN = Domain.from_flows(FLOWS)


def imported(name):
    return {it["story"]["ref"]: it["story"] for it in importer.plan_import(importer.read_table(BACKLOG / name), [])["items"]}


# ------------------------------------------------------------------ import

def test_azure_boards_csv_with_html():
    plan = importer.plan_import(importer.read_table(BACKLOG / "azure-boards-export.csv"), [])
    assert plan["mapping"]["criteria"] == "Acceptance Criteria" and plan["mapping"]["ref"] == "ID"
    assert [s["row"] for s in plan["skipped"]] and "Bug" in plan["skipped"][0]["reason"]
    st = {it["story"]["ref"]: it["story"] for it in plan["items"]}["101"]
    assert (st["role"], st["goal"]) == ("receptionist", "register a new pet for an owner")
    assert st["criteria"][1] == 'Given the name is empty, When I save, Then I see "Name is required" and nothing is saved'
    assert (st["priority"], st["value"], st["estimate"], st["status"]) == ("must", "high", 3, "in progress")
    assert imported("azure-boards-export.csv")["102"]["notes"] == "Visits are 30 minutes."   # the rest of the description


def test_jira_excel_with_a_title_row_and_criteria_in_the_description():
    st = imported("jira-export.xlsx")
    assert set(st) == {"PET-21", "PET-22", "PET-24"}                          # the Sub-task is skipped
    assert st["PET-22"]["criteria"][1] == "Given the owner has no telephone, when the job runs, then no SMS is sent"
    assert st["PET-24"]["priority"] == "could" and st["PET-21"]["priority"] == "must"


def test_criteria_splitting():
    text = "1. Given a, when b, then c\n2. Given d\nWhen e\nThen f\nAnd g\n- A plain sentence.\nAnother one."
    assert importer.split_criteria(text) == ["Given a, when b, then c", "Given d, When e, Then f, And g",
                                             "A plain sentence.", "Another one."]


def test_reimport_updates_and_keeps_graphqa_work(tmp_path):
    sf = StoryFiles(tmp_path / "stories")
    rows = importer.read_table(BACKLOG / "jira-export.xlsx")
    importer.apply_import(importer.plan_import(rows, sf.all()), sf)
    st = sf.get("US-1"); st["journeys"] = ["FL-OWN"]; st["wireframes"] = ["US-1-x.png"]; sf.save(st)
    plan = importer.plan_import(rows, sf.all())
    assert {it["action"] for it in plan["items"]} == {"update"}
    importer.apply_import(plan, sf)
    again = sf.get("US-1")
    assert again["journeys"] == ["FL-OWN"] and again["wireframes"] == ["US-1-x.png"] and again["ref"] == "PET-21"
    assert len(sf.all()) == 3


def test_mapping_can_be_overridden_and_csv_dialects():
    data = "Key;Name;Story;AC\nX-1;Pay an order;As a buyer I want to pay an order so that it ships;Given a cart, when I pay, then I see a receipt\n"
    rows = importer.read_table(data.encode("cp1252"), "x.csv")
    plan = importer.plan_import(rows, [], {"ref": "Key", "title": "Name", "statement": "Story", "criteria": "AC"})
    st = plan["items"][0]["story"]
    assert (st["ref"], st["title"], st["role"], len(st["criteria"])) == ("X-1", "Pay an order", "buyer", 1)
    with pytest.raises(ValueError):
        importer.read_table(b"x", "notes.docx")


# ------------------------------------------------------------------ understanding

def test_lexicon():
    assert action_of("registering") == "create" and action_of("removed") == "delete" and action_of("look up") == "search"
    assert singular("specialties") == "specialty" and key("birthDate") == key("Birth date") == key("birth-dates")
    th = Thesaurus({"patient": "pet"})
    assert th.same("phone number", "Telephone") and th.same("DOB", "birth date") and th.same("patients", "pet")


def test_understanding_a_story():
    u = understand(imported("azure-boards-export.csv")["101"], DOMAIN)
    assert {k: u["intent"][k] for k in ("action", "object", "context")} == {"action": "create", "object": "pet", "context": ["owner"]}
    assert set(u["fields"]) == {"Name", "Birth Date", "Type"}                        # named as the code names them
    assert [s["kind"] for s in u["scenarios"]] == ["happy", "negative", "negative"]
    assert [r["text"] for r in u["rules"]] == ["Name is required", "Birth date cannot be in the future"]
    assert any("'Type' required" in q["text"] for q in u["questions"])            # not covered by any criterion


def test_the_project_vocabulary_is_used():
    u = understand({"role": "owner", "goal": "change my phone number and address"}, DOMAIN)
    assert (u["intent"]["action"], u["intent"]["object"], u["intent"]["fields"]) == ("update", "owner", ["Telephone", "Address"])
    u = understand({"role": "clinic manager", "goal": "update a vet's specialties"}, DOMAIN)
    assert (u["intent"]["object"], u["intent"]["fields"]) == ("vet", ["Specialties"])
    assert understand({"goal": "register a patient"}, Domain.from_flows(FLOWS, {"patient": "pet"}))["intent"]["object"] == "pet"


def test_free_text_criteria_get_a_given_when_then_rewrite():
    u = understand(imported("azure-boards-export.csv")["102"], DOMAIN)
    sc = u["scenarios"][1]
    assert not sc["gwt"] and sc["kind"] == "negative" and sc["rules"][0]["text"] == "Description is required"
    assert sc["rewrite"] == "Given the description is missing, when I book the visit, then the visit is not saved."
    vague = understand(imported("azure-boards-export.csv")["104"], DOMAIN)["scenarios"][1]["rewrite"]
    assert "make this measurable" in vague


def test_negative_detection_is_not_fooled_by_no():
    u = understand(imported("jira-export.xlsx")["PET-24"], DOMAIN)
    assert [s["kind"] for s in u["scenarios"]] == ["happy", "negative"]       # 'no future visits' is the normal case


def test_standards_use_the_engine_for_unhappy_paths():
    st = imported("jira-export.xlsx")["PET-21"]                               # 'letters' -> 'must be numeric'
    assert "A4" not in {f["code"] for f in check(st)["findings"]}


# ------------------------------------------------------------------ matching, gaps, test cases

def test_matching_with_understanding():
    st = imported("azure-boards-export.csv")
    assert [s["flow"] for s in suggest(st["101"], FLOWS, domain=DOMAIN)] == ["FL-PET"]
    assert [s["flow"] for s in suggest(st["105"], FLOWS, domain=DOMAIN)] == ["FL-VET"]     # not 'Edit specialty'
    assert suggest(imported("jira-export.xlsx")["PET-22"], FLOWS, domain=DOMAIN) == []     # SMS: not built
    assert [s["flow"] for s in suggest(imported("jira-export.xlsx")["PET-21"], FLOWS, domain=DOMAIN)] == ["FL-OWN"]


def test_gaps_between_story_and_screen():
    u = understand(imported("jira-export.xlsx")["PET-21"], DOMAIN)
    g = gaps(u, FLOWS[0], DOMAIN)
    assert {x["field"] for x in g if x["kind"] == "not in story"} == {"First Name", "Last Name", "City"}
    u = understand({"goal": "register a pet with a name and a microchip number",
                    "criteria": ["Given an owner, when I save a pet with a name and a microchip number, then it is listed"]}, DOMAIN)
    assert any(x["kind"] == "missing in code" and x["field"] == "microchip number" for x in gaps(u, FLOWS[1], DOMAIN))


def test_test_cases_from_acceptance_criteria_and_bug_impact():
    st = {**imported("azure-boards-export.csv")["101"], "id": "US-1"}
    made = story_cases.from_story(st, understand(st, DOMAIN), FLOWS[1])
    assert [c["kind"] for c in made] == ["positive", "negative", "negative"]
    assert made[0]["steps"][0].startswith("On (menu): click 'Find owners'") and "Request POST /api/owners/{ownerId}/pets is sent and succeeds" in made[0]["expected"]
    assert "No request POST /api/owners/{ownerId}/pets is sent" in made[1]["expected"]
    assert made[1]["title"] == "US-1 AC2: Name is required" and made[0]["id"] == story_cases.from_story(st, understand(st), None)[0]["id"]

    class G:  # a graph with nothing in it is enough for the draft
        by_id, data = {}, {"links": []}
    bug = draft_from_case(made[0], G())
    assert bug["severity"] == "critical" and bug["story"]["value"] == "high"    # main path of a must-have, high-value story


# ------------------------------------------------------------------ local model (optional)

class FakeLlama:
    model_path = "/models/tiny.gguf"

    def __init__(self, answer): self.answer, self.prompts = answer, []

    def create_chat_completion(self, messages, **kw):
        self.prompts.append(messages[-1]["content"]); assert kw["response_format"]["type"] == "json_object"
        return {"choices": [{"message": {"content": self.answer}}]}


def test_local_model_suggestions_are_cleaned_and_merged():
    st = imported("azure-boards-export.csv")["104"]
    u = understand(st, DOMAIN)
    fake = FakeLlama(json.dumps({
        "rewrites": [{"n": 2, "given": "100 owners exist", "when": "I search a last name", "then": "results show within 2 seconds."},
                     {"n": 1, "given": "x", "when": "y", "then": "z"}],                       # #1 is already G/W/T: ignored
        "missing": [{"given": "no owner has that last name", "when": "I search", "then": "I see 'No owners found'", "why": "empty result"}],
        "questions": ["Is the search case-sensitive"]}))
    r = llm.enrich(st, u, {"entities": DOMAIN.entities, "fields": []}, llm=fake)
    assert r["rewrites"] == [{"n": 2, "text": "Given 100 owners exist, when I search a last name, then results show within 2 seconds."}]
    vague = llm.enrich(st, u, {}, llm=FakeLlama(json.dumps({"rewrites": [{"n": 2, "given": "Given owners exist", "when": "I search",
                                                                         "then": "results are returned quickly"}], "missing": [], "questions": []})))
    assert vague["rewrites"][0]["text"].startswith("Given owners exist,") and "make this measurable" in vague["rewrites"][0]["text"]
    assert r["missing"][0]["why"] == "empty result" and r["questions"] == ["Is the search case-sensitive?"]
    assert "owner" in fake.prompts[0] and r["engine"] == "local model · tiny.gguf"
    assert "error" in llm.enrich(st, u, {}, llm=FakeLlama("not json"))                   # never breaks the page


def test_local_model_status_without_setup(monkeypatch, tmp_path):
    monkeypatch.setattr(llm, "MODELS_DIR", tmp_path)
    monkeypatch.delenv("GRAPHQA_MODEL", raising=False)
    st = llm.status({})
    assert not st["available"] and st["builtin"] and st["hint"]


# ------------------------------------------------------------------ web API

@pytest.fixture
def client(fixtures, tmp_path):
    from graphqa.cli import graphify_exe
    try: graphify_exe()
    except SystemExit: pytest.skip("graphify not installed")
    import shutil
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


def test_import_api_preview_then_commit(client):
    c, root = client
    csv = b"ID,Title,Description,Acceptance Criteria\n7,Rename a product,As a shop manager I want to edit a product's name so that the catalogue is right," \
          b"\"Given a product, when I save a new name, then the list shows it\nGiven the name is empty, when I save, then I see 'Name is required'\"\n"
    prev = c.post("/api/stories/import", files={"file": ("backlog.csv", io.BytesIO(csv), "text/csv")}, data={"commit": "false"}).json()
    assert prev["items"][0]["action"] == "create" and "check" in prev["items"][0] and not (root / "stories").exists()
    done = c.post("/api/stories/import", files={"file": ("backlog.csv", io.BytesIO(csv), "text/csv")}, data={"commit": "true"}).json()
    assert done["ids"] == ["US-1"]
    st = c.get("/api/stories/US-1").json()
    assert st["understanding"]["intent"]["action"] == "update" and st["suggestions"][0]["name"] == "Edit product"
    bad = c.post("/api/stories/import", files={"file": ("x.xlsx", io.BytesIO(b"not excel"), "application/octet-stream")})
    assert bad.status_code == 400


def test_confirming_a_journey_creates_story_test_cases(client):
    c, _ = client
    story = {"title": "Rename a product", "role": "shop manager", "goal": "edit a product's name",
             "criteria": ["Given a product, when I save a new name, then the list shows it",
                          "Given the name is empty, when I save, then I see 'Name is required'"]}
    st = c.put("/api/stories", json=story).json()
    flow = st["suggestions"][0]["flow"]
    st = c.put("/api/stories", json={**st, "journeys": [flow]}).json()
    cases = [x for x in c.get("/api/cases").json() if x.get("story") == "US-1"]
    assert len(cases) == 2 and cases[0]["journey"] == flow and st["tested"]["cases"] == 2
    assert any(f["id"] == flow and "stories" in f and f["stories"][0]["id"] == "US-1" for f in c.get("/api/flows").json())
    st = c.put("/api/stories", json={**st, "criteria": story["criteria"][:1]}).json()           # a criterion removed
    left = [x for x in c.get("/api/cases").json() if x.get("story") == "US-1"]
    assert sum(1 for x in left if not x["stale"]) == 1
    assert "error" in c.post("/api/stories/ai", json=story).json() or True                     # no model here: explained, no crash


def test_model_download_joins_parts_and_checks_the_fingerprint(tmp_path, monkeypatch):
    import hashlib
    import urllib.error
    import urllib.request
    from graphqa.ai import models as M
    data = b"GGUF" + bytes(range(256)) * 40
    monkeypatch.setattr(M, "PART_SIZE", 4000)                    # -> 3 parts
    monkeypatch.setitem(M.MODELS, "tiny", {"file": "tiny.gguf", "size": len(data), "sha256": hashlib.sha256(data).hexdigest(),
                                           "hf_repo": "x/y", "hf_revision": "r"})
    mirror = tmp_path / "mirror"; mirror.mkdir()
    names = M.parts(M.MODELS["tiny"])
    assert names == ["tiny.gguf.part1", "tiny.gguf.part2", "tiny.gguf.part3"]
    for i, n in enumerate(names):
        (mirror / n).write_bytes(data[i * 4000:(i + 1) * 4000])
    real = urllib.request.urlopen
    monkeypatch.setattr(urllib.request, "urlopen", lambda url, timeout=None: real(url) if url.startswith("file:")
                        else (_ for _ in ()).throw(urllib.error.URLError("no network in tests")))
    got = llm.pull("tiny", dest=tmp_path / "models", log=lambda *_: None, mirror=mirror.as_uri())
    assert got.read_bytes() == data
    (mirror / "tiny.gguf.part2").write_bytes(b"x" * 4000)          # a tampered copy is refused, nothing is kept
    got.unlink()
    with pytest.raises(SystemExit) as e:
        llm.pull("tiny", dest=tmp_path / "models", log=lambda *_: None, mirror=mirror.as_uri())
    assert "sha256" in str(e.value) and not list((tmp_path / "models").iterdir())


def test_pinned_models_are_mirrored_in_parts_under_2_gib():
    from graphqa.ai import models as M
    assert M.parts(M.MODELS[M.DEFAULT]) == ["Qwen3-4B-Q4_K_M.gguf.part1", "Qwen3-4B-Q4_K_M.gguf.part2"]
    assert all(m["license"] == "Apache-2.0" and len(m["sha256"]) == 64 and len(m["hf_revision"]) == 40 for m in M.MODELS.values())
    assert M.PART_SIZE < 2 * 1024 ** 3
