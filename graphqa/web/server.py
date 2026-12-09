"""GraphQA local web app.  Run:  graphqa serve --data .graphqa  (then open http://localhost:8765)

Everything runs on the tester's machine; no code leaves it.
"""
from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .model import Model

STATIC = Path(__file__).parent / "static"


def create_app(data_dir: Path) -> FastAPI:
    model = Model(data_dir)
    app = FastAPI(title="GraphQA", docs_url="/api/docs")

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

    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    @app.get("/")
    def index():
        return FileResponse(STATIC / "index.html")

    return app
