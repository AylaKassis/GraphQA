# Changelog

## v0.2.0 - works on your project

**Set up in two commands**
- `graphqa init` finds the Angular frontend and the Spring / OpenAPI backends in a folder, keeps the backends
  that serve the frontend's calls - and the services *those* call - and writes a commented `graphqa.yml`
- `graphqa run` analyses, runs the tests and opens the app; `analyze`, `test`, `serve` read `graphqa.yml` too
- install with `pipx install graphqa` or the Docker image `ghcr.io/aylakassis/graphqa`

**Systems made of several services**
- several backends in one graph, each in its own repository
- service -> service links: Feign, RestTemplate, WebClient, and Kafka topics (producer -> topic -> consumer);
  impact now crosses services, e.g. a payments change reaches the shop's "Buy" button
- gateway / proxy rules (`rewrites`) and run-time base URLs (`known_calls`) in `graphqa.yml`

**Repositories in the cloud**
- `graphqa fetch` / `graphqa run --fetch`: clone or update from GitHub, Azure DevOps, GitLab - read only,
  never overwrites local changes; optional read-only token from an environment variable, never stored or printed

**Blind spots**
- a view of every call GraphQA could not match, with why and suggested endpoints; link it, mark it as another
  service, or report it as a bug; fixes are saved in `graphqa.yml` and applied at once

**CI**
- `graphqa check`: fails the build when a call reaches no endpoint (404) or uses the wrong method (405);
  Markdown report for the run summary or a PR comment
- templates for Azure DevOps and GitHub Actions in `docs/ci/`

**Quality**
- test suite (51 tests) on purpose-built fixture apps; CI on Python 3.10 / 3.12, Docker image and pipx install
- fixes found by the new tests: a comment above a class member hid that member; pipx installs could not find Graphify;
  empty test results when `--data` was a relative path

## v0.1.0 - first public version

GraphQA reads a backend and a frontend repository, builds a knowledge graph of how they connect,
and helps testers answer: *what does this change affect, and is it tested?*

**Knowledge graph**
- Code graph from [Graphify](https://github.com/Graphify-Labs/graphify) (tree-sitter, local, no LLM)
- Backend endpoints from Spring Boot annotations and OpenAPI contracts
- Angular: HTTP calls and the URLs they build, `inject()` / constructor DI, templates, child-component
  events, signal forms, standalone and lazy-loaded routes
- Frontend ↔ backend contract matching (method + path, path-variable types checked)

**Web app** (`graphqa serve`, runs locally)
- System connections map: screens → components → services → API → controllers → backend
- Impact of a change: screens to retest, UI elements by visible name, code path
- API contract table: matched calls, missing endpoints, wrong methods, unused endpoints
- Test cases generated from the graph with evidence; tester review, edits, manual results, history
- Results: automated pass rate, measured coverage per test file, manual progress
- Bugs from failed tests with steps, expected vs actual and frontend + backend code locations;
  status workflow (fixed → linked test case reset for retest); export to Markdown and GitHub Issues

**Demo:** `bash scripts/demo.sh` on Spring PetClinic (REST + Angular).
