"""The built-in vocabulary of the understanding engine: business verbs, common synonyms, word forms.

Small on purpose - it ships inside GraphQA, needs no download and no model. The project teaches it the rest:
entity and field names come from the code (journeys, forms, API paths), and a team can add its own words
in graphqa.yml:

    ai:
      synonyms:
        patient: pet          # our users say 'patient', the code says 'pet'
        mobile: telephone
"""
from __future__ import annotations

import re

# canonical action -> verbs people use for it in stories
ACTIONS = {
    "create": {"add", "create", "register", "enter", "record", "book", "submit", "insert", "schedule",
               "sign up", "enrol", "enroll", "onboard", "capture", "raise", "file", "make", "plan"},
    "update": {"edit", "update", "change", "modify", "correct", "rename", "amend", "replace", "set", "adjust",
               "reschedule", "move", "fix", "maintain", "manage"},
    "delete": {"delete", "remove", "cancel", "archive", "discard", "deactivate", "drop", "retire", "close", "withdraw"},
    "view": {"see", "view", "open", "display", "show", "read", "check", "review", "know", "look"},
    "search": {"find", "search", "filter", "look up", "lookup", "browse", "locate", "query", "list"},
    "notify": {"receive", "notify", "remind", "alert", "send", "email", "message", "sms", "get notified"},
    "approve": {"approve", "accept", "confirm", "authorise", "authorize", "sign off", "validate"},
    "reject": {"reject", "decline", "deny", "refuse"},
    "pay": {"pay", "charge", "refund", "invoice", "bill", "purchase", "buy", "checkout", "order"},
    "export": {"export", "download", "print", "share"},
    "import": {"import", "upload", "attach", "load"},
    "login": {"log in", "login", "sign in", "authenticate", "log out", "logout", "sign out"},
    "assign": {"assign", "allocate", "transfer", "link", "unlink"},
}
# how a journey's verb (from the HTTP method) reads as an action
JOURNEY_ACTION = {"Add": "create", "Edit": "update", "Update": "update", "Delete": "delete"}
ACTION_METHODS = {"create": ("POST",), "update": ("PUT", "PATCH"), "delete": ("DELETE",), "view": ("GET",), "search": ("GET",)}

# words that mean the same thing in most business software (both ways)
SYNONYMS = [
    {"telephone", "phone", "phone number", "telephone number", "mobile", "mobile number", "tel", "contact number"},
    {"email", "e-mail", "email address", "mail"},
    {"birth date", "date of birth", "birthdate", "dob", "birthday"},
    {"last name", "surname", "family name"},
    {"first name", "given name", "forename"},
    {"address", "street", "street address"},
    {"description", "details", "reason", "comment"},
    {"specialty", "speciality", "specialization", "specialisation", "skill"},
    {"type", "kind", "category"},
    {"customer", "client"},
    {"date", "day"},
    {"quantity", "qty", "amount"},
    {"product", "item", "article"},
    {"user", "account"},
    {"id", "identifier", "number"},
]

DETERMINERS = {"a", "an", "the", "my", "our", "their", "his", "her", "its", "your", "this", "that", "these", "those",
               "new", "existing", "all", "each", "every", "any", "some", "one", "another", "current", "own"}
STOP_AFTER = {"for", "to", "of", "in", "with", "from", "on", "by", "at", "who", "which", "that", "so", "when", "before",
              "after", "if", "via", "using", "without", "within", "into", "as", "about", "per", "they", "it", "where"}
MODALS = {"be", "able", "can", "could", "to", "quickly", "easily", "also", "always", "please", "just", "only", "then"}

IRREGULAR = {"children": "child", "people": "person", "men": "man", "women": "woman", "data": "data", "status": "status",
             "address": "address", "addresses": "address", "analyses": "analysis", "news": "news", "series": "series",
             "species": "species", "specialties": "specialty", "categories": "category", "class": "class"}
VERB_FORMS = {"made": "make", "sent": "send", "paid": "pay", "set": "set", "got": "get", "saw": "see", "seen": "see",
              "booked": "book", "added": "add", "removed": "remove", "changed": "change", "updated": "update",
              "deleted": "delete", "created": "create", "registered": "register", "saved": "save", "found": "find"}


def singular(word: str) -> str:
    w = word.lower().strip()
    if " " in w:
        head, last = w.rsplit(" ", 1)
        return f"{head} {singular(last)}"
    if w.endswith("'s"): w = w[:-2]
    if w in IRREGULAR: return IRREGULAR[w]
    if len(w) <= 3 or w.endswith(("ss", "us", "is")): return w
    if w.endswith("ies"): return w[:-3] + "y"
    if w.endswith(("ches", "shes", "xes", "sses", "zes")): return w[:-2]
    if w.endswith("s"): return w[:-1]
    return w


def verb_base(word: str) -> str:
    w = word.lower()
    if w in VERB_FORMS: return VERB_FORMS[w]
    for verbs in ACTIONS.values():
        if w in verbs: return w
    for suffix, repl in (("ing", ""), ("ing", "e"), ("ed", ""), ("ed", "e"), ("es", ""), ("s", "")):
        if w.endswith(suffix) and (base := w[: -len(suffix)] + repl) and any(base in v for v in ACTIONS.values()):
            return base
    return w


def action_of(verb: str) -> str | None:
    v = verb_base(verb)
    for action, verbs in ACTIONS.items():
        if v in verbs: return action
    return None


def key(text: str) -> str:
    """Compare names the way people mean them: 'Birth Date' == 'birthDate' == 'birth_date' == 'birth-dates'."""
    t = re.sub(r'(?<=[a-z])(?=[A-Z])', ' ', text or "")
    t = re.sub(r"[^a-z0-9 ]+", " ", t.lower()).strip()
    return singular(" ".join(t.split())).replace(" ", "")


class Thesaurus:
    """Synonym groups: the built-in ones + the team's (graphqa.yml ai.synonyms)."""

    def __init__(self, extra: dict | None = None):
        self.group: dict[str, int] = {}
        groups = [set(g) for g in SYNONYMS]
        for a, b in (extra or {}).items():
            for bb in (b if isinstance(b, list) else [b]):
                groups.append({str(a), str(bb)})
        for i, g in enumerate(groups):
            ids = {self.group[key(w)] for w in g if key(w) in self.group}
            gid = min(ids) if ids else i + 1000
            for w in g: self.group[key(w)] = gid
            for k, v in list(self.group.items()):       # merge groups that now share a word
                if v in ids: self.group[k] = gid

    def same(self, a: str, b: str) -> bool:
        ka, kb = key(a), key(b)
        if not ka or not kb: return False
        return ka == kb or (ka in self.group and self.group.get(ka) == self.group.get(kb))
