from __future__ import annotations

from enum import IntEnum

from ..champions import MAX_CHAMPION_SLOTS

# Normalized 2D Summoner's Rift Top-Lane coordinates:
# Longitudinal pos: 0.00 = Blue Fountain, 0.28 = Blue T1, 0.50 = Center, 0.72 = Red T1, 1.00 = Red Fountain
# Lateral lat: -1.0 = outer wall / bushes, 0.0 = lane center, +1.0 = river / alcove edge
BLUE_FOUNTAIN_POS = 0.04
BLUE_TURRET_POS = 0.28
LANE_CENTER_POS = 0.50
RED_TURRET_POS = 0.72
RED_FOUNTAIN_POS = 0.96

LANE_UNITS_PER_NORM = 12000.0
LANE_WIDTH_NORM = 0.095
# Three classic top-lane wall bushes: (pos_min, pos_max, lat_min, lat_max)
TOP_BUSHES: tuple[tuple[float, float, float, float], ...] = (
    (0.405, 0.455, -1.0, -0.58),  # Blue-side top bush
    (0.475, 0.525, -1.0, -0.58),  # Center top bush
    (0.545, 0.595, -1.0, -0.58),  # Red-side top bush
)
TURRET_RANGE = 0.065
XP_RANGE = 0.150
MINION_AGGRO_RANGE = 0.070
MELEE_RANGE = 0.022
ABILITY_RANGE = 0.040
GAREN_Q_RANGE = 0.028
GAREN_E_RANGE = 0.034
GAREN_R_RANGE = 0.036
AMBESSA_Q1_RANGE = 0.056
AMBESSA_Q2_RANGE = 0.062
AMBESSA_W_RANGE = 0.038
AMBESSA_E_RANGE = 0.048
R_AMBESSA_RANGE = 0.075
KSANTE_Q_RANGE = 0.044
KSANTE_W_RANGE = 0.042
KSANTE_E_RANGE = 0.040
R_KSANTE_RANGE = 0.055
AATROX_Q1_RANGE = 0.056
AATROX_Q2_RANGE = 0.048
AATROX_Q3_RANGE = 0.034
# Authentic LoL Aatrox Q3: circle centered in front of Aatrox (200u offset, 300u outer radius, 180u sweetspot = 60% radius)
AATROX_Q3_CENTER_OFFSET = 0.013
AATROX_Q3_RADIUS = 0.021
AATROX_Q3_SWEET_RADIUS = 0.0125
AATROX_Q_CAST_TIME = 0.60  # Authentic LoL Aatrox Q windup / telegraph duration (0.6s)
AATROX_W_RANGE = 0.058
AATROX_W_CAST_TIME = 0.25       # Authentic LoL Aatrox W cast time (0.25s)
AATROX_W_SPEED = 0.150          # ~1800 units/s (1800 / 12000)
AATROX_W_WIDTH = 0.011          # Chain half-width for skillshot collision
AATROX_W_BOX_HALF_LEN = 0.036   # Impact rectangle half-length along cast direction (harder to walk straight back)
AATROX_W_BOX_HALF_WIDTH = 0.023 # Impact rectangle half-width perpendicular to cast direction (shorter to walk sideways)
AATROX_W_TETHER_DURATION = 1.5
AATROX_E_DASH = 0.022
TEEMO_AA_RANGE = 0.045
TEEMO_Q_RANGE = 0.056
TEEMO_R_RANGE = 0.048
TEEMO_TRAP_TRIGGER_RANGE = 0.018
MINION_BODY_RADIUS = 0.010
BUSH_REVEAL_DURATION = 1.5
WARD_COOLDOWN = 90.0
WARD_DURATION = 60.0
WARD_CAST_RANGE = 0.085

XP_THRESHOLDS: tuple[int, ...] = (
    0,     # Lv 1
    280,   # Lv 2
    660,   # Lv 3
    1140,  # Lv 4
    1720,  # Lv 5
    2400,  # Lv 6
    3180,  # Lv 7
    4060,  # Lv 8
    5040,  # Lv 9
    6120,  # Lv 10
    7300,  # Lv 11
)

SIM_VERSION = "v3"
DEFAULT_DECISION_DT = 0.4
DEFAULT_FRAME_STACK = 2
BASE_OBS_DIM = 88 + MAX_CHAMPION_SLOTS
OBS_DIM = BASE_OBS_DIM * DEFAULT_FRAME_STACK
NUM_ACTIONS = 19


class Action(IntEnum):
    HOLD_SPACE = 0
    PUSH_WAVE = 1
    FREEZE_THIN = 2
    LAST_HIT = 3
    TRADE_Q = 4
    DEFENSIVE_W = 5
    EXTENDED_E = 6
    ALL_IN_R = 7
    RETREAT = 8
    RECALL = 9
    TELEPORT_LANE = 10
    BUSH_STEP = 11
    POKE_AA = 12
    SIDESTEP = 13
    WARD_BUSH = 14
    SHOP_OFFENSE = 15
    SHOP_ARMOR = 16
    SHOP_MR = 17
    SHOP_ANTIHEAL = 18


SHOP_ACTIONS: tuple[Action, ...] = (
    Action.SHOP_OFFENSE,
    Action.SHOP_ARMOR,
    Action.SHOP_MR,
    Action.SHOP_ANTIHEAL,
)

SHOP_ACTION_TO_BRANCH: dict[Action, str] = {
    Action.SHOP_OFFENSE: "offense",
    Action.SHOP_ARMOR: "armor",
    Action.SHOP_MR: "mr",
    Action.SHOP_ANTIHEAL: "antiheal",
}


ACTION_NAMES: tuple[str, ...] = (
    "HOLD_SPACE",
    "PUSH_WAVE",
    "FREEZE_THIN",
    "LAST_HIT",
    "TRADE_Q",
    "DEFENSIVE_W",
    "EXTENDED_E",
    "ALL_IN_R",
    "RETREAT",
    "RECALL",
    "TELEPORT_LANE",
    "BUSH_STEP",
    "POKE_AA",
    "SIDESTEP",
    "WARD_BUSH",
    "SHOP_OFFENSE",
    "SHOP_ARMOR",
    "SHOP_MR",
    "SHOP_ANTIHEAL",
)
