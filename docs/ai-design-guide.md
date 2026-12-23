# AI-Assisted Chip Design Guide (`docs/ai-design-guide.md`)

This guide explains how designers collaborate with **Gemini / Antigravity** (or compatible AI agents) on the **OpenSUSI × Google AI-Assisted Chip Design Platform** to go **from GitHub to Silicon** on **OpenSUSI TR-1um**.

---

## 1. Platform Workflow

1. **Create Your Design Repo from the Template**: Start from `OpenSUSI/TR-1um_MPW_template_2027` (`git clone --recurse-submodules`).
2. **Author Your Specification & Reference Materials**: Describe your chip's architecture, 14-signal I/O pinout (`OSS_FRAME_GIO`), and PPA goals in [`docs/design-spec.md`](design-spec.md), place supporting datasheets/papers/diagrams in [`reference/`](../reference/README.md), and update project metadata in [`design.yaml`](../design.yaml).
3. **Collaborate with Gemini / Antigravity / Claude Code / OpenAI Codex (`gpt-6.3-astra`)**:
   - The agent automatically reads `AGENTS.md`, `GEMINI.md`, `CLAUDE.md`, or `.codex/config.toml`, along with `tools/versions.yaml`, `.agents/skills/*/SKILL.md` (also linked at `.claude/skills`), `design.yaml`, `pdk/profiles/tr1um.yaml`, `docs/design-spec.md`, and `reference/`.
   - It generates/refines `rtl/top.v`, `constraints/timing.sdc`, `constraints/pin_order.cfg`, and `verification/testbench/tb_top.v`.
4. **Run the Deterministic TR-1um EDA Pipeline (Locally, in Docker, or via GitHub Actions)**:
   ```bash
   bash flow/run_all.sh
   ```
   Every push to GitHub triggers `.github/workflows/design-ci.yml` inside `ghcr.io/opensusi/opensusi-eda:v0.5.0`, running all 10 sign-off gates (`rtl_sim`, `synth`, `gl_sim`, `floorplan`, `route`, `precheck`, `drc`, `lvs`, `mdp_ip62`, `sta`) and uploading `GDSII_MDP` and `GDSII_drawing` artifacts.
5. **Inspect Telemetry & Iterate**:
   - Inspect `output/reports/summary.json` for functional sim, cell count, core utilization, STA WNS/Fmax, wirelength, DRC, LVS, and IP62 status.
   - Iterate on RTL/constraints while keeping `flow/`, `scripts/`, `pdk/`, and `.github/` untouched.
6. **MPW Shuttle Submission (`OpenSUSI/OpenSUSI_AI_MPW_TR2027_TEST`)**:
   - Copy the passing GitHub Actions Run URL (`https://github.com/<owner>/<repo>/actions/runs/<run_id>`) and submit it with your confirmed order at **`https://www.opensusi.org/mpw-submission`** (Method 1: Custom GDSII).

---

## 2. Digital RTL vs. Full-Custom / Analog Mode on TR-1um

`TR-1um_MPW_template_2027` supports two design modes on the exact same official `OpenSUSI/TR-1um` PDK and sign-off pipeline:

- **Digital RTL Mode (`design.mode: "rtl"`, default)**: Synthesizable Verilog-2001 RTL (`rtl/top.v`) flows through `iverilog` → `Yosys` → TR-1um `TAP2` placement → `OpenROAD` GRT/DRT → `KLayout` full-chip GDSII + Strict LVS + MDP/IP62 + `OpenSTA`.
  - *(Optional / On-Demand HLS)* **Google XLS** (`v0.0.0-11466-gcce2140a2`) is also available inside `ghcr.io/opensusi/opensusi-eda:v0.5.0` when explicitly requested by the designer or AI agent to author DSLX and emit Verilog-2001 into `rtl/` (see [`.agents/skills/xls/SKILL.md`](../.agents/skills/xls/SKILL.md)).
- **Custom / Analog / Mixed-Signal Mode (`design.mode: "custom"`)**: Place your full-chip GDSII (using official `OSS_FRAME*`) and LVS SPICE netlist under `custom/` (optionally with an `ngspice 45.2` batch testbench). See [`custom/README.md`](../custom/README.md) for details.

---

## 3. Antigravity / Gemini Slash Commands (`/`)

When collaborating with **Gemini** inside **Google Antigravity**, type `/` in the chat box to select a workflow shortcut suited to your current design stage. (These are user-invoked chat shortcuts.)

| Command | Behavior | Recommended Chip Design Usage |
| :--- | :--- | :--- |
| `/grill-me` | Interactive interview to resolve open design decisions | Clarifying `docs/design-spec.md`, pin assignments (14 signal pins on `OSS_FRAME_GIO`), and PPA trade-offs before writing RTL |
| `/plan` | Step-by-step planning prior to making edits | Structuring multi-module RTL, self-checking testbenches, or major floorplan/SDC updates |
| `/boost` | Deep reasoning, multi-perspective review, and rigorous verification | Diagnosing tough OpenROAD routing DRC, KLayout DRC/LVS mismatches, or STA timing closure |
| `/goal` | Autonomous, thorough execution until the target goal is fully met | Long-running / overnight full 10-gate sign-off and iterative PPA optimization runs |
| `/run-workflow` | Run or save Python-orchestrated [Dynamic Workflows](https://antigravity.google/docs/dynamic-workflows/) (`parallel()` / `pipeline()` + JSON Schema) as custom `/` commands | Repeatable multi-stage pipelines such as parallel PPA exploration across branches, multi-perspective spec/constraint reviews, or structured sign-off triage |
| `/swarm` | Native multi-agent [Swarm](https://antigravity.google/docs/swarm/) (Coordinator + isolated git-worktree Workers + adversarial Verifiers on a shared message board) | Large multi-module RTL/testbench development or cross-component refactoring with explicit `bash flow/run_all.sh` verification criteria |
| `/teamwork` | Multi-agent collaboration on larger projects | Dividing independent design, verification, and documentation tasks |
| `/browser` | Web browsing, research, and web application interaction | Inspecting external datasheets, GitHub Actions CI logs, or OpenSUSI MPW portal pages |
| `/schedule` | Recurring cron schedules or one-shot delayed timers | Automated periodic checks or scheduled follow-ups |
| `/compact` | Compact and summarize conversation history | Freeing context window space during long P&R / DRC debugging sessions |
| `/learn` | Persist user corrections or complex setup lessons for future tasks | Capturing project-specific conventions or repeatable environment fixes |

### Choosing the Right Execution Mode

- **Single-file edits / focused debugging**: Standard chat, `/plan`, or `/boost`.
- **Repeatable structured pipelines & custom `/` commands**: [`/run-workflow` (Dynamic Workflows)](https://antigravity.google/docs/dynamic-workflows/) — ideal when orchestration itself is code (e.g., fanning out PPA variants in parallel branches and aggregating `output/reports/summary.json`).
- **Large multi-module builds & adversarial verification**: [`/swarm`](https://antigravity.google/docs/swarm/) — specify concrete verification criteria in your prompt (such as `bash flow/run_all.sh` passing all 10 gates and `output/reports/summary.json` reporting `"overall_status": "PASS"`).

---

## 4. Hybrid Dynamic Workflows: Deterministic Python + Targeted `agent()` Calls

A key strength of **Dynamic Workflows** (`/run-workflow`) for ASIC design is mixing **deterministic Python orchestration** with **targeted `agent()` calls** — getting the best of both worlds:

- **Deterministic Python handles verification & control flow**: executes `bash flow/run_all.sh`, parses `output/reports/summary.json` for all 10 gates and PPA metrics, extracts only the failing log tail (keeping the LLM context clean), enforces hard retry/iteration bounds, and compares PPA metrics across parallel candidate branches.
- **Targeted `agent()` calls handle creative engineering**: RTL/constraint/testbench authoring, root-cause diagnosis of DRC/LVS/STA failures, and structured fixes returned with JSON Schema outputs.

### Example Pattern: Bounded Sign-Off & PPA Triage Loop

```python
# Conceptual Dynamic Workflow pattern (deterministic Python + targeted agent() calls)
import json, subprocess
from pathlib import Path

MAX_ITERS = 4
for attempt in range(1, MAX_ITERS + 1):
    # 1. Deterministic sign-off gate (never delegated to LLM judgement)
    rc = subprocess.run(["bash", "flow/run_all.sh"]).returncode
    summary = json.loads(Path("output/reports/summary.json").read_text())
    if rc == 0 and summary.get("overall_status") == "PASS":
        break

    # 2. Slice only the failing gate + compact log excerpt for clean agent context
    failed_gates = [g for g, st in summary.get("checks", {}).items() if st != "PASS"]
    excerpt = "\n".join(Path("output/logs/signoff.log").read_text().splitlines()[-60:]) if Path("output/logs/signoff.log").exists() else ""

    # 3. Targeted agent() call scoped strictly to designer workspace files
    agent(
        prompt=(
            f"Attempt {attempt}/{MAX_ITERS}. Failing gates: {failed_gates}.\n"
            f"Metrics: {summary.get('metrics')}.\nLog excerpt:\n{excerpt}\n"
            "Fix only rtl/, constraints/, or verification/testbench/ and stop."
        )
    )
```

For parallel PPA exploration (e.g., comparing pipeline depths or `design.floorplan` row settings), combine `parallel(..., workspace="branch")` with deterministic Python ranking over each branch's `output/reports/summary.json` (`stdcell_count`, `utilization_pct`, `sta_wns_ns`, `est_fmax_mhz`).

---

## 5. Using OpenAI Codex (`gpt-6.3-astra`)

`TR-1um_MPW_template_2027` works natively with **OpenAI Codex CLI / App** powered by **GPT-6.3 Astra** (`gpt-6.3-astra`):

- **Automatic Context & Skills Discovery**:
  - [`AGENTS.md`](../AGENTS.md) — loaded automatically as the common chip-design contract and governance boundary.
  - [`.agents/skills/*/SKILL.md`](../.agents/skills/) — loaded on-demand as native Agent Skills (`pdk-tr1um`, `iverilog`, `yosys`, `openroad`, `klayout`, `shuttle-signoff`, `xls`).
  - [`.codex/config.toml`](../.codex/config.toml) — pins `model = "gpt-6.3-astra"` and `model_reasoning_effort = "high"` for trusted workspaces.
- **Recommended CLI Invocations**:
  ```bash
  # Standard interactive design session
  codex

  # Explicit model selection (lowercase model ID)
  codex -m gpt-6.3-astra

  # Long-running autonomous RTL-to-GDSII sign-off & PPA optimization
  codex -m gpt-6.3-astra -c model_reasoning_effort=persistent
  ```
- **Verification**: Just like Antigravity and Claude Code, Codex runs `bash flow/run_all.sh` (or `docker run --rm --platform linux/amd64 -v "$PWD:/work" ghcr.io/opensusi/opensusi-eda:v0.5.0 bash flow/run_all.sh` when local EDA tools are not installed) and checks `output/reports/summary.json` until all required gates PASS.
