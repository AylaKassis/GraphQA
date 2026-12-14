"""Optional: a local language model for a deeper reading of user stories - inside GraphQA, offline.

No account, no API key, no subscription, no data leaves the machine. The model is an open-weights file (GGUF)
on the user's disk, run in-process by llama.cpp:

    pip install "graphqa[ai]"          # adds llama-cpp-python
    graphqa ai pull                    # downloads the default model once (Qwen3 4B, Apache-2.0, ~2.5 GB)
    graphqa ai pull --small            # or a smaller one for small machines (Qwen2.5 1.5B, ~1.1 GB)
    # the models are pinned by sha256 and served from GraphQA's own copy (see models.py)
    # or use any GGUF file you already have:   graphqa.yml ->  ai: { model: /path/to/model.gguf }

What it adds on top of the built-in engine (which always runs and stays the reference):
  - a Given / When / Then version of criteria that are written as free text,
  - missing scenarios worth adding (edge cases, failures, permissions),
  - questions for the BA.
Everything it says is a SUGGESTION, labelled as coming from the model; a person accepts or ignores it.
"""
from __future__ import annotations

import json
import os
import re
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path

MODELS_DIR = Path(os.environ.get("GRAPHQA_MODELS", Path.home() / ".cache" / "graphqa" / "models"))

SCHEMA = {
    "type": "object",
    "properties": {
        "rewrites": {"type": "array", "items": {"type": "object", "properties": {
            "n": {"type": "integer"}, "given": {"type": "string"}, "when": {"type": "string"}, "then": {"type": "string"}},
            "required": ["n", "given", "when", "then"]}},
        "missing": {"type": "array", "items": {"type": "object", "properties": {
            "given": {"type": "string"}, "when": {"type": "string"}, "then": {"type": "string"}, "why": {"type": "string"}},
            "required": ["given", "when", "then", "why"]}},
        "questions": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["rewrites", "missing", "questions"],
}

SYSTEM = ("You are a senior QA analyst reviewing one user story. Your job: find what the acceptance criteria FORGOT. "
          "Never repeat or reword a criterion that already exists. Use only the story's facts and the project vocabulary; "
          "do not invent features. Each scenario: given = the starting situation, when = one user action, "
          "then = one result the user can see. Do not start the parts with the words Given, When or Then. JSON only.")

EXAMPLE_IN = ("User story: As a shop manager, I want to add a product, so that customers can buy it.\n"
              "Acceptance criteria:\n1. Given the product form, when I save a name and a price, then the product is listed.\n"
              "2. Prices are shown nicely   (not Given/When/Then)\n"
              "Project vocabulary - fields of the screen: Name, Price, Stock.")
EXAMPLE_OUT = json.dumps({
    "rewrites": [{"n": 2, "given": "a product with price 1234.5", "when": "I open the product list",
                  "then": "the price is shown as 1,234.50 with the currency"}],
    "missing": [{"given": "the price is negative", "when": "I save the product", "then": "I see 'Price must be 0 or more' and nothing is saved",
                 "why": "invalid input is not covered"},
                {"given": "a product with the same name exists", "when": "I save the product", "then": "I see 'This product already exists'",
                 "why": "duplicates are not covered"}],
    "questions": ["Is Stock required, and can it be 0?"]})

_lock = threading.Lock()
_loaded: dict = {}


def model_path(settings: dict | None = None) -> Path | None:
    p = ((settings or {}).get("ai") or {}).get("model") or os.environ.get("GRAPHQA_MODEL")
    if p: return Path(p).expanduser()
    found = sorted(MODELS_DIR.glob("*.gguf"), key=lambda f: -f.stat().st_size) if MODELS_DIR.exists() else []
    return found[0] if found else None                    # the largest model downloaded = the best one


def status(settings: dict | None = None) -> dict:
    try:
        import llama_cpp  # noqa: F401
        lib = True
    except ImportError:
        lib = False
    p = model_path(settings)
    ok = lib and p is not None and p.exists()
    hint = None
    if not lib: hint = 'Install the local AI support:  pip install "graphqa[ai]"'
    elif not p or not p.exists(): hint = "Download a model once:  graphqa ai pull   (or set ai.model in graphqa.yml to a .gguf file)"
    return {"available": ok, "library": lib, "model": str(p) if p else None, "model_name": p.name if p else None,
            "hint": hint, "builtin": True}


def _load(path: Path, threads: int | None = None):
    from llama_cpp import Llama
    with _lock:
        if _loaded.get("path") != str(path):
            _loaded.clear()
            _loaded.update(path=str(path), llm=Llama(model_path=str(path), n_ctx=4096, verbose=False,
                                                    n_threads=threads or max(1, (os.cpu_count() or 2) - 1)))
        return _loaded["llm"]


def _prompt(story: dict, u: dict, vocabulary: dict) -> str:
    crit = "\n".join(f"{s['n']}. {s['text']}" + ("" if s["gwt"] else "   (not Given/When/Then)") for s in u["scenarios"]) or "(none)"
    return (f"User story: As a {story.get('role') or '?'}, I want to {story.get('goal') or story.get('title') or '?'}"
            f"{', so that ' + story['benefit'] if story.get('benefit') else ''}.\n"
            f"Acceptance criteria:\n{crit}\n\n"
            f"Project vocabulary (from the code) - entities: {', '.join(vocabulary.get('entities', [])) or '-'}; "
            f"fields of the screen: {', '.join(vocabulary.get('fields', [])) or '-'}.\n"
            f"Already understood: action={u['intent'].get('action')}, object={u['intent'].get('object')}, "
            f"rules={[r['text'] for r in u['rules']]}.\n\n"
            "Return JSON: rewrites (only for criteria marked not Given/When/Then, same meaning), missing (at most 3 scenarios "
            "NOT covered above: invalid input, failure, permission, boundary - each with a short why), questions (at most 2, "
            "about things the story leaves open).")


def enrich(story: dict, u: dict, vocabulary: dict, settings: dict | None = None, llm=None) -> dict:
    """The model's suggestions, or {'error': …}. `llm` can be passed in (tests)."""
    if llm is None:
        st = status(settings)
        if not st["available"]:
            return {"error": st["hint"]}
        llm = _load(model_path(settings), ((settings or {}).get("ai") or {}).get("threads"))
    try:
        with _lock:
            out = llm.create_chat_completion(
                messages=[{"role": "system", "content": SYSTEM},
                          {"role": "user", "content": EXAMPLE_IN}, {"role": "assistant", "content": EXAMPLE_OUT},
                          {"role": "user", "content": _prompt(story, u, vocabulary)
                           + (" /no_think" if "qwen3" in str(getattr(llm, "model_path", "")).lower() else "")}],
                response_format={"type": "json_object", "schema": SCHEMA}, temperature=0.1, max_tokens=500)
        data = json.loads(out["choices"][0]["message"]["content"])
    except Exception as e:                                          # a model that misbehaves must not break the page
        return {"error": f"the local model did not answer usable JSON ({e.__class__.__name__})"}
    def clean(x):
        t = " ".join(str(x or "").split()).strip(" .")
        return re.sub(r'^(?:given|when|then|and)\s+', '', t, flags=re.I)

    existing = [s["text"] for s in u["scenarios"]] + [s.get("rewrite") or "" for s in u["scenarios"]]
    seen: list[str] = []

    def new(text):                                    # not a copy of a criterion, nor of another suggestion
        if any(_similar(text, e) for e in existing + seen): return False
        seen.append(text); return True

    def sound(g, w, t):                               # a usable scenario, not a shuffled sentence
        return t and w and _words(t) != _words(g) and not re.match(r'(if|should|must)\b', t, re.I) \
            and not _similar(t, g) and len(t.split()) >= 3

    known = {s["n"] for s in u["scenarios"] if not s["gwt"]}
    rewrites = []
    for r in data.get("rewrites", []):
        if not isinstance(r, dict) or r.get("n") not in known: continue
        g, w, t = clean(r.get("given")), clean(r.get("when")), clean(r.get("then"))
        if sound(g, w, t):
            from ..stories.standards import VAGUE, _has          # the model is held to the same standard as people
            hint = " [make this measurable - e.g. 'within 2 seconds', a message, or a visible state]" if _has(VAGUE, t) else ""
            rewrites.append({"n": int(r["n"]), "text": f"Given {g}, when {w}, then {t}{hint}."})
    missing = []
    for m in data.get("missing", [])[:3]:
        if not isinstance(m, dict): continue
        g, w, t = clean(m.get("given")), clean(m.get("when")), clean(m.get("then"))
        text = f"Given {g}, when {w}, then {t}."
        if sound(g, w, t) and new(text):
            missing.append({"text": text, "why": clean(m.get("why"))})
    built_in = [q["text"] for q in u.get("questions", [])]
    questions = []
    for q in data.get("questions", [])[:2]:
        q = clean(q).rstrip("?") + "?"
        if len(q.split()) >= 4 and not any(_similar(q, x) for x in built_in + existing + questions):
            questions.append(q)
    return {"engine": f"local model · {Path(getattr(llm, 'model_path', '') or _loaded.get('path', 'model')).name}",
            "rewrites": rewrites, "missing": missing, "questions": questions}


STOP = {"the", "a", "an", "i", "is", "are", "and", "to", "of", "in", "on", "it", "then", "when", "given", "if", "be", "that", "what", "should"}


def _words(text: str) -> set[str]:
    return {w.rstrip("s") for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in STOP}


def _similar(a: str, b: str, limit: float = 0.6) -> bool:
    wa, wb = _words(a), _words(b)
    return bool(wa and wb) and len(wa & wb) / min(len(wa), len(wb)) >= limit


# ------------------------------------------------------------------ download (once)

def pull(name: str = "", dest: Path = MODELS_DIR, log=print, mirror: str | None = None) -> Path:
    """Download a pinned model: from the project's own copy (GitHub release), else from the official Hugging Face
    repository at the pinned revision. The sha256 must match, whichever source served it."""
    from . import models as M
    m = M.MODELS[name or M.DEFAULT]
    dest.mkdir(parents=True, exist_ok=True)
    target = dest / m["file"]
    if target.exists() and target.stat().st_size == m["size"]:
        log(f"already downloaded: {target}"); return target
    base = (mirror or os.environ.get("GRAPHQA_MODEL_MIRROR") or M.MIRROR).rstrip("/")
    sources = [("GraphQA's copy on GitHub" if base == M.MIRROR else base, [f"{base}/{p}" for p in M.parts(m)]),
               ("Hugging Face (official)", [f"https://huggingface.co/{m['hf_repo']}/resolve/{m['hf_revision']}/{m['file']}"])]
    errors = []
    for label, urls in sources:
        log(f"downloading {m['file']} ({m['size'] >> 20} MB) from {label}")
        try:
            return _download(urls, target, m, log)
        except (urllib.error.URLError, OSError, ValueError) as e:
            errors.append(f"{label}: {getattr(e, 'reason', e)}")
            log(f"  not available - {errors[-1]}")
    raise SystemExit("could not download the model.\n  " + "\n  ".join(errors) + "\n"
                     "If your network restricts sites, allow github.com (and objects.githubusercontent.com) or huggingface.co, "
                     "or copy the .gguf file onto this machine and set  ai: { model: /path/to/file.gguf }  in graphqa.yml.")


def _download(urls: list[str], target: Path, m: dict, log) -> Path:
    import hashlib
    part = target.with_suffix(target.suffix + ".download")
    h, done = hashlib.sha256(), 0
    try:
        with open(part, "wb") as f:
            for url in urls:                                  # parts are joined in order into one file
                with urllib.request.urlopen(url, timeout=60) as r:
                    while chunk := r.read(1 << 20):
                        f.write(chunk); h.update(chunk); done += len(chunk)
                        print(f"\r  {done * 100 // m['size']}%  ({done >> 20} / {m['size'] >> 20} MB)", end="", file=sys.stderr)
        print(file=sys.stderr)
        if done != m["size"] or h.hexdigest() != m["sha256"]:
            raise ValueError("the file does not match the pinned sha256 - discarded")
    except BaseException:
        part.unlink(missing_ok=True); raise
    part.rename(target)
    log(f"done - verified sha256: {target}")
    return target
