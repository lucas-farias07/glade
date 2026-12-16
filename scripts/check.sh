#!/usr/bin/env bash
# The commit suite: run this before every check-in.
#
#   scripts/check.sh          the fast suite: no real RNS, no network, a few seconds
#   scripts/check.sh --all    everything, including the slow and live tests (about a minute)
#
# Exits non-zero if any test fails. Test modules run side by side, one process each, so the
# wall time is about that of the slowest module. A test or class marked `@slow`
# (tests/__init__.py) is skipped unless --all is given. JOBS=n changes how many run at once.
set -u
cd "$(dirname "$0")/.."

PY="${PYTHON:-.venv/bin/python}"
[ -x "$PY" ] || PY=python3
if [ "${1:-}" = "--all" ]; then
    export GLADE_ALL_TESTS=1
elif [ $# -gt 0 ]; then
    echo "usage: scripts/check.sh [--all]" >&2
    exit 2
fi

out="$(mktemp -d)"
trap 'rm -rf "$out"' EXIT
# Safety net: nothing in the suite may touch the real data folder (tests/__init__.py also
# points GLADE_HOME at its own temporary folder and checks it).
export GLADE_HOME="$out/home"

modules="$(cd tests && ls test_*.py | sed 's/\.py$//')"
start=$(date +%s.%N)
printf '%s\n' $modules | xargs -P "${JOBS:-8}" -I{} sh -c \
    "'$PY' -m unittest tests.{} > '$out/{}.log' 2>&1; echo \$? > '$out/{}.rc'"
end=$(date +%s.%N)

failed=0
ran=0
skipped=0
for m in $modules; do
    if [ "$(cat "$out/$m.rc" 2>/dev/null)" != "0" ]; then
        failed=$((failed + 1))
        echo "=== FAILED: tests.$m"
        cat "$out/$m.log"
    fi
    n=$(sed -n 's/^Ran \([0-9]*\) test.*/\1/p' "$out/$m.log" | tail -1)
    ran=$((ran + ${n:-0}))
    k=$(sed -n 's/.*skipped=\([0-9]*\).*/\1/p' "$out/$m.log" | tail -1)
    skipped=$((skipped + ${k:-0}))
done

secs=$(awk "BEGIN { printf \"%.1f\", $end - $start }")
if [ "$failed" -ne 0 ]; then
    echo "check: $failed module(s) FAILED ($ran tests run, $skipped skipped, ${secs}s)"
    exit 1
fi
echo "check: OK, $ran tests, $skipped skipped, ${secs}s"
