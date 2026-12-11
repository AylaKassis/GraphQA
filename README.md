# GraphQA

**A graph-based QA agent that reads your code, so testers know what a change affects - and whether it is tested.**

![GraphQA demo](docs/demo.gif)

[![CI](https://github.com/AylaKassis/GraphQA/actions/workflows/ci.yml/badge.svg)](https://github.com/AylaKassis/GraphQA/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue)
![Status: early](https://img.shields.io/badge/status-v0.1%20early-orange)

---

## Why

Every release, a tester asks the same questions:

- *This endpoint / service / screen changed. **What else does it affect?***
- *Which screens, which fields, which buttons should I retest?*
- *Is any of that already covered by automated tests - really covered, or just named similarly?*

Today the answers come from reading code, asking developers, or guessing. Requirements and user
stories describe what *should* happen; they don't show how the code is actually wired - especially
across two repositories, where a backend change silently breaks a frontend screen.

GraphQA builds that wiring as a **knowledge graph** and answers those questions with evidence.

## What it does

| | |
|---|---|
| 🗺️ **Maps the system** | Screens → components → frontend services → API endpoints → controllers → backend services, across two repos. |
| 🎯 **Impact of a change** | Pick anything; see the screens to retest, the UI elements by their visible name ("Name", "Delete Pet"), and the code path. |
| 🔌 **API contract check** | Every HTTP call the frontend makes, matched to a backend endpoint - wrong methods and missing endpoints stand out. |
| 🧪 **Test cases with evidence** | Generated from the graph (forms, searches, buttons, navigation), reviewed and edited by the tester, with manual results and history. |
| 📏 **Measured coverage** | Runs your own tests and records which functions *each test file actually executes* - no guessing from names. |
| 🐞 **Bugs that say where to look** | One click from a failed test: steps, expected vs actual, screen, API calls, frontend *and* backend code locations. Export to Markdown or GitHub Issues. |

## How it works

```mermaid
flowchart LR
  A[Backend repo] -->|Graphify: tree-sitter| G[(Knowledge graph)]
  B[Frontend repo] -->|Graphify: tree-sitter| G
  A -->|OpenAPI / Spring adapter| E[API endpoints]
  B -->|Angular adapter: HTTP calls, DI,<br/>templates, routes| G
  E -->|contract matching| G
  T[Your tests] -->|per-file coverage| G
  G --> I[Impact analysis]
  G --> C[Test cases]
  C --> R[Results]
  R --> X[Bugs → GitHub Issues]
```

1. **Code graph.** [Graphify](https://github.com/Graphify-Labs/graphify) parses both repositories locally (tree-sitter, ~40 languages, no LLM).
2. **Adapters fill the gaps a generic code graph can't see:** REST endpoints (Spring annotations or an OpenAPI contract),
   frontend HTTP calls and the URLs they build, Angular dependency injection, templates (which button calls which method),
   child-component events, signal forms, and lazy-loaded routes.
3. **Contract matching** links each frontend call to the backend endpoint it reaches - method + path, segment by segment,
   with path-variable types checked.
4. **Measured coverage** turns "which tests touch this?" into a fact: each test file is run alone with V8 coverage.
5. **Impact analysis** walks the graph from a change to everything that depends on it.

### Design principles

- **Evidence, not guesswork.** Every node and link records its file, line and how it was found (`EXTRACTED`, `INFERRED`, `MEASURED`).
- **Deterministic core.** The same change always gives the same impact. AI (next milestone) will only *phrase* and *suggest* - from graph evidence.
- **Blind spots are reported, not hidden.** Runtime-only URLs, injection tokens, dynamic wiring: listed, never silently dropped.
- **The tester stays in charge.** Generated cases are proposals; reviews, edits and results are never overwritten by re-analysis.
- **Runs locally.** Your code never leaves your machine.

## Quick start (5 minutes, on Spring PetClinic)

```bash
git clone https://github.com/AylaKassis/GraphQA.git
cd GraphQA
bash scripts/demo.sh        # installs, clones the demo apps, analyses, runs tests, opens http://localhost:8765
```

## Use it on your project

```bash
pip install -e .
graphqa analyze --backend ../my-api --frontend ../my-web --out .graphqa
graphqa test    --frontend ../my-web --data .graphqa      # optional: results + measured coverage
graphqa serve   --data .graphqa                            # http://localhost:8765

# optional: create GitHub issues from bugs (fine-grained token, "Issues: read and write")
GITHUB_TOKEN=... graphqa serve --data .graphqa          # GitHub Enterprise: GRAPHQA_GITHUB_API=https://HOST/api/v3
```

Command line only:

```bash
graphqa impact --graph .graphqa/graph.json --repo my-api --file PetRestController --fn updatePet
```

## Screenshots

| System connections | What does a change affect? |
|---|---|
| ![System connections](docs/system-map.png) | ![Impact](docs/impact.png) |
| **Test cases** (generated, reviewed by the tester) | **Results** (automated + manual) |
| ![Test cases](docs/test-cases.png) | ![Results](docs/results.png) |
| **New bug** (pre-filled from the failed test) | **Bugs** (track, export) |
| ![New bug](docs/new-bug.png) | ![Bugs](docs/bugs.png) |

## Supported today

| Layer | Supported |
|---|---|
| Code graph | Any language Graphify supports |
| Backend API | Spring Boot annotations (incl. constants, context path, global prefixes), OpenAPI / Swagger contracts |
| Frontend | Angular: `HttpClient` / `fetch`, `inject()` and constructor DI, templates, `@Output`/`output()`, signal forms, standalone and module routes |
| Test runners | Angular unit-test builder (`ng test`), Vitest |
| Bug export | Markdown, GitHub Issues (incl. GitHub Enterprise) |

On the demo (PetClinic): 38 endpoints, 31/31 frontend calls matched, 26 screens, 57 generated test cases,
100/100 tests passing, 67% of frontend functions executed by tests.

## Roadmap

- [x] Cross-repo knowledge graph (contract, DI, templates, routes)
- [x] Web app: system map, impact view, API contract
- [x] Test cases with evidence, tester review, manual results; automated results; measured coverage
- [x] Bugs from failed tests, status workflow, GitHub Issues export
- [ ] Backend coverage (JaCoCo) so impact shows backend tests too
- [ ] Impact of a pull request / git diff (changed lines → affected screens and tests)
- [ ] AI layer: phrase test cases, suggest edge cases, draft root-cause hypotheses - always from graph evidence
- [ ] More adapters: React, Vue, Express/NestJS, Django/FastAPI, .NET
- [ ] Bug export to Jira and Azure Boards

## Project layout

```
graphqa/
  adapters/   spring.py · openapi.py · angular.py      framework knowledge
  core/       graph.py · tsexpr.py · contract.py · impact.py
  testing/    frontend.py (runs tests, coverage) · cases.py (test-case generation)
  bugs/       report.py (bug reports, GitHub export)
  web/        server.py · model.py · static/ (the app)
  store.py    tester's work: reviews, results, bugs (.graphqa/qa.json)
```

## Contributing

Issues and pull requests are welcome - especially **new adapters**. An adapter teaches GraphQA one framework
(how it declares endpoints, makes HTTP calls, injects dependencies or defines screens); see `graphqa/adapters/`.

### Running the tests

```bash
pip install -e ".[dev]"
pytest
```

`tests/fixtures/` holds two tiny apps written to contain the patterns GraphQA must handle (path constants,
context path, `inject()` and constructor DI, child-component outputs, lazy routes, OpenAPI) and two known
contract errors. A fix for a new pattern should come with a fixture that shows it.

## License

MIT © Ayla Kassis
