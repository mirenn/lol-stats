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
CAMILLE_Q_RANGE = 0.028         # 125 + 50 bonus AA range = 175u
CAMILLE_Q2_CHARGE_TIME = 1.5    # Authentic LoL 1.5s delay for empowered Q2 True Damage
CAMILLE_Q2_WINDOW = 3.5         # 3.5s Q2 recast window after Q1 hit
CAMILLE_W_RANGE = 0.051         # 610u Tactical Sweep cone range
CAMILLE_W_INNER_RANGE = 0.0255  # 305u outer-half threshold (50% of 610u)
CAMILLE_W_CAST_TIME = 1.1       # 1.1s windup (can move/ghost/cast E/R, cannot AA)
CAMILLE_W_HALF_ANGLE = 0.61     # ~35 deg half-angle (70 deg total cone)
CAMILLE_E1_RANGE = 0.067        # 800u Hookshot wall latch range
CAMILLE_E2_BASE_RANGE = 0.0375  # 450u Wall Dive base range
CAMILLE_E2_CHAMP_RANGE = 0.075  # 900u Wall Dive doubled range toward enemy champion
CAMILLE_E_WALL_WINDOW = 1.0     # 1.0s perch duration on terrain
CAMILLE_E_WALL_LAT = 0.94       # Lateral wall coordinate (outer top wall -0.94 / river wall +0.94)
CAMILLE_R_RANGE = 0.040         # 475u Hextech Ultimatum target range
CAMILLE_R_RADIUS = 0.0375       # 450u inescapable hexagonal zone radius
CAMILLE_R_UNTARGETABLE = 0.60   # 0.6s untargetable leap duration
DARIUS_Q_CAST_TIME = 0.75       # 0.75s Decimate windup (can move, cannot AA/cast)
DARIUS_Q_OUTER_RANGE = 0.0385   # 460u outer blade radius
DARIUS_Q_INNER_RANGE = 0.0200   # 240u inner handle radius
DARIUS_W_RANGE = 0.024          # 175 + 25 bonus AA range = 200u
DARIUS_E_RANGE = 0.0445         # 535u Apprehend cone pull range
DARIUS_E_HALF_ANGLE = 0.44      # ~25 deg half-angle (50 deg total cone)
DARIUS_R_RANGE = 0.0385         # 460u Noxian Guillotine targeted range
DARIUS_BLEED_DURATION = 5.0     # 5.0s Hemorrhage stack duration
DARIUS_NOXIAN_MIGHT_DURATION = 5.0
DARIUS_NOXIAN_MIGHT_AD: tuple[float, ...] = (
    30.0, 30.0, 35.0, 35.0, 40.0, 40.0, 50.0, 60.0, 70.0,
    80.0, 90.0, 100.0, 120.0, 140.0, 160.0, 180.0, 205.0, 230.0,
)
FIORA_Q_DASH = 0.0335           # 400u Lunge dash distance
FIORA_Q_STRIKE_RANGE = 0.0350   # 420u Lunge strike search radius
FIORA_W_CAST_TIME = 0.75        # 0.75s Riposte parry invulnerability stance
FIORA_W_RANGE = 0.0625          # 750u Riposte thrust line range
FIORA_E_RANGE = 0.0225          # 150 + 25 bonus AA range during Bladework
FIORA_R_RANGE = 0.0420          # 500u Grand Challenge target range
FIORA_R_DURATION = 8.0          # 8.0s Grand Challenge 4-vital duration
FIORA_R_HEAL_RADIUS = 0.0460    # ~550u Victory Zone healing radius
FIORA_VITAL_DURATION = 15.0     # 15.0s passive vital duration
FIORA_VITAL_ANGLE = 1.13        # ~65 deg half-angle from vital cardinal direction
SETT_RIGHT_PUNCH_RANGE = 0.0225 # 125 + 50 bonus AA range on Right Punch
SETT_W_CAST_TIME = 0.75         # 0.75s Haymaker windup (cannot move/AA)
SETT_W_RANGE = 0.0620           # 750u Haymaker cone length
SETT_W_HALF_WIDTH = 0.026       # Outer cone half-width
SETT_W_TRUE_HALF_WIDTH = 0.010  # Center True-Damage line half-width
SETT_E_RANGE = 0.0390           # 490u Facebreaker each-side reach
SETT_E_HALF_WIDTH = 0.022       # Facebreaker pull width
SETT_R_RANGE = 0.0340           # 400u The Show Stopper target range
SETT_R_CARRY = 0.0420           # Carry slam displacement distance
SETT_R_SPLASH_RADIUS = 0.036    # Slam impact splash radius
# Mordekaiser authentic LoL kit constants
MORDE_P_RADIUS = 0.0360         # 375u Darkness Rise aura radius
MORDE_Q_CAST_TIME = 0.50        # 0.50s Obliterate mace slam windup
MORDE_Q_RANGE = 0.0625          # 625u Obliterate mace length
MORDE_Q_HALF_WIDTH = 0.017      # Obliterate hit half-width
MORDE_E_DELAY = 0.50            # 0.50s Death's Grasp claw delay
MORDE_E_RANGE = 0.0720          # 700u Death's Grasp reach
MORDE_E_HALF_WIDTH = 0.018      # Death's Grasp pull half-width
MORDE_E_PULL = 0.0240           # Pull distance toward Mordekaiser
MORDE_R_RANGE = 0.0650          # 650u Realm of Death target range
MORDE_R_DURATION = 7.0          # 7.0s Realm of Death isolation duration
MORDE_R_RADIUS = 0.0850         # Arena radius during Realm of Death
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
