"""Optional: a local language model for a deeper reading of user stories - inside GraphQA, offline.

No account, no API key, no subscription, no data leaves the machine. The model is an open-weights file (GGUF)
on the user's disk, run in-process by llama.cpp:

    pip install "graphqa[ai]"          # adds llama-cpp-python
    graphqa ai pull                    # downloads the default model once (Qwen2.5 1.5B Instruct, Apache-2.0, ~1 GB)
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
import urllib.request
from pathlib import Path

DEFAULT_REPO = "Qwen/Qwen2.5-1.5B-Instruct-GGUF"          # Apache-2.0
DEFAULT_PATTERN = r"q4_k_m\.gguf$"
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

SYSTEM = ("You are a senior QA analyst. You read one user story and its acceptance criteria and help make them testable. "
          "Use only facts from the story and the project vocabulary; do not invent features. Be short and concrete. "
          "Write every scenario as Given / When / Then with a result the user can see. Answer in JSON only.")

_lock = threading.Lock()
_loaded: dict = {}


def model_path(settings: dict | None = None) -> Path | None:
    p = ((settings or {}).get("ai") or {}).get("model") or os.environ.get("GRAPHQA_MODEL")
    if p: return Path(p).expanduser()
    found = sorted(MODELS_DIR.glob("*.gguf")) if MODELS_DIR.exists() else []
    return found[0] if found else None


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
            "Return JSON with:\n"
            "- rewrites: for each criterion marked (not Given/When/Then), the same meaning as given/when/then (n = its number);\n"
            "- missing: up to 3 important scenarios that no criterion covers (invalid input, failure, permission, boundary), "
            "each with a one-line why;\n"
            "- questions: up to 3 questions the BA should answer before development.")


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
                messages=[{"role": "system", "content": SYSTEM}, {"role": "user", "content": _prompt(story, u, vocabulary)}],
                response_format={"type": "json_object", "schema": SCHEMA}, temperature=0.1, max_tokens=900)
        data = json.loads(out["choices"][0]["message"]["content"])
    except Exception as e:                                          # a model that misbehaves must not break the page
        return {"error": f"the local model did not answer usable JSON ({e.__class__.__name__})"}
    clean = lambda s: " ".join(str(s or "").split()).strip(" .")
    known = {s["n"] for s in u["scenarios"] if not s["gwt"]}
    have = {re.sub(r'\W+', ' ', s["text"].lower()) for s in u["scenarios"]}
    rewrites = [{"n": int(r["n"]), "text": f"Given {clean(r['given'])}, when {clean(r['when'])}, then {clean(r['then'])}."}
                for r in data.get("rewrites", []) if isinstance(r, dict) and r.get("n") in known and r.get("then")]
    missing = []
    for m in data.get("missing", [])[:3]:
        if not isinstance(m, dict) or not m.get("then"): continue
        text = f"Given {clean(m.get('given'))}, when {clean(m.get('when'))}, then {clean(m.get('then'))}."
        if re.sub(r'\W+', ' ', text.lower()) not in have:
            missing.append({"text": text, "why": clean(m.get("why"))})
    questions = [clean(q) + "?" if not clean(q).endswith("?") else clean(q) for q in data.get("questions", [])[:3] if clean(q)]
    return {"engine": f"local model · {Path(getattr(llm, 'model_path', '') or _loaded.get('path', 'model')).name}",
            "rewrites": rewrites, "missing": missing, "questions": questions}


# ------------------------------------------------------------------ download (once)

def pull(repo: str = DEFAULT_REPO, pattern: str = DEFAULT_PATTERN, dest: Path = MODELS_DIR, log=print) -> Path:
    """Download an open-weights GGUF model from Hugging Face (public, no account needed)."""
    with urllib.request.urlopen(f"https://huggingface.co/api/models/{repo}", timeout=30) as r:
        files = [s["rfilename"] for s in json.load(r).get("siblings", [])]
    match = [f for f in files if re.search(pattern, f, re.I)]
    if not match:
        raise SystemExit(f"no file matching {pattern} in {repo}")
    name = sorted(match, key=len)[0]
    dest.mkdir(parents=True, exist_ok=True)
    target, part = dest / Path(name).name, dest / (Path(name).name + ".part")
    if target.exists():
        log(f"already downloaded: {target}"); return target
    url = f"https://huggingface.co/{repo}/resolve/main/{name}"
    log(f"downloading {repo}/{name} -> {target}")
    with urllib.request.urlopen(url, timeout=60) as r, open(part, "wb") as f:
        total, done = int(r.headers.get("Content-Length") or 0), 0
        while chunk := r.read(1 << 20):
            f.write(chunk); done += len(chunk)
            if total: print(f"\r  {done * 100 // total}%  ({done >> 20} / {total >> 20} MB)", end="", file=sys.stderr)
    print(file=sys.stderr)
    with open(part, "rb") as f:
        if f.read(4) != b"GGUF":
            part.unlink(); raise SystemExit("the download is not a GGUF model file")
    part.rename(target)
    log(f"done: {target}")
    return target
