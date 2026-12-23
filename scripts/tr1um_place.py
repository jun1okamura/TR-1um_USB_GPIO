#!/usr/bin/env python3
"""
Generic TR-1um 2-Metal (M1/M2) Floorplanner, Placer, and Active Decap Filler.
Reads synthesized Verilog netlist, design.yaml, pdk/profiles/tr1um.yaml, and
constraints/pin_order.cfg to produce a legalized OpenROAD placement DEF
with parameterized rows x 3 segments (default: 12 vertically equalized rows,
4 TAP2 columns) and FILL3/FILL2 decap fill (FILL1=0).
"""

from __future__ import annotations

import json
import math
import re
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from config_loader import load_design_and_pdk, parse_pin_order
from tr1um_prep_views import ensure_pdk_views

DBU = 1000
SITE_W = 5.4
TRACK_OFFSET = 2.7
ROW_H = 59.4
DEFAULT_NUM_ROWS = 12
DEFAULT_ROW_ORIGIN_Y = 86.4
DEFAULT_ROW_PITCH = 145.8
MIN_ROW_ORIGIN_Y = 27.0    # 5 tracks: clears South M2 core pins (y=16..25 um)
MAX_ROW_TOP_Y = 1782.0     # 330 tracks: clears North M2 core pins (y=1795..1815 um)
MIN_ROW_PITCH = 86.4       # ROW_H (59.4) + 5-track minimum inter-row channel (27.0)
ALLOWED_FLOORPLAN_KEYS = frozenset({"num_rows", "row_origin_y_um", "row_pitch_um"})

TAP_XS = [21.6, 615.6, 1215.0, 1809.0]
SEGMENTS = [
    (32.4, 615.6, 108),    # Seg 0 (West)
    (626.4, 1215.0, 109),  # Seg 1 (Center)
    (1225.8, 1809.0, 108), # Seg 2 (East)
]

# Fixed North/South OSS_FRAME_GIO signal pad geometry in Core coordinates (um):
#   pad -> (edge, pad_in_coord, out_coord, hiz_coord, core_pin_in_xy, core_pin_out_xy)
_TR1UM_NS_PAD_GEOM: dict[str, tuple[str, float, float, float, tuple[str, float, float, float, float], tuple[str, float, float, float, float]]] = {
    # North edge (y = 1840.0)
    "P2":  ("N", 390.0,  300.0,  340.0,  ("METAL2", 388.3, 1795.0, 391.7, 1815.0), ("METAL2", 298.3, 1795.0, 301.7, 1815.0)),
    "P1":  ("N", 650.0,  740.0,  700.0,  ("METAL2", 648.3, 1795.0, 651.7, 1815.0), ("METAL2", 738.3, 1795.0, 741.7, 1815.0)),
    "P15": ("N", 1450.0, 1540.0, 1500.0, ("METAL2", 1448.3, 1795.0, 1451.7, 1815.0), ("METAL2", 1538.3, 1795.0, 1541.7, 1815.0)),
    # South edge (y = 0.0)
    "P7":  ("S", 390.0,  300.0,  340.0,  ("METAL2", 388.3, 16.0,   391.7, 25.0),   ("METAL2", 298.3, 16.0,   301.7, 25.0)),
    "P9":  ("S", 1190.0, 1100.0, 1140.0, ("METAL2", 1188.3, 16.0,  1191.7, 25.0),  ("METAL2", 1098.3, 16.0,  1101.7, 25.0)),
    "P10": ("S", 1450.0, 1540.0, 1500.0, ("METAL2", 1448.3, 16.0,  1451.7, 25.0),  ("METAL2", 1538.3, 16.0,  1541.7, 25.0)),
}

# Physical West/East OSS_FRAME_GIO signal pad anchors and non-overlapping Y search bands:
#   pad -> (edge, pad_in_y, pad_out_y, hiz_y, band_y_min, band_y_max)
_TR1UM_WE_PAD_BASE: dict[str, tuple[str, float, float, float, float, float]] = {
    # West edge (x = 0.0)
    "P6":  ("W", 390.0,  300.0,  340.0,  285.0,  500.0),
    "P5":  ("W", 650.0,  740.0,  700.0,  550.0,  880.0),
    "P4":  ("W", 1190.0, 1100.0, 1140.0, 950.0,  1290.0),
    "P3":  ("W", 1450.0, 1540.0, 1500.0, 1350.0, 1785.0),
    # East edge (x = 1840.0)
    "P11": ("E", 390.0,  300.0,  340.0,  285.0,  500.0),
    "P12": ("E", 650.0,  740.0,  700.0,  550.0,  880.0),
    "P13": ("E", 1190.0, 1100.0, 1140.0, 950.0,  1290.0),
    "P14": ("E", 1450.0, 1540.0, 1500.0, 1350.0, 1785.0),
}


def _is_grid_multiple(val: float, grid: float = SITE_W) -> bool:
    return abs(val / grid - round(val / grid)) < 1e-4


def _pick_channel_track_y(
    target_y: float,
    row_ys: list[float],
    y_min: float,
    y_max: float,
) -> float:
    """Pick the nearest M1 routing track center inside [y_min, y_max] clear of all rows."""
    k_lo = math.ceil((y_min - TRACK_OFFSET) / SITE_W)
    k_hi = math.floor((y_max - TRACK_OFFSET) / SITE_W)
    tracks = [round(TRACK_OFFSET + k * SITE_W, 4) for k in range(k_lo, k_hi + 1)]
    for clearance in (10.8, 8.1):
        valid = [
            yt for yt in tracks
            if all(yt <= ry - clearance or yt >= ry + ROW_H + clearance for ry in row_ys)
        ]
        if valid:
            return min(valid, key=lambda yt: (abs(yt - target_y), yt))
    raise ValueError(
        f"No channel-safe METAL1 track found near y={target_y} um in [{y_min}, {y_max}] "
        f"for rows {row_ys}"
    )


def build_pad_geom(row_ys: list[float]) -> dict[str, tuple[str, float, float, float, tuple[str, float, float, float, float], tuple[str, float, float, float, float]]]:
    """Build full 14-pad geometry with West/East core pins aligned to inter-row channels."""
    geom = dict(_TR1UM_NS_PAD_GEOM)
    for pad, (edge, in_y, out_y, hiz_y, b_lo, b_hi) in _TR1UM_WE_PAD_BASE.items():
        pin_in_y = _pick_channel_track_y(in_y, row_ys, b_lo, b_hi)
        pin_out_y = _pick_channel_track_y(out_y, row_ys, b_lo, b_hi)
        x1, x2 = (37.0, 47.0) if edge == "W" else (1793.0, 1803.0)
        geom[pad] = (
            edge,
            in_y,
            out_y,
            hiz_y,
            ("METAL1", x1, round(pin_in_y - 1.0, 4), x2, round(pin_in_y + 1.0, 4)),
            ("METAL1", x1, round(pin_out_y - 1.0, 4), x2, round(pin_out_y + 1.0, 4)),
        )
    return geom


def resolve_floorplan(design: dict[str, Any], pdk: dict[str, Any]) -> dict[str, Any]:
    """
    Resolve TR-1um ROW geometry from pdk.geometry defaults + optional design.floorplan overrides.
    Supported design.floorplan keys:
      - num_rows: int >= 1
      - row_pitch_um: float >= 86.4, multiple of 5.4 um
      - row_origin_y_um: float (multiple of 5.4 um, >= 27.0) or "center" | "bottom" | "top"
    """
    p_geom = pdk.get("geometry", {}) or {}
    core_h = float(p_geom.get("core_height_um", 1840.0))

    num_rows = int(p_geom.get("num_rows", DEFAULT_NUM_ROWS))
    row_pitch = float(p_geom.get("row_pitch_um", DEFAULT_ROW_PITCH))
    origin_raw: Any = p_geom.get("row_origin_y_um", DEFAULT_ROW_ORIGIN_Y)

    fp_raw = (design.get("design", {}) or {}).get("floorplan")
    if fp_raw is not None:
        if not isinstance(fp_raw, dict):
            raise ValueError("design.floorplan must be a YAML mapping")
        unknown = sorted(set(fp_raw.keys()) - ALLOWED_FLOORPLAN_KEYS)
        if unknown:
            raise ValueError(
                f"Unsupported design.floorplan key(s): {', '.join(unknown)} "
                f"(allowed: {', '.join(sorted(ALLOWED_FLOORPLAN_KEYS))})"
            )
        override_shape = False
        if fp_raw.get("num_rows") is not None:
            val = fp_raw["num_rows"]
            if isinstance(val, bool) or not isinstance(val, int):
                raise ValueError(f"design.floorplan.num_rows must be an integer, got {val!r}")
            num_rows = val
            override_shape = True
        if fp_raw.get("row_pitch_um") is not None:
            val = fp_raw["row_pitch_um"]
            if isinstance(val, bool) or not isinstance(val, (int, float)):
                raise ValueError(f"design.floorplan.row_pitch_um must be a number, got {val!r}")
            row_pitch = float(val)
            override_shape = True
        if fp_raw.get("row_origin_y_um") is not None:
            origin_raw = fp_raw["row_origin_y_um"]
        elif override_shape:
            origin_raw = "center"

    if num_rows < 1:
        raise ValueError(f"floorplan num_rows must be >= 1, got {num_rows}")
    if row_pitch < MIN_ROW_PITCH - 1e-6:
        raise ValueError(f"floorplan row_pitch_um must be >= {MIN_ROW_PITCH} um, got {row_pitch}")
    if not _is_grid_multiple(row_pitch):
        raise ValueError(f"floorplan row_pitch_um must be a multiple of {SITE_W} um, got {row_pitch}")
    row_pitch = round(round(row_pitch / SITE_W) * SITE_W, 4)

    total_span = (num_rows - 1) * row_pitch + ROW_H
    max_origin = round(math.floor((MAX_ROW_TOP_Y - total_span + 1e-6) / SITE_W) * SITE_W, 4)
    if max_origin < MIN_ROW_ORIGIN_Y - 1e-6:
        raise ValueError(
            f"floorplan {num_rows} rows at pitch {row_pitch} um (span {total_span:.1f} um) "
            f"exceeds usable core height [{MIN_ROW_ORIGIN_Y}, {MAX_ROW_TOP_Y}] um"
        )

    if isinstance(origin_raw, str):
        mode = origin_raw.strip().lower()
        if mode == "center":
            ideal = (core_h - total_span) / 2.0
            row_origin_y = round(round(ideal / SITE_W) * SITE_W, 4)
            row_origin_y = max(MIN_ROW_ORIGIN_Y, min(max_origin, row_origin_y))
        elif mode == "bottom":
            row_origin_y = MIN_ROW_ORIGIN_Y
        elif mode == "top":
            row_origin_y = max_origin
        else:
            raise ValueError(
                f"Unsupported design.floorplan.row_origin_y_um '{origin_raw}' "
                "(expected float multiple of 5.4 um or 'center'|'bottom'|'top')"
            )
    elif isinstance(origin_raw, (int, float)) and not isinstance(origin_raw, bool):
        row_origin_y = float(origin_raw)
        if not _is_grid_multiple(row_origin_y):
            raise ValueError(f"floorplan row_origin_y_um must be a multiple of {SITE_W} um, got {row_origin_y}")
        row_origin_y = round(round(row_origin_y / SITE_W) * SITE_W, 4)
    else:
        raise ValueError(f"Invalid floorplan row_origin_y_um: {origin_raw!r}")

    if row_origin_y < MIN_ROW_ORIGIN_Y - 1e-6:
        raise ValueError(f"floorplan row_origin_y_um ({row_origin_y} um) must be >= {MIN_ROW_ORIGIN_Y} um")
    row_top_y = round(row_origin_y + total_span, 4)
    if row_top_y > MAX_ROW_TOP_Y + 1e-6:
        raise ValueError(
            f"floorplan top row edge ({row_top_y} um) exceeds maximum {MAX_ROW_TOP_Y} um "
            f"(clears North M2 core pins at y=1795..1815 um)"
        )

    row_ys = [round(row_origin_y + r * row_pitch, 4) for r in range(num_rows)]
    pad_geom = build_pad_geom(row_ys)

    # West & East VSS bridges below y = 270 um (clear of P6/P11 at y>=285 and HIZ_VDD buses at y>=338.3)
    row_vss = [(ry, True) for ry in row_ys if MIN_ROW_ORIGIN_Y <= ry <= 270.0][:2]
    vss_bridges = row_vss if row_vss else [(MIN_ROW_ORIGIN_Y, False)]

    return {
        "num_rows": num_rows,
        "row_origin_y_um": row_origin_y,
        "row_pitch_um": row_pitch,
        "row_ys": row_ys,
        "row_top_y_um": row_top_y,
        "pad_geom": pad_geom,
        "vss_bridges": vss_bridges,
        "total_sites": num_rows * sum(cap for _, _, cap in SEGMENTS),
    }


DEFAULT_ROW_YS = [round(DEFAULT_ROW_ORIGIN_Y + r * DEFAULT_ROW_PITCH, 4) for r in range(DEFAULT_NUM_ROWS)]
TR1UM_PAD_GEOM = build_pad_geom(DEFAULT_ROW_YS)


def clean_ident(name: str) -> str:
    s = name.strip()
    if s.startswith("\\"):
        s = s[1:]
    return s.strip()


def def_escape(name: str) -> str:
    """Escape net/instance names for OpenROAD DEF."""
    return name


def parse_gate_verilog(v_path: Path) -> tuple[list[tuple[str, str, dict[str, str]]], dict[str, list[tuple[str, str]]]]:
    """
    Parse Yosys gate-level Verilog (-noattr -noexpr -nohex, splitnets -ports).
    Returns:
      instances: [(cell_type, inst_name, {pin: net})]
      nets: {net_name: [(inst_name, pin_name)]}
    """
    text = v_path.read_text(encoding="utf-8")
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.DOTALL)
    text = re.sub(r"//.*", "", text)

    # Join statements separated by ';'
    stmts = [s.strip() for s in text.split(";") if s.strip()]
    instances: list[tuple[str, str, dict[str, str]]] = []
    nets: dict[str, list[tuple[str, str]]] = defaultdict(list)

    skip_kw = ("module", "endmodule", "input", "output", "inout", "wire", "reg", "assign")
    inst_re = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)\s+(\\?\S+)\s*\((.*)\)$", re.DOTALL)
    port_re = re.compile(r"\.([A-Za-z0-9_]+)\s*\(\s*([^)]+?)\s*\)")

    for st in stmts:
        first_tok = st.split()[0] if st.split() else ""
        if first_tok in skip_kw or st.startswith("endmodule"):
            continue
        m = inst_re.match(st)
        if not m:
            continue
        cell_type = m.group(1)
        inst_name = clean_ident(m.group(2))
        ports_str = m.group(3)
        pmap: dict[str, str] = {}
        for pm in port_re.finditer(ports_str):
            pin = pm.group(1)
            net = clean_ident(pm.group(2))
            if net in ("", "1'b0", "1'b1", "1'h0", "1'h1"):
                continue
            pmap[pin] = net
            nets[net].append((inst_name, pin))
        instances.append((cell_type, inst_name, pmap))

    return instances, nets


def fill_gap_no_fill1(gap_sites: int, fill3: str = "tr1um_os_sc_11t__FILL3", fill2: str = "tr1um_os_sc_11t__FILL2") -> list[str]:
    """Decompose gap_sites >= 2 into FILL3 and FILL2 (never FILL1)."""
    if gap_sites == 0:
        return []
    if gap_sites == 1:
        raise ValueError("Cannot fill a 1-site gap without FILL1")
    rem = gap_sites % 3
    if rem == 0:
        return [fill3] * (gap_sites // 3)
    elif rem == 2:
        return [fill3] * (gap_sites // 3) + [fill2]
    else:  # rem == 1 -> gap_sites >= 4
        return [fill3] * ((gap_sites - 4) // 3) + [fill2, fill2]


def main() -> None:
    design, pdk = load_design_and_pdk(ROOT)
    top_module = design["design"]["top_module"]
    pin_cfg_path = ROOT / design["design"]["constraints"]["pin_order"]
    syn_v_path = ROOT / "output/work" / f"{top_module}_syn.v"
    if pdk.get("views", {}).get("cells_lef"):
        views = ensure_pdk_views(ROOT)
        cell_info_path = views["cell_info_json"]
    else:
        cell_info_path = ROOT / pdk["views"]["cell_info_json"]
    out_def_path = ROOT / "output/work" / f"{top_module}_placed.def"
    out_rpt_path = ROOT / "output/reports/floorplan.json"

    p_syn = pdk.get("synthesis", {})
    tap_cell = str(p_syn.get("tap_cell", "tr1um_os_sc_11t__TAP2"))
    fill3_cell = str(p_syn.get("fill3_cell", "tr1um_os_sc_11t__FILL3"))
    fill2_cell = str(p_syn.get("fill2_cell", "tr1um_os_sc_11t__FILL2"))

    fp = resolve_floorplan(design, pdk)
    num_rows: int = fp["num_rows"]
    row_origin_y: float = fp["row_origin_y_um"]
    row_pitch: float = fp["row_pitch_um"]
    row_ys: list[float] = fp["row_ys"]
    pad_geom = fp["pad_geom"]
    vss_bridges: list[tuple[float, bool]] = fp["vss_bridges"]

    cell_info = json.loads(cell_info_path.read_text(encoding="utf-8"))
    pin_entries = parse_pin_order(pin_cfg_path)
    instances, nets = parse_gate_verilog(syn_v_path)

    if not instances:
        raise RuntimeError(f"No standard cell instances parsed from {syn_v_path}")

    # Build core pins from pin_order.cfg
    core_pins: list[tuple[str, str, str, float, float, float, float]] = []
    pin_centers: dict[str, tuple[float, float]] = {}
    for e in pin_entries:
        if e["direction"] not in ("IN", "OUT"):
            continue
        pad = e["pad"]
        sig = e["signal"]
        direction = "INPUT" if e["direction"] == "IN" else "OUTPUT"
        _, _, _, _, in_pin, out_pin = pad_geom[pad]
        layer, x1, y1, x2, y2 = in_pin if direction == "INPUT" else out_pin
        core_pins.append((sig, direction, layer, x1, y1, x2, y2))
        pin_centers[sig] = ((x1 + x2) / 2.0, (y1 + y2) / 2.0)

    # Compute initial target (x, y) for each instance via iterative barycenter relaxation
    core_center_y = (row_ys[0] + fp["row_top_y_um"]) / 2.0
    inst_pos: dict[str, tuple[float, float]] = {inst: (920.0, core_center_y) for _, inst, _ in instances}
    inst_nets: dict[str, list[str]] = {inst: list(pmap.values()) for _, inst, pmap in instances}

    for _ in range(12):
        new_pos: dict[str, tuple[float, float]] = {}
        for _, inst, _ in instances:
            xs, ys = [], []
            for net in inst_nets[inst]:
                if net in pin_centers:
                    px, py = pin_centers[net]
                    # Stronger weight to I/O pins
                    xs.extend([px, px])
                    ys.extend([py, py])
                for other_inst, _ in nets.get(net, []):
                    if other_inst != inst and other_inst in inst_pos:
                        ox, oy = inst_pos[other_inst]
                        xs.append(ox)
                        ys.append(oy)
            if xs:
                new_pos[inst] = (sum(xs) / len(xs), sum(ys) / len(ys))
            else:
                new_pos[inst] = inst_pos[inst]
        inst_pos = new_pos

    # Assign instances to (row, seg) slots with capacity check and leaving >= 2 sites spare
    # so FILL3/FILL2 never encounters a 1-site gap.
    inst_sites: dict[str, int] = {}
    for ctype, inst, _ in instances:
        if ctype not in cell_info:
            raise KeyError(f"Cell '{ctype}' missing from {cell_info_path}")
        inst_sites[inst] = int(round(cell_info[ctype]["sites"]))

    seg_cells: dict[tuple[int, int], list[tuple[str, str, int, float]]] = defaultdict(list)
    seg_used: dict[tuple[int, int], int] = defaultdict(int)

    # Sort larger cells first for clean bin packing
    ordered_insts = sorted(instances, key=lambda x: (-inst_sites[x[1]], inst_pos[x[1]][1], inst_pos[x[1]][0]))

    for ctype, inst, _ in ordered_insts:
        tx, ty = inst_pos[inst]
        w_sites = inst_sites[inst]

        # Rank all (row, seg) candidates by Manhattan distance from target (tx, ty)
        cands = []
        for r, ry in enumerate(row_ys):
            rcy = ry + ROW_H / 2.0
            for s_idx, (sx1, sx2, cap) in enumerate(SEGMENTS):
                scx = (sx1 + sx2) / 2.0
                used = seg_used[(r, s_idx)]
                # Keep at least 9 spare sites per segment if possible, or >=2 minimum
                if used + w_sites <= cap - 2:
                    dist = abs(tx - scx) + abs(ty - rcy)
                    cands.append((dist + used * 2.0, r, s_idx))
        if not cands:
            raise RuntimeError(f"Design exceeds TR-1um {num_rows}-row core capacity while placing {inst} ({ctype})")
        cands.sort()
        _, best_r, best_s = cands[0]
        seg_cells[(best_r, best_s)].append((ctype, inst, w_sites, tx))
        seg_used[(best_r, best_s)] += w_sites

    # Legalize cells within each (row, seg), centering around their target X while avoiding 1-site gaps
    placed_components: list[tuple[str, str, int, int, str]] = []
    tap_count = 0
    fill3_count = 0
    fill2_count = 0
    logic_sites = sum(inst_sites.values())
    total_sites = fp["total_sites"]

    for r, ry in enumerate(row_ys):
        ry_dbu = int(round(ry * DBU))
        # 4 TAP2 columns per row
        for c_idx, tx in enumerate(TAP_XS):
            placed_components.append((f"TAP_R{r}_C{c_idx}", tap_cell, int(round(tx * DBU)), ry_dbu, "N"))
            tap_count += 1

        for s_idx, (sx1, sx2, cap) in enumerate(SEGMENTS):
            items = sorted(seg_cells.get((r, s_idx), []), key=lambda x: x[3])
            used = sum(it[2] for it in items)
            spare = cap - used
            if spare == 1:
                raise RuntimeError(f"Unexpected 1-site spare in row {r} seg {s_idx}")

            # Distribute leading filler so logic sits near segment barycenter (and always >= 0 and != 1)
            if items and spare >= 4:
                avg_tx = sum(it[3] for it in items) / len(items)
                desired_start = int(round((avg_tx - sx1) / SITE_W - used / 2.0))
                lead = max(0, min(spare, desired_start))
                if lead == 1:
                    lead = 2
                if spare - lead == 1:
                    lead = max(0, lead - 2) if lead >= 2 else 0
            else:
                lead = 0
            trail = spare - lead

            cur_site = 0
            fill_idx = 0
            for ftype in fill_gap_no_fill1(lead, fill3_cell, fill2_cell):
                fw = 3 if ftype == fill3_cell else 2
                fx = int(round((sx1 + cur_site * SITE_W) * DBU))
                placed_components.append((f"FILL_R{r}_S{s_idx}_{fill_idx}", ftype, fx, ry_dbu, "N"))
                fill_idx += 1
                if ftype == fill3_cell:
                    fill3_count += 1
                else:
                    fill2_count += 1
                cur_site += fw

            for ctype, inst, w_sites, _ in items:
                cx = int(round((sx1 + cur_site * SITE_W) * DBU))
                placed_components.append((inst, ctype, cx, ry_dbu, "N"))
                cur_site += w_sites

            for ftype in fill_gap_no_fill1(trail, fill3_cell, fill2_cell):
                fw = 3 if ftype == fill3_cell else 2
                fx = int(round((sx1 + cur_site * SITE_W) * DBU))
                placed_components.append((f"FILL_R{r}_S{s_idx}_{fill_idx}", ftype, fx, ry_dbu, "N"))
                fill_idx += 1
                if ftype == fill3_cell:
                    fill3_count += 1
                else:
                    fill2_count += 1
                cur_site += fw

            assert cur_site == cap, f"Row {r} Seg {s_idx}: filled {cur_site} != {cap}"

    # Write OpenROAD DEF
    out_def_path.parent.mkdir(parents=True, exist_ok=True)
    out_rpt_path.parent.mkdir(parents=True, exist_ok=True)

    die_w_dbu = int(round(float(pdk["geometry"]["core_width_um"]) * DBU))
    die_h_dbu = int(round(float(pdk["geometry"]["core_height_um"]) * DBU))
    pitch_dbu = int(round(SITE_W * DBU))
    offset_dbu = int(round(2.7 * DBU))
    num_tracks_x = (die_w_dbu - offset_dbu) // pitch_dbu
    num_tracks_y = (die_h_dbu - offset_dbu) // pitch_dbu

    lines: list[str] = [
        "VERSION 5.8 ;",
        'DIVIDERCHAR "/" ;',
        'BUSBITCHARS "[]" ;',
        f"DESIGN {top_module} ;",
        f"UNITS DISTANCE MICRONS {DBU} ;",
        f"DIEAREA ( 0 0 ) ( {die_w_dbu} {die_h_dbu} ) ;",
        "",
    ]

    for r, ry in enumerate(row_ys):
        ry_dbu = int(round(ry * DBU))
        x_start = int(round(TAP_XS[0] * DBU))
        # Total sites across 4 TAP2 (8 sites) + 3 segments (325 sites) = 333 sites
        lines.append(f"ROW ROW_{r} TR1UM {x_start} {ry_dbu} N DO 333 BY 1 STEP {pitch_dbu} 0 ;")
    lines.append("")
    lines.append(f"TRACKS X {offset_dbu} DO {num_tracks_x} STEP {pitch_dbu} LAYER METAL1 ;")
    lines.append(f"TRACKS Y {offset_dbu} DO {num_tracks_y} STEP {pitch_dbu} LAYER METAL1 ;")
    lines.append(f"TRACKS X {offset_dbu} DO {num_tracks_x} STEP {pitch_dbu} LAYER METAL2 ;")
    lines.append(f"TRACKS Y {offset_dbu} DO {num_tracks_y} STEP {pitch_dbu} LAYER METAL2 ;")
    lines.append("")

    lines.append(f"COMPONENTS {len(placed_components)} ;")
    for inst_name, ctype, x, y, orient in placed_components:
        lines.append(f"  - {def_escape(inst_name)} {ctype} + FIXED ( {x} {y} ) {orient} ;")
    lines.append("END COMPONENTS")
    lines.append("")

    lines.append(f"PINS {len(core_pins)} ;")
    for pname, direction, layer, x1, y1, x2, y2 in core_pins:
        px = int(round(((x1 + x2) / 2.0) * DBU))
        py = int(round(((y1 + y2) / 2.0) * DBU))
        rx1 = int(round((x1 - (x1 + x2) / 2.0) * DBU))
        ry1 = int(round((y1 - (y1 + y2) / 2.0) * DBU))
        rx2 = int(round((x2 - (x1 + x2) / 2.0) * DBU))
        ry2 = int(round((y2 - (y1 + y2) / 2.0) * DBU))
        lines.append(f"  - {pname} + NET {pname} + DIRECTION {direction} + USE SIGNAL")
        lines.append(f"    + LAYER {layer} ( {rx1} {ry1} ) ( {rx2} {ry2} )")
        lines.append(f"    + FIXED ( {px} {py} ) N ;")
    lines.append("END PINS")
    lines.append("")

    # Routing blockages protecting the 4 TAP2 vertical M2 power straps,
    # West/East HIZ_VDD buses, pad M1 jog strips, and North/South M1 VDD rails
    blockages = [
        ("METAL2", 6000, 0, 9400, 1840000),         # West HIZ_VDD M2 bus
        ("METAL2", 22600, 0, 31400, 1840000),       # Col 0 TAP2 VDD/VSS M2 straps
        ("METAL2", 616600, 0, 625400, 1840000),     # Col 1 TAP2 VDD/VSS M2 straps
        ("METAL2", 1216000, 0, 1224800, 1840000),   # Col 2 TAP2 VDD/VSS M2 straps
        ("METAL2", 1810000, 0, 1818800, 1840000),   # Col 3 TAP2 VDD/VSS M2 straps
        ("METAL2", 1830600, 0, 1834000, 1840000),   # East HIZ_VDD M2 bus
        ("METAL1", 0, 0, 19000, 1840000),           # West pad M1 jog strip
        ("METAL1", 1822000, 0, 1840000, 1840000),   # East pad M1 jog & VSS bridge strip
        ("METAL1", 0, 1826000, 1840000, 1840000),   # North M1 VDD bus
        ("METAL1", 0, 0, 1840000, 14000),           # South M1 VDD bus & pad stubs
    ]
    for y_vss_um, on_row in vss_bridges:
        if not on_row:
            yv = int(round(y_vss_um * DBU))
            blockages.append(("METAL1", 1808000, yv - 2000, 1840000, yv + 5400))
    lines.append(f"BLOCKAGES {len(blockages)} ;")
    for lay, bx1, by1, bx2, by2 in blockages:
        lines.append(f"  - LAYER {lay} RECT ( {bx1} {by1} ) ( {bx2} {by2} ) ;")
    lines.append("END BLOCKAGES")
    lines.append("")

    # Build NETS section (include pins + cell connections)
    pin_set = {p[0] for p in core_pins}
    all_net_names = sorted(set(nets.keys()) | pin_set)
    active_nets = []
    for net in all_net_names:
        conns = []
        if net in pin_set:
            conns.append(f"( PIN {net} )")
        for inst_name, pin_name in nets.get(net, []):
            conns.append(f"( {def_escape(inst_name)} {pin_name} )")
        if len(conns) >= 2:
            active_nets.append((net, conns))

    lines.append(f"NETS {len(active_nets)} ;")
    for net, conns in active_nets:
        lines.append(f"  - {net} " + " ".join(conns) + " ;")
    lines.append("END NETS")
    lines.append("")
    lines.append("END DESIGN")
    lines.append("")

    out_def_path.write_text("\n".join(lines), encoding="utf-8")

    ff_count = sum(1 for ct, _, _ in instances if "DFF" in ct)
    util_pct = round(100.0 * logic_sites / total_sites, 2)
    report = {
        "pdk": pdk["name"],
        "top_module": top_module,
        "num_rows": num_rows,
        "row_origin_y_um": row_origin_y,
        "row_pitch_um": row_pitch,
        "row_top_y_um": fp["row_top_y_um"],
        "stdcell_count": len(instances),
        "ff_count": ff_count,
        "comb_count": len(instances) - ff_count,
        "logic_sites": logic_sites,
        "total_sites": total_sites,
        "utilization_pct": util_pct,
        "tap2_count": tap_count,
        "fill3_count": fill3_count,
        "fill2_count": fill2_count,
        "fill1_count": 0,
        "pin_count": len(core_pins),
        "net_count": len(active_nets),
        "placed_def": str(out_def_path.relative_to(ROOT)),
    }
    out_rpt_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    print(
        f"FLOORPLAN OK ({num_rows} rows, y={row_origin_y}..{fp['row_top_y_um']} um, pitch={row_pitch} um): "
        f"{len(instances)} stdcells ({ff_count} FFs), "
        f"util={util_pct:.2f}% ({logic_sites}/{total_sites} sites), "
        f"TAP2={tap_count}, FILL3={fill3_count}, FILL2={fill2_count}, FILL1=0 -> {out_def_path.relative_to(ROOT)}"
    )


if __name__ == "__main__":
    main()
