from graphqa.adapters import angular
from graphqa.core.contract import compare


def ep(path, types=None, method="GET"):
    return {"method": method, "path": path, "path_var_types": types or {}}


def test_exact_and_inferred_matches():
    assert compare("/api/items/{}", ep("/api/items/{id}")) == "EXACT"
    assert compare("/api/items/42", ep("/api/items/{id}", {"id": "Long"})) == "INFERRED"
    assert compare("/api/items/{}/x", ep("/api/items/{id}")) is None


def test_word_never_binds_to_a_numeric_variable():
    # GET /plans/mirror must not match GET /plans/{floorId} when floorId is a Long
    assert compare("/plans/mirror", ep("/plans/{floorId}", {"floorId": "Long"})) is None
    assert compare("/plans/mirror", ep("/plans/{key}", {"key": "String"})) == "INFERRED"


def test_frontend_calls_resolved(fixtures):
    calls = angular.http_calls(fixtures / "shop-web")
    got = {(c["method"], c["path"], c["function"]) for c in calls}
    assert ("GET", "/shop/api/products", "list") in got
    assert ("PUT", "/shop/api/products/{}", "update") in got
    assert ("PUT", "/shop/api/products/{}/image", "uploadImage") in got
    assert ("GET", "/shop/api/products/{}/reviews", "reviews") in got
    # a field reassigned at run time is not resolved to its initial value
    search = next(c for c in calls if c["function"] == "search")
    assert search["path"] == "/shop/api/products"


def test_contract_statuses(analyzed):
    import json
    r = json.loads((analyzed / "contract.json").read_text())
    status = {(x["method"], x["path"]): x["status"] for x in r["results"]}
    assert status[("PUT", "/shop/api/products/{}")] == "MATCHED"
    assert status[("PUT", "/shop/api/products/{}/image")] == "WRONG_METHOD"     # backend accepts POST
    assert status[("GET", "/shop/api/products/{}/reviews")] == "NO_ENDPOINT"
    unused = {(e["method"], e["path"]) for e in r["unused_endpoints"]}
    assert ("DELETE", "/shop/api/products/{id}") in unused
