from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any

import httpx

DDRAGON_BASE = "https://ddragon.leagueoflegends.com"
VERSIONS_URL = f"{DDRAGON_BASE}/api/versions.json"


@dataclass(slots=True)
class DDragonAssets:
    version: str
    champions: dict[int, dict[str, Any]]
    items: dict[int, dict[str, Any]]
    item_aliases: dict[int, int]
    runes: dict[int, dict[str, str]]
    rune_trees: dict[int, dict[str, str]]
    spells: dict[int, dict[str, str]]

    def to_cache_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "champions": {str(k): v for k, v in self.champions.items()},
            "items": {str(k): v for k, v in self.items.items()},
            "itemAliases": {str(k): v for k, v in self.item_aliases.items()},
            "runes": {str(k): v for k, v in self.runes.items()},
            "runeTrees": {str(k): v for k, v in self.rune_trees.items()},
            "spells": {str(k): v for k, v in self.spells.items()},
        }

    @classmethod
    def from_cache_dict(cls, data: dict[str, Any]) -> DDragonAssets:
        return cls(
            version=str(data["version"]),
            champions={int(k): v for k, v in data.get("champions", {}).items()},
            items={int(k): v for k, v in data.get("items", {}).items()},
            item_aliases={int(k): int(v) for k, v in data.get("itemAliases", {}).items()},
            runes={int(k): v for k, v in data.get("runes", {}).items()},
            rune_trees={int(k): v for k, v in data.get("runeTrees", {}).items()},
            spells={int(k): v for k, v in data.get("spells", {}).items()},
        )


def classify_items(raw_items: dict[str, dict[str, Any]]) -> tuple[dict[int, dict[str, Any]], dict[int, int]]:
    """Classify Data Dragon items into boots, completed items, and ally-upgrade aliases."""
    parsed_items: dict[int, dict[str, Any]] = {}
    aliases: dict[int, int] = {}

    for id_str, entry in raw_items.items():
        if not id_str.isdigit():
            continue
        item_id = int(id_str)
        maps = entry.get("maps", {})
        if maps and maps.get("11") is False:
            continue

        tags = set(entry.get("tags", []))
        if "Consumable" in tags or "Trinket" in tags:
            continue

        if entry.get("requiredAlly") and entry.get("from"):
            base_str = str(entry["from"][0])
            if base_str.isdigit():
                aliases[item_id] = int(base_str)
            continue

        # Exclude non-purchasable / Arena-only items (e.g. inStore=False),
        # while keeping evolved Tear items (Seraph's, Muramana, Fimbulwinter).
        if entry.get("inStore") is False and item_id not in {3040, 3042, 3121}:
            continue

        parsed_items[item_id] = entry

    classified: dict[int, dict[str, Any]] = {}
    for item_id, entry in parsed_items.items():
        tags = set(entry.get("tags", []))
        gold = entry.get("gold", {})
        total_gold = int(gold.get("total", 0))
        depth = int(entry.get("depth", 1))
        from_ids = entry.get("from") or []

        has_purchasable_upgrade = False
        for next_id_str in entry.get("into") or []:
            if not str(next_id_str).isdigit():
                continue
            next_entry = parsed_items.get(int(next_id_str))
            if next_entry is None:
                continue
            next_gold = next_entry.get("gold", {})
            if next_gold.get("purchasable", True) and not next_entry.get("requiredAlly"):
                has_purchasable_upgrade = True
                break

        is_boots = "Boots" in tags and item_id != 1001 and bool(from_ids)
        is_completed = (
            not is_boots
            and not has_purchasable_upgrade
            and (depth >= 3 or total_gold >= 2100)
        )

        classified[item_id] = {
            "name": str(entry.get("name", f"Item {item_id}")),
            "isBoots": is_boots,
            "isCompleted": is_completed,
            "tags": sorted(tags),
        }

    return classified, aliases


def parse_ddragon_payloads(
    *,
    version: str,
    champion_json: dict[str, Any],
    item_json: dict[str, Any],
    runes_json: list[dict[str, Any]],
    summoner_json: dict[str, Any],
) -> DDragonAssets:
    """Build normalized DDragonAssets from raw Data Dragon JSON payloads."""
    champions: dict[int, dict[str, Any]] = {}
    for champ in champion_json.get("data", {}).values():
        champ_id = int(champ["key"])
        info = champ.get("info") or {}
        champions[champ_id] = {
            "key": str(champ["id"]),
            "name": str(champ["name"]),
            "title": str(champ.get("title", "")),
            "image": str(champ.get("image", {}).get("full", f"{champ['id']}.png")),
            "tags": [str(t) for t in (champ.get("tags") or [])],
            "info": {
                "attack": int(info.get("attack", 5)),
                "defense": int(info.get("defense", 5)),
                "magic": int(info.get("magic", 5)),
            },
        }

    items, item_aliases = classify_items(item_json.get("data", {}))

    runes: dict[int, dict[str, str]] = {}
    rune_trees: dict[int, dict[str, str]] = {}
    for tree in runes_json:
        tree_id = int(tree["id"])
        rune_trees[tree_id] = {
            "name": str(tree["name"]),
            "icon": str(tree["icon"]),
        }
        for slot in tree.get("slots", []):
            for rune in slot.get("runes", []):
                runes[int(rune["id"])] = {
                    "name": str(rune["name"]),
                    "icon": str(rune["icon"]),
                    "treeId": str(tree_id),
                }

    spells: dict[int, dict[str, str]] = {}
    for spell in summoner_json.get("data", {}).values():
        key_str = str(spell.get("key", ""))
        if not key_str.isdigit():
            continue
        modes = spell.get("modes", [])
        if modes and "CLASSIC" not in modes:
            continue
        spells[int(key_str)] = {
            "name": str(spell["name"]),
            "key": str(spell["id"]),
            "image": str(spell.get("image", {}).get("full", f"{spell['id']}.png")),
        }

    return DDragonAssets(
        version=version,
        champions=champions,
        items=items,
        item_aliases=item_aliases,
        runes=runes,
        rune_trees=rune_trees,
        spells=spells,
    )


def fetch_ddragon_assets(
    cache_path: Path,
    *,
    locale: str = "ja_JP",
    version: str | None = None,
    timeout: float = 20.0,
) -> DDragonAssets:
    """Download Data Dragon metadata and save it to cache_path."""
    with httpx.Client(timeout=timeout) as client:
        if version is None:
            resp = client.get(VERSIONS_URL)
            resp.raise_for_status()
            versions = resp.json()
            version = str(versions[0])

        base = f"{DDRAGON_BASE}/cdn/{version}/data/{locale}"
        champ_resp = client.get(f"{base}/champion.json")
        champ_resp.raise_for_status()
        item_resp = client.get(f"{base}/item.json")
        item_resp.raise_for_status()
        runes_resp = client.get(f"{base}/runesReforged.json")
        runes_resp.raise_for_status()
        spell_resp = client.get(f"{base}/summoner.json")
        spell_resp.raise_for_status()

    assets = parse_ddragon_payloads(
        version=version,
        champion_json=champ_resp.json(),
        item_json=item_resp.json(),
        runes_json=runes_resp.json(),
        summoner_json=spell_resp.json(),
    )

    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(
        json.dumps(assets.to_cache_dict(), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return assets


def load_ddragon_cache(cache_path: Path) -> DDragonAssets:
    """Load cached Data Dragon metadata from disk."""
    if not cache_path.is_file():
        raise FileNotFoundError(
            f"Data Dragon cache not found at {cache_path}. Run 'lol-stats ddragon' first."
        )
    data = json.loads(cache_path.read_text(encoding="utf-8"))
    return DDragonAssets.from_cache_dict(data)


def build_minimal_test_assets() -> DDragonAssets:
    """Offline minimal DDragonAssets fixture for unit tests without network."""
    return DDragonAssets(
        version="16.12.1",
        champions={
            157: {"key": "Yasuo", "name": "ヤスオ", "title": "許されざる者", "image": "Yasuo.png", "tags": ["Fighter", "Assassin"], "info": {"attack": 8, "defense": 4, "magic": 4}},
            238: {"key": "Zed", "name": "ゼド", "title": "影の主", "image": "Zed.png", "tags": ["Assassin"], "info": {"attack": 9, "defense": 2, "magic": 1}},
            86: {"key": "Garen", "name": "ガレン", "title": "デマーシアの力", "image": "Garen.png", "tags": ["Fighter", "Tank"], "info": {"attack": 7, "defense": 7, "magic": 1}},
            122: {"key": "Darius", "name": "ダリウス", "title": "ノクサスの戦斧", "image": "Darius.png", "tags": ["Fighter", "Tank"], "info": {"attack": 9, "defense": 5, "magic": 1}},
            64: {"key": "LeeSin", "name": "リー・シン", "title": "盲目の僧侶", "image": "LeeSin.png", "tags": ["Fighter", "Assassin"], "info": {"attack": 8, "defense": 5, "magic": 3}},
            222: {"key": "Jinx", "name": "ジンクス", "title": "暴走パンク", "image": "Jinx.png", "tags": ["Marksman"], "info": {"attack": 9, "defense": 2, "magic": 4}},
            412: {"key": "Thresh", "name": "スラッシュ", "title": "鎖の番人", "image": "Thresh.png", "tags": ["Support", "Tank"], "info": {"attack": 5, "defense": 6, "magic": 6}},
            51: {"key": "Caitlyn", "name": "ケイトリン", "title": "ピルトーヴァーの保安官", "image": "Caitlyn.png", "tags": ["Marksman"], "info": {"attack": 8, "defense": 2, "magic": 2}},
            103: {"key": "Ahri", "name": "アーリ", "title": "九尾の狐", "image": "Ahri.png", "tags": ["Mage", "Assassin"], "info": {"attack": 3, "defense": 4, "magic": 8}},
            43: {"key": "Karma", "name": "カルマ", "title": "悟りし者", "image": "Karma.png", "tags": ["Mage", "Support"], "info": {"attack": 1, "defense": 7, "magic": 8}},
        },
        items={
            3006: {"name": "バーサーカー ブーツ", "isBoots": True, "isCompleted": False, "tags": ["Boots"]},
            3047: {"name": "プレート スチールキャップ", "isBoots": True, "isCompleted": False, "tags": ["Boots"]},
            3020: {"name": "ソーサラー シューズ", "isBoots": True, "isCompleted": False, "tags": ["Boots"]},
            3031: {"name": "インフィニティ エッジ", "isBoots": False, "isCompleted": True, "tags": ["Damage"]},
            3153: {"name": "ルインドキング ブレード", "isBoots": False, "isCompleted": True, "tags": ["Damage"]},
            6673: {"name": "イモータル シールドボウ", "isBoots": False, "isCompleted": True, "tags": ["Damage"]},
            3078: {"name": "トリニティ フォース", "isBoots": False, "isCompleted": True, "tags": ["Damage"]},
            1038: {"name": "B.F. ソード", "isBoots": False, "isCompleted": False, "tags": ["Damage"]},
        },
        item_aliases={7031: 3031},
        runes={
            8008: {"name": "リーサル テンポ", "icon": "perk-images/Styles/Precision/LethalTempo/LethalTempoTemp.png", "treeId": "8000"},
            8010: {"name": "征服者", "icon": "perk-images/Styles/Precision/Conqueror/Conqueror.png", "treeId": "8000"},
            8112: {"name": "電撃", "icon": "perk-images/Styles/Domination/Electrocute/Electrocute.png", "treeId": "8100"},
        },
        rune_trees={
            8000: {"name": "栄華", "icon": "perk-images/Styles/7201_Precision.png"},
            8100: {"name": "覇道", "icon": "perk-images/Styles/7200_Domination.png"},
            8400: {"name": "不滅", "icon": "perk-images/Styles/7204_Resolve.png"},
        },
        spells={
            4: {"name": "フラッシュ", "key": "SummonerFlash", "image": "SummonerFlash.png"},
            14: {"name": "イグナイト", "key": "SummonerDot", "image": "SummonerDot.png"},
            12: {"name": "テレポート", "key": "SummonerTeleport", "image": "SummonerTeleport.png"},
            11: {"name": "スマイト", "key": "SummonerSmite", "image": "SummonerSmite.png"},
            7: {"name": "ヒール", "key": "SummonerHeal", "image": "SummonerHeal.png"},
        },
    )
