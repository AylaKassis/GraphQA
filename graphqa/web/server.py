"""GraphQA local web app.  Run:  graphqa serve --data .graphqa  (then open http://localhost:8765)

Everything runs on the tester's machine; no code leaves it.
"""
from __future__ import annotations

from pathlib import Path

import json

from fastapi import Body, FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from ..store import Store
from ..testing.cases import generate
from .model import Model

STATIC = Path(__file__).parent / "static"


def create_app(data_dir: Path) -> FastAPI:
    model = Model(data_dir)
    store = Store(Path(data_dir) / "qa.json")
    app = FastAPI(title="GraphQA", docs_url="/api/docs")
    if not store.data["cases"]:
        store.merge_generated(generate(model.g, model.frontend))

    def known(nid):
        if nid not in model.g.by_id:
            raise HTTPException(404, "unknown node")
        return nid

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

    # ------------------------------------------------------------ test cases
    @app.get("/api/cases")
    def cases():
        return store.cases()

    @app.post("/api/cases/generate")
    def regenerate():
        return store.merge_generated(generate(model.g, model.frontend))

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

    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    @app.get("/")
    def index():
        return FileResponse(STATIC / "index.html")

    return app
