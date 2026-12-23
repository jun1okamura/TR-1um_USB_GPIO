# OpenSUSI × Google AI-Assisted Chip Design Platform — MPW Design Template (`TR-1um_MPW_template_2027`)

> Language: **English** | [日本語 (README-JP.md)](README-JP.md)

Standardized **GitHub-to-Silicon** design repository template for the OpenSUSI × Google AI-Assisted Chip Design Platform (**TR-1um MPW 2027**).

- **Target PDK**: Official OpenSUSI **TR-1um** (`1.0 µm` CMOS, 2-Metal `M1`/`M2`, `5.0 V`, 16-pin `OSS_FRAME_GIO`, `2500 × 2500 µm` die)
  - Upstream PDK Submodule: [`https://github.com/OpenSUSI/TR-1um`](https://github.com/OpenSUSI/TR-1um) (`v2.2701.1` / `main`, mounted at `pdk/tr1um/`)
  - PDK Profile: [`pdk/profiles/tr1um.yaml`](pdk/profiles/tr1um.yaml) (see [`pdk/README.md`](pdk/README.md))
- **Supported Design Modes**:
  - `design.mode: "rtl"` — Digital RTL-to-GDSII (`iverilog` → `Yosys` → `OpenROAD` → `KLayout` 10-gate sign-off)
  - `design.mode: "custom"` — Full-Custom / Analog / Mixed-Signal (`ngspice 45.2` + `KLayout` with official `OSS_FRAME*`; see [`custom/README.md`](custom/README.md))
- **Pinned EDA Container**: `ghcr.io/opensusi/opensusi-eda:v0.5.0` (aligned 1:1 with `OpenSUSI/OpenSUSI_AI_MPW_TR2027_TEST`)
  - Includes **Google XLS** (`v0.0.0-11466-gcce2140a2`, DSLX → IR → Verilog-2001) for **on-demand** HLS use when requested by the designer or AI agent (see [`.agents/skills/xls/SKILL.md`](.agents/skills/xls/SKILL.md); not part of the mandatory default sign-off flow).

---

## 1. Repository Structure & Policy

Standardized directory layout for the OpenSUSI × Google AI-Assisted Chip Design Platform:

```text
TR-1um_MPW_template_2027/
├── README.md                 # English documentation
├── README-JP.md              # Japanese documentation (日本語版)
├── AGENTS.md                 # AI Agent common contract (Prefix / Fixed)
├── GEMINI.md                 # Gemini / Vertex AI specific instructions (Prefix / Fixed)
├── CLAUDE.md                 # Claude Code instructions importing AGENTS.md (Prefix / Fixed)
├── .codex/
│   └── config.toml           # OpenAI Codex / GPT-6.3 Astra project config (Prefix / Fixed)
├── design.yaml               # Unified project / PDK / target / CI config (Prefix schema)
├── pdk/                      # Official TR-1um PDK (Git Submodule) + adapter profile
│   ├── README.md             # TR-1um PDK policy & Git Submodule guide
│   ├── profiles/             # TR-1um PDK adapter profile (tr1um.yaml)
│   └── tr1um/                # Official TR-1um Git Submodule (OpenSUSI/TR-1um @ v2.2701.1)
├── rtl/
│   └── top.v                 # Synthesizable RTL (Reference: 4-bit Registered ALU/Accumulator)
├── custom/                   # Full-custom / analog GDSII & SPICE workspace (design.mode: custom)
├── constraints/
│   ├── timing.sdc            # SDC timing constraints
│   └── pin_order.cfg         # Padframe-to-signal mapping
├── verification/
│   └── testbench/
│       └── tb_top.v          # Self-checking RTL & gate-level testbench
├── flow/
│   ├── common.sh             # Shared config/tool discovery
│   ├── synth.sh              # Stage 1: Validate + RTL Sim + Yosys + Gate-Level Sim
│   ├── floorplan.sh          # Stage 2: Floorplan + Placement + TAP/Decap fill
│   ├── place_route.sh        # Stage 3: OpenROAD GRT/DRT + Full-chip GDSII + LVS SPICE
│   ├── signoff.sh            # Stage 4: Precheck + DRC + Strict LVS + MDP/IP62 + STA
│   └── run_all.sh            # End-to-end GitHub-to-Silicon pipeline
├── scripts/
│   ├── config_loader.py      # Zero-dependency YAML & pin_order.cfg loader
│   ├── validate.py           # Template policy, schema, port-match & sign-off gate validator
│   ├── package.py            # MPW Submission Gateway bundle & SHA-256 manifest builder
│   ├── pre_check.py          # KLayout MPW GDSII Precheck (top cell, DBU, bbox, frame)
│   ├── tr1um_place.py        # Generic TR-1um TAP2-row placer & FILL3/FILL2 decap filler
│   ├── tr1um_def2gds.py      # Generic TR-1um DEF -> full-chip GDSII & OSS_FRAME router
│   └── tr1um_v2spice.py      # Generic TR-1um Verilog + DEF -> LVS SPICE (.cir) builder
├── .github/
│   ├── actions/              # Reusable composite actions (checkout-pdk, setup-klayout)
│   └── workflows/
│       └── design-ci.yml     # Standardized CI/CD + MPW sign-off workflow (Prefix / Fixed)
├── docs/
│   ├── design-spec.md        # Designer target specification (input to Gemini)
│   └── ai-design-guide.md    # AI-Assisted Chip Design workflow guide
├── reference/                # Designer reference materials (datasheets, specs, papers)
└── output/                   # GCP / CI controlled outputs (Prefix / Fixed)
    ├── gds/
    ├── reports/
    └── logs/
```

### Governance Policy

| Item | Policy |
| :--- | :--- |
| Folder structure | **Prefix (Fixed)** |
| `GEMINI.md` / `CLAUDE.md` / `AGENTS.md` / `.codex/` | **Prefix (Fixed)** |
| `design.yaml` | **Prefix (Schema Fixed)** |
| `.github/` | **Prefix (Fixed)** |
| `output/` | **Prefix (GCP / CI Controlled)** |

---

## 2. Quick Start (TR-1um)

### Prerequisites
- `python3` (standard library only; no `pip` packages required)
- `iverilog` / `vvp`
- `yosys`
- `openroad`
- `klayout` (`0.30.13` recommended; auto-detected on Linux PATH and macOS `/Applications/klayout.app`)

### Run Full Pipeline
```bash
bash flow/run_all.sh
```

Or run individual stages:
```bash
python3 scripts/validate.py --stage pre
bash flow/synth.sh
bash flow/floorplan.sh
bash flow/place_route.sh
bash flow/signoff.sh
python3 scripts/validate.py --stage post
python3 scripts/package.py
```

### Key Outputs
- `output/gds/<top_cell>.gds` — Full-chip sign-off GDSII (`2500 × 2500 µm` `OSS_FRAME_GIO`)
- `output/gds/<top_cell>.cir` — Hierarchical LVS reference SPICE netlist
- `output/gds/<mdp_file>` — MDP / IP62 mask-ready GDSII
- `output/reports/summary.json` — Unified PPA & sign-off telemetry for CI and Gemini
- `output/package/<top_cell>_mpw_bundle.tar.gz` — Submission bundle + `manifest.json`

---

## 3. Designer Workflow & Prompting Gemini

### 3.1 Clone & Prepare Your Design Repository

1. **Clone with Submodule**:
   ```bash
   git clone --recurse-submodules <YOUR_REPO_URL>
   ```
   *(Mounts the official `OpenSUSI/TR-1um` `v2.2701.1` submodule under `pdk/tr1um/`.)*
2. **Edit Designer Inputs**:
   - [`design.yaml`](design.yaml): Update `project` metadata (`name`, `github_user`), `design.top_cell`, active `pdk`, and PPA `targets` (keep all schema keys intact).
   - [`docs/design-spec.md`](docs/design-spec.md): Write your target functional specification, I/O pinout, and acceptance criteria.
   - [`reference/`](reference/README.md): *(Optional)* Place reference papers, datasheets, block diagrams, protocol specs, or golden test vectors.

### 3.2 Prompting Gemini / Antigravity / Claude Code / Codex (Pattern A / B / C)

Because Gemini / Antigravity / Claude Code / OpenAI Codex (`gpt-6.3-astra`) automatically loads [`AGENTS.md`](AGENTS.md), [`GEMINI.md`](GEMINI.md), [`CLAUDE.md`](CLAUDE.md), or [`.codex/config.toml`](.codex/config.toml) along with `.agents/skills/` (`.claude/skills`), you do **not** need to repeat EDA pipeline steps, DRC/LVS rules, or governance constraints in your prompt.

- **Launching OpenAI Codex (`gpt-6.3-astra`)**:
  ```bash
  # Uses .codex/config.toml (model = "gpt-6.3-astra", reasoning effort = "high"), AGENTS.md, and .agents/skills/
  codex
  # Or enable persistent reasoning for long autonomous sign-off & PPA loops:
  codex -m gpt-6.3-astra -c model_reasoning_effort=persistent
  ```

- **Pattern A — Implement & Sign Off from `docs/design-spec.md` (Standard)**:
  > Using `docs/design-spec.md` and the materials in `reference/`, implement `rtl/top.v`, `constraints/pin_order.cfg`, `constraints/timing.sdc`, and `verification/testbench/tb_top.v` for the active PDK, then run `flow/run_all.sh` and iterate until all sign-off gates (RTL/GL Sim, P&R, Precheck, DRC, LVS, STA) PASS.

- **Pattern B — Co-Design the Specification with Gemini First**:
  > Review the materials placed in `reference/` and draft a chip specification in `docs/design-spec.md` that fits within the active PDK's physical limits (pin count and cell budget). Wait for my approval before implementing the RTL and running sign-off.

- **Pattern C — Iterative PPA Optimization & Debugging**:
  > Inspect `output/reports/summary.json`, pipeline the critical path to improve estimated Fmax above 20 MHz (or reduce cell count below target), and verify that all sign-off gates PASS again.

#### Useful Antigravity / Gemini Slash Commands (`/`)

When using **Google Antigravity**, you can type `/` in the chat input to switch agent behavior according to your design phase (see [`docs/ai-design-guide.md`](docs/ai-design-guide.md) for details):

| Command | Purpose | Recommended Chip Design Use Case |
| :--- | :--- | :--- |
| `/grill-me` | Resolve design decisions via interactive Q&A | Aligning on `docs/design-spec.md`, I/O pinout, and architecture before coding |
| `/plan` | Build a careful step-by-step plan before execution | Planning multi-module RTL, testbenches, or floorplan/constraint changes |
| `/boost` | Deep thinking, multi-perspective planning, and rigorous verification | Debugging stubborn STA timing violations, routing DRC, or LVS mismatches |
| `/goal` | Run thoroughly and autonomously until the goal is achieved | Long-running / overnight RTL-to-GDSII sign-off & PPA optimization loops |
| `/run-workflow` | Execute or save Python-orchestrated [Dynamic Workflows](https://antigravity.google/docs/dynamic-workflows/) (custom `/` commands) | Mixing deterministic Python (`flow/run_all.sh` + `summary.json` gating) with targeted `agent()` calls for bounded sign-off loops or parallel PPA sweeps (see [`docs/ai-design-guide.md`](docs/ai-design-guide.md#4-hybrid-dynamic-workflows-deterministic-python--targeted-agent-calls)) |
| `/swarm` | Native multi-agent [Swarm](https://antigravity.google/docs/swarm/) (Coordinator + isolated git-worktree Workers + adversarial Verifiers) | Large multi-module RTL + testbench development with independent `flow/run_all.sh` verification |
| `/teamwork` | Coordinate multiple autonomous agents in parallel | Large designs splitting RTL, testbench, and verification work |
| `/browser` | Browse the web or interact with web applications | Checking online datasheets, GitHub Actions logs, or MPW portal docs |
| `/schedule` | Run recurring (cron) tasks or set a one-time timer | Periodic CI status checks or scheduled background workflows |
| `/compact` | Summarize conversation history to free up context window | Long iterative P&R / DRC debugging sessions |
| `/learn` | Persist corrections or solved setup knowledge for future runs | Recording project-specific design conventions or environment tips |

### 3.3 Sign-Off & MPW Submission

Once your specification (`docs/design-spec.md`), reference materials (`reference/`), and RTL/constraints/testbench are ready:

1. **Run the End-to-End Sign-Off Pipeline** (choose one of three execution modes):
   - **Local (or via Gemini / Antigravity)**:
     ```bash
     bash flow/run_all.sh
     ```
   - **Docker Container (`OpenSUSI-EDA-Container`, no local EDA install required)**:
     ```bash
     docker run --rm --platform linux/amd64 -v "$PWD:/work" ghcr.io/opensusi/opensusi-eda:v0.5.0 bash flow/run_all.sh
     ```
   - **GitHub Actions CI**:
     ```bash
     git add design.yaml docs/design-spec.md reference/ rtl/ constraints/ verification/
     git commit -m "feat: implement design and constraints"
     git push origin main
     ```
     Push triggers [`.github/workflows/design-ci.yml`](.github/workflows/design-ci.yml), which runs full TR-1um sign-off and uploads **`GDSII_MDP`** (`IP62_<project_id>.gds`) and **`GDSII_drawing`** (`tr_1um_<project_id>.gds`) artifacts.

2. **Verify Sign-Off Telemetry (`output/reports/summary.json`)**:
   ```bash
   cat output/reports/summary.json
   ```
   Confirm:
   - `"overall_status": "PASS"`
   - All 10 gates in `checks` (`rtl_sim`, `synth`, `gl_sim`, `floorplan`, `route`, `precheck`, `drc`, `lvs`, `mdp_ip62`, `sta`) are `"PASS"`
   - `openroad_drc == 0`, `klayout_drc_errors == 0`, `lvs_match == true`, `ip62_drc_errors == 0`, and `sta_wns_ns >= 0.0`

3. **Inspect & Submit to the TR-1um MPW Shuttle**:
   - Optionally open `output/gds/<top_cell>.gds` in KLayout GUI for visual inspection.
   - **Method 1 (Default)**: Copy your passing GitHub Actions Run URL (`https://github.com/<owner>/<repo>/actions/runs/<run_id>`) containing `GDSII_MDP` / `GDSII_drawing` and submit it with your confirmed order at **`https://www.opensusi.org/mpw-submission`** into `OpenSUSI/OpenSUSI_AI_MPW_TR2027_TEST`.

### 3.4 Optional: Running CI & AI Design on Your Own GCP Project / Self-Hosted Runner

Users or organizations with their own **Google Cloud (GCP) / Gemini** license can run both `design.mode: "rtl"` and `design.mode: "custom"` flows on their own GCP compute resources without modifying the fixed CI workflow:

- **Switch GitHub Actions CI to Your Own GCP Self-Hosted Runner (`vars.EDA_RUNNER`)**:
  - Both jobs (`validate` and `eda-signoff`) in [`.github/workflows/design-ci.yml`](.github/workflows/design-ci.yml) use `runs-on: ${{ vars.EDA_RUNNER || 'ubuntu-24.04' }}`.
  - When `EDA_RUNNER` is unset (default), CI runs on standard GitHub-hosted `ubuntu-24.04`.
  - To run CI on your own GCE VM / ephemeral GCP runner (with Docker installed and `ghcr.io/opensusi/opensusi-eda:v0.5.0` pre-pulled for fast startup), register a self-hosted runner on your repository and add a repository variable under **Settings → Secrets and variables → Actions → Variables**:
    - `EDA_RUNNER` = `<your-runner-label>` (e.g. `my-gcp-eda`)
  - The same passing GitHub Actions Run URL (`GDSII_MDP` / `GDSII_drawing`) can be submitted directly via the OpenSUSI MPW Portal (`custom_url`).

- **Run `agy` CLI + EDA Flow Directly on Your Own GCP VM (Keyless ADC)**:
  ```bash
  docker run --rm -it \
    --add-host=metadata.google.internal:169.254.169.254 \
    -e AGY_ADC_AUTH=true \
    -e GOOGLE_CLOUD_PROJECT="<YOUR_GCP_PROJECT_ID>" \
    -e GOOGLE_CLOUD_QUOTA_PROJECT="<YOUR_GCP_PROJECT_ID>" \
    -e GOOGLE_CLOUD_LOCATION=global \
    -v "$PWD:/work" -w /work \
    ghcr.io/opensusi/opensusi-eda:v0.5.0 \
    bash
  # Inside the container: run `agy` for RTL or `custom/` design, then verify with `bash flow/run_all.sh`
  ```
