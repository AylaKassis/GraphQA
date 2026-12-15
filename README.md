# GraphQA

**A graph-based QA agent that reads your code, so testers know what a change affects - and whether it is tested.**

![GraphQA demo](docs/demo.gif)

[![CI](https://github.com/AylaKassis/GraphQA/actions/workflows/ci.yml/badge.svg)](https://github.com/AylaKassis/GraphQA/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue)
![Version](https://img.shields.io/badge/version-0.3.0-blue) ![Status: early](https://img.shields.io/badge/status-early-orange)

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
| 📝 **User stories to standard** | BAs write stories and acceptance criteria in a guided form - or import the backlog from Azure Boards, Jira or any sheet (CSV / Excel) - attach wireframes, and get a live standards check (template, INVEST, Given/When/Then, unhappy paths, Definition of Ready). |
| 🧠 **Understands the stories - on your machine** | A built-in engine reads each story: who, what, on which data, the business rules and the failure cases. It matches the story to the journey in the code, shows where story and screen disagree, asks the questions a tester would ask, and turns every acceptance criterion into a test case. No account, no API key, no data leaves the machine; an optional local model (llama.cpp) adds a deeper reading, offline. |
| 🐞 **Bugs that say where to look** | One click from a failed test: steps, expected vs actual, screen, API calls, frontend *and* backend code locations. Export to Markdown or GitHub Issues. |

## How it works

```mermaid
flowchart LR
  subgraph CODE[The code]
    A[Backend repos<br/>REST · Feign · Kafka]
    B[Frontend repo<br/>Angular]
    T[Your tests]
  end
  subgraph BIZ[The business]
    S[User stories<br/>written in GraphQA or<br/>imported: CSV / Excel]
  end
  A -->|Graphify + Spring / OpenAPI adapters| G[(Knowledge graph)]
  B -->|Angular adapter: HTTP calls, DI,<br/>templates, routes| G
  T -->|per-file coverage| G
  G -->|contract matching| G
  G --> J[Journeys<br/>menu → screen → action]
  S --> U{{Understanding<br/>built-in · optional local model}}
  U -->|standards check| S
  U -->|match + gaps| J
  G --> I[Impact analysis]
  J --> C[Test cases<br/>per screen and<br/>per acceptance criterion]
  C --> R[Results]
  R --> X[Bugs with business impact<br/>→ Markdown · GitHub Issues]
```

1. **Code graph.** [Graphify](https://github.com/Graphify-Labs/graphify) parses both repositories locally (tree-sitter, ~40 languages, no LLM).
2. **Adapters fill the gaps a generic code graph can't see:** REST endpoints (Spring annotations or an OpenAPI contract),
   frontend HTTP calls and the URLs they build, Angular dependency injection, templates (which button calls which method),
   child-component events, signal forms, and lazy-loaded routes.
3. **Contract matching** links each frontend call to the backend endpoint it reaches - method + path, segment by segment,
   with path-variable types checked.
4. **Measured coverage** turns "which tests touch this?" into a fact: each test file is run alone with V8 coverage.
5. **Impact analysis** walks the graph from a change to everything that depends on it.
6. **Journeys** are the shortest paths in the app from the menu to an action that changes data (add, edit, delete).
7. **User stories** are written in GraphQA or imported from a backlog, checked against the standards, and *understood*
   (who, what, which data, business rules, failure cases) by a built-in engine - with an optional local model, offline.
8. **Stories meet the code:** each story is matched to the journey that fulfils it, the differences between story and
   screen are listed, and every acceptance criterion becomes a test case along that journey. A failed case becomes a bug
   that says which business need is broken and how valuable it is.

### Design principles

- **Evidence, not guesswork.** Every node and link records its file, line and how it was found (`EXTRACTED`, `INFERRED`, `MEASURED`).
- **Deterministic core.** The same change always gives the same impact, the same story the same reading. The optional
  local model only *suggests*, labelled, and a person decides.
- **Blind spots are reported, not hidden.** Runtime-only URLs, injection tokens, dynamic wiring: listed, never silently dropped.
- **The tester stays in charge.** Generated cases are proposals; reviews, edits and results are never overwritten by re-analysis.
- **Runs locally.** Your code never leaves your machine.

## Install

```bash
pipx install git+https://github.com/AylaKassis/GraphQA      # today
pipx install graphqa                                        # from PyPI, after the first release
```

or with Docker (no Python needed; Node is included for running your frontend's tests):

```bash
docker run --rm -it -p 127.0.0.1:8765:8765 -v "$PWD":/workspace ghcr.io/aylakassis/graphqa        # graphqa run
docker run --rm -it -v "$PWD":/workspace ghcr.io/aylakassis/graphqa init                         # any command
```

Requirements without Docker: Python 3.10+, and Node 20+ if you want GraphQA to run your frontend's tests.

## Quick start (5 minutes, on Spring PetClinic)

```bash
git clone https://github.com/AylaKassis/GraphQA.git
cd GraphQA
bash scripts/demo.sh        # installs, clones the demo apps, analyses, runs tests, opens http://localhost:8765
```

## Use it on your project

```bash
cd my-workspace                  # the folder that holds your frontend and backend(s)
graphqa init                     # detects them and writes graphqa.yml
graphqa run                      # analyse + run the tests + open http://localhost:8765
```

`graphqa init` finds the Angular frontend and the Spring / OpenAPI backends, then picks the backend(s)
that actually serve the frontend's API calls:

```
frontend: shop-web (angular)
backend:  shop-api (spring) - 5 endpoints, serves 4 of the frontend's calls  ✔
backend:  orders-api (spring+openapi) - 2 endpoints, serves 0 of the frontend's calls
wrote graphqa.yml
```

Steps one at a time: `graphqa analyze`, `graphqa test`, `graphqa serve` (they read `graphqa.yml`, or take
`--backend` / `--frontend` flags). From the command line only:

```bash
graphqa impact --repo my-api --file PetRestController --fn updatePet
```

## Configuration

`graphqa.yml` - generated by `graphqa init`, meant to be edited:

```yaml
project: shop
frontend:
  path: ./shop-web
backends:                       # one or more services (microservices behind a gateway are fine)
  - path: ./shop-api
  - path: ./orders-api
ignore: [legacy/]               # extra folders to keep out of the graph (docs/, dist/, build/ always are)
api:
  known_calls:                  # functions that return a base URL only known at run time
    apiBase: /shop/api
  rewrites:                     # gateway / proxy rules applied to frontend URLs before matching
    - { from: /api/v1, to: /orders/api/v1 }
links:                          # manual fixes: "this call goes to that endpoint"
  - { file: src/app/legacy/upload.ts, line: 42, endpoint: "POST /shop/api/products/{id}/image" }
out: .graphqa
```

**Repositories in the cloud.** `init` records each clone's `url` and `branch`; `graphqa fetch` (or `graphqa run --fetch`)
then clones or updates them - read only, fast-forward only, and a folder with local changes is skipped, never overwritten.
Git's own credentials are used. Where git has none (a CI runner, a fresh machine), add `token_env: NAME` to that repository:
GraphQA reads a **read-only** token from that environment variable at run time and never stores or prints it.

| Host | Read-only token |
|---|---|
| GitHub | fine-grained token, *Contents: Read* on the listed repositories |
| Azure DevOps | personal access token, *Code: Read* (in a pipeline use `$(System.AccessToken)`) |
| GitLab | project / personal token with `read_repository` |

**User stories** are Markdown files in `stories/` next to `graphqa.yml` (one file per story, wireframes in
`stories/wireframes/`), so they live in git with the code. The app's **Stories** tab is an editor on top of them.
Teams can adapt the standards check:

```yaml
stories:
  path: ./stories
  rules:
    disable: [M2]                 # e.g. no MoSCoW priority in this team
    vague_words: [smooth, snappy] # extra words to flag
    max_warnings: 1               # Definition of Ready: no must-fix and at most 1 warning
```

Example stories for the demo: [`examples/petclinic/stories`](examples/petclinic/stories).

**Import a backlog** (Azure Boards query export, Jira CSV / Excel export, or any sheet): in the app use
**Stories → Import CSV / Excel** (a preview shows the column mapping and what will be created or updated), or

```bash
graphqa stories import backlog.xlsx --dry-run   # what would happen
graphqa stories import backlog.xlsx             # write the stories
graphqa stories check --fail-if-not-ready       # Definition of Ready as a CI gate
```

Columns are recognised by name (ID / Issue key, Title / Summary, Description, Acceptance Criteria, Priority,
Business Value, Story Points, State); HTML from Azure is cleaned; bugs and tasks are skipped. The ID becomes the
story's `ref`, so importing again **updates** the stories and keeps what was added in GraphQA (wireframes, confirmed
journeys, notes). Examples: [`examples/petclinic/backlog`](examples/petclinic/backlog).

**Understanding, all local.** The built-in engine needs nothing to install and learns the project's words from the
code (entities and form fields of the journeys). Teach it your team's words:

```yaml
ai:
  synonyms:
    patient: pet          # the business says 'patient', the code says 'pet'
    mobile: telephone
  # optional local model (deeper reading, offline):  pip install "graphqa[ai]"  then  graphqa ai pull
  # model: /path/to/any-model.gguf
```

`graphqa ai pull` downloads an open-weights model once (Qwen3 4B, Apache-2.0, about 2.5 GB; `--small` for a 1.1 GB
model on small machines) - no account, no key. After that it runs offline inside GraphQA, on the CPU (a story takes
from a few seconds to about a minute, depending on the machine).

**The models are part of the project.** GraphQA keeps its own copy of each model in the release
[`models-v1`](https://github.com/AylaKassis/GraphQA/releases/tag/models-v1) of this repository, with the licenses,
and `graphqa ai pull` downloads from there first (the official Hugging Face repository is only the fallback). Every model
is pinned by sha256 in [`graphqa/ai/models.py`](graphqa/ai/models.py): a file that does not match is thrown away,
whichever server sent it. Companies can serve the same files from their own file server:
`graphqa ai pull --mirror https://files.example.com/graphqa-models` (or `GRAPHQA_MODEL_MIRROR`). Its suggestions (Given/When/Then
rewrites, missing scenarios, questions) are always labelled and only applied when a person clicks them.

When `init` meets a URL it cannot resolve from the code, it lists it inside `graphqa.yml` as a hint.
You rarely need to edit `links:` by hand: the app's **Blind spots** tab writes it for you (comments elsewhere in the file are kept).

**GitHub issues from bugs:** start the app with a fine-grained token that has "Issues: read and write":
`GITHUB_TOKEN=... graphqa serve` (GitHub Enterprise: also `GRAPHQA_GITHUB_API=https://HOST/api/v3`).

## In CI

```bash
graphqa analyze && graphqa check --report graphqa-check.md     # exit code 1 if a call gets 404 / 405
```

Ready-made pipelines that check out several repositories and publish the report:
[Azure DevOps](docs/ci/azure-pipelines.yml) · [GitHub Actions](docs/ci/github-actions.yml).

## Screenshots

| System connections | What does a change affect? |
|---|---|
| ![System connections](docs/system-map.png) | ![Impact](docs/impact.png) |
| **Test cases** (generated, reviewed by the tester) | **Results** (automated + manual) |
| ![Test cases](docs/test-cases.png) | ![Results](docs/results.png) |
| **Stories** (guided form, wireframes, journeys confirmed) | **Standards check** (every finding says why and how to fix it) |
| ![Stories](docs/stories.png) | ![Standards check](docs/stories-check.png) |
| **What GraphQA understood** (rules, failure cases, rewrites, questions - built-in, on this machine) | **Import a backlog** (Azure Boards / Jira / any sheet, with a preview) |
| ![Understood](docs/stories-understood.png) | ![Import](docs/import.png) |
| **Test cases from acceptance criteria** (story, value, journey and code as evidence) | **Optional local model** (missing scenarios and questions, offline, applied only by a person) |
| ![Story test cases](docs/story-cases.png) | ![Local model](docs/local-model.png) |
| **Journeys** (user journeys built from the code: menu → screens → the action that changes data) | |
| ![Journeys](docs/journeys.png) | |
| **Blind spots** (calls GraphQA could not match: link, mark as another service, or report) | **Service → service** (Feign, RestTemplate, WebClient, Kafka) |
| ![Blind spots](docs/blind-spots.png) | ![Services](docs/services.png) |
| **New bug** (pre-filled from the failed test) | **Bugs** (track, export) |
| ![New bug](docs/new-bug.png) | ![Bugs](docs/bugs.png) |

## Supported today

| Layer | Supported |
|---|---|
| Code graph | Any language Graphify supports |
| Backend API | Spring Boot annotations (incl. constants, context path, global prefixes), OpenAPI / Swagger contracts |
| Service → service | Feign clients, RestTemplate, WebClient, Kafka (`send` / `@KafkaListener`) |
| Repositories | local folders, or cloned / updated from GitHub, Azure DevOps, GitLab (`graphqa fetch`) |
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
- [x] **v0.2 - works on your project:** `init` / `run` / `graphqa.yml`, several services (REST, Feign, Kafka), gateway rules,
      `fetch` from cloud repos, blind-spot fixes in the app, `graphqa check` + CI templates, pipx / Docker, test suite
- [x] **v0.3 - stories that GraphQA understands:** journeys from the code, Stories editor with standards check and
      wireframes, import from CSV / Excel (Azure Boards, Jira, sheets), built-in understanding + optional local model
      (kept in the project, pinned), story ↔ journey matching, story-vs-screen gaps, test cases from acceptance criteria
- [ ] **v0.4 - business view:** direct Azure Boards / Jira sync (read only); views for testers (what to test first) and
      project managers (value delivered, release risk); checking rules in the code (is 'Name is required' validated?)
- [ ] **storyboards:** user journeys built from the code (as-is), edited by the BA into the to-be flow;
      business rules and missing error paths per step; real screenshots or low-fi wireframes; export to PDF;
      a journey becomes a UAT scenario and Given/When/Then acceptance criteria
- [ ] Backend coverage (JaCoCo) so impact shows backend tests too
- [ ] Impact of a pull request / git diff (changed lines → affected screens and tests), as a PR comment
- [ ] Local AI across the app: phrase test cases, draft root-cause hypotheses for bugs - always from graph evidence, offline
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

## Third-party models

The optional local AI uses open-weights models by the Qwen team (Alibaba Cloud), released under the Apache License 2.0:
[Qwen3-4B-GGUF](https://huggingface.co/Qwen/Qwen3-4B-GGUF) and
[Qwen2.5-1.5B-Instruct-GGUF](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF). GraphQA redistributes unchanged
copies with their licenses (see `NOTICE.md` in the `models-v1` release). GraphQA is not affiliated with the Qwen team.

## License

MIT © Ayla Kassis
