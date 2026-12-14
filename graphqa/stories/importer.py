"""Import user stories from a CSV or Excel export - Azure Boards, Jira, or any sheet a team keeps.

    rows  = read_table("backlog.xlsx")          # list of {column: value}
    plan  = plan_import(rows, existing)         # what will be created / updated / skipped, with the column mapping
    apply_import(plan, story_files)             # writes the Markdown files

Columns are recognised by name (see COLUMNS); a team can override the mapping. A row becomes a story:
  - the statement "As a … I want … so that …" is found in the description (HTML from Azure is cleaned);
  - acceptance criteria come from their own column, or from an "Acceptance criteria" part of the description,
    split into one criterion per Given/When/Then block, numbered line or bullet;
  - priority, business value, story points and state are mapped to GraphQA's fields;
  - the external id (Azure ID, Jira key) is kept as `ref`, so importing the same export again UPDATES
    those stories - the wireframes, confirmed journeys and notes added in GraphQA are kept.
Nothing is sent anywhere: the file is read on this machine.
"""
from __future__ import annotations

import csv
import html
import io
import re
from pathlib import Path

from .files import STORY

# field -> column names seen in exports (lower case, compared without spaces/punctuation)
COLUMNS = {
    "ref": ["id", "key", "issue key", "work item id", "story id", "ticket", "reference", "ref", "issue id"],
    "type": ["work item type", "issue type", "type"],
    "title": ["title", "summary", "name", "story", "story title", "user story title", "feature"],
    "statement": ["description", "user story", "story description", "statement", "details", "narrative"],
    "role": ["as a", "role", "persona", "actor", "user role"],
    "goal": ["i want", "i want to", "goal", "want", "need"],
    "benefit": ["so that", "benefit", "value statement", "reason", "why"],
    "criteria": ["acceptance criteria", "acceptance criterion", "ac", "criteria", "custom field (acceptance criteria)",
                 "microsoft.vsts.common.acceptancecriteria", "conditions of satisfaction"],
    "priority": ["priority", "moscow", "importance"],
    "value": ["business value", "value", "custom field (business value)", "microsoft.vsts.common.businessvalue"],
    "estimate": ["story points", "points", "estimate", "effort", "custom field (story points)", "size",
                 "microsoft.vsts.scheduling.storypoints", "story point estimate"],
    "status": ["state", "status"],
    "notes": ["notes", "comments", "comment", "remarks"],
}
STORY_TYPES = {"user story", "story", "product backlog item", "requirement", "feature request", ""}

PRIORITY = {"1": "must", "2": "should", "3": "could", "4": "wont",
            "highest": "must", "critical": "must", "blocker": "must", "high": "must", "must": "must", "must have": "must",
            "medium": "should", "normal": "should", "major": "should", "should": "should", "should have": "should",
            "low": "could", "minor": "could", "could": "could", "could have": "could",
            "lowest": "wont", "trivial": "wont", "wont": "wont", "won't": "wont", "won't have": "wont"}
STATUS = {"new": "draft", "to do": "draft", "todo": "draft", "open": "draft", "backlog": "draft", "proposed": "draft",
          "draft": "draft", "approved": "ready", "ready": "ready", "committed": "ready", "selected for development": "ready",
          "active": "in progress", "in progress": "in progress", "doing": "in progress", "in review": "in progress",
          "resolved": "done", "closed": "done", "done": "done", "removed": "archived", "archived": "archived"}


def _key(s: str) -> str:
    return re.sub(r'[^a-z0-9]', '', str(s).lower())


# ------------------------------------------------------------------ reading files

def read_table(source, filename: str | None = None) -> list[dict]:
    """Rows of a .csv / .tsv / .xlsx / .xlsm file (path or bytes) as dicts. The header row is found automatically."""
    name = (filename or str(source)).lower()
    data = source if isinstance(source, (bytes, bytearray)) else Path(source).read_bytes()
    if name.endswith((".xlsx", ".xlsm")):
        grid = _xlsx_rows(data)
    elif name.endswith((".csv", ".tsv", ".txt")):
        grid = _csv_rows(data)
    else:
        raise ValueError("Use a .csv, .tsv or .xlsx file")
    return _to_dicts(grid)


def _csv_rows(data: bytes) -> list[list[str]]:
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            text = data.decode(enc); break
        except UnicodeDecodeError:
            continue
    try:
        dialect = csv.Sniffer().sniff(text[:5000], delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    return [row for row in csv.reader(io.StringIO(text), dialect)]


def _xlsx_rows(data: bytes) -> list[list[str]]:
    from openpyxl import load_workbook
    wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    best, best_hits = [], -1
    for ws in wb.worksheets:                         # pick the sheet that looks most like a backlog
        rows = [["" if v is None else (str(int(v)) if isinstance(v, float) and v.is_integer() else str(v)) for v in r]
                for r in ws.iter_rows(values_only=True)]
        hits = max((sum(1 for c in r if _field_of(c)) for r in rows[:15]), default=0)
        if hits > best_hits:
            best, best_hits = rows, hits
    wb.close()
    return best


def _field_of(header: str) -> str | None:
    k = _key(header)
    if not k: return None
    for field, names in COLUMNS.items():
        if k in {_key(n) for n in names}:
            return field
    return None


def _to_dicts(grid: list[list[str]]) -> list[dict]:
    grid = [r for r in grid if any(str(c).strip() for c in r)]
    if not grid: return []
    # header = the first row (of the first 15) that names the most known columns
    h = max(range(min(15, len(grid))), key=lambda i: (sum(1 for c in grid[i] if _field_of(c)), -i))
    headers = [str(c).strip() or f"Column {i + 1}" for i, c in enumerate(grid[h])]
    return [{headers[i]: (str(r[i]).strip() if i < len(r) else "") for i in range(len(headers))} for r in grid[h + 1:]]


# ------------------------------------------------------------------ mapping columns

def detect_mapping(headers: list[str]) -> dict:
    """{field: column} for the columns we recognise. When two columns fit, the first exact name in COLUMNS wins."""
    mapping = {}
    for field, names in COLUMNS.items():
        for n in names:
            col = next((h for h in headers if _key(h) == _key(n) and h not in mapping.values()), None)
            if col:
                mapping[field] = col; break
    if "title" not in mapping and "statement" in mapping:
        pass                                          # the title will be made from the goal
    return mapping


# ------------------------------------------------------------------ cleaning text

def clean_html(text: str) -> str:
    """Azure Boards exports rich text as HTML: keep the line structure, drop the tags."""
    if not text or "<" not in text:
        return html.unescape(text or "").replace("\r\n", "\n")
    t = re.sub(r'(?is)<(script|style)\b.*?</\1>', '', text)
    t = re.sub(r'(?i)<br\s*/?>', '\n', t)
    t = re.sub(r'(?i)<li[^>]*>', '\n- ', t)
    t = re.sub(r'(?i)</(p|div|li|h\d|tr|ul|ol)>', '\n', t)
    t = re.sub(r'<[^>]+>', '', t)
    t = html.unescape(t).replace("\xa0", " ")
    return re.sub(r'\n\s*\n+', '\n', t).strip()


AC_HEADING = re.compile(r'(?im)^\s*(?:#+\s*)?(acceptance criteria|acceptance criterion|criteria|ac)\s*:?\s*$')
STEP_WORD = re.compile(r'^\s*(?:[-*•]\s*)?(given|when|then|and|but)\b', re.I)


def split_criteria(text: str) -> list[str]:
    """One string per criterion. Given/When/Then over several lines stay together; numbers and bullets split."""
    text = clean_html(text)
    if not text.strip(): return []
    lines = [l.rstrip() for l in text.split("\n") if l.strip()]
    out: list[str] = []
    for line in lines:
        bare = re.sub(r'^\s*(?:\d+[.)]|[-*•]|AC\s*\d+\s*[:.)-]|scenario\s*\d*\s*:)\s*', '', line, flags=re.I).strip()
        numbered = bare != line.strip()
        step = STEP_WORD.match(bare)
        word = step.group(1).lower() if step else ""
        if not out or word == "given" or (numbered and word not in ("when", "then", "and", "but")):
            out.append(bare)                                       # a new criterion
        elif word:                                                 # When / Then / And continue the Given above
            out[-1] = out[-1] + ("" if re.search(r'[,;:]$', out[-1]) else ",") + " " + bare
        elif re.search(r'[.!?"\']$', out[-1]):                     # a finished sentence, then a new one
            out.append(bare)
        else:                                                      # the sentence goes on in the next line
            out[-1] = out[-1] + " " + bare
    # a block of plain sentences (no numbers, no Given) -> one criterion per sentence line
    return [re.sub(r'\s+', ' ', c).strip(" ,") for c in out if c.strip(" ,")]


def _split_statement(text: str) -> tuple[str, str, str, str]:
    """(role, goal, benefit, rest) from a description; rest = text that is not the story sentence."""
    flat = " ".join(text.split())
    m = re.search(r'\bAs an?\s+.+?\bI\s+(?:want|need|would like)\b.+?(?:\bso that\b.+?)?(?:[.\n]|$)', flat, re.I)
    if not m:
        return "", "", "", text
    s = STORY.match(m.group(0))
    if not s:
        return "", "", "", text
    rest = (flat[:m.start()] + " " + flat[m.end():]).strip()
    return s.group("role").strip(), s.group("goal").strip().rstrip("."), (s.group("benefit") or "").strip().rstrip("."), rest


def _title_from(goal: str) -> str:
    words = goal.split()
    return (" ".join(words[:8])).capitalize() if words else ""


def _value(raw: str, all_values: list[float]) -> str | None:
    r = str(raw or "").strip().lower()
    if not r: return None
    if r in ("high", "medium", "low"): return r
    if r in ("critical", "very high"): return "high"
    if r in ("very low",): return "low"
    try:
        v = float(r)
    except ValueError:
        return None
    nums = sorted(all_values)
    if len(nums) < 3:
        return "high" if v >= 7 else "medium" if v >= 4 else "low"
    lo, hi = nums[len(nums) // 3], nums[(2 * len(nums)) // 3]
    return "high" if v >= hi else "low" if v < lo else "medium"


def _number(raw):
    try:
        f = float(str(raw).strip())
        return int(f) if f.is_integer() else f
    except ValueError:
        return None


def row_to_story(row: dict, mapping: dict, values: list[float]) -> dict:
    get = lambda f: (row.get(mapping[f], "") if f in mapping else "") or ""
    description = clean_html(get("statement"))
    crit_text = get("criteria")
    if not crit_text and description and (m := AC_HEADING.search(description)):
        crit_text, description = description[m.end():], description[:m.start()]
    role, goal, benefit = get("role").strip(), get("goal").strip(), get("benefit").strip()
    rest = description
    if not goal:
        role, goal, benefit, rest = _split_statement(description)
    goal = re.sub(r'^to\s+', '', goal, flags=re.I)
    title = clean_html(get("title")).strip() or _title_from(goal)
    if not goal:                                       # no "As a … I want …" anywhere: keep the text as the statement
        rest = ""
    story = {
        "title": title, "role": role, "goal": goal, "benefit": benefit,
        "statement": "" if goal else description.strip(),
        "criteria": split_criteria(crit_text),
        "priority": PRIORITY.get(get("priority").strip().lower()) or None,
        "value": _value(get("value"), values),
        "estimate": _number(get("estimate")),
        "status": STATUS.get(get("status").strip().lower()) or ("draft" if get("status") else None),
        "notes": "\n\n".join(x for x in (rest.strip(), clean_html(get("notes")).strip()) if x),
        "ref": get("ref").strip() or None,
    }
    return story


def plan_import(rows: list[dict], existing: list[dict], mapping: dict | None = None, source: str = "") -> dict:
    """What an import would do - shown to the person before anything is written."""
    headers = list(rows[0].keys()) if rows else []
    mapping = {k: v for k, v in (mapping or detect_mapping(headers)).items() if v in headers}
    values = [n for r in rows if "value" in mapping and (n := _number(r.get(mapping["value"], ""))) is not None]
    by_ref = {s.get("ref"): s for s in existing if s.get("ref")}
    items, skipped = [], []
    for i, row in enumerate(rows, start=2):
        kind = row.get(mapping.get("type", ""), "").strip().lower() if "type" in mapping else ""
        if kind not in STORY_TYPES:
            skipped.append({"row": i, "reason": f"type '{row.get(mapping['type'])}' is not a user story"}); continue
        st = row_to_story(row, mapping, values)
        if not (st["title"] or st["goal"] or st["statement"]):
            skipped.append({"row": i, "reason": "empty row"}); continue
        st["source"] = source or None
        old = by_ref.get(st["ref"]) if st["ref"] else None
        items.append({"row": i, "action": "update" if old else "create", "id": old["id"] if old else None, "story": st})
    warnings = []
    if "criteria" not in mapping:
        warnings.append("No acceptance-criteria column found - criteria are taken from the description when it has an "
                        "'Acceptance criteria' part.")
    if "ref" not in mapping:
        warnings.append("No ID / key column: importing the same file again will create the stories again.")
    if not ({"statement", "goal"} & mapping.keys()):
        warnings.append("No description / user-story column: only titles will be imported.")
    return {"headers": headers, "mapping": mapping, "items": items, "skipped": skipped, "warnings": warnings,
            "fields": list(COLUMNS)}


KEEP = ("wireframes", "journeys")          # what people add in GraphQA, never overwritten by an import


def apply_import(plan: dict, story_files) -> list[dict]:
    saved = []
    for it in plan["items"]:
        st = dict(it["story"])
        if it["action"] == "update":
            old = story_files.get(it["id"]) or {}
            st = {**old, **{k: v for k, v in st.items() if v not in (None, "", [])}, "id": it["id"]}
            for k in KEEP: st[k] = old.get(k, [])
            if old.get("notes") and st.get("notes") != old.get("notes") and old["notes"] not in st.get("notes", ""):
                st["notes"] = old["notes"]            # notes edited in GraphQA win
        else:
            st["id"] = None
        saved.append(story_files.save(st))
    return saved
