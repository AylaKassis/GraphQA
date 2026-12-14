"""User stories as Markdown files - one per story, in the project's stories/ folder, ready for git.

    ---
    id: US-12
    title: Register a new pet
    value: high                  # business value: high | medium | low
    priority: must               # MoSCoW: must | should | could | wont
    status: draft                # draft | ready | in progress | done | archived
    wireframes: [US-12-add-pet.png]
    ref: AB#1234                 # id in the tool the story came from (Azure Boards, Jira, a sheet) - set by import
    journeys: [FL-8836EB]        # journeys in the code confirmed to fulfil this story
    ---
    As a receptionist, I want to register a new pet for an owner,
    so that the vet can see the pet's medical history.

    ## Acceptance criteria
    1. Given an owner's page is open, when I save a pet with a name, birth date and type,
       then the pet appears in the owner's list of pets.
    2. Given the birth date is in the future, when I save, then I see "Birth date cannot be in the future".

    ## Notes
    Free text.
"""
from __future__ import annotations

import re
from pathlib import Path

import yaml

FIELDS = ("id", "title", "value", "priority", "status", "estimate", "ref", "source", "wireframes", "journeys")
STORY = re.compile(r'^\s*As an?\s+(?P<role>.+?),?\s+I\s+(?:want|need|would like)\s+(?:to\s+)?(?P<goal>.+?)'
                   r'(?:,?\s+so\s+that\s+(?P<benefit>.+?))?\s*\.?\s*$', re.I | re.S)


def slug(text: str) -> str:
    return re.sub(r'[^a-z0-9]+', '-', text.lower()).strip("-")[:40] or "story"


def parse(text: str) -> dict:
    meta, body = {}, text
    m = re.match(r'^---\s*\n(.*?)\n---\s*\n?(.*)$', text, re.S)
    if m:
        meta = yaml.safe_load(m.group(1)) or {}
        body = m.group(2)
    parts = re.split(r'^##\s+', body, flags=re.M)
    statement = parts[0].strip()
    sections = {p.split("\n", 1)[0].strip().lower(): (p.split("\n", 1)[1] if "\n" in p else "").strip() for p in parts[1:]}
    ac_text = sections.get("acceptance criteria", "")
    criteria = [re.sub(r'\s+', " ", c).strip() for c in re.split(r'^\s*(?:\d+[.)]|[-*])\s+', ac_text, flags=re.M) if c.strip()]
    s = STORY.match(" ".join(statement.split()))
    return {**{k: meta.get(k) for k in FIELDS}, "id": str(meta.get("id") or ""),
            "wireframes": list(meta.get("wireframes") or []), "journeys": list(meta.get("journeys") or []),
            "role": s.group("role").strip() if s else "", "goal": s.group("goal").strip() if s else "",
            "benefit": (s.group("benefit") or "").strip() if s else "", "statement": statement,
            "criteria": criteria, "notes": sections.get("notes", "")}


def render(story: dict) -> str:
    meta = {k: story.get(k) for k in FIELDS if story.get(k) not in (None, "", [])}
    statement = story.get("statement") or ""
    if story.get("role") or story.get("goal"):
        statement = f"As a {story.get('role', '').strip()}, I want to {story.get('goal', '').strip()}"
        statement += f", so that {story['benefit'].strip()}." if story.get("benefit") else "."
        statement = re.sub(r'^As a ([aeiou])', r'As an \1', statement, flags=re.I)
        statement = statement.replace("I want to to ", "I want to ")
    out = ["---", yaml.safe_dump(meta, sort_keys=False, allow_unicode=True).strip(), "---", statement, "",
           "## Acceptance criteria"]
    out += [f"{i}. {c.strip()}" for i, c in enumerate([c for c in story.get("criteria", []) if c.strip()], 1)] or [""]
    if story.get("notes", "").strip():
        out += ["", "## Notes", story["notes"].strip()]
    return "\n".join(out) + "\n"


class StoryFiles:
    def __init__(self, folder: Path):
        self.dir = Path(folder)
        self.wire_dir = self.dir / "wireframes"

    def _files(self):
        return sorted(self.dir.glob("*.md")) if self.dir.exists() else []

    def all(self) -> list[dict]:
        out = []
        for f in self._files():
            s = parse(f.read_text(encoding="utf-8"))
            s["file"] = f.name
            out.append(s)
        return sorted(out, key=lambda s: _id_key(s["id"]))

    def get(self, sid: str) -> dict | None:
        return next((s for s in self.all() if s["id"] == sid), None)

    def next_id(self) -> str:
        nums = [int(m.group(1)) for s in self.all() if (m := re.match(r'US-(\d+)$', s["id"]))]
        return f"US-{max(nums, default=0) + 1}"

    def save(self, story: dict) -> dict:
        self.dir.mkdir(parents=True, exist_ok=True)
        story = {**story, "id": story.get("id") or self.next_id()}
        old = self.get(story["id"])
        name = old["file"] if old else f"{story['id']}-{slug(story.get('title') or story.get('goal') or 'story')}.md"
        (self.dir / name).write_text(render(story), encoding="utf-8")
        return {**self.get(story["id"]), "file": name}

    def add_wireframe(self, sid: str, filename: str, data: bytes) -> str:
        self.wire_dir.mkdir(parents=True, exist_ok=True)
        base, ext = Path(filename).stem, Path(filename).suffix.lower()
        base = re.sub(r'^' + re.escape(sid) + r'[-_ ]*', '', base, flags=re.I) or "wireframe"    # no US-1-us-1-...
        name = f"{sid}-{slug(base)}{ext}"
        n = 2
        while (self.wire_dir / name).exists():
            name = f"{sid}-{slug(base)}-{n}{ext}"; n += 1
        (self.wire_dir / name).write_bytes(data)
        return name


def _id_key(sid: str):
    m = re.match(r'([A-Za-z]+)-(\d+)$', sid or "")
    return (m.group(1), int(m.group(2))) if m else (sid or "", 0)
