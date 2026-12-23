---
name: pdk-tr1um
description: Physical, padframe, standard-cell, and routing constraints for the OpenSUSI TR-1um 1.0 um 2-Metal 5.0 V CMOS PDK (tr1um_os_sc_11t).
tool: pdk-tr1um
tool_version: "v2.2701.1"
---

# OpenSUSI TR-1um PDK Skill

## Technology Summary (`pdk/profiles/tr1um.yaml`)
- **Canonical Upstream PDK**: `OpenSUSI/TR-1um` (tag `v2.2701.1`, commit `79d27a1`, `libs.ref/tr1um_os_sc_11t/` + `libs.tech/`).
- **Standard Cell Library**: `tr1um_os_sc_11t` — ALL standard cell names carry the **`tr1um_os_sc_11t__`** prefix (e.g., `tr1um_os_sc_11t__BUF_X2`, `tr1um_os_sc_11t__DFFRB`, `tr1um_os_sc_11t__MUXDFFRB`, `tr1um_os_sc_11t__TAP2`, `tr1um_os_sc_11t__FILL3`, `tr1um_os_sc_11t__FILL2`).
- **SDC driving cell rule**: Always write `set_driving_cell -lib_cell tr1um_os_sc_11t__BUF_X2 -pin Y $all_inputs_no_clk` in `constraints/timing.sdc` (do NOT use unprefixed `BUF_X2`).
- **Process**: 1.0 um CMOS, **2 routing metals (`METAL1`, `METAL2`)**, **5.0 V** nominal VDD.
- **Die size**: `2500 um x 2500 um` (centered at `(0,0)`, bbox `(-1250, -1250)` to `(1250, 1250)`).
- **Core area**: `1840 um x 1840 um`, default **`12 rows x 3 segments`** vertically equalized (`y = 86.4 .. 1749.6 um`, pitch `145.8 um`, `4` vertical `tr1um_os_sc_11t__TAP2` power columns), `5.4 um` site width, **`3,900` usable logic sites** total.
- **Parameterized ROW floorplan (optional)**: Standard-cell ROW layout can be overridden via `design.floorplan` in `design.yaml` (`num_rows`, `row_origin_y_um` as a `5.4 um` grid multiple or `"center"`/`"bottom"`/`"top"`, `row_pitch_um` >= `86.4 um`). Hard macros (e.g., custom SRAM blocks) are integrated via `design.mode: "custom"`.
- **Top cell naming rule**: Must start with `tr_1um_` and match `project.name` (e.g., `tr_1um_<project_id>`), with `signoff.mdp.file: IP62_<project_id>.gds`.

## Padframe (`OSS_FRAME_GIO` — 16 Pads Total)
Always include all 16 pads in `constraints/pin_order.cfg` (mark unused signal pads as `UNUSED` with placeholder signal `-`):
- **Power Pads (FIXED, never assign signals)**:
  - `P16` (North): `VDD` (`POWER`)
  - `P8` (South): `VSS` (`POWER`)
- **14 Signal Pads Available (`IN`, `OUT`, or `UNUSED`)**:
  - **North (`N`)**: `P1`, `P2`, `P15`
  - **West (`W`)**: `P3`, `P4`, `P5`, `P6`
  - **South (`S`)**: `P7`, `P9`, `P10`
  - **East (`E`)**: `P11`, `P12`, `P13`, `P14`

> **Hard Limit**: A TR-1um design can have **at most 14 total scalar I/O pins** (including `clk` and `rst_n`). If the specification asks for wide buses, serialize/multiplex them to fit within 14 signal pads.

## Critical Physical Rules
1. **`FILL1 = 0` mandatory**: TR-1um active decap fill uses only `FILL3` and `FILL2` (enforced by `scripts/tr1um_place.py` and checked by `scripts/pre_check.py`).
2. **No tie cells (`tie_cells_supported: false`)**: Avoid assigning top-level output ports directly to `1'b0` or `1'b1`.
3. **Target utilization**: Stay below `80%` (`design.yaml` hard cap), ideally `< 50–60%` for clean 2-metal routing with zero OpenROAD DRC.
4. **Typical clock frequency**: 5–15 MHz (`100 ns` = `10 MHz` default in `timing.sdc`).
