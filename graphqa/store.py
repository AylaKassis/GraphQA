"""The tester's work: reviewed test cases, manual results and bugs - kept in one JSON file
(.graphqa/qa.json) next to the graph, so it is easy to read, diff and back up.

Generated cases are MERGED into what is stored: a tester's status, edits, results and notes
are never overwritten when the project is analysed again.
"""
from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from pathlib import Path

REVIEW = ("proposed", "approved", "rejected")
BUG_STATUS = ("open", "in progress", "fixed", "verified", "won't fix")
SEVERITY = ("critical", "major", "minor", "trivial")
RESULT = ("not run", "passed", "failed", "blocked")


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Store:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.lock = threading.Lock()
        self.data = json.loads(self.path.read_text()) if self.path.exists() else {}
        for k, v in (("cases", {}), ("bugs", {}), ("next_bug", 1), ("settings", {})):
            self.data.setdefault(k, v)

    def save(self):
        self.path.write_text(json.dumps(self.data, indent=2))

    # ---------------- test cases
    def merge_generated(self, generated: list[dict], source: str = "generated", scope=None) -> dict:
        """scope: only these ids may be marked stale (e.g. the cases of one story)."""
        added = updated = 0
        with self.lock:
            seen = set()
            for g in generated:
                seen.add(g["id"])
                cur = self.data["cases"].get(g["id"])
                if cur is None:
                    self.data["cases"][g["id"]] = {**g, "review": "proposed", "result": "not run", "notes": "",
                                                   "history": [], "edited": False, "stale": False, "created": now()}
                    added += 1
                else:
                    keep = {k: cur[k] for k in ("review", "result", "notes", "history", "edited", "created", "bugs") if k in cur}
                    if cur.get("edited"):                     # the tester's wording wins
                        keep.update({k: cur[k] for k in ("title", "steps", "expected")})
                    self.data["cases"][g["id"]] = {**g, **keep, "stale": False}
                    updated += 1
            for cid, c in self.data["cases"].items():   # cases whose screen/action disappeared are kept, flagged
                if c.get("source", "generated") == source and cid not in seen and (scope is None or scope(c)):
                    c["stale"] = True
            self.save()
        return {"added": added, "updated": updated}

    def cases(self) -> list[dict]:
        def order(c):        # story cases first, by story and criterion; then the screen cases, by screen
            if c.get("story"):
                m = __import__("re").match(r"([A-Za-z]+)-(\d+)$", c["story"])
                return (0, m.group(1) if m else c["story"], int(m.group(2)) if m else 0, c.get("criterion") or 0, "")
            return (1, c["screens"][0] if c["screens"] else "", 0, 0, c["title"])
        return sorted(self.data["cases"].values(), key=order)

    def update_case(self, cid: str, changes: dict) -> dict:
        with self.lock:
            c = self.data["cases"][cid]
            for k in ("title", "steps", "expected"):
                if k in changes and changes[k] != c.get(k):
                    c[k] = changes[k]; c["edited"] = True
            if changes.get("review") in REVIEW:
                c["review"] = changes["review"]
            if changes.get("result") in RESULT:
                c["result"] = changes["result"]
                c.setdefault("history", []).append({"at": now(), "result": changes["result"], "note": changes.get("note", "")})
            if "notes" in changes:
                c["notes"] = changes["notes"]
            self.save()
            return c

    # ---------------- bugs
    def bugs(self) -> list[dict]:
        return sorted(self.data["bugs"].values(), key=lambda b: b["created"], reverse=True)

    def create_bug(self, fields: dict) -> dict:
        with self.lock:
            bid = f"BUG-{self.data['next_bug']:03d}"
            self.data["next_bug"] += 1
            bug = {"id": bid, "title": fields.get("title", "").strip() or "Untitled bug",
                   "severity": fields.get("severity") if fields.get("severity") in SEVERITY else "major",
                   "status": "open", "created": now(), "updated": now(),
                   "history": [{"at": now(), "status": "open"}], "external": {}}
            for k in ("case_id", "screens", "steps", "expected", "actual", "environment", "endpoints",
                      "code", "ui", "automated_tests", "test_failure", "story"):
                if k in fields: bug[k] = fields[k]
            self.data["bugs"][bid] = bug
            if bug.get("case_id") in self.data["cases"]:
                self.data["cases"][bug["case_id"]].setdefault("bugs", []).append(bid)
            self.save()
            return bug

    def update_bug(self, bid: str, changes: dict) -> dict:
        with self.lock:
            b = self.data["bugs"][bid]
            for k in ("title", "actual", "environment", "steps", "expected"):
                if k in changes: b[k] = changes[k]
            if changes.get("severity") in SEVERITY: b["severity"] = changes["severity"]
            if changes.get("status") in BUG_STATUS and changes["status"] != b["status"]:
                b["status"] = changes["status"]
                b["history"].append({"at": now(), "status": b["status"], "note": changes.get("note", "")})
                case = self.data["cases"].get(b.get("case_id"))
                if case and b["status"] == "fixed":       # a fix must be re-tested: reopen the linked test case
                    case["result"] = "not run"
                    case.setdefault("history", []).append({"at": now(), "result": "not run", "note": f"{bid} fixed - retest"})
            if "external" in changes: b["external"].update(changes["external"])
            b["updated"] = now()
            self.save()
            return b
