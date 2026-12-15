"""GraphQA local web app.  Run:  graphqa serve --data .graphqa  (then open http://localhost:8765)

Everything runs on the tester's machine; no code leaves it.
"""
from __future__ import annotations

from pathlib import Path

import json
import re

from fastapi import Body, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

import os

from .. import config as cfg
from ..bugs import report
from ..core import contract as contract_mod
from ..core.contract import compare
from ..store import Store
from .. import flows as flows_mod
from ..stories import match as story_match
from ..stories import standards
from ..stories.files import StoryFiles
from ..stories import importer
from ..stories import cases as story_cases
from ..ai.understand import Domain, understand
from ..ai import llm
from ..testing.cases import generate
from .model import Model

STATIC = Path(__file__).parent / "static"


def create_app(data_dir: Path, config: Path | None = None) -> FastAPI:
    config = Path(config).resolve() if config else None
    model = Model(data_dir)
    store = Store(Path(data_dir) / "qa.json")
    app = FastAPI(title="GraphQA", docs_url="/api/docs")
    if not store.data["cases"]:
        store.merge_generated(generate(model.g, model.frontend))

    def known(nid):
        if nid not in model.g.by_id:
            raise HTTPException(404, "unknown node")
        return nid

    @app.get("/api/version")
    def version():
        from .. import __version__
        return {"version": __version__}

    @app.get("/api/map")
    def system_map():
        return model.system_map()

    @app.get("/api/node")
    def node(id: str):
        return model.details(known(id))

    @app.get("/api/impact")
    def impact(id: str):
        return model.impact(known(id))

    @app.get("/api/search")
    def search(q: str):
        return model.search(q)

    @app.get("/api/contract")
    def contract():
        return model.contract

    # ------------------------------------------------------------ user stories
    conf_data = cfg.load(config) if config else {}
    stories_dir = (Path(config).parent / (conf_data.get("stories") or {}).get("path", "stories")) if config \
        else Path(data_dir).resolve().parent / "stories"
    rules = (conf_data.get("stories") or {}).get("rules", {})
    sf = StoryFiles(stories_dir)
    WIRE_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif",
                  ".webp": "image/webp", ".pdf": "application/pdf"}          # no SVG: it can carry scripts

    synonyms = (conf_data.get("ai") or {}).get("synonyms") or {}
    cache = {}

    def ctx():
        """Journeys and the project's vocabulary - built once per loaded graph."""
        if cache.get("g") is not model.g:
            fl = flows_mod.build(model.g, model.frontend)
            cache.update(g=model.g, flows=fl, by_id={f["id"]: f for f in fl}, domain=Domain.from_flows(fl, synonyms))
        return cache

    def story_view(st, light=False):
        c = ctx()
        u = understand(st, c["domain"])
        linked = [c["by_id"][j] for j in st.get("journeys", []) if j in c["by_id"]]
        view = {**st, "check": standards.check(st, rules),
                "journey_names": {j: c["by_id"][j]["name"] if j in c["by_id"] else "(no longer in the code)" for j in st.get("journeys", [])},
                "tested": _tested(st["id"]) if st.get("id") else None}
        if light: return view
        view["suggestions"] = [x for x in story_match.suggest(st, c["flows"], domain=c["domain"], u=u) if x["flow"] not in st.get("journeys", [])]
        view["understanding"] = u
        view["gaps"] = {f["id"]: story_match.gaps(u, f, c["domain"]) for f in linked}
        return view

    def _tested(sid):
        cs = [x for x in store.data["cases"].values() if x.get("story") == sid and not x.get("stale")]
        return {"cases": len(cs), **{r: sum(1 for x in cs if x.get("result") == r) for r in ("passed", "failed", "blocked")}}

    def make_story_cases(st):
        c = ctx()
        u = understand(st, c["domain"])
        flow = next((c["by_id"][j] for j in st.get("journeys", []) if j in c["by_id"]), None)
        made = story_cases.from_story(st, u, flow)
        return store.merge_generated(made, source="story", scope=lambda x: x.get("story") == st["id"])

    @app.get("/api/stories")
    def stories():
        return {"folder": str(stories_dir), "next_id": sf.next_id(),
                "items": [story_view(st, light=True) for st in sf.all()]}

    @app.get("/api/stories/{sid}")
    def story(sid: str):
        st = sf.get(sid)
        if not st: raise HTTPException(404, "unknown story")
        return story_view(st)

    @app.post("/api/stories/check")
    def check_draft(draft: dict = Body(...)):
        c = ctx()
        u = understand(draft, c["domain"])
        linked = [c["by_id"][j] for j in draft.get("journeys", []) or [] if j in c["by_id"]]
        return {"check": standards.check(draft, rules), "understanding": u,
                "suggestions": story_match.suggest(draft, c["flows"], domain=c["domain"], u=u),
                "gaps": {f["id"]: story_match.gaps(u, f, c["domain"]) for f in linked}}

    @app.get("/api/ai/status")
    def ai_status():
        return llm.status(conf_data)

    @app.post("/api/stories/ai")
    def ai_read(draft: dict = Body(...)):
        """Deeper reading by the local model (if set up). Slow-ish (seconds), so only on request."""
        c = ctx()
        u = understand(draft, c["domain"])
        flows = [c["by_id"][j] for j in draft.get("journeys", []) or [] if j in c["by_id"]] or \
                [c["by_id"][x["flow"]] for x in story_match.suggest(draft, c["flows"], domain=c["domain"], u=u)[:1]]
        vocab = {"entities": c["domain"].entities, "fields": [x for f in flows for x in f["goal"].get("fields", [])]}
        return llm.enrich(draft, u, vocab, conf_data)

    @app.post("/api/stories/import")
    async def import_stories(file: UploadFile = File(...), mapping: str = Form(""), commit: bool = Form(False)):
        """Preview (commit=false) or import (commit=true) a CSV / Excel export. The file is read here and not kept."""
        data = await file.read()
        if len(data) > 10 * 1024 * 1024: raise HTTPException(400, "file larger than 10 MB")
        try:
            rows = importer.read_table(data, file.filename or "")
        except Exception as e:                    # a broken or unsupported file: say so, do not crash
            raise HTTPException(400, f"cannot read this file: {e}")
        plan = importer.plan_import(rows, sf.all(), json.loads(mapping) if mapping else None, source=Path(file.filename or "").name)
        if commit:
            saved = importer.apply_import(plan, sf)
            return {"imported": len(saved), "skipped": len(plan["skipped"]), "ids": [x["id"] for x in saved]}
        for it in plan["items"]:
            it["check"] = {k: v for k, v in standards.check(it["story"], rules).items() if k != "findings"}
        return plan

    @app.post("/api/stories/{sid}/cases")
    def story_test_cases(sid: str):
        st = sf.get(sid)
        if not st: raise HTTPException(404, "unknown story")
        return make_story_cases(st)

    @app.put("/api/stories")
    def save_story(st: dict = Body(...)):
        allowed = {"id", "title", "value", "priority", "status", "estimate", "role", "goal", "benefit",
                   "criteria", "notes", "wireframes", "journeys", "ref", "source"}
        st = {k: v for k, v in st.items() if k in allowed}
        if st.get("id") and not re.fullmatch(r'[A-Za-z]+-\d+', st["id"]):
            raise HTTPException(400, "story ids look like US-12")
        saved = sf.save(st)
        if saved.get("criteria"): make_story_cases(saved)      # test cases follow the criteria and the confirmed journey
        return story_view(saved)

    @app.post("/api/stories/{sid}/wireframes")
    async def upload(sid: str, file: UploadFile = File(...)):
        st = sf.get(sid)
        if not st: raise HTTPException(404, "save the story first")
        ext = Path(file.filename or "").suffix.lower()
        if ext not in WIRE_TYPES: raise HTTPException(400, "wireframes: PNG, JPG, GIF, WebP or PDF")
        data = await file.read()
        if len(data) > 10 * 1024 * 1024: raise HTTPException(400, "file larger than 10 MB")
        name = sf.add_wireframe(sid, file.filename, data)
        st["wireframes"] = st["wireframes"] + [name]
        return story_view(sf.save(st))

    @app.get("/api/wireframes/{name}")
    def wireframe(name: str):
        f = (sf.wire_dir / name).resolve()
        if f.parent != sf.wire_dir.resolve() or not f.exists() or f.suffix.lower() not in WIRE_TYPES:
            raise HTTPException(404, "not found")
        return FileResponse(f, media_type=WIRE_TYPES[f.suffix.lower()], headers={"X-Content-Type-Options": "nosniff"})

    @app.get("/api/flows")
    def flows():
        stories_of = {}
        for st in sf.all():
            for j in st.get("journeys", []): stories_of.setdefault(j, []).append({"id": st["id"], "title": st.get("title"), "value": st.get("value")})
        return [{**f, "stories": stories_of.get(f["id"], [])} for f in ctx()["flows"]]

    @app.get("/api/services")
    def services():
        f = Path(data_dir) / "services.json"
        return {k: v for k, v in json.loads(f.read_text()).items() if k != "raw"} if f.exists() else {"calls": [], "topics": []}

    # ------------------------------------------------------------ test cases
    @app.get("/api/cases")
    def cases():
        return store.cases()

    @app.post("/api/cases/generate")
    def regenerate():
        res = store.merge_generated(generate(model.g, model.frontend))
        for st in sf.all():
            r = make_story_cases(st)
            res["added"] += r["added"]; res["updated"] += r["updated"]
        return res

    @app.patch("/api/cases/{cid}")
    def update_case(cid: str, changes: dict = Body(...)):
        if cid not in store.data["cases"]:
            raise HTTPException(404, "unknown test case")
        return store.update_case(cid, changes)

    # ------------------------------------------------------------ results
    @app.get("/api/results")
    def results():
        f = Path(data_dir) / "tests" / "test-results.json"
        auto = json.loads(f.read_text()) if f.exists() else None
        fns = [n for n in model.g.data["nodes"] if n.get("repo") == model.frontend and n["label"].startswith(".")
               and ".spec." not in (n.get("source_file") or "")]
        covered = {e["target"] for e in model.g.data["links"] if e["relation"] == "covers"}
        manual = [c for c in store.cases() if c["review"] != "rejected"]
        return {"automated": auto,
                "coverage": {"functions": len(fns), "covered": len([n for n in fns if n["id"] in covered]),
                             "measured": bool(covered)},
                "manual": {"total": len(manual), **{k: len([c for c in manual if c["result"] == k])
                                                    for k in ("passed", "failed", "blocked", "not run")}},
                "cases": [{k: c[k] for k in ("id", "title", "screens", "result", "review", "kind")} | {"last": (c.get("history") or [{}])[-1]}
                          for c in manual if c["result"] != "not run"]}

    # ------------------------------------------------------------ bugs
    @app.get("/api/bugs")
    def bugs():
        return [b | {"markdown": report.to_markdown(b)} for b in store.bugs()]

    @app.get("/api/bugs/draft")
    def bug_draft(case_id: str | None = None, test_file: str | None = None, test_name: str | None = None):
        if case_id:
            if case_id not in store.data["cases"]: raise HTTPException(404, "unknown test case")
            return report.draft_from_case(store.data["cases"][case_id], model.g)
        f = Path(data_dir) / "tests" / "test-results.json"
        tests = json.loads(f.read_text())["tests"] if f.exists() else []
        t = next((t for t in tests if t["file"] == test_file and t["name"] == test_name), None)
        if not t: raise HTTPException(404, "unknown test")
        return report.draft_from_test(t)

    @app.post("/api/bugs")
    def create_bug(fields: dict = Body(...)):
        b = store.create_bug(fields)
        return b | {"markdown": report.to_markdown(b)}

    @app.patch("/api/bugs/{bid}")
    def update_bug(bid: str, changes: dict = Body(...)):
        if bid not in store.data["bugs"]: raise HTTPException(404, "unknown bug")
        b = store.update_bug(bid, changes)
        return b | {"markdown": report.to_markdown(b)}

    @app.post("/api/bugs/{bid}/export/github")
    def export_bug(bid: str):
        if bid not in store.data["bugs"]: raise HTTPException(404, "unknown bug")
        b = store.data["bugs"][bid]
        if b.get("external", {}).get("github"): return b
        try:
            ext = report.export_github(b, store.data["settings"].get("github_repo", ""))
        except RuntimeError as e:
            raise HTTPException(400, str(e))
        return store.update_bug(bid, {"external": ext})

    @app.get("/api/settings")
    def settings():
        return {"github_repo": store.data["settings"].get("github_repo", ""), "github_token": bool(os.environ.get("GITHUB_TOKEN"))}

    @app.put("/api/settings")
    def save_settings(values: dict = Body(...)):
        store.data["settings"]["github_repo"] = values.get("github_repo", "").strip()
        store.save()
        return settings()

    # ------------------------------------------------------------ blind spots
    PROBLEMS = ("UNRESOLVED", "NO_ENDPOINT", "WRONG_METHOD")

    def endpoints():
        return json.loads((Path(data_dir) / "endpoints.json").read_text())

    def suggest(call, eps):
        """Endpoints most likely meant: same method first, then the most path segments in common."""
        segs = [x for x in call["path"].strip("/").split("/") if x and x != "{}"]
        scored = []
        for e in eps:
            es = set(e["path"].strip("/").split("/"))
            score = 3 * (e["method"] == call["method"]) + sum(1 for x in segs if x in es) + (2 if compare(call["path"], e) else 0)
            if score > 3 or (not segs and e["method"] == call["method"]):
                scored.append((score, f"{e['method']} {e['path']}"))
        return [k for _, k in sorted(scored, reverse=True)[:5]]

    @app.get("/api/blindspots")
    def blindspots():
        eps = endpoints()
        items = []
        for r in model.contract["results"]:
            fixed = r.get("confidence") == "MANUAL"
            if r["status"] not in PROBLEMS and not fixed: continue
            items.append({k: r.get(k) for k in ("method", "path", "url_expr", "class", "function", "file", "line", "status",
                                                "unresolved", "backend_methods", "endpoint", "path_before_rewrite")}
                         | {"fixed": fixed, "suggestions": [] if fixed else suggest(r, eps)})
        return {"items": items, "endpoints": sorted(f"{e['method']} {e['path']}" for e in eps),
                "config": str(config) if config else None}

    def apply_links():
        links = cfg.load(config)["links"]
        calls = model.contract["results"]
        rpt = contract_mod.link(model.g, endpoints(), calls, model.backends, model.frontend, manual_links=links)
        model.g.reindex()
        svc_file = Path(data_dir) / "services.json"
        if svc_file.exists():                      # endpoint nodes were rebuilt: re-link service -> service calls too
            contract_mod.link_services(model.g, endpoints(), json.loads(svc_file.read_text())["raw"])
            model.g.reindex()
        model.g.save(Path(data_dir) / "graph.json")
        (Path(data_dir) / "contract.json").write_text(json.dumps(rpt, indent=2, default=list))
        summ = json.loads((Path(data_dir) / "summary.json").read_text()); summ["contract"] = rpt["summary"]
        (Path(data_dir) / "summary.json").write_text(json.dumps(summ, indent=2))
        model.load(data_dir)
        store.merge_generated(generate(model.g, model.frontend))      # new links can mean new test-case evidence
        return rpt["summary"]

    @app.put("/api/links")
    def save_link(link: dict = Body(...)):
        if not config:
            raise HTTPException(400, "Start GraphQA from a graphqa.yml (graphqa run / graphqa serve) to save fixes.")
        ep = link.get("endpoint")
        if ep and ep != "EXTERNAL" and ep not in {f"{e['method']} {e['path']}" for e in endpoints()}:
            raise HTTPException(400, "unknown endpoint")
        cfg.set_link(Path(config), link["file"], int(link["line"]), ep or None)
        return {"contract": apply_links()}

    @app.get("/api/bugs/draft-call")
    def bug_draft_call(file: str, line: int):
        r = next((r for r in model.contract["results"] if r["file"] == file and r["line"] == line), None)
        if not r: raise HTTPException(404, "unknown call")
        return report.draft_from_call(r)

    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    @app.get("/")
    def index():
        return FileResponse(STATIC / "index.html")

    return app
