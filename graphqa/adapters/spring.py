"""Backend adapter: Spring Boot REST endpoints from annotations.

Full URL = server.servlet.context-path (application.yml / .properties)
         + global prefix (WebMvcConfigurer.addPathPrefix, per package)
         + class-level @RequestMapping
         + method-level @Get/Post/Put/Patch/Delete/RequestMapping
Paths may be string constants (e.g. ApiPaths.ROOMS); they are resolved repo-wide.
"""
from __future__ import annotations

import re
from pathlib import Path

ANN = r'@(GetMapping|PostMapping|PutMapping|PatchMapping|DeleteMapping|RequestMapping)\b(?:\s*\(((?:[^()]|\([^()]*\))*)\))?'
VERB = {"GetMapping": "GET", "PostMapping": "POST", "PutMapping": "PUT", "PatchMapping": "PATCH", "DeleteMapping": "DELETE"}


def _join(*segs: str) -> str:
    return "/" + "/".join(s.strip("/") for s in segs if s and s.strip("/"))


def context_path(repo: Path) -> str:
    for f in sorted(repo.glob("src/main/resources/application*.*")):
        if re.search(r'-(test|dev|local)\.', f.name):
            continue
        t = f.read_text(errors="ignore")
        m = re.search(r'context-path\s*[:=]\s*(\S+)', t)
        if m:
            return m.group(1).strip("'\"")
    return ""


def extract(repo: Path) -> dict:
    files = list((repo / "src/main/java").rglob("*.java"))
    texts = {f: f.read_text(encoding="utf-8", errors="ignore") for f in files}

    const_raw = {}
    for f, src in texts.items():
        for name, expr in re.findall(r'static\s+final\s+String\s+(\w+)\s*=\s*([^;]+);', src):
            const_raw[f"{f.stem}.{name}"] = (f.stem, expr.strip())
            const_raw.setdefault(name, (f.stem, expr.strip()))

    def resolve(expr, cls=None, depth=0):
        out = ""
        for lit, ident in re.findall(r'"((?:[^"\\]|\\.)*)"|([A-Za-z_][\w.]*)', expr or ""):
            if lit or not ident:
                out += lit; continue
            key = ident if ident in const_raw else (f"{cls}.{ident}" if f"{cls}.{ident}" in const_raw else None)
            if key is None or depth > 5:
                raise ValueError(f"unresolved constant {ident}")
            c, e = const_raw[key]
            out += resolve(e, c, depth + 1)
        return out

    ctx = context_path(repo)
    prefixes = []
    for f, src in texts.items():
        for p_expr, pkg_expr in re.findall(
                r'addPathPrefix\(\s*([^,]+?)\s*,\s*HandlerTypePredicate\.forBasePackage\(\s*([^)]+?)\s*\)', src, re.S):
            prefixes.append((resolve(pkg_expr, f.stem), resolve(p_expr, f.stem)))

    def ann_path(args, cls):
        if not args: return ""
        m = re.search(r'(?:value|path)\s*=\s*([^,]+(?:\+[^,]+)*)', args)
        expr = m.group(1) if m else args.split(",")[0]
        if "=" in expr and not m: return ""
        return resolve(expr, cls)

    endpoints, problems = [], []
    for f, src in texts.items():
        if "@RestController" not in src and "@Controller" not in src:
            continue
        cls_m = re.search(r'(?:class|interface)\s+(\w+)', src)
        if not cls_m: continue
        cls = cls_m.group(1)
        pkg = (re.search(r'package\s+([\w.]+);', src) or [None, ""])[1]
        prefix = next((p for base, p in prefixes if (pkg + ".").startswith(base.rstrip(".") + ".")), "")
        body_start = cls_m.start()
        cm = [a for a in re.finditer(ANN, src[:body_start]) if a.group(1) == "RequestMapping"]
        try:
            class_path = ann_path(cm[-1].group(2), cls) if cm else ""
        except ValueError as e:
            problems.append(f"{f.name}: {e}"); continue
        for a in re.finditer(ANN, src[body_start:]):
            kind, args = a.group(1), a.group(2)
            pos = body_start + a.start()
            line = src.count("\n", 0, pos) + 1
            after = src[body_start + a.end(): body_start + a.end() + 600]
            hm = re.search(r'(?:public|protected|private)?\s*[\w<>\[\], ?]+\s+(\w+)\s*\(', after)
            sig = after[: after.find("{")] if "{" in after else after
            var_types = {n2 or n1: t for n1, t, n2 in re.findall(
                r'@PathVariable(?:\(\s*(?:name\s*=\s*|value\s*=\s*)?"?(\w*)"?\s*\))?\s+(?:final\s+)?([\w.<>]+)\s+(\w+)', sig)}
            verb = VERB.get(kind)
            if kind == "RequestMapping":
                vm = re.search(r'RequestMethod\.(\w+)', args or "")
                verb = vm.group(1) if vm else "ANY"
            try:
                full = _join(ctx, prefix, class_path, ann_path(args, cls))
            except ValueError as e:
                problems.append(f"{f.name}:{line} {e}"); continue
            endpoints.append({
                "method": verb, "path": full, "path_var_types": var_types,
                "handler_file": str(f.relative_to(repo)), "handler": hm.group(1) if hm else None,
                "line": line, "source": "spring-annotation",
            })
    return {"endpoints": endpoints, "problems": problems, "context_path": ctx}
