#!/usr/bin/env bash
# Compare the four sample supplier quotes, with the cost build-up shown.
set -euo pipefail
cd "$(dirname "$0")"
python3 -m unittest discover -s tests -t . -q
echo
python3 -m quotecmp compare --explain all
