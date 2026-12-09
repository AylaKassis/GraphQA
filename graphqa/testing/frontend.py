"""Run a frontend's own tests and record two things:

1. results  - every test, its file, pass/fail and duration (one full run, JSON reporter)
2. coverage - which functions each TEST FILE executes (each spec run alone with V8 coverage),
              turned into graph edges:  test file --covers--> function   (confidence MEASURED)

Runners supported: Angular's unit-test builder (`ng test`, Vitest inside) and plain Vitest.
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

from ..core.graph import Graph


def detect(repo: Path) -> str:
    ang = repo / "angular.json"
    if ang.exists() and "@angular/build:unit-test" in ang.read_text():
        return "ng"
    pkg = json.loads((repo / "package.json").read_text())
    deps = {**pkg.get("dependencies", {}), **pkg.get("devDependencies", {})}
    if "vitest" in deps:
        return "vitest"
    raise RuntimeError("no supported test runner found (Angular unit-test builder or Vitest)")


def specs(repo: Path) -> list[str]:
    skip = ("node_modules", "/dist/", "-e2e/", "/e2e/")
    return sorted(str(p.relative_to(repo)) for p in repo.rglob("*.spec.ts") if not any(s in str(p) for s in skip))


def _cmd(runner: str, spec: str | None, coverage: bool, json_out: Path | None, cov_dir: Path | None) -> list[str]:
    if runner == "ng":
        c = ["npx", "ng", "test", "--no-watch", "--no-progress"]
        if spec: c += ["--include", spec.removeprefix("src/")]
        if coverage: c += ["--coverage", "--coverage-reporters", "json"]
        if json_out: c += ["--reporters", "json", "--output-file", str(json_out)]
        return c
    c = ["npx", "vitest", "run"] + ([spec] if spec else [])
    if coverage:
        c += ["--coverage.enabled", "--coverage.provider=v8", "--coverage.reporter=json",
              f"--coverage.reportsDirectory={cov_dir}"]
    if json_out: c += ["--reporter=json", f"--outputFile={json_out}"]
    return c


def run_results(repo: Path, out: Path, log=print) -> dict:
    """One full run: every test with its status."""
    runner = detect(repo)
    out = out.resolve()              # the runner works inside the repo: relative paths would land there
    out.mkdir(parents=True, exist_ok=True)
    raw = out / "vitest-results.json"
    log(f"running all tests ({runner})")
    p = subprocess.run(_cmd(runner, None, False, raw, None), cwd=repo, capture_output=True, text=True)
    data = json.loads(raw.read_text()) if raw.exists() else {}
    tests = []
    for f in data.get("testResults", []):
        rel = str(Path(f["name"]).relative_to(repo.resolve()))
        for a in f.get("assertionResults", []):
            tests.append({"file": rel, "name": a.get("fullName") or a.get("title"), "status": a["status"],
                          "duration_ms": round(a.get("duration") or 0, 1),
                          "message": "\n".join(a.get("failureMessages") or [])[:2000]})
    res = {"runner": runner, "exit_code": p.returncode, "started": data.get("startTime"),
           "files": len(data.get("testResults", [])), "total": data.get("numTotalTests", len(tests)),
           "passed": data.get("numPassedTests"), "failed": data.get("numFailedTests"), "tests": tests}
    (out / "test-results.json").write_text(json.dumps(res, indent=2))
    return res


def run_coverage(repo: Path, out: Path, log=print) -> list[str]:
    """Each spec alone with coverage. Resumable: finished specs are skipped."""
    runner, done = detect(repo), []
    out = out.resolve()
    cov_root = out / "coverage"
    cov_root.mkdir(parents=True, exist_ok=True)
    all_specs = specs(repo)
    for i, spec in enumerate(all_specs, 1):
        dest = cov_root / (spec.replace("/", "_").replace(".", "_") + ".json")
        if dest.exists():
            done.append(spec); continue
        tmp = repo / "coverage"
        shutil.rmtree(tmp, ignore_errors=True)
        subprocess.run(_cmd(runner, spec, True, None, tmp), cwd=repo, capture_output=True, text=True)
        found = next(tmp.rglob("coverage-final.json"), None) if tmp.exists() else None
        if found:
            shutil.copy(found, dest); done.append(spec)
        log(f"[{i}/{len(all_specs)}] {spec} {'ok' if found else 'NO COVERAGE'}")
    return done


def coverage_to_graph(graph: Graph, repo: Path, repo_name: str, out: Path, origin="coverage:frontend") -> dict:
    """test file --covers--> function, for every function the file's tests executed."""
    graph.drop_origin(origin)
    root = str(repo.resolve()) + "/"

    def contains(a, b):
        return (a["start"]["line"], a["start"]["column"] or 0) <= (b["start"]["line"], b["start"]["column"] or 0) and \
               (a["end"]["line"] or 10**9) >= (b["end"]["line"] or 0)

    edges, covered = 0, set()
    for spec in specs(repo):
        rep = out / "coverage" / (spec.replace("/", "_").replace(".", "_") + ".json")
        test_node = graph.find_file(repo_name, spec)
        if not rep.exists() or not test_node: continue
        best = {}
        for path, fc in json.loads(rep.read_text()).items():
            rel = path.split(root, 1)[-1]
            named = {i: m for i, m in fc["fnMap"].items() if not m["name"].startswith("(anonymous")}
            for i, cnt in fc["f"].items():
                if not cnt: continue
                m = fc["fnMap"][i]; name = m["name"]
                if name.startswith("(anonymous"):          # arrow callbacks count for the function around them
                    outer = [o for j, o in named.items() if j != i and contains(o["loc"], m["loc"])]
                    if not outer:                          # or for the class property that holds them
                        nid = _property_at(graph, repo_name, rel, m["loc"]["start"]["line"])
                        if nid: best[nid] = max(best.get(nid, 0), cnt)
                        continue
                    name = min(outer, key=lambda o: o["loc"]["end"]["line"] - o["loc"]["start"]["line"])["name"]
                name = name.split(".")[-1]
                nid = graph.find_function(repo_name, rel, name) or graph.find(repo_name, rel, f".{name}")
                if not nid and fc["fnMap"][i]["name"].startswith("(anonymous"):
                    # compilers move class-property initialisers into the constructor: credit the property
                    nid = _property_at(graph, repo_name, rel, m["loc"]["start"]["line"])
                if nid: best[nid] = max(best.get(nid, 0), cnt)
        for nid, cnt in best.items():
            graph.add_edge(test_node, nid, "covers", origin, confidence="MEASURED", file=spec, hits=cnt)
            edges += 1; covered.add(nid)
    fns = [n for n in graph.data["nodes"] if n.get("repo") == repo_name and n["label"].startswith(".")
           and ".spec." not in (n.get("source_file") or "")]
    return {"covers_edges": edges, "functions": len(fns), "covered": len(covered & {n["id"] for n in fns})}


def _property_at(graph: Graph, repo_name: str, file: str, line: int):
    """The behaviour-property node (e.g. `petForm = form(...)`) whose definition is closest above `line`."""
    best = None
    for n in graph.data["nodes"]:
        if n.get("repo") == repo_name and n.get("source_file") == file and (n.get("metadata") or {}).get("kind") == "property":
            start = int((n.get("source_location") or "L0")[1:])
            if start <= line and (best is None or start > best[0]): best = (start, n["id"])
    return best[1] if best else None
