"""Bug reports: built from a failed test case (or a failed automated test), with the evidence
a developer needs to start fixing without asking the tester anything:

  steps to reproduce · expected vs actual · screen · API requests involved ·
  code on the path (file:line) · automated tests that run this code

Export targets: Markdown (copy / download) and GitHub Issues (REST API, token from GITHUB_TOKEN).
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

from ..core.graph import Graph


def draft_from_case(case: dict, graph: Graph) -> dict:
    """Pre-filled bug fields from a test case; the tester reviews them before saving."""
    N = graph.by_id
    code = []
    for nid in case.get("evidence", {}).get("code", []):
        n = N.get(nid)
        if n: code.append(f"{n.get('source_file')}:{n.get('source_location')} {n['label']}")
    # backend handlers behind each API request: where a developer starts on the server side
    for e in graph.data["links"]:
        if e["relation"] == "exposes_api" and N.get(e["target"], {}).get("label") in case.get("endpoints", []):
            h = N.get(e["source"])
            if h: code.append(f"{h.get('source_file')}:{e.get('source_location') or h.get('source_location')} {h['label']}  (backend, handles {N[e['target']]['label']})")
    failed_note = (case.get("history") or [{}])[-1].get("note") or case.get("notes", "")
    story = None
    if case.get("story"):
        story = {"id": case["story"], "title": case.get("evidence", {}).get("story", ""), "criterion": case.get("evidence", {}).get("criterion", ""),
                 "value": case.get("value"), "priority": case.get("priority"), "journey": case.get("evidence", {}).get("journey", "")}
        code += [f"{c}  (journey {case.get('journey')})" for c in case.get("evidence", {}).get("code", [])]
    severity = "major"
    if story and story["value"] == "high" and story["priority"] in ("must", None) and case.get("kind") == "positive":
        severity = "critical"                     # the main path of a must-have, high-value story is broken
    elif story and story["value"] == "low":
        severity = "minor"
    return {
        "case_id": case["id"],
        "title": f"{case['title']} - fails",
        "severity": severity,
        "story": story,
        "screens": case.get("screens", []),
        "steps": case.get("steps", []),
        "expected": case.get("expected", []),
        "actual": failed_note,
        "environment": "",
        "endpoints": case.get("endpoints", []),
        "ui": case.get("evidence", {}).get("ui", []),
        "code": code,
        "automated_tests": case.get("automated_tests", []),
    }


def draft_from_test(test: dict) -> dict:
    """Pre-filled bug fields from a failed automated test."""
    return {
        "title": f"Automated test fails: {test['name']}",
        "severity": "major",
        "steps": [f"Run the test file {test['file']}", f"Test: {test['name']}"],
        "expected": ["The test passes"],
        "actual": (test.get("message") or "").split("\n")[0][:300],
        "test_failure": {"file": test["file"], "name": test["name"], "message": test.get("message", "")[:4000]},
        "automated_tests": [test["file"].split("/")[-1]],
    }


def draft_from_call(call: dict) -> dict:
    """Pre-filled bug for a contract error: the frontend calls something the backend does not serve."""
    where = f"{call['file']}:L{call['line']} {call.get('class') or ''}.{call.get('function')}()"
    if call["status"] == "WRONG_METHOD":
        title = f"{call['method']} {call['path']} is rejected: the backend accepts {', '.join(call.get('backend_methods', []))}"
        actual = f"The frontend sends {call['method']}; the backend only accepts {', '.join(call.get('backend_methods', []))} on this path (expected HTTP 405)."
    else:
        title = f"{call['method']} {call['path']}: no backend endpoint"
        actual = "No backend endpoint serves this path (expected HTTP 404), unless another service behind a gateway does."
    return {"title": title, "severity": "major",
            "steps": [f"Trigger the action that calls {call.get('class') or ''}.{call.get('function')}()",
                      f"Watch the network request {call['method']} {call['path']}"],
            "expected": ["The request reaches a backend endpoint and succeeds"], "actual": actual,
            "endpoints": [f"{call['method']} {call['path']}"], "code": [where], "environment": ""}


def to_markdown(bug: dict) -> str:
    def bullets(items, numbered=False):
        return "\n".join(f"{i}. {x}" if numbered else f"- {x}" for i, x in enumerate(items, 1)) or "_none_"

    def code_list(items):
        return "\n".join(f"- `{x}`" for x in items) or "_none_"

    parts = [f"**Severity:** {bug['severity']}  ·  **Status:** {bug['status']}  ·  **ID:** {bug['id']}"
             + (f"  ·  **Test case:** {bug['case_id']}" if bug.get("case_id") else "")]
    if bug.get("screens"): parts.append("**Screen:** " + ", ".join(f"`{s}`" for s in bug["screens"]))
    if bug.get("environment"): parts.append(f"**Environment:** {bug['environment']}")
    if (st := bug.get("story")):
        parts += ["## Business impact",
                  f"Breaks **{st['title'] or st['id']}** - acceptance criterion: _{st['criterion']}_"
                  + (f"  \nBusiness value: **{st['value']}**" if st.get("value") else "")
                  + (f"  ·  priority: **{st['priority']}**" if st.get("priority") else "")]
    parts += ["## Steps to reproduce", bullets(bug.get("steps", []), numbered=True),
              "## Expected result", bullets(bug.get("expected", [])),
              "## Actual result", bug.get("actual") or "_not described_"]
    if bug.get("test_failure"):
        parts += ["## Test failure", f"`{bug['test_failure']['file']}` - {bug['test_failure']['name']}",
                  "```\n" + bug["test_failure"]["message"] + "\n```"]
    parts += ["## Where to look", "_Found by GraphQA from the knowledge graph: what this screen calls, and the code on that path._",
              "**API requests**", code_list(bug.get("endpoints", [])),
              "**UI elements**", code_list(bug.get("ui", [])[:10]),
              "**Code on the path**", code_list(bug.get("code", [])[:15]),
              "**Automated tests that run this code**", code_list(bug.get("automated_tests", []))]
    return "\n\n".join(parts) + "\n\n---\n_Reported with [GraphQA](https://github.com/AylaKassis/GraphQA)._\n"


SEVERITY_LABEL = {"critical": "severity: critical", "major": "severity: major", "minor": "severity: minor", "trivial": "severity: trivial"}


def export_github(bug: dict, repo: str, token: str | None = None) -> dict:
    """Create a GitHub issue. repo = 'owner/name'. Token: argument or the GITHUB_TOKEN environment variable."""
    token = token or os.environ.get("GITHUB_TOKEN")
    if not token:
        raise RuntimeError("Set GITHUB_TOKEN (a token with 'Issues: write' on the repository) before starting GraphQA.")
    if not repo or "/" not in repo:
        raise RuntimeError("Set the GitHub repository as owner/name in the Bugs settings.")
    body = json.dumps({"title": f"[{bug['id']}] {bug['title']}", "body": to_markdown(bug),
                       "labels": ["bug", SEVERITY_LABEL[bug["severity"]]]}).encode()
    api = os.environ.get("GRAPHQA_GITHUB_API", "https://api.github.com").rstrip("/")   # GitHub Enterprise: https://HOST/api/v3
    req = urllib.request.Request(f"{api}/repos/{repo}/issues", data=body, method="POST",
                                 headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
                                          "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "GraphQA"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            issue = json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"GitHub refused the issue ({e.code}): {e.read().decode()[:300]}") from e
    return {"github": {"url": issue["html_url"], "number": issue["number"], "repo": repo}}
