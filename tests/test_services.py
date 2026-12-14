"""Several services, each in its own repo: Feign, RestTemplate and Kafka between them."""
import json
import shutil

import pytest

from graphqa.adapters import spring_clients
from graphqa.core import impact
from graphqa.core.contract import _suffix_match
from graphqa.core.graph import Graph


def test_outgoing_calls_and_topics_are_read(fixtures):
    shop = spring_clients.extract(fixtures / "shop-api")
    calls = {(c["via"], c["method"], c["path"], c["target_service"], c["function"]) for c in shop["calls"]}
    assert ("feign", "POST", "/api/payments", "payments-api", "charge") in calls
    assert ("resttemplate", "GET", "/payments/api/payments/{}", "payments-api", "paymentStatus") in calls
    assert shop["topics"] == [{"topic": "order-created", "role": "publish", "file": shop["topics"][0]["file"],
                               "line": shop["topics"][0]["line"], "function": "checkout"}]
    pay = spring_clients.extract(fixtures / "payments-api")
    assert pay["service"] == "payments-api"
    assert [(t["topic"], t["role"], t["function"]) for t in pay["topics"]] == [("order-created", "consume", "onOrderCreated")]


def test_call_path_matches_the_end_of_an_endpoint():
    ep = {"method": "POST", "path": "/payments/api/payments", "path_var_types": {}}
    assert _suffix_match("/api/payments", ep) == "INFERRED"          # context path comes from discovery / config
    assert _suffix_match("/payments/api/payments", ep) == "EXACT"
    assert _suffix_match("/api/refunds", ep) is None


@pytest.fixture(scope="module")
def three_services(fixtures, tmp_path_factory):
    from graphqa import config as cfg
    from graphqa.cli import analyze, graphify_exe, init
    try: graphify_exe()
    except SystemExit: pytest.skip("graphify not installed")
    root = tmp_path_factory.mktemp("svc")
    for name in ("shop-api", "payments-api", "orders-api", "shop-web"):
        shutil.copytree(fixtures / name, root / name, ignore=shutil.ignore_patterns("graphify-out", ".graphqa"))
    conf = cfg.load(init(root))
    analyze(conf["backend_paths"], conf["frontend_path"], conf["out_path"], log=lambda *_: None, settings=conf)
    return conf


def test_init_follows_service_calls(three_services):
    # payments-api serves none of the frontend's calls, but shop-api calls it; orders-api is called by nobody
    assert [p.name for p in three_services["backend_paths"]] == ["shop-api", "payments-api"]


def test_services_linked(three_services):
    svc = json.loads((three_services["out_path"] / "services.json").read_text())
    assert svc["summary"] == {"calls": {"MATCHED": 2}, "topics": {"OK": 1}}
    feign = next(c for c in svc["calls"] if c["via"] == "feign")
    assert feign["endpoint"] == "POST /payments/api/payments" and feign["target_repo"] == "payments-api"


def test_change_in_one_service_reaches_a_screen_of_another(three_services):
    g = Graph.load(three_services["out_path"] / "graph.json")
    start = [n["id"] for n in g.data["nodes"] if n.get("repo") == "payments-api" and n["label"] == ".charge()"]
    r = impact.analyze(g, start)
    assert [g.by_id[x]["label"] for x in r["routes"]] == ["/products"]
    reached = {(g.by_id[o["id"]].get("repo"), g.by_id[o["id"]]["label"]) for o in r["impacted"]}
    assert ("shop-api", ".checkout()") in reached and ("shop-web", ".buy()") in reached


def test_message_producer_change_reaches_consumer(three_services):
    g = Graph.load(three_services["out_path"] / "graph.json")
    start = [n["id"] for n in g.data["nodes"] if n.get("repo") == "shop-api" and n["label"] == ".checkout()"
             and "CheckoutService" in n.get("source_file", "")]
    labels = {g.by_id[o["id"]]["label"] for o in impact.analyze(g, start)["impacted"]}
    assert "topic order-created" in labels and ".onOrderCreated()" in labels
