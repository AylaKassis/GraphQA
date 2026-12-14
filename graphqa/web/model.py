"""View model for the web app: turns the function-level knowledge graph into a readable system map.

The full graph has thousands of nodes (every function, UI binding, file...). People think in
bigger pieces, so the map shows one node per class / screen / endpoint, laid out left to right:

   Screen  ->  Component  ->  Frontend service  ->  API endpoint  ->  Controller  ->  Backend service
   (route)     (UI class)     (HTTP client code)    (the contract)    (handler)       (business/data)

Function-level detail stays one click away in the side panel.
"""
from __future__ import annotations

import json
from collections import defaultdict, deque
from pathlib import Path

from ..core import impact as impact_mod
from ..core.graph import Graph

LAYERS = ["Screens", "Components", "Frontend services", "API endpoints", "Controllers", "Backend services"]
FLOW = {"calls", "indirect_call", "calls_api", "binds", "renders", "exposes_api", "published_by", "consumes"}


class Model:
    def __init__(self, out_dir: Path):
        self.load(out_dir)

    def load(self, out_dir: Path) -> None:
        """(Re)read everything from disk - used after a tester's fix is applied."""
        self.dir = Path(out_dir)
        self.g = Graph.load(self.dir / "graph.json")
        self.summary = json.loads((self.dir / "summary.json").read_text())
        self.contract = json.loads((self.dir / "contract.json").read_text())
        self.backends = self.summary.get("backends") or [self.summary["backend"]]
        self.backend, self.frontend = self.backends[0], self.summary["frontend"]
        self._build()

    # ------------------------------------------------------------------ ownership
    def _build(self):
        N, links = self.g.by_id, self.g.data["links"]
        self.parent = {}
        for e in links:
            if e["relation"] == "method":
                self.parent.setdefault(e["target"], e["source"])
        self.members = defaultdict(list)
        for child, cls in self.parent.items():
            self.members[cls].append(child)

        def owner(nid):
            n = N.get(nid)
            if not n or impact_mod.is_test(n): return None
            ft = n.get("file_type")
            if ft in ("route", "endpoint", "topic"): return nid
            if ft == "ui_binding":
                md = n.get("metadata", {})
                return self.g.find(n.get("repo"), md.get("component_file"), md.get("component"))
            if nid in self.parent: return self.parent[nid]
            if n["label"][:1].isupper() and n.get("repo") in (*self.backends, self.frontend): return nid
            return None
        self.owner = owner

        # aggregate function-level edges to class level, oriented left -> right
        agg = defaultdict(lambda: defaultdict(int))
        for e in links:
            r = e["relation"]
            if r not in FLOW: continue
            a, b = owner(e["source"]), owner(e["target"])
            if not a or not b or a == b: continue
            if r in ("exposes_api", "consumes"): a, b = b, a      # endpoint -> handler, topic -> consumer
            agg[(a, b)][r] += 1
        out = defaultdict(set)
        for (a, b) in agg: out[a].add(b)

        # keep what is reachable from screens and from endpoints (the paths a tester cares about)
        starts = [n["id"] for n in self.g.data["nodes"] if n.get("file_type") in ("route", "endpoint", "topic")]
        keep, q = set(starts), deque(starts)
        while q:
            cur = q.popleft()
            for nxt in out[cur]:
                if nxt not in keep: keep.add(nxt); q.append(nxt)
        self.keep = keep

        controllers = {self.owner(e["source"]) for e in links if e["relation"] == "exposes_api"}
        comps = {b for (a, b), rels in agg.items() if "renders" in rels} | \
                {self.owner(n["id"]) for n in self.g.data["nodes"] if n.get("file_type") == "ui_binding"}

        def layer(nid):
            n = N[nid]; ft = n.get("file_type")
            if ft == "route": return 0
            if ft in ("endpoint", "topic"): return 3
            if n.get("repo") == self.frontend: return 1 if nid in comps else 2
            return 4 if nid in controllers else 5
        self.layer = {nid: layer(nid) for nid in keep}
        self.edges = [{"source": a, "target": b, "relations": dict(r), "count": sum(r.values())}
                      for (a, b), r in agg.items() if a in keep and b in keep]

    # ------------------------------------------------------------------ api payloads
    def node_view(self, nid: str) -> dict:
        n = self.g.by_id[nid]
        return {"id": nid, "label": n["label"], "repo": n.get("repo"), "file": n.get("source_file"),
                "line": n.get("source_location"), "type": n.get("file_type"), "layer": self.layer.get(nid),
                "metadata": n.get("metadata", {})}

    def system_map(self) -> dict:
        nodes = [self.node_view(i) for i in self.keep]
        return {"layers": LAYERS, "nodes": nodes, "edges": self.edges,
                "summary": self.summary, "contract": self.contract.get("summary", {})}

    def details(self, nid: str) -> dict:
        N = self.g.by_id
        v = self.node_view(nid)
        v["incoming"] = [{"id": e["source"], "label": N[e["source"]]["label"], "relations": e["relations"]}
                         for e in self.edges if e["target"] == nid]
        v["outgoing"] = [{"id": e["target"], "label": N[e["target"]]["label"], "relations": e["relations"]}
                         for e in self.edges if e["source"] == nid]
        v["members"] = sorted(N[m]["label"] for m in self.members.get(nid, []))
        v["ui"] = [{"label": n["label"], "line": n.get("source_location"), "text": n["metadata"].get("text"),
                    "expr": n["metadata"].get("expr"), "file": n.get("source_file")}
                   for n in self.g.data["nodes"] if n.get("file_type") == "ui_binding"
                   and self.owner(n["id"]) == nid and n["metadata"].get("kind") == "event"]
        if v["type"] == "endpoint":
            v["callers"] = [r for r in self.contract["results"] if r.get("endpoint") == v["label"]]
        return v

    def impact(self, nid: str) -> dict:
        n = self.g.by_id[nid]
        start = self.members.get(nid) or [nid]
        start = [s for s in start if self.g.by_id[s]["label"].endswith("()") or s == nid or
                 self.g.by_id[s].get("metadata", {}).get("kind") == "property"]
        r = impact_mod.analyze(self.g, start)
        reached = {self.owner(o["id"]) for o in r["impacted"]} - {None}
        N = self.g.by_id
        return {
            "start": nid, "classes": sorted(c for c in reached if c in self.keep),
            "functions": [{"label": N[o["id"]]["label"], "file": N[o["id"]].get("source_file"),
                           "line": N[o["id"]].get("source_location"), "repo": N[o["id"]].get("repo"),
                           "depth": o["depth"], "via": o["via"]} for o in r["impacted"]
                          if N[o["id"]].get("file_type") not in ("ui_binding",)],
            "ui": [{"label": N[u]["label"], "text": N[u]["metadata"].get("text"), "file": N[u].get("source_file"),
                    "line": N[u].get("source_location"), "component": N[u]["metadata"].get("component")} for u in r["ui"]],
            "screens": [N[x]["label"] for x in r["routes"]],
            "tests": [N[t]["label"] for t in r["tests"]],
            "coverage_measured": any(e["relation"] == "covers" for e in self.g.data["links"]),
        }

    def search(self, q: str) -> list[dict]:
        q = q.lower()
        return [self.node_view(i) for i in self.keep if q in self.g.by_id[i]["label"].lower()][:20]
