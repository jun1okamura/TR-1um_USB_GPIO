# Custom / Analog / Mixed-Signal Workspace (`custom/`)

Use this directory when running **`TR-1um_MPW_template_2027`** in **`design.mode: "custom"`** — supporting **human full-custom design (KLayout + Xschem)**, **AI-assisted analog / mixed-signal design (`ngspice 45.2` + KLayout)**, and **hard-macro integration (e.g. SRAM + digital core)** with the **exact same official padframe and MPW sign-off flow** as digital RTL projects.

## 1. Frame Compatibility Rule (Required for Aggregation Site)

Your full-chip GDSII MUST instantiate one of the official TR-1um padframes from the mounted PDK submodule (`pdk/tr1um/libs.tech/klayout/tr1um-libraries/TR-1um_frame_25x25.gds`):
- `OSS_FRAME` / `OSS_FRAME_GIO` / `OSS_FRAME_TEG`
- Single top cell matching `design.top_cell` (`tr_1um_<project_id>`)
- Die size `2500 um x 2500 um`, DBU `0.001 um`, `FILL1 = 0`

## 2. Configure `design.yaml` for Custom / Analog Mode

```yaml
design:
  mode: "custom"
  top_module: "top"
  top_cell: "tr_1um_<project_id>"
  custom:
    gds: "custom/tr_1um_<project_id>.gds"
    spice: "custom/tr_1um_<project_id>.cir"      # Required when signoff.lvs.enabled is true
    tb_spice: "custom/tb_analog.spice"            # Optional ngspice batch testbench
```

## 3. Automated Sign-Off & Wix / Portal Submission (`custom_url`)

Push to GitHub (or run `bash flow/run_all.sh` locally inside `ghcr.io/opensusi/opensusi-eda:v0.5.0`):
1. If `tb_spice` is specified, `ngspice -b` runs automatically (`output/logs/analog_sim.log`).
2. `flow/signoff.sh` runs **MPW Precheck (`FILL1=0`, official `OSS_FRAME*`) → KLayout Full-Chip DRC (`0`) → KLayout Strict LVS (`Match`) → MDP & IP62 Mask DRC (`0`)**.
3. `.github/workflows/design-ci.yml` automatically uploads:
   - **`GDSII_MDP`** (`IP62_<project_id>.gds`, 90-day retention)
   - **`GDSII_drawing`** (`tr_1um_<project_id>.gds`, 90-day retention)
   - **`mpw-artifacts-<top_cell>`** (full sign-off reports, logs, and SHA256 manifest)
4. Copy the passing **GitHub Actions Run URL** (`https://github.com/<owner>/<repo>/actions/runs/<run_id>`) and submit it directly through the **OpenSUSI Wix / MPW Portal (`custom_url` route)** into `OpenSUSI/OpenSUSI_AI_MPW_TR2027_TEST`.

## 4. Integrating Hard Macros (e.g. SRAM) with an RTL Digital Core

When combining a custom SRAM / analog macro with a synthesized standard-cell core:
1. Run `design.mode: "rtl"` first with `design.floorplan` overrides in `design.yaml` (e.g., `num_rows: 8`, `row_origin_y_um: "bottom"`) to reserve open core area and generate `output/gds/<top_module>_core.gds` and its LVS SPICE netlist.
2. Assemble the digital core + SRAM/analog macro inside `OSS_FRAME_GIO` (using KLayout GUI or a KLayout Python script) and save the full-chip layout and netlist to `custom/tr_1um_<project_id>.gds` and `custom/tr_1um_<project_id>.cir`.
3. Switch `design.mode: "custom"`, run `bash flow/run_all.sh` to verify Precheck / DRC / Strict LVS / MDP & IP62 DRC (`0` errors), push to GitHub, and submit the passing Actions Run URL.
