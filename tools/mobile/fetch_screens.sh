#!/bin/bash
# R60: download the merged "screens-r60" artifact of the latest Screen pipeline run into
# "Claude outputs/review/r60/" (gitignored): sheets/ (contact sheets per app per device), screens.md, and every capture.
#   tools/mobile/fetch_screens.sh [run-id]
set -euo pipefail
cd "$(dirname "$0")/../.."
RUN="${1:-$(gh run list --workflow screen-pipeline.yml --limit 1 --json databaseId --jq '.[0].databaseId')}"
OUT="${R60_OUT:-Claude outputs/review/r61}"
rm -rf "$OUT"; mkdir -p "$OUT"
gh run download "$RUN" --name screens-r60 --dir "$OUT"
echo "run $RUN -> $OUT"; tail -3 "$OUT/screens.md" 2>/dev/null || true
