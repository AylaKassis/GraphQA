"""Which journeys in the code fulfil a story - and where do the story and the code disagree?

Built on what the understanding engine read in the story (graphqa.ai.understand):
  the ACTION must match the journey's goal (register ~ add, change ~ edit, remove ~ delete),
  the OBJECT should be the journey's entity (or the field of it: "change my phone number" -> Edit owner),
  the CONTEXT ("for an owner") and the FIELDS of the criteria count as extra evidence.
Each suggestion lists its reasons; a person confirms it. For a confirmed or strong match, `gaps` compares the
story with the screen: fields the story needs that the form does not have, and form fields the story never mentions.
"""
from __future__ import annotations

from ..ai.lexicon import JOURNEY_ACTION, key
from ..ai.understand import Domain, understand


def suggest(story: dict, flows: list[dict], top: int = 3, domain: Domain | None = None, u: dict | None = None) -> list[dict]:
    domain = domain or Domain.from_flows(flows)
    u = u or understand(story, domain)
    it = u["intent"]
    th = domain.thesaurus
    out = []
    for f in flows:
        verb = f["name"].split(" ")[0]
        if JOURNEY_ACTION.get(verb) != it["action"]:
            continue                      # the story must want to DO what the journey does, not just mention the same thing
        reasons, score = [f"action: '{it['verb']}' ~ {verb.lower()}"], 2.0
        ents = f.get("entities", [])
        if ents and it["object"] and th.same(ents[0], it["object"]):
            score += 3; reasons.append(f"about '{ents[0]}'")
        elif ents and any(th.same(ents[0], e) for e in u["entities"]):
            score += 1
        if len(ents) > 1 and any(th.same(ents[1], c) for c in it["context"] + u["entities"]):
            score += 1; reasons.append(f"for '{ents[1]}'")
        form = f["goal"].get("fields", [])
        same = [x for x in form if any(th.same(x, y) for y in u["fields"])]
        if same:
            score += min(2, 0.5 * len(same)); reasons.append("fields: " + ", ".join(same))
        if score >= 4:
            out.append({"flow": f["id"], "name": f["name"], "score": round(score, 1), "reasons": reasons,
                        "confidence": "high" if score >= 6 else "medium"})
    out.sort(key=lambda x: -x["score"])
    return [x for x in out if x["score"] >= out[0]["score"] - 1.5][:top] if out else []   # hide much weaker guesses


def gaps(u: dict, flow: dict, domain: Domain) -> list[dict]:
    """Where the story and the screen in the code disagree - questions for the BA, checks for the tester."""
    th = domain.thesaurus
    form = flow["goal"].get("fields", [])
    out = []
    for fl in u["fields"]:
        if form and not any(th.same(fl, x) for x in form) and not domain.entity(fl):
            out.append({"kind": "missing in code", "field": fl,
                        "text": f"The story needs '{fl}', but the {flow['name']} form has no such field."})
    for x in form:
        if not any(th.same(x, fl) for fl in u["fields"]):
            out.append({"kind": "not in story", "field": x,
                        "text": f"The form also asks for '{x}' - the story does not say if it is required or what is valid."})
    ruled = {key(r["field"]) for r in u["rules"]}
    if form and u["intent"]["action"] in ("create", "update") and not ruled:
        out.append({"kind": "no validation", "field": "",
                    "text": "No criterion says what happens with invalid input on this form."})
    return out
