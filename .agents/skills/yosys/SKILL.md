---
name: yosys
description: Synthesizable Verilog-2001 authoring and Yosys synthesis rules targeting the OpenSUSI TR-1um standard cell library.
tool: yosys
tool_version: "0.68"
---

# Yosys (`yosys` 0.68) Skill

## Purpose
Synthesize `rtl/*.v` to the official TR-1um `tr1um_os_sc_11t` Liberty library (`tr1um_os_sc_11t_typ_5v0_25c.lib`) with clean cell mapping and flat split ports for OpenROAD & KLayout LVS.

## Commands
- Run Stage 1 synthesis:
  ```bash
  bash flow/synth.sh
  ```
- Inspect cell statistics:
  - `output/logs/synth.log`
  - `output/reports/synth_stats.json`

## TR-1um Synthesizable RTL Rules
1. **ANSI Verilog-2001 port list required**: `scripts/validate.py` parses ANSI ports directly inside `module top (...);`.
2. **Single clock + async active-low reset (`rst_n`)**:
   - Maps cleanly to TR-1um `tr1um_os_sc_11t__DFFRB` and `tr1um_os_sc_11t__MUXDFFRB` cells via `dfflegalize` + `dffe_map.v`.
   - Always reset every flip-flop under `if (!rst_n)` so gate-level simulation never starts with `X`.
3. **No latches, no tri-state internals, no `initial` blocks for reset, no `#` delays in `rtl/`**.
4. **Avoid `dont_use` cells** (handled automatically by `synth.sh`): `tr1um_os_sc_11t__BUFTH`, `tr1um_os_sc_11t__DEL1`, `tr1um_os_sc_11t__RSLATCH`.
5. **Cell budget**: Keep `stdcell_count <= 600` (check `design.yaml` `targets.max_stdcells`) and minimize wide multipliers/dividers or deep mux trees that blow up 2-metal routing congestion.

## Debugging Failures
- `latch` inferred in `synth.log`: add a default assignment at the top of every `always @(*)` block and include `default:` in every `case`.
- `splitnets` / port mismatch: confirm `design.yaml` `design.top_module` matches `module <name>` in `rtl/top.v`.
