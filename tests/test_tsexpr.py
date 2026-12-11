from pathlib import Path

from graphqa.core.tsexpr import Evaluator, Project, split_top, to_path


def evaluate(expr: str, src: str = "", env=None, extra_files=None) -> tuple[str, list]:
    f = Path("a.ts")
    texts = {f: src, **(extra_files or {})}
    p = Project.scan(Path("."), texts)
    if env: p.env.update(env)
    ev = Evaluator(p, f, src, len(src))
    return ev(expr), ev.unknown


def test_split_top_ignores_plus_inside_strings_and_calls():
    assert split_top("a + 'x+y' + f(b + c)") == ["a", "'x+y'", "f(b + c)"]


def test_literals_and_template_literals():
    assert evaluate("'/api/' + 'items'")[0] == "/api/items"
    assert evaluate("`${BASE}/items/${id}`", "export const BASE = '/api';")[0] == "/api/items/{}"


def test_environment_value():
    assert evaluate("environment.apiUrl + 'owners'", env={"apiUrl": "http://h:1/api/"})[0] == "http://h:1/api/owners"


def test_getter_and_readonly_field():
    src = "class S {\n  private readonly base = '/api/x';\n  get url(): string { return this.base + '/y'; }\n}"
    assert evaluate("this.url", src)[0] == "/api/x/y"


def test_reassigned_field_is_a_runtime_value():
    # its initial value is NOT what the call uses
    src = "class S {\n  sessionId: string = '';\n  start() { this.sessionId = 'abc'; }\n}"
    assert evaluate("`/session/${this.sessionId}`", src)[0] == "/session/{}"


def test_optional_query_string_is_dropped():
    assert evaluate("'/items' + (flags.length ? '?' + flags.join('&') : '')")[0] == "/items"


def test_helper_function_and_unknown_reported():
    files = {Path("b.ts"): "export function itemPath(id: number): string { return '/items/' + id; }"}
    assert evaluate("itemPath(3)", extra_files=files)[0] == "/items/{}"
    value, unknown = evaluate("this.host.baseUrl() + '/x'")
    assert value.startswith("{}") and value.endswith("/x")


def test_to_path_strips_origin_and_query():
    assert to_path("http://localhost:9966/petclinic/api/owners?x=1") == "/petclinic/api/owners"
    assert to_path("api/owners") == "/api/owners"
