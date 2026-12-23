# CLAUDE.md — Claude Code Chip Design Agent Instructions

> **Policy: PREFIX (Fixed by OpenSUSI)** — This file adapts the common contract in `AGENTS.md` for Claude Code while keeping `AGENTS.md` and `.agents/skills/` as the single source of truth.

@AGENTS.md

---

## Operating Context & Skills

1. **Read First (Always)**:
   - `design.yaml` — Active PDK (`pdk.name`), `design.mode` (`"rtl"` or `"custom"`), `top_module`, `top_cell`, clock period, utilization & cell budget.
   - `pdk/profiles/tr1um.yaml` — Physical die/core limits, 2-metal stack, standard cells (`tr1um_os_sc_11t__*`), padframe (`OSS_FRAME_GIO`).
   - `docs/design-spec.md` and `reference/` — Functional specification, pinout, acceptance criteria, and reference materials.
   - `constraints/pin_order.cfg` and `constraints/timing.sdc` — I/O pad assignments and timing constraints.
   - Version-coupled EDA skills under `.claude/skills/*/SKILL.md` (symlinked to `.agents/skills/*/SKILL.md`):
     - `.agents/skills/pdk-tr1um/SKILL.md`
     - `.agents/skills/iverilog/SKILL.md`
     - `.agents/skills/yosys/SKILL.md`
     - `.agents/skills/openroad/SKILL.md`
     - `.agents/skills/klayout/SKILL.md`
     - `.agents/skills/shuttle-signoff/SKILL.md`
     - `.agents/skills/xls/SKILL.md` *(on-demand only — use when instructed)*

2. **Allowed Modification Scope**:
   - `rtl/*.v`
   - `constraints/timing.sdc`
   - `constraints/pin_order.cfg`
   - `verification/testbench/*.v`
   - `custom/*` (when `design.mode == "custom"` — full-custom, analog, or hard-macro / SRAM integration with official `OSS_FRAME*`)
   - Values inside `design.yaml` (including optional `design.floorplan` overrides; never delete required schema keys or weaken `signoff.*` flags)
   - Never modify `flow/`, `scripts/`, `pdk/`, `.github/`, `tools/versions.yaml`, `.agents/`, `.claude/`, `.codex/`, `AGENTS.md`, `GEMINI.md`, or `CLAUDE.md` during a chip design run.

---

## Iterative PPA & Sign-Off Optimization Loop

Execute this closed-loop workflow until all required gates PASS and PPA targets are satisfied:

1. **Spec Analysis**: Read `docs/design-spec.md`, `reference/`, `design.yaml`, `pdk/profiles/tr1um.yaml`, and relevant `.agents/skills/*/SKILL.md`.
2. **Author / Refine**: Edit `rtl/top.v`, `constraints/timing.sdc`, `constraints/pin_order.cfg`, and `verification/testbench/tb_top.v` (or `custom/*` for `design.mode: "custom"`).
3. **Run Standardized EDA Pipeline**:
   ```bash
   bash flow/run_all.sh
   ```
   *(If local EDA tools are not installed, run inside the pinned container: `docker run --rm --platform linux/amd64 -v "$PWD:/work" ghcr.io/opensusi/opensusi-eda:v0.5.0 bash flow/run_all.sh`.)*
4. **Inspect Telemetry**: Read `output/reports/summary.json` and confirm `"overall_status": "PASS"`, `fill1_count == 0`, `klayout_drc_errors == 0`, `lvs_match == true`, `ip62_drc_errors == 0`, and (for `mode: "rtl"`) `openroad_drc == 0`, `sta_wns_ns >= 0.0`, `utilization_pct <= max_utilization_pct`.
5. **Targeted Iteration**: On any failure, inspect the corresponding log in `output/logs/` (`rtl_sim.log`, `gl_sim.log`, `route.log`, `drc.log`, `lvs.log`, `sta.log`), fix the root cause in the designer workspace, and re-run until PASS.
6. **MPW Ready**: Run `python3 scripts/validate.py --stage post` and `python3 scripts/package.py`, then push to GitHub so `.github/workflows/design-ci.yml` publishes `GDSII_MDP` & `GDSII_drawing` artifacts for MPW Portal submission.

---

## Reporting Format

After each iteration, report concisely:
- **Status**: `PASS` / `FAIL` across `[Validate, RTL Sim, Synth, GL Sim, Floorplan, Route, Precheck, DRC, LVS, MDP/IP62, STA]`
- **PPA Metrics**: Cell count, FF count, core site utilization (%), routed wirelength (µm), vias, WNS (ns) / estimated Fmax (MHz)
- **Next Action**: Specific RTL/constraint fix if iterating, or confirmation that the design is MPW submission ready.
