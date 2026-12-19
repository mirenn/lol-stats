from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import logging
from pathlib import Path
import sqlite3
import time
from typing import Any

import httpx

from .db import load_ai_guides_for_patch, upsert_ai_guide

logger = logging.getLogger(__name__)

CLOUD_PLATFORM_SCOPES: tuple[str, ...] = ("https://www.googleapis.com/auth/cloud-platform",)

GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"
DEFAULT_GUIDE_MODEL = "gemini-helium"
USD_TO_JPY_REF = 155.0

# Conservative USD per 1M token pricing (input, output incl. thinking) for budget guardrails.
MODEL_PRICING_PER_1M: dict[str, tuple[float, float]] = {
    "gemini-4-carbon": (4.00, 20.00),
    "gemini-4-argon": (4.00, 20.00),
    "gemini-4-neon": (3.00, 15.00),
    "gemini-4-helium": (1.50, 7.50),
    "gemini-helium": (1.50, 7.50),
    "gemini-4-hydrogen": (0.75, 3.75),
    "gemini-3.8-flash": (0.75, 3.75),
    "gemini-3.7-flash": (0.75, 3.75),
    "gemini-3.6-flash": (0.75, 3.75),
    "gemini-3.5-flash-lite": (0.30, 2.50),
    "gemini-3.5-flash": (0.75, 3.75),
    "gemini-3.1-pro": (2.00, 12.00),
    "gemini-3.1-flash-lite": (0.30, 2.50),
    "gemini-3-flash": (0.50, 3.00),
    "gemini-2.5-flash-lite": (0.10, 0.40),
    "gemini-2.5-flash": (0.30, 2.50),
    "gemini-2.5-pro": (1.25, 10.00),
    "gemini-2.0-flash": (0.10, 0.40),
}

ROLE_JA_MAP: dict[str, str] = {
    "TOP": "トップ",
    "JUNGLE": "ジャングル",
    "MIDDLE": "ミッド",
    "BOTTOM": "ボット (ADC)",
    "UTILITY": "サポート",
}

COMP_LABEL_MAP: dict[str, str] = {
    "heavy_ad": "対AD偏重",
    "heavy_ap": "対AP偏重",
    "tanky": "対タンク2+",
    "assassin": "対アサシン2+",
}

GUIDE_RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "headline": {"type": "STRING"},
        "powerSpikes": {
            "type": "ARRAY",
            "items": {"type": "STRING"},
        },
        "laningPlan": {
            "type": "ARRAY",
            "items": {"type": "STRING"},
        },
        "teamfightPlan": {
            "type": "ARRAY",
            "items": {"type": "STRING"},
        },
        "buildTips": {"type": "STRING"},
        "counterTips": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "opponentId": {"type": "INTEGER"},
                    "opponentName": {"type": "STRING"},
                    "tip": {"type": "STRING"},
                },
                "required": ["opponentId", "opponentName", "tip"],
            },
        },
    },
    "required": [
        "headline",
        "powerSpikes",
        "laningPlan",
        "teamfightPlan",
        "buildTips",
        "counterTips",
    ],
}


def estimate_cost_usd(model: str, prompt_tokens: int, output_tokens: int) -> float:
    """Estimate USD cost for a Gemini API call using conservative per-1M token rates."""
    normalized = model.strip().lower()
    in_rate, out_rate = (1.25, 10.00)
    for prefix, rates in MODEL_PRICING_PER_1M.items():
        if normalized.startswith(prefix):
            in_rate, out_rate = rates
            break
    return (max(0, prompt_tokens) * in_rate + max(0, output_tokens) * out_rate) / 1_000_000.0


def _strip_code_fence(text: str) -> str:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        cleaned = "\n".join(lines).strip()
    return cleaned


def _clean_text(value: Any, *, max_chars: int) -> str:
    text = " ".join(str(value or "").split()).strip()
    if len(text) > max_chars:
        text = text[: max_chars - 1].rstrip() + "…"
    return text


def _clean_string_list(values: Any, *, max_items: int, max_chars: int) -> list[str]:
    if not isinstance(values, list):
        return []
    out: list[str] = []
    for item in values:
        text = _clean_text(item, max_chars=max_chars)
        if text and text not in out:
            out.append(text)
        if len(out) >= max_items:
            break
    return out


def _select_hard_counters(
    role_stats: dict[str, Any],
    champions_assets: dict[str, dict[str, Any]],
    *,
    limit: int = 3,
) -> list[dict[str, Any]]:
    matchups = [
        m
        for m in role_stats.get("matchups", [])
        if str(m.get("opponentChampionId")) in champions_assets
    ]
    role_games = int(role_stats.get("games", 0))
    min_games = 10 if role_games >= 300 else (5 if role_games >= 100 else 3)
    eligible = [m for m in matchups if int(m.get("games", 0)) >= min_games]
    if len(eligible) < 3:
        eligible = matchups

    base_wr = float(role_stats.get("winRate", 50.0))

    def smoothed(m: dict[str, Any]) -> float:
        if isinstance(m.get("smoothedWinRate"), (int, float)):
            return float(m["smoothedWinRate"])
        g = int(m.get("games", 0))
        w = int(m.get("wins", 0))
        return ((w + 10.0 * (base_wr / 100.0)) / (g + 10.0)) * 100.0

    worst = [m for m in eligible if float(m.get("winRate", 50.0)) < 50.0]
    worst.sort(key=lambda m: (smoothed(m), -int(m.get("games", 0))))

    selected: list[dict[str, Any]] = []
    for m in worst[:limit]:
        opp_id = int(m["opponentChampionId"])
        opp_meta = champions_assets[str(opp_id)]
        selected.append(
            {
                "opponentId": opp_id,
                "opponentName": str(opp_meta.get("name", opp_id)),
                "winRate": round(float(m.get("winRate", 50.0)), 1),
                "games": int(m.get("games", 0)),
            }
        )
    return selected


def build_guide_prompt(
    *,
    patch: str,
    champion_id: int,
    role: str,
    detail: dict[str, Any],
    assets: dict[str, Any],
) -> tuple[str, list[dict[str, Any]]]:
    """Build a compact, stats-grounded Japanese prompt for Gemini structured output."""
    champions_map: dict[str, dict[str, Any]] = assets.get("champions", {})
    items_map: dict[str, dict[str, Any]] = assets.get("items", {})
    runes_map: dict[str, dict[str, Any]] = assets.get("runes", {})
    trees_map: dict[str, dict[str, Any]] = assets.get("runeTrees", {})
    spells_map: dict[str, dict[str, Any]] = assets.get("spells", {})

    champ_meta = champions_map.get(str(champion_id), {})
    champ_name = str(champ_meta.get("name", f"Champion {champion_id}"))
    champ_key = str(champ_meta.get("key", ""))
    role_stats: dict[str, Any] = detail["roles"][role]

    def item_name(iid: int) -> str:
        return str(items_map.get(str(iid), {}).get("name", iid))

    top_runes = []
    for r in role_stats.get("runes", [])[:2]:
        ks = runes_map.get(str(r["keystoneId"]), {}).get("name", str(r["keystoneId"]))
        sub = trees_map.get(str(r["subStyleId"]), {}).get("name", "")
        top_runes.append(f"{ks}(サブ:{sub}) 勝率{r['winRate']}%/採用{r['pickRate']}%")

    top_spells = []
    for sp in role_stats.get("spells", [])[:2]:
        names = [
            str(spells_map.get(str(sid), {}).get("name", sid))
            for sid in sp.get("spellIds", [])
        ]
        top_spells.append(f"{'+'.join(names)} 勝率{sp['winRate']}%")

    top_boots = [
        f"{item_name(b['itemId'])}({b['winRate']}%)"
        for b in role_stats.get("boots", [])[:2]
    ]
    top_cores = [
        f"{item_name(c['itemIds'][0])}+{item_name(c['itemIds'][1])}({c['winRate']}%/{c['games']}試合)"
        for c in role_stats.get("coreBuilds", [])[:3]
    ]

    vs_comp_lines: list[str] = []
    vs_comp = role_stats.get("vsCompBuilds") or {}
    for bucket, label in COMP_LABEL_MAP.items():
        bdata = vs_comp.get(bucket)
        if not bdata or int(bdata.get("games", 0)) < 5:
            continue
        b_items = [item_name(it["itemId"]) for it in bdata.get("items", [])[:3]]
        if b_items:
            vs_comp_lines.append(
                f"{label}({bdata['games']}試合): {', '.join(b_items)}"
            )

    hard_counters = _select_hard_counters(role_stats, champions_map, limit=3)
    counter_lines = [
        f"ID={c['opponentId']} {c['opponentName']} (勝率{c['winRate']}% / {c['games']}試合)"
        for c in hard_counters
    ]

    synergy_lines: list[str] = []
    if role in ("BOTTOM", "UTILITY"):
        for s in (role_stats.get("synergies") or [])[:3]:
            p_name = champions_map.get(str(s["partnerId"]), {}).get("name")
            if p_name:
                synergy_lines.append(
                    f"{p_name}(勝率{s['winRate']}%, シナジー{s['synergyDelta']:+.1f}%)"
                )

    stats_block = [
        f"対象: {champ_name} ({champ_key}) / ロール: {ROLE_JA_MAP.get(role, role)} / Patch {patch}",
        f"属性: ダメージ={champ_meta.get('damageType', 'UNKNOWN')}, タンク={champ_meta.get('isTank', False)}, アサシン={champ_meta.get('isAssassin', False)}",
        f"成績: Tier {role_stats.get('tier')} / 勝率 {role_stats.get('winRate')}% / ピック率 {role_stats.get('pickRate')}% / BAN率 {detail.get('banRate')}% / {role_stats.get('games')}試合",
        f"主要ルーン: {' / '.join(top_runes) if top_runes else 'データなし'}",
        f"主要スペル: {' / '.join(top_spells) if top_spells else 'データなし'}",
        f"主要ブーツ: {', '.join(top_boots) if top_boots else 'データなし'}",
        f"主要2コア: {' | '.join(top_cores) if top_cores else 'データなし'}",
    ]
    if vs_comp_lines:
        stats_block.append(f"対構成別アイテム傾向: {' / '.join(vs_comp_lines)}")
    if synergy_lines:
        stats_block.append(f"好相性ボットパートナー: {', '.join(synergy_lines)}")
    if counter_lines:
        stats_block.append(f"不利対面トップ3: {' | '.join(counter_lines)}")
    else:
        stats_block.append("不利対面トップ3: 十分なサンプルなし")

    prompt = (
        "あなたは League of Legends（Emerald+ ランクソロ）の上級コーチです。\n"
        "以下の実戦統計データをもとに、プレイヤーが試合前のロード画面で3秒で把握できる超実用的な日本語攻略メモを JSON で作成してください。\n\n"
        "厳守ルール:\n"
        "- 与えられた統計データ（アイテム名・ルーン・不利対面）に忠実に書くこと。古いシーズン削除アイテムや存在しない仕様を捏造しないこと。\n"
        "- 冗長な前置き・挨拶は一切禁止。簡潔な体言止め・行動指示で書くこと。\n"
        "- headline: 40文字以内の1行要約（このパッチでの強み・勝ち筋）。\n"
        "- powerSpikes: 2〜3個の短い箇条書き（各22文字以内。例: 'Lv6 ウルト解禁', 'ストライド完成時'）。\n"
        "- laningPlan: 2〜3個の具体的な序盤〜レーン戦アクション（各58文字以内）。\n"
        "- teamfightPlan: 2個の集団戦・中終盤の立ち回り（各58文字以内）。\n"
        "- buildTips: 主要2コアや対構成（AD/AP/タンク/アサシン）でのビルド切替意図（95文字以内）。\n"
        "- counterTips: 上記の「不利対面トップ3」に挙がった相手のみを対象に、その opponentId と opponentName をそのまま使い、具体的な対策を各1行（58文字以内）で書く。不利対面が空なら空配列 []。\n\n"
        "=== 実戦統計データ ===\n"
        + "\n".join(stats_block)
    )
    return prompt, hard_counters


def normalize_guide_payload(
    raw_data: dict[str, Any],
    *,
    patch: str,
    model: str,
    sample_games: int,
    hard_counters: list[dict[str, Any]],
    generated_at: str | None = None,
) -> dict[str, Any]:
    """Validate and sanitize Gemini JSON output into the canonical AiChampionGuide dict."""
    headline = _clean_text(raw_data.get("headline"), max_chars=50)
    if not headline:
        raise ValueError("Gemini guide response missing non-empty headline")

    power_spikes = _clean_string_list(
        raw_data.get("powerSpikes"), max_items=3, max_chars=28
    )
    laning_plan = _clean_string_list(
        raw_data.get("laningPlan"), max_items=3, max_chars=75
    )
    teamfight_plan = _clean_string_list(
        raw_data.get("teamfightPlan"), max_items=3, max_chars=75
    )
    build_tips = _clean_text(raw_data.get("buildTips"), max_chars=120)

    allowed_by_id = {c["opponentId"]: c["opponentName"] for c in hard_counters}
    allowed_by_name = {c["opponentName"]: c["opponentId"] for c in hard_counters}
    counter_tips: list[dict[str, Any]] = []
    seen_opp: set[int] = set()
    raw_counters = raw_data.get("counterTips")
    if isinstance(raw_counters, list):
        for item in raw_counters:
            if not isinstance(item, dict):
                continue
            opp_id_raw = item.get("opponentId")
            opp_name_raw = str(item.get("opponentName") or "").strip()
            tip = _clean_text(item.get("tip"), max_chars=75)
            if not tip:
                continue

            resolved_id: int | None = None
            if isinstance(opp_id_raw, int) and opp_id_raw in allowed_by_id:
                resolved_id = opp_id_raw
            elif isinstance(opp_id_raw, str) and opp_id_raw.isdigit() and int(opp_id_raw) in allowed_by_id:
                resolved_id = int(opp_id_raw)
            elif opp_name_raw in allowed_by_name:
                resolved_id = allowed_by_name[opp_name_raw]

            if resolved_id is None or resolved_id in seen_opp:
                continue
            seen_opp.add(resolved_id)
            counter_tips.append(
                {
                    "opponentId": resolved_id,
                    "opponentName": allowed_by_id[resolved_id],
                    "tip": tip,
                }
            )
            if len(counter_tips) >= 3:
                break

    return {
        "patch": patch,
        "model": model,
        "generatedAt": generated_at or datetime.now(timezone.utc).isoformat(),
        "sampleGames": int(sample_games),
        "headline": headline,
        "powerSpikes": power_spikes,
        "laningPlan": laning_plan,
        "teamfightPlan": teamfight_plan,
        "buildTips": build_tips,
        "counterTips": counter_tips,
    }


def build_generate_content_url(
    model: str,
    *,
    vertex_project: str = "",
    vertex_location: str = "global",
) -> str:
    """Build either the AI Studio or Vertex AI (Agent Platform) generateContent URL."""
    proj = vertex_project.strip()
    if proj:
        loc = (vertex_location or "global").strip() or "global"
        host = (
            "https://aiplatform.googleapis.com"
            if loc == "global"
            else f"https://{loc}-aiplatform.googleapis.com"
        )
        return (
            f"{host}/v1/projects/{proj}/locations/{loc}"
            f"/publishers/google/models/{model}:generateContent"
        )
    return f"{GEMINI_API_BASE}/{model}:generateContent"


def load_vertex_service_account_credentials(
    *,
    credentials_path: str = "",
    credentials_json: str = "",
) -> tuple[Any, str]:
    """Load Google Service Account credentials and return (credentials, detected_project_id)."""
    from google.oauth2 import service_account

    info: dict[str, Any] | None = None
    if credentials_json.strip():
        info = json.loads(credentials_json)
    elif credentials_path.strip():
        path = Path(credentials_path.strip()).expanduser()
        if not path.is_file():
            raise FileNotFoundError(f"Service account JSON file not found: {path}")
        info = json.loads(path.read_text(encoding="utf-8"))

    if not info:
        return None, ""

    creds = service_account.Credentials.from_service_account_info(
        info, scopes=list(CLOUD_PLATFORM_SCOPES)
    )
    project_id = str(info.get("project_id") or "").strip()
    return creds, project_id


def get_bearer_token(credentials: Any) -> str:
    """Refresh (if needed) and return an OAuth2 Bearer token from google-auth credentials."""
    from google.auth.transport.requests import Request

    if not credentials.valid or not credentials.token:
        credentials.refresh(Request())
    if not credentials.token:
        raise RuntimeError("Failed to obtain OAuth2 access token from service account credentials")
    return str(credentials.token)


def call_gemini_generate_guide(
    client: httpx.Client,
    *,
    api_key: str,
    model: str,
    prompt: str,
    vertex_project: str = "",
    vertex_location: str = "global",
    bearer_token: str = "",
    max_retries: int = 2,
) -> tuple[dict[str, Any], int, int]:
    """Call Gemini REST API (AI Studio or Vertex AI) with structured JSON output."""
    url = build_generate_content_url(
        model,
        vertex_project=vertex_project,
        vertex_location=vertex_location,
    )
    generation_config: dict[str, Any] = {
        "responseMimeType": "application/json",
        "responseSchema": GUIDE_RESPONSE_SCHEMA,
        "temperature": 0.35,
        "maxOutputTokens": 4096,
    }
    lower_model = model.lower()
    if "2.5-flash" in lower_model:
        generation_config["thinkingConfig"] = {"thinkingBudget": 512}
    elif "2.5-pro" in lower_model:
        generation_config["thinkingConfig"] = {"thinkingBudget": 1024}
    elif "helium" in lower_model or "gemini-4-" in lower_model:
        generation_config["thinkingConfig"] = {"thinkingLevel": "LOW"}

    payload = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": generation_config,
    }
    headers = {"Content-Type": "application/json"}
    if bearer_token:
        headers["Authorization"] = f"Bearer {bearer_token}"
    else:
        headers["x-goog-api-key"] = api_key

    last_exc: Exception | None = None
    for attempt in range(max_retries + 1):
        resp = client.post(url, headers=headers, json=payload)
        if resp.status_code in (401, 403):
            raise PermissionError(
                f"Gemini API authentication/permission error (HTTP {resp.status_code}): {resp.text[:300]}"
            )
        if resp.status_code in (429, 500, 502, 503, 504):
            last_exc = RuntimeError(
                f"Gemini API transient error (HTTP {resp.status_code}): {resp.text[:300]}"
            )
            if attempt < max_retries:
                sleep_s = 2.0 * (2**attempt)
                logger.warning(
                    "Gemini HTTP %s (attempt %d/%d); retrying in %.1fs",
                    resp.status_code,
                    attempt + 1,
                    max_retries + 1,
                    sleep_s,
                )
                time.sleep(sleep_s)
                continue
            raise last_exc

        if resp.status_code >= 400:
            raise RuntimeError(
                f"Gemini API error (HTTP {resp.status_code}): {resp.text[:300]}"
            )

        body = resp.json()
        candidates = body.get("candidates") or []
        if not candidates:
            raise ValueError(f"Gemini returned no candidates: {body}")
        parts = candidates[0].get("content", {}).get("parts") or []
        raw_text = "".join(
            str(p.get("text", ""))
            for p in parts
            if isinstance(p, dict) and not p.get("thought")
        ).strip()
        if not raw_text:
            raise ValueError("Gemini returned empty response text")

        parsed = json.loads(_strip_code_fence(raw_text))
        if not isinstance(parsed, dict):
            raise ValueError("Gemini JSON output was not an object")

        usage = body.get("usageMetadata") or {}
        prompt_tokens = int(usage.get("promptTokenCount") or 0)
        cand_tokens = int(usage.get("candidatesTokenCount") or 0)
        thought_tokens = int(usage.get("thoughtsTokenCount") or 0)
        output_tokens = cand_tokens + thought_tokens
        return parsed, prompt_tokens, output_tokens

    assert last_exc is not None
    raise last_exc


def _should_generate(
    existing: dict[str, object] | None,
    *,
    current_games: int,
    force: bool,
    refresh_days: int,
    now_utc: datetime,
) -> bool:
    if force or existing is None:
        return True
    if refresh_days <= 0:
        return False
    prev_games = int(existing.get("sample_games", 0) or 0)
    gen_at_raw = str(existing.get("generated_at") or "")
    try:
        gen_dt = datetime.fromisoformat(gen_at_raw)
        if gen_dt.tzinfo is None:
            gen_dt = gen_dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return True

    is_old = (now_utc - gen_dt) >= timedelta(days=refresh_days)
    grew_significantly = current_games >= max(prev_games * 2, prev_games + 100)
    return is_old and grew_significantly


def _resolve_champion_filter(
    champions_arg: str | None,
    champions_assets: dict[str, dict[str, Any]],
) -> set[int] | None:
    if not champions_arg or not champions_arg.strip():
        return None

    lookup: dict[str, int] = {}
    for cid_str, meta in champions_assets.items():
        cid = int(cid_str)
        lookup[cid_str] = cid
        lookup[str(meta.get("key", "")).strip().lower()] = cid
        lookup[str(meta.get("name", "")).strip().lower()] = cid

    selected: set[int] = set()
    unknown: list[str] = []
    for raw in champions_arg.split(","):
        token = raw.strip()
        if not token:
            continue
        matched = lookup.get(token.lower())
        if matched is None:
            unknown.append(token)
        else:
            selected.add(matched)

    if unknown:
        raise ValueError(f"Unknown champion filter entries: {', '.join(unknown)}")
    return selected


def inject_ai_guides_into_output(
    conn: sqlite3.Connection,
    output_dir: Path,
    *,
    patch: str,
) -> int:
    """Embed cached SQLite AI guides into exported champion JSON files for a patch."""
    cached = load_ai_guides_for_patch(conn, patch)
    if not cached:
        return 0

    parsed_by_champ: dict[int, dict[str, dict[str, Any]]] = {}
    for (cid, role), row in cached.items():
        try:
            guide_obj = json.loads(str(row["guide_json"]))
        except (ValueError, TypeError):
            continue
        if isinstance(guide_obj, dict):
            parsed_by_champ.setdefault(cid, {})[role] = guide_obj

    patch_dir = output_dir / patch
    if not patch_dir.is_dir():
        return 0

    scope_dirs = [patch_dir]
    regions_dir = patch_dir / "regions"
    if regions_dir.is_dir():
        scope_dirs.extend(p for p in regions_dir.iterdir() if p.is_dir())

    updated_files = 0
    for scope_dir in scope_dirs:
        champs_dir = scope_dir / "champions"
        if not champs_dir.is_dir():
            continue
        for cid, role_guides in parsed_by_champ.items():
            json_path = champs_dir / f"{cid}.json"
            if not json_path.is_file():
                continue
            detail = json.loads(json_path.read_text(encoding="utf-8"))
            roles_obj = detail.get("roles")
            if not isinstance(roles_obj, dict):
                continue
            changed = False
            for role, guide_obj in role_guides.items():
                if role in roles_obj and roles_obj[role].get("aiGuide") != guide_obj:
                    roles_obj[role]["aiGuide"] = guide_obj
                    changed = True
            if changed:
                json_path.write_text(
                    json.dumps(detail, ensure_ascii=False, separators=(",", ":")),
                    encoding="utf-8",
                )
                updated_files += 1

    return updated_files


def generate_ai_guides(
    conn: sqlite3.Connection,
    *,
    output_dir: Path,
    api_key: str = "",
    model: str = DEFAULT_GUIDE_MODEL,
    vertex_project: str = "",
    vertex_location: str = "global",
    credentials_path: str = "",
    credentials_json: str = "",
    patch: str | None = None,
    max_guides: int = 20,
    max_cost_usd: float = 0.50,
    min_games: int = 20,
    refresh_days: int = 14,
    champions_filter: str | None = None,
    force: bool = False,
    dry_run: bool = False,
    http_client: httpx.Client | None = None,
) -> dict[str, Any]:
    """Generate missing or stale AI champion guides via Gemini and persist in SQLite + static JSON."""
    meta_path = output_dir / "meta.json"
    assets_path = output_dir / "assets.json"
    if not meta_path.is_file() or not assets_path.is_file():
        raise FileNotFoundError(
            f"Aggregated static JSON not found in {output_dir}. Run `lol-stats aggregate` first."
        )

    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    assets = json.loads(assets_path.read_text(encoding="utf-8"))
    target_patch = patch or meta.get("latestPatch")
    if not target_patch:
        raise ValueError("No patch available in meta.json")

    summary_path = output_dir / target_patch / "summary.json"
    if not summary_path.is_file():
        raise FileNotFoundError(f"Summary file not found: {summary_path}")

    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    champions_assets: dict[str, dict[str, Any]] = assets.get("champions", {})
    allowed_champs = _resolve_champion_filter(champions_filter, champions_assets)

    cached = load_ai_guides_for_patch(conn, target_patch)
    now_utc = datetime.now(timezone.utc)

    rows = sorted(
        summary.get("rows", []),
        key=lambda r: int(r.get("games", 0)),
        reverse=True,
    )

    candidates: list[tuple[int, str, int]] = []
    skipped_cached = 0
    skipped_low_games = 0
    for row in rows:
        cid = int(row["championId"])
        role = str(row["role"])
        games = int(row.get("games", 0))
        if allowed_champs is not None and cid not in allowed_champs:
            continue
        if games < min_games:
            skipped_low_games += 1
            continue
        existing = cached.get((cid, role))
        if not _should_generate(
            existing,
            current_games=games,
            force=force,
            refresh_days=refresh_days,
            now_utc=now_utc,
        ):
            skipped_cached += 1
            continue
        candidates.append((cid, role, games))

    selected = candidates[: max(0, max_guides)]

    if dry_run:
        # Rough conservative token estimate: ~650 prompt tokens, ~900 output+thinking tokens per guide
        est_prompt = len(selected) * 650
        est_output = len(selected) * 900
        est_usd = estimate_cost_usd(model, est_prompt, est_output)
        return {
            "dryRun": True,
            "patch": target_patch,
            "model": model,
            "totalCandidates": len(candidates),
            "plannedCount": len(selected),
            "skippedCached": skipped_cached,
            "skippedLowGames": skipped_low_games,
            "estimatedCostUsd": round(est_usd, 4),
            "estimatedCostJpy": round(est_usd * USD_TO_JPY_REF, 1),
            "plannedTargets": [
                {
                    "championId": cid,
                    "name": champions_assets.get(str(cid), {}).get("name", str(cid)),
                    "role": role,
                    "games": games,
                }
                for cid, role, games in selected
            ],
        }

    if not selected:
        updated_files = inject_ai_guides_into_output(conn, output_dir, patch=target_patch)
        return {
            "dryRun": False,
            "patch": target_patch,
            "model": model,
            "generated": 0,
            "failed": 0,
            "skippedCached": skipped_cached,
            "skippedLowGames": skipped_low_games,
            "remainingCandidates": 0,
            "promptTokens": 0,
            "outputTokens": 0,
            "estimatedCostUsd": 0.0,
            "estimatedCostJpy": 0.0,
            "stoppedByBudget": False,
            "updatedJsonFiles": updated_files,
        }

    sa_creds, sa_project = load_vertex_service_account_credentials(
        credentials_path=credentials_path,
        credentials_json=credentials_json,
    )
    effective_vertex_project = vertex_project.strip() or (sa_project if sa_creds else "")

    if not api_key and sa_creds is None:
        raise ValueError(
            "GEMINI_API_KEY or Google Service Account credentials "
            "(GOOGLE_APPLICATION_CREDENTIALS / GOOGLE_APPLICATION_CREDENTIALS_JSON) is required."
        )

    generated = 0
    failed = 0
    total_prompt_tokens = 0
    total_output_tokens = 0
    total_cost_usd = 0.0
    stopped_by_budget = False
    detail_cache: dict[int, dict[str, Any]] = {}

    owns_client = http_client is None
    client = http_client or httpx.Client(timeout=60.0)
    try:
        for cid, role, games in selected:
            if max_cost_usd > 0 and total_cost_usd >= max_cost_usd:
                stopped_by_budget = True
                logger.info(
                    "Stopping guide generation: reached budget cap $%.4f / $%.4f",
                    total_cost_usd,
                    max_cost_usd,
                )
                break

            if cid not in detail_cache:
                detail_path = output_dir / target_patch / "champions" / f"{cid}.json"
                if not detail_path.is_file():
                    continue
                detail_cache[cid] = json.loads(detail_path.read_text(encoding="utf-8"))

            detail = detail_cache[cid]
            if role not in detail.get("roles", {}):
                continue

            champ_name = champions_assets.get(str(cid), {}).get("name", str(cid))
            prompt, hard_counters = build_guide_prompt(
                patch=target_patch,
                champion_id=cid,
                role=role,
                detail=detail,
                assets=assets,
            )

            try:
                bearer = get_bearer_token(sa_creds) if sa_creds is not None else ""
                raw_json, p_tok, o_tok = call_gemini_generate_guide(
                    client,
                    api_key=api_key,
                    model=model,
                    prompt=prompt,
                    vertex_project=effective_vertex_project,
                    vertex_location=vertex_location,
                    bearer_token=bearer,
                )
                guide = normalize_guide_payload(
                    raw_json,
                    patch=target_patch,
                    model=model,
                    sample_games=games,
                    hard_counters=hard_counters,
                )
                upsert_ai_guide(
                    conn,
                    patch=target_patch,
                    champion_id=cid,
                    role=role,
                    model=model,
                    sample_games=games,
                    generated_at=guide["generatedAt"],
                    guide_json=json.dumps(guide, ensure_ascii=False, separators=(",", ":")),
                )
                total_prompt_tokens += p_tok
                total_output_tokens += o_tok
                call_cost = estimate_cost_usd(model, p_tok, o_tok)
                total_cost_usd += call_cost
                generated += 1
                logger.info(
                    "Generated AI guide [%d/%d]: %s (%s) — tokens=%d+%d, est=$%.5f",
                    generated,
                    len(selected),
                    champ_name,
                    role,
                    p_tok,
                    o_tok,
                    call_cost,
                )
            except PermissionError:
                raise
            except Exception as exc:
                failed += 1
                logger.warning("Failed to generate AI guide for %s (%s): %s", champ_name, role, exc)
    finally:
        if owns_client:
            client.close()

    updated_files = inject_ai_guides_into_output(conn, output_dir, patch=target_patch)

    return {
        "dryRun": False,
        "patch": target_patch,
        "model": model,
        "generated": generated,
        "failed": failed,
        "skippedCached": skipped_cached,
        "skippedLowGames": skipped_low_games,
        "remainingCandidates": max(0, len(candidates) - generated),
        "promptTokens": total_prompt_tokens,
        "outputTokens": total_output_tokens,
        "estimatedCostUsd": round(total_cost_usd, 5),
        "estimatedCostJpy": round(total_cost_usd * USD_TO_JPY_REF, 2),
        "stoppedByBudget": stopped_by_budget,
        "updatedJsonFiles": updated_files,
    }
