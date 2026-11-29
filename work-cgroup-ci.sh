#!/usr/bin/env bash
set -euo pipefail
cgroup_path="$(awk -F: '$1 == 0 { print $3; exit }' /proc/self/cgroup)"
test -n "$cgroup_path"
scope_cgroup="/sys/fs/cgroup${cgroup_path}"
test_base="$scope_cgroup/adaptive-learning-os-tests"
runner_cgroup="$test_base/runner"
mkdir "$test_base"
mkdir "$runner_cgroup"

cleanup() {
  status=$?
  trap - EXIT
  if [[ -d "$runner_cgroup" ]]; then
    printf '%s' '-cpu -memory -pids' > "$test_base/cgroup.subtree_control"
    printf '%s' '-cpu -memory -pids' > "$scope_cgroup/cgroup.subtree_control"
    printf '%s' "$$" > "$scope_cgroup/cgroup.procs"
    rmdir "$runner_cgroup"
  fi
  rmdir "$test_base"
  exit "$status"
}
trap cleanup EXIT

# cgroup v2's no-internal-process rule requires the delegated scope to be
# empty before it can enable controllers for its child cgroups.
printf '%s' "$$" > "$runner_cgroup/cgroup.procs"
printf '%s' '+cpu +memory +pids' > "$scope_cgroup/cgroup.subtree_control"
printf '%s' '+cpu +memory +pids' > "$test_base/cgroup.subtree_control"

export ADAPTIVE_TRANSCRIBE_CGROUP="$test_base"
"$MEDIA_PYTHON" -m unittest discover -s tools -p 'test_*.py' -v
