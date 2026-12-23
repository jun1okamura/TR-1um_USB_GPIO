#!/usr/bin/env python3
"""
Derives OpenROAD-ready LEF views directly from the official TR-1um PDK submodule
(pdk/tr1um/libs.ref/) into output/work/pdk_views/:
  - tr1um_os_sc_11t_grt_m1.lef       (METAL1 signal pins + full-cell M1/VIA1 OBS for GRT)
  - tr1um_os_sc_11t_m2only.lef       (METAL2 signal pins + full-cell M1/VIA1 OBS for DRT/STA)
  - cell_info.json                   (macro widths, heights, and site counts from LEF)

Liberty (libs.ref/lib/tr1um_os_sc_11t_typ_5v0_25c.lib) is consumed directly from the PDK submodule.

Usage:
  python3 scripts/tr1um_prep_views.py
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
ROOT = SCRIPT_DIR.parent
sys.path.insert(0, str(SCRIPT_DIR))

from config_loader import load_design_and_pdk


def parse_liberty_pin_dirs(src_lib: Path) -> dict[str, dict[str, str]]:
    """
    Parse cell signal pin directions ({cell_name: {pin_name: 'INPUT'|'OUTPUT'|'INOUT'}})
    directly from libs.ref Liberty for OpenROAD LEF generation.
    """
    raw = src_lib.read_text(encoding="utf-8")

    pin_dirs: dict[str, dict[str, str]] = {}
    cur_cell: str | None = None
    cur_pin: str | None = None
    depth = 0
    cell_depth = -1
    pin_depth = -1

    for line in raw.splitlines():
        s = line.strip()
        m_cell = re.match(r"^cell\s*\(\s*([^)\s]+)\s*\)\s*\{", s)
        if m_cell:
            cur_cell = m_cell.group(1)
            pin_dirs[cur_cell] = {}
            cell_depth = depth
        m_pin = re.match(r"^pin\s*\(\s*([^)\s]+)\s*\)\s*\{", s) if cur_cell else None
        if m_pin:
            cur_pin = m_pin.group(1)
            pin_depth = depth
        if cur_cell and cur_pin:
            m_dir = re.match(r"^direction\s*:\s*(input|output|inout)\s*;", s, re.IGNORECASE)
            if m_dir:
                pin_dirs[cur_cell][cur_pin] = m_dir.group(1).upper()

        depth += line.count("{") - line.count("}")
        if cur_pin is not None and depth <= pin_depth:
            cur_pin = None
            pin_depth = -1
        if cur_cell is not None and depth <= cell_depth:
            cur_cell = None
            cell_depth = -1

    return pin_dirs


def parse_source_lef(src_lef: Path) -> list[dict]:
    """Parse MACRO blocks, sizes, and METAL2 signal pin rects from libs.ref/lef/*.lef."""
    text = src_lef.read_text(encoding="utf-8")
    macros: list[dict] = []

    for m in re.finditer(r"^\s*MACRO\s+(\S+)\s*\n(.*?)^\s*END\s+\1\b", text, re.M | re.S):
        name = m.group(1)
        body = m.group(2)

        cls_m = re.search(r"^\s*CLASS\s+([^;]+);", body, re.M)
        cls = cls_m.group(1).strip() if cls_m else "CORE"

        sz_m = re.search(r"^\s*SIZE\s+([0-9.]+)\s+BY\s+([0-9.]+)\s*;", body, re.M)
        if not sz_m:
            continue
        width = float(sz_m.group(1))
        height = float(sz_m.group(2))

        site_m = re.search(r"^\s*SITE\s+(\S+)\s*;", body, re.M)
        site = site_m.group(1) if site_m else "TR1UM"

        pins: list[dict] = []
        for pm in re.finditer(r"^\s*PIN\s+(\S+)\s*\n(.*?)^\s*END\s+\1\b", body, re.M | re.S):
            pname = pm.group(1)
            pbody = pm.group(2)
            use_m = re.search(r"^\s*USE\s+(\S+)\s*;", pbody, re.M)
            use = use_m.group(1).upper() if use_m else "SIGNAL"
            if use in ("POWER", "GROUND") or pname.lower() in ("vdd", "vss"):
                continue

            m2_rects: list[tuple[float, float, float, float]] = []
            cur_layer = ""
            for pline in pbody.splitlines():
                ps = pline.strip()
                lm = re.match(r"^LAYER\s+(\S+)\s*;", ps)
                if lm:
                    cur_layer = lm.group(1).upper()
                    continue
                if cur_layer == "METAL2":
                    rm = re.match(r"^RECT\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s*;", ps)
                    if rm:
                        rect = tuple(float(rm.group(i)) for i in range(1, 5))
                        if rect not in m2_rects:
                            m2_rects.append(rect)
            if m2_rects:
                pins.append({"name": pname, "rects": m2_rects})

        macros.append({
            "name": name,
            "cls": cls,
            "width": width,
            "height": height,
            "site": site,
            "pins": pins,
        })

    return macros


def emit_openroad_lef(
    macros: list[dict],
    pin_dirs: dict[str, dict[str, str]],
    signal_layer: str,
    dst_lef: Path,
) -> None:
    """Write an OpenROAD-compatible LEF (GRT=METAL1 or DRT=METAL2) with full-cell M1/VIA1 OBS."""
    lines: list[str] = [
        "VERSION 5.8 ;",
        'BUSBITCHARS "[]" ;',
        'DIVIDERCHAR "/" ;',
        "",
    ]

    for macro in macros:
        name = macro["name"]
        w = macro["width"]
        h = macro["height"]
        site = macro["site"]
        cls = macro["cls"]
        lib_pins = pin_dirs.get(name, {})

        lines.append(f"MACRO {name}")
        lines.append(f"  CLASS {cls} ;")
        lines.append(f"  FOREIGN {name} 0.000 0.000 ;")
        lines.append("  ORIGIN 0.000 0.000 ;")
        lines.append(f"  SIZE {w:.3f} BY {h:.3f} ;")
        lines.append("  SYMMETRY X Y ;")
        lines.append(f"  SITE {site} ;")

        for pin in macro["pins"]:
            pname = pin["name"]
            if lib_pins and pname not in lib_pins:
                continue
            pdir = lib_pins.get(pname, "INOUT")
            lines.append(f"  PIN {pname}")
            lines.append(f"    DIRECTION {pdir} ;")
            lines.append("    USE SIGNAL ;")
            lines.append("    PORT")
            lines.append(f"      LAYER {signal_layer} ;")
            for x1, y1, x2, y2 in pin["rects"]:
                lines.append(f"        RECT {x1:.3f} {y1:.3f} {x2:.3f} {y2:.3f} ;")
            lines.append("    END")
            lines.append(f"  END {pname}")

        lines.extend([
            "  PIN vdd",
            "    DIRECTION INOUT ;",
            "    USE POWER ;",
            "    SHAPE ABUTMENT ;",
            "    PORT",
            "      LAYER METAL1 ;",
            f"        RECT 0.000 55.700 {w:.3f} 58.300 ;",
            "    END",
            "  END vdd",
            "  PIN vss",
            "    DIRECTION INOUT ;",
            "    USE GROUND ;",
            "    SHAPE ABUTMENT ;",
            "    PORT",
            "      LAYER METAL1 ;",
            f"        RECT 0.000 1.100 {w:.3f} 3.700 ;",
            "    END",
            "  END vss",
            "  OBS",
            "    LAYER METAL1 ;",
            f"      RECT 0.000 0.000 {w:.3f} {h:.3f} ;",
            "    LAYER VIA1 ;",
            f"      RECT 0.000 0.000 {w:.3f} {h:.3f} ;",
            "  END",
            f"END {name}",
            "",
        ])

    dst_lef.parent.mkdir(parents=True, exist_ok=True)
    content = "\n".join(lines)
    if not dst_lef.is_file() or dst_lef.read_text(encoding="utf-8") != content:
        dst_lef.write_text(content, encoding="utf-8")


def emit_cell_info(macros: list[dict], site_width_um: float, dst_json: Path) -> None:
    info = {}
    for macro in macros:
        info[macro["name"]] = {
            "cls": macro["cls"],
            "height_um": round(macro["height"], 4),
            "origin": [0.0, 0.0],
            "sites": round(macro["width"] / site_width_um, 4),
            "width_um": round(macro["width"], 4),
        }
    dst_json.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(info, indent=2, sort_keys=True) + "\n"
    if not dst_json.is_file() or dst_json.read_text(encoding="utf-8") != payload:
        dst_json.write_text(payload, encoding="utf-8")


def ensure_pdk_views(root: Path = ROOT) -> dict[str, Path]:
    _, pdk = load_design_and_pdk(root)
    views_dir = root / "output" / "work" / "pdk_views"
    views_dir.mkdir(parents=True, exist_ok=True)

    p_views = pdk.get("views", {})
    site_w = float(pdk.get("geometry", {}).get("site_width_um", 5.4))

    src_lib = root / p_views["liberty"]
    src_lef = root / p_views["cells_lef"]

    dst_grt = views_dir / f"{src_lef.stem}_grt_m1.lef"
    dst_drt = views_dir / f"{src_lef.stem}_m2only.lef"
    dst_info = views_dir / "cell_info.json"

    pin_dirs = parse_liberty_pin_dirs(src_lib)
    macros = parse_source_lef(src_lef)
    emit_openroad_lef(macros, pin_dirs, "METAL1", dst_grt)
    emit_openroad_lef(macros, pin_dirs, "METAL2", dst_drt)
    emit_cell_info(macros, site_w, dst_info)

    return {
        "liberty": src_lib,
        "grt_cells_lef": dst_grt,
        "drt_cells_lef": dst_drt,
        "cell_info_json": dst_info,
    }


def main() -> None:
    paths = ensure_pdk_views(ROOT)
    print(f"Prepared TR-1um PDK views in {paths['grt_cells_lef'].parent}")


if __name__ == "__main__":
    main()
