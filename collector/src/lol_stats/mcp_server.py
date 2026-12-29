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

from .aggregator import DAMAGE_TYPE_OVERRIDES
from .config import find_repo_root

logger = logging.getLogger(__name__)

DEFAULT_BASE_URL = "https://lol-stats-jp.pages.dev/data"
DEFAULT_CACHE_TTL_SECONDS = 600.0
VS_SMOOTHING_GAMES = 5.0

TIER_RANK: dict[str, int] = {
    "S+": 6,
    "S": 5,
    "A": 4,
    "B": 3,
    "C": 2,
    "D": 1,
    "?": 0,
}

TANK_KEYS: frozenset[str] = frozenset(
    {
        "Alistar",
        "Amumu",
        "Blitzcrank",
        "Braum",
        "Chogath",
        "DrMundo",
        "Galio",
        "KSante",
        "Leona",
        "Malphite",
        "Maokai",
        "Nautilus",
        "Nunu",
        "Ornn",
        "Poppy",
        "Rammus",
        "Rell",
        "Sejuani",
        "Shen",
        "Singed",
        "Sion",
        "Skarner",
        "TahmKench",
        "Taric",
        "Thresh",
        "Zac",
    }
)

BRUISER_KEYS: frozenset[str] = frozenset(
    {
        "Aatrox",
        "Ambessa",
        "Briar",
        "Camille",
        "Darius",
        "Fiora",
        "Garen",
        "Gnar",
        "Gragas",
        "Gwen",
        "Hecarim",
        "Illaoi",
        "Irelia",
        "JarvanIV",
        "Jax",
        "Kayn",
        "Kled",
        "LeeSin",
        "MonkeyKing",
        "Mordekaiser",
        "Nasus",
        "Nocturne",
        "Olaf",
        "Pantheon",
        "RekSai",
        "Renekton",
        "Rengar",
        "Riven",
        "Rumble",
        "Sett",
        "Shyvana",
        "Swain",
        "Sylas",
        "Trundle",
        "Tryndamere",
        "Udyr",
        "Urgot",
        "Vi",
        "Viego",
        "Volibear",
        "Warwick",
        "XinZhao",
        "Yasuo",
        "Yone",
        "Yorick",
        "Zaahen",
    }
)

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


def _get_champion_profile(champ_meta: dict[str, Any]) -> dict[str, Any]:
    tags = [str(t) for t in (champ_meta.get("tags") or [])]
    key = str(champ_meta.get("key") or "")
    damage_type = DAMAGE_TYPE_OVERRIDES.get(key) or champ_meta.get("damageType") or "MIXED"
    is_tank = (key in TANK_KEYS) or (bool(champ_meta.get("isTank")) and key not in BRUISER_KEYS)
    is_assassin = bool(champ_meta.get("isAssassin")) or ("Assassin" in tags)
    if is_tank:
        frontline_tier = "tank"
    elif key in BRUISER_KEYS or "Fighter" in tags:
        frontline_tier = "bruiser"
    else:
        frontline_tier = "backline"
    return {
        "damageType": damage_type,
        "frontlineTier": frontline_tier,
        "isTank": is_tank,
        "isAssassin": is_assassin,
    }


def _get_smoothed_matchup_wr(matchup: dict[str, Any], base_win_rate_pct: float) -> float:
    raw = matchup.get("smoothedWinRate")
    if isinstance(raw, (int, float)):
        return float(raw)
    games = int(matchup.get("games", 0))
    wins = int(matchup.get("wins", 0))
    return ((wins + 10.0 * (base_win_rate_pct / 100.0)) / (games + 10.0)) * 100.0


def _rank_matchups(
    matchups: list[dict[str, Any]],
    role_games: int,
    base_win_rate_pct: float,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    min_ranking_games = 10 if role_games >= 300 else (5 if role_games >= 100 else 3)
    min_eligible = [m for m in matchups if int(m.get("games", 0)) >= min_ranking_games]
    eligible = min_eligible if len(min_eligible) >= 4 else matchups

    hard_counters = sorted(
        (m for m in eligible if float(m.get("winRate", 0.0)) < 50.0),
        key=lambda m: (_get_smoothed_matchup_wr(m, base_win_rate_pct), -int(m.get("games", 0))),
    )
    favorable = sorted(
        (m for m in eligible if float(m.get("winRate", 0.0)) >= 50.0),
        key=lambda m: (-_get_smoothed_matchup_wr(m, base_win_rate_pct), -int(m.get("games", 0))),
    )
    return hard_counters, favorable


def _decode_matchup_build(
    raw: dict[str, Any],
    sort_mode: str,
) -> dict[str, Any]:
    total_games = int(raw.get("g", 0))
    total_wins = int(raw.get("w", 0))
    denom = max(total_games, 1)
    base_rate = (total_wins / total_games) if total_games > 0 else 0.5

    def _rate(w: int, g: int) -> float:
        return round((w / g) * 100.0, 2) if g > 0 else 0.0

    def _smoothed(w: int, g: int) -> float:
        return (w + VS_SMOOTHING_GAMES * base_rate) / (g + VS_SMOOTHING_GAMES)

    def _sort_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        if sort_mode == "winrate":
            return sorted(
                rows,
                key=lambda x: (_smoothed(x["wins"], x["games"]), x["games"]),
                reverse=True,
            )
        return sorted(rows, key=lambda x: (x["games"], x["wins"]), reverse=True)

    def _stat(g: int, w: int) -> dict[str, Any]:
        return {
            "games": g,
            "wins": w,
            "winRate": _rate(w, g),
            "pickRate": round((g / denom) * 100.0, 2),
        }

    runes = _sort_rows(
        [
            {
                "keystoneId": int(row[0]),
                "primaryStyleId": int(row[1]),
                "subStyleId": int(row[2]),
                **_stat(int(row[3]), int(row[4])),
            }
            for row in raw.get("r", [])
        ]
    )
    spells = _sort_rows(
        [
            {
                "spellIds": [int(row[0]), int(row[1])],
                **_stat(int(row[2]), int(row[3])),
            }
            for row in raw.get("s", [])
        ]
    )
    boots = _sort_rows(
        [
            {"itemId": int(row[0]), **_stat(int(row[1]), int(row[2]))}
            for row in raw.get("b", [])
        ]
    )
    items = _sort_rows(
        [
            {"itemId": int(row[0]), **_stat(int(row[1]), int(row[2]))}
            for row in raw.get("i", [])
        ]
    )
    core_builds = _sort_rows(
        [
            {
                "itemIds": [int(row[0]), int(row[1])],
                **_stat(int(row[2]), int(row[3])),
            }
            for row in raw.get("c", [])
        ]
    )
    return {
        "games": total_games,
        "wins": total_wins,
        "winRate": _rate(total_wins, total_games),
        "runes": runes,
        "spells": spells,
        "boots": boots,
        "items": items,
        "coreBuilds": core_builds,
    }


def query_tier_list(
    provider: StatsDataProvider,
    *,
    role: str = "ALL",
    sort_by: str = "tier",
    min_games: int = 1,
    exclude_low_sample: bool = False,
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
        if (norm_role == "ALL" or r["role"] == norm_role)
        and r["games"] >= min_games
        and (not exclude_low_sample or r["tier"] != "?")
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
    vs_opponent: str | None = None,
    vs_sort: str = "winrate",
    vs_comp: str | None = None,
    patch: str | None = None,
    region: str | None = None,
) -> dict[str, Any]:
    vs_sort_norm = (vs_sort or "winrate").strip().lower()
    if vs_sort_norm not in ("winrate", "pick"):
        raise ValueError(
            f"不明な vs_sort '{vs_sort}' です。winrate / pick のいずれかを指定してください。"
        )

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
                "winRate": round(float(it["winRate"]), 2),
                "pickRate": round(float(it["pickRate"]), 2),
                "games": it["games"],
            }
            for it in item_list
        ]

    def fmt_runes(rune_list: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [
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
                "winRate": round(float(r["winRate"]), 2),
                "pickRate": round(float(r["pickRate"]), 2),
                "games": r["games"],
            }
            for r in rune_list
        ]

    def fmt_spells(spell_list: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [
            {
                "spells": [
                    spells_map.get(str(sid), {}).get("name", str(sid))
                    for sid in sp["spellIds"]
                ],
                "winRate": round(float(sp["winRate"]), 2),
                "pickRate": round(float(sp["pickRate"]), 2),
                "games": sp["games"],
            }
            for sp in spell_list
        ]

    def fmt_cores(core_list: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [
            {
                "items": [
                    items_map.get(str(iid), {}).get("name", str(iid))
                    for iid in cb["itemIds"]
                ],
                "winRate": round(float(cb["winRate"]), 2),
                "pickRate": round(float(cb["pickRate"]), 2),
                "games": cb["games"],
            }
            for cb in core_list
        ]

    matchups_raw = rs.get("matchups", [])
    by_worst, by_best = _rank_matchups(matchups_raw, int(rs["games"]), float(rs["winRate"]))

    def fmt_matchups(ms: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [
            {
                "championId": m["opponentChampionId"],
                "name": champions.get(str(m["opponentChampionId"]), {}).get(
                    "name", str(m["opponentChampionId"])
                ),
                "winRate": round(float(m["winRate"]), 2),
                "smoothedWinRate": round(_get_smoothed_matchup_wr(m, float(rs["winRate"])), 2),
                "games": m["games"],
            }
            for m in ms
        ]

    matchup_builds_map = rs.get("matchupBuilds") or {}
    vs_opponent_section: dict[str, Any] | None = None
    if vs_opponent and vs_opponent.strip():
        opp_id, opp_meta = resolve_champion_id(vs_opponent.strip(), champions)
        raw_build = matchup_builds_map.get(str(opp_id))
        match_stat = next(
            (m for m in matchups_raw if int(m["opponentChampionId"]) == opp_id),
            None,
        )
        ai_guide = rs.get("aiGuide") or {}
        ai_counter_tip = next(
            (
                t.get("tip")
                for t in (ai_guide.get("counterTips") or [])
                if int(t.get("opponentId", -1)) == opp_id
            ),
            None,
        )
        if raw_build:
            view = _decode_matchup_build(raw_build, vs_sort_norm)
            if match_stat is not None:
                smoothed_wr = _get_smoothed_matchup_wr(match_stat, float(rs["winRate"]))
            else:
                smoothed_wr = (
                    (view["wins"] + 10.0 * (float(rs["winRate"]) / 100.0))
                    / (view["games"] + 10.0)
                ) * 100.0
            vs_opponent_section = {
                "opponent": {
                    "championId": opp_id,
                    "name": opp_meta["name"],
                    "key": opp_meta["key"],
                },
                "games": view["games"],
                "wins": view["wins"],
                "winRate": view["winRate"],
                "smoothedWinRate": round(smoothed_wr, 2),
                "lowSample": view["games"] < 30,
                "sortBy": vs_sort_norm,
                "hasBuildBreakdown": True,
                "runes": fmt_runes(view["runes"][:4]),
                "spells": fmt_spells(view["spells"][:4]),
                "boots": fmt_items(view["boots"][:4]),
                "coreBuilds": fmt_cores(view["coreBuilds"][:5]),
                "items": fmt_items(view["items"][:10]),
                "aiCounterTip": ai_counter_tip,
            }
        else:
            vs_opponent_section = {
                "opponent": {
                    "championId": opp_id,
                    "name": opp_meta["name"],
                    "key": opp_meta["key"],
                },
                "games": int(match_stat["games"]) if match_stat else 0,
                "wins": int(match_stat["wins"]) if match_stat else 0,
                "winRate": round(float(match_stat["winRate"]), 2) if match_stat else None,
                "smoothedWinRate": (
                    round(_get_smoothed_matchup_wr(match_stat, float(rs["winRate"])), 2)
                    if match_stat
                    else None
                ),
                "lowSample": True,
                "sortBy": vs_sort_norm,
                "hasBuildBreakdown": False,
                "runes": [],
                "spells": [],
                "boots": [],
                "coreBuilds": [],
                "items": [],
                "aiCounterTip": ai_counter_tip,
            }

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
        "runes": fmt_runes(rs.get("runes", [])[:4]),
        "spells": fmt_spells(rs.get("spells", [])[:4]),
        "boots": fmt_items(rs.get("boots", [])[:4]),
        "coreBuilds": fmt_cores(rs.get("coreBuilds", [])[:5]),
        "items": fmt_items(rs.get("items", [])[:10]),
        "hardCounters": fmt_matchups(by_worst[:5]),
        "favorableMatchups": fmt_matchups(by_best[:5]),
        "availableMatchupBuildCount": len(matchup_builds_map),
        "availableVsCompBuckets": {
            k: {"games": v["games"], "winRate": v["winRate"]}
            for k, v in vs_comp_builds.items()
        },
    }
    if vs_opponent_section is not None:
        result["vsOpponentBuild"] = vs_opponent_section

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
    bans: list[str] | None = None,
    champion_pool: list[str] | None = None,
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
    resolved_bans: list[tuple[int, dict[str, Any]]] = [
        resolve_champion_id(name, champions) for name in (bans or []) if str(name).strip()
    ]
    resolved_pool: list[tuple[int, dict[str, Any]]] = [
        resolve_champion_id(name, champions) for name in (champion_pool or []) if str(name).strip()
    ]

    enemy_ids = [cid for cid, _ in resolved_enemies]
    ally_ids = [cid for cid, _ in resolved_allies]
    ban_ids = [cid for cid, _ in resolved_bans]
    pool_set = {cid for cid, _ in resolved_pool}
    excluded = set(enemy_ids) | set(ally_ids) | set(ban_ids)

    enemy_profiles = [_get_champion_profile(c) for _, c in resolved_enemies]
    ad_count = sum(1 for p in enemy_profiles if p["damageType"] == "AD")
    ap_count = sum(1 for p in enemy_profiles if p["damageType"] == "AP")
    tank_count = sum(1 for p in enemy_profiles if p["isTank"])
    assassin_count = sum(1 for p in enemy_profiles if p["isAssassin"])

    active_buckets: list[str] = []
    if ad_count >= 4 or (len(enemy_ids) >= 3 and ad_count >= 3 and ap_count == 0):
        active_buckets.append("heavy_ad")
    if ap_count >= 3 or (len(enemy_ids) >= 3 and ap_count >= 2 and ad_count == 0):
        active_buckets.append("heavy_ap")
    if tank_count >= 2:
        active_buckets.append("tanky")
    if assassin_count >= 2:
        active_buckets.append("assassin")

    ally_profiles = [_get_champion_profile(c) for _, c in resolved_allies]
    ally_ad = sum(1 for p in ally_profiles if p["damageType"] == "AD")
    ally_ap = sum(1 for p in ally_profiles if p["damageType"] == "AP")
    ally_tanks = sum(1 for p in ally_profiles if p["frontlineTier"] == "tank")
    ally_bruisers = sum(1 for p in ally_profiles if p["frontlineTier"] == "bruiser")

    need_ap = len(ally_ids) >= 2 and ally_ap == 0 and ally_ad >= min(3, len(ally_ids))
    need_ad = len(ally_ids) >= 2 and ally_ad == 0 and ally_ap >= min(3, len(ally_ids))
    need_frontline = len(ally_ids) >= 3 and ally_tanks == 0 and ally_bruisers == 0
    need_pure_tank = (
        len(ally_ids) >= 3
        and ally_tanks == 0
        and ally_bruisers == 1
        and norm_role in ("TOP", "JUNGLE", "UTILITY")
    )

    ally_flags: list[dict[str, str]] = []
    if need_ap:
        ally_flags.append(
            {
                "id": "need_ap",
                "label": "味方がAD偏重",
                "tip": "APダメージ枠を出すと相手の物理防御固めを牽制できます。",
            }
        )
    if need_ad:
        ally_flags.append(
            {
                "id": "need_ad",
                "label": "味方がAP偏重",
                "tip": "ADダメージ枠を出すと相手の魔法防御固めを牽制できます。",
            }
        )
    if need_frontline:
        ally_flags.append(
            {
                "id": "need_frontline",
                "label": "味方に前衛不在",
                "tip": "タンク・前衛ファイターを補うと集団戦の立ち回りが安定します。",
            }
        )
    elif need_pure_tank:
        ally_flags.append(
            {
                "id": "need_tank",
                "label": "味方に純タンク不在",
                "tip": "純タンクを補うとエンゲージと前線維持が安定します。",
            }
        )

    total_games_by_champ: dict[int, int] = {}
    role_games_by_champ: dict[int, int] = {}
    for entry in matrix.get("entries", []):
        cid = int(entry["championId"])
        g = int(entry["games"])
        total_games_by_champ[cid] = total_games_by_champ.get(cid, 0) + g
        if entry["role"] == norm_role:
            role_games_by_champ[cid] = role_games_by_champ.get(cid, 0) + g

    role_share_by_champ: dict[int, float] = {
        cid: (role_games_by_champ.get(cid, 0) / tot) if tot > 0 else 0.0
        for cid, tot in total_games_by_champ.items()
    }

    ranked_enemies = sorted(
        (
            {
                "championId": eid,
                "name": emeta["name"],
                "share": role_share_by_champ.get(eid, 0.0),
            }
            for eid, emeta in resolved_enemies
        ),
        key=lambda x: x["share"],
        reverse=True,
    )
    strong_lane = [x for x in ranked_enemies if x["share"] >= 0.25]
    if strong_lane:
        est_lane_opponents = strong_lane
    elif ranked_enemies and ranked_enemies[0]["share"] >= 0.1:
        est_lane_opponents = [ranked_enemies[0]]
    else:
        est_lane_opponents = []

    max_enemy_role_share = max((role_share_by_champ.get(eid, 0.0) for eid in enemy_ids), default=0.0)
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
            enemy_share = role_share_by_champ.get(eid, 0.0)
            has_lane = eid in lane_map
            has_team = eid in enemy_map

            if has_lane:
                g, w = lane_map[eid]
                lift = (w + 4.0 * base_wr) / (g + 4.0) - base_wr
                lane_factor = (
                    min(1.0, max(0.2, enemy_share / max_enemy_role_share))
                    if (enemy_share >= 0.08 and max_enemy_role_share > 0.0)
                    else 0.25
                )
                weighted_lift += lift * (1.8 * lane_factor)
                if enemy_share >= 0.2 or not has_team:
                    evidence.append(f"対面 {ename} {w}勝{g - w}敗")
            if has_team:
                g, w = enemy_map[eid]
                lift = (w + 4.0 * base_wr) / (g + 4.0) - base_wr
                weighted_lift += lift * 1.0
                if (not has_lane or enemy_share < 0.2) and g >= 2:
                    evidence.append(f"vs {ename} {w}勝{g - w}敗")

        for aid, ameta in resolved_allies:
            aname = ameta["name"]
            if aid in ally_map:
                g, w = ally_map[aid]
                lift = (w + 4.0 * base_wr) / (g + 4.0) - base_wr
                weighted_lift += lift * ally_weight
                evidence.append(f"味方 {aname} {w}勝{g - w}敗")

        comp_bonus = 0.0
        comp_tags: list[str] = []
        champ_meta = champions.get(str(entry["championId"]), {})
        if champ_meta:
            cand_prof = _get_champion_profile(champ_meta)
            if need_ap:
                if cand_prof["damageType"] == "AP":
                    comp_bonus += 0.015
                    comp_tags.append("AP補完")
                elif cand_prof["damageType"] == "MIXED":
                    comp_bonus += 0.006
                    comp_tags.append("混合火力")
            if need_ad:
                if cand_prof["damageType"] == "AD":
                    comp_bonus += 0.015
                    comp_tags.append("AD補完")
                elif cand_prof["damageType"] == "MIXED":
                    comp_bonus += 0.006
                    comp_tags.append("混合火力")
            if need_frontline:
                if cand_prof["frontlineTier"] == "tank":
                    comp_bonus += 0.015
                    comp_tags.append("前衛タンク補完")
                elif cand_prof["frontlineTier"] == "bruiser":
                    comp_bonus += 0.008
                    comp_tags.append("前衛補完")
            elif need_pure_tank and cand_prof["frontlineTier"] == "tank":
                comp_bonus += 0.009
                comp_tags.append("タンク補完")

        est_wr = min(0.9, max(0.1, base_wr + weighted_lift + comp_bonus)) * 100.0
        comp_delta = est_wr - (base_wr * 100.0)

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
                "compTags": comp_tags,
                "evidence": evidence[:4],
            }
        )

    scored.sort(key=lambda x: (x["estimatedWinRate"], x["games"]), reverse=True)
    if pool_set:
        scored = [x for x in scored if x["championId"] in pool_set]

    return {
        "patch": matrix["patch"],
        "region": matrix.get("region", active_region),
        "totalMatches": matrix["totalMatches"],
        "role": norm_role,
        "enemies": [{"championId": cid, "name": c["name"]} for cid, c in resolved_enemies],
        "allies": [{"championId": cid, "name": c["name"]} for cid, c in resolved_allies],
        "bans": [{"championId": cid, "name": c["name"]} for cid, c in resolved_bans],
        "championPool": [{"championId": cid, "name": c["name"]} for cid, c in resolved_pool],
        "estimatedLaneOpponents": [
            {
                "championId": x["championId"],
                "name": x["name"],
                "roleSharePct": round(x["share"] * 100.0, 2),
            }
            for x in est_lane_opponents
        ],
        "enemyCompDiagnosis": [
            {"bucket": b, **COMP_ADVICE[b]} for b in active_buckets
        ],
        "allyCompDiagnosis": ally_flags,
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
        "Provides live tier lists, champion runes/spells/items, head-to-head vs_opponent matchup builds, "
        "anti-composition builds, bot-lane duo synergies, and draft counter-pick recommendations "
        "with bans and champion pool filtering."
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
    exclude_low_sample: bool = False,
    limit: int = 20,
    patch: str | None = None,
    region: str = "ALL",
) -> dict[str, Any]:
    """Get the Emerald+ champion tier list filtered by role (ALL/TOP/JG/MID/BOT/SUP) and optional region (ALL/JP1/KR/EUW1/NA1). Set exclude_low_sample=True to omit '?' low-sample entries."""
    return query_tier_list(
        get_provider(),
        role=role,
        sort_by=sort_by,
        min_games=min_games,
        exclude_low_sample=exclude_low_sample,
        limit=limit,
        patch=patch,
        region=region,
    )


@mcp.tool()
def get_champion_build(
    champion: str,
    role: str | None = None,
    vs_opponent: str | None = None,
    vs_sort: str = "winrate",
    vs_comp: str | None = None,
    patch: str | None = None,
    region: str = "ALL",
) -> dict[str, Any]:
    """Get runes, summoner spells, boots, 2-core builds, items, smoothed matchups, head-to-head vs_opponent matchup builds, and optional vs_comp (heavy_ad/heavy_ap/tanky/assassin) builds for a champion."""
    return query_champion_build(
        get_provider(),
        champion=champion,
        role=role,
        vs_opponent=vs_opponent,
        vs_sort=vs_sort,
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
    bans: list[str] | None = None,
    champion_pool: list[str] | None = None,
    limit: int = 10,
    patch: str | None = None,
    region: str = "ALL",
) -> dict[str, Any]:
    """Diagnose enemy and ally compositions, estimate likely lane opponents, and recommend counter-picks for the requested role (supporting bans and champion_pool filtering)."""
    return query_recommend_draft_pick(
        get_provider(),
        role=role,
        enemies=enemies,
        allies=allies,
        bans=bans,
        champion_pool=champion_pool,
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
