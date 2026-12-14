"""Frontend adapter: Angular.

Four analyzers, each filling a gap that a generic code graph leaves:
  http_calls()  - every HttpClient / fetch call and the URL it builds
  di_calls()    - calls through dependency injection:  inject(Service) / constructor params
  templates()   - template bindings: (click)="save()", child outputs, which component renders which
  routes()      - screen URLs, composed across nested and lazy-loaded route tables
"""
from __future__ import annotations

import json
import os
import re
from collections import Counter, defaultdict
from pathlib import Path

from ..core.graph import Graph
from ..core.tsexpr import Evaluator, Project, split_top, to_path

SKIP = re.compile(r'(node_modules|\.stories\.ts$|(^|/)dist/|/\.angular/|^docs/|^coverage/)')   # docs/: generated documentation
TEST = re.compile(r'(\.spec\.ts$|\.test\.ts$|-e2e/|/e2e/|/testing/)')
SIG = re.compile(r'^\s*(?:export\s+)?(?:public\s+|private\s+|protected\s+|static\s+|readonly\s+|override\s+)*'
                 r'(?:async\s+)?(?:function\s+)?(?:get\s+|set\s+)?(\w+)\s*(?:<[^>]*>)?\s*\([^;{]*?\)\s*(?::\s*[^{=;]+)?\s*\{', re.M)
KW = {"if", "for", "while", "switch", "catch", "return", "function"}


def load_sources(repo: Path, include_tests=False) -> dict:
    out = {}
    for f in repo.rglob("*.ts"):
        rel = f.relative_to(repo)
        if SKIP.search(str(rel)) or (not include_tests and TEST.search(str(rel))):
            continue
        out[rel] = f.read_text(encoding="utf-8", errors="ignore")
    return out


def enclosing(src: str, pos: int):
    cls = None
    for m in re.finditer(r'class\s+(\w+)', src[:pos]):
        cls = m.group(1)
    fn = None
    for m in SIG.finditer(src[:pos]):
        if m.group(1) not in KW:
            fn = m.group(1)
    return cls, fn


MEMBER = re.compile(r'(?:(?:public|private|protected|static|readonly|override|async|declare)\s+)*(?:get\s+|set\s+)?'
                    r'#?(\w+)\s*[!?]?\s*(?:<[^>]*>)?\s*(\(|:|=)')


def class_members(src: str) -> list[tuple]:
    """(start, end, class, name, kind) for every top-level member of every class body."""
    out = []
    for cm in re.finditer(r'class\s+(\w+)[^{]*\{', src):
        cls, i, depth, start = cm.group(1), cm.end(), 1, cm.end()
        members, q = [], None
        while i < len(src) and depth > 0:
            c = src[i]
            if q:
                if c == "\\": i += 1
                elif c == q: q = None
            elif c in "'\"`": q = c
            elif src.startswith("//", i):
                i = src.find("\n", i); c = "\n"          # the line after a comment may start a member
                if i < 0: break
            elif src.startswith("/*", i):
                i = src.find("*/", i) + 1; c = "\n"
            elif c in "{(": depth += 1
            elif c in "})":
                depth -= 1
            elif depth == 1 and c in ";\n":
                pass
            if depth == 1 and (c in ";}\n" or i == start):
                j = i + 1 if i != start else i
                while j < len(src) and src[j] in " \t\r\n": j += 1
                mm = MEMBER.match(src, j)
                if mm and mm.group(1) not in ("constructor",) and (not members or members[-1][0] != j):
                    kind = "method" if mm.group(2) == "(" else "property"
                    members.append((j, mm.group(1), kind))
                elif mm and mm.group(1) == "constructor":
                    members.append((j, "constructor", "method"))
            if i < 0: break
            i += 1
        end = i
        for k, (pos, name, kind) in enumerate(members):
            nxt = members[k + 1][0] if k + 1 < len(members) else end
            out.append((pos, nxt, cls, name, kind))
    return out


def member_at(src: str, pos: int, _cache={}):
    key = id(src)
    if key not in _cache: _cache.clear(); _cache[key] = class_members(src)
    hit = [m for m in _cache[key] if m[0] <= pos < m[1]]
    return hit[-1] if hit else None


def members(repo: Path, graph: Graph, repo_name: str, origin="angular:members") -> int:
    """Create graph nodes for class properties that hold behaviour (arrow functions, form/resource
    definitions). Modern Angular (signals, signal forms, rxResource) puts logic there, not in methods."""
    added = 0
    for f, src in load_sources(repo, include_tests=False).items():
        for start, end, cls, name, kind in class_members(src):
            if kind != "property" or "=>" not in src[start:end]: continue
            rel = str(f)
            if graph.find(repo_name, rel, f".{name}()") or graph.find(repo_name, rel, f".{name}"): continue
            cid = graph.find(repo_name, rel, cls)
            nid = graph.add_node({"id": f"{repo_name}::member::{rel}::{cls}.{name}", "label": f".{name}",
                                  "file_type": "code", "repo": repo_name, "source_file": rel,
                                  "source_location": f"L{src.count(chr(10), 0, start) + 1}",
                                  "metadata": {"kind": "property", "class": cls}}, origin)
            if cid: graph.add_edge(cid, nid, "method", origin, file=rel, line=src.count("\n", 0, start) + 1)
            added += 1
    graph.reindex()
    return added


def owner_node(graph: Graph, repo_name: str, file: str, src: str, pos: int):
    """Graph node of the method or behaviour-property that contains `pos` (falls back to the file)."""
    m = member_at(src, pos)
    if m:
        _, _, cls, name, kind = m
        n = graph.find(repo_name, file, f".{name}()") or graph.find(repo_name, file, f".{name}")
        if n: return n
    _, fn = enclosing(src, pos)
    return (graph.find_function(repo_name, file, fn) if fn else None) or graph.find_file(repo_name, file)


def _args(src: str, open_pos: int) -> list[str]:
    d, i = 0, open_pos
    while i < len(src):
        d += {"(": 1, ")": -1}.get(src[i], 0)
        if d == 0: break
        i += 1
    return split_top(src[open_pos + 1:i], sep=",")


# --------------------------------------------------------------------------- http calls
HTTP = re.compile(r'\bhttp\w*\s*\.\s*(get|post|put|patch|delete|request)\s*(?:<[^>()]*(?:<[^>()]*>)?[^>()]*>)?\s*\(', re.I)
FETCH = re.compile(r'(?<![\w.])(?<!async )fetch\s*\(')
FETCH_SHADOWED = re.compile(r'[(,]\s*fetch\s*[:?,)]|(?:const|let)\s+fetch\b')


def http_calls(repo: Path, known_calls: dict | None = None) -> list[dict]:
    texts = load_sources(repo)
    project = Project.scan(repo, texts, known_calls)
    calls = []
    for f, src in texts.items():
        for kind, rx in (("httpclient", HTTP), ("fetch", FETCH)):
            if kind == "fetch" and FETCH_SHADOWED.search(src):
                continue
            for m in rx.finditer(src):
                ls = src.rfind("\n", 0, m.start()) + 1
                if src[ls:m.start()].lstrip().startswith(("*", "//")):
                    continue
                args = _args(src, m.end() - 1)
                if not args: continue
                if kind == "httpclient":
                    method, url_expr = m.group(1).upper(), args[0]
                    if method == "REQUEST":
                        method, url_expr = args[0].strip("'\"").upper(), (args[1] if len(args) > 1 else "")
                else:
                    url_expr = args[0]
                    mm = re.search(r"method\s*:\s*['\"](\w+)['\"]", args[1]) if len(args) > 1 else None
                    method = mm.group(1).upper() if mm else "GET"
                ev = Evaluator(project, f, src, m.start())
                raw = ev(url_expr)
                path = to_path(raw)
                if path.startswith("{}"):
                    ev.unknown.append("base: " + " ".join(url_expr.split())[:60])
                cls, fn = enclosing(src, m.start())
                mem = member_at(src, m.start())
                if mem: cls, fn = mem[2], mem[3]
                external = bool(re.match(r'(https?:)?//', raw)) and not any(
                    raw.startswith(v) for v in project.env.values() if v.startswith("http"))
                calls.append({
                    "method": method, "url_expr": " ".join(url_expr.split())[:200], "url": raw, "path": path,
                    "kind": "external" if external else ("unresolved" if ev.unknown else "api"),
                    "unresolved": ev.unknown, "class": cls, "function": fn,
                    "file": str(f), "line": src.count("\n", 0, m.start()) + 1, "via": kind,
                })
    return calls


# --------------------------------------------------------------------------- dependency injection
def di_calls(repo: Path, graph: Graph, repo_name: str, origin="angular:di") -> Counter:
    stats = Counter()
    for f, src in load_sources(repo, include_tests=True).items():
        rel = str(f)
        fields = {}
        for m in re.finditer(r'(?:(?:private|protected|public|readonly|static)\s+)*(?:this\.)?(\w+)\s*(?::\s*[\w<>\[\]]+)?\s*=\s*inject\(\s*(\w+)', src):
            fields[m.group(1)] = m.group(2)
        for cm in re.finditer(r'constructor\s*\(([^)]*)\)', src):
            for pm in re.finditer(r'(?:@\w+\([^)]*\)\s*)*(?:private|protected|public)\s+(?:readonly\s+)?(\w+)\s*:\s*(\w+)', cm.group(1)):
                fields[pm.group(1)] = pm.group(2)
        direct = [(m.start(), m.group(1), m.group(2)) for m in
                  re.finditer(r'(?:injector\.get|TestBed\.inject)\(\s*(\w+)\s*\)\s*\.\s*(\w+)', src)]
        if not fields and not direct:
            continue
        calls = [(m.start(), fields[m.group(1)], m.group(2)) for m in
                 re.finditer(r'\bthis\.(\w+)\s*(?:\?|!)?\.\s*(\w+)\s*(?:<[^>()]*>)?\s*\(', src) if m.group(1) in fields]
        calls += [(m.start(), fields[m.group(1)], m.group(2)) for m in re.finditer(r'(?<![\w.])(\w+)\s*\.\s*(\w+)\s*\(', src)
                  if m.group(1) in fields and src[max(0, m.start() - 5):m.start()].strip() != "this."]
        calls += direct
        for pos, typ, meth in calls:
            stats["calls through DI"] += 1
            if re.fullmatch(r'[A-Z][A-Z0-9_]+', typ):
                stats["blind spot: InjectionToken"] += 1; continue
            files = graph.class_files.get((repo_name, typ))
            if not files:
                stats["framework / library service"] += 1; continue
            if len(files) > 1:
                stats["blind spot: ambiguous class name"] += 1; continue
            target = graph.find_function(repo_name, next(iter(files)), meth)
            if not target:
                stats["property / inherited member"] += 1; continue
            source = owner_node(graph, repo_name, rel, src, pos)
            if not source:
                stats["caller not in graph"] += 1; continue
            if graph.has_edge(source, target, ("calls", "indirect_call")):
                stats["already known to Graphify"] += 1; continue
            graph.add_edge(source, target, "calls", origin, file=rel, line=src.count("\n", 0, pos) + 1, via=f"{typ}.{meth}")
            graph._edge_set.add((source, target, "calls"))
            stats["NEW edges added"] += 1
    return stats


# --------------------------------------------------------------------------- templates
CALL = re.compile(r'(?<![\w.$])((?:\w+\.)*)(\w+)\s*\(')
ATTR = re.compile(r'(\(([\w.-]+)\)|\[\(?([\w.-]+)\)?\])\s*=\s*"([^"]*)"')
TAG = re.compile(r'<([a-z][\w-]*)\b')
IGNORE = {"translate", "async", "json", "date", "number", "$any", "if", "for", "switch", "case", "track", "let"}


def components(repo: Path) -> list[dict]:
    comps = []
    for f, src in load_sources(repo).items():
        for m in re.finditer(r'@Component\(\s*\{(.*?)\}\s*\)\s*(?:export\s+)?class\s+(\w+)', src, re.S):
            meta, cls = m.group(1), m.group(2)
            sel = re.search(r"selector:\s*['\"]([^'\"]+)['\"]", meta)
            tpl = re.search(r"templateUrl:\s*['\"]([^'\"]+)['\"]", meta)
            inline = re.search(r"template:\s*`(.*?)`", meta, re.S)
            fields = {}
            for fm in re.finditer(r'(?:(?:private|protected|public|readonly)\s+)*(\w+)\s*(?::\s*[\w<>\[\]]+)?\s*=\s*(?:inject\(\s*(\w+)|new\s+(\w+))', src):
                fields[fm.group(1)] = fm.group(2) or fm.group(3)
            for cm in re.finditer(r'constructor\s*\(([^)]*)\)', src):
                for pm in re.finditer(r'(?:private|protected|public)\s+(?:readonly\s+)?(\w+)\s*:\s*(\w+)', cm.group(1)):
                    fields[pm.group(1)] = pm.group(2)
            outputs = set(re.findall(r'(\w+)\s*=\s*output\s*<', src)) | set(re.findall(r'@Output\(\)\s*(\w+)', src))
            template = os.path.normpath(str(f.parent / tpl.group(1))) if tpl else str(f)
            html = None
            if tpl and (repo / template).exists():
                html = (repo / template).read_text(encoding="utf-8", errors="ignore")
            elif inline:
                html = inline.group(1)
            comps.append({"cls": cls, "file": str(f), "selector": sel.group(1) if sel else None,
                          "template": template, "html": html, "fields": fields, "outputs": outputs, "src": src})
    return comps


def templates(repo: Path, graph: Graph, repo_name: str, origin="angular:templates") -> Counter:
    stats, comps = Counter(), components(repo)
    by_selector = {c["selector"]: c for c in comps if c["selector"]}
    binding_nodes, pending = {}, []

    def method_in(file, name):
        return graph.find_function(repo_name, file, name)

    for c in comps:
        html = c["html"]
        if html is None:
            stats["template missing"] += 1; continue
        comp_node = graph.find(repo_name, c["file"], c["cls"])
        for tm in TAG.finditer(html):
            child = by_selector.get(tm.group(1))
            child_node = child and graph.find(repo_name, child["file"], child["cls"])
            if comp_node and child_node:
                graph.add_edge(comp_node, child_node, "renders", origin, file=c["template"], line=html.count("\n", 0, tm.start()) + 1)
        for am in ATTR.finditer(html):
            kind = "event" if am.group(2) else "property"
            name, expr = am.group(2) or am.group(3), am.group(4)
            if kind == "property" and re.match(r'(class|style|attr|ngClass|ngStyle)\b', name):
                continue                                   # styling only: not a user action or data flow
            line = html.count("\n", 0, am.start()) + 1
            tags = list(TAG.finditer(html[:am.start()]))
            tag = tags[-1].group(1) if tags else "?"
            targets, emits = [], []
            for cm in CALL.finditer(expr):
                chain, meth = cm.group(1).rstrip("."), cm.group(2)
                if meth in IGNORE or meth.startswith("$"): continue
                stats["calls in templates"] += 1
                if chain in c["outputs"] and meth == "emit":
                    emits.append(chain); continue
                if not chain:
                    t = method_in(c["file"], meth)
                elif "." not in chain and chain in c["fields"]:
                    files = graph.class_files.get((repo_name, c["fields"][chain]), set())
                    t = method_in(next(iter(files)), meth) if len(files) == 1 else None
                    if t is None and not files:
                        stats["framework / library call"] += 1; continue
                else:
                    stats["blind spot: deep chain"] += 1; continue
                if t: targets.append(t)
                else: stats["getter / signal / inherited"] += 1
            for im in re.finditer(r'(?<![\w.$])([a-zA-Z_]\w*)(?!\s*\()', expr):
                t = graph.find(repo_name, c["file"], f".{im.group(1)}")
                if t and t not in targets: targets.append(t); stats["property references"] += 1
            if not targets and not emits:
                continue
            col = am.start() - html.rfind("\n", 0, am.start())       # two bindings can share a line and an event
            nid = f"ui::{repo_name}::{c['template']}:{line}:{col}:{name}"
            text = _element_text(html, am.start())
            tag_src = html[html.rfind("<", 0, am.start()):html.find(">", am.start()) + 1]
            rl = re.search(r'\[?routerLink\]?="([^"]+)"', tag_src)
            nav = rl.group(1) if rl else None
            if not nav:
                for cm in CALL.finditer(expr):
                    body = _method_body(c["src"], cm.group(2)) if not cm.group(1) else ""
                    nav = _nav_in(c["src"], body or "")
                    if nav: break
            if not nav:                                   # e.g. [formRoot]="petForm": navigation after a successful submit
                for m_start, m_end, _cls, m_name, m_kind in class_members(c["src"]):
                    if m_kind == "property" and re.search(r'(?<![\w.$])' + m_name + r'(?![\w(])', expr):
                        nav = _nav_in(c["src"], c["src"][m_start:m_end])
                        if nav: break
            graph.add_node({"id": nid, "label": f"<{tag} ({name})>" if kind == "event" else f"<{tag} [{name}]>",
                            "file_type": "ui_binding", "repo": repo_name, "source_file": c["template"],
                            "source_location": f"L{line}",
                            "metadata": {"component": c["cls"], "component_file": c["file"], "kind": kind,
                                         "expr": expr[:160], "text": text, "navigates_to": nav}}, origin)
            for t in targets:
                graph.add_edge(nid, t, "binds", origin, file=c["template"], line=line); stats["binds edges"] += 1
            for out in emits:
                pending.append((nid, c["cls"], out, c["template"], line))
            if kind == "event" and tag in by_selector:
                binding_nodes[(by_selector[tag]["cls"], name)] = nid
    for c in comps:
        html = c["html"]
        if html is None: continue
        for lm in re.finditer(r'<(a|button)\b[^>]*?\srouterLink="([^"]+)"[^>]*>', html):
            line = html.count("\n", 0, lm.start()) + 1
            nid = f"ui::{repo_name}::{c['template']}:{line}:routerLink"
            if nid in graph.by_id: continue
            target = re.sub(r'\{\{.*?\}\}', '{id}', lm.group(2))
            graph.add_node({"id": nid, "label": f"<{lm.group(1)} routerLink>", "file_type": "ui_binding", "repo": repo_name,
                            "source_file": c["template"], "source_location": f"L{line}",
                            "metadata": {"component": c["cls"], "component_file": c["file"], "kind": "link",
                                         "expr": lm.group(2), "text": _link_text(html, lm.end(), lm.group(1)), "navigates_to": target}}, origin)
            stats["links"] += 1
    for nid, cls, out, tf, line in pending:
        if (cls, out) in binding_nodes:
            graph.add_edge(nid, binding_nodes[(cls, out)], "emits", origin, file=tf, line=line); stats["emits edges"] += 1
    for c in comps:
        for out in c["outputs"]:
            if (c["cls"], out) not in binding_nodes: continue
            for em in re.finditer(r'this\.' + out + r'\.emit\s*\(', c["src"]):
                _, fn = enclosing(c["src"], em.start())
                s = method_in(c["file"], fn) if fn else None
                if s:
                    graph.add_edge(s, binding_nodes[(c["cls"], out)], "emits", origin, file=c["file"],
                                   line=c["src"].count("\n", 0, em.start()) + 1); stats["emits edges"] += 1
    return stats


def _nav_in(src: str, body: str, depth: int = 2):
    """Navigation done in `body`, or in a this.helper() it calls (e.g. a save that ends with this.gotoOwnerDetail())."""
    nav = _nav_target(body)
    if nav or depth == 0: return nav
    for h in dict.fromkeys(re.findall(r'this\.(\w+)\s*\(', body)):
        nav = _nav_in(src, _method_body(src, h), depth - 1)
        if nav: return nav
    return None


def _nav_target(body: str):
    """router.navigate(['/owners', id, 'pets', 'add'])  ->  '/owners/{id}/pets/add'"""
    m = re.search(r'navigate\(\s*\[([^\]]*)\]', body)
    if m:
        parts = []
        for item in split_top(m.group(1), sep=","):
            item = item.strip()
            q = re.fullmatch(r"['\"`]([^'\"`]*)['\"`]", item)
            parts.append(q.group(1).strip("/") if q else "{" + item.split(".")[-1].strip("()") + "}")
        return "/" + "/".join(p for p in parts if p)
    m = re.search(r'navigateByUrl\(\s*[\'"`]([^\'"`]+)', body)
    return m.group(1) if m else None


def _link_text(html: str, start: int, tag: str) -> str:
    end = html.find(f"</{tag}>", start)
    inner = html[start:end if end > 0 else start + 300]
    inner = re.sub(r'\{\{.*?\}\}', '…', re.sub(r'<[^>]+>', ' ', inner))
    return " ".join(inner.split())[:60]


def _method_body(src: str, name: str) -> str:
    m = re.search(r'\n\s*(?:(?:public|private|protected|async)\s+)*' + name + r'\s*\([^)]*\)\s*(?::[^{]+)?\{', src)
    if not m: return ""
    d, i = 1, m.end()
    while i < len(src) and d:
        d += {"{": 1, "}": -1}.get(src[i], 0); i += 1
    return src[m.end():i]


def _element_text(html: str, pos: int) -> str:
    """A human name for the element holding a binding, so reports read like a test step:
    its <label for=id>, aria-label / placeholder / title / name / id, or its own visible text."""
    start = html.rfind("<", 0, pos)
    end = html.find(">", pos)
    if start < 0 or end < 0: return ""
    tag = html[start:end + 1]
    elem_id = re.search(r'\bid="([^"]+)"', tag)
    if elem_id:
        lab = re.search(r'<label[^>]*for="' + re.escape(elem_id.group(1)) + r'"[^>]*>(.*?)</label>', html, re.S)
        if lab:
            t = " ".join(re.sub(r'<[^>]+>|\{\{.*?\}\}', ' ', lab.group(1)).split())
            if t: return t[:60]
    for attr in ("aria-label", "placeholder", "title", "name", "formControlName"):
        m = re.search(r'\b' + attr + r'="([^"{]+)"', tag)
        if m: return m.group(1)[:60]
    close = html.find("<", end + 1)
    txt = html[end + 1:close if close > 0 else end + 200]
    txt = re.sub(r'\{\{.*?\}\}', '…', txt)
    txt = " ".join(txt.split())
    if txt and not txt.startswith(("@", "}", "{")) and re.search(r'[A-Za-z]', txt): return txt[:60]
    return elem_id.group(1) if elem_id else ""


# --------------------------------------------------------------------------- routes
def routes(repo: Path, graph: Graph, repo_name: str, origin="angular:routes") -> list[dict]:
    texts = {repo / f: s for f, s in load_sources(repo).items()}
    consts = {}
    for s in texts.values():
        for n, v in re.findall(r"export\s+const\s+([A-Z][A-Z0-9_]*)\s*=\s*['\"]([^'\"]*)['\"]", s):
            consts.setdefault(n, v)
    class_file = {}
    for f, s in texts.items():
        for n in re.findall(r'export\s+class\s+(\w+)', s):
            class_file.setdefault(n, f)
    tsconfig = next((repo / n for n in ("tsconfig.base.json", "tsconfig.json") if (repo / n).exists()), None)
    aliases = {}
    if tsconfig:
        raw = re.sub(r'/\*.*?\*/', '', tsconfig.read_text(), flags=re.S)
        raw = re.sub(r'(^|[^:])//[^\n]*', r'\1', raw)
        try:
            aliases = json.loads(re.sub(r',\s*([}\]])', r'\1', raw)).get("compilerOptions", {}).get("paths", {})
        except json.JSONDecodeError:
            aliases = {}

    def resolve_import(spec, from_file):
        if spec.startswith("."):
            base = (from_file.parent / spec).resolve()
            for cand in (Path(str(base) + ".ts"), base / "index.ts"):
                for f in texts:
                    if f.resolve() == cand: return f
        elif spec in aliases:
            return repo / aliases[spec][0]
        return None

    def files_from(start, depth=0):
        if start is None or start not in texts or depth > 4: return []
        out = [start]
        for spec in re.findall(r"export\s+(?:\*|\{[^}]*\})\s+from\s+['\"]([^'\"]+)['\"]", texts[start]):
            out += files_from(resolve_import(spec, start), depth + 1)
        return out

    def imported_file(name, near):
        m = re.search(r"import\s*\{[^}]*\b" + name + r"\b[^}]*\}\s*from\s*['\"]([^'\"]+)['\"]", texts.get(near, ""))
        return resolve_import(m.group(1), near) if m else None

    def block(s, i, o, c):
        d = 0
        for j in range(i, len(s)):
            if s[j] == o: d += 1
            elif s[j] == c:
                d -= 1
                if d == 0: return s[i:j + 1]
        return s[i:]

    def items(arr):
        """Top-level entries of a route array: {...} objects and ...spread names."""
        out, i, depth = [], 1, 0
        while i < len(arr) - 1:
            ch = arr[i]
            if depth == 0 and ch == "{":
                b = block(arr, i, "{", "}"); out.append(("obj", b)); i += len(b); continue
            if depth == 0 and arr.startswith("...", i):
                m = re.match(r'\.\.\.(\w+)', arr[i:]); out.append(("spread", m.group(1))); i += len(m.group(0)); continue
            depth += {"[": 1, "(": 1, "]": -1, ")": -1}.get(ch, 0)
            i += 1
        return out

    def path_val(expr):
        expr = expr.strip()
        m = re.fullmatch(r"['\"]([^'\"]*)['\"]", expr)
        return m.group(1).replace("\\/", "/") if m else consts.get(expr.split(".")[-1], "{" + expr + "}")

    def routes_by_name(name, near):
        first = [near] + files_from(imported_file(name, near))
        for f in first + [x for x in texts if x not in first]:
            m = re.search(r'(?:const|let)\s+' + name + r'\s*(?::\s*Routes)?\s*=\s*\[', texts.get(f, ""))
            if m: return block(texts[f], m.end() - 1, "[", "]"), f
        return None, None

    def module_routes(cls, hint=None):
        f = next((x for x in files_from(hint) if re.search(r'class\s+' + cls + r'\b', texts[x])), None) or class_file.get(cls)
        if not f: return []
        s, out = texts[f], []
        for m in re.finditer(r'RouterModule\.forChild\(\s*', s):
            if s[m.end()] == "[": out.append((block(s, m.end(), "[", "]"), f))
            else:
                arr, rf = routes_by_name(re.match(r'(\w+)', s[m.end():]).group(1), f)
                if arr: out.append((arr, rf))
        if not out:
            imp = re.search(r'imports\s*:\s*\[([^\]]*)\]', s)
            for rm in re.findall(r'(\w+RoutingModule)', imp.group(1) if imp else ""):
                out += module_routes(rm, imported_file(rm, f))
        return out

    found = []

    def walk(arr, f, prefix, app, depth=0):
        if depth > 12: return
        for kind, item in items(arr):
            if kind == "spread":
                arr2, f2 = routes_by_name(item, f)
                if arr2: walk(arr2, f2, prefix, app, depth + 1)
                continue
            obj = item
            if "redirectTo" in obj and not re.search(r'component|loadChildren|children', obj): continue
            pm = re.search(r'path\s*:\s*([^,}\n]+)', obj)
            seg = path_val(pm.group(1)) if pm else ""
            full = "/" + "/".join(x for x in (prefix.strip("/"), seg.strip("/")) if x)
            line = texts[f].count("\n", 0, texts[f].find(obj)) + 1
            comp = re.search(r'\bcomponent\s*:\s*(\w+)', obj) or re.search(r'loadComponent[^}]*?m\.(\w+)', obj, re.S)
            if comp:
                found.append({"app": app, "path": full, "component": comp.group(1), "file": str(f.relative_to(repo)), "line": line})
            ch = re.search(r'children\s*:\s*', obj)
            if ch:
                rest = obj[ch.end():]
                if rest.startswith("["): walk(block(rest, 0, "[", "]"), f, full, app, depth + 1)
                else:
                    arr2, f2 = routes_by_name(re.match(r'(\w+)', rest).group(1), f)
                    if arr2: walk(arr2, f2, full, app, depth + 1)
            lc = re.search(r"loadChildren[^}]*?import\(\s*['\"]([^'\"]+)['\"]\s*\)[^}]*?m\)?\s*=>\s*m\.(\w+)", obj, re.S)
            if lc:
                hint, target = resolve_import(lc.group(1), f), lc.group(2)
                if target[:1].isupper() and not target.isupper():
                    for arr2, f2 in module_routes(target, hint): walk(arr2, f2, full, app, depth + 1)
                else:
                    arr2, f2 = routes_by_name(target, hint or f)
                    if arr2: walk(arr2, f2, full, app, depth + 1)

    for f, s in texts.items():
        m = re.search(r'(?:RouterModule\.forRoot|provideRouter)\(\s*(\w+)', s)
        if not m: continue
        parts = f.relative_to(repo).parts
        app = parts[1] if parts[0] == "apps" and len(parts) > 1 else repo_name
        arr, rf = routes_by_name(m.group(1), f)
        if arr: walk(arr, rf, "", app)

    seen = set()
    for r in found:
        key = (r["app"], r["path"], r["component"])
        if key in seen: continue
        seen.add(key)
        files = graph.class_files.get((repo_name, r["component"]), set())
        cid = graph.find(repo_name, next(iter(files)), r["component"]) if len(files) == 1 else None
        if not cid: continue
        rid = f"route::{repo_name}::{r['app']}::{r['path']}"
        graph.add_node({"id": rid, "label": f"{r['app']}: {r['path']}" if r["app"] != repo_name else r["path"],
                        "file_type": "route", "repo": repo_name, "source_file": r["file"], "source_location": f"L{r['line']}",
                        "metadata": {"component": r["component"], "url": r["path"]}}, origin)
        graph.add_edge(rid, cid, "renders", origin, file=r["file"], line=r["line"])
    return found
