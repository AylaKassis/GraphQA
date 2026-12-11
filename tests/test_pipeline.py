"""End to end on the fixtures: graph -> DI -> templates -> routes -> impact -> test cases."""
from graphqa.core import impact
from graphqa.core.graph import Graph
from graphqa.testing.cases import generate

API, WEB = "shop-api", "shop-web"


def graph(analyzed) -> Graph:
    return Graph.load(analyzed / "graph.json")


def node(g, repo, file_part, label):
    hits = [n["id"] for n in g.data["nodes"] if n.get("repo") == repo and file_part in (n.get("source_file") or "")
            and n["label"] == label]
    assert hits, f"{label} not found in {file_part}"
    return hits[0]


def edge(g, src, dst, relation):
    return any(e["source"] == src and e["target"] == dst and e["relation"] == relation for e in g.data["links"])


def test_generated_folders_are_not_in_graph(analyzed):
    g = graph(analyzed)
    assert not any("graphify-out/" in (n.get("source_file") or "") for n in g.data["nodes"])


def test_constructor_and_inject_di_calls_are_linked(analyzed):
    g = graph(analyzed)
    save = node(g, WEB, "product-edit.component.ts", ".save()")
    update = node(g, WEB, "product.service.ts", ".update()")
    load = node(g, WEB, "product-list.component.ts", ".load()")
    lst = node(g, WEB, "product.service.ts", ".list()")
    assert edge(g, save, update, "calls")      # constructor(private products: ProductService)
    assert edge(g, load, lst, "calls")         # inject(ProductService)


def test_child_output_reaches_parent_handler(analyzed):
    g = graph(analyzed)
    choose = node(g, WEB, "image-picker.component.ts", ".choose()")
    parent = [n for n in g.data["nodes"] if n.get("file_type") == "ui_binding" and "(picked)" in n["label"]]
    assert parent and edge(g, choose, parent[0]["id"], "emits")


def test_routes_composed_through_lazy_loading(analyzed):
    g = graph(analyzed)
    urls = {n["metadata"]["url"]: n["metadata"]["component"] for n in g.data["nodes"] if n.get("file_type") == "route"}
    assert urls == {"/products": "ProductListComponent", "/products/:id/edit": "ProductEditComponent"}


def test_backend_change_reaches_screen_and_ui(analyzed):
    g = graph(analyzed)
    start = node(g, API, "ProductController.java", ".update()")
    r = impact.analyze(g, [start])
    labels = {g.by_id[o["id"]]["label"] for o in r["impacted"]}
    assert "PUT /shop/api/products/{id}" in labels
    assert ".save()" in labels
    assert [g.by_id[x]["label"] for x in r["routes"]] == ["/products/:id/edit"]
    texts = {g.by_id[u]["label"] for u in r["ui"]}
    assert "<form (ngSubmit)>" in texts


def test_generated_test_cases(analyzed):
    cases = {c["title"]: c for c in generate(graph(analyzed), WEB)}
    form = cases["Product edit form: submit valid data"]
    assert form["screens"] == ["/products/:id/edit"]
    assert "Request PUT /shop/api/products/{id} is sent and succeeds" in form["expected"]
    edit = next(c for t, c in cases.items() if "'Edit'" in t)
    assert "Navigates to /products/{id}/edit" in edit["expected"]
    assert len({c["id"] for c in cases.values()}) == len(cases)      # stable, unique ids
