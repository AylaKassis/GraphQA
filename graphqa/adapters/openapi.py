"""Backend adapter: REST endpoints from an OpenAPI (Swagger) contract.

Contract-first projects (like spring-petclinic-rest) declare the API in openapi.yml
and generate Java interfaces from it; the controllers only implement those interfaces.
The contract is then the most reliable source: method + path + parameter types.
Each operation is linked to the Java method named after its operationId (what the
OpenAPI generator produces), so impact analysis can continue into the code.
"""
from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import urlparse

import yaml

SPEC_GLOBS = ["src/main/resources/**/openapi*.y*ml", "src/main/resources/**/swagger*.y*ml",
              "**/openapi*.y*ml", "**/openapi*.json"]
NUMERIC = {"integer", "number"}


def find_specs(repo: Path) -> list[Path]:
    seen = []
    for g in SPEC_GLOBS:
        for p in repo.glob(g):
            if "node_modules" in p.parts or "target" in p.parts or p in seen:
                continue
            seen.append(p)
    return seen


def extract(repo: Path) -> dict:
    specs = find_specs(repo)
    if not specs:
        return {"endpoints": [], "problems": [], "specs": []}
    java = {f: f.read_text(encoding="utf-8", errors="ignore") for f in (repo / "src/main/java").rglob("*.java")}
    # operationId -> (file, line) of a method with that name in a class that implements an interface
    impl = {}
    # controllers first: a service may have a method with the same name as an operationId
    ordered = sorted(java.items(), key=lambda kv: "@RestController" not in kv[1] and "@Controller" not in kv[1])
    for f, src in ordered:
        if not re.search(r'class\s+\w+[^{]*\bimplements\b', src):
            continue
        if "@RestController" not in src and "@Controller" not in src:
            continue
        for m in re.finditer(r'public\s+[\w<>\[\], ?]+\s+(\w+)\s*\(', src):
            impl.setdefault(m.group(1), (str(f.relative_to(repo)), src.count("\n", 0, m.start()) + 1))

    endpoints, problems = [], []
    for spec in specs:
        doc = yaml.safe_load(spec.read_text())
        base = ""
        if doc.get("servers"):
            base = urlparse(doc["servers"][0].get("url", "")).path.rstrip("/")
        elif doc.get("basePath"):
            base = doc["basePath"].rstrip("/")
        for path, ops in (doc.get("paths") or {}).items():
            shared = ops.get("parameters", []) if isinstance(ops, dict) else []
            for verb, op in ops.items():
                if verb.lower() not in ("get", "post", "put", "patch", "delete"):
                    continue
                types = {}
                for prm in shared + op.get("parameters", []):
                    if "$ref" in prm:
                        ref = prm["$ref"].split("/")[-1]
                        prm = (doc.get("components", {}).get("parameters", {}) or {}).get(ref, {})
                    if prm.get("in") == "path":
                        t = (prm.get("schema") or {}).get("type") or prm.get("type")
                        types[prm.get("name")] = "Long" if t in NUMERIC else (t or "String")
                op_id = op.get("operationId")
                handler_file, line = impl.get(op_id, (None, None))
                if op_id and not handler_file:
                    problems.append(f"no implementing method for operationId {op_id}")
                endpoints.append({
                    "method": verb.upper(), "path": base + path, "path_var_types": types,
                    "handler_file": handler_file, "handler": op_id if handler_file else None,
                    "line": line, "source": f"openapi:{spec.relative_to(repo)}", "operation_id": op_id,
                    "summary": op.get("summary"),
                })
    return {"endpoints": endpoints, "problems": problems, "specs": [str(s.relative_to(repo)) for s in specs]}
