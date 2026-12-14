from graphqa.adapters import openapi, spring


def test_spring_full_path_from_context_prefix_and_constants(fixtures):
    r = spring.extract(fixtures / "shop-api")
    eps = {(e["method"], e["path"]): e for e in r["endpoints"]}
    assert r["problems"] == []
    assert set(eps) == {
        ("GET", "/shop/api/products"), ("GET", "/shop/api/products/{id}"), ("PUT", "/shop/api/products/{id}"),
        ("POST", "/shop/api/products/{id}/image"), ("DELETE", "/shop/api/products/{id}"),
        ("POST", "/shop/api/checkout"),
    }
    up = eps[("PUT", "/shop/api/products/{id}")]
    assert up["handler"] == "update" and up["path_var_types"] == {"id": "Long"}
    assert up["handler_file"].endswith("ProductController.java")


def test_openapi_base_path_types_and_controller_preferred(fixtures):
    r = openapi.extract(fixtures / "orders-api")
    eps = {(e["method"], e["path"]): e for e in r["endpoints"]}
    assert set(eps) == {("GET", "/orders/api/orders"), ("GET", "/orders/api/orders/{orderId}")}
    one = eps[("GET", "/orders/api/orders/{orderId}")]
    assert one["path_var_types"] == {"orderId": "Long"}
    # OrderService also has getOrder(): the controller must win
    assert one["handler_file"].endswith("OrderController.java")


def test_openapi_absent_is_not_an_error(fixtures):
    assert openapi.extract(fixtures / "shop-api")["endpoints"] == []
