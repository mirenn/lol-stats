# LoL 統計サイト 構想・設計メモ (LoL Stats JP)

## 目的
LoLalytics が遅く、bot チェック（Cloudflare）で試合前の確認がしづらい。
そのため、軽くて bot チェックがなく、開いた瞬間にチャンピオン検索・ビルド・対面相性を確認できる自前の統計サイトを作る。

## 確定した運用・技術方針（完全0円〜ドメイン代のみ）
- **稼働モデル**: **GitHub Actions（定期バッチ）＋ Cloudflare R2（SQLite スナップショット退避）＋ Cloudflare Pages（静的フロント＋集計 JSON 配信）**
  - 常時稼働サーバーや自宅PCのつけっぱなしが不要。
  - SQLite は単一ファイルのため、ジョブ開始時に R2 から取得（`r2-pull`）し、収集・集計後に圧縮して R2 へ戻す（`r2-push`）。
  - 同じ Python CLI がローカルPCや VPS でもそのまま動くため、開発用キー期間中の手元実行や将来の VPS 移行もコード変更なしで可能。
- **フロントエンド**: **Vite + React + TypeScript + Tailwind CSS v4**
  - ログイン機能は不要（お気に入りピン留めやロール設定は `localStorage` に保存）。
  - Cloudflare Pages はデフォルトで CAPTCHA を出さず、静的アセット帯域も無制限。

```
[GitHub Actions (cron / 手動)]  ※開発時は手元PCでも実行可能
   ├─ r2-pull: Cloudflare R2 から state/lol_stats.sqlite.gz を取得・展開
   ├─ ddragon: Data Dragon (ja_JP) 最新バージョン・メタデータ取得
   ├─ collect: Riot API (JP1 Emerald+) から時間制限つきで増分収集（SQLite WAL）
   ├─ cleanup: 直近2パッチより古い生データを削除＋VACUUM
   ├─ aggregate: 2階層 JSON 出力（meta.json, assets.json, {patch}/summary.json, {patch}/champions/{id}.json）
   ├─ r2-push: sqlite3.Connection.backup() で安全なスナップショット作成 -> gzip -> R2 へ保存
   └─ build & deploy: Vite ビルド -> Cloudflare Pages へデプロイ
```

## データ元と API 設計
- **Riot Games 公式 API**:
  - `league-v4`（`jp1.api.riotgames.com`）: `EMERALD` / `DIAMOND` / `MASTER` / `GRANDMASTER` / `CHALLENGER` のプレイヤー列挙。現在の `LeagueEntryDTO` / `LeagueItemDTO` には `puuid` が直接含まれるため `summoner-v4` の追加リクエストを省略できる。
  - `match-v5`（`asia.api.riotgames.com`）: `queue=420&type=ranked` の試合ID一覧と試合詳細を取得（タイムラインは保存しない）。
  - **レート制限管理**: スライディングウィンドウ方式（`RIOT_RATE_LIMITS` で開発キー `18:1,95:120` と Production Key `450:10,28000:600` を設定切替）＋ `429 Retry-After` バックオフ。
  - **再開可能なキュー**: `match_queue(match_id PRIMARY KEY, status)` へ `INSERT OR IGNORE` し、重複排除しつつ `pending` からいつでも再開可能。`--max-seconds` でタイムアウト前に安全終了。
- **静的データ**: Data Dragon (`ja_JP`) の `champion.json`, `item.json`, `runesReforged.json`, `summoner.json` を使用し、アイコン画像は Data Dragon CDN を直接参照。
- 他サイトのスクレイピングは行わない。

## 最小版のスコープと精度ルール
- **対象**: JP1 サーバー、Emerald+ ランクソロ (`queueId = 420`)、直近2パッチ。
- **リメイク除外**: `gameDuration < 300`（5分未満）の試合は集計から除外。
- **ロールと対面紐付け**: `teamPosition`（`TOP`, `JUNGLE`, `MIDDLE`, `BOTTOM`, `UTILITY`）を使用し、敵チームの同ロールを `opponent_champion_id` として保存時に紐付け。
- **アイテム分類**: Data Dragon 定義に基づき、サモナーズリフト対象外・消耗品・トリンケットを除外し、進化/オーン強化品はベースアイテムへ正規化したうえで、完成ブーツと完成アイテム（2コア組み合わせ・個別完成品）のみ集計。
- **サモナースペル正規化**: フラッシュ（ID: 4）を含む組み合わせは常にフラッシュを先頭に正規化し、D/F キー配置の違いによる集計分散を防止。

## SQLite スキーマ
- `players(puuid PK, tier, division, lp, seed_updated_at, matches_checked_at, latest_match_timestamp)`
- `match_queue(match_id PK, status, discovered_tier, added_at, processed_at, error_msg)`
- `matches(match_id PK, patch, queue_id, game_creation, game_duration, match_tier)`
- `match_participants(match_id, participant_id, puuid, team_id, champion_id, role, opponent_champion_id, win, kills, deaths, assists, item0..item5, summoner1_id, summoner2_id, keystone_id, primary_style_id, sub_style_id)`
- `match_bans(match_id, team_id, pick_turn, champion_id)`（1試合内で両チーム重複BAN時は `COUNT(DISTINCT match_id)` で重複計上を防止）
- `meta_kv(key PK, value)`（サンプルデータ判定フラグ等）

## 配信 JSON スキーマ（2階層分割＋チーム文脈集計）
1. `meta.json`: 生成日時、最新パッチ、パッチ一覧、パッチ別試合数、`ddragonVersion`、`isSampleData`
2. `assets.json`: チャンピオン（ロール属性・AD/AP/Tank/Assassin 分類含む）・アイテム（ブーツ/完成品フラグ）・ルーン・ルーンツリー・スペル（`image.full` 保持）の軽量辞書
3. `{patch}/summary.json`: 全チャンピオン × ロールの `winRate`, `pickRate`, `banRate`, `tier`（S+〜D）, `games`, `wins`
4. `{patch}/bot_duos.json`: `BOTTOM` × `UTILITY` ペアの勝率・平滑化スコア・シナジー補正（`synergyDelta`）
5. `{patch}/draft_matrix.json`: 対面（`vsLane`）・対敵構成（`vsEnemy`）・味方シナジー（`withAlly`）のドラフト推奨用マトリクス
6. `{patch}/champions/{championId}.json`: ロール別タブ、平均 KDA、ルーン構成、スペル組み合わせ、ブーツ、2コアビルド、個別完成アイテム、対構成別ビルド（`vsCompBuilds`）、ボットパートナー相性（`synergies`）、対面相性（有利・不利カウンター）

## MCP サーバー連携（リモート `/mcp` & ローカル `lol-stats-mcp`）
- **リモート MCP（推奨・Cloudflare Pages Functions）**: `web/functions/mcp.ts` に依存ライブラリゼロの純粋 TypeScript（V8 直実行）で Streamable HTTP エンドポイント（`https://lol-stats-jp.pages.dev/mcp`）を実装。`context.env.ASSETS.fetch` と 5 分インメモリキャッシュで高速に静的 JSON を参照し、URL 1 行で任意の端末から利用可能。
- **ローカル MCP（`stdio`）**: `collector/src/lol_stats/mcp_server.py` に `mcp` SDK（`MCPServer` / `stdio`）版を実装し、ローカル集計 JSON 参照や `stdio` 専用クライアントに対応。

## 次フェーズ（第3弾）：Google Colab Pro 特定トップマッチアップ解析（引き継ぎメモ）
- **完了済み基盤（第1弾・第2弾）**: 本番サイト（`https://lol-stats-jp.pages.dev/`）、リモート Streamable HTTP MCP（`https://lol-stats-jp.pages.dev/mcp`）、ローカル `stdio` MCP（`lol-stats-mcp`）、ボットデュオ相性・フルドラフト推奨・対構成別ビルド集計、GitHub Actions + Cloudflare R2 自動収集パイプライン。
- **目的**: 特定のトップレーン対面（例: 自分のメインチャンプ vs 苦手・主要対面）に絞り、「どの時間帯・ウェーブ状況・レベル帯でどの行動（スキル上げ順、押し引き位置、初回リコール時期・購入品、オールイン/トレード判断）をとると勝率が上がるか」を明らかにする。
- **ステップ 1（最優先・実戦タイムライン機械学習）**:
  - 既存の `collector/`（レート制限・Data Dragon・SQLite/R2 基盤）を活かし、対象マッチアップ該当試合のみ `match-v5/timeline`（1分ごとの座標＝ライン押し引き位置、CS/XP/ゴールド差、スキル取得イベント、初回リコール購入アイテム、6分・14分時点のソロキル/デス・プレート差）を収集する専用スクリプトまたはサブコマンドを追加する。
  - Google Colab Pro 上で LightGBM + SHAP 等により勝敗・レーン有利（14分時点のゴールド/XP差）を予測・解釈し、具体的な行動ルール（「Lv1〜3の押し引き」「初回リコール条件と購入品」など）を抽出する。
- **ステップ 2（軽量ヘッドレスシミュレータ＋強化学習）**:
  - 既存のオープンソース実装（`LeagueSandbox/GameServer` や `lolgym` 等）のミニオンウェーブ進行・タワーターゲット・移動/CD・ダメージ計算のステート設計を参考にする（旧 Patch 4.20 クライアント依存の再現や、実ゲームクライアントへのメモリフック＝Vanguard 規約違反は行わない）。
  - 最新パッチの Data Dragon / Community Dragon 数値を読み込む純 Python 製の軽量 1v1 トップレーン環境（`Gymnasium` + `Stable-Baselines3` PPO 等）を構築し、Colab Pro の GPU/マルチコア CPU でウェーブ管理・リコールタイミングの最適方策を検証する。
- **次セッション開始時の最初に決めること**: 解析したい最初のトップレーンカード（自分側チャンプ × 相手側チャンプの 1〜3 組み合わせ）と、Colab ノートブックの配置場所（例: `notebooks/` ディレクトリ）。

## 注意・規約
- Riot 公式サイトに見える表示は禁止。フッターに公式免責表記を入れる。
- Production Key 申請時には、動作するプロトタイプ・公開URL・利用規約/プライバシーポリシーの提示が必要。有料化・広告等の収益化条件も申請前に確認する。
