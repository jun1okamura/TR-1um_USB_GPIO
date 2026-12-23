# Design Specification (`docs/design-spec.md`)

> Final signed-off specification for the OpenSUSI TR-1um USB 1.1 Low-Speed 4-out / 4-in GPIO Device (`v5c_ack`).
> The earlier 8-bit bidirectional draft RTL/testbench is archived in [`reference/top_8b_bidir_ref.v`](../reference/top_8b_bidir_ref.v) and [`reference/tb_8b_bidir_ref.v`](../reference/tb_8b_bidir_ref.v).
> For PC host connection precautions, external components, and `PyUSB` usage, see [`docs/pc-connection-guide.md`](pc-connection-guide.md).

## 1. Overview

- **Design Name**: `usb_gpio` (`top`, top cell `tr_1um_usb_gpio`)
- **Target PDK**: OpenSUSI **TR-1um** (`1.0 µm` CMOS, 2-Metal `M1`/`M2`, `OSS_FRAME_GIO` 16-pin, `2500 × 2500 µm` die, `3,900` usable logic sites)
- **Supply Voltage**: **3.3 V** nominal (directly matches USB 1.1 3.3 V single-ended signaling levels)
  - *Timing Note*: Official Liberty (`tr1um_os_sc_11t_typ_5v0_25c.lib`) is characterized only at 5.0 V / 25 °C. `constraints/timing.sdc` targets a conservative **40.0 ns** (`2.08×` margin) for the actual **12.0 MHz (`83.33 ns`)** clock, and the critical path, ESD pad `HIZ`, and full-chip reset/idle behavior are verified with `ngspice` at 3.3 V (see [`docs/implementation-notes.md`](implementation-notes.md)).
- **System Clock**: **12.0 MHz** (`83.33 ns` period, 8× oversampling for USB Low-Speed 1.5 Mbps)
- **Implementation Mode**: Digital core synthesized and routed via Yosys + OpenROAD (`rtl/top.v`, `598` stdcells), wrapped in official `OSS_FRAME_GIO` with **dynamic `HIZ` control on `P3/P4`** via [`custom/assemble_4o4i.py`](../custom/assemble_4o4i.py) (`design.mode: "custom"`).

---

## 2. Functional Specification

### 2.1 USB 1.1 Low-Speed Device (1.5 Mbps, EP0 Control Only)
- **Signaling**: Low-Speed (`J`: D+=0/D-=1, `K`: D+=1/D-=0, `SE0`: D+=0/D-=0), NRZI decode/encode, bit unstuffing/stuffing, SYNC detection/generation, EOP generation (`2×SE0 + 1×J`), Bus Reset detection (`SE0` sustained for 4 bit times).
- **Pull-Up Control**: `usb_pu_en` (`OUT`, `P15`) is tied directly to `rst_n` (`P2`) to drive an external 1.5 kΩ pull-up resistor to 3.3 V on `D-`. Held `0` during reset, asserted `1` after reset release.
- **Endpoint**: EP0 only (`bMaxPacketSize0 = 8`), `DATA0`/`DATA1` toggling, combinational `tx_is_ack` (`0` extra FFs) returning `ACK` on valid `DATA0`/`DATA1` packets, `STALL` on unsupported requests, and precomputed/closed-form **CRC-16** (`0xA001`).
- **Descriptors (36 bytes total, no String Descriptors)**:
  - **Device Descriptor (18 bytes)**: `12 01 10 01 FF 00 00 08 09 12 01 00 00 01 00 00 00 01` (USB 1.10, Vendor-Specific `0xFF`, `bMaxPacketSize0 = 8`, `VID = 0x1209`, `PID = 0x0001`, `bcdDevice = 0x0100`, `bNumConfigurations = 1`).
  - **Configuration + Interface Descriptor (18 bytes)**: `09 02 12 00 01 01 00 80 19 09 04 00 00 00 FF 00 00 00` (Bus-powered `0x80`, 50 mA, 1 interface, 0 extra endpoints, Vendor-Specific `0xFF/0x00/0x00`).

### 2.2 Supported EP0 Control Requests

| `bmRequestType` | `bRequest` | Request | `wValue` | `wLength` | Behavior |
| :---: | :---: | :--- | :--- | :---: | :--- |
| `0x80` | `0x06` | `GET_DESCRIPTOR` | `wValueH = 0x01` (Device) / `0x02` (Config) | `<= 8` / `> 8` | Sends 1st block (`8B`) or full 18B (`8+8+2`) |
| `0x00` | `0x05` | `SET_ADDRESS` | `wValueL[6:0]` | `0` | Latches `dev_addr` after Status IN ACK |
| `0x00` | `0x09` | `SET_CONFIGURATION` | `wValueL[0]` | `0` | Sets `led_cfg <= wValueL[0]` |
| Vendor (`[6:5]==2'b10`) | `0x01` | **`GPIO_WRITE`** | `wValueL[3:0]` | `0` | `gpio_out[3:0] <= wValueL[3:0]` |
| Vendor (`[6:5]==2'b10`) | `0x03` | **`GPIO_READ`** | `0` | `>= 1` | Returns 1 byte `{4'h0, gpio_in[3:0]}` |
| Other | Other | Unsupported | any | any | Responds with **`STALL`** |

### 2.3 Fixed-Direction 4-out / 4-in GPIO
- `gpio_out[3:0]` (`P6, P7, P9, P10`): Push-pull outputs (`HIZ = 0` tied to `VSS`). Reset value: `4'b0000`.
- `gpio_in[3:0]` (`P11..P14`): High-Z inputs (`HIZ = 1` tied to `VDD` via East `HIZ_VDD` M2 bus).
- `usb_dp` (`P3`) & `usb_dm` (`P4`): Bidirectional pads using shared dynamic `usb_hiz` (`usb_dp_hiz = usb_dm_hiz`, `1` = Hi-Z input, `0` = push-pull TX output).

---

## 3. Pinout (`OSS_FRAME_GIO` 16-Pin Package)

| Pad | Edge | Signal | Pad Mode | `HIZ` Wiring | Core Ports | Description |
| :---: | :---: | :--- | :---: | :---: | :--- | :--- |
| `P1` | North | `clk` | `IN` | Fixed `1` (`VDD`) | `clk` | 12.0 MHz system clock |
| `P2` | North | `rst_n` | `IN` | Fixed `1` (`VDD`) | `rst_n` | Asynchronous active-low reset |
| `P3` | West | `usb_dp` | `INOUT` | Dynamic (bridged to `P4:HIZ`) | `usb_dp_in/out/hiz` | USB D+ (3.3 V) |
| `P4` | West | `usb_dm` | `INOUT` | Dynamic (`usb_dm_hiz`) | `usb_dm_in/out/hiz` | USB D- (3.3 V, ext. 1.5 kΩ PU) |
| `P5` | West | `led_cfg` | `OUT` | Fixed `0` (`VSS`) | `led_cfg` | USB Configured indicator |
| `P6` | West | `gpio_out[0]` | `OUT` | Fixed `0` (`VSS`) | `gpio_out[0]` | GPIO Output 0 |
| `P7` | South | `gpio_out[1]` | `OUT` | Fixed `0` (`VSS`) | `gpio_out[1]` | GPIO Output 1 |
| `P8` | South | `VSS` | `POWER` | — | `VSS` | Ground (0.0 V) |
| `P9` | South | `gpio_out[2]` | `OUT` | Fixed `0` (`VSS`) | `gpio_out[2]` | GPIO Output 2 |
| `P10` | South | `gpio_out[3]` | `OUT` | Fixed `0` (`VSS`) | `gpio_out[3]` | GPIO Output 3 |
| `P11` | East | `gpio_in[0]` | `IN` | Fixed `1` (`VDD`) | `gpio_in[0]` | GPIO Input 0 |
| `P12` | East | `gpio_in[1]` | `IN` | Fixed `1` (`VDD`) | `gpio_in[1]` | GPIO Input 1 |
| `P13` | East | `gpio_in[2]` | `IN` | Fixed `1` (`VDD`) | `gpio_in[2]` | GPIO Input 2 |
| `P14` | East | `gpio_in[3]` | `IN` | Fixed `1` (`VDD`) | `gpio_in[3]` | GPIO Input 3 |
| `P15` | North | `usb_pu_en` | `OUT` | Fixed `0` (`VSS`) | tied to `rst_n` (`P2`) | Ext. 1.5 kΩ D- pull-up enable |
| `P16` | North | `VDD` | `POWER` | — | `VDD` | Power supply (3.3 V) |

---

## 4. Physical & Sign-Off Summary (Actual Results)

| Metric / Gate | Target | Signed-Off Result (`v5c_ack`) |
| :--- | :--- | :--- |
| Standard Cells / FFs | `<= 600` cells | **`598` cells** (`75` FFs: `8 DFFRB` + `67 MUXDFFRB`) |
| `TAP2` / Fillers | `FILL1 = 0` | `48 TAP2`, `39 FILL3`, `262 FILL2`, **`0 FILL1`** (`947` DEF components) |
| Routed Wirelength / Vias | 2-Metal (`M1`/`M2`) | **`463,455 µm`** (`M1: 227,550 µm`, `M2: 235,904 µm`), **`3,152` VIA1** |
| RTL / Gate-Level Sim | `PASS` | **`PASS`** (`0` errors, `output/logs/rtl_sim.log`, `gl_sim.log`) |
| OpenROAD DRT | `0` DRC | **`0` DRC** (`iter 24`, `2m59s`, `openroad_route_drc.rpt` = `0 B`) |
| OpenSTA (`40.0 ns` @ 5.0 V) | `WNS >= 0.0 ns` | **`+1.467 ns` slack (MET)**, `TNS = 0.000 ns`, arrival `35.100 ns` |
| MPW Precheck | `PASS`, `FILL1 = 0` | **`PRECHECK PASS`** (`tr_1um_usb_gpio`, DBU `0.001 µm`, `OSS_FRAME`) |
| KLayout Full-Chip DRC | `0` violations | **`0` violations** (`drc.lyrdb`) |
| KLayout Strict LVS | `Match` (`strict_ports: true`) | **`Congratulations! Netlists match.`** |
| MDP & IP62 Mask DRC | `0` violations | **`0` violations** (`ip62_drc.lyrdb`) |
| `validate.py --stage post` | `PASS` | **`PASS`** (`summary.json`: `"overall_status": "PASS"`) |
| `ngspice` 3.3 V Crit Path | `< 83.33 ns` (12 MHz) | **`36.14 ns`** (`1.58×` vs 5.0 V `22.81 ns`; STA scaled `~55.6 ns`) |
