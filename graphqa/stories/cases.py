"""Test cases from acceptance criteria - one per criterion, run along the journey that fulfils the story.

    US-1 AC2 - Name is required                            (negative)
      1. From the menu: click 'Find owners' -> /owners …    (the journey's navigation, from the code)
      2. Make sure: the name is empty                        (Given)
      3. I save                                              (When)
      Expected: I see "Name is required" and nothing is saved          (Then)
                No request POST /petclinic/api/owners/{ownerId}/pets is sent   (from the code)

The id is stable per story and criterion, so a tester's review and results survive re-analysis and re-import.
Cases carry the story, its business value and the journey - which is what testers and project managers sort by.
"""
from __future__ import annotations

import hashlib


def _id(*parts) -> str:
    return "TC-" + hashlib.sha1("|".join(parts).encode()).hexdigest()[:8].upper()


def from_story(story: dict, u: dict, flow: dict | None) -> list[dict]:
    out = []
    goal = (flow or {}).get("goal", {})
    writes = [r for r in goal.get("requests", []) if not r.startswith("GET")]
    nav = [f"On {s['screen']}: {s['do']}" + (f" (-> {s['then']})" if s.get("then") else "") for s in (flow or {}).get("steps", [])]
    for sc in u["scenarios"]:
        steps = list(nav)
        if goal.get("screen"):
            steps.append(f"On {goal['screen']}")
        if sc["given"]: steps.append(f"Make sure: {sc['given']}")
        if sc["when"]: steps.append(sc["when"][:1].upper() + sc["when"][1:])
        elif goal.get("do"): steps.append(goal["do"][:1].upper() + goal["do"][1:])
        expected = [sc["then"][:1].upper() + sc["then"][1:]] if sc["then"] else []
        if flow and writes:
            if sc["kind"] == "happy":
                expected += [f"Request {r} is sent and succeeds" for r in writes]
            elif any(w in sc["then"].lower() for w in ("not saved", "nothing is saved", "message", "see", "error", "required")):
                expected += [f"No request {r} is sent" for r in writes]
        short = sc["rules"][0]["text"] if sc["rules"] else (sc["then"] or sc["text"])[:70]
        out.append({
            "id": _id(story["id"], "AC", str(sc["n"])),
            "title": f"{story['id']} AC{sc['n']}: {short}",
            "kind": "positive" if sc["kind"] == "happy" else "negative",
            "screens": [goal["screen"]] if goal.get("screen") else [],
            "component": (flow or {}).get("component", ""),
            "steps": steps, "expected": expected or ["<the expected result>"],
            "endpoints": sorted(set(goal.get("requests", []))),
            "evidence": {"story": f"{story['id']} - {story.get('title', '')}", "criterion": sc["text"],
                         "journey": f"{flow['id']} {flow['name']}" if flow else "(no journey linked yet)",
                         "code": (flow or {}).get("code_view", [])},
            "automated_tests": (flow or {}).get("tests", []),
            "story": story["id"], "criterion": sc["n"], "journey": (flow or {}).get("id"),
            "value": story.get("value"), "priority": story.get("priority"),
            "source": "story",
        })
    return out
