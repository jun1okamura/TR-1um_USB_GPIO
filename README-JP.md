# OpenSUSI × Google AI 支援チップ設計プラットフォーム — MPW 設計テンプレート (`TR-1um_MPW_template_2027`)

> Language: [English (README.md)](README.md) | **日本語**

OpenSUSI × Google AI 支援チップ設計プラットフォーム（**TR-1um MPW 2027**）向けの標準 **GitHub-to-Silicon** チップ設計リポジトリテンプレートです。

- **ターゲット PDK**: 公式 OpenSUSI **TR-1um**（`1.0 µm` CMOS, 2 層メタル `M1`/`M2`, `5.0 V`, 16 ピン `OSS_FRAME_GIO`, `2500 × 2500 µm` ダイ）
  - 上流 PDK Submodule: [`https://github.com/OpenSUSI/TR-1um`](https://github.com/OpenSUSI/TR-1um)（`v2.2701.1` / `main`、`pdk/tr1um/` にマウント済み）
  - PDK プロファイル: [`pdk/profiles/tr1um.yaml`](pdk/profiles/tr1um.yaml)（詳細は [`pdk/README.md`](pdk/README.md) を参照）
- **対応設計モード**:
  - `design.mode: "rtl"` — デジタル RTL-to-GDSII（`iverilog` → `Yosys` → `OpenROAD` → `KLayout` 10-gate サインオフ）
  - `design.mode: "custom"` — フルカスタム / アナログ / ミックスドシグナル（`ngspice 45.2` + `KLayout` + 公式 `OSS_FRAME*`、[`custom/README.md`](custom/README.md) 参照）
- **固定 EDA コンテナ**: `ghcr.io/opensusi/opensusi-eda:v0.5.0`（`OpenSUSI/OpenSUSI_AI_MPW_TR2027_TEST` と 1:1 整合）
  - **Google XLS**（`v0.0.0-11466-gcce2140a2`、DSLX → IR → Verilog-2001 高位合成）を同梱しています。基本の設計・サインオフワークフローには含めず、設計者または AI エージェントの指示に応じてオンデマンドで利用します（詳細は [`.agents/skills/xls/SKILL.md`](.agents/skills/xls/SKILL.md) を参照）。

---

## 1. リポジトリ構成とガバナンスポリシー

OpenSUSI × Google AI 支援チップ設計プラットフォーム標準のディレクトリ構成です。

```text
TR-1um_MPW_template_2027/
├── README.md                 # 英語版ドキュメント
├── README-JP.md              # 日本語版ドキュメント（本ファイル）
├── AGENTS.md                 # AI エージェント共通契約 (Prefix / 固定)
├── GEMINI.md                 # Gemini / Vertex AI 専用インストラクション (Prefix / 固定)
├── CLAUDE.md                 # Claude Code 用インストラクション (AGENTS.md 継承 / 固定)
├── .codex/
│   └── config.toml           # OpenAI Codex / GPT-6.3 Astra 用プロジェクト設定 (Prefix / 固定)
├── design.yaml               # プロジェクト・PDK・PPA 目標・CI 統合設定 (Prefix スキーマ固定)
├── pdk/                      # 公式 TR-1um PDK (Git Submodule) + アダプタプロファイル
│   ├── README.md             # TR-1um PDK ポリシー & Git Submodule ガイド
│   ├── profiles/             # TR-1um PDK アダプタ定義 (tr1um.yaml)
│   └── tr1um/                # 公式 TR-1um Git Submodule (OpenSUSI/TR-1um @ v2.2701.1)
├── rtl/
│   └── top.v                 # 合成可能 RTL（リファレンス: 4-bit Registered ALU/Accumulator）
├── custom/                   # フルカスタム / アナログ GDSII & SPICE 作業領域 (design.mode: custom)
├── constraints/
│   ├── timing.sdc            # SDC タイミング制約
│   └── pin_order.cfg         # パッドフレーム／信号ピン割り当て
├── verification/
│   └── testbench/
│       └── tb_top.v          # 自己チェック付き RTL・ゲートレベルテストベンチ
├── flow/
│   ├── common.sh             # 共通設定・ツール検出
│   ├── synth.sh              # Stage 1: 検証 + RTL Sim + Yosys 合成 + Gate-Level Sim
│   ├── floorplan.sh          # Stage 2: フロアプラン + 配置 + TAP/Decap 挿入
│   ├── place_route.sh        # Stage 3: OpenROAD GRT/DRT + フルチップ GDSII + LVS SPICE 生成
│   ├── signoff.sh            # Stage 4: Precheck + DRC + Strict LVS + MDP/IP62 + STA
│   └── run_all.sh            # GitHub-to-Silicon 一気通貫パイプライン
├── scripts/
│   ├── config_loader.py      # 依存なしの YAML & pin_order.cfg ローダ
│   ├── validate.py           # テンプレート規約・スキーマ・ピン整合・サインオフゲート検証
│   ├── package.py            # MPW Submission Gateway 提出バンドル & SHA-256 マニフェスト生成
│   ├── pre_check.py          # KLayout MPW GDSII Precheck（トップセル・DBU・外形・フレーム）
│   ├── tr1um_place.py        # TR-1um 汎用 TAP2 配置 & FILL3/FILL2 デキャップフィラー
│   ├── tr1um_def2gds.py      # TR-1um DEF → フルチップ GDSII & OSS_FRAME 配線
│   └── tr1um_v2spice.py      # TR-1um Verilog + DEF → LVS SPICE (.cir) 生成
├── .github/
│   ├── actions/              # 再利用可能アクション (checkout-pdk, setup-klayout)
│   └── workflows/
│       └── design-ci.yml     # 標準 CI/CD + MPW サインオフワークフロー (Prefix / 固定)
├── docs/
│   ├── design-spec.md        # 設計者が記述する目標仕様書（Gemini への一次入力）
│   └── ai-design-guide.md    # AI 支援チップ設計ワークフローガイド
├── reference/                # 設計チップ向け参考資料（論文・データシート・仕様書・図面等）
└── output/                   # GCP / CI 管理出力先 (Prefix / 固定)
    ├── gds/
    ├── reports/
    └── logs/
```

### ガバナンスポリシー

| 項目 | ポリシー |
| :--- | :--- |
| フォルダ構成 | **Prefix（固定）** |
| `GEMINI.md` / `CLAUDE.md` / `AGENTS.md` / `.codex/` | **Prefix（固定）** |
| `design.yaml` | **Prefix（スキーマ固定・値のみ編集可）** |
| `.github/` | **Prefix（固定）** |
| `output/` | **Prefix（GCP / CI 管理）** |

---

## 2. クイックスタート（TR-1um）

### 前提ツール（ローカル実行時）
> Docker コンテナ（`OpenSUSI-EDA-Container`）を使用する場合はローカルへの個別インストール不要です。

- `python3`（標準ライブラリのみ、外部 `pip` パッケージ不要）
- `iverilog` / `vvp`
- `yosys`
- `openroad`
- `klayout`（`0.30.13` 推奨。Linux の `PATH` および macOS `/Applications/klayout.app` を自動検出）

### フルパイプライン実行
```bash
bash flow/run_all.sh
```

個別ステージごとに実行する場合:
```bash
python3 scripts/validate.py --stage pre
bash flow/synth.sh
bash flow/floorplan.sh
bash flow/place_route.sh
bash flow/signoff.sh
python3 scripts/validate.py --stage post
python3 scripts/package.py
```

### 主な出力成果物
- `output/gds/<top_cell>.gds` — サインオフ済みフルチップ GDSII（TR-1um では `2500 × 2500 µm` `OSS_FRAME_GIO`）
- `output/gds/<top_cell>.cir` — 階層 LVS 参照 SPICE ネットリスト
- `output/gds/<mdp_file>` — MDP / IP62 マスクデータ準備済み GDSII
- `output/reports/summary.json` — CI および Gemini 向けの統合 PPA・サインオフ結果 JSON
- `output/package/<top_cell>_mpw_bundle.tar.gz` — MPW 提出用バンドル + `manifest.json`

---

## 3. 設計者ワークフローと Gemini への指令方法

### 3.1 テンプレートの Clone と事前準備

1. **Submodule を含めて Clone する**:
   ```bash
   git clone --recurse-submodules <YOUR_REPO_URL>
   ```
   *(公式 `OpenSUSI/TR-1um` の `v2.2701.1` サブモジュールが `pdk/tr1um/` にマウントされます。)*

2. **設計者側の入力ファイルを編集・配置する**:
   - [`design.yaml`](design.yaml): `project`（設計名・`github_user`）、`design.top_cell`、使用する `pdk`、PPA 目標（`targets`）の **値のみ** 更新します（スキーマキーは削除しないこと）。
   - [`docs/design-spec.md`](docs/design-spec.md): 設計したい回路の機能仕様、ピン配置、受け入れ条件を記述します（日本語・英語どちらでも可）。
   - [`reference/`](reference/README.md): *(任意)* 参考論文、データシート、ブロック図、プロトコル仕様、期待値ベクタなどの参考資料を配置します。

### 3.2 Gemini / Antigravity / Claude Code / Codex への伝え方（パターン A / B / C）

このリポジトリを開くと、Gemini / Antigravity / Claude Code / OpenAI Codex（`gpt-6.3-astra`）は [`AGENTS.md`](AGENTS.md)・[`GEMINI.md`](GEMINI.md)・[`CLAUDE.md`](CLAUDE.md)・[`.codex/config.toml`](.codex/config.toml) および `.agents/skills/`（`.claude/skills`）を自動的に読み込みます。そのため、EDA フローの手順や DRC/LVS ルール、編集禁止ルールを毎回プロンプトに書く必要はありません。

- **OpenAI Codex（`gpt-6.3-astra`）の起動例**:
  ```bash
  # .codex/config.toml（model = "gpt-6.3-astra"）・AGENTS.md・.agents/skills/ を自動読み込み
  codex
  # 長時間の自律サインオフ・PPA 最適化ループを行う場合（persistent モード）:
  codex -m gpt-6.3-astra -c model_reasoning_effort=persistent
  ```

- **パターン A — `docs/design-spec.md` を書いてから一気に実装・サインオフさせる（基本）**:
  > `docs/design-spec.md` と `reference/` の資料をもとに、現在の PDK 向けに `rtl/top.v`・`constraints/pin_order.cfg`・`constraints/timing.sdc`・`verification/testbench/tb_top.v` を実装し、`flow/run_all.sh` で全ゲート（RTL/GL Sim・P&R・Precheck・DRC・LVS・STA）が PASS するまで仕上げてください。

- **パターン B — 仕様検討から Gemini と相談して始める**:
  > `reference/` に入れた資料をもとに、現在の PDK 制約（ピン数・セル数上限）に収まる回路仕様を `docs/design-spec.md` にドラフトしてください。合意できたら RTL 実装とサインオフ検証に進みます。

- **パターン C — PPA 改善・デバッグの反復**:
  > `output/reports/summary.json` を確認し、クリティカルパスをパイプライン化して Fmax を 20 MHz 以上（またはセル数を目標値以下）に改善したうえで、再度全ゲート PASS させてください。

#### Antigravity / Gemini で便利なスラッシュコマンド（`/`）

**Google Antigravity** を利用している場合、チャット欄で `/` を入力すると設計フェーズに応じた動作モードを切り替えられます（詳細は [`docs/ai-design-guide.md`](docs/ai-design-guide.md) を参照）。

| コマンド | 動作・目的 | チップ設計での活用例 |
| :--- | :--- | :--- |
| `/grill-me` | 対話的な質問形式で設計判断を詰める | 実装前の `docs/design-spec.md`・ピン配置・アーキテクチャの合意形成 |
| `/plan` | 実行前に段階的な手順・計画を策定する | 複数モジュールの RTL 設計、テストベンチ設計、制約変更の事前計画 |
| `/boost` | 深い思考・多角的な検討・厳密な検証を行う | 難易度の高い STA タイミング収束、配線 DRC・LVS 不一致の原因解析 |
| `/goal` | 目標を達成するまで自律的・徹底的に進める | 長時間（夜間等）の RTL-to-GDSII サインオフ・PPA 最適化ループ |
| `/run-workflow` | Python オーケストレーションによる [Dynamic Workflows](https://antigravity.google/docs/dynamic-workflows/) の実行・保存（カスタム `/` コマンド作成） | 決定的 Python（`flow/run_all.sh`・`summary.json` 判定・ログ抜粋）× ピンポイントな `agent()` 呼び出しによるサインオフ反復や並列 PPA 探索（[`docs/ai-design-guide.md`](docs/ai-design-guide.md#4-hybrid-dynamic-workflows-deterministic-python--targeted-agent-calls) 参照） |
| `/swarm` | ネイティブ・マルチエージェント [Swarm](https://antigravity.google/docs/swarm/)（Coordinator ＋ git worktree 分離 Worker ＋ 敵対的 Verifier） | 大規模マルチモジュール RTL・テストベンチ開発と独立した `flow/run_all.sh` 検証 |
| `/teamwork` | 複数エージェントの連携で並列に作業を進める | RTL・テストベンチ・検証を分担する大規模設計 |
| `/browser` | Web 検索・Web アプリ操作を行う | オンラインのデータシート確認、GitHub Actions ログ確認、MPW ポータル参照 |
| `/schedule` | 定期実行（cron）やワンショットタイマーを設定する | CI 実行結果の定期確認などのバックグラウンド処理 |
| `/compact` | 会話履歴を要約・圧縮してコンテキスト容量を空ける | 長時間におよぶ P&R / DRC デバッグ会話の整理 |
| `/learn` | 修正内容や解決した設定手順を今後のために記憶・永続化する | プロジェクト固有の設計ルールや環境構築ノウハウの蓄積 |

### 3.3 Sign-off と MPW 提出手順

仕様書（`docs/design-spec.md`）・参考資料（`reference/`）および RTL・制約・テストベンチが整ったら、以下の手順で Sign-off と提出パッケージ生成を行います。

1. **Sign-off パイプラインを実行する**（環境に応じて 3 通り）:
   - **ローカル実行（または Gemini からの自動実行）**:
     ```bash
     bash flow/run_all.sh
     ```
   - **Docker コンテナ実行（`OpenSUSI-EDA-Container`：ローカル EDA 構築不要・本番同一環境）**:
     ```bash
     docker run --rm --platform linux/amd64 -v "$PWD:/work" ghcr.io/opensusi/opensusi-eda:v0.5.0 bash flow/run_all.sh
     ```
   - **GitHub push → GitHub Actions CI 実行**:
     ```bash
     git add design.yaml docs/design-spec.md reference/ rtl/ constraints/ verification/
     git commit -m "feat: implement design and constraints"
     git push origin main
     ```
     Push で [`.github/workflows/design-ci.yml`](.github/workflows/design-ci.yml) が自動実行され、TR-1um フル Sign-off 後に **`GDSII_MDP`**（`IP62_<project_id>.gds`）および **`GDSII_drawing`**（`tr_1um_<project_id>.gds`）アーティファクトが自動アップロードされます。

2. **Sign-off 結果を確認する（`output/reports/summary.json`）**:
   ```bash
   cat output/reports/summary.json
   ```
   以下を確認します:
   - `"overall_status": "PASS"` であること
   - `checks` の全 10 ゲート（`rtl_sim`, `synth`, `gl_sim`, `floorplan`, `route`, `precheck`, `drc`, `lvs`, `mdp_ip62`, `sta`）がすべて `"PASS"` であること
   - `openroad_drc == 0`, `klayout_drc_errors == 0`, `lvs_match == true`, `ip62_drc_errors == 0`, `sta_wns_ns >= 0.0` であること
   - NG がある場合は `output/logs/*.log` や `output/reports/{drc.lyrdb,lvs.lvsdb,sta.rpt}` を確認し、修正して手順 1 を再実行します。

3. **最終確認と TR-1um MPW シャトルへの提出**:
   - 必要に応じて KLayout GUI で `output/gds/<top_cell>.gds` を目視確認します。
   - **Method 1（標準）**: パスした GitHub Actions Run URL（`https://github.com/<owner>/<repo>/actions/runs/<run_id>`、`GDSII_MDP` / `GDSII_drawing` を含む）をコピーし、確定注文のリンクから **`https://www.opensusi.org/mpw-submission`** 経由で `OpenSUSI/OpenSUSI_AI_MPW_TR2027_TEST` へ提出します。

### 3.4 任意：個人・自社 GCP プロジェクト / セルフホスト Runner での実行

ご自身の **Google Cloud (GCP) / Gemini ライセンス** をお持ちの設計者・研究室・企業は、固定 CI ワークフローを書き換えることなく、ご自身の GCP リソース上で `design.mode: "rtl"` および `design.mode: "custom"` の両方を実行できます。

- **GitHub Actions CI を個人・自社 GCP Runner へ切り替える（`vars.EDA_RUNNER`）**:
  - [`.github/workflows/design-ci.yml`](.github/workflows/design-ci.yml) の全ジョブ（`validate` / `eda-signoff`）は `runs-on: ${{ vars.EDA_RUNNER || 'ubuntu-24.04' }}` に対応しています。
  - `EDA_RUNNER` 未設定時（デフォルト）は通常の GitHub-hosted `ubuntu-24.04` で動作します。
  - 個人・自社の GCE VM（Docker 導入済み・`ghcr.io/opensusi/opensusi-eda:v0.5.0` を事前 pull しておくと高速起動）にセルフホストランナーを登録し、リポジトリの **Settings → Secrets and variables → Actions → Variables** に以下を設定するだけで、そのままご自身の GCP Runner で Sign-off が実行されます：
    - `EDA_RUNNER` = `<任意のランナーラベル>`（例：`my-gcp-eda`）
  - 完了した GitHub Actions Run URL（`GDSII_MDP` / `GDSII_drawing`）は通常どおり OpenSUSI MPW Portal（`custom_url`）から提出できます。

- **個人 GCP VM 上で `agy` CLI ＋ EDA フローを直接実行する（Keyless ADC）**:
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
  # コンテナ内で `agy` による RTL / `custom/` 設計を行い、`bash flow/run_all.sh` で検証できます
  ```
