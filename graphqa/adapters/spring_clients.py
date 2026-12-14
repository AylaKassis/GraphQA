"""Backend adapter: how a Spring service talks to OTHER services.

  Feign         @FeignClient(name = "payments-api", path = "/api/payments") interface + @PostMapping methods
  RestTemplate  rest.getForObject(base + "/api/payments/{id}", ...), exchange(url, HttpMethod.POST, ...)
  WebClient     webClient.post().uri("/api/payments/{id}", id)
  Kafka         kafkaTemplate.send("order-created", ...)  /  @KafkaListener(topics = "order-created")

The base URL of another service usually lives in configuration or service discovery, not in the code,
so outgoing paths are matched to the other services' endpoints by their END (see core.contract.link_services).
"""
from __future__ import annotations

import re
from pathlib import Path

from .spring import ANN, VERB

SIG = re.compile(r'(?:public|protected|private|default)?\s*(?:static\s+)?[\w<>\[\], ?.]+\s+(\w+)\s*\([^;{]*\)\s*(?:throws [\w., ]+)?\s*\{')
KW = {"if", "for", "while", "switch", "catch", "synchronized", "return", "new"}


def _texts(repo: Path) -> dict:
    return {f: f.read_text(encoding="utf-8", errors="ignore") for f in (repo / "src/main/java").rglob("*.java")}


def _constants(texts: dict) -> dict:
    out = {}
    for f, src in texts.items():
        for name, val in re.findall(r'static\s+final\s+String\s+(\w+)\s*=\s*"([^"]*)"\s*;', src):
            out[f"{f.stem}.{name}"] = val
            out.setdefault(name, val)
    return out


def _string(expr: str, consts: dict, fields: dict) -> str | None:
    """Evaluate a Java string expression; unknown parts (variables, config) become '{}'."""
    out, known = "", False
    for lit, ident in re.findall(r'"((?:[^"\\]|\\.)*)"|([A-Za-z_][\w.]*)', expr):
        if lit or not ident:
            out += lit; known = True; continue
        if ident in consts or ident.split(".")[-1] in consts and "." in ident:
            out += consts.get(ident, consts.get(ident.split(".")[-1], "")); known = True
        elif ident in fields:
            out += fields[ident]; known = True
        else:
            out += "{}"
    return out if known else None


def enclosing_method(src: str, pos: int) -> str | None:
    name = None
    for m in SIG.finditer(src[:pos]):
        if m.group(1) not in KW:
            name = m.group(1)
    return name


def _path_of(args: str | None, consts: dict) -> str:
    if not args: return ""
    m = re.search(r'(?:value|path)\s*=\s*([^,)]+(?:\+[^,)]+)*)', args)
    expr = m.group(1) if m else args.split(",")[0]
    if "=" in expr and not m: return ""
    return _string(expr, consts, {}) or ""


def extract(repo: Path) -> dict:
    texts = _texts(repo)
    consts = _constants(texts)
    app_name = None
    for f in sorted(repo.glob("src/main/resources/application*.*")):
        m = re.search(r'application:\s*\n\s+name:\s*(\S+)|spring\.application\.name\s*[:=]\s*(\S+)', f.read_text(errors="ignore"))
        if m: app_name = (m.group(1) or m.group(2)).strip("'\""); break
    calls, topics = [], []
    for f, src in texts.items():
        rel = str(f.relative_to(repo))
        line = lambda pos: src.count("\n", 0, pos) + 1
        # string fields, e.g. private final String paymentsUrl = "http://payments-api/payments";
        fields = dict(re.findall(r'(?:private|protected|public)?\s*(?:static\s+)?(?:final\s+)?String\s+(\w+)\s*=\s*"([^"]*)"\s*;', src))

        # ---- Feign: every mapping method of a @FeignClient interface is an outgoing call
        fc = re.search(r'@FeignClient\s*\(([^)]*)\)\s*(?:public\s+)?interface\s+(\w+)', src)
        if fc:
            target = re.search(r'(?:name|value)\s*=\s*"([^"]+)"', fc.group(1)) or re.match(r'\s*"([^"]+)"', fc.group(1))
            base = _string(re.search(r'path\s*=\s*([^,]+)', fc.group(1)).group(1), consts, {}) if "path" in fc.group(1) else ""
            for a in re.finditer(ANN, src[fc.end():]):
                pos = fc.end() + a.start()
                after = src[fc.end() + a.end(): fc.end() + a.end() + 300]
                mm = re.search(r'[\w<>\[\], ?]+\s+(\w+)\s*\(', after)
                verb = VERB.get(a.group(1)) or (re.search(r'RequestMethod\.(\w+)', a.group(2) or "") or [None, "GET"])[1]
                calls.append({"method": verb, "path": "/" + "/".join(x.strip("/") for x in (base, _path_of(a.group(2), consts)) if x.strip("/")),
                              "target_service": target.group(1) if target else None, "via": "feign",
                              "file": rel, "line": line(pos), "function": mm.group(1) if mm else None,
                              "interface": fc.group(2)})
            continue

        # ---- RestTemplate
        for m in re.finditer(r'\b\w*(?:rest|template)\w*\s*\.\s*(getForObject|getForEntity|postForObject|postForEntity|put|delete|patchForObject|exchange)\s*\(', src, re.I):
            args = _split_args(src, m.end() - 1)
            if not args: continue
            op = m.group(1)
            verb = {"getForObject": "GET", "getForEntity": "GET", "postForObject": "POST", "postForEntity": "POST",
                    "put": "PUT", "delete": "DELETE", "patchForObject": "PATCH"}.get(op)
            if op == "exchange":
                hm = re.search(r'HttpMethod\.(\w+)', ",".join(args[1:3]))
                verb = hm.group(1) if hm else "GET"
            url = _string(args[0], consts, fields)
            if url is None: continue
            calls.append({"method": verb, "path": _url_path(url), "target_service": _host(url), "via": "resttemplate",
                          "file": rel, "line": line(m.start()), "function": enclosing_method(src, m.start())})

        # ---- WebClient: client.post().uri("/x/{id}", id)
        for m in re.finditer(r'\.\s*(get|post|put|patch|delete)\s*\(\s*\)\s*\.\s*uri\s*\(', src):
            args = _split_args(src, m.end() - 1)
            url = _string(args[0], consts, fields) if args else None
            if url is None: continue
            calls.append({"method": m.group(1).upper(), "path": _url_path(url), "target_service": _host(url), "via": "webclient",
                          "file": rel, "line": line(m.start()), "function": enclosing_method(src, m.start())})

        # ---- Kafka
        for m in re.finditer(r'\b\w*kafka\w*\s*\.\s*send\s*\(', src, re.I):
            args = _split_args(src, m.end() - 1)
            t = _string(args[0], consts, fields) if args else None
            if t and "{}" not in t:
                topics.append({"topic": t, "role": "publish", "file": rel, "line": line(m.start()), "function": enclosing_method(src, m.start())})
        for m in re.finditer(r'@KafkaListener\s*\(([^)]*)\)', src):
            tm = re.search(r'topics\s*=\s*(\{[^}]*\}|[^,]+)', m.group(1))
            if not tm: continue
            after = src[m.end(): m.end() + 300]
            fn = re.search(r'[\w<>\[\], ?]+\s+(\w+)\s*\(', after)
            for expr in tm.group(1).strip("{} ").split(","):
                t = _string(expr.strip(), consts, fields)
                if t: topics.append({"topic": t, "role": "consume", "file": rel, "line": line(m.start()), "function": fn.group(1) if fn else None})
    return {"service": app_name, "calls": calls, "topics": topics}


def _split_args(src: str, open_pos: int) -> list[str]:
    d, i, cur, out, q = 0, open_pos, "", [], None
    while i < len(src):
        c = src[i]
        if q:
            cur += c
            if c == "\\": cur += src[i + 1]; i += 1
            elif c == q: q = None
        elif c == '"': q = c; cur += c
        elif c in "([{": d += 1; cur += c if d > 1 else ""
        elif c in ")]}":
            d -= 1
            if d == 0: break
            cur += c
        elif c == "," and d == 1: out.append(cur.strip()); cur = ""
        else: cur += c
        i += 1
    if cur.strip(): out.append(cur.strip())
    return out


def _host(url: str) -> str | None:
    m = re.match(r'(?:https?:)?//([^/:{]+)', url)
    return m.group(1) if m else None


def _url_path(url: str) -> str:
    url = re.sub(r'^(?:https?:)?//[^/]+', "", url.split("?")[0])
    url = re.sub(r'\{[^}]*\}', "{}", url)
    return "/" + url.lstrip("/")
