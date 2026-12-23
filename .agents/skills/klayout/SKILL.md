---
name: klayout
description: KLayout GDSII assembly, MPW Precheck, Full-Chip DRC, Strict LVS, and MDP/IP62 Mask DRC.
tool: klayout
tool_version: "0.30.13"
---

# KLayout (`klayout` 0.30.13) Skill

## Purpose
Assemble full-chip TR-1um GDSII (`<top_cell> -> OSS_FRAME -> <top_module>`) and run full sign-off verification (Precheck, DRC, Strict LVS, MDP & IP62 DRC).

## Commands
- Full Stage 4 Sign-Off:
  ```bash
  bash flow/signoff.sh
  ```

## Sign-Off Acceptance Rules (Zero Waivers)
- **Precheck (`precheck.log`)**: Must report `PRECHECK PASS` (exact top cell name `tr_1um_<project_id>`, `DBU = 0.001 um`, die bbox `(-1250,-1250)-(1250,1250) um`, `OSS_FRAME` present, `FILL1 = 0`).
- **Full-Chip DRC (`drc.lyrdb`)**: `0` violations (`<visited>false</visited>` count == `0`).
- **Strict LVS (`lvs.lvsdb` / `lvs.log`)**: Must report `Congratulations! Netlists match.` with `strict_ports: true`.
- **MDP & IP62 DRC (`ip62_drc.lyrdb`)**: `0` violations on `IP62_<project_id>.gds`.

## Troubleshooting Failures
- **Precheck fails on top cell name**: Verify `design.yaml` `design.top_cell` matches `tr_1um_<project_id>`.
- **DRC violations in `drc.lyrdb`**: Parse `<category>` and `<value>` entries in `output/reports/drc.lyrdb`; usually caused by an OpenROAD routing jog near a pad or high local congestion — rebalance `pin_order.cfg` or reduce core density.
- **LVS mismatch in `lvs.log`**: Check for floating/unconnected top-level ports or constant-tied outputs (`assign out = 1'b0;` can create unbuffered power-rail ties in TR-1um because `tie_cells_supported: false` — drive outputs from registers or gated logic instead).
