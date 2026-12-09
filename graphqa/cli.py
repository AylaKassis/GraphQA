"""GraphQA command line.

  graphqa analyze --backend ../api --frontend ../web --out .graphqa
  graphqa impact  --graph .graphqa/graph.json --repo api --file PetRestController --fn updatePet
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

from .adapters import angular, openapi, spring
from .core import contract, impact
from .core.graph import Graph


def run_graphify(repo: Path) -> Path:
    exe = shutil.which("graphify")
    if not exe:
        sys.exit("graphify not found: pip install graphifyy")
    subprocess.run([exe, "update", ".", "--no-cluster"], cwd=repo, check=True, capture_output=True)
    return repo / "graphify-out" / "graph.json"


def analyze(backend: Path, frontend: Path, out: Path, log=print) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    b, f = backend.name, frontend.name
    log(f"1/6 code graph (Graphify) for {b} and {f}")
    gb, gf = run_graphify(backend), run_graphify(frontend)
    merged = out / "graph.json"
    subprocess.run([shutil.which("graphify"), "merge-graphs", str(gb), str(gf), "--out", str(merged)],
                   check=True, capture_output=True)
    g = Graph.load(merged)
    # generated / vendored folders are not the application: keep them out of the graph
    gen = re.compile(r'(^|/)(docs|dist|build|target|coverage|node_modules|\.angular)/')
    drop = {n["id"] for n in g.data["nodes"] if gen.search(n.get("source_file") or "")}
    g.data["nodes"] = [n for n in g.data["nodes"] if n["id"] not in drop]
    g.data["links"] = [e for e in g.data["links"] if e["source"] not in drop and e["target"] not in drop]
    g.reindex()

    members = angular.members(frontend, g, f)
    log("2/6 backend endpoints (OpenAPI contract + Spring annotations)")
    oa, sp = openapi.extract(backend), spring.extract(backend)
    seen = {(e["method"], e["path"]) for e in oa["endpoints"]}
    endpoints = oa["endpoints"] + [e for e in sp["endpoints"] if (e["method"], e["path"]) not in seen]

    log("3/6 frontend HTTP calls")
    calls = angular.http_calls(frontend)

    log("4/6 contract: matching calls to endpoints")
    report = contract.link(g, endpoints, calls, b, f)
    g.reindex()

    log("5/6 dependency injection + templates")
    di = angular.di_calls(frontend, g, f)
    g.reindex()
    tpl = angular.templates(frontend, g, f)
    g.reindex()

    log("6/6 routes (screens)")
    rts = angular.routes(frontend, g, f)
    g.save(merged)

    summary = {"backend": b, "frontend": f, "endpoints": len(endpoints), "http_calls": len(calls),
               "contract": report["summary"], "unused_endpoints": len(report["unused_endpoints"]),
               "di": dict(di), "templates": dict(tpl), "screens": len(rts),
               "nodes": len(g.data["nodes"]), "edges": len(g.data["links"])}
    (out / "contract.json").write_text(json.dumps(report, indent=2, default=list))
    (out / "endpoints.json").write_text(json.dumps(endpoints, indent=2))
    (out / "summary.json").write_text(json.dumps(summary, indent=2))
    return summary


def main(argv=None):
    ap = argparse.ArgumentParser(prog="graphqa", description="Graph-based QA agent")
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("analyze", help="build the knowledge graph for a backend + frontend pair")
    a.add_argument("--backend", required=True, type=Path)
    a.add_argument("--frontend", required=True, type=Path)
    a.add_argument("--out", default=Path(".graphqa"), type=Path)
    i = sub.add_parser("impact", help="what does changing a function affect?")
    i.add_argument("--graph", default=Path(".graphqa/graph.json"), type=Path)
    i.add_argument("--repo", required=True)
    i.add_argument("--file", required=True, help="part of the file path")
    i.add_argument("--fn", required=True, help="function / method name")
    t = sub.add_parser("test", help="run the frontend's tests: results + per-test-file coverage")
    t.add_argument("--frontend", required=True, type=Path)
    t.add_argument("--data", default=Path(".graphqa"), type=Path)
    t.add_argument("--skip-coverage", action="store_true")
    sv = sub.add_parser("serve", help="open the web app")
    sv.add_argument("--data", default=Path(".graphqa"), type=Path)
    sv.add_argument("--port", default=8765, type=int)
    args = ap.parse_args(argv)

    if args.cmd == "analyze":
        print(json.dumps(analyze(args.backend.resolve(), args.frontend.resolve(), args.out), indent=2))
    elif args.cmd == "test":
        from .store import Store
        from .testing import cases, frontend as fe
        repo = args.frontend.resolve()
        r = fe.run_results(repo, args.data / "tests")
        print(f"tests: {r['passed']}/{r['total']} passed ({r['files']} files)")
        if not args.skip_coverage:
            fe.run_coverage(repo, args.data / "tests")
        g = Graph.load(args.data / "graph.json")
        print("coverage:", fe.coverage_to_graph(g, repo, repo.name, args.data / "tests"))
        g.save(args.data / "graph.json")
        print("test cases:", Store(args.data / "qa.json").merge_generated(cases.generate(g, repo.name)))
    elif args.cmd == "serve":
        import uvicorn
        from .web.server import create_app
        print(f"GraphQA running at http://localhost:{args.port}")
        uvicorn.run(create_app(args.data), host="127.0.0.1", port=args.port, log_level="warning")
    elif args.cmd == "impact":
        g = Graph.load(args.graph)
        start = [n["id"] for n in g.data["nodes"] if n.get("repo") == args.repo and args.file in (n.get("source_file") or "")
                 and n["label"] in (f".{args.fn}()", f"{args.fn}()")]
        if not start:
            sys.exit("function not found in graph")
        r = impact.analyze(g, start)
        N = g.by_id
        for o in r["impacted"]:
            n = N[o["id"]]
            print("  " * o["depth"] + (f"<-{o['via']}- " if o["via"] else "CHANGE: ") +
                  f"[{n.get('repo')}] {(n.get('source_file') or '').split('/')[-1]}  {n['label']}")
        print("\nscreens:"); [print("   " + "  <-  ".join(s)) for s in r["screens"]]


if __name__ == "__main__":
    main()
