#!/usr/bin/env bash
set -euo pipefail
cgroup_path="$(awk -F: '$1 == 0 { print $3; exit }' /proc/self/cgroup)"
test -n "$cgroup_path"
test_base="/sys/fs/cgroup${cgroup_path}/adaptive-learning-os-tests"
mkdir "$test_base"
trap 'rmdir "$test_base"' EXIT
export ADAPTIVE_TRANSCRIBE_CGROUP="$test_base"
"$MEDIA_PYTHON" -m unittest discover -s tools -p 'test_*.py' -v
