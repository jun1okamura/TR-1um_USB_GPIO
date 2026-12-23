---
name: iverilog
description: RTL and post-synthesis Gate-Level simulation with Icarus Verilog (iverilog / vvp) and self-checking testbench rules for TR-1um.
tool: iverilog
tool_version: "12.0"
---

# Icarus Verilog (`iverilog` 12.0) Skill

## Purpose
Run functional RTL simulation and post-synthesis Gate-Level simulation (`-DGATE_LEVEL`) inside `flow/synth.sh`.

## Commands
- Full Stage 1 (Validate + RTL Sim + Synth + GL Sim):
  ```bash
  bash flow/synth.sh
  ```
- Quick RTL-only iteration:
  ```bash
  iverilog -g2005 -o output/work/sim_rtl.vvp \
      rtl/top.v verification/testbench/tb_top.v
  vvp output/work/sim_rtl.vvp
  ```

## Self-Checking Testbench Rules (Mandatory)
1. **Must print `PASS:` on stdout** when all checks succeed (`synth.sh` greps `PASS:` in `rtl_sim.log` and `gl_sim.log`).
2. **Must call `$fatal(1)` on any error** so non-zero exit codes immediately abort CI.
3. **Compatibility with Gate-Level Simulation (`-DGATE_LEVEL`)**:
   - Instantiate the DUT strictly via its top-level module ports (never peek into internal registers like `dut.acc` because synthesis flattens/renames internal nets).
   - Add a small sampling delay (`#10;` after `@(posedge clk);`) before checking outputs to tolerate gate propagation delays in `tr1um_os_sc_11t.v`.
   - Test asynchronous active-low reset (`rst_n = 0`) both at startup and mid-run.
4. **Verilog-2005 standard**: Use `-g2005` compatible syntax (avoid SystemVerilog-only constructs in `tb_top.v`).

## Debugging Failures
- Inspect `output/logs/rtl_sim.log` and `output/logs/gl_sim.log`.
- If RTL passes but GL fails: check for uninitialized registers (missing `rst_n` reset branch), combinational loops, or race conditions sampling at exact `posedge clk` without `#10`.
