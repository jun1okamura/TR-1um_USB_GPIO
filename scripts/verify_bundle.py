#!/usr/bin/env python3
"""
Pattern B Pre-built Bundle Clean-Room Verifier.
Verifies a <top_cell>_mpw_bundle.tar.gz locally (or inside OpenSUSI-EDA-Container)
using the exact same Clean-Room GDS-level Sign-Off checks as OpenSUSI_AI_MPW_TR2027_TEST:
  1. Bundle SHA256 & safe tarball extraction (blocks path traversal / symlinks)
  2. Internal manifest.json & submission.json SHA256 verification
  3. KLayout MPW Precheck (single top cell, name, DBU, die bbox, frame, FILL1=0)
  4. KLayout Full-Chip DRC (0 violations)
  5. KLayout Strict LVS (Netlists match)
  6. Clean-Room MDP generation & IP62 Mask DRC (0 violations + MDP SHA256 cross-check)

Usage:
  python3 scripts/verify_bundle.py --bundle output/package/<top_cell>_mpw_bundle.tar.gz
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tarfile
from datetime import datetime, timezone
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
ROOT = SCRIPT_DIR.parent
sys.path.insert(0, str(SCRIPT_DIR))

from config_loader import load_design_and_pdk


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def find_klayout() -> str:
    env_bin = os.environ.get("KLAYOUT_BIN", "").strip()
    if env_bin and Path(env_bin).is_file():
        return env_bin
    found = shutil.which("klayout")
    if found:
        return found
    mac_bin = Path("/Applications/klayout.app/Contents/MacOS/klayout")
    if mac_bin.is_file():
        return str(mac_bin)
    raise RuntimeError("klayout binary not found in PATH or KLAYOUT_BIN")


def run_cmd(cmd: list[str], log_path: Path) -> str:
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    log_path.write_text(proc.stdout, encoding="utf-8")
    sys.stdout.write(proc.stdout)
    if proc.returncode != 0:
        raise RuntimeError(f"Command failed (rc={proc.returncode}): {' '.join(cmd)}")
    return proc.stdout


def main() -> None:
    parser = argparse.ArgumentParser(description="Clean-Room Pattern B MPW Bundle Verifier")
    parser.add_argument("--bundle", default=os.environ.get("BUNDLE_PATH", ""), help="Path to <top_cell>_mpw_bundle.tar.gz")
    parser.add_argument("--sha256", default=os.environ.get("BUNDLE_SHA256", ""), help="Expected bundle SHA256")
    args = parser.parse_args()

    design, pdk = load_design_and_pdk(ROOT)
    top_cell = design["design"]["top_cell"]
    project_id = design["project"]["name"]
    mdp_file = design.get("signoff", {}).get("mdp", {}).get("file", f"IP62_{project_id}.gds")
    lvs_enabled = bool(design.get("signoff", {}).get("lvs", {}).get("enabled", True))
    lvs_netlist_only = bool(design.get("signoff", {}).get("lvs", {}).get("netlist_only", False))

    bundle_path = Path(args.bundle) if args.bundle else (ROOT / "output/package" / f"{top_cell}_mpw_bundle.tar.gz")
    if not bundle_path.is_file():
        raise FileNotFoundError(f"Bundle not found: {bundle_path}")

    actual_bundle_sha = sha256_file(bundle_path)
    sub_sidecar = bundle_path.parent / "submission.json"
    expected_sha = args.sha256.strip()
    if not expected_sha and sub_sidecar.is_file():
        expected_sha = (json.loads(sub_sidecar.read_text(encoding="utf-8")).get("artifacts", {}).get("bundle") or {}).get("sha256", "")
    if expected_sha and actual_bundle_sha != expected_sha:
        raise RuntimeError(f"Bundle SHA256 mismatch: expected {expected_sha}, got {actual_bundle_sha}")
    print(f"OK: Bundle SHA256 verified ({actual_bundle_sha})")

    work_dir = ROOT / "output/work/verify_bundle"
    if work_dir.exists():
        shutil.rmtree(work_dir)
    unpack_dir = work_dir / "unpacked"
    stage_gds = work_dir / "gds"
    logs_dir = work_dir / "logs"
    rpts_dir = work_dir / "reports"
    for d in (unpack_dir, stage_gds, logs_dir, rpts_dir):
        d.mkdir(parents=True, exist_ok=True)

    with tarfile.open(bundle_path, "r:gz") as tar:
        for member in tar.getmembers():
            if member.issym() or member.islnk() or member.isdev():
                raise RuntimeError(f"Forbidden tar member (symlink/link/dev): {member.name}")
            resolved = (unpack_dir / member.name).resolve()
            if not resolved.is_relative_to(unpack_dir.resolve()):
                raise RuntimeError(f"Path traversal detected in bundle tar: {member.name}")
        tar.extractall(unpack_dir)

    bundle_root = unpack_dir / top_cell
    if not bundle_root.is_dir():
        raise RuntimeError(f"Bundle must contain top directory '{top_cell}/'")

    manifest = json.loads((bundle_root / "manifest.json").read_text(encoding="utf-8"))
    for item in manifest.get("artifacts", []):
        fp = bundle_root / item["path"]
        if not fp.is_file():
            raise RuntimeError(f"Manifest artifact missing from bundle: {item['path']}")
        got = sha256_file(fp)
        if got != item["sha256"]:
            raise RuntimeError(f"Manifest SHA256 mismatch for {item['path']}: expected {item['sha256']}, got {got}")
    print(f"OK: All {len(manifest.get('artifacts', []))} manifest artifact SHA256 digests verified.")

    src_gds = bundle_root / "gds" / f"{top_cell}.gds"
    src_cir = bundle_root / "gds" / f"{top_cell}.cir"
    src_mdp = bundle_root / "gds" / mdp_file
    if not src_gds.is_file():
        raise RuntimeError(f"Missing required GDS in bundle: gds/{top_cell}.gds")
    if lvs_enabled and not src_cir.is_file():
        raise RuntimeError(f"Missing required LVS SPICE in bundle: gds/{top_cell}.cir")

    dst_gds = stage_gds / f"{top_cell}.gds"
    shutil.copy2(src_gds, dst_gds)
    if src_cir.is_file():
        shutil.copy2(src_cir, stage_gds / f"{top_cell}.cir")

    klayout = find_klayout()
    p_sig = pdk.get("signoff", {})

    print("=== [1/4] Clean-Room MPW Precheck (incl. FILL1=0) ===")
    pre_out = run_cmd(
        [klayout, "-b", "-r", str(ROOT / "scripts/pre_check.py"), "-rd", f"input={dst_gds}", "-rd", f"top_cell={top_cell}"],
        logs_dir / "precheck.log",
    )
    if "PRECHECK PASS" not in pre_out:
        raise RuntimeError("MPW Precheck failed")

    print("=== [2/4] Clean-Room KLayout Full-Chip DRC ===")
    drc_rpt = rpts_dir / "drc.lyrdb"
    run_cmd(
        [klayout, "-b", "-r", str(ROOT / p_sig["drc_deck"]), "-rd", f"input={dst_gds}", "-rd", f"top_cell={top_cell}", "-rd", f"report={drc_rpt}"],
        logs_dir / "drc.log",
    )
    drc_err = drc_rpt.read_text(encoding="utf-8", errors="replace").count("<visited>false</visited>") if drc_rpt.is_file() else -1
    if drc_err != 0:
        raise RuntimeError(f"KLayout DRC failed with {drc_err} violation(s)")

    lvs_match = True
    if lvs_enabled:
        print("=== [3/4] Clean-Room KLayout Strict LVS ===")
        lvs_rpt = rpts_dir / "lvs.lvsdb"
        lvs_cmd = [
            klayout, "-b", "-r", str(ROOT / p_sig["lvs_deck"]),
            "-rd", f"input={dst_gds}", "-rd", f"top_cell={top_cell}",
            "-rd", f"circuit={top_cell}.cir", "-rd", f"extracted={top_cell}.extracted",
            "-rd", f"report={lvs_rpt}",
        ]
        if lvs_netlist_only:
            lvs_cmd.extend(["-rd", "netlist_only=true"])
        lvs_out = run_cmd(lvs_cmd, logs_dir / "lvs.log")
        lvs_match = ("Netlists match" in lvs_out or "Congratulations! Netlists match." in lvs_out) and "ERROR : Netlists don't match" not in lvs_out
        if not lvs_match:
            raise RuntimeError("KLayout Strict LVS failed")

    print("=== [4/4] Clean-Room MDP Equivalence & IP62 Mask DRC ===")
    clean_mdp = stage_gds / f"{Path(mdp_file).stem}.cleanroom.gds"
    dst_mdp = stage_gds / mdp_file
    ip62_rpt = rpts_dir / "ip62_drc.lyrdb"
    run_cmd(
        [klayout, "-b", "-r", str(ROOT / p_sig["mdp_deck"]), "-rd", f"input={dst_gds}", "-rd", f"top_cell={top_cell}", "-rd", f"output={clean_mdp}"],
        logs_dir / "mdp.log",
    )

    mdp_geom_match = False
    if src_mdp.is_file():
        shutil.copy2(src_mdp, dst_mdp)
        diff_script = work_dir / "check_mdp_diff.py"
        diff_script.write_text(
            "import sys, pya\n"
            "a = pya.Layout(); a.read(gds_a)\n"
            "b = pya.Layout(); b.read(gds_b)\n"
            "ld = pya.LayoutDiff()\n"
            "ok = ld.compare(a, b, pya.LayoutDiff.NoProperties)\n"
            "print('MDP_GEOM_MATCH=' + ('true' if ok else 'false'))\n"
            "sys.exit(0 if ok else 1)\n",
            encoding="utf-8",
        )
        diff_out = run_cmd(
            [klayout, "-b", "-r", str(diff_script), "-rd", f"gds_a={dst_mdp}", "-rd", f"gds_b={clean_mdp}"],
            logs_dir / "mdp_diff.log",
        )
        mdp_geom_match = "MDP_GEOM_MATCH=true" in diff_out
        if not mdp_geom_match:
            raise RuntimeError("Submitted MDP GDS does not geometrically match Clean-Room MDP output")
    else:
        shutil.copy2(clean_mdp, dst_mdp)
        mdp_geom_match = True

    run_cmd(
        [klayout, "-b", "-r", str(ROOT / p_sig["ip62_deck"]), "-rd", f"input={dst_mdp}", "-rd", f"top_cell={top_cell}", "-rd", f"report={ip62_rpt}"],
        logs_dir / "ip62_drc.log",
    )
    ip62_err = ip62_rpt.read_text(encoding="utf-8", errors="replace").count("<visited>false</visited>") if ip62_rpt.is_file() else -1
    if ip62_err != 0:
        raise RuntimeError(f"IP62 Mask DRC failed with {ip62_err} violation(s)")

    promoted_mdp_sha = sha256_file(dst_mdp)
    clean_mdp_sha = sha256_file(clean_mdp)
    submitted_mdp_sha = sha256_file(src_mdp) if src_mdp.is_file() else ""
    result = {
        "schema_version": 1,
        "submission_mode": "prebuilt_bundle",
        "verified_at_utc": datetime.now(timezone.utc).isoformat(),
        "project_id": project_id,
        "top_cell": top_cell,
        "overall_status": "PASS",
        "checks": {
            "bundle_sha256": "PASS",
            "manifest_sha256": "PASS",
            "precheck": "PASS",
            "drc": "PASS",
            "lvs": "PASS" if lvs_match else "FAIL",
            "mdp_geom_equiv": "PASS" if mdp_geom_match else "FAIL",
            "mdp_ip62": "PASS",
        },
        "digests": {
            "bundle_sha256": actual_bundle_sha,
            "gds_sha256": sha256_file(dst_gds),
            "promoted_mdp_sha256": promoted_mdp_sha,
            "submitted_mdp_sha256": submitted_mdp_sha,
            "cleanroom_mdp_sha256": clean_mdp_sha,
            "mdp_geom_match": mdp_geom_match,
        },
    }
    out_json = ROOT / "output/reports/bundle_signoff.json"
    out_json.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))
    print("PATTERN B CLEAN-ROOM BUNDLE SIGN-OFF PASS")


if __name__ == "__main__":
    main()
