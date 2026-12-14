"""Deterministic impact analysis: what does a change reach?

Start at the changed node(s) and walk to everything that depends on them:
  handler  --exposes_api-->  endpoint      (forward: the endpoint changes with its handler)
  X <--calls / calls_api / binds / emits-- Y  (backward: Y depends on X)
Then report the UI elements and screens reached, and - from measured coverage -
which tests really execute the impacted code and where there is no test at all.
No LLM is involved: the same change always gives the same result.
"""
from __future__ import annotations

from collections import defaultdict, deque

from .graph import Graph

DEPENDS = ("calls", "indirect_call", "calls_api", "binds", "emits", "consumes", "published_by")
TEST_HINTS = (".spec.", "/spec/", "Test.java", "Tests.java", "/test/", "-e2e/", "/testing/")


def is_test(node: dict) -> bool:
    return any(h in (node.get("source_file") or "") for h in TEST_HINTS)


def analyze(graph: Graph, start: list[str], max_depth: int = 14) -> dict:
    N = graph.by_id
    incoming, exposes, renders_in, covers = defaultdict(list), defaultdict(list), defaultdict(list), defaultdict(set)
    for e in graph.data["links"]:
        r = e["relation"]
        if r in DEPENDS: incoming[e["target"]].append(e)
        elif r == "exposes_api": exposes[e["source"]].append(e["target"])
        elif r == "renders": renders_in[e["target"]].append(e["source"])
        elif r == "covers": covers[e["target"]].add(e["source"])

    seen, order = set(start), []
    q = deque((s, 0, None, None) for s in start)
    while q:
        cur, d, parent, rel = q.popleft()
        order.append({"id": cur, "depth": d, "parent": parent, "via": rel})
        if d >= max_depth: continue
        nxt = [(t, "exposes_api", "EXTRACTED") for t in exposes[cur]]
        nxt += [(e["source"], e["relation"], e["confidence"]) for e in incoming[cur]]
        for t, r, conf in nxt:
            if t in seen or is_test(N[t]): continue
            seen.add(t); q.append((t, d + 1, cur, r if conf in ("EXTRACTED", None) else f"{r} ({conf})"))

    impacted = [o for o in order]
    ui = [o["id"] for o in impacted if N[o["id"]].get("file_type") == "ui_binding"]
    # screens: components holding the reached bindings, walked up 'renders' to routes
    comp_ids = set()
    for u in ui:
        md = N[u].get("metadata", {})
        cid = graph.find(N[u].get("repo"), md.get("component_file"), md.get("component"))
        if cid: comp_ids.add(cid)

    def paths(cid, trail):
        parents = [p for p in renders_in.get(cid, []) if p not in trail]
        if not parents or len(trail) > 8:
            yield trail + [cid]; return
        for p in parents:
            yield from paths(p, trail + [cid])

    screens, routes = [], set()
    for cid in comp_ids:
        for pth in paths(cid, []):
            screens.append([N[i]["label"] for i in pth])
            if N[pth[-1]].get("file_type") == "route": routes.add(pth[-1])

    functions = [o["id"] for o in impacted if N[o["id"]]["label"].endswith("()") or (N[o["id"]].get("metadata") or {}).get("kind") == "property"]
    measured = {f: sorted(covers.get(f, ())) for f in functions}
    tests = sorted({t for ts in measured.values() for t in ts})
    return {
        "start": start, "impacted": impacted, "ui": ui, "screens": screens, "routes": sorted(routes),
        "functions": functions, "coverage": measured, "tests": tests,
        "gaps": [f for f, ts in measured.items() if not ts and N[f].get("_measured_repo", True)],
    }
