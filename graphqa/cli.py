"""GraphQA command line.

  graphqa init   [folder]            detect the projects in a folder and write graphqa.yml
  graphqa run                        analyze + test + open the app, all from graphqa.yml
  graphqa analyze | test | serve     the same steps one at a time (graphqa.yml, or flags)
  graphqa impact --repo api --file PetRestController --fn updatePet
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

from .adapters import angular, openapi, spring, spring_clients
from .core import contract, impact
from .core.graph import Graph

ALWAYS_IGNORED = ["docs", "dist", "build", "target", "coverage", "node_modules", ".angular"]


def graphify_exe() -> str:
    """Graphify is a dependency: with pipx / venv installs it sits next to our own Python, not on PATH."""
    local = Path(sys.executable).parent / ("graphify.exe" if sys.platform == "win32" else "graphify")
    exe = str(local) if local.exists() else shutil.which("graphify")
    if not exe:
        sys.exit("graphify not found: pip install graphifyy")
    return exe


def run_graphify(repo: Path) -> Path:
    exe = graphify_exe()
    subprocess.run([exe, "update", ".", "--no-cluster"], cwd=repo, check=True, capture_output=True)
    return repo / "graphify-out" / "graph.json"


def analyze(backends, frontend: Path, out: Path, log=print, settings: dict | None = None) -> dict:
    """Build the knowledge graph. `backends` is one path or a list (microservices behind a gateway)."""
    backends = [backends] if isinstance(backends, (str, Path)) else list(backends)
    settings = settings or {}
    api = settings.get("api") or {}
    out = Path(out); out.mkdir(parents=True, exist_ok=True)
    names, f = [b.name for b in backends], frontend.name
    if len(set(names + [f])) != len(names) + 1:
        sys.exit(f"project folders must have different names: {names + [f]}")

    log(f"1/6 code graph (Graphify) for {', '.join(names)} and {f}")
    graphs = [run_graphify(b) for b in backends] + [run_graphify(frontend)]
    merged = out / "graph.json"
    subprocess.run([graphify_exe(), "merge-graphs", *map(str, graphs), "--out", str(merged)],
                   check=True, capture_output=True)
    g = Graph.load(merged)
    folders = ALWAYS_IGNORED + [i.strip("/") for i in settings.get("ignore") or []]
    gen = re.compile(r'(^|/)(' + "|".join(map(re.escape, folders)) + r')/')
    drop = {n["id"] for n in g.data["nodes"] if gen.search(n.get("source_file") or "")}
    g.data["nodes"] = [n for n in g.data["nodes"] if n["id"] not in drop]
    g.data["links"] = [e for e in g.data["links"] if e["source"] not in drop and e["target"] not in drop]
    g.reindex()
    angular.members(frontend, g, f)

    log("2/6 backend endpoints (OpenAPI contracts + Spring annotations)")
    endpoints = []
    for b in backends:
        oa, sp = openapi.extract(b), spring.extract(b)
        seen = {(e["method"], e["path"]) for e in oa["endpoints"]}
        for e in oa["endpoints"] + [e for e in sp["endpoints"] if (e["method"], e["path"]) not in seen]:
            endpoints.append({**e, "repo": b.name})

    log("3/6 frontend HTTP calls")
    calls = angular.http_calls(frontend, known_calls=api.get("known_calls") or {})
    for c in calls:                                     # gateway / proxy rewrites, as configured
        for rw in api.get("rewrites") or []:
            if c["path"].startswith(rw["from"]):
                c["path_before_rewrite"], c["path"] = c["path"], rw["to"] + c["path"][len(rw["from"]):]
                break

    log("4/6 contract: matching calls to endpoints")
    report = contract.link(g, endpoints, calls, names, f, manual_links=settings.get("links") or [])
    g.reindex()

    log("    service -> service calls and messages")
    services = {b.name: spring_clients.extract(b) for b in backends}
    svc = contract.link_services(g, endpoints, services)
    (out / "services.json").write_text(json.dumps({"raw": services, **svc}, indent=2))
    g.reindex()

    log("5/6 dependency injection + templates")
    di = angular.di_calls(frontend, g, f); g.reindex()
    tpl = angular.templates(frontend, g, f); g.reindex()

    log("6/6 routes (screens)")
    rts = angular.routes(frontend, g, f)
    g.save(merged)

    summary = {"backend": ", ".join(names), "backends": names, "frontend": f, "endpoints": len(endpoints),
               "http_calls": len(calls), "contract": report["summary"], "unused_endpoints": len(report["unused_endpoints"]), "services": svc["summary"], "graphqa_version": __import__("graphqa").__version__,
               "di": dict(di), "templates": dict(tpl), "screens": len(rts),
               "nodes": len(g.data["nodes"]), "edges": len(g.data["links"])}
    (out / "contract.json").write_text(json.dumps(report, indent=2, default=list))
    (out / "endpoints.json").write_text(json.dumps(endpoints, indent=2))
    (out / "summary.json").write_text(json.dumps(summary, indent=2))
    return summary


def run_tests(frontend: Path, data: Path, coverage=True, log=print) -> None:
    from .store import Store
    from .testing import cases, frontend as fe
    repo = frontend.resolve()
    r = fe.run_results(repo, data / "tests", log=log)
    log(f"tests: {r['passed']}/{r['total']} passed ({r['files']} files)")
    if coverage:
        fe.run_coverage(repo, data / "tests", log=log)
    g = Graph.load(data / "graph.json")
    log(f"coverage: {fe.coverage_to_graph(g, repo, repo.name, data / 'tests')}")
    g.save(data / "graph.json")
    log(f"test cases: {Store(data / 'qa.json').merge_generated(cases.generate(g, repo.name))}")


def serve(data: Path, port: int, config: Path | None = None, host: str | None = None) -> None:
    import os
    import uvicorn
    from .web.server import create_app
    host = host or os.environ.get("GRAPHQA_HOST", "127.0.0.1")     # local only, unless asked (e.g. in Docker)
    print(f"GraphQA running at http://localhost:{port}")
    uvicorn.run(create_app(data, config=config), host=host, port=port, log_level="warning")


def init(folder: Path, force=False) -> Path:
    from . import config as cfg
    target = folder / "graphqa.yml"
    if target.exists() and not force:
        sys.exit(f"{target} already exists (use --force to overwrite)")
    found = cfg.detect(folder)
    if not found["frontends"]:
        sys.exit("No Angular frontend found here. GraphQA v0.2 supports Angular frontends (React is on the roadmap).")
    if not found["backends"]:
        sys.exit("No Spring Boot or OpenAPI backend found here.")
    fe = found["frontends"][0]
    print(f"frontend: {fe['path'].name} ({fe['framework']})")
    ranked = cfg.score_backends(fe["path"], found["backends"])
    chosen = [b for b in ranked if b["matched"]] or ranked[:1]
    for b in cfg.called_services(chosen, [x for x in ranked if x not in chosen]):   # services the chosen ones call
        b["called_by"] = True; chosen.append(b)
    for b in ranked:
        print(f"backend:  {b['path'].name} ({b['framework']}) - {b['endpoints']} endpoints, "
              f"serves {b['matched']} of the frontend's calls" + (", called by another service" if b.get("called_by") else "")
              + ("  ✔" if b in chosen else ""))
    hints = cfg.unresolved_bases(fe["path"])
    path = cfg.write(folder, fe, chosen, [b for b in ranked if b not in chosen], hints)
    print(f"\nwrote {path}" + (f"  ({len(hints)} unresolved URL base(s) noted inside)" if hints else ""))
    print("next:  graphqa run")
    return path


def progress(msg: str) -> None:
    print(msg, file=sys.stderr)          # keep stdout for the JSON summary


def stories_cmd(args, conf) -> None:
    from .stories import importer, standards
    from .stories.files import StoryFiles
    st_conf = (conf or {}).get("stories") or {}
    base = (args.config or Path("graphqa.yml")).resolve().parent if conf else Path.cwd()
    sf = StoryFiles(base / st_conf.get("path", "stories"))
    if args.action == "import":
        if not args.file: sys.exit("give the file: graphqa stories import backlog.xlsx")
        plan = importer.plan_import(importer.read_table(args.file), sf.all(), st_conf.get("columns"), source=args.file.name)
        print("columns: " + ", ".join(f"{k} <- '{v}'" for k, v in plan["mapping"].items()))
        for w in plan["warnings"]: print("note: " + w)
        for it in plan["items"]:
            c = standards.check(it["story"], st_conf.get("rules"))
            print(f"  {it['action']:6} {it['story'].get('ref') or '':10} {it['story']['title'][:50]:50} "
                  f"{'ready' if c['ready'] else 'not ready'} ({c['score']})")
        for sk in plan["skipped"]: print(f"  skip   row {sk['row']}: {sk['reason']}")
        if args.dry_run:
            print("dry run - nothing written"); return
        saved = importer.apply_import(plan, sf)
        print(f"{len(saved)} stories written to {sf.dir}")
    else:
        bad = 0
        for st in sf.all():
            c = standards.check(st, st_conf.get("rules"))
            bad += not c["ready"]
            print(f"{st['id']:8} {'READY    ' if c['ready'] else 'NOT READY'} {c['score']:3}  {st.get('title', '')[:50]}")
            for f in c["findings"]:
                if f["level"] != "tip": print(f"           {f['level']}: {f['title']}")
        print(f"\n{bad} of {len(sf.all())} stories not ready")
        if args.fail_if_not_ready and bad: sys.exit(1)


def main(argv=None):
    from . import __version__
    ap = argparse.ArgumentParser(prog="graphqa", description="Graph-based QA agent")
    ap.add_argument("--version", action="version", version=f"graphqa {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("init", help="detect the projects in a folder and write graphqa.yml")
    s.add_argument("folder", nargs="?", default=Path("."), type=Path)
    s.add_argument("--force", action="store_true")
    r = sub.add_parser("run", help="analyze + test + open the app, from graphqa.yml")
    r.add_argument("--config", default=Path("graphqa.yml"), type=Path)
    r.add_argument("--no-test", action="store_true", help="skip running the tests")
    r.add_argument("--fetch", action="store_true", help="clone / update the repositories first")
    r.add_argument("--port", default=8765, type=int)
    r.add_argument("--host", help="address to listen on (default 127.0.0.1)")
    f = sub.add_parser("fetch", help="clone / update the repositories listed in graphqa.yml (read only)")
    f.add_argument("--config", default=Path("graphqa.yml"), type=Path)
    c = sub.add_parser("check", help="CI gate: fail if calls reach no endpoint or use the wrong method")
    c.add_argument("--config", type=Path)
    c.add_argument("--data", default=Path(".graphqa"), type=Path)
    c.add_argument("--report", type=Path, help="also write the Markdown report to this file")
    c.add_argument("--fail-on", default="WRONG_METHOD,NO_ENDPOINT", help="statuses that fail (comma separated)")
    a = sub.add_parser("analyze", help="build the knowledge graph")
    a.add_argument("--config", type=Path)
    a.add_argument("--backend", action="append", type=Path, help="repeat for several backends")
    a.add_argument("--frontend", type=Path)
    a.add_argument("--out", default=Path(".graphqa"), type=Path)
    t = sub.add_parser("test", help="run the frontend's tests: results + per-test-file coverage")
    t.add_argument("--config", type=Path)
    t.add_argument("--frontend", type=Path)
    t.add_argument("--data", default=Path(".graphqa"), type=Path)
    t.add_argument("--skip-coverage", action="store_true")
    sv = sub.add_parser("serve", help="open the web app")
    sv.add_argument("--config", type=Path)
    sv.add_argument("--data", default=Path(".graphqa"), type=Path)
    sv.add_argument("--port", default=8765, type=int)
    sv.add_argument("--host", help="address to listen on (default 127.0.0.1)")
    us = sub.add_parser("stories", help="user stories: import a CSV / Excel export, or check them against the standards")
    us.add_argument("action", choices=["import", "check"])
    us.add_argument("file", nargs="?", type=Path, help="import: the .csv / .xlsx file")
    us.add_argument("--config", type=Path)
    us.add_argument("--dry-run", action="store_true", help="import: show what would happen, write nothing")
    us.add_argument("--fail-if-not-ready", action="store_true", help="check: exit 1 when a story is not ready (CI)")
    ai = sub.add_parser("ai", help="optional local language model: status, or download one (once, no account)")
    ai.add_argument("action", choices=["status", "pull"])
    ai.add_argument("--config", type=Path)
    ai.add_argument("--small", action="store_true", help="a smaller model (~1.1 GB) for machines with little memory")
    ai.add_argument("--mirror", help="download from this address instead (e.g. your company's file server)")
    i = sub.add_parser("impact", help="what does changing a function affect?")
    i.add_argument("--graph", default=Path(".graphqa/graph.json"), type=Path)
    i.add_argument("--repo", required=True)
    i.add_argument("--file", required=True, help="part of the file path")
    i.add_argument("--fn", required=True, help="function / method name")
    args = ap.parse_args(argv)

    conf = None
    if getattr(args, "config", None) or (args.cmd in ("analyze", "test", "serve", "check") and not getattr(args, "frontend", None)
                                         and Path("graphqa.yml").exists()):
        from . import config as cfg
        path = args.config or Path("graphqa.yml")
        if not path.exists():
            sys.exit(f"{path} not found - run `graphqa init` first")
        conf = cfg.load(path)

    if args.cmd == "init":
        init(args.folder, args.force)
    elif args.cmd == "stories":
        stories_cmd(args, conf)
    elif args.cmd == "ai":
        from .ai import llm
        if args.action == "pull":
            from .ai import models
            llm.pull(models.SMALL if args.small else models.DEFAULT, mirror=args.mirror)
        st = llm.status(conf)
        print("built-in understanding: always on (no model needed)")
        print(f"local model: {'ready - ' + st['model'] if st['available'] else 'not set up'}")
        if st["hint"]: print("  " + st["hint"])
    elif args.cmd == "check":
        from .check import run as check
        code, md = check(conf["out_path"] if conf else args.data, tuple(x.strip() for x in args.fail_on.split(",") if x.strip()))
        print(md)
        if args.report: args.report.write_text(md)
        sys.exit(code)
    elif args.cmd == "fetch":
        from .fetch import fetch_all
        res = fetch_all(conf)
        if any(v.startswith("FAILED") for v in res.values()): sys.exit(1)
    elif args.cmd == "run":
        if args.fetch:
            from .fetch import fetch_all
            fetch_all(conf, log=progress)
        analyze(conf["backend_paths"], conf["frontend_path"], conf["out_path"], settings=conf)
        if not args.no_test:
            run_tests(conf["frontend_path"], conf["out_path"])
        serve(conf["out_path"], args.port, config=args.config, host=args.host)
    elif args.cmd == "analyze":
        if conf:
            res = analyze(conf["backend_paths"], conf["frontend_path"], conf["out_path"], settings=conf, log=progress)
        else:
            if not (args.backend and args.frontend):
                sys.exit("give --backend and --frontend, or create graphqa.yml with `graphqa init`")
            res = analyze([b.resolve() for b in args.backend], args.frontend.resolve(), args.out, log=progress)
        print(json.dumps(res, indent=2))
    elif args.cmd == "test":
        frontend = conf["frontend_path"] if conf else args.frontend
        if not frontend: sys.exit("give --frontend, or create graphqa.yml with `graphqa init`")
        run_tests(frontend, conf["out_path"] if conf else args.data, coverage=not args.skip_coverage)
    elif args.cmd == "serve":
        serve(conf["out_path"] if conf else args.data, args.port, config=(args.config or Path("graphqa.yml")) if conf else None,
              host=args.host)
    elif args.cmd == "impact":
        g = Graph.load(args.graph)
        start = [n["id"] for n in g.data["nodes"] if n.get("repo") == args.repo and args.file in (n.get("source_file") or "")
                 and n["label"] in (f".{args.fn}()", f"{args.fn}()")]
        if not start:
            sys.exit("function not found in graph")
        res = impact.analyze(g, start)
        N = g.by_id
        for o in res["impacted"]:
            n = N[o["id"]]
            print("  " * o["depth"] + (f"<-{o['via']}- " if o["via"] else "CHANGE: ") +
                  f"[{n.get('repo')}] {(n.get('source_file') or '').split('/')[-1]}  {n['label']}")
        print("\nscreens:"); [print("   " + "  <-  ".join(x)) for x in res["screens"]]


if __name__ == "__main__":
    main()
