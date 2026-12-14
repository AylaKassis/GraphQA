#!/usr/bin/env bash
# GraphQA demo on Spring PetClinic (Spring Boot REST API + Angular frontend).
# Needs: git, Python 3.10+, Node 20+.   Run from the GraphQA folder:  bash scripts/demo.sh
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DEMO="$ROOT/demo"
mkdir -p "$DEMO" && cd "$DEMO"

echo "==> 1/5 install GraphQA"
python3 -m pip install -q -e "$ROOT"

echo "==> 2/5 get the demo projects"
[ -d spring-petclinic-rest ]    || git clone -q --depth 1 https://github.com/spring-petclinic/spring-petclinic-rest.git
[ -d spring-petclinic-angular ] || git clone -q --depth 1 https://github.com/spring-petclinic/spring-petclinic-angular.git
(cd spring-petclinic-angular && npm install --no-audit --no-fund --silent)

echo "==> 3/5 detect the projects and write graphqa.yml (+ example user stories)"
[ -f graphqa.yml ] || graphqa init .
[ -d stories ] || cp -r "$ROOT/examples/petclinic/stories" stories

echo "==> 4/5 analyse + run the tests (a few minutes the first time)"
echo "==> 5/5 then open http://localhost:8765"
graphqa run
