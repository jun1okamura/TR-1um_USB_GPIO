---
name: shuttle-signoff
description: End-to-end 10-gate sign-off execution, telemetry verification, and GitHub Actions (GDSII_MDP / custom_url) submission criteria for OpenSUSI Aggregation Site.
tool: shuttle-signoff
tool_version: "1.0"
---

# Shuttle Sign-Off & MPW Submission Skill

## Full End-to-End Command
```bash
bash flow/run_all.sh
```

This executes in order:
1. `flow/synth.sh` — `validate.py --stage pre` → RTL Sim → Yosys Synth → Gate-Level Sim (skipped in `design.mode: "custom"`)
2. `flow/floorplan.sh` — TR-1um 12-row vertically equalized placement (configurable via `design.floorplan`), 4 `TAP2` columns, `FILL3`/`FILL2` decap fill (`FILL1=0`)
3. `flow/place_route.sh` — OpenROAD GRT → Guide Expansion → DRT (`0` DRC) → Full-Chip GDSII + LVS SPICE
4. `flow/signoff.sh` — Precheck → KLayout DRC → Strict LVS → MDP & IP62 DRC → OpenSTA → `output/reports/summary.json`
5. `scripts/validate.py --stage post` + `scripts/package.py` — Validates all gates and generates `output/package/submission.json`, `output/package/manifest.json`, and `output/package/SHA256SUMS.txt`

## Mandatory Exit Criteria (MPW Submission Ready)
Inspect `output/reports/summary.json`:
- `"overall_status": "PASS"`
- All required gates `"PASS"` (all 10 gates for `mode: "rtl"`, or `precheck`/`drc`/`lvs`/`mdp_ip62` for `mode: "custom"`)
- `openroad_drc == 0`, `klayout_drc_errors == 0`, `lvs_match == true`, `ip62_drc_errors == 0`
- `sta_wns_ns >= 0.0` (for `mode: "rtl"`), `fill1_count == 0`
- `output/gds/<signoff.mdp.file>` (`GDSII_MDP`) and `output/gds/<top_cell>.gds` (`GDSII_drawing`) are generated cleanly.

## Submitting to `OpenSUSI/OpenSUSI_AI_MPW_TR2027_TEST`
- **Wix / MPW Portal Submission via GitHub Actions Run URL (`custom_url`)**:
  1. Push your design to GitHub and wait for `.github/workflows/design-ci.yml` to pass (uploads `GDSII_MDP` and `GDSII_drawing` artifacts).
  2. Copy the passing GitHub Actions Run URL (`https://github.com/<owner>/<repo>/actions/runs/<run_id>`) and submit it with your confirmed order at `https://www.opensusi.org/mpw-submission`.
