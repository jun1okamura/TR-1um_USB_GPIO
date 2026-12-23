#!/usr/bin/env bash
# ==============================================================================
# Full End-to-End GitHub-to-Silicon Pipeline Runner
# ==============================================================================
set -euo pipefail

FLOW_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${FLOW_DIR}/.." && pwd)"
cd "${REPO_ROOT}"

source "${FLOW_DIR}/common.sh"

echo "========================================================================"
echo " OpenSUSI x Google AI-Assisted Chip Design Platform — Full EDA Pipeline "
echo " Mode: ${DESIGN_MODE} | Top Cell: ${DESIGN_TOP_CELL} | PDK: ${PDK_NAME}"
echo "========================================================================"

if [[ "${DESIGN_MODE}" == "custom" ]]; then
    echo "=== [Custom / Analog Mode] Staging GDSII & SPICE into output/gds/ ==="
    if [[ -z "${DESIGN_CUSTOM_GDS}" || ! -f "${DESIGN_CUSTOM_GDS}" ]]; then
        echo "ERROR: design.custom.gds not found: '${DESIGN_CUSTOM_GDS}'" >&2
        exit 1
    fi
    cp -f "${DESIGN_CUSTOM_GDS}" "output/gds/${DESIGN_TOP_CELL}.gds"
    if [[ -n "${DESIGN_CUSTOM_SPICE}" && -f "${DESIGN_CUSTOM_SPICE}" ]]; then
        cp -f "${DESIGN_CUSTOM_SPICE}" "output/gds/${DESIGN_TOP_CELL}.cir"
    fi
    if [[ -n "${DESIGN_CUSTOM_TB_SPICE}" && -f "${DESIGN_CUSTOM_TB_SPICE}" ]]; then
        NGSPICE_BIN="${NGSPICE_BIN:-$(command -v ngspice || true)}"
        require_tool "ngspice" "${NGSPICE_BIN}"
        echo "=== [Custom / Analog Mode] Running ngspice testbench: ${DESIGN_CUSTOM_TB_SPICE} ==="
        "${NGSPICE_BIN}" -b "${DESIGN_CUSTOM_TB_SPICE}" 2>&1 | tee output/logs/analog_sim.log
    fi
    bash "${FLOW_DIR}/signoff.sh"
else
    bash "${FLOW_DIR}/synth.sh"
    bash "${FLOW_DIR}/floorplan.sh"
    bash "${FLOW_DIR}/place_route.sh"
    bash "${FLOW_DIR}/signoff.sh"
fi

echo "=== Post-Signoff Validation & MPW Submission Packaging ==="
python3 scripts/validate.py --stage post
python3 scripts/package.py

echo "========================================================================"
echo " PIPELINE COMPLETED: PASS (see output/reports/summary.json)"
echo "========================================================================"
