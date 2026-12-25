from __future__ import annotations

from dataclasses import dataclass
from typing import Any


def lol_stat_at_level(base: float, growth: float, level: int) -> float:
    """Official LoL non-linear per-level stat growth formula."""
    lvl = max(1, min(18, int(level)))
    return base + growth * (lvl - 1) * (0.7025 + 0.0175 * (lvl - 1))


@dataclass(frozen=True, slots=True)
class ChampionBaseStats:
    champion_id: int
    key: str
    hp: float
    hp_per_level: float
    hp_regen_5: float
    hp_regen_per_level: float
    ad: float
    ad_per_level: float
    attack_speed: float
    attack_speed_per_level: float  # percentage per level, e.g. 3.65
    armor: float
    armor_per_level: float
    mr: float
    mr_per_level: float
    move_speed: float
    attack_range: float
    resource_type: str = "None"  # "None" | "Energy" | "Mana"
    max_resource: float = 0.0
    resource_regen_per_sec: float = 0.0


@dataclass(frozen=True, slots=True)
class ItemSpec:
    item_id: int
    name: str
    cost: int
    ad: float = 0.0
    ap: float = 0.0
    hp: float = 0.0
    armor: float = 0.0
    mr: float = 0.0
    magic_pen_flat: float = 0.0
    attack_speed_pct: float = 0.0
    ability_haste: float = 0.0
    move_speed: float = 0.0
    lifesteal: float = 0.0
    aa_reduction_pct: float = 0.0
    tenacity_pct: float = 0.0
    thorns_damage: float = 0.0
    grievous_wounds: bool = False
    is_starter: bool = False
    replaces: tuple[int, ...] = ()


@dataclass(frozen=True, slots=True)
class ChampionKit:
    key: str
    # Q
    q_cd: tuple[float, ...]
    q_cost: float
    # W
    w_cd: tuple[float, ...]
    w_cost: float
    # E
    e_cd: tuple[float, ...]
    e_cost: float
    # R
    r_cd: tuple[float, ...]
    r_cost: float
    default_skill_order: tuple[str, ...]


_VALID_KEYSTONES = frozenset({"conqueror", "phase_rush", "grasp", "electrocute", "none"})
_VALID_SECONDARY_DEFENSE = frozenset({"second_wind", "bone_plating", "none"})
_VALID_SHARD_OFFENSE = frozenset({"adaptive", "attack_speed", "ability_haste"})
_VALID_SHARD_FLEX = frozenset({"adaptive", "move_speed", "scaling_hp"})
_VALID_SHARD_DEFENSE = frozenset({"flat_hp", "scaling_hp", "tenacity"})


@dataclass(frozen=True, slots=True)
class RuneConfig:
    """Champion keystone, secondary defense rune, and 3-row stat shards."""

    keystone: str = "conqueror"
    secondary_defense: str = "second_wind"
    shard_offense: str = "adaptive"
    shard_flex: str = "adaptive"
    shard_defense: str = "flat_hp"

    def __post_init__(self) -> None:
        checks = (
            ("keystone", self.keystone, _VALID_KEYSTONES),
            ("secondary_defense", self.secondary_defense, _VALID_SECONDARY_DEFENSE),
            ("shard_offense", self.shard_offense, _VALID_SHARD_OFFENSE),
            ("shard_flex", self.shard_flex, _VALID_SHARD_FLEX),
            ("shard_defense", self.shard_defense, _VALID_SHARD_DEFENSE),
        )
        for field_name, val, allowed in checks:
            if val not in allowed:
                raise ValueError(f"Invalid {field_name} {val!r}; expected one of {sorted(allowed)}")

    def summary(self) -> str:
        return (
            f"{self.keystone} + {self.secondary_defense} "
            f"[{self.shard_offense} / {self.shard_flex} / {self.shard_defense}]"
        )


DEFAULT_RUNES: dict[str, RuneConfig] = {
    "Garen": RuneConfig("phase_rush", "second_wind", "attack_speed", "move_speed", "flat_hp"),
    "Ambessa": RuneConfig("conqueror", "bone_plating", "adaptive", "adaptive", "flat_hp"),
    "KSante": RuneConfig("grasp", "second_wind", "attack_speed", "scaling_hp", "scaling_hp"),
    "Aatrox": RuneConfig("conqueror", "bone_plating", "adaptive", "adaptive", "flat_hp"),
    "Teemo": RuneConfig("grasp", "second_wind", "attack_speed", "adaptive", "flat_hp"),
    "Camille": RuneConfig("grasp", "bone_plating", "attack_speed", "adaptive", "flat_hp"),
    "Darius": RuneConfig("conqueror", "bone_plating", "attack_speed", "adaptive", "flat_hp"),
    "Fiora": RuneConfig("conqueror", "bone_plating", "attack_speed", "adaptive", "flat_hp"),
    "Sett": RuneConfig("conqueror", "bone_plating", "attack_speed", "adaptive", "flat_hp"),
    "Mordekaiser": RuneConfig("conqueror", "bone_plating", "attack_speed", "adaptive", "flat_hp"),
}

RUNE_PRESETS: dict[str, RuneConfig] = {
    "garen_phase_rush": DEFAULT_RUNES["Garen"],
    "garen_conqueror": RuneConfig("conqueror", "bone_plating", "attack_speed", "adaptive", "flat_hp"),
    "garen_grasp": RuneConfig("grasp", "second_wind", "attack_speed", "scaling_hp", "scaling_hp"),
    "ambessa_conqueror": DEFAULT_RUNES["Ambessa"],
    "ambessa_grasp": RuneConfig("grasp", "second_wind", "adaptive", "scaling_hp", "flat_hp"),
    "ambessa_electrocute": RuneConfig("electrocute", "bone_plating", "adaptive", "adaptive", "flat_hp"),
    "ksante_grasp": DEFAULT_RUNES["KSante"],
    "ksante_conqueror": RuneConfig("conqueror", "bone_plating", "attack_speed", "adaptive", "flat_hp"),
    "aatrox_conqueror": DEFAULT_RUNES["Aatrox"],
    "aatrox_grasp": RuneConfig("grasp", "second_wind", "adaptive", "scaling_hp", "flat_hp"),
    "teemo_grasp": DEFAULT_RUNES["Teemo"],
    "teemo_electrocute": RuneConfig("electrocute", "bone_plating", "attack_speed", "adaptive", "flat_hp"),
    "camille_grasp": DEFAULT_RUNES["Camille"],
    "camille_conqueror": RuneConfig("conqueror", "bone_plating", "attack_speed", "adaptive", "flat_hp"),
    "darius_conqueror": DEFAULT_RUNES["Darius"],
    "darius_phase_rush": RuneConfig("phase_rush", "second_wind", "attack_speed", "move_speed", "flat_hp"),
    "fiora_conqueror": DEFAULT_RUNES["Fiora"],
    "fiora_grasp": RuneConfig("grasp", "second_wind", "attack_speed", "adaptive", "flat_hp"),
    "sett_conqueror": DEFAULT_RUNES["Sett"],
    "sett_grasp": RuneConfig("grasp", "second_wind", "attack_speed", "adaptive", "flat_hp"),
    "mordekaiser_conqueror": DEFAULT_RUNES["Mordekaiser"],
    "mordekaiser_grasp": RuneConfig("grasp", "second_wind", "attack_speed", "adaptive", "flat_hp"),
    "none": RuneConfig("none", "none", "adaptive", "adaptive", "flat_hp"),
}

MAX_CHAMPION_SLOTS = 16
CHAMPION_SLOT_ID: dict[str, int] = {
    "Garen": 0,
    "Ambessa": 1,
    "KSante": 2,
    "Aatrox": 3,
    "Teemo": 4,
    "Camille": 5,
    "Darius": 6,
    "Fiora": 7,
    "Sett": 8,
    "Mordekaiser": 9,
}


DEFAULT_CHAMPION_STATS: dict[str, ChampionBaseStats] = {
    "Garen": ChampionBaseStats(
        champion_id=86,
        key="Garen",
        hp=690.0,
        hp_per_level=98.0,
        hp_regen_5=8.0,
        hp_regen_per_level=0.5,
        ad=69.0,
        ad_per_level=4.5,
        attack_speed=0.625,
        attack_speed_per_level=3.65,
        armor=38.0,
        armor_per_level=4.2,
        mr=32.0,
        mr_per_level=1.55,
        move_speed=340.0,
        attack_range=175.0,
        resource_type="None",
        max_resource=0.0,
        resource_regen_per_sec=0.0,
    ),
    "Ambessa": ChampionBaseStats(
        champion_id=799,
        key="Ambessa",
        hp=630.0,
        hp_per_level=110.0,
        hp_regen_5=7.5,
        hp_regen_per_level=0.75,
        ad=63.0,
        ad_per_level=3.0,
        attack_speed=0.625,
        attack_speed_per_level=2.5,
        armor=35.0,
        armor_per_level=4.9,
        mr=32.0,
        mr_per_level=2.05,
        move_speed=335.0,
        attack_range=125.0,
        resource_type="Energy",
        max_resource=200.0,
        resource_regen_per_sec=10.0,
    ),
    "KSante": ChampionBaseStats(
        champion_id=897,
        key="KSante",
        hp=625.0,
        hp_per_level=120.0,
        hp_regen_5=9.5,
        hp_regen_per_level=1.0,
        ad=64.0,
        ad_per_level=3.5,
        attack_speed=0.688,
        attack_speed_per_level=2.5,
        armor=36.0,
        armor_per_level=5.2,
        mr=30.0,
        mr_per_level=2.1,
        move_speed=330.0,
        attack_range=150.0,
        resource_type="Mana",
        max_resource=320.0,
        resource_regen_per_sec=1.6,
    ),
    "Aatrox": ChampionBaseStats(
        champion_id=266,
        key="Aatrox",
        hp=650.0,
        hp_per_level=114.0,
        hp_regen_5=3.0,
        hp_regen_per_level=0.5,
        ad=60.0,
        ad_per_level=5.0,
        attack_speed=0.651,
        attack_speed_per_level=2.5,
        armor=38.0,
        armor_per_level=4.8,
        mr=32.0,
        mr_per_level=2.05,
        move_speed=345.0,
        attack_range=175.0,
        resource_type="None",
        max_resource=0.0,
        resource_regen_per_sec=0.0,
    ),
    "Teemo": ChampionBaseStats(
        champion_id=17,
        key="Teemo",
        hp=615.0,
        hp_per_level=104.0,
        hp_regen_5=5.5,
        hp_regen_per_level=0.65,
        ad=54.0,
        ad_per_level=3.0,
        attack_speed=0.690,
        attack_speed_per_level=3.38,
        armor=24.0,
        armor_per_level=4.95,
        mr=30.0,
        mr_per_level=1.3,
        move_speed=330.0,
        attack_range=500.0,
        resource_type="Mana",
        max_resource=334.0,
        resource_regen_per_sec=1.92,
    ),
    "Camille": ChampionBaseStats(
        champion_id=164,
        key="Camille",
        hp=650.0,
        hp_per_level=99.0,
        hp_regen_5=8.5,
        hp_regen_per_level=0.8,
        ad=68.0,
        ad_per_level=3.8,
        attack_speed=0.644,
        attack_speed_per_level=2.5,
        armor=35.0,
        armor_per_level=4.5,
        mr=32.0,
        mr_per_level=2.05,
        move_speed=340.0,
        attack_range=125.0,
        resource_type="Mana",
        max_resource=375.0,
        resource_regen_per_sec=1.64,
    ),
    "Darius": ChampionBaseStats(
        champion_id=122,
        key="Darius",
        hp=652.0,
        hp_per_level=114.0,
        hp_regen_5=10.0,
        hp_regen_per_level=0.95,
        ad=64.0,
        ad_per_level=5.0,
        attack_speed=0.625,
        attack_speed_per_level=1.0,
        armor=39.0,
        armor_per_level=5.2,
        mr=32.0,
        mr_per_level=2.05,
        move_speed=340.0,
        attack_range=175.0,
        resource_type="Mana",
        max_resource=263.0,
        resource_regen_per_sec=1.32,
    ),
    "Fiora": ChampionBaseStats(
        champion_id=114,
        key="Fiora",
        hp=620.0,
        hp_per_level=99.0,
        hp_regen_5=8.5,
        hp_regen_per_level=0.55,
        ad=66.0,
        ad_per_level=3.3,
        attack_speed=0.690,
        attack_speed_per_level=3.2,
        armor=33.0,
        armor_per_level=4.7,
        mr=32.0,
        mr_per_level=2.05,
        move_speed=345.0,
        attack_range=150.0,
        resource_type="Mana",
        max_resource=300.0,
        resource_regen_per_sec=1.60,
    ),
    "Sett": ChampionBaseStats(
        champion_id=875,
        key="Sett",
        hp=670.0,
        hp_per_level=114.0,
        hp_regen_5=7.0,
        hp_regen_per_level=0.5,
        ad=60.0,
        ad_per_level=4.0,
        attack_speed=0.625,
        attack_speed_per_level=1.75,
        armor=33.0,
        armor_per_level=5.2,
        mr=28.0,
        mr_per_level=2.05,
        move_speed=340.0,
        attack_range=125.0,
        resource_type="None",
        max_resource=0.0,
        resource_regen_per_sec=0.0,
    ),
    "Mordekaiser": ChampionBaseStats(
        champion_id=82,
        key="Mordekaiser",
        hp=645.0,
        hp_per_level=104.0,
        hp_regen_5=5.0,
        hp_regen_per_level=0.75,
        ad=61.0,
        ad_per_level=4.0,
        attack_speed=0.625,
        attack_speed_per_level=1.0,
        armor=37.0,
        armor_per_level=4.2,
        mr=32.0,
        mr_per_level=2.05,
        move_speed=335.0,
        attack_range=175.0,
        resource_type="None",
        max_resource=0.0,
        resource_regen_per_sec=0.0,
    ),
}

CHAMPION_KITS: dict[str, ChampionKit] = {
    "Garen": ChampionKit(
        key="Garen",
        q_cd=(8.0, 8.0, 8.0, 8.0, 8.0),
        q_cost=0.0,
        w_cd=(23.0, 21.0, 19.0, 17.0, 15.0),
        w_cost=0.0,
        e_cd=(9.0, 9.0, 9.0, 9.0, 9.0),
        e_cost=0.0,
        r_cd=(120.0, 100.0, 80.0),
        r_cost=0.0,
        default_skill_order=("Q", "E", "W", "E", "E", "R", "E", "Q", "E", "Q", "R"),
    ),
    "Ambessa": ChampionKit(
        key="Ambessa",
        q_cd=(14.0, 13.0, 12.0, 11.0, 10.0),
        q_cost=70.0,
        w_cd=(18.0, 17.0, 16.0, 15.0, 14.0),
        w_cost=70.0,
        e_cd=(13.0, 12.0, 11.0, 10.0, 9.0),
        e_cost=70.0,
        r_cd=(130.0, 115.0, 100.0),
        r_cost=0.0,
        default_skill_order=("Q", "W", "E", "Q", "Q", "R", "Q", "E", "Q", "E", "R"),
    ),
    "KSante": ChampionKit(
        key="KSante",
        q_cd=(4.0, 3.75, 3.5, 3.25, 3.0),
        q_cost=28.0,
        w_cd=(14.0, 13.0, 12.0, 11.0, 10.0),
        w_cost=45.0,
        e_cd=(10.0, 9.5, 9.0, 8.5, 8.0),
        e_cost=45.0,
        r_cd=(120.0, 100.0, 80.0),
        r_cost=100.0,
        default_skill_order=("Q", "E", "W", "Q", "Q", "R", "Q", "E", "Q", "E", "R"),
    ),
    "Aatrox": ChampionKit(
        key="Aatrox",
        q_cd=(14.0, 12.0, 10.0, 8.0, 6.0),
        q_cost=0.0,
        w_cd=(20.0, 18.5, 17.0, 15.5, 14.0),
        w_cost=0.0,
        e_cd=(9.0, 8.0, 7.0, 6.0, 5.0),
        e_cost=0.0,
        r_cd=(120.0, 100.0, 80.0),
        r_cost=0.0,
        default_skill_order=("Q", "E", "W", "Q", "Q", "R", "Q", "E", "Q", "E", "R"),
    ),
    "Teemo": ChampionKit(
        key="Teemo",
        q_cd=(7.0, 7.0, 7.0, 7.0, 7.0),
        q_cost=70.0,
        w_cd=(14.0, 14.0, 14.0, 14.0, 14.0),
        w_cost=40.0,
        e_cd=(2.0, 2.0, 2.0, 2.0, 2.0),
        e_cost=0.0,
        r_cd=(30.0, 25.0, 20.0),
        r_cost=75.0,
        default_skill_order=("E", "Q", "W", "E", "E", "R", "E", "Q", "E", "Q", "R"),
    ),
    "Camille": ChampionKit(
        key="Camille",
        q_cd=(9.0, 8.0, 7.0, 6.0, 5.0),
        q_cost=25.0,
        w_cd=(12.0, 11.5, 11.0, 10.5, 10.0),
        w_cost=50.0,
        e_cd=(16.0, 15.0, 14.0, 13.0, 12.0),
        e_cost=70.0,
        r_cd=(140.0, 115.0, 90.0),
        r_cost=100.0,
        default_skill_order=("Q", "W", "E", "Q", "Q", "R", "Q", "E", "Q", "E", "R"),
    ),
    "Darius": ChampionKit(
        key="Darius",
        q_cd=(9.0, 8.0, 7.0, 6.0, 5.0),
        q_cost=30.0,
        w_cd=(5.0, 5.0, 5.0, 5.0, 5.0),
        w_cost=40.0,
        e_cd=(24.0, 21.5, 19.0, 16.5, 14.0),
        e_cost=70.0,
        r_cd=(120.0, 100.0, 80.0),
        r_cost=100.0,
        default_skill_order=("W", "Q", "E", "Q", "Q", "R", "Q", "E", "Q", "E", "R"),
    ),
    "Fiora": ChampionKit(
        key="Fiora",
        q_cd=(13.0, 11.25, 9.5, 7.75, 6.0),
        q_cost=20.0,
        w_cd=(24.0, 22.0, 20.0, 18.0, 16.0),
        w_cost=50.0,
        e_cd=(11.0, 10.0, 9.0, 8.0, 7.0),
        e_cost=40.0,
        r_cd=(110.0, 90.0, 70.0),
        r_cost=100.0,
        default_skill_order=("Q", "W", "E", "Q", "Q", "R", "Q", "E", "Q", "E", "R"),
    ),
    "Sett": ChampionKit(
        key="Sett",
        q_cd=(9.0, 8.0, 7.0, 6.0, 5.0),
        q_cost=0.0,
        w_cd=(18.0, 16.5, 15.0, 13.5, 12.0),
        w_cost=0.0,
        e_cd=(16.0, 14.5, 13.0, 11.5, 10.0),
        e_cost=0.0,
        r_cd=(120.0, 100.0, 80.0),
        r_cost=0.0,
        default_skill_order=("E", "W", "Q", "W", "W", "R", "W", "Q", "W", "Q", "R"),
    ),
    "Mordekaiser": ChampionKit(
        key="Mordekaiser",
        q_cd=(8.0, 7.0, 6.0, 5.0, 4.0),
        q_cost=0.0,
        w_cd=(12.0, 11.0, 10.0, 9.0, 8.0),
        w_cost=0.0,
        e_cd=(18.0, 16.0, 14.0, 12.0, 10.0),
        e_cost=0.0,
        r_cd=(140.0, 120.0, 100.0),
        r_cost=0.0,
        default_skill_order=("Q", "E", "W", "Q", "Q", "R", "Q", "E", "Q", "E", "R"),
    ),
}

ITEMS: dict[int, ItemSpec] = {
    1054: ItemSpec(1054, "Doran's Shield", cost=450, hp=110.0, is_starter=True),
    1055: ItemSpec(1055, "Doran's Blade", cost=450, ad=10.0, hp=80.0, lifesteal=0.03, is_starter=True),
    1001: ItemSpec(1001, "Boots", cost=300, move_speed=25.0),
    1036: ItemSpec(1036, "Long Sword", cost=350, ad=10.0),
    1028: ItemSpec(1028, "Ruby Crystal", cost=400, hp=150.0),
    1029: ItemSpec(1029, "Cloth Armor", cost=300, armor=15.0),
    3047: ItemSpec(
        3047,
        "Plated Steelcaps",
        cost=1200,
        armor=25.0,
        move_speed=45.0,
        aa_reduction_pct=0.12,
        replaces=(1001, 1029),
    ),
    3076: ItemSpec(
        3076,
        "Bramble Vest",
        cost=800,
        armor=30.0,
        thorns_damage=12.0,
        grievous_wounds=True,
        replaces=(1029,),
    ),
    3044: ItemSpec(
        3044,
        "Phage",
        cost=1100,
        ad=15.0,
        hp=200.0,
        move_speed=12.0,
        replaces=(1036, 1028),
    ),
    3133: ItemSpec(
        3133,
        "Caulfield's Warhammer",
        cost=1050,
        ad=20.0,
        ability_haste=10.0,
        replaces=(1036,),
    ),
    6631: ItemSpec(
        6631,
        "Stridebreaker",
        cost=3300,
        ad=40.0,
        hp=450.0,
        attack_speed_pct=25.0,
        move_speed=20.0,
        replaces=(3044, 1036, 1028),
    ),
    6692: ItemSpec(
        6692,
        "Eclipse",
        cost=2900,
        ad=60.0,
        ability_haste=15.0,
        replaces=(3133, 1036),
    ),
    3071: ItemSpec(
        3071,
        "Black Cleaver",
        cost=3000,
        ad=40.0,
        hp=400.0,
        ability_haste=20.0,
        replaces=(3044, 3133, 1036, 1028),
    ),
    1031: ItemSpec(1031, "Chain Vest", cost=800, armor=40.0, replaces=(1029,)),
    3067: ItemSpec(3067, "Kindlegem", cost=800, hp=200.0, ability_haste=10.0, replaces=(1028,)),
    6662: ItemSpec(
        6662,
        "Iceborn Gauntlet",
        cost=2900,
        hp=300.0,
        armor=50.0,
        ability_haste=15.0,
        replaces=(1031, 3067, 1028, 1029),
    ),
    3075: ItemSpec(
        3075,
        "Thornmail",
        cost=2450,
        hp=150.0,
        armor=75.0,
        thorns_damage=18.0,
        grievous_wounds=True,
        replaces=(3076, 1031, 1028, 1029),
    ),
    6665: ItemSpec(
        6665,
        "Jak'Sho, The Protean",
        cost=3200,
        hp=350.0,
        armor=45.0,
        mr=45.0,
        replaces=(1031, 1028, 1029),
    ),
    6610: ItemSpec(
        6610,
        "Sundered Sky",
        cost=3100,
        ad=40.0,
        hp=400.0,
        ability_haste=10.0,
        replaces=(3133, 1028, 1036),
    ),
    1056: ItemSpec(1056, "Doran's Ring", cost=400, ap=18.0, hp=90.0, is_starter=True),
    1052: ItemSpec(1052, "Amplifying Tome", cost=400, ap=20.0),
    1043: ItemSpec(1043, "Recurve Bow", cost=700, attack_speed_pct=15.0),
    1026: ItemSpec(1026, "Blasting Wand", cost=850, ap=45.0),
    3020: ItemSpec(
        3020,
        "Sorcerer's Shoes",
        cost=1100,
        move_speed=45.0,
        magic_pen_flat=12.0,
        replaces=(1001,),
    ),
    3111: ItemSpec(
        3111,
        "Mercury's Treads",
        cost=1250,
        mr=20.0,
        move_speed=45.0,
        tenacity_pct=0.30,
        replaces=(1001, 1033),
    ),
    1033: ItemSpec(1033, "Null-Magic Mantle", cost=400, mr=20.0),
    3123: ItemSpec(
        3123,
        "Executioner's Calling",
        cost=800,
        ad=15.0,
        grievous_wounds=True,
        replaces=(1036,),
    ),
    3211: ItemSpec(
        3211,
        "Spectre's Cowl",
        cost=1250,
        hp=200.0,
        mr=35.0,
        replaces=(1028, 1033),
    ),
    3742: ItemSpec(
        3742,
        "Dead Man's Plate",
        cost=2900,
        hp=350.0,
        armor=55.0,
        move_speed=20.0,
        replaces=(1031, 1028, 1029),
    ),
    4401: ItemSpec(
        4401,
        "Force of Nature",
        cost=2800,
        hp=400.0,
        mr=55.0,
        move_speed=14.0,
        replaces=(3211, 1028, 1033),
    ),
    3115: ItemSpec(
        3115,
        "Nashor's Tooth",
        cost=3000,
        ap=90.0,
        attack_speed_pct=50.0,
        ability_haste=15.0,
        replaces=(1043, 1026, 1052),
    ),
    3147: ItemSpec(
        3147,
        "Haunting Guise",
        cost=1300,
        ap=30.0,
        hp=200.0,
        replaces=(1052, 1028),
    ),
    6653: ItemSpec(
        6653,
        "Liandry's Torment",
        cost=3000,
        ap=70.0,
        hp=300.0,
        replaces=(3147, 1026, 1052, 1028),
    ),
    3057: ItemSpec(
        3057,
        "Sheen",
        cost=900,
        ability_haste=10.0,
    ),
    3078: ItemSpec(
        3078,
        "Trinity Force",
        cost=3333,
        ad=36.0,
        hp=333.0,
        attack_speed_pct=30.0,
        ability_haste=15.0,
        move_speed=20.0,
        replaces=(3057, 3044, 1036, 1028),
    ),
    3074: ItemSpec(
        3074,
        "Ravenous Hydra",
        cost=3300,
        ad=65.0,
        ability_haste=15.0,
        lifesteal=0.12,
        replaces=(3133, 1036),
    ),
}

GAREN_BUILD_PATHS: dict[str, tuple[int, ...]] = {
    "standard": (1001, 1029, 3047, 3076, 3044, 6631),
    "defensive": (1029, 3076, 1001, 3047, 1028, 3044, 6631),
    "aggressive": (1001, 1036, 3044, 3047, 6631, 3071),
    "vs_ap": (1001, 3111, 3044, 6631, 3071),
}

AMBESSA_BUILD_PATHS: dict[str, tuple[int, ...]] = {
    "standard": (1036, 3133, 1001, 6692, 3047, 3071),
    "aggressive": (1036, 3133, 6692, 1001, 3044, 3071),
}

KSANTE_BUILD_PATHS: dict[str, tuple[int, ...]] = {
    "standard": (1001, 1029, 3047, 3067, 1031, 6662, 3075, 6665),
    "aggressive": (1029, 3067, 6662, 1001, 3047, 3075),
}

AATROX_BUILD_PATHS: dict[str, tuple[int, ...]] = {
    "standard": (1036, 3133, 1001, 6692, 3047, 6610, 3071),
    "aggressive": (1036, 3133, 6692, 1001, 6610, 3047, 3071),
}

TEEMO_BUILD_PATHS: dict[str, tuple[int, ...]] = {
    "standard": (1001, 1043, 1026, 3020, 3115, 3147, 6653),
    "aggressive": (1052, 1043, 3115, 3020, 6653),
}

CAMILLE_BUILD_PATHS: dict[str, tuple[int, ...]] = {
    "standard": (3057, 1001, 3044, 3078, 3047, 3074),
    "aggressive": (3057, 3044, 3078, 1001, 3074, 6610),
}

DARIUS_BUILD_PATHS: dict[str, tuple[int, ...]] = {
    "standard": (1001, 3044, 6631, 3047, 3742, 3071),
    "aggressive": (3057, 1001, 3044, 3078, 3047, 3742),
}

FIORA_BUILD_PATHS: dict[str, tuple[int, ...]] = {
    "standard": (1036, 3133, 1001, 3074, 3047, 3078, 6692),
    "aggressive": (1036, 3133, 3074, 3057, 3044, 3078, 3047),
}

SETT_BUILD_PATHS: dict[str, tuple[int, ...]] = {
    "standard": (1001, 1028, 3044, 6631, 3047, 3071, 3742),
    "aggressive": (1036, 1028, 3044, 6631, 3071, 3047),
}

MORDEKAISER_BUILD_PATHS: dict[str, tuple[int, ...]] = {
    "standard": (1001, 1052, 1028, 3147, 6653, 3047, 1026, 3115, 3742),
    "aggressive": (1052, 3147, 3020, 6653, 1026, 3115, 4401),
}

DEFAULT_STARTING_ITEM: dict[str, int] = {
    "Garen": 1054,
    "Ambessa": 1055,
    "KSante": 1054,
    "Aatrox": 1055,
    "Teemo": 1056,
    "Camille": 1055,
    "Darius": 1055,
    "Fiora": 1055,
    "Sett": 1054,
    "Mordekaiser": 1056,
}

CHAMPION_BUILD_PATHS: dict[str, dict[str, tuple[int, ...]]] = {
    "Garen": GAREN_BUILD_PATHS,
    "Ambessa": AMBESSA_BUILD_PATHS,
    "KSante": KSANTE_BUILD_PATHS,
    "Aatrox": AATROX_BUILD_PATHS,
    "Teemo": TEEMO_BUILD_PATHS,
    "Camille": CAMILLE_BUILD_PATHS,
    "Darius": DARIUS_BUILD_PATHS,
    "Fiora": FIORA_BUILD_PATHS,
    "Sett": SETT_BUILD_PATHS,
    "Mordekaiser": MORDEKAISER_BUILD_PATHS,
}

BOOTS_UPGRADE_IDS: frozenset[int] = frozenset({3047, 3111, 3020})

# RL shop branch paths (ordered by component -> upgrade tier; engine selects the best affordable item)
CHAMPION_SHOP_BRANCHES: dict[str, dict[str, tuple[int, ...]]] = {
    "Garen": {
        "offense": (1001, 1036, 1028, 3044, 6631, 3071),
        "armor": (1029, 1001, 3047, 1031, 3742),
        "mr": (1033, 1001, 3111, 1028, 3211, 4401),
        "antiheal": (3123, 3076, 3075),
    },
    "Ambessa": {
        "offense": (1036, 1001, 3133, 6692, 3071),
        "armor": (1029, 1001, 3047, 1031, 3742),
        "mr": (1033, 1001, 3111, 1028, 3211, 4401),
        "antiheal": (3123, 3076, 3075),
    },
    "KSante": {
        "offense": (1028, 1001, 3067, 6662, 6665),
        "armor": (1029, 1001, 3047, 1031, 6662, 3742),
        "mr": (1033, 1001, 3111, 3211, 4401, 6665),
        "antiheal": (3076, 3075),
    },
    "Aatrox": {
        "offense": (1036, 1001, 3133, 6692, 6610, 3071),
        "armor": (1029, 1001, 3047, 1031, 3742),
        "mr": (1033, 1001, 3111, 1028, 3211, 4401),
        "antiheal": (3123, 3076, 3075),
    },
    "Teemo": {
        "offense": (1052, 1001, 1043, 1026, 3020, 3115, 3147, 6653),
        "armor": (1029, 1001, 3047, 1031),
        "mr": (1033, 1001, 3111, 3211, 4401),
        "antiheal": (3076, 3123),
    },
    "Camille": {
        "offense": (3057, 1001, 1036, 3044, 3078, 3074),
        "armor": (1029, 1001, 3047, 1031, 3742),
        "mr": (1033, 1001, 3111, 1028, 3211, 4401),
        "antiheal": (3123, 3076, 3075),
    },
    "Darius": {
        "offense": (1001, 1036, 1028, 3044, 6631, 3078, 3071),
        "armor": (1029, 1001, 3047, 1031, 3742),
        "mr": (1033, 1001, 3111, 1028, 3211, 4401),
        "antiheal": (3076, 3123, 3075),
    },
    "Fiora": {
        "offense": (1036, 1001, 3133, 3074, 3057, 3044, 3078, 6692),
        "armor": (1029, 1001, 3047, 1031, 3742),
        "mr": (1033, 1001, 3111, 1028, 3211, 4401),
        "antiheal": (3123, 3076, 3075),
    },
    "Sett": {
        "offense": (1001, 1028, 1036, 3044, 6631, 3071),
        "armor": (1029, 1001, 3047, 1031, 3742),
        "mr": (1033, 1001, 3111, 1028, 3211, 4401),
        "antiheal": (3076, 3123, 3075),
    },
    "Mordekaiser": {
        "offense": (1001, 1052, 1028, 3147, 1026, 6653, 3115),
        "armor": (1029, 1001, 3047, 1031, 3742),
        "mr": (1033, 1001, 3111, 1028, 3211, 4401),
        "antiheal": (3076, 3075),
    },
}


def parse_ddragon_champion_stats(
    champ_key: str,
    payload: dict[str, Any],
) -> ChampionBaseStats:
    """Parse Data Dragon champion JSON payload, preserving fallback AD/lvl if DDragon reports 0."""
    fallback = DEFAULT_CHAMPION_STATS.get(champ_key)
    stats = payload["stats"]
    partype = str(payload.get("partype", "None"))
    if partype == "Energy":
        base_resource = float(stats.get("mp", 200.0))
        res_regen = 10.0
    elif partype == "Mana":
        base_resource = float(stats.get("mp", 0.0))
        res_regen = float(stats.get("mpregen", 7.0)) / 5.0
    else:
        base_resource = 0.0
        res_regen = 0.0
    raw_ad_per_lvl = float(stats.get("attackdamageperlevel") or 0.0)
    ad_per_lvl = (
        raw_ad_per_lvl
        if raw_ad_per_lvl > 0.0
        else (fallback.ad_per_level if fallback is not None else 0.0)
    )
    return ChampionBaseStats(
        champion_id=int(payload["key"]),
        key=champ_key,
        hp=float(stats["hp"]),
        hp_per_level=float(stats["hpperlevel"]),
        hp_regen_5=float(stats["hpregen"]),
        hp_regen_per_level=float(stats["hpregenperlevel"]),
        ad=float(stats["attackdamage"]),
        ad_per_level=ad_per_lvl,
        attack_speed=float(stats["attackspeed"]),
        attack_speed_per_level=float(stats["attackspeedperlevel"]),
        armor=float(stats["armor"]),
        armor_per_level=float(stats["armorperlevel"]),
        mr=float(stats["spellblock"]),
        mr_per_level=float(stats["spellblockperlevel"]),
        move_speed=float(stats["movespeed"]),
        attack_range=float(stats["attackrange"]),
        resource_type=partype,
        max_resource=base_resource,
        resource_regen_per_sec=res_regen,
    )


def fetch_ddragon_champion_stats(
    champ_key: str,
    version: str | None = None,
    timeout: float = 10.0,
) -> ChampionBaseStats:
    """Fetch live Data Dragon base stats for a champion, falling back to DEFAULT_CHAMPION_STATS."""
    fallback = DEFAULT_CHAMPION_STATS.get(champ_key)
    try:
        import httpx
    except ImportError:
        if fallback is not None:
            return fallback
        raise

    try:
        with httpx.Client(timeout=timeout) as client:
            if version is None:
                v_resp = client.get("https://ddragon.leagueoflegends.com/api/versions.json")
                v_resp.raise_for_status()
                version = str(v_resp.json()[0])
            c_resp = client.get(
                f"https://ddragon.leagueoflegends.com/cdn/{version}/data/en_US/champion/{champ_key}.json"
            )
            c_resp.raise_for_status()
            payload: dict[str, Any] = c_resp.json()["data"][champ_key]
            return parse_ddragon_champion_stats(champ_key, payload)
    except Exception:
        if fallback is not None:
            return fallback
        raise
