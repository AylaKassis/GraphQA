import json

import pytest

from graphqa.check import run


def test_contract_errors_fail_with_a_readable_report(analyzed):
    code, md = run(analyzed)
    assert code == 1
    assert "wrong method: backend accepts POST (405)" in md and "`PUT /shop/api/products/{}/image`" in md
    assert "no endpoint (404)" in md and "/reviews" in md
    assert "URL only known at run time" in md                 # reported, but does not fail
    assert "calls `payments-api`" in md and "not in graphqa.yml" in md     # incomplete config: a hint, not a failure


def test_explained_calls_do_not_fail(analyzed, tmp_path):
    data = tmp_path / "d"; data.mkdir()
    for f in ("contract.json", "summary.json", "services.json"):
        if (analyzed / f).exists(): (data / f).write_text((analyzed / f).read_text())
    c = json.loads((data / "contract.json").read_text())
    for r in c["results"]:
        if r["status"] in ("WRONG_METHOD", "NO_ENDPOINT"):
            r.update(status="EXTERNAL", confidence="MANUAL")      # what the Blind spots view records
    (data / "contract.json").write_text(json.dumps(c))
    code, md = run(data)
    assert code == 0 and md.startswith("## ✅")


def test_cli_exit_code(analyzed):
    from graphqa.cli import main
    with pytest.raises(SystemExit) as e:
        main(["check", "--data", str(analyzed)])
    assert e.value.code == 1
