"""Which journeys in the code probably fulfil a story? - deterministic first step (no AI).

A story says WHAT the user does to WHICH thing: "register a new pet for an owner".
A journey ends in an action on an entity: "Add pet for owner" (POST .../owners/{id}/pets).
We compare the action (register ~ add/create, change ~ edit, remove ~ delete...), the entities
(pet, owner), and the fields the criteria mention (name, birth date) with the fields the journey fills.
The result is a suggestion with its reasons; a person confirms it.
"""
from __future__ import annotations

import re

ACTIONS = {
    "Add": {"add", "create", "register", "new", "enter", "record", "book", "submit", "save", "sign", "open", "schedule", "insert"},
    "Edit": {"edit", "update", "change", "modify", "correct", "rename", "amend", "replace"},
    "Update": {"edit", "update", "change", "modify", "set"},
    "Delete": {"delete", "remove", "cancel", "archive", "discard", "deactivate", "drop"},
}


def _words(text: str) -> set[str]:
    out = set()
    for w in re.findall(r"[a-z]+", text.lower()):
        out.add(w)
        if w.endswith("ies"): out.add(w[:-3] + "y")
        elif w.endswith("s") and len(w) > 3: out.add(w[:-1])
    return out


def suggest(story: dict, flows: list[dict], top: int = 3) -> list[dict]:
    goal_words = _words(story.get("goal", "") + " " + story.get("title", ""))
    all_words = goal_words | _words(" ".join(story.get("criteria", [])))
    out = []
    for f in flows:
        verb = f["name"].split(" ")[0]
        reasons, score = [], 0.0
        if not goal_words & ACTIONS.get(verb, set()):
            continue                      # the story must want to DO what the journey does, not just mention the same thing
        score += 2; reasons.append(f"action: '{', '.join(sorted(goal_words & ACTIONS[verb]))}' ~ {verb.lower()}")
        ents = [e for e in f["entities"] if e in goal_words or e.replace(" ", "") in goal_words]
        if f["entities"] and f["entities"][0] in goal_words:
            score += 3; reasons.append(f"about '{f['entities'][0]}'")
        elif ents:
            score += 1
        if len(f["entities"]) > 1 and f["entities"][1] in all_words:
            score += 1; reasons.append(f"for '{f['entities'][1]}'")
        fields = [x for x in f["goal"].get("fields", []) if _words(x) and _words(x) <= all_words]
        if fields:
            score += min(2, 0.5 * len(fields)); reasons.append("fields: " + ", ".join(fields))
        if score >= 4:
            out.append({"flow": f["id"], "name": f["name"], "score": round(score, 1), "reasons": reasons,
                        "confidence": "high" if score >= 6 else "medium"})
    out.sort(key=lambda x: -x["score"])
    return [x for x in out if x["score"] >= out[0]["score"] - 1.5][:top] if out else []   # hide much weaker guesses
