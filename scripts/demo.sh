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

echo "==> 3/5 build the knowledge graph"
graphqa analyze --backend spring-petclinic-rest --frontend spring-petclinic-angular --out .graphqa > /dev/null

echo "==> 4/5 run the frontend tests: results + what each test file executes (a few minutes)"
graphqa test --frontend spring-petclinic-angular --data .graphqa

echo "==> 5/5 open http://localhost:8765"
graphqa serve --data .graphqa
