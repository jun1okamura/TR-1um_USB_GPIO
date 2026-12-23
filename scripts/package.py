#!/usr/bin/env python3
"""
MPW Submission Packager (Pattern B: Pre-built Bundle Contract).
Aligned 1:1 with OpenSUSI/OpenSUSI_AI_MPW_TR2027_TEST Aggregation Site:
  1. Bundles signed-off GDSII, LVS SPICE, MDP GDSII, reports, and 1:1 designer files
     under <top_cell>/ into output/package/<top_cell>_mpw_bundle.tar.gz.
  2. Writes output/package/manifest.json, output/package/submission.json
     (Aggregation Site compatible schema + Pattern B provenance), and
     output/package/SHA256SUMS.txt for GitHub Release & Issue submission.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tarfile
from datetime import datetime, timezone
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

from config_loader import load_design_and_pdk, load_yaml, repo_root


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def git_output(root: Path, *args: str) -> str:
    try:
        return subprocess.check_output(
            ["git", "-C", str(root), *args],
            stderr=subprocess.DEVNULL,
            text=True,
        ).strip()
    except Exception:
        return ""


def normalize_repo_url(raw: str) -> str:
    s = raw.strip()
    if s.startswith("git@github.com:"):
        s = "https://github.com/" + s[len("git@github.com:"):]
    if s.endswith(".git"):
        s = s[:-4]
    return s


def main() -> None:
    parser = argparse.ArgumentParser(description="Package Pattern B MPW Submission Bundle")
    parser.add_argument("--shuttle-id", default=os.environ.get("SHUTTLE_ID", "tr1um-mpw-2027test"))
    parser.add_argument("--repo-url", default=os.environ.get("SUBMISSION_REPO_URL", ""))
    parser.add_argument("--commit-sha", default=os.environ.get("GITHUB_SHA", ""))
    parser.add_argument("--release-tag", default=os.environ.get("SUBMISSION_RELEASE_TAG", ""))
    parser.add_argument("--bundle-url", default=os.environ.get("SUBMISSION_BUNDLE_URL", ""))
    parser.add_argument("--gcs-uri", default=os.environ.get("SUBMISSION_GCS_URI", ""))
    args = parser.parse_args()

    root = repo_root()
    design, pdk = load_design_and_pdk(root)
    tools_manifest_path = root / "tools/versions.yaml"
    tools_manifest = load_yaml(tools_manifest_path) if tools_manifest_path.is_file() else {}

    project_id = design["project"]["name"]
    top_module = design["design"]["top_module"]
    top_cell = design["design"]["top_cell"]
    mdp_file = design.get("signoff", {}).get("mdp", {}).get("file", "")
    summary_path = root / "output/reports/summary.json"
    if not summary_path.is_file():
        print("ERROR: output/reports/summary.json not found. Run flow/run_all.sh first.", file=sys.stderr)
        sys.exit(1)

    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    if summary.get("overall_status") != "PASS":
        print(f"ERROR: Cannot package failed sign-off (overall_status={summary.get('overall_status')})", file=sys.stderr)
        sys.exit(1)

    pkg_dir = root / "output/package"
    pkg_dir.mkdir(parents=True, exist_ok=True)

    # (archive_rel_path, source_path) — matches OpenSUSI_AI_MPW_TR2027_TEST layout 1:1
    constraints_cfg = design["design"].get("constraints") or {}
    candidates: list[tuple[str, Path]] = [
        ("design.yaml", root / "design.yaml"),
        ("docs/design-spec.md", root / "docs/design-spec.md"),
    ]
    if constraints_cfg.get("pin_order"):
        candidates.append((constraints_cfg["pin_order"], root / constraints_cfg["pin_order"]))
    if constraints_cfg.get("sdc"):
        candidates.append((constraints_cfg["sdc"], root / constraints_cfg["sdc"]))
    for rtl_rel in design["design"].get("rtl_files", []):
        candidates.append((str(rtl_rel), root / rtl_rel))
    tb_rel = (design.get("verification") or {}).get("testbench", "")
    if tb_rel:
        candidates.append((str(tb_rel), root / tb_rel))
    custom_cfg = design["design"].get("custom") or {}
    for ckey in ("tb_spice",):
        cpath = str(custom_cfg.get(ckey) or "").strip()
        if cpath:
            candidates.append((cpath, root / cpath))

    candidates.extend([
        (f"gds/{top_cell}.gds", root / f"output/gds/{top_cell}.gds"),
        (f"gds/{top_cell}.cir", root / f"output/gds/{top_cell}.cir"),
        (f"gds/{top_cell}.extracted", root / f"output/gds/{top_cell}.extracted"),
        ("reports/summary.json", root / "output/reports/summary.json"),
        ("reports/drc.lyrdb", root / "output/reports/drc.lyrdb"),
        ("reports/lvs.lvsdb", root / "output/reports/lvs.lvsdb"),
        ("reports/sta.rpt", root / "output/reports/sta.rpt"),
    ])
    if mdp_file:
        candidates.append((f"gds/{mdp_file}", root / f"output/gds/{mdp_file}"))
        candidates.append(("reports/ip62_drc.lyrdb", root / "output/reports/ip62_drc.lyrdb"))

    included = []
    sha_by_rel: dict[str, str] = {}
    seen_rel: set[str] = set()
    resolved_files: list[tuple[str, Path]] = []
    for arc_rel, fp in candidates:
        if arc_rel in seen_rel or not fp.is_file():
            continue
        seen_rel.add(arc_rel)
        digest = sha256_file(fp)
        sha_by_rel[arc_rel] = digest
        resolved_files.append((arc_rel, fp))
        included.append({
            "path": arc_rel,
            "bytes": fp.stat().st_size,
            "sha256": digest,
        })

    # Resolve provenance metadata (repo URL, commit SHA, release tag, PDK commit)
    gh_repo = os.environ.get("GITHUB_REPOSITORY", "")
    repo_url = normalize_repo_url(
        args.repo_url
        or (f"https://github.com/{gh_repo}" if gh_repo else "")
        or git_output(root, "config", "--get", "remote.origin.url")
    )
    commit_sha = args.commit_sha or git_output(root, "rev-parse", "HEAD")
    release_tag = args.release_tag
    if not release_tag and os.environ.get("GITHUB_REF_TYPE") == "tag":
        release_tag = os.environ.get("GITHUB_REF_NAME", "")

    pdk_dir = root / "pdk" / str(pdk["name"])
    pdk_commit = (
        git_output(pdk_dir, "rev-parse", "HEAD")
        or str(tools_manifest.get("pdk", {}).get("commit", ""))
        or str(pdk.get("upstream", {}).get("commit", ""))
    )

    container_cfg = tools_manifest.get("container", {})
    container_tag = str(container_cfg.get("tag", ""))
    container_digest = str(container_cfg.get("digest", ""))

    bundle_name = f"{top_cell}_mpw_bundle.tar.gz"
    bundle_url = args.bundle_url
    if not bundle_url and repo_url and release_tag:
        bundle_url = f"{repo_url.rstrip('/')}/releases/download/{release_tag}/{bundle_name}"

    generated_at = datetime.now(timezone.utc).isoformat()
    manifest = {
        "schema_version": 1,
        "submission_mode": "prebuilt_bundle",
        "generated_at_utc": generated_at,
        "shuttle_id": args.shuttle_id,
        "platform": "OpenSUSI x Google AI-Assisted Chip Design Platform",
        "project": design["project"],
        "pdk": {
            "name": pdk["name"],
            "display_name": pdk.get("display_name", pdk["name"]),
            "commit": pdk_commit,
        },
        "design": {
            "top_module": top_module,
            "top_cell": top_cell,
        },
        "tools_version_tag": container_tag,
        "signoff_status": summary.get("overall_status"),
        "checks": summary.get("checks", {}),
        "metrics": summary.get("metrics", {}),
        "artifacts": included,
    }

    manifest_path = pkg_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    gds_rel = f"gds/{top_cell}.gds"
    cir_rel = f"gds/{top_cell}.cir"
    mdp_rel = f"gds/{mdp_file}" if mdp_file else ""
    sum_rel = "reports/summary.json"

    submission = {
        "schema_version": 1,
        "submission_mode": "prebuilt_bundle",
        "generated_at_utc": generated_at,
        "shuttle_id": args.shuttle_id,
        "project_id": project_id,
        "top_module": top_module,
        "top_cell": top_cell,
        "pdk": pdk["name"],
        "signoff_status": "PASS",
        "gcs_uri": args.gcs_uri or "",
        "source": {
            "repository": repo_url,
            "commit_sha": commit_sha,
            "release_tag": release_tag,
            "bundle_url": bundle_url,
        },
        "artifacts": {
            "gds": {"filename": f"{top_cell}.gds", "sha256": sha_by_rel.get(gds_rel, "")},
            "spice": {"filename": f"{top_cell}.cir", "sha256": sha_by_rel.get(cir_rel, "")},
            "mdp_gds": {"filename": mdp_file, "sha256": sha_by_rel.get(mdp_rel, "")} if mdp_file else None,
            "bundle": {"filename": bundle_name, "sha256": ""},
            "summary": {"filename": "summary.json", "sha256": sha_by_rel.get(sum_rel, "")},
        },
        "tools_version": {
            "container_tag": container_tag,
            "container_digest": container_digest,
            "pdk_commit": pdk_commit,
        },
    }

    # Write preliminary submission.json into bundle, then compute final bundle SHA256
    sub_path = pkg_dir / "submission.json"
    sub_path.write_text(json.dumps(submission, indent=2) + "\n", encoding="utf-8")

    bundle_path = pkg_dir / bundle_name
    with tarfile.open(bundle_path, "w:gz") as tar:
        tar.add(manifest_path, arcname=f"{top_cell}/manifest.json")
        tar.add(sub_path, arcname=f"{top_cell}/submission.json")
        for arc_rel, fp in resolved_files:
            tar.add(fp, arcname=f"{top_cell}/{arc_rel}")

    bundle_sha = sha256_file(bundle_path)
    submission["artifacts"]["bundle"]["sha256"] = bundle_sha
    sub_path.write_text(json.dumps(submission, indent=2) + "\n", encoding="utf-8")

    # Emit SHA256SUMS.txt for GitHub Release / Issue Form verification
    sums_lines = [
        f"{bundle_sha}  {bundle_name}",
        f"{sha256_file(sub_path)}  submission.json",
        f"{sha_by_rel.get(sum_rel, '')}  summary.json",
        f"{sha256_file(manifest_path)}  manifest.json",
    ]
    sums_path = pkg_dir / "SHA256SUMS.txt"
    sums_path.write_text("\n".join(sums_lines) + "\n", encoding="utf-8")

    print(f"PACKAGED:   {bundle_path} ({bundle_path.stat().st_size} bytes, {len(included)} artifacts)")
    print(f"BUNDLE_SHA: {bundle_sha}")
    print(f"SUBMISSION: {sub_path}")
    print(f"MANIFEST:   {manifest_path}")
    print(f"SHA256SUMS: {sums_path}")


if __name__ == "__main__":
    main()
