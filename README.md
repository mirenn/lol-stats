# LoL Stats JP

JP1 を中心としたマルチリージョン（`JP1` / `KR` / `EUW1` / `NA1`）・Emerald+ ランクソロ向けの、**軽量・高速・bot チェックなし**な League of Legends 統計サイトです。  
収集と集計はバッチ処理（GitHub Actions または手元PC）＋ SQLite（直近2パッチ保持・3ルーティング並列収集）で行い、集計済みの静的 JSON とフロントエンド（Vite + React）だけを Cloudflare Pages で配信することで、維持費ほぼ0円・試合前3秒の確認体験を実現します。

## 構成

```text
lol-stats/
├── collector/   # Python (uv) Riot API 収集・SQLite WAL・R2同期・JSON集計 CLI
├── web/         # Vite + React + TypeScript + Tailwind CSS v4 静的フロントエンド
├── .github/workflows/
│   ├── collect.yml    # 毎時50分の定期収集 & R2 保存（直近2パッチ保持）
│   ├── deploy.yml     # 4時間おきの集計 & Cloudflare Pages デプロイ
│   └── ai-guides.yml  # 1日1回の AI 攻略メモ生成（独立実行）
├── .env.example
└── PLAN.md
```

---

## 1. ローカルでの動作確認（Riot API キー不要・サンプルデータ）

初回は Data Dragon（`ja_JP`）から最新のチャンピオン・アイテム・ルーン・スペル情報を取得し、リアルな形式のサンプル試合データを生成して UI をすぐ確認できます。

### 必要環境
- Python 3.12+ & [uv](https://docs.astral.sh/uv/)
- Node.js 20+ (npm)

### 手順

```powershell
# 1. Python 依存関係インストール & テスト実行
cd collector
uv sync --dev
uv run pytest -v

# 2. Data Dragon 取得 -> サンプル試合生成 -> 静的 JSON 出力
uv run lol-stats ddragon
uv run lol-stats seed-mock --matches 2500
uv run lol-stats aggregate --output ../web/public/data

# 3. フロントエンド起動
cd ../web
npm install
npm run dev
```

ブラウザで表示されたローカル URL（例: `http://localhost:5173`）を開くと、ひらがな/カタカナ/英語検索（`やすお` / `yasuo`）、`/` ショートカット、お気に入りピン留め、ルーン・コアビルド・対面相性を確認できます。

### ドラフト・スクショ相談機能（トップ後出し・構成補完対応）
「ドラフト・対構成相談」タブでは、バンピック画面のスクリーンショットを **`Win+Shift+S` → `Ctrl+V`** で貼り付けるだけで、味方・敵・BAN・自ロールを一括入力しておすすめチャンピオンを提案します。
- **全体構成の診断＆補完**: 相手構成の偏り（AD/AP偏重・タンク多め・アサシン多め）や想定対面ロール比率に加え、味方のダメージ偏り・前衛不足を自動補完して提案します。ピン留めした持ちチャンプのみへの絞り込みも可能です。
- **課金ゼロ＆自動停止ガード**: 自身のブラウザ内（`localStorage` またはタブ終了時自動消去の `sessionStorage`）に [Google AI Studio](https://aistudio.google.com/apikey) の無料枠 API キー（請求先アカウント未連携）を設定する方式です。さらにクライアント側の自動停止サーキットブレーカーにより、1日/1ヶ月の上限回数に達すると通信前に自動ブロック（429・リトライなし・30日自動消去対応）します。

---

## 2. 実データ（JP1 / KR / EUW1 / NA1 Emerald+）をローカルで収集する

[Riot Developer Portal](https://developer.riotgames.com/) で API キーを取得し、プロジェクトルートに `.env` を作成します。

```powershell
copy .env.example .env
# .env の RIOT_API_KEY を編集
```

実行例（10分間・3ルーティング並列で複数サーバーを取得し、直近2パッチを保持して集計）:

```powershell
cd collector
uv run lol-stats ddragon
uv run lol-stats collect --platforms jp1,kr,euw1,na1 --max-seconds 600 --max-matches 3000
uv run lol-stats cleanup --keep-patches 2
uv run lol-stats aggregate --output ../web/public/data
```

※ 開発用キーは24時間で失効し、レート制限は目安 `20 req/秒`・`100 req/2分`（デフォルト設定 `18:1,95:120` で安全側制御）です。途中停止しても `match_queue` に状態が残るため、次回同じコマンドで続きから再開できます。

---

## 3. 完全自動運用（GitHub Actions + Cloudflare R2 + Cloudflare Pages）

自宅PCをつけっぱなしにせず 0円運用する構成です。

### Cloudflare 側の準備
1. **Cloudflare R2** でバケット（例: `lol-stats-state`）を作成し、R2 API トークン（Read & Write）を発行します。
2. **Cloudflare Pages** でプロジェクト（例: `lol-stats-jp`）を作成し、Pages 用の Cloudflare API トークンを発行します。

### GitHub Repository Secrets / Variables 設定
リポジトリの **Settings > Secrets and variables > Actions** に以下を登録します。

- **Secrets**:
  - `RIOT_API_KEY`
  - `R2_ENDPOINT_URL`（例: `https://<ACCOUNT_ID>.r2.cloudflarestorage.com`）
  - `R2_ACCESS_KEY_ID`
  - `R2_SECRET_ACCESS_KEY`
  - `CLOUDFLARE_API_TOKEN`
  - `CLOUDFLARE_ACCOUNT_ID`
  - `GOOGLE_APPLICATION_CREDENTIALS_JSON`（推奨・Vertex AI サービスアカウント JSON の中身。Google AI Pro クレジットを初期持ち出し 0 円で直接消費して「AI 攻略メモ」を自動バッチ生成）
  - `GEMINI_API_KEY`（任意・Google AI Studio 経由を使う場合）
- **Variables（任意・デフォルト値あり）**:
  - `R2_BUCKET_NAME`（デフォルト: `lol-stats-state`）
  - `R2_DB_KEY`（デフォルト: `state/lol_stats.sqlite.gz`）
  - `CF_PAGES_PROJECT`（デフォルト: `lol-stats-jp`）
  - `RIOT_PLATFORMS`（デフォルト: `jp1,kr,euw1,na1`、`asia`/`europe`/`americas` ごとに並列収集）
  - `RIOT_RATE_LIMITS`（開発/Personal キー: `18:1,95:120`、Production Key 取得後: `450:10,28000:600` など）
  - `COLLECT_MAX_MINUTES`（デフォルト: `50`、1回の定期収集時間）
  - `COLLECT_MAX_MATCHES`（デフォルト: `20000`、1回の定期収集の最大試合数）
  - `KEEP_PATCHES`（デフォルト: `2`、R2 の SQLite に保持する直近パッチ数）
  - `GEMINI_GUIDE_MODEL`（デフォルト: `gemini-helium`、さらに重厚にしたい場合は `gemini-4-neon`）
  - `AI_GUIDE_MAX_PER_RUN`（デフォルト: `15`、1回の定期実行で生成する上限数）
  - `AI_GUIDE_MAX_COST_USD`（デフォルト: `0.50`、1回あたりの推定上限 USD）
  - `AI_GUIDE_MIN_GAMES`（デフォルト: `30`、AI 攻略メモを生成する最小試合数）

設定後、GitHub Actions の 3 つのワークフロー（手動 `workflow_dispatch` も可）で自動運用されます。
- **Collect Stats** (`collect.yml`): 毎時 `:23` に 50 分収集し、直近2パッチに整理して R2 へ保存
- **Aggregate & Deploy Pages** (`deploy.yml`): 4 時間おき（`17 */4 * * *`）に R2 から集計・ビルドして Cloudflare Pages へデプロイ
- **Generate AI Guides** (`ai-guides.yml`): 1 日 1 回（UTC `03:18`）に未生成の AI 攻略メモをバッチ生成して R2 へキャッシュ保存（`collect.yml` とは `lol-stats-r2-writer` で排他制御）

### AI 攻略メモのバッチ生成（Google AI Pro クレジット活用）
実戦統計（ルーン・2コア・対構成ビルド・不利対面）をもとに、試合前のロード画面で3秒で読める日本語の「AI 攻略メモ」を Gemini API で事前生成し、静的 JSON に埋め込んで Cloudflare Pages から配信します。生成済みメモは SQLite（`ai_guides` テーブル）にキャッシュされて R2 へ保存されるため、同じパッチでは二重生成されません。

```powershell
cd collector

# 1. まず --dry-run で対象件数と推定コストを確認（API 呼び出しなし）
uv run lol-stats generate-guides --output ../web/public/data --dry-run

# 2. お気に入りチャンピオン数体だけお試し生成
uv run lol-stats generate-guides --output ../web/public/data --champions Garen,Darius,Yasuo --min-games 5

# 3. 上位チャンピオンをバッチ生成（上限件数 & USD 予算キャップつき）
uv run lol-stats generate-guides --output ../web/public/data --model gemini-helium --max-guides 30 --max-cost-usd 0.50
```

### Production Key 申請時のチェックリスト
- 動作するプロトタイプ（ローカル収集 + Cloudflare Pages 公開 URL）を用意する
- サイトに免責表記（フッターに表示済み）、利用規約・プライバシーポリシーを用意する
- 収益化（広告など）を行う場合は Riot Developer Policy の事前条件を確認する

---

## 4. MCP サーバー連携（リモート `/mcp` & ローカル `lol-stats-mcp`）

Antigravity などの MCP 対応 AI クライアントから、公開中の JP1 Emerald+ 統計・ビルド・ボット相性・ドラフトカウンター相談を直接自然言語で呼び出せます。

### 方法 A: Cloudflare リモート MCP（推奨・インストール不要）
Cloudflare Pages Functions（`web/functions/mcp.ts`・依存ゼロの純粋 TypeScript / V8 実行）により、`https://lol-stats-jp.pages.dev/mcp` へ Streamable HTTP で直接問い合わせできます。

`~/.gemini/config/mcp_config.json` の `"mcpServers"` に URL を1行追加するだけでどの端末からも利用できます：

```json
{
  "mcpServers": {
    "lol-stats-jp": {
      "url": "https://lol-stats-jp.pages.dev/mcp"
    }
  }
}
```

### 提供ツール（5種）
- `get_patch_overview`: 現在のパッチ一覧・集計試合数・更新日時を取得
- `get_tier_list`: ロール別（`ALL` / `TOP` / `JG` / `MID` / `BOT` / `SUP`）ティアランキングを取得
- `get_champion_build`: チャンピオン名（ひらがな・英語・略称OK）のルーン・スペル・ブーツ・2コア/個別アイテム・対構成別ビルド（`heavy_ad` / `heavy_ap` / `tanky` / `assassin`）・相性を取得
- `get_bot_lane_synergies`: `ADC × SUP` のボットレーン相性・シナジー補正を取得
- `recommend_draft_pick`: 相手チーム・味方チーム構成から、特定ロールのおすすめカウンターピックと相手構成対策を算出

### 方法 B: ローカル `stdio` MCP（オフライン / ローカル集計テスト用）
ローカルで集計した直後の `web/public/data` を直接参照したい場合や、`stdio` 専用クライアント向けです：

```json
{
  "mcpServers": {
    "lol-stats-jp-local": {
      "command": "uv",
      "args": [
        "--directory",
        "<PATH_TO_REPO>/lol-stats/collector",
        "run",
        "lol-stats-mcp"
      ]
    }
  }
}
```

※ ローカル JSON のみを参照する場合は `"env": { "LOL_STATS_DATA_DIR": "<PATH_TO_REPO>/lol-stats/web/public/data" }` を追加してください。

### バンピック画面のスクショ × MCP でピック相談（サイト側の API キー不要）
Web サイトに画像認識や API キーを設定しなくても、**お手元の MCP 対応 AI クライアントにバンピック画面のスクショを貼って MCP をつなぐだけ**で、構成全体を見たピック・ビルド相談ができます。

1. バンピック画面をスクショ（例: `Win+Shift+S`）して、MCP を接続した AI チャットに貼り付ける
2. 自分のロール・持ちチャンプ（任意）と一緒に次のように依頼する

```text
このバンピック画面から味方・敵・BAN を読み取って、lol-stats-jp の MCP（recommend_draft_pick）で
自分のロール（TOP）のおすすめピックを上位候補まで調べてください。
- BAN 済みとピック済みは除外してください
- 持ちチャンプ（ガレン / ダリウス / サイオン）を優先し、味方のダメージ偏り（AD/AP）と前衛バランスも見て提案してください
- 第一候補について get_champion_build でルーン・コアビルド・相手構成別の対策アイテムも合わせて出してください
```

AI 側の流れ：
- 画像から `role` / `enemies` / `allies` / `bans` を認識
- `recommend_draft_pick` で **対面相性・対敵構成・味方シナジー込みの推定勝率** と **敵構成診断（`heavy_ad` / `heavy_ap` / `tanky` / `assassin`）** を取得（現行 MCP には `bans` / `championPool` 引数がまだないため、`limit` を広めに取って AI 側で BAN 除外・持ちチャンプ絞り込みを行うのがコツ）
- 上位候補の `get_champion_build`（ボットレーンなら `get_bot_lane_synergies` も）を引いて、そのまま試合前の準備まで完結

### 質問例
- 「今の JP1 でダリウスとヤスオがいる相手に出すべきトップのおすすめピックと対策アイテムは？」
- 「ジンの対タンク2+構成向けアイテムと、相性の良いサポートを教えて」
- 「現在の JP1 Emerald+ のジャングル Tier 上位5体は？」

---

## 5. Google Colab Pro トップレーン対面解析ラボ（① タイムライン ML & ② 強化学習）

特定のトップレーン対面（デフォルト: **ガレン vs アンベッサ**）を深く攻略するための研究ラボです（設計詳細: [docs/MATCHUP_LAB_DESIGN.md](docs/MATCHUP_LAB_DESIGN.md)）。

### Google Colab Pro で開く
1. **① 実戦 `match-v5/timeline` × LightGBM + SHAP 解析**  
   [![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/mirenn/lol-stats/blob/main/notebooks/01_matchup_timeline_ml.ipynb)
2. **② LeagueSandbox 設計準拠ヘッドレス環境 × `MaskablePPO` 強化学習**  
   [![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/mirenn/lol-stats/blob/main/notebooks/02_toplane_rl_simulator.ipynb)

### ローカル CLI でのタイムライン収集・デモ生成

```powershell
cd collector

# Riot API キーなしで試せる合成タイムラインデータ（600試合）を生成
uv run lol-stats export-matchup-demo --champ Garen --opponent Ambessa --matches 600 --csv data/matchups/demo_garen_ambessa.csv

# 実データ収集（KR/JP1 等の該当マッチアップのみ match-v5/timeline を保存）
uv run lol-stats collect-matchup --champ Garen --opponent Ambessa --platform kr --max-matches 100 --max-seconds 600
```

### ローカルでの高速トライ＆エラー（`research/`）
本番用 `collector/.venv` とは独立した環境（`research/.venv`）で、少ないステップ数の検証を数秒〜1分で回せます：

```powershell
cd research
uv sync

# ① LightGBM + SHAP 解析（デモまたは収集済み JSONL）
uv run python run_quick_ml.py --mode demo --matches 600

# ② MaskablePPO 強化学習の軽量試行（各ステージ 5,000 ステップ）
uv run python run_quick_rl.py --steps-per-stage 5000 --calibration outputs/quick_ml/matchup_calibration.json
```

---

## 免責事項
LoL Stats JP isn't endorsed by Riot Games and doesn't reflect the views or opinions of Riot Games or anyone officially involved in producing or managing Riot Games properties.
