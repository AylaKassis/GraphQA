# Changelog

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
