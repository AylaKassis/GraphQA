"""Standards check for user stories - the Definition of Ready, made visible while the BA writes.

Every finding says what is wrong, WHY it matters, and how to fix it. Levels:
  error    the story is not ready (cannot be built or tested as written)
  warning  it can go ahead, but expect questions or rework
  tip      good practice
Sources: the user-story template (role / goal / benefit), INVEST (Independent, Negotiable, Valuable,
Estimable, Small, Testable), and testable acceptance criteria (Given / When / Then).
Teams can switch rules off or extend the word lists in graphqa.yml (stories.rules).
"""
from __future__ import annotations

import re

VAGUE = ["fast", "quick", "quickly", "easy", "easily", "user-friendly", "user friendly", "simple", "intuitive",
         "efficient", "flexible", "appropriate", "appropriately", "adequate", "as soon as possible", "asap", "etc",
         "and so on", "some", "several", "many", "various", "nice", "better", "improve", "optimal", "seamless",
         "robust", "tbd", "to be defined", "should be able", "normally", "usually", "if possible"]
UI_WORDS = ["click", "button", "dropdown", "drop-down", "checkbox", "popup", "pop-up", "modal", "tab ", "menu",
            "database", "table ", "api", "endpoint", "json", "sql", "column"]
GENERIC_ROLES = {"user", "users", "a user", "customer", "person", "someone", "system", "the system", "admin"}
UNHAPPY = re.compile(r"\b(invalid|error|fail|fails|failed|cannot|can't|not|no|without|unavailable|timeout|not allowed|empty|missing|wrong|reject|denied|"
                     r"unauthori[sz]ed|duplicate|already exists|too long|exceed|negative|future|past)\b", re.I)
SCREEN_WORDS = re.compile(r"\b(screen|page|form|list|view|dashboard|dialog|field|enter|fill|select|choose|see|display)\b", re.I)
GWT = re.compile(r"^\s*given\b.+\bwhen\b.+\bthen\b", re.I | re.S)


def _has(words, text):
    t = f" {text.lower()} "
    return [w for w in words if re.search(r'(?<![\w-])' + re.escape(w.strip()) + r'(?![\w-])', t)]


def check(story: dict, rules: dict | None = None) -> dict:
    rules = rules or {}
    off = set(rules.get("disable", []))
    vague = VAGUE + list(rules.get("vague_words", []))
    f = []

    def add(code, level, title, why, fix):
        if code not in off:
            f.append({"code": code, "level": level, "title": title, "why": why, "fix": fix})

    role, goal, benefit = ((story.get(k, "") or "").strip() for k in ("role", "goal", "benefit"))
    criteria = [c for c in story.get("criteria", []) if c.strip()]

    # ---- the story statement
    if not story.get("title", "").strip():
        add("S0", "error", "No title", "A short title is how people find and talk about the story.",
            "Name the outcome in a few words, e.g. 'Register a new pet'.")
    elif len(story["title"].split()) > 10:
        add("S0b", "tip", "Long title", "Long titles are hard to scan on a board.", "Keep it under 10 words.")
    if not role or not goal:
        add("S1", "error", "Not in the user-story form",
            "'As a <role>, I want <goal>, so that <benefit>' says who needs what, and why - the three things a team must know.",
            "Fill in the role and the goal.")
    if role and role.lower() in GENERIC_ROLES:
        add("S2", "warning", f"Generic role: '{role}'",
            "Different users need different things; 'user' hides who the story is for and what matters to them.",
            "Name the real persona, e.g. 'receptionist', 'veterinarian', 'clinic manager'.")
    if goal and not benefit:
        add("S3", "warning", "No business value ('so that…')",
            "Without the reason, the team cannot judge priority or find a simpler way to the same value (INVEST: Valuable).",
            "Add what the user or the business gains, e.g. 'so that the vet sees the pet's history'.")
    if goal and (ui := _has(UI_WORDS, goal)):
        add("S4", "warning", f"Describes the solution, not the need ({', '.join(ui)})",
            "A story should leave the design open (INVEST: Negotiable); screens and buttons belong in the wireframe.",
            "Say what the user wants to achieve; move the UI details to the wireframe or the notes.")
    if goal and re.search(r'\b(and|or)\b\s+(?:to\s+)?\w+', goal) and len(re.findall(r'\b(and|or)\b', goal)) >= 1 and \
            len(re.findall(r'\b(add|create|edit|update|delete|remove|view|see|search|find|export|import|send|approve|book|cancel|register|pay)\b', goal, re.I)) >= 2:
        add("S5", "warning", "Two goals in one story",
            "Stories that do two things are harder to estimate, test and deliver (INVEST: Small).",
            "Split it into one story per goal.")
    if (vs := _has(vague, " ".join([goal, benefit]))):
        add("S6", "warning", f"Vague words: {', '.join(sorted(set(vs)))}",
            "Words like these mean different things to different people, so they cannot be tested.",
            "Replace them with something measurable or observable.")

    # ---- acceptance criteria
    if not criteria:
        add("A1", "error", "No acceptance criteria",
            "Acceptance criteria are how everyone agrees the story is done - and what the tester checks (INVEST: Testable).",
            "Add at least one 'Given … when … then …'.")
    not_gwt = [i for i, c in enumerate(criteria, 1) if not GWT.search(c)]
    if not_gwt:
        add("A2", "warning", f"Criteria not in Given / When / Then: #{', #'.join(map(str, not_gwt))}",
            "Given / When / Then states the starting situation, the action and the observable result - which makes it testable "
            "and easy to turn into a test case.",
            "Rewrite as: Given <situation>, when <action>, then <result the user can see>.")
    for i, c in enumerate(criteria, 1):
        if (vs := _has(vague, c)):
            add(f"A3.{i}", "warning", f"Criterion #{i} is vague ({', '.join(sorted(set(vs)))})",
                "A tester cannot decide pass or fail on a vague result.", "Use a number, a message, or a visible state.")
    from ..ai.understand import Domain, parse_criterion       # the engine also knows "letters -> 'must be numeric'"
    if criteria and not any(UNHAPPY.search(c) or parse_criterion(c, i, {}, Domain())["kind"] == "negative"
                            for i, c in enumerate(criteria, 1)):
        add("A4", "warning", "Only the happy path",
            "Most production bugs come from invalid input and failures (missing field, wrong date, server error).",
            "Add at least one criterion for what happens when something is wrong.")
    dup = {c.lower() for c in criteria if [x.lower() for x in criteria].count(c.lower()) > 1}
    if dup:
        add("A5", "tip", "Duplicate criteria", "Repeated criteria add noise to test planning.", "Remove the duplicates.")
    if len(criteria) > 8:
        add("A6", "tip", f"{len(criteria)} acceptance criteria",
            "Many criteria usually means the story is too big to finish in one sprint (INVEST: Small).", "Consider splitting it.")

    # ---- planning information
    if not story.get("value"):
        add("M1", "warning", "Business value not set",
            "Value is what testers and project managers use to decide what to test and release first.", "Set high, medium or low.")
    if not story.get("priority"):
        add("M2", "tip", "Priority not set", "Priority (MoSCoW) helps plan the release.", "Set must, should, could or won't.")
    est = story.get("estimate")
    if isinstance(est, (int, float)) and est > 13:
        add("M3", "warning", f"Estimate {est} is large", "Large stories hide risk and rarely finish in a sprint (INVEST: Small).",
            "Split it so each part is 8 points or less.")
    if not story.get("wireframes") and SCREEN_WORDS.search(" ".join([goal] + criteria)):
        add("M4", "tip", "No wireframe",
            "The story involves a screen; a sketch avoids most 'that is not what I meant' discussions.", "Upload a wireframe.")

    errors = sum(1 for x in f if x["level"] == "error")
    warnings = sum(1 for x in f if x["level"] == "warning")
    score = max(0, 100 - 25 * errors - 8 * warnings - 2 * sum(1 for x in f if x["level"] == "tip"))
    return {"ready": errors == 0 and warnings <= int(rules.get("max_warnings", 1)), "score": score,
            "errors": errors, "warnings": warnings, "findings": f}
