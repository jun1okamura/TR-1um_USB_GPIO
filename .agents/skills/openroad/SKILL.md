---
name: openroad
description: OpenROAD Global Route, Detailed Route, and OpenSTA Static Timing Analysis (STA) execution and DRC/timing debugging for TR-1um.
tool: openroad
tool_version: "v2.0"
---

# OpenROAD (`openroad` v2.0) Skill

## Purpose
Execute 2-metal (`METAL1-METAL2`) Global Route, Guide Expansion, Detailed Route (`0` OpenROAD DRC required), and OpenSTA Static Timing Analysis (`wns_ns >= 0.0`).

## Commands
- Stage 2 (TR-1um placement + TAP2 + FILL3/FILL2):
  ```bash
  bash flow/floorplan.sh
  ```
- Stage 3 (OpenROAD GRT → Guide Expansion → DRT → GDS/SPICE):
  ```bash
  bash flow/place_route.sh
  ```
- Logs & reports:
  - `output/logs/floorplan.log`
  - `output/logs/global_route.log`
  - `output/logs/detailed_route.log`
  - `output/reports/openroad_route_drc.rpt`
  - `output/reports/sta.rpt`

## Troubleshooting Recipes
1. **OpenROAD Detailed Route DRC > 0 (`openroad_route_drc.rpt` non-empty)**:
   - TR-1um has only **2 routing metals (M1/M2)**, so routing congestion is the #1 failure mode for dense designs.
   - Fix A: Rebalance signal pins across N / S / W / E edges in `constraints/pin_order.cfg` so inputs and outputs sit near the logic that uses them (avoid clustering all buses on one edge).
   - Fix B: Simplify RTL mux trees, reduce high-fanout nets, or shrink bit-widths/register count to lower core site utilization (target `< 60%` for effortless 2-metal routing).
2. **Negative STA WNS (`sta_wns_ns < 0.0` in `sta.rpt`)**:
   - Read the worst max-delay path in `output/reports/sta.rpt`.
   - Pipeline long combinational paths (e.g., carry chains, comparators) by inserting a register stage.
   - Register top-level outputs directly from flip-flops to absorb `set_output_delay 15.0` and `set_load 0.562135`.
   - Ensure `constraints/timing.sdc` `CLK_PERIOD` matches `design.yaml` `targets.clock_period_ns`.
