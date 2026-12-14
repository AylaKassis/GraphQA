"""Link frontend HTTP calls to backend endpoints (the API contract between two repos).

Match rule: same HTTP method AND same path, compared segment by segment.
  EXACT     every segment equal ('{}' runtime value == '{id}' path variable)
  INFERRED  a literal word stands where the other side has a variable - allowed only
            if the types agree ('mirror' can never bind to a numeric {floorId})
Edges added:  frontend function --calls_api--> Endpoint <--exposes_api-- backend handler
"""
from __future__ import annotations

import re
from collections import Counter

from .graph import Graph

NUMERIC = {"Long", "long", "Integer", "int", "Short", "short"}


def _segs(p: str) -> list[str]:
    return [s for s in p.strip("/").split("/") if s]


def _pattern(p: str) -> str:
    return re.sub(r'\{[^}]*\}', '{}', p)


def compare(call_path: str, ep: dict) -> str | None:
    a, b, names = _segs(_pattern(call_path)), _segs(_pattern(ep["path"])), _segs(ep["path"])
    if len(a) != len(b):
        return None
    level = "EXACT"
    for x, y, name in zip(a, b, names):
        if x == y: continue
        if x == "{}" and y != "{}":
            level = "INFERRED"; continue
        if y == "{}" and x != "{}":
            if ep.get("path_var_types", {}).get(name.strip("{}")) in NUMERIC and not x.isdigit():
                return None
            level = "INFERRED"; continue
        return None
    return level


def link(graph: Graph, endpoints: list[dict], calls: list[dict], backend, frontend: str,
         origin="contract", manual_links: list[dict] | None = None) -> dict:
    """`manual_links`: [{file, line, endpoint: "GET /path"}] - a tester's fix for a call GraphQA could not resolve."""
    graph.drop_origin(origin)
    default_repo = backend if isinstance(backend, str) else (backend[0] if backend else None)
    by_key = {f"{e['method']} {e['path']}": e for e in endpoints}
    manual = {(m["file"], int(m["line"])): m["endpoint"] for m in manual_links or []
              if m.get("endpoint") in by_key or m.get("endpoint") == "EXTERNAL"}
    results = []
    for c in calls:
        c = {k: v for k, v in c.items() if k not in ("status", "confidence", "endpoint", "backend_methods")}
        target = manual.get((c["file"], c["line"]))
        if target == "EXTERNAL":                       # a tester said: another service / third party handles this
            results.append({**c, "status": "EXTERNAL", "confidence": "MANUAL"}); continue
        if target:
            results.append({**c, "status": "MATCHED", "confidence": "MANUAL", "endpoint": target}); continue
        if c["kind"] != "api":
            results.append({**c, "status": "EXTERNAL" if c["kind"] == "external" else "UNRESOLVED"}); continue
        hits, wrong_method = [], []
        for e in endpoints:
            lvl = compare(c["path"], e)
            if lvl is None: continue
            if e["method"] in (c["method"], "ANY"): hits.append((lvl, e))
            elif lvl == "EXACT": wrong_method.append(e)
        hits.sort(key=lambda h: h[0] != "EXACT")
        if hits:
            results.append({**c, "status": "MATCHED", "confidence": hits[0][0], "endpoint": f"{hits[0][1]['method']} {hits[0][1]['path']}"})
        elif wrong_method:
            results.append({**c, "status": "WRONG_METHOD", "endpoint": f"? {wrong_method[0]['path']}",
                            "backend_methods": sorted({e["method"] for e in wrong_method})})
        else:
            results.append({**c, "status": "NO_ENDPOINT"})

    ep_ids = {}
    for e in endpoints:
        key = f"{e['method']} {e['path']}"
        nid = graph.add_node({"id": f"endpoint::{key}", "label": key, "file_type": "endpoint", "repo": "contract",
                              "source_file": e.get("handler_file") or e["source"], "source_location": f"L{e.get('line') or 1}",
                              "metadata": {k: e.get(k) for k in ("method", "path", "summary", "operation_id", "source")}}, origin)
        ep_ids[key] = nid
        h = e.get("handler_file") and graph.find_function(e.get("repo", default_repo), e["handler_file"], e["handler"])
        if h:
            graph.add_edge(h, nid, "exposes_api", origin, file=e["handler_file"], line=e.get("line"))
    for r in results:
        if r["status"] != "MATCHED": continue
        src = ((graph.find_function(frontend, r["file"], r["function"]) or graph.find(frontend, r["file"], f".{r['function']}"))
               if r["function"] else None) or graph.find_file(frontend, r["file"])
        if src:
            graph.add_edge(src, ep_ids[r["endpoint"]], "calls_api", origin, confidence=r["confidence"], file=r["file"], line=r["line"])
    called = {r["endpoint"] for r in results if r["status"] == "MATCHED"}
    return {"results": results, "unused_endpoints": [e for e in endpoints if f"{e['method']} {e['path']}" not in called],
            "summary": dict(Counter(r["status"] for r in results))}
