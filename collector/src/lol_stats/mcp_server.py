from __future__ import annotations

import json
import logging
import os
from pathlib import Path
import re
import sys
import time
from typing import Any

import httpx
from mcp.server.mcpserver import MCPServer

from .config import find_repo_root

logger = logging.getLogger(__name__)

DEFAULT_BASE_URL = "https://lol-stats-jp.pages.dev/data"
DEFAULT_CACHE_TTL_SECONDS = 600.0

TIER_RANK: dict[str, int] = {
    "S+": 6,
    "S": 5,
    "A": 4,
    "B": 3,
    "C": 2,
    "D": 1,
}

ROLE_ALIASES: dict[str, str] = {
    "ALL": "ALL",
    "TOP": "TOP",
    "トップ": "TOP",
    "JG": "JUNGLE",
    "JGL": "JUNGLE",
    "JUNGLE": "JUNGLE",
    "ジャングル": "JUNGLE",
    "MID": "MIDDLE",
    "MIDDLE": "MIDDLE",
    "ミッド": "MIDDLE",
    "BOT": "BOTTOM",
    "ADC": "BOTTOM",
    "BOTTOM": "BOTTOM",
    "ボット": "BOTTOM",
    "SUP": "UTILITY",
    "SUPP": "UTILITY",
    "SUPPORT": "UTILITY",
    "UTILITY": "UTILITY",
    "サポート": "UTILITY",
}

REGION_ALIASES: dict[str, str] = {
    "ALL": "ALL",
    "JP": "JP1",
    "JP1": "JP1",
    "KR": "KR",
    "EUW": "EUW1",
    "EUW1": "EUW1",
    "NA": "NA1",
    "NA1": "NA1",
}

CHAMPION_ALIASES: dict[str, list[str]] = {
  "MonkeyKing": ["wukong", "ウーコン", "ごくう", "悟空", "さる", "猿"],
  "Leblanc": ["lb", "leblanc", "ルブ"],
  "Warwick": ["ww", "おおかみ", "狼"],
  "MissFortune": ["mf", "エムエフ", "フォーチュン"],
  "TwistedFate": ["tf", "ティーエフ", "フェイト"],
  "JarvanIV": ["j4", "jv", "ジャーヴァン4", "じゃーばん"],
  "MasterYi": ["yi", "マイ"],
  "AurelionSol": ["asol", "オレソル"],
  "TahmKench": ["tk", "タムケン"],
  "Gangplank": ["gp", "ガンプラ"],
  "DrMundo": ["mundo", "ムンド"],
  "XinZhao": ["xin", "ジャオ"],
  "LeeSin": ["lee", "リー"],
  "Blitzcrank": ["blitz", "ブリッツ"],
  "Nautilus": ["naut", "ノーチ"],
  "Volibear": ["voli", "ボリ"],
  "Mordekaiser": ["morde", "モルデ"],
  "Heimerdinger": ["heimer", "ハイマー"],
  "Vladimir": ["vlad", "ブラッド", "ヴラッド"],
  "Tryndamere": ["trynd", "トリン"],
  "Fiddlesticks": ["fiddle", "フィドル"],
  "Cassiopeia": ["cass", "カシ"],
  "Katarina": ["kata", "カタ"],
  "Kassadin": ["kassa", "カサ"],
  "Malzahar": ["malz", "マルザ"],
  "Malphite": ["malph", "マルファ"],
  "Aphelios": ["aphe", "アフェ"],
  "Ezreal": ["ez", "エズ"],
  "Caitlyn": ["cait", "ケイト"],
  "Tristana": ["tris", "トリス"],
  "Evelynn": ["eve", "イヴリン", "エヴリン"],
  "Sejuani": ["seju", "セジュ"],
  "Lissandra": ["lissa", "リサ"],
  "Nidalee": ["nida", "ニダ"],
  "Hecarim": ["heca", "ヘカ"],
  "Nocturne": ["noc", "ノク"],
  "Renekton": ["renek", "レネク", "ワニ", "わに"],
  "Nasus": ["いぬ", "犬"],
  "Anivia": ["とり", "鳥"],
  "Azir": ["はと", "鳩"],
  "Yuumi": ["ねこ", "猫"],
  "Twitch": ["ねずみ", "ネズミ"],
  "Teemo": ["ちーも", "チーモ"],
  "KSante": ["ksante", "カサンテ"],
  "Khazix": ["khazix", "k6", "カジ"],
  "Kaisa": ["kaisa", "カイサ"],
  "Chogath": ["cho", "チョガス"],
  "KogMaw": ["kog", "コグ"],
  "Velkoz": ["vel", "ヴェルコズ", "ベルコズ"],
  "RekSai": ["rek", "レクサイ"],
  "Belveth": ["bel", "ベルヴェス", "べるべす"],
  "Nunu": ["ヌヌ"],
  "Renata": ["レナータ"],
  "Seraphine": ["sera", "セラ"],
  "Samira": ["サミラ"],
}

COMP_ADVICE: dict[str, dict[str, str]] = {
    "heavy_ad": {
        "label": "AD偏重",
        "tip": "プレート スチールキャップや物理防御アイテムの効率が高い構成です。",
    },
    "heavy_ap": {
        "label": "AP偏重",
        "tip": "マーキュリー ブーツや魔法防御アイテムの優先度が上がります。",
    },
    "tanky": {
        "label": "タンク多め",
        "tip": "物理/魔法貫通や最大HP割合ダメージ系のビルドが有効です。",
    },
    "assassin": {
        "label": "アサシン多め",
        "tip": "ゾーニャの砂時計・守護天使やピール性能の高いピックが有効です。",
    },
}

_SMALL_KANA_TRANS = str.maketrans("ァィゥェォャュョッ", "アイウエオヤユヨツ")
_PUNCT_RE = re.compile(r"[\s・'’\-_.=＝&＆]")


def _normalize_search_text(text: str) -> str:
    chars: list[str] = []
    for ch in text.strip():
        code = ord(ch)
        if 0x3041 <= code <= 0x3096:
            chars.append(chr(code + 0x60))
        else:
            chars.append(ch)
    out = "".join(chars)
    out = (
        out.replace("Ⅳ", "4")
        .replace("Ⅲ", "3")
        .replace("Ⅱ", "2")
        .replace("Ⅰ", "1")
        .lower()
    )
    out = _PUNCT_RE.sub("", out)
    return (
        out.replace("ヴァ", "バ")
        .replace("ヴィ", "ビ")
        .replace("ヴェ", "ベ")
        .replace("ヴォ", "ボ")
        .replace("ヴ", "ブ")
    )


def _relax_kana(text: str) -> str:
    return text.translate(_SMALL_KANA_TRANS).replace("ー", "")


def normalize_role(role: str | None) -> str:
    """Normalize Japanese/English role shorthand to Riot teamPosition values."""
    if not role:
        return "ALL"
    cleaned = role.strip().upper()
    if cleaned in ROLE_ALIASES:
        return ROLE_ALIASES[cleaned]
    ja_cleaned = role.strip()
    if ja_cleaned in ROLE_ALIASES:
        return ROLE_ALIASES[ja_cleaned]
    raise ValueError(
        f"不明なロール '{role}' です。TOP / JG / MID / BOT / SUP / ALL のいずれかを指定してください。"
    )


def normalize_region(region: str | None) -> str:
    """Normalize region aliases (ALL, JP/JP1, KR, EUW/EUW1, NA/NA1)."""
    if not region or not str(region).strip():
        return "ALL"
    cleaned = str(region).strip().upper()
    if cleaned in REGION_ALIASES:
        return REGION_ALIASES[cleaned]
    raise ValueError(
        f"不明なリージョン '{region}' です。ALL / JP1 / KR / EUW1 / NA1 のいずれかを指定してください。"
    )


def score_champion_match(query: str, name: str, key: str) -> int:
    """Return a relevance score (0-100) for matching a champion by name, key, or alias."""
    norm_query = _normalize_search_text(query)
    if not norm_query:
        return 0

    norm_name = _normalize_search_text(name)
    norm_key = _normalize_search_text(key)
    aliases = [_normalize_search_text(a) for a in CHAMPION_ALIASES.get(key, [])]
    aliases = [a for a in aliases if a]

    if norm_query == norm_name or norm_query == norm_key or norm_query in aliases:
        return 100

    best = 0
    if norm_name.startswith(norm_query) or norm_key.startswith(norm_query):
        best = max(best, 90)

    for alias in aliases:
        is_short_ascii = alias.isascii() and alias.isalnum() and len(alias) <= 3
        if is_short_ascii:
            if len(norm_query) >= 2 and alias.startswith(norm_query):
                best = max(best, 80)
        else:
            if alias.startswith(norm_query):
                best = max(best, 80)
            elif len(alias) >= 4 and len(norm_query) >= 2 and norm_query in alias:
                best = max(best, 55)

    if norm_query in norm_name or norm_query in norm_key:
        best = max(best, 65)

    if len(norm_query) >= 2:
        relaxed_q = _relax_kana(norm_query)
        relaxed_n = _relax_kana(norm_name)
        if relaxed_q and relaxed_q in relaxed_n:
            best = max(best, 55)

    return best


def resolve_champion_id(
    query: str | int,
    champions: dict[str, dict[str, Any]],
) -> tuple[int, dict[str, Any]]:
    """Resolve champion ID or Japanese/English/alias name to (championId, asset_dict)."""
    raw = str(query).strip()
    if raw.isdigit() and raw in champions:
        return int(raw), champions[raw]

    best_score = 0
    best_pair: tuple[int, dict[str, Any]] | None = None
    for id_str, champ in champions.items():
        score = score_champion_match(raw, str(champ["name"]), str(champ["key"]))
        if score > best_score:
            best_score = score
            best_pair = (int(id_str), champ)

    if best_pair is not None and best_score > 0:
        return best_pair

    raise ValueError(f"チャンピオン '{query}' が見つかりませんでした。")


class StatsDataProvider:
    """Loads aggregated static JSON files from disk or Cloudflare Pages with TTL caching."""

    def __init__(
        self,
        *,
        local_dir: Path | None = None,
        base_url: str | None = None,
        ttl_seconds: float = DEFAULT_CACHE_TTL_SECONDS,
    ) -> None:
        env_dir = os.getenv("LOL_STATS_DATA_DIR", "").strip()
        if local_dir is not None:
            self._local_dir: Path | None = local_dir.resolve()
        elif env_dir:
            self._local_dir = Path(env_dir).resolve()
        else:
            self._local_dir = None

        self._base_url = (
            base_url or os.getenv("LOL_STATS_BASE_URL", DEFAULT_BASE_URL)
        ).rstrip("/")
        self._fallback_dir = find_repo_root() / "web" / "public" / "data"
        self._ttl = ttl_seconds
        self._cache: dict[str, tuple[float, dict[str, Any]]] = {}

    def _load_json(self, rel_path: str) -> dict[str, Any]:
        now = time.monotonic()
        cached = self._cache.get(rel_path)
        if cached is not None and (now - cached[0]) < self._ttl:
            return cached[1]

        if self._local_dir is not None:
            target = self._local_dir / rel_path
            if not target.is_file():
                raise FileNotFoundError(f"統計データが見つかりません: {target}")
            data = json.loads(target.read_text(encoding="utf-8"))
            self._cache[rel_path] = (now, data)
            return data

        url = f"{self._base_url}/{rel_path}"
        try:
            resp = httpx.get(url, timeout=15.0)
            resp.raise_for_status()
            data = resp.json()
            self._cache[rel_path] = (now, data)
            return data
        except (httpx.HTTPError, ValueError) as exc:
            fallback = self._fallback_dir / rel_path
            if fallback.is_file():
                logger.warning(
                    "Failed to fetch %s (%s); using local fallback %s",
                    url,
                    exc,
                    fallback,
                )
                data = json.loads(fallback.read_text(encoding="utf-8"))
                self._cache[rel_path] = (now, data)
                return data
            raise RuntimeError(f"統計データの取得に失敗しました ({url}): {exc}") from exc

    def get_meta(self) -> dict[str, Any]:
        return self._load_json("meta.json")

    def get_assets(self) -> dict[str, Any]:
        return self._load_json("assets.json")

    def resolve_scope(
        self, patch: str | None = None, region: str | None = None
    ) -> tuple[str, str, str]:
        """Return (resolved_patch, normalized_region, relative_prefix_dir)."""
        meta = self.get_meta()
        if patch:
            if patch in meta.get("patches", []):
                resolved_patch = patch
            else:
                raise ValueError(
                    f"パッチ '{patch}' は存在しません。利用可能: {meta.get('patches', [])}"
                )
        else:
            latest = meta.get("latestPatch")
            if not latest:
                raise RuntimeError("利用可能なパッチデータがありません。")
            resolved_patch = str(latest)

        norm_region = normalize_region(region)
        if norm_region == "ALL":
            return resolved_patch, "ALL", resolved_patch

        by_patch_region = meta.get("totalMatchesByPatchAndRegion") or {}
        patch_regions = by_patch_region.get(resolved_patch)
        if isinstance(patch_regions, dict):
            if patch_regions.get(norm_region, 0) <= 0:
                available = [r for r, c in patch_regions.items() if r != "ALL" and c > 0]
                raise ValueError(
                    f"パッチ '{resolved_patch}' にリージョン '{norm_region}' のデータがありません。利用可能: {available}"
                )
            return resolved_patch, norm_region, f"{resolved_patch}/regions/{norm_region}"

        # Legacy meta.json fallback without region split
        if str(meta.get("region", "JP1")).upper() == norm_region:
            return resolved_patch, norm_region, resolved_patch
        available_regions = meta.get("regions") or [meta.get("region", "JP1")]
        if norm_region not in available_regions:
            raise ValueError(
                f"リージョン '{norm_region}' のデータがありません。利用可能: {available_regions}"
            )
        return resolved_patch, norm_region, f"{resolved_patch}/regions/{norm_region}"

    def resolve_patch(self, patch: str | None = None) -> str:
        resolved_patch, _, _ = self.resolve_scope(patch, "ALL")
        return resolved_patch

    def get_summary(
        self, patch: str | None = None, region: str | None = None
    ) -> dict[str, Any]:
        _, _, prefix = self.resolve_scope(patch, region)
        return self._load_json(f"{prefix}/summary.json")

    def get_champion_detail(
        self,
        champion_id: int,
        patch: str | None = None,
        region: str | None = None,
    ) -> dict[str, Any]:
        _, _, prefix = self.resolve_scope(patch, region)
        return self._load_json(f"{prefix}/champions/{champion_id}.json")

    def get_bot_duos(
        self, patch: str | None = None, region: str | None = None
    ) -> dict[str, Any]:
        _, _, prefix = self.resolve_scope(patch, region)
        return self._load_json(f"{prefix}/bot_duos.json")

    def get_draft_matrix(
        self, patch: str | None = None, region: str | None = None
    ) -> dict[str, Any]:
        _, _, prefix = self.resolve_scope(patch, region)
        return self._load_json(f"{prefix}/draft_matrix.json")


def query_patch_overview(
    provider: StatsDataProvider,
    patch: str | None = None,
    region: str | None = None,
) -> dict[str, Any]:
    meta = provider.get_meta()
    active_patch, active_region, _ = provider.resolve_scope(patch, region)
    return {
        "activePatch": active_patch,
        "activeRegion": active_region,
        "latestPatch": meta.get("latestPatch"),
        "patches": meta.get("patches", []),
        "totalMatchesByPatch": meta.get("totalMatchesByPatch", {}),
        "totalMatchesByPatchAndRegion": meta.get("totalMatchesByPatchAndRegion", {}),
        "generatedAt": meta.get("generatedAt"),
        "ddragonVersion": meta.get("ddragonVersion"),
        "region": meta.get("region", "JP1"),
        "regions": meta.get("regions", [meta.get("region", "JP1")]),
        "tierFilter": meta.get("tierFilter", "EMERALD+"),
        "isSampleData": bool(meta.get("isSampleData", False)),
    }


def query_tier_list(
    provider: StatsDataProvider,
    *,
    role: str = "ALL",
    sort_by: str = "tier",
    min_games: int = 1,
    limit: int = 20,
    patch: str | None = None,
    region: str | None = None,
) -> dict[str, Any]:
    norm_role = normalize_role(role)
    _, active_region, _ = provider.resolve_scope(patch, region)
    summary = provider.get_summary(patch, region=region)
    assets = provider.get_assets()
    champions = assets["champions"]

    rows = [
        r
        for r in summary.get("rows", [])
        if (norm_role == "ALL" or r["role"] == norm_role) and r["games"] >= min_games
    ]

    if sort_by == "winRate":
        rows.sort(key=lambda r: (r["winRate"], r["games"]), reverse=True)
    elif sort_by == "pickRate":
        rows.sort(key=lambda r: (r["pickRate"], r["winRate"]), reverse=True)
    elif sort_by == "banRate":
        rows.sort(key=lambda r: (r["banRate"], r["winRate"]), reverse=True)
    elif sort_by == "games":
        rows.sort(key=lambda r: (r["games"], r["winRate"]), reverse=True)
    else:
        rows.sort(
            key=lambda r: (TIER_RANK.get(r["tier"], 0), r["winRate"], r["games"]),
            reverse=True,
        )

    enriched = []
    for r in rows[: max(1, min(limit, 100))]:
        champ = champions.get(str(r["championId"]), {})
        enriched.append(
            {
                "championId": r["championId"],
                "name": champ.get("name", str(r["championId"])),
                "key": champ.get("key", ""),
                "role": r["role"],
                "tier": r["tier"],
                "winRate": r["winRate"],
                "pickRate": r["pickRate"],
                "banRate": r["banRate"],
                "games": r["games"],
            }
        )

    return {
        "patch": summary["patch"],
        "region": summary.get("region", active_region),
        "totalMatches": summary["totalMatches"],
        "role": norm_role,
        "sortBy": sort_by,
        "rows": enriched,
    }


def query_champion_build(
    provider: StatsDataProvider,
    *,
    champion: str,
    role: str | None = None,
    vs_comp: str | None = None,
    patch: str | None = None,
    region: str | None = None,
) -> dict[str, Any]:
    assets = provider.get_assets()
    champions = assets["champions"]
    items_map = assets["items"]
    runes_map = assets["runes"]
    trees_map = assets["runeTrees"]
    spells_map = assets["spells"]

    champ_id, champ_meta = resolve_champion_id(champion, champions)
    _, active_region, _ = provider.resolve_scope(patch, region)
    detail = provider.get_champion_detail(champ_id, patch=patch, region=region)
    roles_dict = detail["roles"]

    requested_role = normalize_role(role) if role else detail["defaultRole"]
    if requested_role == "ALL" or requested_role not in roles_dict:
        active_role = detail["defaultRole"]
    else:
        active_role = requested_role

    rs = roles_dict[active_role]

    def fmt_items(item_list: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [
            {
                "itemId": it["itemId"],
                "name": items_map.get(str(it["itemId"]), {}).get("name", str(it["itemId"])),
                "winRate": it["winRate"],
                "pickRate": it["pickRate"],
                "games": it["games"],
            }
            for it in item_list
        ]

    runes_out = [
        {
            "keystone": runes_map.get(str(r["keystoneId"]), {}).get(
                "name", str(r["keystoneId"])
            ),
            "primaryStyle": trees_map.get(str(r["primaryStyleId"]), {}).get(
                "name", str(r["primaryStyleId"])
            ),
            "subStyle": trees_map.get(str(r["subStyleId"]), {}).get(
                "name", str(r["subStyleId"])
            ),
            "winRate": r["winRate"],
            "pickRate": r["pickRate"],
            "games": r["games"],
        }
        for r in rs.get("runes", [])[:4]
    ]

    spells_out = [
        {
            "spells": [
                spells_map.get(str(sid), {}).get("name", str(sid))
                for sid in sp["spellIds"]
            ],
            "winRate": sp["winRate"],
            "pickRate": sp["pickRate"],
            "games": sp["games"],
        }
        for sp in rs.get("spells", [])[:4]
    ]

    cores_out = [
        {
            "items": [
                items_map.get(str(iid), {}).get("name", str(iid))
                for iid in cb["itemIds"]
            ],
            "winRate": cb["winRate"],
            "pickRate": cb["pickRate"],
            "games": cb["games"],
        }
        for cb in rs.get("coreBuilds", [])[:5]
    ]

    matchups_raw = rs.get("matchups", [])
    by_worst = sorted(matchups_raw, key=lambda m: (m["winRate"], -m["games"]))
    by_best = sorted(matchups_raw, key=lambda m: (-m["winRate"], -m["games"]))

    def fmt_matchups(ms: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [
            {
                "championId": m["opponentChampionId"],
                "name": champions.get(str(m["opponentChampionId"]), {}).get(
                    "name", str(m["opponentChampionId"])
                ),
                "winRate": m["winRate"],
                "games": m["games"],
            }
            for m in ms
        ]

    vs_comp_builds = rs.get("vsCompBuilds") or {}
    comp_section: dict[str, Any] | None = None
    if vs_comp:
        bucket_key = vs_comp.strip().lower()
        if bucket_key not in COMP_ADVICE:
            raise ValueError(
                f"不明な vs_comp '{vs_comp}' です。heavy_ad / heavy_ap / tanky / assassin のいずれかを指定してください。"
            )
        bucket_data = vs_comp_builds.get(bucket_key)
        if bucket_data:
            comp_section = {
                "bucket": bucket_key,
                "label": COMP_ADVICE[bucket_key]["label"],
                "games": bucket_data["games"],
                "winRate": bucket_data["winRate"],
                "boots": fmt_items(bucket_data.get("boots", [])),
                "items": fmt_items(bucket_data.get("items", [])),
            }
        else:
            comp_section = {
                "bucket": bucket_key,
                "label": COMP_ADVICE[bucket_key]["label"],
                "games": 0,
                "boots": [],
                "items": [],
            }

    result: dict[str, Any] = {
        "championId": champ_id,
        "name": champ_meta["name"],
        "key": champ_meta["key"],
        "patch": detail["patch"],
        "region": detail.get("region", active_region),
        "role": active_role,
        "availableRoles": list(roles_dict.keys()),
        "tier": rs["tier"],
        "winRate": rs["winRate"],
        "pickRate": rs["pickRate"],
        "banRate": detail["banRate"],
        "games": rs["games"],
        "kda": rs["kda"],
        "runes": runes_out,
        "spells": spells_out,
        "boots": fmt_items(rs.get("boots", [])[:4]),
        "coreBuilds": cores_out,
        "items": fmt_items(rs.get("items", [])[:10]),
        "hardCounters": fmt_matchups(by_worst[:5]),
        "favorableMatchups": fmt_matchups(by_best[:5]),
        "availableVsCompBuckets": {
            k: {"games": v["games"], "winRate": v["winRate"]}
            for k, v in vs_comp_builds.items()
        },
    }
    if comp_section is not None:
        result["vsCompBuild"] = comp_section

    if rs.get("aiGuide"):
        result["aiGuide"] = rs["aiGuide"]

    if active_role in ("BOTTOM", "UTILITY") and rs.get("synergies"):
        result["botPartners"] = [
            {
                "championId": s["partnerId"],
                "name": champions.get(str(s["partnerId"]), {}).get(
                    "name", str(s["partnerId"])
                ),
                "winRate": s["winRate"],
                "synergyDelta": s["synergyDelta"],
                "games": s["games"],
            }
            for s in rs["synergies"][:6]
        ]

    return result


def query_bot_lane_synergies(
    provider: StatsDataProvider,
    *,
    champion: str | None = None,
    min_games: int = 1,
    sort_by: str = "smoothedWinRate",
    limit: int = 15,
    patch: str | None = None,
    region: str | None = None,
) -> dict[str, Any]:
    assets = provider.get_assets()
    champions = assets["champions"]
    _, active_region, _ = provider.resolve_scope(patch, region)
    bot_duos = provider.get_bot_duos(patch, region=region)

    target_id: int | None = None
    if champion:
        target_id, _ = resolve_champion_id(champion, champions)

    duos = [
        d
        for d in bot_duos.get("duos", [])
        if d["games"] >= min_games
        and (target_id is None or d["adcId"] == target_id or d["supId"] == target_id)
    ]

    if sort_by == "synergyDelta":
        duos.sort(key=lambda d: (d["synergyDelta"], d["games"]), reverse=True)
    elif sort_by == "winRate":
        duos.sort(key=lambda d: (d["winRate"], d["games"]), reverse=True)
    elif sort_by == "games":
        duos.sort(key=lambda d: (d["games"], d["smoothedWinRate"]), reverse=True)
    else:
        duos.sort(key=lambda d: (d["smoothedWinRate"], d["games"]), reverse=True)

    rows = []
    for d in duos[: max(1, min(limit, 50))]:
        adc = champions.get(str(d["adcId"]), {})
        sup = champions.get(str(d["supId"]), {})
        rows.append(
            {
                "adc": {"championId": d["adcId"], "name": adc.get("name", str(d["adcId"]))},
                "sup": {"championId": d["supId"], "name": sup.get("name", str(d["supId"]))},
                "smoothedWinRate": d["smoothedWinRate"],
                "synergyDelta": d["synergyDelta"],
                "winRate": d["winRate"],
                "pickRate": d["pickRate"],
                "games": d["games"],
            }
        )

    return {
        "patch": bot_duos["patch"],
        "region": bot_duos.get("region", active_region),
        "totalMatches": bot_duos["totalMatches"],
        "filterChampionId": target_id,
        "duos": rows,
    }


def query_recommend_draft_pick(
    provider: StatsDataProvider,
    *,
    role: str,
    enemies: list[str] | None = None,
    allies: list[str] | None = None,
    limit: int = 10,
    patch: str | None = None,
    region: str | None = None,
) -> dict[str, Any]:
    norm_role = normalize_role(role)
    if norm_role == "ALL":
        raise ValueError("recommend_draft_pick には具体的なロール（TOP / JG / MID / BOT / SUP）を指定してください。")

    assets = provider.get_assets()
    champions = assets["champions"]
    _, active_region, _ = provider.resolve_scope(patch, region)
    matrix = provider.get_draft_matrix(patch, region=region)

    resolved_enemies: list[tuple[int, dict[str, Any]]] = [
        resolve_champion_id(name, champions) for name in (enemies or []) if str(name).strip()
    ]
    resolved_allies: list[tuple[int, dict[str, Any]]] = [
        resolve_champion_id(name, champions) for name in (allies or []) if str(name).strip()
    ]

    enemy_ids = [cid for cid, _ in resolved_enemies]
    ally_ids = [cid for cid, _ in resolved_allies]
    excluded = set(enemy_ids) | set(ally_ids)

    ad_count = sum(1 for _, c in resolved_enemies if c.get("damageType") == "AD")
    ap_count = sum(1 for _, c in resolved_enemies if c.get("damageType") == "AP")
    tank_count = sum(1 for _, c in resolved_enemies if c.get("isTank"))
    assassin_count = sum(1 for _, c in resolved_enemies if c.get("isAssassin"))

    active_buckets: list[str] = []
    if ad_count >= 4 or (len(enemy_ids) >= 3 and ad_count >= 3 and ap_count == 0):
        active_buckets.append("heavy_ad")
    if ap_count >= 3 or (len(enemy_ids) >= 3 and ap_count >= 2 and ad_count == 0):
        active_buckets.append("heavy_ap")
    if tank_count >= 2:
        active_buckets.append("tanky")
    if assassin_count >= 2:
        active_buckets.append("assassin")

    ally_weight = 1.3 if norm_role in ("BOTTOM", "UTILITY") else 0.8
    scored: list[dict[str, Any]] = []

    for entry in matrix.get("entries", []):
        if entry["role"] != norm_role or entry["championId"] in excluded:
            continue

        games = int(entry["games"])
        wins = int(entry["wins"])
        base_wr = (wins + 8.0 * 0.5) / (games + 8.0)

        lane_map = {rec[0]: (rec[1], rec[2]) for rec in entry.get("vsLane", [])}
        enemy_map = {rec[0]: (rec[1], rec[2]) for rec in entry.get("vsEnemy", [])}
        ally_map = {rec[0]: (rec[1], rec[2]) for rec in entry.get("withAlly", [])}

        weighted_lift = 0.0
        evidence: list[str] = []

        for eid, emeta in resolved_enemies:
            ename = emeta["name"]
            if eid in lane_map:
                g, w = lane_map[eid]
                lift = (w + 4.0 * base_wr) / (g + 4.0) - base_wr
                weighted_lift += lift * 1.6
                evidence.append(f"対面 {ename} {w}勝{g - w}敗")
            if eid in enemy_map:
                g, w = enemy_map[eid]
                lift = (w + 4.0 * base_wr) / (g + 4.0) - base_wr
                weighted_lift += lift * 1.0
                if eid not in lane_map and g >= 2:
                    evidence.append(f"vs {ename} {w}勝{g - w}敗")

        for aid, ameta in resolved_allies:
            aname = ameta["name"]
            if aid in ally_map:
                g, w = ally_map[aid]
                lift = (w + 4.0 * base_wr) / (g + 4.0) - base_wr
                weighted_lift += lift * ally_weight
                evidence.append(f"味方 {aname} {w}勝{g - w}敗")

        est_wr = min(0.9, max(0.1, base_wr + weighted_lift)) * 100.0
        comp_delta = est_wr - (base_wr * 100.0)
        champ_meta = champions.get(str(entry["championId"]), {})

        scored.append(
            {
                "championId": entry["championId"],
                "name": champ_meta.get("name", str(entry["championId"])),
                "key": champ_meta.get("key", ""),
                "tier": entry["tier"],
                "estimatedWinRate": round(est_wr, 2),
                "compDelta": round(comp_delta, 2),
                "baseWinRate": entry["winRate"],
                "games": games,
                "evidence": evidence[:5],
            }
        )

    scored.sort(key=lambda x: (x["estimatedWinRate"], x["games"]), reverse=True)

    return {
        "patch": matrix["patch"],
        "region": matrix.get("region", active_region),
        "totalMatches": matrix["totalMatches"],
        "role": norm_role,
        "enemies": [{"championId": cid, "name": c["name"]} for cid, c in resolved_enemies],
        "allies": [{"championId": cid, "name": c["name"]} for cid, c in resolved_allies],
        "enemyCompDiagnosis": [
            {"bucket": b, **COMP_ADVICE[b]} for b in active_buckets
        ],
        "recommendations": scored[: max(1, min(limit, 25))],
    }


_PROVIDER: StatsDataProvider | None = None


def get_provider() -> StatsDataProvider:
    global _PROVIDER
    if _PROVIDER is None:
        _PROVIDER = StatsDataProvider()
    return _PROVIDER


mcp = MCPServer(
    "lol-stats-jp",
    instructions=(
        "Multi-region (JP1/KR/EUW1/NA1) Emerald+ League of Legends pre-game statistics server. "
        "Provides live tier lists, champion runes/spells/items, anti-composition builds, "
        "bot-lane duo synergies, and draft counter-pick recommendations."
    ),
)


@mcp.tool()
def get_patch_overview(
    patch: str | None = None,
    region: str | None = None,
) -> dict[str, Any]:
    """Get available patches, regions (ALL/JP1/KR/EUW1/NA1), match counts, Data Dragon version, and freshness metadata."""
    return query_patch_overview(get_provider(), patch=patch, region=region)


@mcp.tool()
def get_tier_list(
    role: str = "ALL",
    sort_by: str = "tier",
    min_games: int = 1,
    limit: int = 20,
    patch: str | None = None,
    region: str = "ALL",
) -> dict[str, Any]:
    """Get the Emerald+ champion tier list filtered by role (ALL/TOP/JG/MID/BOT/SUP) and optional region (ALL/JP1/KR/EUW1/NA1)."""
    return query_tier_list(
        get_provider(),
        role=role,
        sort_by=sort_by,
        min_games=min_games,
        limit=limit,
        patch=patch,
        region=region,
    )


@mcp.tool()
def get_champion_build(
    champion: str,
    role: str | None = None,
    vs_comp: str | None = None,
    patch: str | None = None,
    region: str = "ALL",
) -> dict[str, Any]:
    """Get runes, summoner spells, boots, 2-core builds, items, matchups, and optional vs_comp (heavy_ad/heavy_ap/tanky/assassin) builds for a champion."""
    return query_champion_build(
        get_provider(),
        champion=champion,
        role=role,
        vs_comp=vs_comp,
        patch=patch,
        region=region,
    )


@mcp.tool()
def get_bot_lane_synergies(
    champion: str | None = None,
    min_games: int = 1,
    sort_by: str = "smoothedWinRate",
    limit: int = 15,
    patch: str | None = None,
    region: str = "ALL",
) -> dict[str, Any]:
    """Get ADC x SUP bot-lane duo win rates and synergy deltas, optionally filtered to a specific champion and region."""
    return query_bot_lane_synergies(
        get_provider(),
        champion=champion,
        min_games=min_games,
        sort_by=sort_by,
        limit=limit,
        patch=patch,
        region=region,
    )


@mcp.tool()
def recommend_draft_pick(
    role: str,
    enemies: list[str] | None = None,
    allies: list[str] | None = None,
    limit: int = 10,
    patch: str | None = None,
    region: str = "ALL",
) -> dict[str, Any]:
    """Diagnose an enemy team composition and recommend counter-picks for the requested role based on lane, enemy-team, and ally synergy stats."""
    return query_recommend_draft_pick(
        get_provider(),
        role=role,
        enemies=enemies,
        allies=allies,
        limit=limit,
        patch=patch,
        region=region,
    )


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        stream=sys.stderr,
        force=True,
    )
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
