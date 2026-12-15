#!/bin/sh
# The gate: every test in tests/ (Python, standard library unittest). Exits non-zero on any failure.
# Add a new test file as tests/test_<area>.py; it is picked up here automatically.
set -e
cd "$(dirname "$0")/.."
if ls tests/test_*.py >/dev/null 2>&1; then
	python3 -m unittest discover -s tests -p 'test_*.py' -t .
else
	echo "no tests yet"
fi
