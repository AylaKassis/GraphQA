import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from graphqa.bugs import report
from graphqa.store import Store


def case(cid="TC-1", title="Login form: submit valid data"):
    return {"id": cid, "title": title, "kind": "positive", "screens": ["/login"], "component": "LoginComponent",
            "steps": ["Open /login", "Submit"], "expected": ["Request POST /api/login is sent"], "endpoints": ["POST /api/login"],
            "evidence": {"ui": [], "code": []}, "automated_tests": [], "source": "generated"}


def test_tester_work_survives_regeneration(tmp_path):
    s = Store(tmp_path / "qa.json")
    s.merge_generated([case()])
    s.update_case("TC-1", {"review": "approved", "result": "failed", "note": "error 500", "steps": ["Open /login", "Type user", "Submit"]})
    s2 = Store(tmp_path / "qa.json")                     # re-read from disk, then the code is analysed again
    s2.merge_generated([case(title="Login form: submit valid data")])
    c = s2.data["cases"]["TC-1"]
    assert (c["review"], c["result"], c["edited"]) == ("approved", "failed", True)
    assert c["steps"] == ["Open /login", "Type user", "Submit"]          # the tester's wording wins
    s2.merge_generated([])                                              # the screen disappeared from the code
    assert s2.data["cases"]["TC-1"]["stale"] is True


def test_fixed_bug_sends_the_test_case_back_to_retest(tmp_path):
    s = Store(tmp_path / "qa.json")
    s.merge_generated([case()])
    s.update_case("TC-1", {"result": "failed"})
    b = s.create_bug({"case_id": "TC-1", "title": "Login fails", "actual": "500"})
    assert b["id"] == "BUG-001" and s.data["cases"]["TC-1"]["bugs"] == ["BUG-001"]
    s.update_bug("BUG-001", {"status": "fixed"})
    assert s.data["cases"]["TC-1"]["result"] == "not run"


def test_markdown_has_the_sections_a_developer_needs(tmp_path):
    s = Store(tmp_path / "qa.json")
    b = s.create_bug({"title": "x", "steps": ["a", "b"], "expected": ["c"], "actual": "d", "code": ["src/x.ts:L3 .f()"]})
    md = report.to_markdown(b)
    for part in ("## Steps to reproduce", "1. a", "## Expected result", "## Actual result", "## Where to look", "`src/x.ts:L3 .f()`"):
        assert part in md


@pytest.fixture
def fake_github(monkeypatch):
    seen = {}

    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            seen["path"], seen["auth"] = self.path, self.headers["Authorization"]
            seen["body"] = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            self.send_response(201); self.end_headers()
            self.wfile.write(json.dumps({"html_url": "https://github.com/o/r/issues/7", "number": 7}).encode())

        def log_message(self, *a): pass

    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setenv("GRAPHQA_GITHUB_API", f"http://127.0.0.1:{srv.server_port}")
    yield seen
    srv.shutdown()


def test_github_export(tmp_path, fake_github):
    s = Store(tmp_path / "qa.json")
    b = s.create_bug({"title": "Save fails", "severity": "critical", "actual": "nothing happens"})
    ext = report.export_github(b, "o/r", token="t0k")
    assert ext["github"]["number"] == 7
    assert fake_github["path"] == "/repos/o/r/issues" and fake_github["auth"] == "Bearer t0k"
    assert fake_github["body"]["title"] == "[BUG-001] Save fails"
    assert fake_github["body"]["labels"] == ["bug", "severity: critical"]


def test_github_export_needs_a_token(tmp_path, monkeypatch):
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    b = Store(tmp_path / "qa.json").create_bug({"title": "x"})
    with pytest.raises(RuntimeError, match="GITHUB_TOKEN"):
        report.export_github(b, "o/r")
