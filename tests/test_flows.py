from graphqa import flows
from graphqa.core.graph import Graph


def test_goal_names_ignore_the_shared_base_path():
    eps = ["POST /petclinic/api/owners", "GET /petclinic/api/owners/{ownerId}", "GET /", "POST /petclinic/api/owners/{ownerId}/pets"]
    base = flows.common_base(eps)
    assert base == 2
    assert flows.goal_name("POST /petclinic/api/owners/{ownerId}/pets", base) == ("Add pet for owner", ["pet", "owner"])
    assert flows.goal_name("DELETE /petclinic/api/pettypes/{petTypeId}", base) == ("Delete pettype", ["pettype"])
    assert flows.goal_name("PUT /shop/api/products/{id}", 2) == ("Edit product", ["product"])


def test_journeys_on_the_fixture(analyzed):
    fl = {f["name"]: f for f in flows.build(Graph.load(analyzed / "graph.json"), "shop-web")}
    edit = fl["Edit product"]
    # list -> "Edit" button -> edit screen -> submit -> PUT
    assert [s["do"] for s in edit["steps"]] == ["click 'Edit'"]
    assert edit["steps"][0]["then"] == "/products/:id/edit"
    assert edit["goal"]["screen"] == "/products/:id/edit" and edit["goal"]["requests"] == ["PUT /shop/api/products/{id}"]
    buy = fl["Add checkout"]
    assert buy["goal"]["screen"] == "/products" and buy["goal"]["do"] == "click 'Buy'"
    assert all(f["reachable"] for f in fl.values())
