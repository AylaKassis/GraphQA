"""A small evaluator for the TypeScript expressions that build URLs.

Frontends build request URLs in many ways:
    environment.API_URL + 'owners'
    `${this.url}/${id}`
    surveillanceBase() + BUILDINGS_PATH + '/' + key
    this.iconUrl(id)                      -> a method that returns a URL
The evaluator splits on top-level '+', resolves each part (literal, constant,
environment value, getter/field, helper function, local variable) and turns
anything only known at run time into the placeholder '{}'.
Whatever it could not resolve is reported in `unknown` - never silently guessed.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path


def split_top(expr: str, sep: str = "+") -> list[str]:
    parts, depth, cur, q, i = [], 0, "", None, 0
    while i < len(expr):
        c = expr[i]
        if q:
            cur += c
            if c == "\\" and i + 1 < len(expr):
                cur += expr[i + 1]; i += 1
            elif c == q:
                q = None
            elif q == "`" and c == "$" and i + 1 < len(expr) and expr[i + 1] == "{":
                j, d = i + 2, 1
                while j < len(expr) and d:
                    d += {"{": 1, "}": -1}.get(expr[j], 0); j += 1
                cur += expr[i + 1:j]; i = j - 1
        elif c in "'\"`":
            q = c; cur += c
        elif c in "([{":
            depth += 1; cur += c
        elif c in ")]}":
            depth -= 1; cur += c
        elif c == sep and depth == 0:
            parts.append(cur.strip()); cur = ""
        else:
            cur += c
        i += 1
    if cur.strip():
        parts.append(cur.strip())
    return parts


def wraps(e: str) -> bool:
    """True if the outer parentheses enclose the whole expression."""
    d, q = 0, None
    for i, c in enumerate(e):
        if q:
            if c == q: q = None
            continue
        if c in "'\"`": q = c
        elif c == "(": d += 1
        elif c == ")":
            d -= 1
            if d == 0 and i != len(e) - 1:
                return False
    return True


@dataclass
class Project:
    """Repo-wide facts the evaluator needs: constants, helper functions, environment values."""
    root: Path
    texts: dict
    consts: dict = field(default_factory=dict)       # NAME -> [(file, expr)]
    funcs: dict = field(default_factory=dict)        # name -> [(file, body)]
    env: dict = field(default_factory=dict)          # environment KEY -> value
    known_calls: dict = field(default_factory=dict)  # fn name -> fixed value (from config)

    @classmethod
    def scan(cls, root: Path, texts: dict, known_calls: dict | None = None) -> "Project":
        p = cls(root, texts, known_calls=known_calls or {})
        for f, s in texts.items():
            for name, expr in re.findall(r'(?:export\s+)?const\s+([A-Z][A-Z0-9_]+)\s*(?::\s*\w+)?\s*=\s*([^;]+);', s):
                p.consts.setdefault(name, []).append((f, expr.strip()))
            for name, _params, body in re.findall(
                    r'function\s+(\w+)\s*\(([^)]*)\)\s*(?::\s*[\w<>\[\] |]+)?\s*\{\s*return\s+([^;]+);', s):
                p.funcs.setdefault(name, []).append((f, body.strip()))
        # environment.ts (prefer the non-production one: it is what tests and dev use)
        envs = sorted((f for f in texts if re.search(r'environments?/environment[^/]*\.ts$', str(f))),
                      key=lambda f: ("prod" in f.name, len(f.name)))
        for f in reversed(envs):
            for k, v in re.findall(r"(\w+)\s*:\s*['\"]([^'\"]*)['\"]", texts[f]):
                p.env[k] = v
        return p

    def pick(self, table: dict, name: str, f):
        c = table.get(name)
        if not c: return None
        same = [x for x in c if x[0] == f]
        return (same or c)[0]


class Evaluator:
    def __init__(self, project: Project, file, src: str, pos: int):
        self.p, self.f, self.src, self.pos, self.unknown = project, file, src, pos, []

    def __call__(self, expr: str, depth: int = 0) -> str:
        expr = expr.strip()
        if depth > 8:
            self.unknown.append(expr); return "{}"
        parts = split_top(expr)
        if len(parts) > 1:
            return "".join(self(x, depth + 1) for x in parts)
        e = parts[0] if parts else ""
        while e.startswith("(") and e.endswith(")") and wraps(e):
            inner = e[1:-1].strip()
            if len(split_top(inner, sep="?")) > 1:            # ternary or ?? -> runtime value / optional query
                return "" if "'?'" in inner else "{}"
            e = inner
        if len(split_top(e)) > 1:
            return self(e, depth + 1)
        if e[:1] in "'\"" and e[-1:] == e[:1]:
            return e[1:-1]
        if e.startswith("`") and e.endswith("`"):
            return re.sub(r'\$\{([^{}]*(?:\{[^{}]*\}[^{}]*)*)\}', lambda m: self(m.group(1), depth + 1), e[1:-1])
        m = re.fullmatch(r'(?:\w+\.)*environment\.(\w+)', e)               # environment.API_URL
        if m:
            if m.group(1) in self.p.env: return self.p.env[m.group(1)]
            self.unknown.append(e); return "{}"
        m = re.fullmatch(r'(\w+)\(\)', e)
        if m and m.group(1) in self.p.known_calls:
            return self.p.known_calls[m.group(1)]
        if re.fullmatch(r'(?:encodeURIComponent|String)\(.*\)', e, re.S):
            return "{}"
        m = re.fullmatch(r'(?:this\.)?(\w+)\((.*)\)', e, re.S)             # helper function / method
        if m:
            name = m.group(1)
            meth = re.search(r'\n\s*(?:private |public |protected )?' + name +
                             r'\s*\(([^)]*)\)\s*(?::\s*[\w<>\[\] |]+)?\s*\{\s*return\s+([^;]+);', self.src)
            fn = self.p.pick(self.p.funcs, name, self.f)
            body = meth.group(2) if meth else (fn[1] if fn else None)
            if body is None:
                self.unknown.append(e); return "{}"
            return self(body, depth + 1)
        m = re.fullmatch(r'this\.(\w+)', e)                                 # getter or class field
        if m:
            name = m.group(1)
            g = (re.search(r'get\s+' + name + r'\s*\(\)\s*(?::\s*\w+)?\s*\{\s*return\s+([^;]+);', self.src)
                 or re.search(r'^\s*(?:(?:readonly|private|protected|public|static)\s+)*' + name +
                              r'\s*(?::\s*[\w<>\[\]]+)?\s*=\s*([^;]+);', self.src, re.M))
            if re.search(r'this\.' + name + r'\s*=[^=]', self.src):
                return "{}"          # reassigned at run time: its initial value is not what the call uses
            if g: return self(g.group(1), depth + 1)
            self.unknown.append(e); return "{}"
        if re.fullmatch(r'[A-Z][A-Z0-9_]+', e):                             # path constant
            c = self.p.pick(self.p.consts, e, self.f)
            if c: return self(c[1], depth + 1)
            self.unknown.append(e); return "{}"
        if re.fullmatch(r'[a-z_]\w*', e):                                   # local variable or parameter
            before = self.src[max(0, self.pos - 3000):self.pos]
            loc = list(re.finditer(r'(?:const|let)\s+' + e + r'\s*(?::\s*\w+)?\s*=\s*([^;]+);', before))
            if loc: return self(loc[-1].group(1), depth + 1)
            return "{}"
        return "{}"


def to_path(url: str) -> str:
    """'http://localhost:9966/petclinic/api/owners?x=1' -> '/petclinic/api/owners'"""
    url = url.split("?")[0].split("#")[0]
    url = re.sub(r'^(?:https?:)?//[^/]+', "", url)
    url = re.sub(r'/{2,}', "/", url)
    return url if url.startswith("/") or url.startswith("{}") else "/" + url
