# OpenSUSI TR-1um PDK Configuration & Submodule Policy (`pdk/`)

## 1. Official TR-1um PDK Submodule (`pdk/tr1um/`)

This template targets the official **OpenSUSI TR-1um** (`1.0 µm` 2-Metal `5.0 V` CMOS) OpenPDK mounted as a Git Submodule:

- **Upstream Repository**: `https://github.com/OpenSUSI/TR-1um` (`v2.2701.1` / `main` branch)
- **Adapter Profile**: [`pdk/profiles/tr1um.yaml`](profiles/tr1um.yaml) (maps upstream `libs.ref/` and `libs.tech/klayout/` views cleanly without modifying the upstream PDK repository)
- **Single-PDK Validation**: `scripts/validate.py --stage pre` verifies that `pdk/tr1um/` is the sole mounted PDK directory under `pdk/` (excluding `profiles/`).

```text
pdk/
├── README.md                 # This document (TR-1um PDK policy & submodule workflow)
├── profiles/                 # Template-managed TR-1um adapter profile & collateral
│   ├── tr1um.yaml            # OpenSUSI TR-1um adapter profile (active)
│   └── tr1um_collateral/     # OpenROAD/LVS helper views aligned with OpenSUSI/TR-1um
└── tr1um/                    # Official OpenSUSI/TR-1um Git Submodule (@ v2.2701.1)
```

---

## 2. Submodule Clone & Update

- **Fresh clone (recommended)**:
  ```bash
  git clone --recurse-submodules <DESIGN_REPO_URL>
  ```
- **Initialize or sync submodule after cloning**:
  ```bash
  git submodule update --init --recursive
  ```

---

## 3. GitHub Actions CI

- [`.github/workflows/design-ci.yml`](../.github/workflows/design-ci.yml) automatically checks out `pdk/tr1um` with `submodules: recursive` and verifies pinned tool/PDK compatibility inside `ghcr.io/opensusi/opensusi-eda:v0.5.0`.

---

## 4. PDK Adapter Contract (`pdk/profiles/tr1um.yaml`)

`pdk/profiles/tr1um.yaml` defines:
1. **Technology & Geometry**: TR-1um `1.0 µm` node, `0.001 µm` DBU, 2-metal stack (`METAL1`/`METAL2`), `2500 × 2500 µm` die, official `OSS_FRAME_GIO` / `OSS_FRAME` / `OSS_FRAME_TEG` padframes.
2. **Synthesis & Placement**: `tr1um_os_sc_11t__*` standard cell library, `dont_use_cells`, `TAP2` columns, `FILL3`/`FILL2` decap fill (`FILL1 = 0`).
3. **Views**: `tech_lef`, `grt_cells_lef`, `drt_cells_lef`, `liberty`, `stdcell_gds`, `stdcell_spice`, `verilog_models`/`primitives_v`, `frame_gds`.
4. **Sign-off Decks**: KLayout DRC, Strict LVS, MDP generation, and IP62 mask DRC decks from `pdk/tr1um/libs.tech/klayout/`.
5. **Padframe Pinout**: 16-pin `OSS_FRAME_GIO` physical pad coordinates and power pad assignments (`P16 = VDD`, `P8 = VSS`, 14 signal pads).
