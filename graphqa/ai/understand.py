"""What does a user story MEAN? - the built-in understanding engine (no model, no internet).

    u = understand(story, Domain.from_flows(flows, synonyms))

    u["intent"]     {"action": "create", "verb": "register", "object": "pet", "context": ["owner"]}
    u["fields"]     ["Name", "Birth Date", "Type"]            (named as the code names them, when the code has them)
    u["scenarios"]  one per acceptance criterion: given / when / then, happy or negative, and a Given/When/Then
                    rewrite when the criterion is not written that way
    u["rules"]      business rules found in the criteria: "Name is required", "Birth date not in the future"
    u["questions"]  what a good tester would ask the BA: "What if 'Type' is empty?"

The engine reads English sentences with a small built-in vocabulary (lexicon.py) and learns the project's own
words from the code: the entities and form fields of the journeys. Everything is explainable and repeatable:
the same story always gives the same result. An optional local language model (llm.py) can add to it.
"""
from __future__ import annotations

import re

from .lexicon import (ACTIONS, DETERMINERS, MODALS, STOP_AFTER, Thesaurus, action_of, key, singular)

GWT = re.compile(r'^\s*given\s+(?P<given>.+?)[,;]?\s+when\s+(?P<when>.+?)[,;]?\s+then\s+(?P<then>.+?)\s*\.?\s*$', re.I | re.S)
WT = re.compile(r'^\s*(?:when|if)\s+(?P<when>.+?)(?:,\s*|\s+then\s+)(?P<then>.+?)\s*\.?\s*$', re.I | re.S)
QUOTED = re.compile(r'["“”\']([^"“”\']{3,120})["“”\']')
NEG_THEN = re.compile(r"\b(not saved|nothing is saved|is not saved|are not saved|isn't saved|error|rejected|cannot|can't|"
                      r"is not sent|are not sent|no \w+(?: \w+)? (?:is|are) (?:sent|saved|created|shown)|disabled|blocked|"
                      r"not allowed|is refused|fails?)\b", re.I)
NEG_GIVEN = re.compile(r"\b(invalid|empty|missing|blank|wrong|letters|in the future|in the past|too long|longer than|"
                       r"more than \d+ characters|exceeds?|duplicate|already exists?|without|fails?|unavailable|timeout|"
                       r"not allowed|unauthori[sz]ed|try to|tries to|negative|zero|not filled|not entered)\b", re.I)
RULES = [
    (re.compile(r"\b(empty|missing|blank|not filled|not entered|left out|no value)\b", re.I), "required", "{f} is required"),
    (re.compile(r"\bin the future\b", re.I), "not in the future", "{f} cannot be in the future"),
    (re.compile(r"\bin the past\b", re.I), "not in the past", "{f} cannot be in the past"),
    (re.compile(r"\b(letters|not numeric|not a number|non-numeric)\b", re.I), "numeric", "{f} must be numeric"),
    (re.compile(r"\b(?:longer than|more than)\s+(\d+)\s+characters\b|\btoo long\b", re.I), "max length", "{f} has a maximum length"),
    (re.compile(r"\b(already exists?|duplicate)\b", re.I), "unique", "{f} must be unique"),
    (re.compile(r"\binvalid\b", re.I), "valid format", "{f} must be valid"),
]
DATE_WORDS = re.compile(r"\b(date|birth|day|time|deadline|appointment)\b", re.I)


class Domain:
    """The project's own words: entities and form fields from the journeys in the code, plus synonyms."""

    def __init__(self, entities=(), fields=None, synonyms=None):
        self.thesaurus = Thesaurus(synonyms)
        self.entities = sorted(set(entities), key=lambda e: -len(e))
        self.fields = fields or {}                        # field label -> set of entities that have it

    @classmethod
    def from_flows(cls, flows: list[dict], synonyms: dict | None = None) -> "Domain":
        ents, fields = set(), {}
        for f in flows:
            ents.update(f.get("entities", []))
            for fl in f.get("goal", {}).get("fields", []):
                fields.setdefault(fl, set()).add(f["entities"][0] if f.get("entities") else "")
        return cls(ents, fields, synonyms)

    def entity(self, phrase: str) -> str | None:
        for e in self.entities:
            if self.thesaurus.same(e, phrase): return e
        return None

    def field(self, phrase: str) -> str | None:
        for fl in self.fields:
            if self.thesaurus.same(fl, phrase): return fl
        return None


def _tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+(?:'s)?|[,.;:]", text.lower().replace("’", "'"))


def _ngrams(text: str, n: int = 3):
    words = [w for w in _tokens(text) if w not in ",.;:"]
    for size in range(n, 0, -1):
        for i in range(len(words) - size + 1):
            yield " ".join(words[i:i + size])


def _find_verb(words: list[str]) -> tuple[int, int, str | None]:
    """(start, length, action) of the first business verb - two-word verbs ('look up', 'sign in') first."""
    for i in range(len(words)):
        two = " ".join(words[i:i + 2])
        for verbs in ACTIONS.values():
            if two in verbs and " " in two: return i, 2, action_of(two)
        if words[i] in MODALS or words[i] == "i": continue
        if (a := action_of(words[i])): return i, 1, a
    return -1, 0, None


def parse_goal(goal: str, domain: Domain) -> dict:
    words = [w for w in _tokens(goal) if w not in ".;:"]
    i, n, action = _find_verb(words)
    verb = " ".join(words[i:i + n]) if i >= 0 else (words[0] if words else "")
    rest = words[i + n:] if i >= 0 else words[1:]
    # the object: up to the first preposition / clause word
    obj, j = [], 0
    while j < len(rest) and rest[j] not in STOP_AFTER and rest[j] not in (",", "and", "or"):
        if rest[j] not in DETERMINERS: obj.append(rest[j])
        j += 1
    context, also = [], []
    owner = next((w[:-2] for w in obj if w.endswith("'s")), None)
    if owner:
        obj = obj[obj.index(owner + "'s") + 1:]
        context.append(domain.entity(owner) or singular(owner))
    tail = rest[j:]
    if tail[:1] in (["and"], [","]):                          # "change my phone number and address"
        k, more = 1, []
        while k < len(tail) and tail[k] not in STOP_AFTER and tail[k] != ",":
            if tail[k] not in DETERMINERS and tail[k] != "and": more.append(tail[k])
            k += 1
        if more: also.append(" ".join(more))
    phrase = " ".join(obj)
    obj_name, fields = None, []
    subs = [" ".join(obj[st:st + size]) for size in range(min(3, len(obj)), 0, -1) for st in range(len(obj) - size, -1, -1)]
    if owner and context[0] in domain.entities and (fl := domain.field(phrase)) and context[0] in domain.fields[fl]:
        obj_name, fields = context.pop(0), [fl]          # "update a vet's specialties" = edit the vet's Specialties
    elif owner and context[0] in domain.entities and phrase and not domain.entity(phrase):
        obj_name, fields = context.pop(0), [phrase]      # "edit a product's name": the product is what changes
    for sub in ([] if obj_name else subs):               # the longest known entity in the object phrase
        if (e := domain.entity(sub)): obj_name = e; break
    if not obj_name and action in ("create", "update", "delete", None):
        for sub in subs:                                 # "change my phone number" = change the owner's Telephone
            if (fl := domain.field(sub)):
                fields.append(fl)
                ents = sorted(domain.fields[fl] - {""})
                if len(ents) == 1: obj_name = ents[0]
                break
    for a in also:
        if (fl := domain.field(a)): fields.append(fl)
    if not obj_name and obj:
        obj_name = singular(" ".join(obj[-2:])) if len(obj) > 1 and obj[-1] in ("number", "date", "name", "details", "type") \
            else singular(obj[0] if action == "notify" else obj[-1])
    # entities after a preposition: "for an owner", "of my pet", "before a visit"
    for k, w in enumerate(tail):
        if w in STOP_AFTER:
            for size in (2, 1):
                cand = " ".join(x for x in tail[k + 1:k + 1 + size + 1] if x not in DETERMINERS)
                cand = " ".join(cand.split()[:size])
                if cand and (e := domain.entity(cand)) and e != obj_name and e not in context:
                    context.append(e); break
    return {"action": action, "verb": verb, "object": obj_name or "", "phrase": phrase, "context": context,
            "fields": list(dict.fromkeys(fields))}


def _field_mentions(text: str, domain: Domain, action_part: str = "") -> list[str]:
    found, used = [], set()
    words = [w for w in _tokens(text) if w not in ",.;:"]
    for size in (3, 2, 1):
        for i in range(len(words) - size + 1):
            if any(k in used for k in range(i, i + size)): continue
            fl = domain.field(" ".join(words[i:i + size]))
            if fl:
                found.append(fl); used.update(range(i, i + size))
    # 'with a name, birth date and type' - fields the code may not know (yet)
    for m in re.finditer(r'\bwith (?:an? |the )?(.+?)(?:,? then\b|[.;]|$)', action_part, re.I):
        for part in re.split(r',\s*|\s+and\s+', m.group(1)):
            p = " ".join(w for w in part.lower().split() if w not in DETERMINERS)
            if p and len(p.split()) <= 3 and not domain.entity(p) and not re.search(r'\b(when|then|given|no|not)\b|\d', p):
                found.append(domain.field(p) or p)
    return list(dict.fromkeys(found))


def _subject(clause: str) -> str:
    """'the telephone has letters' -> 'telephone'"""
    m = re.match(r"\s*(?:the|a|an|my|its|their)?\s*([a-z' ]+?)\s+(?:is|are|has|have|was|contains?|field)\b", clause, re.I)
    return m.group(1).strip() if m else ""


def parse_criterion(text: str, n: int, intent: dict, domain: Domain) -> dict:
    t = " ".join(text.split())
    given = when = then = ""
    gwt = bool(m := GWT.match(t))
    if m:
        given, when, then = m.group("given"), m.group("when"), m.group("then")
    elif (m := WT.match(t)):
        when, then = m.group("when"), m.group("then")
        if t.lower().startswith("if"):                    # "If the description is missing(,) the visit is not saved"
            given, when = when, ""
    elif (m := re.match(r'^\s*if\s+(?P<a>.+?\b(?:is|are|has|have)\s+\S+)\s+(?P<b>(?:the|a|an|no|nothing)\b.+)$', t, re.I)):
        given, then = m.group("a"), m.group("b").rstrip(".")
    else:
        then = t.rstrip(".")
    neg = bool(NEG_THEN.search(then) or QUOTED.search(then) or NEG_GIVEN.search(f"{given} {when}"))
    fields = _field_mentions(t, domain, when or (t if not gwt else ""))
    messages = QUOTED.findall(then)
    rules = []
    if neg:
        cond = f"{given} {when}"
        for rx, kind, sentence in RULES:
            if rx.search(cond):
                fld = domain.field(_subject(given)) or _subject(given) or (fields[0] if fields else "")
                if fld:
                    rules.append({"field": fld, "kind": kind, "text": messages[0] if messages else sentence.format(f=fld.capitalize()),
                                  "criterion": n})
                break
    rewrite = None
    if not gwt:
        rewrite = gwt_rewrite(given, when, then, intent)
    return {"n": n, "text": t, "given": given.strip(" ,"), "when": when.strip(" ,"), "then": then.strip(" ,."),
            "kind": "negative" if neg else "happy", "gwt": gwt, "rewrite": rewrite, "fields": fields,
            "messages": messages, "rules": rules}


def an(word: str) -> str:
    return ("an " if re.match(r'[aeiou]', word or "", re.I) else "a ") + (word or "")


def _do(intent: dict) -> str:
    v, o = intent.get("verb") or "do", intent.get("object") or "it"
    return f"I {v} the {o}" if v not in ("receive", "see", "view", "find", "search") else f"I {v} {an(o) if o else ''}".strip()


def _situation(intent: dict) -> str:
    a, o = intent.get("action"), intent.get("object") or "record"
    ctx = intent.get("context") or []
    if a == "create": return f"the {ctx[0]}'s page is open" if ctx else f"the new-{o} form is open"
    if a in ("update", "delete", "view"): return f"an existing {o}"
    if a == "search": return f"several {o}s exist"
    return "<the starting situation>"


def gwt_rewrite(given: str, when: str, then: str, intent: dict) -> str:
    g = given or _situation(intent)
    w = when or _do(intent)
    th = then or "<the result the user can see>"
    th = re.sub(r'^(?:it|this|the system)\s+should\s+', '', th, flags=re.I)
    th = re.sub(r'\b(should|must|shall|will) be\b', 'is', th)
    th = re.sub(r'\b(should|must|shall)\s+', '', th)
    th = th[:1].lower() + th[1:]
    from ..stories.standards import VAGUE, _has
    if _has(VAGUE, th):
        th += " [make this measurable - e.g. 'within 2 seconds', a message, or a visible state]"
    return f"Given {g}, when {w}, then {th}."


def understand(story: dict, domain: Domain | None = None) -> dict:
    domain = domain or Domain()
    goal = story.get("goal") or story.get("title") or ""
    intent = parse_goal(goal, domain)
    scenarios = [parse_criterion(c, i, intent, domain) for i, c in enumerate([c for c in story.get("criteria", []) if c.strip()], 1)]
    fields = list(dict.fromkeys(intent["fields"] + [f for s in scenarios for f in s["fields"]]))
    entities = list(dict.fromkeys([x for x in [intent["object"], *intent["context"]] if x] +
                                  [e for g in _ngrams(" ".join([goal, *story.get("criteria", [])]), 2)
                                   if (e := domain.entity(g))]))
    rules = [r for s in scenarios for r in s["rules"]]
    return {"engine": "built-in", "actor": (story.get("role") or "").strip(), "intent": intent, "entities": entities,
            "fields": fields, "scenarios": scenarios, "rules": rules,
            "benefit": (story.get("benefit") or "").strip(),
            "questions": questions(intent, fields, scenarios, rules, story)}


def questions(intent, fields, scenarios, rules, story) -> list[dict]:
    """What a tester would ask the BA before building - open points, not errors."""
    q, a, o = [], intent.get("action"), intent.get("object") or "it"
    ruled = {(key(r["field"]), r["kind"]) for r in rules}
    data_fields = [f for f in fields if f.lower() not in ("id",)]
    if a in ("create", "update"):
        for f in data_fields[:4]:
            if (key(f), "required") not in ruled:
                q.append({"about": f, "text": f"Is '{f}' required? What should happen when it is empty?"})
            if DATE_WORDS.search(f) and not any(key(r["field"]) == key(f) and re.search("future|past", r["kind"]) for r in rules):
                q.append({"about": f, "text": f"Can '{f}' be in the future or in the past?"})
    if a == "delete":
        txt = " ".join(s["text"] for s in scenarios).lower()
        if "confirm" not in txt:
            q.append({"about": o, "text": f"Is the user asked to confirm before the {o} is removed?"})
        q.append({"about": o, "text": f"What happens to the records linked to the {o} (history, visits, orders…)?"})
    if a in ("update", "delete", "view") and not any("exist" in s["text"].lower() or "not found" in s["text"].lower() for s in scenarios):
        q.append({"about": o, "text": f"What does the user see if the {o} was already removed by someone else?"})
    if a == "search" and not any(re.search(r"\b(no match|nothing|empty|no results?|none)\b", s["text"], re.I) for s in scenarios):
        q.append({"about": o, "text": "What is shown when nothing matches the search?"})
    if a == "notify" and not any(s["kind"] == "negative" for s in scenarios):
        q.append({"about": o, "text": "What happens if the message cannot be sent (no contact details, provider down)?"})
    role = (story.get("role") or "").strip()
    if role and a in ("create", "update", "delete", "approve") and not re.search(r"\bonly\b", " ".join(s["text"] for s in scenarios), re.I):
        q.append({"about": "permissions", "text": f"Can other roles do this too, or only {an(role)}?"})
    return q[:6]
