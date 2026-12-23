#!/usr/bin/env bash
# Run trip, hysteresis, delay, and kickback benches for python / ngspice / spectre.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUTPUT_ROOT="${OUTPUT_ROOT:-${ROOT_DIR}/outputs}"
EXTRA_ARGS=()
SKIP_MISSING=0

BENCH_SCRIPTS=(
    run_trip.py
    run_hysteresis.py
    run_delay.py
    run_kickback.py
)

usage() {
    cat <<EOF
Usage: $(basename "$0") [OPTIONS] [-- EXTRA_ARGS...]

Run all comparator benches for each available engine under:
  \${OUTPUT_ROOT}/{python,ngspice,spectre}/

Each engine folder receives:
  trip_sweep.svg          hysteresis_sweep.svg
  delay_bench.svg         delay_vs_cload.svg (when --sweep-cload passed through)
  comparator_metrics.json

Options:
  --output-root DIR   Base output directory (default: ${ROOT_DIR}/outputs).
  --skip-missing      Skip ngspice/spectre when binaries are absent.
  --ideal             Pass --ideal to each bench script.
  --sweep-cload       Pass --sweep-cload to run_delay.py.
  -h, --help          Show this message.

Append ARGS after -- to every run (e.g. --offset-v 3e-3 --port-style differential).
EOF
}

SWEEP_CLOLOAD=0

while [[ $# -gt 0 ]]; do
    case "$1" in
        --output-root) OUTPUT_ROOT="$2"; shift 2 ;;
        --skip-missing) SKIP_MISSING=1; shift ;;
        --ideal) EXTRA_ARGS+=(--ideal); shift ;;
        --sweep-cload) SWEEP_CLOLOAD=1; shift ;;
        --) shift; EXTRA_ARGS+=("$@"); break ;;
        -h | --help) usage; exit 0 ;;
        *) EXTRA_ARGS+=("$1"); shift ;;
    esac
done

cd "${ROOT_DIR}"

if [[ -z "${LM_LICENSE_FILE:-}" && -f /eda/cadence/license.dat ]]; then
    export LM_LICENSE_FILE=/eda/cadence/license.dat
fi

VENV_DIR="${VENV_DIR:-${ROOT_DIR}/.venv}"
if [[ -x "${VENV_DIR}/bin/python" ]]; then
    PYTHON="${VENV_DIR}/bin/python"
elif command -v python3.12 >/dev/null 2>&1; then
    PYTHON=python3.12
elif command -v python3 >/dev/null 2>&1; then
    PYTHON=python3
else
    echo "error: python3 not found (run scripts/install_python.sh)" >&2
    exit 1
fi

if ! "${PYTHON}" -c "import comparator_model" 2>/dev/null; then
    export PYTHONPATH="${ROOT_DIR}/src${PYTHONPATH:+:${PYTHONPATH}}"
fi

run_bench() {
    local engine="$1"
    local script="$2"
    local out="${OUTPUT_ROOT}/${engine}"
    local -a delay_args=()

    if [[ "${engine}" != "python" ]]; then
        if [[ "${SKIP_MISSING}" -eq 1 ]]; then
            if [[ "${engine}" == "ngspice" ]] && ! command -v ngspice >/dev/null 2>&1; then
                echo "Skipping ngspice (${script}) — not on PATH."
                return 0
            fi
            if [[ "${engine}" == "spectre" ]]; then
                if ! command -v spectre >/dev/null 2>&1 \
                    && [[ ! -x /eda/cadence/SPECTRE241/tools/bin/spectre ]] \
                    && [[ ! -x /eda/cadence/SPECTRE231/tools/bin/spectre ]]; then
                    echo "Skipping spectre (${script}) — not on PATH."
                    return 0
                fi
            fi
        fi
    fi

    if [[ "${script}" == "run_delay.py" && "${SWEEP_CLOLOAD}" -eq 1 ]]; then
        delay_args+=(--sweep-cload)
    fi

    echo "=== ${engine}: ${script} ==="
    if ! "${PYTHON}" "${ROOT_DIR}/scripts/${script}" \
        --simulator "${engine}" \
        --output-dir "${out}" \
        "${EXTRA_ARGS[@]}" "${delay_args[@]}"; then
        if [[ "${engine}" == "python" ]]; then
            return 1
        fi
        echo "WARNING: ${engine}: ${script} failed; continuing batch."
        return 0
    fi
}

write_report() {
    local engine="$1"
    echo "=== ${engine}: REPORT.md ==="
    "${PYTHON}" "${ROOT_DIR}/scripts/run_analysis.py" \
        --simulator "${engine}" \
        --output-dir "${OUTPUT_ROOT}/${engine}" \
        --report-only || true
}

for engine in python ngspice spectre; do
    for script in "${BENCH_SCRIPTS[@]}"; do
        run_bench "${engine}" "${script}"
    done
    write_report "${engine}"
done

if [[ -f "${ROOT_DIR}/scripts/compare_engines.py" ]]; then
    echo "=== compare_engines.py ==="
    "${PYTHON}" "${ROOT_DIR}/scripts/compare_engines.py" \
        --output-root "${OUTPUT_ROOT}" \
        --check-parity || true
fi

echo "Batch complete under ${OUTPUT_ROOT}/"
echo "Open outputs/<engine>/REPORT.md for bench summaries."
echo "Open ${OUTPUT_ROOT}/COMPARE_REPORT.md for cross-engine spread."
