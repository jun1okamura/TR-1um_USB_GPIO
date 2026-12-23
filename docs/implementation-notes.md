# Implementation & Verification Notes (`docs/implementation-notes.md`)

Concise engineering summary of the TR-1um USB 1.1 Low-Speed GPIO (`v5c_ack`) physical implementation, sign-off, 3.3 V SPICE checks, and repository layout.

---

## 1. Architecture Evolution: 8-bit Bidir → 4-out / 4-in (`v5c_ack`)

- The initial 8-bit bidirectional design (preserved in [`reference/top_8b_bidir_ref.v`](../reference/top_8b_bidir_ref.v) and [`reference/tb_8b_bidir_ref.v`](../reference/tb_8b_bidir_ref.v)) synthesized to `~774` standard cells (`~4,221` sites), exceeding the routable 2-Metal (`M1`/`M2`) ceiling of OpenROAD DRT on TR-1um's `1840 × 1840 µm` core.
- Experiments with custom macros (`macro_rom_array` back-to-back NMOS zero-`M2` ROM, `macro_gpio8_ep`, `macro_shreg8_ep`, `macro_addr7_cmp_ep`, `macro_usb_sync_ep`, `macro_reqval8`), Google XLS (`opt_main`), and resetless DFFs (same `12`-site width as `DFFRB` in `tr1um_os_sc_11t`) did not close the 2-Metal congestion gap for full 8-bit bidir. *(Earlier macro prototypes are backed up locally in gitignored `output/work/archive_experiments/`.)*
- Switching to **4-bit output + 4-bit input** (`v5c_ack`) while retaining full **18B Device + 18B Config descriptors**, `SET_ADDRESS`, `SET_CONFIGURATION`, `GPIO_WRITE`, `GPIO_READ`, `STALL`, and USB Bus Reset reduced the core to **`598` stdcells (`75` FFs)** using:
  - Combinational `tx_is_ack = (pkt_pid == P_DATA0) || (pkt_pid == P_DATA1)` (`0` extra FFs).
  - Precomputed CRC-16 constants for descriptors and closed-form parity CRC for 1-byte `GPIO_READ`.
  - Direct pad aliases: `usb_pu_en = rst_n` (`P2 ↔ P15`) and `usb_dp_hiz = usb_dm_hiz` (`P3 ↔ P4`).

---

## 2. Key Physical Routing & Sign-Off Fixes

1. **12-Row Floorplan + Even-Whitespace `M2` Spreading**:
   - `12` rows at `145.8 µm` pitch (`86.4 µm` 16-track `M1` channels) with even 2-site whitespace gaps (`FILL1 = 0`) eliminated `M2` pin-crossing hotspots and converged OpenROAD DRT to **`0` DRC violations** at `iter 24` (`2m59s`, `463,455 µm` WL, `3,152` VIA1).
   - `insbuf` was intentionally skipped because adding `+2 BUF_X2` cells sharply increased `M2` congestion.
2. **Exact-Width `TAP2` `M2` Power-Column Blockages**:
   - Because `TAP2` LEF only blocks inside rows (not channels), exact-width `M2` `BLOCKAGES` were placed on the 4 power columns (`22.6..31.4`, `616.6..625.4`, `1216.0..1224.8`, `1810.0..1818.8 µm`) to prevent channel shorts while avoiding `0.002 µm` kissing errors.
3. **Full-Chip Assembly ([`custom/assemble_4o4i.py`](../custom/assemble_4o4i.py))**:
   - Wraps the routed core inside official `OSS_FRAME_GIO` (`custom/tr_1um_usb_gpio.gds` & `custom/tr_1um_usb_gpio.cir`).
   - Adds full `M1`/`M2` power mesh, East `HIZ_VDD` vertical `M2` bus (`P11..P14`), dynamic `HIZ` on `P3/P4`, and two alias bridges (`P3:HIZ ↔ P4:HIZ` on `M2`, `P2:PAD ↔ P15:OUT` on `M1`).
   - Note on `summary.json`: Because `design.mode: "custom"` is active, `flow/run_all.sh` runs `precheck`, `drc`, `lvs`, and `mdp_ip62` (`all PASS`, `overall_status: "PASS"`) and records digital-flow keys as `SKIP`. RTL Sim, GL Sim (`-DGATE_LEVEL`), OpenROAD DRT (`0` DRC), and OpenSTA (`+1.467 ns` @ `40.0 ns`) were run separately and all passed.

---

## 3. 3.3 V `ngspice-45.2` Verification Summary

Executed against the signed-off netlist [`custom/tr_1um_usb_gpio.cir`](../custom/tr_1um_usb_gpio.cir) using official `IP62` BSIM3 models (`models_clean.lib`, no extracted wire RC PEX):

1. **Critical Path (`_1147_ → _1188_`, lumped fanout caps `800f/250f/250f/150f/100f/100f`)**:
   - `5.0 V`: `22.81 ns` (`1.00×`)
   - **`3.3 V`: `36.14 ns` (`1.58×`, `+47.2 ns` margin vs `83.33 ns`)**
   - `3.0 V`: `41.32 ns` (`1.81×`, `+42.0 ns` margin vs `83.33 ns`)
   - Scaling OpenSTA's conservative 5.0 V arrival (`35.100 ns`): **`~55.6 ns` @ 3.3 V** (`+27.7 ns`), **`~63.6 ns` @ 3.0 V** (`+19.7 ns`).
2. **`OSS_ESD_5V_DIO` Dynamic `HIZ` @ 3.3 V (`C_L = 10 pF`)**:
   - Hi-Z input (`HIZ = 3.3 V`): `v_in_hi = 3.300 V`, `v_in_lo = 201 nV`, `i_in_hi = 0.54 nA`, `i_in_lo = -0.45 nA`.
   - Output (`HIZ = 0 V`): `v_out_hi = 3.300 V`, `v_out_lo = 7.8 nV`, `i_out_hi = -34.0 nA`, `i_out_lo = -20.3 nA`, `t_rise = 22.74 ns`, `t_fall = 22.56 ns`.
3. **Full-Chip Transient @ 3.3 V (`598` stdcells + `14` ESD pads, `0..250 ns`, 12 MHz clk)**:
   - Reset (`t = 40 ns`, `rst_n = 0`): `P15 = 1.87 nV`, `P5 = 1.87 nV`, `i_40 = -36.0 nA`.
   - Reset release (`t = 62 ns`): `P15` charges `10 pF` (`i_p15 = -234.9 µA` @ `90 ns`), reaches **`3.300 V`** by `t = 160 ns`.
   - USB J idle (`t = 240 ns`): `P5 = 1.88 nV`, `P6..P10 = 1.88 nV`, `P3 = 0.000 V`, `P4 = 3.300 V`.

### Open / Noted Items
- **Post-reset `I(VVDD)`**: After reset release, `i_160 = -77.5 µA` (`@160 ns`) and `i_vdd_idle = +79.2 µA` (`@240 ns`, opposite sign) were observed versus `-36.0 nA` during reset. Root cause has not yet been isolated.
- **Scope**: Full transistor-level USB enumeration is impractical in `ngspice`; protocol behavior is verified via RTL & Gate-Level `iverilog` (`0` errors).

---

## 4. Repository Layout (Tracked vs Local)

| Path | Status | Contents |
| :--- | :--- | :--- |
| `design.yaml`, `constraints/` | Tracked | Project config (`mode: "custom"`), `timing.sdc` (`40.0 ns`), `pin_order.cfg` |
| `rtl/top.v`, `verification/testbench/tb_top.v` | Tracked | Final `v5c_ack` 4-out/4-in RTL and self-checking USB testbench |
| `custom/tr_1um_usb_gpio.{gds,cir}` | Tracked | Signed-off full-chip GDSII (`1.4 MB`) & strict LVS SPICE (`67 KB`) |
| `custom/assemble_4o4i.py` | Tracked | Reproducible KLayout full-chip assembler + LVS netlist generator |
| `docs/design-spec.md`, `docs/implementation-notes.md` | Tracked | Final specification, sign-off metrics, and implementation notes |
| `reference/top_8b_bidir_ref.v`, `reference/tb_8b_bidir_ref.v` | Tracked | Earlier 8-bit bidirectional reference RTL/TB |
| `output/` (`work/`, `gds/`, `reports/`, `logs/`, `package/`) | Gitignored | Generated sign-off outputs, bundle, final 3.3 V SPICE TBs, and `archive_experiments/` |
