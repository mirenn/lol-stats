# Top-Lane Matchup Lab 設計ドキュメント（Phase 3）

デフォルト対象対面: **ガレン (`86`) vs アンベッサ (`799`) — `TOP`**  
実行環境: **Google Colab Pro**（`notebooks/01_matchup_timeline_ml.ipynb`, `notebooks/02_toplane_rl_simulator.ipynb`）＋ ローカル CLI (`lol-stats`)

---

## 1. ① 実戦 `match-v5/timeline` 機械学習パイプライン (`lol_stats.timeline`)

### 1.1 レート制限と OTP（マスタリー）優先収集戦略
- 特定マッチアップ（例: Garen vs Ambessa）の試合数は通常キュー無作為抽出だと希薄になるため、`collector/src/lol_stats/timeline.py` の `collect_matchup_timelines()` では次の 2 段階＋絞り込みを行う。
  1. **既存 SQLite 活用 (`source="db" | "both"`)**: `match_participants` から対象 `(role, champion_id, opponent_champion_id)` に一致する `match_id` を優先取得。
  2. **OTP・上位帯探索 (`source="api" | "both"`)**:
     - `--seed-riot-ids`（`Name#TAG`）が指定された場合は `riot/account/v1`（`RiotClient.get_account_by_riot_id`）で PUUID を最優先取得。
     - 次に `league-v4`（`CHALLENGER` / `GRANDMASTER` / `MASTER` / `DIAMOND` / `EMERALD`）からプレイヤーを列挙し、`champion-mastery-v4`（`RiotClient.get_champion_mastery`）で対象 2 体のいずれかのマスタリーポイントが `--min-mastery`（既定 `25,000`）以上のプレイヤーのみ `get_match_ids` を照会する。
     - `match-v5` 詳細 JSON で対象対面が成立している試合のみ `get_match_timeline` を呼び出し、タイムライン API リクエスト数を最小化する。
- `--platform` オプションにより `kr`（高母数）や `jp1` 等を切り替え可能で、`platform_to_regional()` によって `asia` / `americas` / `europe` / `sea` を自動解決する。
- 出力は再開可能な JSONL（`match_id` 重複排除）＋ 平坦化 CSV。API キーなしでも `export-matchup-demo` / `generate_synthetic_matchup_dataset()` で同一スキーマのデモデータを生成できる。

### 1.2 トップレーン座標のサイド正規化 (`project_top_lane_position`)
- サモナーズリフト Top レーンは折れ線（L字型）構造のため、単純な `x + y` ではなく 11 点の `TOP_LANE_WAYPOINTS` ポリラインへ直交射影し、弧長比率 `s_raw ∈ [0.0, 1.0]` とレーン中心線からの垂直距離 `lane_dist` を算出する。
- Red サイド（`teamId == 200`）では `s_self = 1.0 - s_raw` として反転正規化する。
  - `s_self = 0.0`: 自陣ファウンテン
  - `s_self ≈ 0.28–0.36`: 自陣アウタータワー（T1）
  - `s_self = 0.50`: レーン中央
  - `s_self ≈ 0.64–0.72`: 敵陣アウタータワー（T1）
  - `s_self = 1.0`: 敵陣ファウンテン
- `lane_progress_to_sr_xy()` により逆変換も提供し、強化学習の軌道を実戦マップ上に重ねて可視化できる。

### 1.3 イベント抽出とデータリーク防止
- **`SKILL_LEVEL_UP`**: Lv1–3 スキル順 (`skill_order_lv3`)、Lv1–6 スキル順 (`skill_order_lv6`)、最優先マックススキル (`first_max_skill`)、`q_points_lv6` / `e_points_lv6`。
- **`CHAMPION_KILL`**: `solo_kills_6/14`、`solo_deaths_6/14`、および他レーナー/ジャングラー関与による `gank_deaths_6/14`。
- **`TURRET_PLATE_DESTROYED` / `BUILDING_KILL`**: `event["teamId"]` は「ダメージを受けたタワーの所有チーム」を表すため、`teamId == enemy_team_id` を自軍が奪ったプレート (`plates_taken_14`) として正確に計上。
- **`ELITE_MONSTER_KILL`**: `monsterType == "HORDE"`（ヴォイドグラブ）の取得数 `voidgrubs_team_14`。
- **`ITEM_PURCHASED` / `ITEM_UNDO`**: 購入後 30 秒以内の取り消しを相殺し、トリンケット除外後、90 秒未満を初期アイテム、90 秒以降を 25 秒ギャップでショップ訪問単位に集約。直前 45 秒以内のデスを伴う訪問は `is_death_buy` と判定して **初回自主リコール (`first_recall_sec`, `first_recall_items`)** と分離する。
- **リーク無し SHAP モデル**: Notebook 1 では `gold_diff_14` や `solo_kills_14` などの結果変数を説明変数から除外し、プレゲーム選択・Lv1–6 スキル順・序盤ポジション（2–4分 / 5–8分）・敵 JG 接近頻度・初回リコールタイミング/購入品・6分時点の状態のみから 14 分ゴールド差および勝敗を 5-Fold Stratified CV で予測・解釈する。

---

## 2. ② LeagueSandbox 設計準拠ヘッドレス環境 × 強化学習 (`research/toplane_sim`)

### 2.1 LeagueSandbox / クローン設計の応用と規約遵守
- `LeagueSandbox/GameServer` 等の設計（固定シミュレーション Tick、エンティティ別ステート管理、ミニオンウェーブ生成、ミニオンのアグロ切替、タワーのターゲット優先度・連続ヒットヒートアップ）を純 Python で再設計した。
- **規約遵守**: 旧 Patch 4.20 クライアントや実ゲームクライアントへのメモリフック（Vanguard 規約違反）は一切使用しない。基礎ステータスは `fetch_ddragon_champion_stats()` 経由で最新 Data Dragon から取得可能（オフライン時は Patch 16.24 基準の `DEFAULT_CHAMPION_STATS` にフォールバック）。

### 2.2 シミュレータ構造 (`TopLaneSimEngine`)
- **時間軸**: `t = 60.0s` 〜 `840.0s`（14:00 レーン戦終了）、1 ステップ `1.0s`（内部サブティック `0.5s` × 2 = 780 ステップ/エピソード）。
- **ウェーブ & 経験値**: 65s から 30s 周期で Melee×3 + Caster×3（3ウェーブごとに Cannon×1）を生成。経験値範囲 `XP_RANGE = 0.15` と公式非線形成長式 `lol_stat_at_level()` により Lv1–11 まで成長し、`skill_order` に沿って自動スキル取得。
- **タワー優先度 (`TurretState`)**: LeagueSandbox 同様に「味方チャンピオンを攻撃した敵チャンピオン」→「キャノン」→「近接」→「遠隔」→「敵チャンピオン」の順でターゲットし、チャンピオン連続ヒットごとに +40%（最大3スタック）のヒート補正を加算。1000 HP 削るごとにプレート（125g）を付与。
- **チャンピオン固有メカニクス**:
  - **ガレン**: 非戦闘 8 秒パッシブ回復、Q（+35% MS・追加ダメージ・1.5秒サイレンス）、W（4秒 30% DR ＋ 2.5秒シールド）、E（3秒スピン・複数ヒット＋25%物理防御低下）、R（減少 HP 比例トゥルーダメージ処刑＋イグナイト連携）。
  - **アンベッサ**: エネルギー 200（自然回復 12/s）、パッシブ（スキル使用後の強化 AA で追加ダメージ＋エネルギー 40 回復）、Q（最大 HP 割合ダメージ＋ウェーブ処理）、W（1.5秒シールド中に攻撃を受けると反撃スラム発動）、E（範囲ダメージ＋1.5秒スロウ）、R（ブリンク＋サプレッション＋物理防御貫通＋スキルオムニヴァンプ）。
- **純粋 1v1 設計（JG 除外）と実戦連携**:
  - 擬似ガンクのような確率ノイズを入れると本質的なウェーブ・トレード方策が歪むため、シミュレータには JG 要素を入れず**純粋 1v1 の理論上限**を探索する。
  - Notebook 1 が出力する `matchup_calibration.json`（推奨初期アイテム `recommended_starting_item`、優先スキル `recommended_first_max`、勝利試合リコール中央値 `median_win_first_recall_sec`）を `TopLaneMatchupEnv` に渡し、初期設定と相手 AI のリコール目安を実戦データに合わせる。

### 2.3 観測・行動・報酬・カリキュラム
- **観測 (`OBS_DIM = 48`)**: 自陣/敵陣視点に対して完全対称な 48 次元連続ベクトル（HP・シールド・リソース・正規化位置 `s_self`・レベル・ゴールド・CD・ウェーブ数・キャノン有無・タワーHP/プレート・Gold/XP差・パッシブ発動/強化AA待機フラグ `obs[46]`・チャンピオン識別子 `obs[47]`）。
- **行動 (`NUM_ACTIONS = 11` + `ActionMasker`)**:
  `HOLD_SPACE`, `PUSH_WAVE`, `FREEZE_THIN`, `LAST_HIT`, `TRADE_Q`, `DEFENSIVE_W`, `EXTENDED_E`, `ALL_IN_R`, `RETREAT`, `RECALL`, `TELEPORT_LANE`。
  死去中・CD 中・範囲外・エネルギー不足・拠点外での TP 等は `get_action_mask()` により無効化し、`sb3_contrib.MaskablePPO` で効率的に収束させる。
- **報酬設計 (PBRS + イベント報酬)**: ゴールド差・XP 差・HP 差・タワー HP 差・キル差に基づくポテンシャルベース報酬整形（PBRS）＋ CS/キル/デス/14分最終有利ボーナス。
- **学習パイプライン (`02_toplane_rl_simulator.ipynb`)**:
  1. Stage 1–3 カリキュラム（`passive_farmer` → `standard` → `aggressive`）
  2. Stage 4 交互 Self-Play（学習済みガレンを固定してアンベッサ PPO を学習し、その対策アンベッサに対してガレンを再調整）
  3. `export_timeline_record()` を介して Notebook 1 の実戦勝敗軌道と RL 最適軌道を直接比較（Sim-to-Real Bridge）。
