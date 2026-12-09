"""The knowledge graph: Graphify's code graph plus everything GraphQA adds on top.

Node/edge format follows Graphify's graph.json (`nodes`, `links`). Every node or edge
GraphQA adds carries `_origin` (which analyzer produced it) so an analyzer can be
re-run without duplicating its own output.
"""
from __future__ import annotations

import json
import re
from collections import defaultdict
from pathlib import Path


class Graph:
    def __init__(self, data: dict):
        self.data = data
        self.data.setdefault("nodes", [])
        self.data.setdefault("links", [])
        self.reindex()

    # ---------- io ----------
    @classmethod
    def load(cls, path: Path) -> "Graph":
        return cls(json.loads(Path(path).read_text()))

    def save(self, path: Path) -> None:
        Path(path).write_text(json.dumps(self.data))

    # ---------- indexing ----------
    def reindex(self) -> None:
        self.by_id = {n["id"]: n for n in self.data["nodes"]}
        self.by_file_label: dict[tuple, str] = {}
        self.class_files: dict[tuple, set] = defaultdict(set)
        for n in self.data["nodes"]:
            key = (n.get("repo"), n.get("source_file"), n["label"])
            self.by_file_label.setdefault(key, n["id"])
            if re.fullmatch(r"[A-Z]\w+", n["label"]):
                self.class_files[(n.get("repo"), n["label"])].add(n.get("source_file"))

    def find(self, repo: str, file: str, label: str) -> str | None:
        return self.by_file_label.get((repo, file, label))

    def find_function(self, repo: str, file: str, name: str) -> str | None:
        """Graphify labels methods '.name()' and free functions 'name()'."""
        return self.find(repo, file, f".{name}()") or self.find(repo, file, f"{name}()")

    def find_file(self, repo: str, file: str) -> str | None:
        return self.find(repo, file, file.split("/")[-1])

    # ---------- editing ----------
    def drop_origin(self, origin: str) -> None:
        dropped = {n["id"] for n in self.data["nodes"] if n.get("_origin") == origin}
        self.data["nodes"] = [n for n in self.data["nodes"] if n["id"] not in dropped]
        self.data["links"] = [e for e in self.data["links"]
                              if e.get("_origin") != origin and e["source"] not in dropped and e["target"] not in dropped]
        self.reindex()

    def add_node(self, node: dict, origin: str) -> str:
        node["_origin"] = origin
        if node["id"] not in self.by_id:
            self.data["nodes"].append(node)
            self.by_id[node["id"]] = node
            self.by_file_label.setdefault((node.get("repo"), node.get("source_file"), node["label"]), node["id"])
        return node["id"]

    def add_edge(self, source: str, target: str, relation: str, origin: str, *, confidence="EXTRACTED",
                 file: str | None = None, line: int | None = None, **extra) -> dict:
        e = {"source": source, "target": target, "relation": relation, "confidence": confidence,
             "source_file": file, "source_location": f"L{line}" if line else None, "weight": 1.0,
             "_origin": origin, **extra}
        self.data["links"].append(e)
        return e

    def has_edge(self, source: str, target: str, relations: tuple) -> bool:
        if not hasattr(self, "_edge_set"):
            self._edge_set = {(e["source"], e["target"], e["relation"]) for e in self.data["links"]}
        return any((source, target, r) in self._edge_set for r in relations)
