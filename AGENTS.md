# AGENTS.md — Common AI Agent Contract (OpenSUSI AI-Assisted Chip Design Platform)

This repository follows the standardized **OpenSUSI × Google AI-Assisted Chip Design Platform** template (`TR-1um_MPW_template_2027`), aligned 1:1 with the **OpenSUSI Aggregation Site** (`OpenSUSI/OpenSUSI_AI_MPW_TR2027_TEST`) on `ghcr.io/opensusi/opensusi-eda:v0.5.0`. All AI coding agents (Antigravity, Gemini, Claude Code, OpenAI Codex / GPT-6.3 Astra, CLI agents, etc.) MUST obey the governance policy, tool skills, and verification loop defined below.

---

## 1. Template Governance Policy (Prefix / Fixed vs. Designer Workspace)

Per OpenSUSI MPW submission rules, certain paths are **Prefix (Fixed / Platform-Managed)** so that CI/CD, GitHub Actions artifact sign-off (`GDSII_MDP` / `GDSII_drawing`), and MPW Shuttle Aggregation can process every designer's repository uniformly.

| Path | Policy | Agent Permission |
| :--- | :--- | :--- |
| Top-level folder structure | **Prefix (Fixed)** | Do NOT rename, remove, or reorganize standard folders |
| `AGENTS.md`, `GEMINI.md`, `CLAUDE.md` | **Prefix (Fixed)** | Read-only for chip designers / design agents |
| `tools/versions.yaml`, `.agents/skills/`, `.claude/skills`, `.codex/` | **Prefix (Fixed)** | Pinned container/tool/PDK versions, skills & agent config (do NOT modify) |
| `design.yaml` | **Prefix (Schema Fixed)** | Edit project/design values (incl. optional `design.floorplan` overrides) only; never break required keys or weaken `signoff.*` |
| `.github/` | **Prefix (Fixed)** | Do NOT modify CI/CD or sign-off gate workflows |
| `flow/`, `scripts/`, `pdk/` | **Platform-Managed** | Do NOT alter sign-off rules or bypass DRC/LVS/Precheck |
| `output/` | **CI / Flow Controlled** | Never hand-edit outputs; generated only by `flow/*.sh` |
| `docs/design-spec.md` | **Designer Workspace** | Source of truth for functional & PPA requirements |
| `reference/` | **Designer Workspace** | Designer reference materials (datasheets, specs, papers, diagrams) |
| `rtl/` | **Designer / AI Workspace** | Edit synthesizable Verilog / SystemVerilog here |
| `constraints/` | **Designer / AI Workspace** | Edit `timing.sdc` and `pin_order.cfg` within PDK limits |
| `verification/testbench/` | **Designer / AI Workspace** | Add/update self-checking testbenches here |
| `custom/` | **Designer / AI Workspace** | Full-custom, analog, or hard-macro / SRAM integration (`design.mode: "custom"`: GDSII using official `OSS_FRAME*`, LVS SPICE, optional `ngspice` testbench, generator scripts) |

> **1:1 Aggregation Site Compatibility**: The designer workspace (`design.yaml`, `docs/design-spec.md`, `rtl/`, `constraints/`, `verification/testbench/`) maps 1:1 to `designs/<project_id>/` in `OpenSUSI/OpenSUSI_AI_MPW_TR2027_TEST`. Keep `project.name == <project_id>`, `design.top_cell == tr_1um_<project_id>`, and `signoff.mdp.file == IP62_<project_id>.gds`.

---

## 2. Version-Coupled Tool Skills (Read Before Executing)

Consult `tools/versions.yaml` and the modular skills under `.agents/skills/` (kept identical with `OpenSUSI/OpenSUSI_AI_MPW_TR2027_TEST`):
- `.agents/skills/pdk-tr1um/SKILL.md` — TR-1um 1.0 um 2-metal rules (`tr1um_os_sc_11t__*` standard cells), 16-pad `OSS_FRAME_GIO` (14 signal + VDD/VSS), core budget, `FILL1 = 0`, `set_driving_cell -lib_cell tr1um_os_sc_11t__BUF_X2 -pin Y`.
- `.agents/skills/iverilog/SKILL.md` — RTL & Gate-Level (`-DGATE_LEVEL`) simulation & self-checking testbench conventions.
- `.agents/skills/yosys/SKILL.md` — Synthesis rules, Verilog-2001 style, active-low reset (`tr1um_os_sc_11t__DFFRB`/`MUXDFFRB`), latch prohibition.
- `.agents/skills/openroad/SKILL.md` — Floorplan, Global/Detailed Route, STA (`wns_ns >= 0.0`), routing congestion/DRC triage.
- `.agents/skills/klayout/SKILL.md` — DEF→GDS assembly, DRC/LVS/MDP/IP62 sign-off & violation report debugging.
- `.agents/skills/shuttle-signoff/SKILL.md` — End-to-end `flow/run_all.sh` execution and GitHub Actions (`GDSII_MDP` / `custom_url`) submission criteria.
- `.agents/skills/xls/SKILL.md` — *(On-demand only)* Google XLS (`DSLX` → IR → opt → equivalence check → Verilog-2001 codegen) workflow; use only when requested by the user or design spec.

---

## 3. Mandatory Design & Verification Loop

Before declaring any RTL or constraint change complete, an agent MUST execute and pass:

1. **Template & Schema Validation**:
   ```bash
   python3 scripts/validate.py --stage pre
   ```
2. **End-to-End Flow (`flow/run_all.sh`)**:
   - `flow/synth.sh`: RTL simulation (`iverilog`) → Yosys synthesis → Gate-level simulation (`iverilog -DGATE_LEVEL`)
   - `flow/floorplan.sh`: Floorplan, placement, TAP2 insertion, active decap fill (`FILL1 = 0` on TR-1um)
   - `flow/place_route.sh`: OpenROAD Global Route → Detailed Route (`0` OpenROAD DRC) → Full-chip GDSII + LVS SPICE
   - `flow/signoff.sh`: MPW Precheck (`FILL1 = 0`) → KLayout DRC (`0` violations) → KLayout LVS (`Match`, strict ports) → MDP & IP62 DRC (`0` violations) → OpenSTA summary
3. **Post-Signoff Gate & Artifact Packaging**:
   ```bash
   python3 scripts/validate.py --stage post
   python3 scripts/package.py
   ```
4. **Inspect Machine-Readable Telemetry & Submission Artifacts**:
   - Read `output/reports/summary.json` and confirm `"overall_status": "PASS"` across all required gates (`rtl_sim`, `synth`, `gl_sim`, `floorplan`, `route`, `precheck`, `drc`, `lvs`, `mdp_ip62`, `sta` for `mode: "rtl"`; or `precheck`, `drc`, `lvs`, `mdp_ip62` for `mode: "custom"`), `fill1_count == 0`, `klayout_drc_errors == 0`, `ip62_drc_errors == 0`, `lvs_match == true`, and `sta_wns_ns >= 0.0`.
   - Confirm `output/gds/<signoff.mdp.file>` (`GDSII_MDP`), `output/gds/<top_cell>.gds` (`GDSII_drawing`), and `output/package/SHA256SUMS.txt` are generated cleanly for GitHub Actions CI (`custom_url` submission via OpenSUSI MPW Portal).

---

## 4. Synthesizable RTL Rules

- Use clean, portable **Verilog-2001** (ANSI port declarations) with a single top module matching `design.yaml` (`design.top_module`).
- Avoid latches, combinational loops, `initial` blocks for hardware reset, tri-state internals, and unsynthesizable delays (`#`) in `rtl/`.
- Prefer synchronous design with a single clock (`clk`) and explicit async active-low reset (`rst_n` maps cleanly to `tr1um_os_sc_11t__DFFRB` / `MUXDFFRB` on TR-1um).
- Every top-level module port MUST appear in `constraints/pin_order.cfg` with matching bit-width and direction (`IN` / `OUT`).
- Never waive, mask, or skip DRC, LVS, Precheck, or testbench failures.
- Never commit generated build outputs under `output/` or heavy temporary binaries (`.oas`, `.def`, `.vcd`, `.vvp`, `.lyrdb`, `.lvsdb`, `.tar.gz`) to Git. (Designer-authored full-chip GDSII/SPICE under `custom/` is permitted only for `design.mode: "custom"`.)
