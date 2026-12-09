# GraphQA

**A graph-based QA agent.** Point it at a backend and a frontend; it builds a knowledge graph of how they
connect - from a REST endpoint, through services and dependency injection, to the buttons and screens a
user touches - then answers the tester's first question about any change: *what does this affect, and is it tested?*

```
CHANGE: PetRestController.updatePet()                         [backend]
  <- PUT /petclinic/api/pets/{petId}                          [API contract]
    <- PetService.updatePet()                                 [frontend service]
      <- PetEditComponent.petForm                             [signal form]
        <- <form [formRoot]>, <input [formField]> ...         [UI elements]
screens: /pets/:id/edit
```

Everything above is **deterministic and traceable**: each link points to a file and line. No LLM is needed
to build the graph; AI is used later only to *phrase* test cases from that evidence.

![System connections](docs/system-map.png)

| What does a change affect? | API contract |
|---|---|
| ![Impact](docs/impact.png) | ![Contract](docs/contract.png) |

| Test cases (generated from the graph, reviewed by the tester) | Results (automated + manual) |
|---|---|
| ![Test cases](docs/test-cases.png) | ![Results](docs/results.png) |

| New bug (pre-filled from the failed test case) | Bugs (track, export to GitHub Issues) |
|---|---|
| ![New bug](docs/new-bug.png) | ![Bugs](docs/bugs.png) |

## Status
Early development (v0.1). Adapters so far:

| Layer | Supported |
|---|---|
| Code graph | any language [Graphify](https://github.com/Graphify-Labs/graphify) supports (tree-sitter) |
| Backend API | Spring Boot annotations, OpenAPI / Swagger contracts |
| Frontend | Angular: HttpClient/fetch, `inject()` + constructor DI, templates, outputs, signal forms, routes |

## Try it
```bash
pip install -e .
graphqa analyze --backend path/to/api --frontend path/to/web --out .graphqa
graphqa impact  --graph .graphqa/graph.json --repo <backend-folder> --file PetRestController --fn updatePet
graphqa test    --frontend path/to/web --data .graphqa   # run the tests: results + which functions each test file executes
graphqa serve   --data .graphqa          # web app on http://localhost:8765 (runs locally, no code leaves your machine)

# optional: create GitHub issues from bugs (fine-grained token with "Issues: read and write")
GITHUB_TOKEN=... graphqa serve --data .graphqa       # GitHub Enterprise: also set GRAPHQA_GITHUB_API=https://HOST/api/v3
```

Demo projects: [spring-petclinic-rest](https://github.com/spring-petclinic/spring-petclinic-rest) +
[spring-petclinic-angular](https://github.com/spring-petclinic/spring-petclinic-angular).

## Roadmap
- [x] Cross-repo knowledge graph (contract, DI, templates, routes)
- [x] Web app: system connections map, impact view, API contract table
- [x] Measured coverage per test file (Vitest / Angular unit-test builder) - JaCoCo next
- [x] Test cases: generated with evidence, reviewed/edited by the tester, manual results; automated results
- [x] Bugs: created from a failed test case or automated test with evidence (screens, API, frontend + backend code), status workflow, Markdown and GitHub Issues export
- [ ] Bug export to Jira / Azure Boards
- [ ] Backend test coverage (JaCoCo) and more adapters (React, Express, Django...)
- [ ] AI layer: phrase test cases, suggest edge cases, draft root-cause hypotheses - always from graph evidence
