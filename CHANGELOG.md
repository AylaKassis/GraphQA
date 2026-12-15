# Changelog

## v0.3.0 - stories that GraphQA understands (2026-12-15)

**Stories page for business analysts**
- write user stories and Given / When / Then acceptance criteria in a guided form; upload wireframes
  (PNG, JPG, GIF, WebP, PDF up to 10 MB - no SVG); stories are Markdown files in `stories/`, versioned with the code
- live standards check: template, INVEST, Given / When / Then, vague words, unhappy paths, Definition of Ready;
  every finding says why and how to fix it; rules configurable in `graphqa.yml`

**Import a backlog**
- CSV / Excel exports from Azure Boards, Jira or any sheet, with a preview and an editable column mapping;
  HTML cleaned, criteria split per Given/When/Then block, priority / value / points / state mapped, bugs and tasks skipped
- importing again updates the same stories (by ID) and keeps wireframes, confirmed journeys and notes
- `graphqa stories import` and `graphqa stories check --fail-if-not-ready` (CI)

**Understanding, all on the user's machine**
- built-in engine (no model, no download): actor, action, object, fields, business rules, happy / failure scenarios,
  Given / When / Then rewrites of free-text criteria, questions a tester would ask; it learns the project's words from
  the code and from `ai.synonyms`
- story ↔ journey matching built on it; story-vs-screen gaps (fields the story needs that the form lacks, form fields
  no criterion talks about, no validation described)
- test cases from acceptance criteria, run along the confirmed journey, with story, business value and code as evidence;
  bugs from them carry the business impact and a severity from the story's value
- journeys show the stories they fulfil; the story list shows how many of its test cases passed
- optional local language model (`pip install "graphqa[ai]"`, `graphqa ai pull`): Qwen3 4B (Apache-2.0, ~2.5 GB;
  `--small` for Qwen2.5 1.5B) run in-process by llama.cpp, offline; suggestions are filtered (no copies of existing
  criteria, no malformed scenarios, vague results flagged), labelled, and applied only by a person
- the models are part of the project: pinned by sha256 (`graphqa/ai/models.py`), kept in the project's own release
  `models-v1` (workflow "Mirror AI models", files over 2 GB in parts, with licenses and NOTICE), downloaded from there
  first with the official repository as fallback; `--mirror` for a company file server


**Project**
- one version number, in `pyproject.toml`: `graphqa --version`, shown in the app header, recorded in `summary.json`
- releases publish only for `v…` tags that match that version (not for `models-v1`); GitHub actions on Node 24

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
