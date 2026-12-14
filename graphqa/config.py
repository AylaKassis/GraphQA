"""graphqa.yml - one readable file that describes a project to GraphQA.

`graphqa init` writes it by looking at the folders; people edit it for what code alone can't tell:
folders to ignore, how a gateway rewrites URLs, functions that return a base URL at run time,
and manual links for calls GraphQA could not resolve.

    project: shop
    frontend:  { path: ./shop-web }
    backends:
      - { path: ./shop-api }
    ignore: [docs/]
    api:
      known_calls:   { surveillanceBase: /surveillance-v2/api/v1 }
      rewrites:      [ { from: /api/v1, to: /surveillance-v2/api/v1 } ]
    links:           # filled from the app's "Blind spots" view
      - { file: src/app/x.ts, line: 42, endpoint: "GET /shop/api/products" }
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import yaml

from .adapters import angular, openapi, spring, spring_clients
from .core.contract import compare

DEFAULT = {"project": None, "frontend": None, "backends": [], "ignore": [], "out": ".graphqa",
           "api": {"known_calls": {}, "rewrites": []}, "links": []}
SKIP_DIRS = {"node_modules", ".git", "dist", "build", "target", ".angular", ".graphqa", "graphify-out", "coverage"}


def load(path: Path) -> dict:
    path = Path(path)
    raw = yaml.safe_load(path.read_text()) or {}
    cfg = {**DEFAULT, **raw, "api": {**DEFAULT["api"], **(raw.get("api") or {})}}
    base = path.parent.resolve()
    cfg["_root"] = base
    cfg["frontend_path"] = (base / cfg["frontend"]["path"]).resolve() if cfg.get("frontend") else None
    cfg["backend_paths"] = [(base / b["path"]).resolve() for b in cfg.get("backends") or []]
    cfg["out_path"] = (base / cfg.get("out", ".graphqa")).resolve()
    return cfg


# ----------------------------------------------------------------------------- detection
def _walk(root: Path, depth=3):
    if depth < 0 or root.name in SKIP_DIRS: return
    yield root
    for c in sorted(p for p in root.iterdir() if p.is_dir() and not p.name.startswith(".")):
        yield from _walk(c, depth - 1)


def detect(root: Path) -> dict:
    """Find backend and frontend projects under `root`."""
    backends, frontends = [], []
    for d in _walk(root.resolve()):
        build = next((d / f for f in ("pom.xml", "build.gradle", "build.gradle.kts") if (d / f).exists()), None)
        has_java = (d / "src/main/java").is_dir()
        if has_java or (build and openapi.find_specs(d)):
            text = build.read_text(errors="ignore") if build else ""
            kinds = (["spring"] if "spring" in text or _has_rest_controller(d) else []) + (["openapi"] if openapi.find_specs(d) else [])
            if kinds: backends.append({"path": d, "framework": "+".join(kinds)})
        pkg = d / "package.json"
        if pkg.exists():
            try: deps = json.loads(pkg.read_text())
            except json.JSONDecodeError: continue
            all_deps = {**deps.get("dependencies", {}), **deps.get("devDependencies", {})}
            if "@angular/core" in all_deps:
                frontends.append({"path": d, "framework": "angular"})
    # a folder inside another detected project is part of it, not a project of its own
    def top(items):
        return [i for i in items if not any(o is not i and o["path"] in i["path"].parents for o in items)]
    return {"backends": top(backends), "frontends": top(frontends)}


def _has_rest_controller(d: Path) -> bool:
    return any("@RestController" in f.read_text(errors="ignore") for f in (d / "src/main/java").rglob("*.java")) \
        if (d / "src/main/java").is_dir() else False


def score_backends(frontend: Path, backends: list[dict]) -> list[dict]:
    """How many of the frontend's API calls each backend can serve: picks the right pair automatically."""
    calls = [c for c in angular.http_calls(frontend) if c["kind"] == "api"]
    for b in backends:
        eps = openapi.extract(b["path"])["endpoints"] + spring.extract(b["path"])["endpoints"]
        b["endpoints"] = len(eps)
        b["matched"] = sum(1 for c in calls if any(e["method"] == c["method"] and compare(c["path"], e) for e in eps))
    return sorted(backends, key=lambda b: -b["matched"])


def called_services(chosen: list[dict], others: list[dict]) -> list[dict]:
    """Backends that the chosen backends call (Feign / RestTemplate / WebClient / Kafka), followed transitively."""
    from .core.contract import _suffix_match
    added, frontier = [], list(chosen)
    while frontier:
        b = frontier.pop()
        out = spring_clients.extract(b["path"])
        published = {t["topic"] for t in out["topics"] if t["role"] == "publish"}
        for o in [x for x in others if x not in added]:
            info = spring_clients.extract(o["path"])
            names = {o["path"].name, info.get("service")}
            eps = openapi.extract(o["path"])["endpoints"] + spring.extract(o["path"])["endpoints"]
            by_name = any(c.get("target_service") in names for c in out["calls"])
            by_path = any(e["method"] == c["method"] and _suffix_match(c["path"], e) for c in out["calls"] for e in eps)
            by_topic = any(t["role"] == "consume" and t["topic"] in published for t in info["topics"])
            if by_name or by_path or by_topic:
                added.append(o); frontier.append(o)
    return added


def unresolved_bases(frontend: Path) -> list[str]:
    """URL expressions GraphQA could not resolve at the start of a URL - candidates for known_calls / links."""
    seen = {}
    for c in angular.http_calls(frontend):
        if c["path"].startswith("{}"):
            head = re.split(r'\s*\+\s*|`', c["url_expr"].lstrip("`"))[0].strip()
            seen.setdefault(head, f'{c["file"]}:{c["line"]}')
    return [f"{k}   (e.g. {v})" for k, v in seen.items()]


# ----------------------------------------------------------------------------- writing
def _remote_lines(path: Path, indent: str) -> list[str]:
    from .fetch import remote_of
    url, branch = remote_of(Path(path))
    if not url: return []
    return [f"{indent}url: {url}"] + ([f"{indent}branch: {branch}"] if branch else []) + \
           [f"{indent}# token_env: GIT_TOKEN          # only if git has no credentials for this host: NAME of an env variable"]


def write(root: Path, frontend: dict, backends: list[dict], others: list[dict], hints: list[str]) -> Path:
    root = root.resolve()
    rel = lambda p: "./" + str(Path(p).resolve().relative_to(root)) if Path(p).resolve() != root else "."
    lines = [
        "# GraphQA project configuration - generated by `graphqa init`, edit freely.",
        "# Docs: https://github.com/AylaKassis/GraphQA#configuration",
        f"project: {root.name}",
        "",
        "frontend:",
        f"  path: {rel(frontend['path'])}        # {frontend['framework']}",
        *_remote_lines(frontend["path"], "  "),
        "",
        "backends:                      # one or more services the frontend calls",
    ]
    for b in backends:
        why = "called by another service" if b.get("called_by") else f"serves {b['matched']} of the frontend's calls"
        lines.append(f"  - path: {rel(b['path'])}        # {b['framework']} - {why} ({b['endpoints']} endpoints)")
        lines += _remote_lines(b["path"], "    ")
    for o in others:
        lines.append(f"  # - path: {rel(o['path'])}      # also found ({o['framework']}), serves {o.get('matched', 0)} calls")
    lines += [
        "",
        "ignore:                        # extra folders to keep out of the graph (docs/, dist/, build/ are always ignored)",
        "  []",
        "",
        "api:",
        "  known_calls: {}              # functions that return a base URL at run time, e.g.  surveillanceBase: /surveillance-v2/api/v1",
        "  rewrites: []                 # gateway / proxy rules, e.g.  - { from: /api/v1, to: /orders/api/v1 }",
    ]
    if hints:
        lines.append("  # URL bases GraphQA could not resolve - add them to known_calls, or link the calls in the app:")
        lines += [f"  #   {h}" for h in hints[:10]]
    lines += ["", "links: []                      # manual call -> endpoint links (the app's Blind spots view adds them)", "",
              "out: .graphqa"]
    path = root / "graphqa.yml"
    path.write_text("\n".join(lines) + "\n")
    return path


# ----------------------------------------------------------------------------- editing links in place
def _link_line(link: dict) -> str:
    return f'  - {{ file: {link["file"]}, line: {int(link["line"])}, endpoint: "{link["endpoint"]}" }}'


def set_link(path: Path, file: str, line: int, endpoint: str | None) -> list[dict]:
    """Add, replace (endpoint given) or remove (endpoint None) the manual link for one call.
    Edits only the `links:` block, so the comments people wrote elsewhere in graphqa.yml are kept."""
    path = Path(path)
    data = yaml.safe_load(path.read_text()) or {}
    links = [l for l in (data.get("links") or []) if not (l.get("file") == file and int(l.get("line", -1)) == int(line))]
    if endpoint:
        links.append({"file": file, "line": int(line), "endpoint": endpoint})
    text = path.read_text().splitlines()
    start = next((i for i, l in enumerate(text) if re.match(r'^links\s*:', l)), None)
    block = (["links:"] + [_link_line(l) for l in links]) if links else \
        ["links: []                      # manual call -> endpoint links (the app's Blind spots view adds them)"]
    if start is None:
        text += [""] + block
    else:
        end = start + 1
        while end < len(text) and (text[end].startswith((" ", "\t", "-")) or not text[end].strip()) and not re.match(r'^\S', text[end] or "x"):
            end += 1
        while end > start + 1 and not text[end - 1].strip():      # keep the blank line before the next key
            end -= 1
        text[start:end] = block
    path.write_text("\n".join(text) + "\n")
    return links
