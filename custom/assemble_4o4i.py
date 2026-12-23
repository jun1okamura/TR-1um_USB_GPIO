#!/usr/bin/env python3
"""
TR-1um Full-Chip GDSII + Strict LVS SPICE Assembler for 4-out / 4-in USB 1.1 LS GPIO (v5c_ack).
- Instantiates official OSS_FRAME_GIO padframe:
    * P3 (usb_dp) & P4 (usb_dm): dynamic HIZ on OSS_ESD_5V_DIO
    * P5 (led_cfg), P15 (usb_pu_en), P6/P7/P9/P10 (gpio_out[3:0]): fixed HIZ=0
    * P1 (clk), P2 (rst_n), P11..P14 (gpio_in[3:0]): fixed HIZ=1
- Places 598 tr1um_os_sc_11t standard cells + TAP2 + FILL3/FILL2 (FILL1 = 0)
- Adds full-chip TR-1um M1/M2 power mesh (outer rails + 2 inner TAP2 M2 cols + N/S VDD buses + W/E VSS bridges)
- Generates matching LVS SPICE netlist with exact dynamic HIZ pad connections

Run inside opensusi-eda:v0.5.0:
  klayout -b -r /work/custom/assemble_4o4i.py
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
import pya

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from config_loader import load_design_and_pdk
from tr1um_def2gds import CORE_OFFSET_X, CORE_OFFSET_Y, PAD_LABEL_COORDS, add_box, add_via1, parse_def
from tr1um_place import _TR1UM_NS_PAD_GEOM, _TR1UM_WE_PAD_BASE
from tr1um_v2spice import load_subckts, parse_def_fillers, sanitize_spice_net


def build_core(core_cell, layout, stdcell_gds: Path, components, pins, m1_rects, m2_rects, v1_pts, meta):
    li_m1 = layout.layer(13, 0)
    li_v1 = layout.layer(19, 0)
    li_m2 = layout.layer(20, 0)

    l_std = pya.Layout()
    l_std.read(str(stdcell_gds))
    copied = {}

    def get_std(name: str):
        if name not in copied:
            sc = l_std.cell(name)
            if sc is None:
                raise RuntimeError(f"Stdcell '{name}' not found in {stdcell_gds}")
            dc = layout.create_cell(name)
            dc.copy_tree(sc)
            copied[name] = dc
        return copied[name]

    for _, macro_name, x, y, _ in components:
        core_cell.insert(pya.CellInstArray(get_std(macro_name).cell_index(), pya.Trans(0, False, x, y)))

    for bx1, by1, bx2, by2 in m1_rects:
        add_box(core_cell, li_m1, bx1, by1, bx2, by2)
    for bx1, by1, bx2, by2 in m2_rects:
        add_box(core_cell, li_m2, bx1, by1, bx2, by2)
    for vx, vy in v1_pts:
        add_via1(core_cell, li_m1, li_v1, li_m2, vx, vy)
    for _, layer, bx1, by1, bx2, by2 in pins:
        add_box(core_cell, li_m1 if layer == "METAL1" else li_m2, bx1, by1, bx2, by2)

    # Full-height outer M2 power rails (West & East)
    add_box(core_cell, li_m2, 22600, -10000, 26000, 1850000)      # West VSS
    add_box(core_cell, li_m2, 28000, 10000, 31400, 1834000)       # West VDD
    add_box(core_cell, li_m2, 1810000, -10000, 1813400, 1850000)  # East VSS
    add_box(core_cell, li_m2, 1815400, 10000, 1818800, 1834000)   # East VDD

    # Two inner full-height TAP2 M2 columns (x=615.6..626.4 and x=1215.0..1225.8)
    # Note: TAP2 cells already contain internal VIA1+CO stitches; do NOT add duplicate VIA1!
    for vx0 in (616600, 1216000):
        add_box(core_cell, li_m2, vx0, -10000, vx0 + 3400, 1850000)         # VSS
        add_box(core_cell, li_m2, vx0 + 5400, 10000, vx0 + 8800, 1834000)   # VDD

    # North VDD M1 bus (y=1826..1834) + South VDD M1 bus (y=10..14) + P16 fingers
    # Extend North bus to x=1834.0 for East HIZ_VDD vertical M2 bus (P11..P14 fixed input)
    add_box(core_cell, li_m1, 28000, 1826000, 1834000, 1834000)
    add_box(core_cell, li_m1, 28000, 10000, 1818800, 14000)
    for vx in (29700, 623700, 1223100, 1817100):
        add_via1(core_cell, li_m1, li_v1, li_m2, vx, 1828000)
        add_via1(core_cell, li_m1, li_v1, li_m2, vx, 1832000)
        add_via1(core_cell, li_m1, li_v1, li_m2, vx, 12000)
    for xf in range(990000, 1240000, 20000):
        add_box(core_cell, li_m1, xf, 1826000, xf + 8000, 1844000)

    # West & East VSS bridges below y=270 um (matches tr1um_def2gds.py)
    for y_vss_um, _ in meta["vss_bridges"]:
        yv = int(round(y_vss_um * 1000))
        add_box(core_cell, li_m2, -10000, yv, 26000, yv + 3400)
        add_box(core_cell, li_m1, 1810000, yv, 1836700, yv + 3400)
        add_via1(core_cell, li_m1, li_v1, li_m2, 1811700, yv + 1700)
        add_via1(core_cell, li_m1, li_v1, li_m2, 1835000, yv + 1700)
        add_box(core_cell, li_m2, 1833300, yv, 1850000, yv + 3400)

    # East HIZ_VDD vertical M2 bus (P11..P14 fixed Hi-Z inputs)
    add_box(core_cell, li_m2, 1830600, 338300, 1834000, 1834000)
    add_via1(core_cell, li_m1, li_v1, li_m2, 1832300, 1828000)
    add_via1(core_cell, li_m1, li_v1, li_m2, 1832300, 1832000)

    # Exact OSS_FRAME_GIO pad bridges (dynamic HIZ on P3/P4, fixed HIZ on all others)
    pad_spec = meta["pad_spec"]
    pin_routes = meta["pin_routes"]
    for pad, roles in pad_spec.items():
        used_roles = {r[0] for r in roles}
        if pad in _TR1UM_NS_PAD_GEOM:
            edge, pad_c, out_c, hiz_c, _, _ = _TR1UM_NS_PAD_GEOM[pad]
            pc, oc, hc = int(round(pad_c * 1000)), int(round(out_c * 1000)), int(round(hiz_c * 1000))
            if edge == "N":
                if "PAD" in used_roles:
                    add_box(core_cell, li_m2, pc - 1700, 1795000, pc + 1700, 1843400)
                if "OUT" in used_roles:
                    add_box(core_cell, li_m2, oc - 1700, 1795000, oc + 1700, 1843400)
                else:
                    add_box(core_cell, li_m2, oc - 6000, 1840000, oc + 6000, 1843400)
                if "HIZ" in used_roles:
                    add_box(core_cell, li_m2, hc - 1700, 1795000, hc + 1700, 1843400)
                elif "OUT" in used_roles:
                    add_box(core_cell, li_m2, hc - 6000, 1840000, hc + 6000, 1843400)
                else:
                    add_box(core_cell, li_m1, hc - 1700, 1826000, hc + 1700, 1843400)
            else:
                if "PAD" in used_roles:
                    add_box(core_cell, li_m1, pc - 1700, -3400, pc + 1700, 6000)
                    add_via1(core_cell, li_m1, li_v1, li_m2, pc, 4300)
                    add_box(core_cell, li_m2, pc - 1700, 2600, pc + 1700, 25000)
                if "OUT" in used_roles:
                    add_box(core_cell, li_m1, oc - 1700, -3400, oc + 1700, 6000)
                    add_via1(core_cell, li_m1, li_v1, li_m2, oc, 4300)
                    add_box(core_cell, li_m2, oc - 1700, 2600, oc + 1700, 25000)
                else:
                    add_box(core_cell, li_m2, oc - 6000, -3400, oc + 6000, 0)
                if "HIZ" in used_roles:
                    add_box(core_cell, li_m1, hc - 1700, -3400, hc + 1700, 6000)
                    add_via1(core_cell, li_m1, li_v1, li_m2, hc, 4300)
                    add_box(core_cell, li_m2, hc - 1700, 2600, hc + 1700, 25000)
                elif "OUT" in used_roles:
                    add_box(core_cell, li_m2, hc - 6000, -3400, hc + 6000, 0)
                else:
                    add_box(core_cell, li_m1, hc - 1700, -3400, hc + 1700, 14000)
        else:
            edge, in_y, out_y, hiz_y, _, _ = _TR1UM_WE_PAD_BASE[pad]
            role_y = {"PAD": in_y, "OUT": out_y, "HIZ": hiz_y}
            for role in ("PAD", "OUT", "HIZ"):
                if role in used_roles:
                    rt = pin_routes[f"{pad}:{role}"]
                    phys_y = int(round(rt["phys_y"] * 1000))
                    pin_y = int(round(rt["pin_y"] * 1000))
                    jx1, jx2 = int(round(rt["jog_x1"] * 1000)), int(round(rt["jog_x2"] * 1000))
                    px1, px2 = int(round(rt["pin_x1"] * 1000)), int(round(rt["pin_x2"] * 1000))
                    if edge == "W":
                        add_box(core_cell, li_m1, -3400, phys_y - 1700, jx2, phys_y + 1700)
                        add_box(core_cell, li_m1, jx1, min(phys_y - 1700, pin_y - 1000), jx2, max(phys_y + 1700, pin_y + 1000))
                        add_box(core_cell, li_m1, jx1, pin_y - 1000, px2, pin_y + 1000)
                    else:
                        add_box(core_cell, li_m1, jx1, phys_y - 1700, 1843400, phys_y + 1700)
                        add_box(core_cell, li_m1, jx1, min(phys_y - 1700, pin_y - 1000), jx2, max(phys_y + 1700, pin_y + 1000))
                        add_box(core_cell, li_m1, px1, pin_y - 1000, jx2, pin_y + 1000)
                elif role == "OUT" and "PAD" in used_roles:
                    oc = int(round(role_y["OUT"] * 1000))
                    if edge == "W":
                        add_box(core_cell, li_m2, -3400, oc - 6000, 0, oc + 6000)
                    else:
                        add_box(core_cell, li_m2, 1840000, oc - 6000, 1843400, oc + 6000)
                elif role == "HIZ":
                    hc = int(round(role_y["HIZ"] * 1000))
                    if "OUT" in used_roles:
                        if edge == "W":
                            add_box(core_cell, li_m2, -3400, hc - 6000, 0, hc + 6000)
                        else:
                            add_box(core_cell, li_m2, 1840000, hc - 6000, 1843400, hc + 6000)
                    else:
                        # Fixed input: tie HIZ to vertical HIZ_VDD M2 bus
                        if edge == "E":
                            add_box(core_cell, li_m1, 1830600, hc - 1700, 1843400, hc + 1700)
                            add_via1(core_cell, li_m1, li_v1, li_m2, 1832300, hc)
                        else:
                            add_box(core_cell, li_m1, -3400, hc - 1700, 9400, hc + 1700)
                            add_via1(core_cell, li_m1, li_v1, li_m2, 7700, hc)

    # Exact alias bridges matching RTL assigns (usb_dp_hiz = usb_dm_hiz, usb_pu_en = rst_n):
    # 1) P3:HIZ (y=1500.0) <-> P4:HIZ (y=1140.0) on empty vertical M2 track x=14.0..17.4
    add_via1(core_cell, li_m1, li_v1, li_m2, 15700, 1500000)
    add_via1(core_cell, li_m1, li_v1, li_m2, 15700, 1140000)
    add_box(core_cell, li_m2, 14000, 1138300, 17400, 1501700)

    # 2) P2:PAD (x=390.0) <-> P15:OUT (x=1540.0) on empty horizontal M1 channel y=1821.0..1823.4
    add_box(core_cell, li_m1, 388300, 1821000, 1541700, 1823400)
    add_via1(core_cell, li_m1, li_v1, li_m2, 390000, 1822200)
    add_via1(core_cell, li_m1, li_v1, li_m2, 1540000, 1822200)


def write_lvs_spice(out_cir: Path, syn_v: Path, routed_def: Path, pdk: dict, top_module: str, top_cell: str, meta: dict):
    pad_spice = ROOT / pdk["views"]["pad_spice"]
    stdcell_spice_dir = ROOT / pdk["views"]["stdcell_spice_dir"]
    subckts = load_subckts(stdcell_spice_dir, pad_spice)

    syn_txt = syn_v.read_text(encoding="utf-8")
    has_pu_assign = bool(re.search(r"\bassign\s+usb_pu_en\s*=\s*rst_n\s*;", syn_txt))
    has_hiz_assign = bool(re.search(r"\bassign\s+usb_dp_hiz\s*=\s*usb_dm_hiz\s*;", syn_txt))
    omitted_ports = set()
    if has_pu_assign:
        omitted_ports.add("usb_pu_en")
    if has_hiz_assign:
        omitted_ports.add("usb_dp_hiz")
    core_pins = sorted(
        sig for roles in meta["pad_spec"].values() for _, sig, _ in roles
        if sig not in omitted_ports
    ) + ["VDD", "VSS"]
    used_cells = set()
    core_lines = [
        f"* Core digital netlist ({top_module})",
        f".SUBCKT {top_module} " + " ".join(sanitize_spice_net(p) for p in core_pins),
    ]
    port_names = {sig for roles in meta["pad_spec"].values() for _, sig, _ in roles}
    nc_idx = 0
    for m in re.finditer(r"^\s*(tr1um_os_sc_11t__\w+)\s+([A-Za-z_][A-Za-z0-9_]*)\s*\((.*?)\)\s*;", syn_txt, re.S | re.M):
        ctype, inst_name, body = m.group(1), m.group(2), m.group(3)
        used_cells.add(ctype)
        port_map = {}
        for pm in re.finditer(r"\.([A-Za-z0-9_]+)\s*\(\s*([^)]+?)\s*\)", body):
            sig = pm.group(2).strip()
            if sig.startswith("\\") and sig[1:] in port_names:
                sig = sig[1:]
            port_map[pm.group(1)] = sig
        pin_order, _ = subckts[ctype]
        conns = []
        for p in pin_order:
            pl = p.lower()
            if pl in ("vdd", "vdd|vdd", "pad|vdd"):
                conns.append("VDD")
            elif pl in ("vss", "gnd", "gnd|gnd", "pad|vss"):
                conns.append("VSS")
            elif p in port_map:
                conns.append(sanitize_spice_net(port_map[p]))
            else:
                conns.append(f"__nc_{nc_idx}")
                nc_idx += 1
        clean_inst = re.sub(r"[^A-Za-z0-9_]", "_", inst_name)
        core_lines.append(f"X{clean_inst} {' '.join(conns)} {ctype}")

    fillers = parse_def_fillers(routed_def)
    for inst_name, cell_type in fillers:
        if cell_type not in subckts:
            continue
        used_cells.add(cell_type)
        pin_order, _ = subckts[cell_type]
        conns = ["VDD" if p.lower() == "vdd" else "VSS" for p in pin_order]
        clean_inst = re.sub(r"[^A-Za-z0-9_]", "_", inst_name)
        core_lines.append(f"X{clean_inst} {' '.join(conns)} {cell_type}")
    core_lines.append(f".ENDS {top_module}")

    all_sig_pads = ["P1", "P10", "P11", "P12", "P13", "P14", "P15", "P2", "P3", "P4", "P5", "P6", "P7", "P9"]
    top_pins = all_sig_pads + ["VDD", "VSS"]
    pad_spec = meta["pad_spec"]
    frame_lines = ["* Full-chip padframe + digital core (dynamic HIZ on P3/P4)", ".SUBCKT OSS_FRAME " + " ".join(top_pins)]
    core_net_map = {"VDD": "VDD", "VSS": "VSS"}
    for pad in all_sig_pads:
        roles = {r: sanitize_spice_net(sig) for r, sig, _ in pad_spec[pad]}
        pad_net = pad
        hiz_net = roles.get("HIZ", "VSS" if "OUT" in roles else "VDD")
        out_net = roles.get("OUT", "VSS")
        if "PAD" in roles:
            core_net_map[roles["PAD"]] = pad_net
        if "OUT" in roles:
            out_wire = "P2" if (has_pu_assign and pad == "P15") else f"net_out_{pad}"
            if not (has_pu_assign and pad == "P15"):
                core_net_map[roles["OUT"]] = out_wire
            out_net = out_wire
        if "HIZ" in roles:
            if has_hiz_assign and pad == "P3":
                hiz_net = "net_hiz_P4"
            else:
                core_net_map[roles["HIZ"]] = f"net_hiz_{pad}"
                hiz_net = f"net_hiz_{pad}"
        frame_lines.append(f"X{pad} {pad_net} VDD {hiz_net} {out_net} VSS OSS_ESD_5V_DIO")
    frame_lines.append("XP16_VDD VDD VSS OSS_ESD_5V_VDD")
    frame_lines.append("XP8_VSS VDD VSS OSS_ESD_5V_VSS")
    core_conn = [core_net_map[sanitize_spice_net(p)] for p in core_pins]
    frame_lines.append(f"Xcore {' '.join(core_conn)} {top_module}")
    frame_lines.append(".ENDS OSS_FRAME")

    wrapper_lines = [
        f".SUBCKT {top_cell} " + " ".join(top_pins),
        f"Xframe {' '.join(top_pins)} OSS_FRAME",
        f".ENDS {top_cell}",
    ]
    stdcell_defs = [subckts[c][1] for c in sorted(used_cells)]
    out_cir.parent.mkdir(parents=True, exist_ok=True)
    out_cir.write_text(
        "\n\n".join([
            f"* OpenSUSI TR-1um LVS SPICE Netlist — {top_cell} (4-out/4-in USB 1.1 LS, dynamic HIZ on P3/P4)",
            pad_spice.read_text(encoding="utf-8").strip(),
            "\n\n".join(stdcell_defs),
            "\n".join(core_lines),
            "\n".join(frame_lines),
            "\n".join(wrapper_lines),
        ]) + "\n",
        encoding="utf-8",
    )
    print(f"Wrote {out_cir.relative_to(ROOT)} ({len(used_cells)} stdcell types, {len(fillers)} fillers, pu_assign={has_pu_assign})")


def main() -> None:
    design, pdk = load_design_and_pdk(ROOT)
    top_module = design["design"]["top_module"]
    top_cell = design["design"]["top_cell"]
    routed_def = ROOT / "output/work/top_routed.def"
    syn_v = ROOT / "output/work/bs_v5c_ack_syn.v"
    meta = json.loads((ROOT / "output/work/4o4i_pin_routes.json").read_text(encoding="utf-8"))

    stdcell_gds = ROOT / pdk["views"]["stdcell_gds"]
    frame_gds = ROOT / pdk["views"]["frame_gds"]
    out_gds = ROOT / "custom" / f"{top_cell}.gds"
    out_cir = ROOT / "custom" / f"{top_cell}.cir"

    components, pins, m1_rects, m2_rects, v1_pts = parse_def(routed_def)
    print(f"DEF loaded: {len(components)} components, {len(pins)} pins, {len(m1_rects)} M1, {len(m2_rects)} M2, {len(v1_pts)} V1.")

    lay = pya.Layout()
    lay.dbu = 0.001
    l_frame = pya.Layout()
    l_frame.read(str(frame_gds))
    c_frame = lay.create_cell("OSS_FRAME")
    c_frame.copy_tree(l_frame.cell("OSS_FRAME_GIO"))

    li_txt = lay.layer(49, 0)
    c_frame.shapes(li_txt).clear()
    pad_labels = []
    for pad, (px, py) in PAD_LABEL_COORDS.items():
        lbl = "VDD" if pad == "P16" else ("VSS" if pad == "P8" else pad)
        pad_labels.append((lbl, px, py))
        c_frame.shapes(li_txt).insert(pya.Text(lbl, pya.Trans(px, py)))

    c_core = lay.create_cell(top_module)
    build_core(c_core, lay, stdcell_gds, components, pins, m1_rects, m2_rects, v1_pts, meta)
    c_frame.insert(pya.CellInstArray(c_core.cell_index(), pya.Trans(0, False, CORE_OFFSET_X, CORE_OFFSET_Y)))

    c_sub = lay.create_cell(top_cell)
    c_sub.insert(pya.CellInstArray(c_frame.cell_index(), pya.Trans(0, False, 0, 0)))
    for lbl, px, py in pad_labels:
        c_sub.shapes(li_txt).insert(pya.Text(lbl, pya.Trans(px, py)))

    lay.write(str(out_gds))
    print(f"Wrote {out_gds.relative_to(ROOT)}")
    write_lvs_spice(out_cir, syn_v, routed_def, pdk, top_module, top_cell, meta)


if __name__ == "__main__":
    main()
