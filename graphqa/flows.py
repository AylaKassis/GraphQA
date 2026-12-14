"""User journeys (flows) built from the code.

A journey ends in a GOAL: a user action that changes data (it reaches a POST / PUT / PATCH / DELETE).
For each goal GraphQA finds the shortest way a user gets there - from the app's menu, screen by screen,
following the links and buttons that navigate - and records what happens at the goal:

    Add pet for owner
      1. /owners            "Search"        (menu)
      2. /owners/:id        "… …"           (owner link in the list)
      3. /owners/:id        "Add New Pet"   -> /owners/:id/pets/add
      4. /owners/:id/pets/add   fill Name, Birth Date, Type, submit
         system: POST /petclinic/api/owners/{ownerId}/pets   then shows /owners/:id

Journeys are what user stories describe ("I want to register a new pet"), so they are what stories are
matched against; they are also the frames of a storyboard.
"""
from __future__ import annotations

import hashlib
import re
from collections import defaultdict, deque

from .core.graph import Graph

WRITE = ("POST", "PUT", "PATCH", "DELETE")
FORWARD = ("binds", "calls", "indirect_call", "calls_api")
FIELD = re.compile(r'\[(formField|formControlName|formControl|ngModel)\]|\(ngModelChange\)')
VERB = {"POST": "Add", "PUT": "Edit", "PATCH": "Update", "DELETE": "Delete"}


def _pattern(url: str) -> str:
    """'/owners/{id}/pets/add' and '/owners/:id/pets/add' -> '/owners/*/pets/add'"""
    url = re.sub(r'\{[^}]*\}|:[\w]+', '*', url.split("?")[0])
    return "/" + "/".join(s for s in url.strip("/").split("/") if s)


def _singular(word: str) -> str:
    word = word.replace("-", " ")
    return word[:-3] + "y" if word.endswith("ies") else word[:-1] if word.endswith("s") and not word.endswith("ss") else word


def common_base(endpoints: list[str]) -> int:
    """Number of leading path segments shared by every endpoint (context path, /api, /v1...): not business words."""
    paths = [[s for s in e.split(" ", 1)[1].strip("/").split("/") if s] for e in endpoints]
    paths = [p for p in paths if len(p) >= 2]          # a root endpoint ('/') says nothing about the shared prefix
    if not paths: return 0
    n = 0
    while all(len(p) > n + 1 and p[n] == paths[0][n] and not p[n].startswith("{") for p in paths): n += 1
    return n


def goal_name(endpoint: str, base: int = 0) -> tuple[str, list[str]]:
    """'POST /petclinic/api/owners/{ownerId}/pets' -> ('Add pet for owner', ['pet', 'owner'])"""
    method, path = endpoint.split(" ", 1)
    segs = [s for s in path.strip("/").split("/") if s][base:]
    nouns = [_singular(s) for s in segs if not s.startswith("{") and s not in ("api",) and not re.match(r'v\d+$', s)]
    nouns = [n for n in nouns if n] or ["record"]
    entity = nouns[-1]
    parent = nouns[-2] if len(nouns) > 1 else None
    if parent and parent == entity: parent = None
    name = f"{VERB.get(method, method.title())} {entity}" + (f" for {parent}" if parent and method == "POST" else "")
    return name, [n for n in (entity, parent) if n]


def build(graph: Graph, frontend: str) -> list[dict]:
    N = graph.by_id
    out, renders = defaultdict(list), defaultdict(list)
    covers = defaultdict(set)
    for e in graph.data["links"]:
        if e["relation"] in FORWARD: out[e["source"]].append(e["target"])
        elif e["relation"] == "renders": renders[e["source"]].append(e["target"])
        elif e["relation"] == "covers": covers[e["target"]].add(e["source"])

    base = common_base([n["label"] for n in graph.data["nodes"] if n.get("file_type") == "endpoint"])
    routes = {n["id"]: n["metadata"].get("url") or n["label"] for n in graph.data["nodes"]
              if n.get("file_type") == "route" and n.get("repo") == frontend and "*" not in (n["metadata"].get("url") or "")}
    by_pattern = {_pattern(u): u for u in routes.values()}

    # components visible on each screen
    screen_comps = {}
    for rid, url in routes.items():
        seen, q = [], deque(renders[rid])
        while q:
            c = q.popleft()
            if c in seen: continue
            seen.append(c); q.extend(renders[c])
        screen_comps[url] = seen
    under_a_route = {c for cs in screen_comps.values() for c in cs}

    ui_by_comp = defaultdict(list)
    for n in graph.data["nodes"]:
        if n.get("file_type") == "ui_binding" and n.get("repo") == frontend:
            md = n["metadata"]
            cid = graph.find(frontend, md.get("component_file"), md.get("component"))
            if cid: ui_by_comp[cid].append(n)
    # the app shell (menu, header) is on every screen
    global_ui = [u for c, us in ui_by_comp.items() if c not in under_a_route for u in us]

    def reach(start):
        eps, path, seen, q = [], [], {start}, deque([start])
        while q:
            cur = q.popleft()
            for t in out[cur]:
                if t in seen: continue
                seen.add(t)
                if N[t].get("file_type") == "endpoint": eps.append(N[t]["label"])
                elif N[t].get("repo") == frontend: path.append(t); q.append(t)
        return list(dict.fromkeys(eps)), path

    def text(u):
        md = u["metadata"]
        if md.get("text") and md["text"].strip("… "): return md["text"]
        if md.get("navigates_to"):                       # e.g. a link showing the owner's name
            target = by_pattern.get(_pattern(md["navigates_to"])) or md["navigates_to"]
            return f"the item's link (to {target})"
        return re.sub(r'\(.*', '', md.get("expr", "")).split(".")[-1] or u["label"]

    # navigation graph between screens
    nav = defaultdict(list)                      # screen -> [(ui, target screen)]
    actions = {}                                  # screen -> ui nodes usable there
    for url, comps in screen_comps.items():
        acts = [u for c in comps for u in ui_by_comp[c]] + global_ui
        actions[url] = acts
        for u in acts:
            t = u["metadata"].get("navigates_to")
            target = by_pattern.get(_pattern(t)) if t else None
            if target and target != url: nav[url].append((u, target))
    entries = [by_pattern.get(_pattern(u["metadata"]["navigates_to"])) for u in global_ui if u["metadata"].get("navigates_to")]
    entries = [e for e in dict.fromkeys(entries) if e] or [u for u in routes.values() if ":" not in u][:1]

    def path_to(goal_screen):
        """Shortest list of (screen, ui) navigation steps from the menu to goal_screen."""
        best = None
        for start in entries:
            prev, q = {start: None}, deque([start])
            while q:
                cur = q.popleft()
                if cur == goal_screen: break
                for u, t in nav[cur]:
                    if t not in prev and u not in global_ui:
                        prev[t] = (cur, u); q.append(t)
            if goal_screen not in prev: continue
            steps, cur = [], goal_screen
            while prev[cur]:
                s, u = prev[cur]; steps.append((s, u)); cur = s
            menu = next((u for u in global_ui if by_pattern.get(_pattern(u["metadata"].get("navigates_to") or "")) == start), None)
            cand = ([(None, menu, start)] if menu else []) + [(s, u, None) for s, u in reversed(steps)]
            if best is None or len(cand) < len(best): best = cand
        return best or []

    flows, seen_goal = [], set()
    for url, acts in actions.items():
        fields = [u for u in acts if FIELD.search(u["label"]) and u not in global_ui]
        for u in acts:
            if u in global_ui or (url, u["id"]) in seen_goal: continue
            eps, code = reach(u["id"])
            for f in fields if "form" in u["label"] else []:
                e2, c2 = reach(f["id"]); eps += e2; code += c2
            writes = [e for e in dict.fromkeys(eps) if e.split(" ")[0] in WRITE]
            if not writes: continue
            seen_goal.add((url, u["id"]))
            name, entities = goal_name(writes[0], base)
            is_form = bool(re.search(r'formRoot|formGroup|ngSubmit|submit', u["label"]))
            steps = []
            for s, ui, start in path_to(url):
                if ui is None: continue
                target = by_pattern.get(_pattern(ui["metadata"].get("navigates_to") or "")) or start
                steps.append({"screen": s or "(menu)", "do": f"click '{text(ui)}'", "ui": ui["id"], "then": target})
            after = u["metadata"].get("navigates_to")
            field_names = list(dict.fromkeys(text(f) for f in fields)) if is_form else []
            goal = {"screen": url, "ui": u["id"],
                    "do": (f"fill {', '.join(field_names)} and submit" if field_names else "submit the form") if is_form
                          else f"click '{text(u)}'",
                    "fields": field_names, "requests": writes,
                    "then": by_pattern.get(_pattern(after)) if after else None}
            fn_ids = sorted(set(code))
            flows.append({
                "id": "FL-" + hashlib.sha1(f"{u['id']}".encode()).hexdigest()[:6].upper(),
                "name": name, "entities": entities, "steps": steps, "goal": goal,
                "code": fn_ids,
                "code_view": [f"{(N[c].get('source_file') or '').split('/')[-1]} {N[c]['label']}" for c in fn_ids],
                "tests": sorted({N[t]["label"] for f in fn_ids for t in covers.get(f, ())}),
                "component": u["metadata"].get("component"),
                "reachable": bool(steps) or url in entries,
            })
    # the same goal reachable from several screens (shared component): keep the shortest journey
    def rank(f):     # reachable from the menu first, then the shortest
        return (0 if f["reachable"] else 1, len(f["steps"]))
    best = {}
    for f in flows:
        key = (f["name"], f["component"], tuple(f["goal"]["requests"]))
        if key not in best or rank(f) < rank(best[key]): best[key] = f
    return sorted(best.values(), key=lambda f: (f["entities"][0], f["name"]))
