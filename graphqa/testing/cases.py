"""Generate test cases from the knowledge graph - deterministically, with evidence.

For every screen (route) we collect the user actions in its component and in the child
components it renders: forms (fields + submit) and clickable elements. For each action we
follow the graph FORWARD (binds -> calls -> calls_api) to the API requests it triggers.
That gives a test case a tester can run, and a reason for each step:

    Screen /pets/:id/edit - "Edit pet" form
      1. Open /pets/:id/edit (an existing pet)
      2. Fill: Name, Birth Date, Type
      3. Submit
      Expected: PUT /petclinic/api/pets/{petId} is sent and succeeds
      Automated coverage: pet-edit.component.spec.ts (measured)

A negative case is added for every form (required field left empty). Cases get a stable id,
so a tester's review, edits and results survive re-analysis.
"""
from __future__ import annotations

import hashlib
import re
from collections import defaultdict, deque

from ..core.graph import Graph

FORWARD = ("binds", "calls", "indirect_call", "calls_api")
FORM_FIELD = re.compile(r'^(formField|formControlName|formControl|ngModel|\(ngModel\))$')


def _id(*parts) -> str:
    return "TC-" + hashlib.sha1("|".join(parts).encode()).hexdigest()[:8].upper()


def _human(name: str) -> str:
    """'PetEditComponent' -> 'Pet edit';  'deleteOwner' -> 'Delete owner'"""
    name = re.sub(r'Component$', '', name)
    words = re.sub(r'(?<!^)(?=[A-Z])', ' ', name).lower().split()
    return " ".join(words).capitalize() if words else name


def generate(graph: Graph, frontend: str) -> list[dict]:
    N, links = graph.by_id, graph.data["links"]
    out, renders, ui_of = defaultdict(list), defaultdict(list), defaultdict(list)
    covers = defaultdict(set)
    for e in links:
        r = e["relation"]
        if r in FORWARD: out[e["source"]].append(e["target"])
        elif r == "renders": renders[e["source"]].append(e["target"])
        elif r == "covers": covers[e["target"]].add(e["source"])
    for n in graph.data["nodes"]:
        if n.get("file_type") == "ui_binding":
            md = n.get("metadata", {})
            cid = graph.find(n.get("repo"), md.get("component_file"), md.get("component"))
            if cid: ui_of[cid].append(n)

    def requests_from(start: str):
        """API endpoints reachable forward from a UI binding, plus the code path walked."""
        seen, q, eps, path = {start}, deque([start]), [], []
        while q:
            cur = q.popleft()
            for t in out[cur]:
                if t in seen: continue
                seen.add(t)
                if N[t].get("file_type") == "endpoint": eps.append(N[t]["label"]); continue
                if N[t].get("repo") == frontend: path.append(t); q.append(t)
        return eps, path

    def tests_for(fn_ids):
        return sorted({N[t]["label"] for f in fn_ids for t in covers.get(f, ())})

    cases = []
    routes = [n for n in graph.data["nodes"] if n.get("file_type") == "route" and n.get("repo") == frontend]
    for r in routes:
        url = r["metadata"].get("url") or r["label"]
        if "*" in url: continue
        # components visible on this screen: the routed one and what it renders (children, grandchildren...)
        comps, q = [], deque(renders[r["id"]])
        while q:
            c = q.popleft()
            if c in comps: continue
            comps.append(c); q.extend(renders[c])
        for cid in comps:
            comp = N[cid]["label"]
            bindings = ui_of.get(cid, [])
            fields = [b for b in bindings if FORM_FIELD.match(b["label"].split("[")[-1].split("(")[-1].rstrip(")]>"))]
            forms = [b for b in bindings if re.search(r'\[(formRoot|formGroup)\]|\((ngSubmit|submit)\)', b["label"])]
            clicks = [b for b in bindings if "(click)" in b["label"] and b not in forms]
            field_names = [b["metadata"].get("text") or b["metadata"].get("expr", "").split(".")[-1] for b in fields]

            if forms:
                f = forms[0]
                eps, path = requests_from(f["id"])
                for b in fields:
                    e2, p2 = requests_from(b["id"]); eps += e2; path += p2
                eps = list(dict.fromkeys(eps))
                writes = [e for e in eps if not e.startswith("GET")]
                if not writes:                     # a search / filter form: it reads, it does not save
                    steps = [f"Open {url}", f"Enter a value in: {', '.join(dict.fromkeys(field_names)) or 'the search field'}", "Submit the search"]
                    expected = [f"Request {e} is sent" for e in eps] + ["Only matching records are listed",
                                                                         "A search with no match shows an empty result, not an error"]
                    cases.append(_case(r, url, comp, f"{_human(comp)}: search", steps, expected, "positive",
                                       [f] + fields, eps, path, tests_for(path)))
                    forms = []
            if forms:
                title = f"{_human(comp)} form: submit valid data"
                steps = [f"Open {url}" + (" (use an existing record)" if ":" in url else ""),
                         f"Fill: {', '.join(dict.fromkeys(field_names))}" if field_names else "Fill the form",
                         "Submit the form"]
                expected = [f"Request {e} is sent and succeeds" for e in writes] or ["The form is saved"]
                expected.append("The saved values are shown after the page reloads")
                cases.append(_case(r, url, comp, title, steps, expected, "positive", [f] + fields, eps, path, tests_for(path)))
                if field_names:
                    first = field_names[0]
                    cases.append(_case(r, url, comp, f"{_human(comp)} form: required field '{first}' empty",
                                       [steps[0], f"Leave '{first}' empty, fill the other fields", "Try to submit"],
                                       ["A validation message is shown", "No request is sent to the server (" + ", ".join(writes) + ")"],
                                       "negative", [f] + fields, eps, path, tests_for(path)))
            for b in clicks:
                eps, path = requests_from(b["id"])
                eps = list(dict.fromkeys(eps))
                nav = b["metadata"].get("navigates_to")
                if not eps and not path and not nav: continue
                label = b["metadata"].get("text") or _human(re.sub(r'\(.*', '', b["metadata"].get("expr", "")).split(".")[-1]) + " link"
                steps = [f"Open {url}" + (" (use an existing record)" if ":" in url else ""), f"Click '{label}'"]
                expected = [f"Request {e} is sent and succeeds" for e in eps]
                if nav: expected.append(f"Navigates to {re.sub(r'{{.*?}}', '{id}', nav)}")
                expected = expected or ["The expected screen or result is shown"]
                if any(e.startswith("DELETE") for e in eps):
                    expected.append("The deleted item no longer appears in the list")
                cases.append(_case(r, url, comp, f"{_human(comp)}: '{label}'", steps, expected, "positive",
                                   [b], eps, path, tests_for(path)))
    # the same component can sit under several routes: keep one case per (component, title)
    uniq = {}
    for c in cases:
        key = (c["component"], c["title"])
        if key in uniq: uniq[key]["screens"] = sorted(set(uniq[key]["screens"] + c["screens"]))
        else: uniq[key] = c
    return sorted(uniq.values(), key=lambda c: (c["screens"][0], c["title"]))


def _case(route, url, comp, title, steps, expected, kind, ui, eps, path, tests):
    return {
        "id": _id(comp, title), "title": title, "kind": kind, "screens": [url], "component": comp,
        "steps": steps, "expected": expected, "endpoints": sorted(set(eps)),
        "evidence": {"ui": [f"{u['source_file']}:{u['source_location']} {u['label']}" for u in ui],
                     "code": sorted({p for p in path})[:30]},
        "automated_tests": tests, "source": "generated",
    }
