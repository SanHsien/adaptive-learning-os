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
if [[ "${1:-}" == "--cli-exit" ]]; then
  shift
  status=0
  "$MEDIA_PYTHON" -u tools/real_whisper_cli_exit.py "$@" || status=$?
  test "$(find "$test_base" -mindepth 1 -maxdepth 1 -type d -printf '%f\n')" = runner
  echo "Worker cgroup cleanup confirmed"
  exit "$status"
fi
if [[ "${1:-}" == "--fixed-quality" ]]; then
  shift
  status=0
  "$MEDIA_PYTHON" -u tools/real_whisper_fixed_quality.py --http "$@" || status=$?
  cat "$test_base/cpu.stat" "$test_base/memory.peak"
  test "$(find "$test_base" -mindepth 1 -maxdepth 1 -type d -printf '%f\n')" = runner
  echo "Worker cgroup cleanup confirmed"
  exit "$status"
fi
if [[ "${1:-}" == "--real-whisper" || "${1:-}" == "--pid-diagnostic" || "${1:-}" == "--compute-diagnostic" || "${1:-}" == "--batch-diagnostic" || "${1:-}" == "--timing-diagnostic" || "${1:-}" == "--beam-diagnostic" || "${1:-}" == "--thread-diagnostic" || "${1:-}" == "--vad-preload-diagnostic" || "${1:-}" == "--vad-isolation-diagnostic" ]]; then
  status=0
  if [[ "$1" == "--vad-isolation-diagnostic" ]]; then
    for isolated in 0 1; do
      echo "Diagnostic isolated VAD flag: $isolated"
      ADAPTIVE_DIAGNOSTIC_THREAD_COUNTS=1 ADAPTIVE_DIAGNOSTIC_ISOLATED_VAD="$isolated" \
        "$MEDIA_PYTHON" -u tools/real_whisper_http_smoke.py --duration-seconds 60 || status=$?
      test "$(find "$test_base" -mindepth 1 -maxdepth 1 -type d -printf '%f\n')" = runner
      echo "Worker cgroup cleanup confirmed for isolated VAD flag $isolated"
    done
  elif [[ "$1" == "--vad-preload-diagnostic" ]]; then
    for preload in 0 1; do
      echo "Diagnostic VAD preload flag: $preload"
      ADAPTIVE_DIAGNOSTIC_THREAD_COUNTS=1 ADAPTIVE_DIAGNOSTIC_PRELOAD_VAD="$preload" \
        "$MEDIA_PYTHON" -u tools/real_whisper_http_smoke.py --duration-seconds 60 || status=$?
      test "$(find "$test_base" -mindepth 1 -maxdepth 1 -type d -printf '%f\n')" = runner
      echo "Worker cgroup cleanup confirmed for VAD preload flag $preload"
    done
  elif [[ "$1" == "--thread-diagnostic" ]]; then
    for single_thread in 1 0; do
      echo "Diagnostic CPU single-thread flag: $single_thread"
      CT2_VERBOSE=1 ADAPTIVE_DIAGNOSTIC_THREAD_COUNTS=1 ADAPTIVE_DIAGNOSTIC_CPU_SINGLE_THREAD="$single_thread" \
        "$MEDIA_PYTHON" -u tools/real_whisper_http_smoke.py --duration-seconds 60 || status=$?
      test "$(find "$test_base" -mindepth 1 -maxdepth 1 -type d -printf '%f\n')" = runner
      echo "Worker cgroup cleanup confirmed for CPU single-thread flag $single_thread"
    done
  elif [[ "$1" == "--timing-diagnostic" ]]; then
    ADAPTIVE_DIAGNOSTIC_PHASE_TIMING=1 "$MEDIA_PYTHON" -u tools/real_whisper_http_smoke.py --duration-seconds 600 || status=$?
  elif [[ "$1" == "--beam-diagnostic" ]]; then
    for beam_size in 5 3; do
      echo "Diagnostic beam size: $beam_size"
      ADAPTIVE_DIAGNOSTIC_BEAM_SIZE="$beam_size" "$MEDIA_PYTHON" -u tools/real_whisper_http_smoke.py --duration-seconds 120 || status=$?
      test "$(find "$test_base" -mindepth 1 -maxdepth 1 -type d -printf '%f\n')" = runner
      echo "Worker cgroup cleanup confirmed for beam size $beam_size"
    done
  elif [[ "$1" == "--batch-diagnostic" ]]; then
    for batch_size in 2 4; do
      echo "Diagnostic batch size: $batch_size"
      ADAPTIVE_DIAGNOSTIC_BATCH_SIZE="$batch_size" \
        "$MEDIA_PYTHON" -u tools/real_whisper_http_smoke.py --duration-seconds 120 || status=$?
      test "$(find "$test_base" -mindepth 1 -maxdepth 1 -type d -printf '%f\n')" = runner
      echo "Worker cgroup cleanup confirmed for batch size $batch_size"
    done
  elif [[ "$1" == "--compute-diagnostic" ]]; then
    for compute_type in int8 float32; do
      echo "Diagnostic compute type: $compute_type"
      ADAPTIVE_DIAGNOSTIC_CPU_COMPUTE_TYPE="$compute_type" \
        "$MEDIA_PYTHON" -u tools/real_whisper_http_smoke.py --duration-seconds 60 || status=$?
      test "$(find "$test_base" -mindepth 1 -maxdepth 1 -type d -printf '%f\n')" = runner
      echo "Worker cgroup cleanup confirmed for $compute_type"
    done
  elif [[ "$1" == "--pid-diagnostic" ]]; then
    # The tracer stays in the runner cgroup; only the production worker enters its PID-limited group.
    trace="$(mktemp)"
    stack_args=()
    tracer="${ADAPTIVE_DIAGNOSTIC_STRACE:-strace}"
    if "$tracer" -k -o /dev/null true >/dev/null 2>&1; then
      stack_args=(-k)
    elif [[ -n "${ADAPTIVE_DIAGNOSTIC_STRACE:-}" ]]; then
      echo "Configured diagnostic tracer lacks native stack support" >&2
      rm -f "$trace"
      exit 1
    else
      echo "Native stack traces unavailable; recording failed clone calls only"
    fi
    ADAPTIVE_DIAGNOSTIC_THREAD_COUNTS=1 "$tracer" -f -ttt "${stack_args[@]}" -e trace=clone,clone3 -e status=failed -o "$trace" \
      "$MEDIA_PYTHON" -u tools/real_whisper_http_smoke.py --duration-seconds 60 || status=$?
    echo "Failed clone calls by errno:"
    awk '/clone(3)?\(/ && / = -1 / {for (i=1;i<NF;i++) if ($i=="-1") {print $(i+1); break}}' "$trace" | sort | uniq -c
    echo "First ten EAGAIN calls and native stacks:"
    awk '/clone(3)?\(/ {show=($0 ~ /EAGAIN/ && ++matches <= 10)} show {print}' "$trace"
    rm -f "$trace"
  else
    /usr/bin/time -v "$MEDIA_PYTHON" -u tools/real_whisper_http_smoke.py --duration-seconds 3600 || status=$?
  fi
  cat "$test_base/cpu.stat" "$test_base/memory.peak"
  test "$(find "$test_base" -mindepth 1 -maxdepth 1 -type d -printf '%f\n')" = runner
  echo "Worker cgroup cleanup confirmed"
  exit "$status"
else
  "$MEDIA_PYTHON" -m unittest discover -s tools -p 'test_*.py' -v
fi
