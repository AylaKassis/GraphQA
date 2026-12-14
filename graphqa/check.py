"""graphqa check - a CI gate on the API contract, after `graphqa analyze`.

Fails (exit code 1) when a call reaches no endpoint or uses the wrong HTTP method - the kind of
mistake that otherwise shows up as a 404 / 405 in front of a user. Calls a tester explained in the
Blind spots view (linked, or marked as another service) do not fail the build.
Writes a Markdown report for the pipeline's summary page or a pull-request comment.
"""
from __future__ import annotations

import json
from pathlib import Path

FAIL_DEFAULT = ("WRONG_METHOD", "NO_ENDPOINT")


def run(data: Path, fail_on=FAIL_DEFAULT) -> tuple[int, str]:
    data = Path(data)
    contract = json.loads((data / "contract.json").read_text())
    svc_f = data / "services.json"
    svc = json.loads(svc_f.read_text()) if svc_f.exists() else {"calls": [], "topics": []}
    summary = json.loads((data / "summary.json").read_text())

    fe_bad = [r for r in contract["results"] if r["status"] in fail_on]
    # a service call fails only when its target service IS configured; otherwise the config is incomplete
    sv_bad = [c for c in svc["calls"] if c["status"] in fail_on and c.get("target_configured")]
    sv_unknown = [c for c in svc["calls"] if c["status"] in fail_on and not c.get("target_configured")]
    unresolved = [r for r in contract["results"] if r["status"] == "UNRESOLVED"]
    orphans = [t for t in svc["topics"] if t["status"] != "OK"]
    matched = sum(1 for r in contract["results"] if r["status"] == "MATCHED")
    failed = bool(fe_bad or sv_bad)

    md = [f"## {'❌' if failed else '✅'} GraphQA contract check",
          f"`{summary['frontend']}` ⇄ `{summary['backend']}` · {summary['endpoints']} endpoints · "
          f"{matched}/{len(contract['results'])} frontend calls matched · {summary['screens']} screens", ""]
    if fe_bad or sv_bad:
        md += ["### Calls that will fail", "| Problem | Request | Called from |", "|---|---|---|"]
        for r in fe_bad:
            why = (f"wrong method: backend accepts {', '.join(r.get('backend_methods', []))} (405)" if r["status"] == "WRONG_METHOD"
                   else "no endpoint (404)")
            md.append(f"| {why} | `{r['method']} {r['path']}` | `{r['file']}:{r['line']}` {r.get('class') or ''}.{r['function']}() |")
        for c in sv_bad:
            md.append(f"| service call: no endpoint | `{c['method']} {c['path']}` ({c['via']}) | `{c['repo']}/{c['file']}:{c['line']}` {c.get('function')}() |")
        md.append("")
    if unresolved or orphans or sv_unknown:
        md += ["### To look at (does not fail the build)"]
        md += [f"- `{c['repo']}` calls `{c.get('target_service') or 'another service'}` (`{c['method']} {c['path']}`), "
               f"which is not in graphqa.yml - add it under backends to check this call" for c in sv_unknown]
        md += [f"- URL only known at run time: `{r['url_expr'][:80]}` - `{r['file']}:{r['line']}`" for r in unresolved]
        md += [f"- topic `{t['topic']}`: {'published, nobody consumes it' if t['status'] == 'NO_CONSUMER' else 'consumed, nobody publishes it'}"
               for t in orphans]
        md.append("")
    md.append("_Explain a call in GraphQA's **Blind spots** view (link it, or mark it as another service) and it stops failing._")
    return (1 if failed else 0), "\n".join(md) + "\n"
