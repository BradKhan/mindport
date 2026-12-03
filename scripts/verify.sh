#!/usr/bin/env bash
# verify.sh — the only accepted proof for this repo.
set -euo pipefail
cd "$(dirname "$0")/.."

python3 -m json.tool contracts/task.schema.json >/dev/null
python3 -m json.tool contracts/evidence.schema.json >/dev/null
echo "contracts: valid JSON"

if [ -d tests ]; then
  python3 -m pytest -q tests
else
  echo "tests: absent on this branch (implementation lives on PR #7) — schema check only"
fi
