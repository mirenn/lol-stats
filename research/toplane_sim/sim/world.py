from __future__ import annotations

import math

from ..champions import lol_stat_at_level
from .constants import (
    AATROX_E_DASH,
    AATROX_Q1_RANGE,
    AATROX_Q2_RANGE,
    AATROX_Q3_RANGE,
    AATROX_W_RANGE,
    AMBESSA_E_RANGE,
    AMBESSA_Q1_RANGE,
    AMBESSA_Q2_RANGE,
    Action,
    BLUE_TURRET_POS,
    CAMILLE_E1_RANGE,
    CAMILLE_E2_CHAMP_RANGE,
    CAMILLE_Q_RANGE,
    CAMILLE_Q2_CHARGE_TIME,
    CAMILLE_Q2_WINDOW,
    CAMILLE_R_RADIUS,
    CAMILLE_R_RANGE,
    CAMILLE_W_RANGE,
    DARIUS_E_RANGE,
    DARIUS_Q_INNER_RANGE,
    DARIUS_Q_OUTER_RANGE,
    FIORA_E_RANGE,
    FIORA_Q_DASH,
    FIORA_Q_STRIKE_RANGE,
    FIORA_R_HEAL_RADIUS,
    FIORA_W_RANGE,
    GAREN_E_RANGE,
    GAREN_Q_RANGE,
    KSANTE_E_RANGE,
    KSANTE_Q_RANGE,
    KSANTE_W_RANGE,
    LANE_WIDTH_NORM,
    MELEE_RANGE,
    MINION_AGGRO_RANGE,
    MORDE_E_RANGE,
    MORDE_P_RADIUS,
    MORDE_Q_RANGE,
    MORDE_R_RADIUS,
    RED_TURRET_POS,
    SETT_E_RANGE,
    SETT_W_RANGE,
    SHOP_ACTION_TO_BRANCH,
    TEEMO_AA_RANGE,
    TEEMO_Q_RANGE,
    TEEMO_TRAP_TRIGGER_RANGE,
    TOP_BUSHES,
    TURRET_RANGE,
    WARD_CAST_RANGE,
    WARD_COOLDOWN,
    WARD_DURATION,
)
from .entities import (
    ChampionState,
    MinionEntity,
    TrapEntity,
    TurretState,
    WardEntity,
    bush_index,
    dist_2d,
)


class WorldStepMixin:
    """Champion intent execution, turret/minion stepping, and timers/DoTs."""

    def _execute_champ_intent(self, c: ChampionState, opp: ChampionState, action: int, dt: float) -> None:
        if c.is_dead:
            return

        c.action_counts[action] = c.action_counts.get(action, 0) + 1
        fwd = self._dir_forward(c.side)
        enemy_turret = self.turrets[1 - c.side]
        own_turret = self.turrets[c.side]

        if c.tp_channel > 0.0:
            return

        if action in SHOP_ACTION_TO_BRANCH:
            if c.at_fountain():
                self._buy_from_branch(c, SHOP_ACTION_TO_BRANCH[Action(action)])
            return

        if action == Action.RECALL:
            if c.at_fountain():
                if not c.manual_shop:
                    self._complete_recall_and_shop(c, from_channel=False)
                return
            if c.recall_channel <= 0.0:
                c.recall_channel = 8.0
            return
        elif c.recall_channel > 0.0:
            c.recall_channel = 0.0

        if action == Action.TELEPORT_LANE:
            if c.summoner_spell == "tp" and c.at_fountain() and c.tp_cd <= 0.0:
                c.tp_cd = 300.0
                c.tp_channel = 4.0
                return

        if (
            c.suppress_rem > 0.0
            or c.aatrox_q_cast_rem > 0.0
            or c.aatrox_w_cast_rem > 0.0
            or c.camille_r_untargetable_rem > 0.0
            or c.fiora_w_parry_rem > 0.0
            or c.sett_w_cast_rem > 0.0
            or c.morde_q_cast_rem > 0.0
        ):
            return

        if c.camille_e_wall_rem > 0.0:
            # Perched on wall: cannot walk or AA, only E2 Wall Dive is allowed
            if action in (Action.EXTENDED_E, Action.ALL_IN_R) and not opp.is_dead:
                self._cast_e(c, opp)
            return

        move_step = c.move_speed_norm() * dt
        safe_anchor = own_turret.pos + fwd * 0.06
        wave_enemy = self._target_enemy_minion(c, low_hp_first=True)
        nearest_ally_minion = min(
            (m for m in self.minions if m.side == c.side and m.hp > 0.0),
            key=lambda m: self._s_self(m.pos, c.side),
            default=None,
        )
        front_ally_minion = max(
            (m for m in self.minions if m.side == c.side and m.hp > 0.0),
            key=lambda m: self._s_self(m.pos, c.side),
            default=None,
        )
        max_safe_under_turret = enemy_turret.pos - fwd * (TURRET_RANGE + 0.015)
        lane_wait_pos = 0.45 if c.side == 0 else 0.55

        def _clamp_lane_safe(pos_val: float) -> float:
            if enemy_turret.hp <= 0.0:
                return pos_val
            if c.side == 0:
                cap = max_safe_under_turret
                if not opp.is_dead:
                    wave_cap = max(lane_wait_pos, (front_ally_minion.pos + 0.03) if front_ally_minion is not None else lane_wait_pos)
                    cap = min(cap, wave_cap)
                return min(pos_val, cap)
            else:
                cap = max_safe_under_turret
                if not opp.is_dead:
                    wave_cap = min(lane_wait_pos, (front_ally_minion.pos - 0.03) if front_ally_minion is not None else lane_wait_pos)
                    cap = max(cap, wave_cap)
                return max(pos_val, cap)

        def _move_toward_2d(target_pos: float, target_lat: float = 0.0) -> None:
            old_pos, old_lat = c.pos, c.lat
            dx = target_pos - c.pos
            dy = (target_lat - c.lat) * (LANE_WIDTH_NORM * 0.5)
            dist = math.hypot(dx, dy)
            if dist > 1e-6:
                c.facing = math.atan2(dy, dx)
                if dist <= move_step:
                    next_pos = target_pos
                    next_lat = target_lat
                else:
                    scale = move_step / dist
                    next_pos = c.pos + dx * scale
                    next_lat = c.lat + (dy * scale) / (LANE_WIDTH_NORM * 0.5)
                c.pos, c.lat = self._resolve_minion_block(c, old_pos, old_lat, next_pos, next_lat)
            c.pos = max(0.03, min(0.97, c.pos))
            c.lat = max(-0.95, min(0.95, c.lat))
            act_dx = c.pos - old_pos
            act_dy = (c.lat - old_lat) * (LANE_WIDTH_NORM * 0.5)
            if math.hypot(act_dx, act_dy) > 1e-6:
                c.facing = math.atan2(act_dy, act_dx)
            c.in_bush = bush_index(c.pos, c.lat) >= 0

        if action == Action.BUSH_STEP:
            nearest_bush = min(
                TOP_BUSHES,
                key=lambda b: dist_2d(c.pos, c.lat, (b[0] + b[1]) * 0.5, -0.78),
            )
            bush_pos = (nearest_bush[0] + nearest_bush[1]) * 0.5
            _move_toward_2d(bush_pos, -0.78)
            return

        if action == Action.WARD_BUSH:
            opp_b = -1 if opp.is_dead else bush_index(opp.pos, opp.lat)
            target_b_idx = -1
            if opp_b >= 0 and not self._can_see(c, opp) and not self._has_active_ward_in_bush(c.side, opp_b):
                target_b_idx = opp_b
            else:
                unwarded = [
                    i
                    for i in range(len(TOP_BUSHES))
                    if not self._has_active_ward_in_bush(c.side, i)
                ]
                if unwarded:
                    target_b_idx = min(
                        unwarded,
                        key=lambda i: dist_2d(
                            c.pos,
                            c.lat,
                            (TOP_BUSHES[i][0] + TOP_BUSHES[i][1]) * 0.5,
                            -0.78,
                        ),
                    )
            if target_b_idx >= 0:
                tb = TOP_BUSHES[target_b_idx]
                b_pos = (tb[0] + tb[1]) * 0.5
                b_lat = -0.78
                if dist_2d(c.pos, c.lat, b_pos, b_lat) > WARD_CAST_RANGE:
                    _move_toward_2d(b_pos, b_lat)
                if c.ward_cd <= 0.0 and dist_2d(c.pos, c.lat, b_pos, b_lat) <= WARD_CAST_RANGE:
                    self._face_target(c, b_pos, b_lat)
                    self.wards.append(
                        WardEntity(
                            uid=self.next_ward_uid,
                            side=c.side,
                            bush_idx=target_b_idx,
                            pos=b_pos,
                            lat=b_lat,
                            rem=WARD_DURATION,
                        )
                    )
                    self.next_ward_uid += 1
                    c.ward_cd = WARD_COOLDOWN
                    self._log_replay_event({
                        "type": "ward_place",
                        "side": c.side,
                        "bush": target_b_idx,
                        "pos": round(b_pos, 4),
                        "lat": round(b_lat, 3),
                    })
            return

        if action == Action.RETREAT:
            _move_toward_2d(own_turret.pos - fwd * 0.03, 0.0)
            return

        if action == Action.HOLD_SPACE:
            if wave_enemy:
                anchor = wave_enemy.pos - fwd * 0.08
            elif nearest_ally_minion is not None:
                anchor = max(lane_wait_pos, nearest_ally_minion.pos - fwd * 0.03) if c.side == 0 else min(lane_wait_pos, nearest_ally_minion.pos - fwd * 0.03)
            else:
                anchor = lane_wait_pos
            if c.hp >= c.max_hp * 0.35:
                anchor = max(anchor, own_turret.pos + fwd * 0.01) if c.side == 0 else min(anchor, own_turret.pos + fwd * 0.01)
            _move_toward_2d(_clamp_lane_safe(anchor), 0.0)
            return

        aa_est = c.total_ad() + (
            18.0 + 4.5 * c.level
            if (c.champion_key == "Ambessa" and c.ambessa_empowered_aa)
            else (14.0 + 13.0 * (c.e_rank - 1) + 0.30 * c.total_ap() if (c.champion_key == "Teemo" and c.e_rank > 0) else 0.0)
        )
        lh_win = aa_est * 1.45 + 15.0
        ranged_standoff = (c.aa_range() * 0.80) if c.is_ranged() else 0.010

        if action == Action.FREEZE_THIN:
            anchor = wave_enemy.pos - fwd * (max(0.025, ranged_standoff)) if wave_enemy else lane_wait_pos
            target_lat = wave_enemy.lat * 0.45 if wave_enemy else 0.0
            _move_toward_2d(_clamp_lane_safe(anchor), target_lat)
            if wave_enemy and wave_enemy.hp <= aa_est * 1.35 + 12.0:
                self._perform_aa(c, None, wave_enemy, dt, last_hit_execute=True)
            return

        if action == Action.LAST_HIT:
            if wave_enemy:
                _move_toward_2d(_clamp_lane_safe(wave_enemy.pos - fwd * ranged_standoff), wave_enemy.lat)
                if wave_enemy.hp <= lh_win:
                    self._perform_aa(c, None, wave_enemy, dt, last_hit_execute=True)
            else:
                _move_toward_2d(lane_wait_pos, 0.0)
            return

        if action == Action.PUSH_WAVE:
            if wave_enemy:
                _move_toward_2d(_clamp_lane_safe(wave_enemy.pos - fwd * ranged_standoff), wave_enemy.lat)
                self._perform_aa(c, None, wave_enemy, dt, last_hit_execute=(wave_enemy.hp <= aa_est * 1.35 + 12.0))
                if c.champion_key == "Garen" and c.e_cd <= 0.0 and dist_2d(c.pos, c.lat, wave_enemy.pos, wave_enemy.lat) <= GAREN_E_RANGE:
                    self._cast_e(c, opp)
                elif c.champion_key == "Ambessa" and c.e_cd <= 0.0 and dist_2d(c.pos, c.lat, wave_enemy.pos, wave_enemy.lat) <= AMBESSA_E_RANGE:
                    self._cast_e(c, opp)
                elif c.champion_key == "KSante" and c.q_cd <= 0.0 and dist_2d(c.pos, c.lat, wave_enemy.pos, wave_enemy.lat) <= KSANTE_Q_RANGE:
                    self._cast_q(c, opp)
                elif c.champion_key == "Aatrox" and c.q_cd <= 0.0 and dist_2d(c.pos, c.lat, wave_enemy.pos, wave_enemy.lat) <= AATROX_Q1_RANGE:
                    self._cast_q(c, opp)
                elif (
                    c.champion_key == "Camille"
                    and c.q_rank > 0
                    and c.q_cd <= 0.0
                    and dist_2d(c.pos, c.lat, wave_enemy.pos, wave_enemy.lat) <= CAMILLE_Q_RANGE
                    and (c.camille_q2_window_rem <= 0.0 or c.camille_q2_elapsed >= CAMILLE_Q2_CHARGE_TIME)
                ):
                    self._cast_q(c, opp)
            else:
                # Hit enemy turret only if allied minions are tanking inside turret range
                ally_tanking = any(
                    m.side == c.side and m.hp > 0.0 and dist_2d(m.pos, m.lat, enemy_turret.pos, enemy_turret.lat) <= TURRET_RANGE
                    for m in self.minions
                )
                if ally_tanking:
                    turret_stand = max(0.03, c.aa_range() * 0.90)
                    _move_toward_2d(enemy_turret.pos - fwd * turret_stand, 0.0)
                    if (
                        c.champion_key == "Camille"
                        and c.q_rank > 0
                        and c.q_cd <= 0.0
                        and c.camille_q1_buff_rem <= 0.0
                        and c.camille_q2_buff_rem <= 0.0
                        and dist_2d(c.pos, c.lat, enemy_turret.pos, enemy_turret.lat) <= CAMILLE_Q_RANGE + 0.02
                        and (c.camille_q2_window_rem <= 0.0 or c.camille_q2_elapsed >= CAMILLE_Q2_CHARGE_TIME)
                    ):
                        self._cast_q(c, opp)
                    can_aa_turret = not (
                        (c.champion_key == "Camille" and (c.camille_w_cast_rem > 0.0 or c.camille_e_wall_rem > 0.0))
                        or (c.champion_key == "Darius" and c.darius_q_cast_rem > 0.0)
                        or (c.champion_key == "Fiora" and c.fiora_w_parry_rem > 0.0)
                        or (c.champion_key == "Sett" and c.sett_w_cast_rem > 0.0)
                        or (c.champion_key == "Mordekaiser" and c.morde_q_cast_rem > 0.0)
                    )
                    if can_aa_turret and dist_2d(c.pos, c.lat, enemy_turret.pos, enemy_turret.lat) <= c.aa_range() + 0.02 and c.aa_cd <= 0.0:
                        garen_q_active = c.champion_key == "Garen" and c.garen_q_buff_rem > 0.0
                        camille_q1_active = c.champion_key == "Camille" and c.camille_q1_buff_rem > 0.0
                        camille_q2_active = c.champion_key == "Camille" and c.camille_q2_buff_rem > 0.0
                        darius_w_active = c.champion_key == "Darius" and c.darius_w_buff_rem > 0.0
                        fiora_e1_active = c.champion_key == "Fiora" and c.fiora_e_charges == 2 and c.fiora_e_buff_rem > 0.0
                        fiora_e2_active = c.champion_key == "Fiora" and c.fiora_e_charges == 1 and c.fiora_e_buff_rem > 0.0
                        sett_right_active = c.champion_key == "Sett" and c.sett_right_punch
                        sett_q_active = c.champion_key == "Sett" and c.sett_q_charges > 0 and c.sett_q_buff_rem > 0.0
                        if garen_q_active:
                            c.garen_q_buff_rem = 0.0
                        if garen_q_active:
                            t_raw = 30.0 + 30.0 * max(0, c.q_rank - 1) + 1.50 * c.total_ad()
                        elif darius_w_active:
                            t_raw = (1.40 + 0.05 * max(0, c.w_rank - 1)) * c.total_ad()
                            c.darius_w_buff_rem = 0.0
                            c.w_cd = c.kit.w_cd[max(0, c.w_rank - 1)] * c.cdr_mult()
                        elif fiora_e1_active:
                            t_raw = c.total_ad()
                            c.fiora_e_charges = 1
                        elif fiora_e2_active:
                            t_raw = (1.60 + 0.10 * max(0, c.e_rank - 1)) * c.total_ad()
                            c.fiora_e_charges = 0
                            c.fiora_e_buff_rem = 0.0
                            c.e_cd = c.kit.e_cd[max(0, c.e_rank - 1)] * c.cdr_mult()
                        else:
                            t_raw = c.total_ad()
                        if sett_right_active:
                            t_raw += 5.0 * c.level + 0.15 * c.total_ad()
                        if sett_q_active:
                            t_raw += 10.0 + 10.0 * max(0, c.q_rank - 1)
                            c.sett_q_charges = max(0, c.sett_q_charges - 1)
                            if c.sett_q_charges <= 0:
                                c.sett_q_buff_rem = 0.0
                                c.q_cd = c.kit.q_cd[max(0, c.q_rank - 1)] * c.cdr_mult()
                        if camille_q1_active:
                            c.camille_q1_buff_rem = 0.0
                            c.camille_q2_window_rem = CAMILLE_Q2_WINDOW
                            c.camille_q2_elapsed = 0.0
                            c.camille_q_ms_rem = 1.0
                            t_raw += (0.20 + 0.05 * max(0, c.q_rank - 1)) * c.total_ad()
                        elif camille_q2_active:
                            c.camille_q2_buff_rem = 0.0
                            charged = c.camille_q2_locked_true
                            c.camille_q2_window_rem = 0.0
                            c.camille_q2_elapsed = 0.0
                            c.camille_q2_locked_true = False
                            c.camille_q_ms_rem = 1.0
                            c.q_cd = c.kit.q_cd[max(0, c.q_rank - 1)] * c.cdr_mult()
                            q2_ratio = (0.40 + 0.10 * max(0, c.q_rank - 1)) if charged else (0.20 + 0.05 * max(0, c.q_rank - 1))
                            t_raw += q2_ratio * c.total_ad()
                        if c.spellblade_ready:
                            c.spellblade_ready = False
                            c.spellblade_cd = 1.5
                            sb_mult = 2.0 if c.has_item(3078) else 1.0
                            t_raw += sb_mult * c.base_ad()
                        dealt = self._damage_turret(enemy_turret, t_raw * 0.75, c)
                        c.aa_cd = 1.0 / max(0.5, c.attack_speed())
                        if c.champion_key == "Sett":
                            c.sett_right_punch = not c.sett_right_punch
                            c.sett_punch_reset_rem = 2.0
                            if c.sett_right_punch:
                                c.aa_cd *= 0.50
                        c.last_aa_target = "turret"
                        self._log_replay_event({
                            "type": "aa",
                            "side": c.side,
                            "pos": round(c.pos, 4),
                            "lat": round(c.lat, 3),
                            "tx": round(enemy_turret.pos, 4),
                            "tlat": round(enemy_turret.lat, 3),
                            "empowered": garen_q_active or camille_q1_active or camille_q2_active or darius_w_active or fiora_e1_active or fiora_e2_active or sett_q_active or sett_right_active,
                            **({"garen_q": True} if garen_q_active else {}),
                            **({"camille_q": 2 if camille_q2_active else 1} if (camille_q1_active or camille_q2_active) else {}),
                            "ranged": c.is_ranged(),
                            "target": "turret",
                            "dmg": round(dealt, 1),
                        })
                else:
                    _move_toward_2d(lane_wait_pos if nearest_ally_minion is None else _clamp_lane_safe(safe_anchor if nearest_ally_minion is None else max_safe_under_turret), 0.0)
            return

        def _skill_ranges(ch: ChampionState) -> tuple[float, float, float]:
            if ch.champion_key == "Ambessa":
                qr = AMBESSA_Q2_RANGE if ch.ambessa_q2_window > 0.0 else AMBESSA_Q1_RANGE
                return qr, AMBESSA_E_RANGE, AMBESSA_Q1_RANGE - 0.008
            if ch.champion_key == "KSante":
                return KSANTE_Q_RANGE, KSANTE_E_RANGE, KSANTE_Q_RANGE - 0.008
            if ch.champion_key == "Aatrox":
                q_r = (AATROX_Q1_RANGE, AATROX_Q2_RANGE, AATROX_Q3_RANGE)[max(0, min(2, ch.aatrox_q_stage))]
                stand = (0.045, 0.038, 0.016)[max(0, min(2, ch.aatrox_q_stage))]
                return q_r, q_r + AATROX_E_DASH, stand
            if ch.champion_key == "Teemo":
                return TEEMO_Q_RANGE, TEEMO_AA_RANGE, TEEMO_AA_RANGE * 0.88
            if ch.champion_key == "Camille":
                e_r = CAMILLE_E2_CHAMP_RANGE if ch.camille_e_wall_rem > 0.0 else CAMILLE_E1_RANGE
                return CAMILLE_Q_RANGE, e_r, MELEE_RANGE * 0.9
            if ch.champion_key == "Darius":
                return DARIUS_Q_OUTER_RANGE, DARIUS_E_RANGE, (DARIUS_Q_INNER_RANGE + DARIUS_Q_OUTER_RANGE) * 0.5
            if ch.champion_key == "Fiora":
                return FIORA_Q_DASH + FIORA_Q_STRIKE_RANGE * 0.85, FIORA_E_RANGE, MELEE_RANGE * 0.85
            if ch.champion_key == "Sett":
                return MELEE_RANGE * 1.1, SETT_E_RANGE, MELEE_RANGE * 0.85
            if ch.champion_key == "Mordekaiser":
                return MORDE_Q_RANGE, MORDE_E_RANGE, MELEE_RANGE * 0.90
            return GAREN_Q_RANGE, GAREN_E_RANGE, MELEE_RANGE * 0.9

        if action == Action.POKE_AA:
            if not opp.is_dead:
                cur_d = dist_2d(c.pos, c.lat, opp.pos, opp.lat)
                opt_range = c.aa_range() * 0.88 if c.is_ranged() else MELEE_RANGE * 0.85
                if c.aa_cd <= 0.0:
                    if c.is_ranged() and cur_d < c.aa_range() * 0.72:
                        # Ranged champion kites backward while firing AA
                        kite_pos = max(0.04, min(0.96, opp.pos - fwd * opt_range))
                        _move_toward_2d(kite_pos, c.lat)
                    elif cur_d > opt_range:
                        target_p = opp.pos - fwd * (opt_range * 0.75 if c.is_ranged() else 0.0)
                        if enemy_turret.hp > 0.0 and (opp.hp / max(1.0, opp.max_hp)) > 0.25:
                            target_p = min(target_p, max_safe_under_turret) if c.side == 0 else max(target_p, max_safe_under_turret)
                        _move_toward_2d(target_p, opp.lat)
                    self._perform_aa(c, opp, None, dt)
                else:
                    # Hit-and-run spacing during AA cooldown
                    kite_gap = c.aa_range() * 1.08 if c.is_ranged() else 0.042
                    kite_pos = max(0.04, min(0.96, opp.pos - fwd * kite_gap))
                    kite_lat = max(-0.85, min(0.85, c.lat + (0.28 if c.lat <= opp.lat else -0.28)))
                    _move_toward_2d(kite_pos, kite_lat)
            return

        if action == Action.SIDESTEP:
            if not opp.is_dead:
                # Sharp perpendicular juke to dodge linear skillshots (Aatrox Q1 / Ambessa Q2) while holding spacing
                if abs(c.lat) > 0.65:
                    target_lat = -math.copysign(0.45, c.lat)
                else:
                    lat_dir = -1.0 if opp.lat >= c.lat else 1.0
                    target_lat = max(-0.88, min(0.88, c.lat + 0.70 * lat_dir))
                desired_gap = 0.046 if (opp.e_spin_rem > 0.0 or opp.aatrox_q_stage >= 1 or opp.ambessa_q2_window > 0.0) else 0.036
                cur_d = dist_2d(c.pos, c.lat, opp.pos, opp.lat)
                if cur_d < desired_gap:
                    target_pos = max(0.04, min(0.96, opp.pos - fwd * desired_gap))
                else:
                    target_pos = _clamp_lane_safe(c.pos)
                _move_toward_2d(target_pos, target_lat)
            else:
                _move_toward_2d(lane_wait_pos, 0.0)
            return

        if action == Action.TRADE_Q:
            if not opp.is_dead:
                q_range, _, standoff = _skill_ranges(c)
                cur_d = dist_2d(c.pos, c.lat, opp.pos, opp.lat)
                if c.is_ranged() and cur_d < c.aa_range() * 0.72:
                    _move_toward_2d(max(0.04, min(0.96, opp.pos - fwd * standoff)), c.lat)
                elif cur_d > standoff:
                    _move_toward_2d(opp.pos, opp.lat)
                camille_q_hold = (
                    c.champion_key == "Camille"
                    and c.camille_q2_window_rem > 0.35
                    and c.camille_q2_elapsed < CAMILLE_Q2_CHARGE_TIME
                    and opp.hp > c.total_ad() * 1.4
                )
                if not camille_q_hold and c.q_cd <= 0.0 and dist_2d(c.pos, c.lat, opp.pos, opp.lat) <= q_range:
                    self._cast_q(c, opp)
                self._perform_aa(c, opp, None, dt)
                self._try_cast_ignite(c, opp)
            return

        if action == Action.DEFENSIVE_W:
            # Avoid instantly cancelling Mordekaiser's fresh W shield on the very next AI tick
            if not (c.champion_key == "Mordekaiser" and c.morde_w_recast_rem > 3.2 and c.shield > 0.0):
                self._cast_w(c)
            _move_toward_2d(own_turret.pos + fwd * 0.05, 0.0)
            return

        if action == Action.EXTENDED_E:
            if not opp.is_dead:
                q_range, e_range, standoff = _skill_ranges(c)
                if c.champion_key == "Ambessa":
                    standoff = AMBESSA_E_RANGE - 0.006
                elif c.champion_key == "KSante":
                    standoff = KSANTE_E_RANGE - 0.006
                elif c.champion_key == "Aatrox":
                    standoff = (0.045, 0.038, 0.022)[max(0, min(2, c.aatrox_q_stage))]
                elif c.champion_key == "Teemo":
                    standoff = TEEMO_AA_RANGE * 0.86
                cur_d = dist_2d(c.pos, c.lat, opp.pos, opp.lat)
                if c.is_ranged() and cur_d < c.aa_range() * 0.72:
                    _move_toward_2d(max(0.04, min(0.96, opp.pos - fwd * standoff)), c.lat)
                elif cur_d > standoff:
                    _move_toward_2d(opp.pos, opp.lat)
                if c.champion_key == "Aatrox":
                    d_now = dist_2d(c.pos, c.lat, opp.pos, opp.lat)
                    if c.q_rank > 0 and c.q_cd <= 0.0 and c.e_rank > 0 and c.e_cd <= 0.0 and d_now <= e_range:
                        # Authentic LoL QE: simultaneous Q cast + E dash reposition
                        self._cast_q_aatrox(c, opp, with_e_dash=True)
                    elif c.q_rank > 0 and c.q_cd <= 0.0 and d_now <= q_range:
                        self._cast_q(c, opp)
                    elif c.e_rank > 0 and c.e_cd <= 0.0 and d_now <= e_range:
                        # Standalone E (no simultaneous EQ cancel into Q)
                        self._cast_e(c, opp)
                else:
                    if c.e_cd <= 0.0 and dist_2d(c.pos, c.lat, opp.pos, opp.lat) <= e_range:
                        self._cast_e(c, opp)
                    camille_q_hold = (
                        c.champion_key == "Camille"
                        and c.camille_q2_window_rem > 0.35
                        and c.camille_q2_elapsed < CAMILLE_Q2_CHARGE_TIME
                        and opp.hp > c.total_ad() * 1.4
                    )
                    if not camille_q_hold and c.q_cd <= 0.0 and dist_2d(c.pos, c.lat, opp.pos, opp.lat) <= q_range:
                        self._cast_q(c, opp)
                self._perform_aa(c, opp, wave_enemy, dt)
                self._try_cast_ignite(c, opp)
            elif wave_enemy:
                _move_toward_2d(wave_enemy.pos, wave_enemy.lat)
                self._perform_aa(c, None, wave_enemy, dt)
            return

        if action == Action.ALL_IN_R:
            if not opp.is_dead:
                q_range, e_range, standoff = _skill_ranges(c)
                cur_d = dist_2d(c.pos, c.lat, opp.pos, opp.lat)
                if c.is_ranged():
                    if cur_d < c.aa_range() * 0.68:
                        _move_toward_2d(max(0.04, min(0.96, opp.pos - fwd * standoff)), c.lat)
                    elif cur_d > standoff:
                        _move_toward_2d(opp.pos, opp.lat)
                elif cur_d > MELEE_RANGE * 0.85:
                    _move_toward_2d(opp.pos, opp.lat)
                if c.r_rank > 0 and c.r_cd <= 0.0:
                    self._cast_r(c, opp)
                # Camille is mid-air/untargetable during R leap; defer follow-up skills/AA until landing
                if c.camille_r_untargetable_rem > 0.0:
                    return
                if c.champion_key == "Aatrox":
                    d_now = dist_2d(c.pos, c.lat, opp.pos, opp.lat)
                    if c.q_rank > 0 and c.q_cd <= 0.0 and c.e_rank > 0 and c.e_cd <= 0.0 and d_now <= e_range:
                        # Authentic LoL QE: simultaneous Q cast + E dash reposition
                        self._cast_q_aatrox(c, opp, with_e_dash=True)
                    elif c.q_rank > 0 and c.q_cd <= 0.0 and d_now <= q_range:
                        self._cast_q(c, opp)
                    elif c.e_rank > 0 and c.e_cd <= 0.0 and d_now <= e_range:
                        self._cast_e(c, opp)
                else:
                    camille_q_hold = (
                        c.champion_key == "Camille"
                        and c.camille_q2_window_rem > 0.35
                        and c.camille_q2_elapsed < CAMILLE_Q2_CHARGE_TIME
                        and opp.hp > c.total_ad() * 1.4
                    )
                    if not camille_q_hold and c.q_cd <= 0.0 and dist_2d(c.pos, c.lat, opp.pos, opp.lat) <= q_range:
                        self._cast_q(c, opp)
                    if c.e_cd <= 0.0 and dist_2d(c.pos, c.lat, opp.pos, opp.lat) <= e_range:
                        self._cast_e(c, opp)
                w_reach = (
                    KSANTE_W_RANGE
                    if c.champion_key == "KSante"
                    else (
                        AATROX_W_RANGE
                        if c.champion_key == "Aatrox"
                        else (
                            CAMILLE_W_RANGE
                            if c.champion_key == "Camille"
                            else (
                                FIORA_W_RANGE
                                if c.champion_key == "Fiora"
                                else (SETT_W_RANGE if c.champion_key == "Sett" else e_range)
                            )
                        )
                    )
                )
                morde_keep_shield = (
                    c.champion_key == "Mordekaiser"
                    and c.morde_w_recast_rem > 0.0
                    and c.shield > 0.0
                )
                if (
                    not morde_keep_shield
                    and c.w_cd <= 0.0
                    and (c.champion_key == "Teemo" or dist_2d(c.pos, c.lat, opp.pos, opp.lat) <= w_reach)
                ):
                    self._cast_w(c)
                self._perform_aa(c, opp, None, dt)
                self._try_cast_ignite(c, opp)
            return

    def _damage_turret(self, turret: TurretState, dmg: float, attacker: ChampionState | None) -> float:
        if turret.hp <= 0.0 or dmg <= 0.0:
            return 0.0
        fortification_mult = 0.50 if self.t < 300.0 else 1.0
        bulwark_armor = 40.0 + 40.0 * max(0, 5 - turret.plates_remaining)
        mitigated_dmg = dmg * fortification_mult * (100.0 / (100.0 + bulwark_armor))

        prev_hp = turret.hp
        prev_plates = int(math.ceil(max(0.0, turret.hp) / 1000.0))
        turret.hp = max(0.0, turret.hp - mitigated_dmg)
        actual_dmg = max(0.0, prev_hp - turret.hp)
        new_plates = int(math.ceil(max(0.0, turret.hp) / 1000.0))
        if self.t < 840.0 and new_plates < prev_plates and turret.plates_remaining > 0:
            broken = min(turret.plates_remaining, prev_plates - new_plates)
            turret.plates_remaining -= broken
            plate_recipient = attacker
            if plate_recipient is None:
                opp = self.champs[1 - turret.side]
                if not opp.is_dead and dist_2d(opp.pos, opp.lat, turret.pos, turret.lat) <= 0.12:
                    plate_recipient = opp
            if plate_recipient is not None:
                gold = 125.0 * broken
                plate_recipient.plates_taken += broken
                plate_recipient.current_gold += gold
                plate_recipient.total_gold += gold
                self._log_replay_event({
                    "type": "plate",
                    "side": plate_recipient.side,
                    "turret_side": turret.side,
                    "plates": broken,
                    "pos": round(turret.pos, 4),
                    "lat": round(turret.lat, 3),
                })
        return actual_dmg

    def _step_minions_and_turrets(self, dt: float) -> None:
        # Bush aggro drop check before stepping minions
        for c in self.champs:
            c.in_bush = bush_index(c.pos, c.lat) >= 0
        for c in self.champs:
            if c.is_dead or not c.in_bush:
                continue
            opp = self.champs[1 - c.side]
            opp_b = -1 if opp.is_dead else bush_index(opp.pos, opp.lat)
            c_b = bush_index(c.pos, c.lat)
            if c.attacked_enemy_champ_timer <= 1.2 and c_b >= 0 and opp_b != c_b:
                dropped = False
                for m in self.minions:
                    if m.side != c.side and m.aggro_target == "champ":
                        m.aggro_target = "minion"
                        m.aggro_timer = 0.0
                        dropped = True
                if dropped:
                    self._log_replay_event({
                        "type": "bush_aggro_drop",
                        "side": c.side,
                        "pos": round(c.pos, 4),
                        "lat": round(c.lat, 3),
                    })

        def _move_minion_toward(m: MinionEntity, tx: float, tlat: float, speed_dt: float) -> None:
            dx = tx - m.pos
            dy = (tlat - m.lat) * (LANE_WIDTH_NORM * 0.5)
            d = math.hypot(dx, dy)
            if d <= 1e-6:
                return
            step = min(speed_dt, d)
            m.pos = max(0.05, min(0.95, m.pos + (dx / d) * step))
            lat_step = ((dy / d) * step) / (LANE_WIDTH_NORM * 0.5)
            m.lat = max(-0.55, min(0.55, m.lat + lat_step))

        minion_champ_acquire_range = 0.055
        minion_wave_engage_range = 0.085
        minion_aggro_leash = MINION_AGGRO_RANGE + 0.015

        # Step minions (Mordekaiser Realm of Death isolates both champions from minions & turrets)
        in_death_realm = any(ch.morde_r_rem > 0.0 for ch in self.champs)
        for m in self.minions:
            if m.hp <= 0.0:
                continue
            m.attack_cd = max(0.0, m.attack_cd - dt)
            m.atk = ""
            if m.aggro_timer > 0.0:
                m.aggro_timer = max(0.0, m.aggro_timer - dt)
                if m.aggro_timer <= 0.0:
                    m.aggro_target = "minion"
            elif m.aggro_target == "champ":
                # Passive wave-tank targeting re-evaluates each tick so newly arriving minions pull aggro naturally
                m.aggro_target = "minion"

            enemy_champ = self.champs[1 - m.side]
            enemy_turret = self.turrets[1 - m.side]
            fwd = self._dir_forward(m.side)
            m_cd = 0.85 if m.kind == "melee" else (1.0 if m.kind == "cannon" else 1.45)
            champ_visible = (
                (not in_death_realm)
                and (not enemy_champ.is_dead)
                and enemy_champ.camille_r_untargetable_rem <= 0.0
                and self._can_see(self.champs[m.side], enemy_champ)
            )
            d_champ = dist_2d(m.pos, m.lat, enemy_champ.pos, enemy_champ.lat) if champ_visible else 9.9

            # Priority 1: Active call-for-help aggro onto enemy champion (attack in range, chase within leash)
            if m.aggro_target == "champ":
                if champ_visible and d_champ <= minion_aggro_leash:
                    if d_champ <= m.attack_range + 0.015:
                        if m.attack_cd <= 0.0:
                            dealt = self._deal_damage_to_champ(
                                None,
                                enemy_champ,
                                m.ad,
                                damage_type="physical",
                                from_minion=True,
                            )
                            m.attack_cd = m_cd
                            m.atk = "c"
                            self._log_replay_event({
                                "type": "minion_hit",
                                "uid": m.uid,
                                "side": enemy_champ.side,
                                "dmg": round(dealt or 0.0, 1),
                            })
                    else:
                        _move_minion_toward(m, enemy_champ.pos, enemy_champ.lat, 0.017 * dt)
                    continue
                m.aggro_target = "minion"
                m.aggro_timer = 0.0

            # Nearest enemy minion (2D)
            target_m = min(
                (em for em in self.minions if em.side != m.side and em.hp > 0.0),
                key=lambda em: dist_2d(em.pos, em.lat, m.pos, m.lat),
                default=None,
            )
            d_target_m = dist_2d(target_m.pos, target_m.lat, m.pos, m.lat) if target_m is not None else 9.9
            d_turret = (
                dist_2d(enemy_turret.pos, enemy_turret.lat, m.pos, m.lat)
                if enemy_turret.hp > 0.0
                else 9.9
            )

            # Priority 2: Enemy minion in attack range
            if target_m is not None and d_target_m <= m.attack_range:
                if m.attack_cd <= 0.0:
                    target_m.hp -= m.ad
                    m.attack_cd = m_cd
                    m.atk = f"m{target_m.uid}"
                    if target_m.hp <= 0.0:
                        self._award_minion_death(target_m, killer_side=None)
            # Priority 3: Enemy turret in attack range
            elif enemy_turret.hp > 0.0 and d_turret <= m.attack_range + 0.015:
                if m.attack_cd <= 0.0:
                    self._damage_turret(enemy_turret, m.ad * 0.55, None)
                    m.attack_cd = m_cd
                    m.atk = "t"
            # Priority 4: No enemy minion within wave engagement range -> engage visible enemy champion instead of walking past
            elif (
                champ_visible
                and d_champ <= max(minion_champ_acquire_range, m.attack_range + 0.010)
                and d_target_m > minion_wave_engage_range
            ):
                m.aggro_target = "champ"
                if d_champ <= m.attack_range + 0.010:
                    if m.attack_cd <= 0.0:
                        dealt = self._deal_damage_to_champ(
                            None,
                            enemy_champ,
                            m.ad,
                            damage_type="physical",
                            from_minion=True,
                        )
                        m.attack_cd = m_cd
                        m.atk = "c"
                        self._log_replay_event({
                            "type": "minion_hit",
                            "uid": m.uid,
                            "side": enemy_champ.side,
                            "dmg": round(dealt or 0.0, 1),
                        })
                else:
                    _move_minion_toward(m, enemy_champ.pos, enemy_champ.lat, 0.017 * dt)
            # Priority 5: Move toward nearby enemy minion, otherwise march forward along lane
            elif target_m is not None and d_target_m <= minion_wave_engage_range:
                _move_minion_toward(m, target_m.pos, target_m.lat, 0.017 * dt)
            else:
                m.pos = max(0.05, min(0.95, m.pos + fwd * 0.017 * dt))
                if target_m is not None and d_target_m <= 0.14:
                    lat_diff = target_m.lat - m.lat
                    m.lat = max(-0.55, min(0.55, m.lat + max(-0.25, min(0.25, lat_diff)) * dt * 1.4))

        # Prune dead minions
        self.minions = [m for m in self.minions if m.hp > 0.0]

        # Minion-to-minion unit separation so melee/caster waves fan out naturally and never stack on one spot
        n_minions = len(self.minions)
        if n_minions >= 2:
            half_w = LANE_WIDTH_NORM * 0.5
            inv_half_w = 1.0 / half_w
            for _ in range(2):
                for i in range(n_minions):
                    a = self.minions[i]
                    ra = 0.0075 if a.kind == "cannon" else (0.0062 if a.kind == "melee" else 0.0058)
                    for j in range(i + 1, n_minions):
                        b = self.minions[j]
                        rb = 0.0075 if b.kind == "cannon" else (0.0062 if b.kind == "melee" else 0.0058)
                        min_sep = ra + rb
                        if a.side != b.side:
                            # Opposing minions stop cleanly face-to-face within melee attack range (0.018)
                            min_sep = min(min_sep, 0.011)
                        dx = b.pos - a.pos
                        dy = (b.lat - a.lat) * half_w
                        d = math.hypot(dx, dy)
                        if d < min_sep:
                            if d <= 1e-6:
                                nx = 0.0
                                ny = 1.0 if a.uid < b.uid else -1.0
                            else:
                                nx = dx / d
                                ny = dy / d
                            push = (min_sep - d) * 0.5
                            a.pos = max(0.05, min(0.95, a.pos - nx * push))
                            b.pos = max(0.05, min(0.95, b.pos + nx * push))
                            a.lat = max(-0.55, min(0.55, a.lat - ny * push * inv_half_w))
                            b.lat = max(-0.55, min(0.55, b.lat + ny * push * inv_half_w))

        # Step turrets (LeagueSandbox target priority)
        for turret in self.turrets:
            if turret.hp <= 0.0:
                continue
            turret.attack_cd = max(0.0, turret.attack_cd - dt)
            enemy_champ = self.champs[1 - turret.side]
            in_range_champ = (
                not in_death_realm
                and not enemy_champ.is_dead
                and enemy_champ.camille_r_untargetable_rem <= 0.0
                and dist_2d(enemy_champ.pos, enemy_champ.lat, turret.pos, turret.lat) <= TURRET_RANGE
            )
            in_range_minions = [
                m
                for m in self.minions
                if m.side != turret.side and m.hp > 0.0 and dist_2d(m.pos, m.lat, turret.pos, turret.lat) <= TURRET_RANGE
            ]

            target_is_champ = False
            target_minion: MinionEntity | None = None

            if in_range_champ and enemy_champ.attacked_enemy_champ_timer > 0.0:
                target_is_champ = True
            elif in_range_minions:
                # Cannon -> Melee -> Caster
                prio_order = {"cannon": 0, "melee": 1, "caster": 2}
                target_minion = min(
                    in_range_minions,
                    key=lambda m: (prio_order.get(m.kind, 3), dist_2d(m.pos, m.lat, turret.pos, turret.lat)),
                )
            elif in_range_champ:
                target_is_champ = True

            if not target_is_champ:
                turret.heat_stacks = 0

            if turret.attack_cd <= 0.0 and (target_is_champ or target_minion is not None):
                if target_is_champ:
                    heat_mult = 1.0 + 0.40 * min(3, turret.heat_stacks)
                    dmg = turret.base_ad * heat_mult
                    self._deal_damage_to_champ(
                        None,
                        enemy_champ,
                        dmg,
                        damage_type="physical",
                        from_turret=True,
                    )
                    turret.heat_stacks = min(3, turret.heat_stacks + 1)
                    turret.attack_cd = 1.2
                    self._log_replay_event({
                        "type": "turret_shot",
                        "turret_side": turret.side,
                        "from": turret.pos,
                        "from_lat": turret.lat,
                        "to": round(enemy_champ.pos, 4),
                        "to_lat": round(enemy_champ.lat, 3),
                        "target_champ": True,
                    })
                elif target_minion is not None:
                    # Turret kills cannon in ~8 hits, melee in ~2-3, caster in ~1-2
                    m_dmg = target_minion.max_hp * (
                        0.45 if target_minion.kind == "melee" else (0.70 if target_minion.kind == "caster" else 0.14)
                    )
                    target_minion.hp -= m_dmg
                    if target_minion.hp <= 0.0:
                        self._award_minion_death(target_minion, killer_side=None)
                    turret.attack_cd = 1.2
                    self._log_replay_event({
                        "type": "turret_shot",
                        "turret_side": turret.side,
                        "from": turret.pos,
                        "from_lat": turret.lat,
                        "to": round(target_minion.pos, 4),
                        "to_lat": round(target_minion.lat, 3),
                        "target_champ": False,
                    })

        # Step Teemo Noxious Traps (shrooms)
        if self.traps:
            surviving_traps: list[TrapEntity] = []
            for tr in self.traps:
                tr.rem -= dt
                if tr.rem <= 0.0:
                    continue
                if tr.arm_timer > 0.0:
                    tr.arm_timer = max(0.0, tr.arm_timer - dt)
                    surviving_traps.append(tr)
                    continue
                enemy_c = self.champs[1 - tr.side]
                champ_hit = (
                    not enemy_c.is_dead
                    and dist_2d(enemy_c.pos, enemy_c.lat, tr.pos, tr.lat) <= TEEMO_TRAP_TRIGGER_RANGE
                )
                minion_trigger = any(
                    m.side != tr.side and m.hp > 0.0 and dist_2d(m.pos, m.lat, tr.pos, tr.lat) <= TEEMO_TRAP_TRIGGER_RANGE
                    for m in self.minions
                )
                if champ_hit or minion_trigger:
                    total_shroom_dmg = 200.0 + 125.0 * (tr.rank - 1) + 0.50 * tr.ap
                    if not enemy_c.is_dead and dist_2d(enemy_c.pos, enemy_c.lat, tr.pos, tr.lat) <= 0.030:
                        ten = enemy_c.tenacity_mult()
                        enemy_c.slow_rem = max(enemy_c.slow_rem, 4.0 * ten)
                        shroom_dps = total_shroom_dmg / 4.0
                        enemy_c.teemo_shroom_dot_rem = max(enemy_c.teemo_shroom_dot_rem, 4.0)
                        enemy_c.teemo_shroom_dps = max(enemy_c.teemo_shroom_dps, shroom_dps)
                        if self.champs[tr.side].has_item(6653):
                            enemy_c.liandry_dot_rem = max(enemy_c.liandry_dot_rem, 3.0)
                    for m in self.minions:
                        if m.side != tr.side and m.hp > 0.0 and dist_2d(m.pos, m.lat, tr.pos, tr.lat) <= 0.030:
                            m.hp -= total_shroom_dmg * 0.70
                            if m.hp <= 0.0:
                                self._award_minion_death(m, killer_side=tr.side)
                    self._log_replay_event({
                        "type": "trap_detonate",
                        "side": tr.side,
                        "pos": round(tr.pos, 4),
                        "lat": round(tr.lat, 3),
                        "hit_champ": champ_hit,
                    })
                else:
                    surviving_traps.append(tr)
            self.traps = surviving_traps

        if self.wards:
            surviving_wards: list[WardEntity] = []
            for w in self.wards:
                w.rem -= dt
                if w.rem > 0.0:
                    surviving_wards.append(w)
            self.wards = surviving_wards

        self.minions = [m for m in self.minions if m.hp > 0.0]

    def _step_champ_timers_and_dots(self, c: ChampionState, opp: ChampionState, dt: float) -> None:
        # Passive gold trickles at 2.04g/sec after 1:50
        if self.t >= 110.0:
            c.current_gold += 2.04 * dt
            c.total_gold += 2.04 * dt

        if c.respawn_timer > 0.0:
            c.respawn_timer = max(0.0, c.respawn_timer - dt)
            if c.respawn_timer <= 0.0:
                self._complete_recall_and_shop(c, from_channel=False, record_recall=False)
            return

        c.aa_cd = max(0.0, c.aa_cd - dt)
        if c.aa_cd <= 0.0:
            c.last_aa_target = ""
        c.q_cd = max(0.0, c.q_cd - dt)
        c.w_cd = max(0.0, c.w_cd - dt)
        c.e_cd = max(0.0, c.e_cd - dt)
        c.r_cd = max(0.0, c.r_cd - dt)
        c.flash_cd = max(0.0, c.flash_cd - dt)
        c.ignite_cd = max(0.0, c.ignite_cd - dt)
        c.tp_cd = max(0.0, c.tp_cd - dt)
        c.ward_cd = max(0.0, c.ward_cd - dt)
        c.bush_reveal_rem = max(0.0, c.bush_reveal_rem - dt)

        # Record Fiora Riposte CC parry BEFORE decrementing suppress_rem so short hard CCs (<= dt) are caught
        if c.fiora_w_parry_rem > 0.0 and c.suppress_rem > 0.0:
            c.fiora_w_parried_cc = True
        c.silence_rem = max(0.0, c.silence_rem - dt)
        c.blind_rem = max(0.0, c.blind_rem - dt)
        c.slow_rem = max(0.0, c.slow_rem - dt)
        c.suppress_rem = max(0.0, c.suppress_rem - dt)
        c.garen_q_buff_rem = max(0.0, c.garen_q_buff_rem - dt)
        c.garen_q_ms_rem = max(0.0, c.garen_q_ms_rem - dt)
        c.garen_w_tenacity_rem = max(0.0, c.garen_w_tenacity_rem - dt)
        c.teemo_w_active_rem = max(0.0, c.teemo_w_active_rem - dt)
        c.teemo_passive_as_rem = max(0.0, c.teemo_passive_as_rem - dt)
        if c.champion_key == "Teemo":
            if c.teemo_was_in_bush and not c.in_bush:
                c.teemo_passive_as_rem = 3.0
            c.teemo_was_in_bush = c.in_bush
        c.w_dr_rem = max(0.0, c.w_dr_rem - dt)
        c.armor_shred_rem = max(0.0, c.armor_shred_rem - dt)
        c.cleaver_shred_rem = max(0.0, c.cleaver_shred_rem - dt)
        c.sundered_cd = max(0.0, c.sundered_cd - dt)
        c.eclipse_cd = max(0.0, c.eclipse_cd - dt)
        if c.fon_rem > 0.0:
            c.fon_rem = max(0.0, c.fon_rem - dt)
            if c.fon_rem <= 0.0:
                c.fon_stacks = 0
        c.attacked_enemy_champ_timer = max(0.0, c.attacked_enemy_champ_timer - dt)
        c.dshield_regen_rem = max(0.0, c.dshield_regen_rem - dt)
        c.grievous_rem = max(0.0, c.grievous_rem - dt)
        c.passive_ooc_timer += dt

        if c.conq_rem > 0.0:
            c.conq_rem = max(0.0, c.conq_rem - dt)
            if c.conq_rem <= 0.0:
                c.conq_stacks = 0
        if c.pr_window_rem > 0.0:
            c.pr_window_rem = max(0.0, c.pr_window_rem - dt)
            if c.pr_window_rem <= 0.0:
                c.pr_hits = 0
        c.pr_active_rem = max(0.0, c.pr_active_rem - dt)
        c.pr_cd = max(0.0, c.pr_cd - dt)
        if c.elec_window_rem > 0.0:
            c.elec_window_rem = max(0.0, c.elec_window_rem - dt)
            if c.elec_window_rem <= 0.0:
                c.elec_hits = 0
        c.elec_cd = max(0.0, c.elec_cd - dt)
        c.sw_regen_rem = max(0.0, c.sw_regen_rem - dt)
        c.bp_cd = max(0.0, c.bp_cd - dt)
        if c.bp_active_rem > 0.0:
            c.bp_active_rem = max(0.0, c.bp_active_rem - dt)
            if c.bp_active_rem <= 0.0:
                c.bp_procs_rem = 0
        if c.passive_ooc_timer < 4.5:
            c.grasp_combat_sec = min(4.0, c.grasp_combat_sec + dt)
        else:
            c.grasp_combat_sec = 0.0

        if c.ambessa_q2_window > 0.0:
            c.ambessa_q2_window = max(0.0, c.ambessa_q2_window - dt)
            if c.ambessa_q2_window <= 0.0 and c.q_rank > 0:
                full_cd = c.kit.q_cd[c.q_rank - 1] * c.cdr_mult()
                c.q_cd = max(c.q_cd, max(1.0, full_cd - 3.5))

        if c.ksante_q_window > 0.0:
            c.ksante_q_window = max(0.0, c.ksante_q_window - dt)
            if c.ksante_q_window <= 0.0:
                c.ksante_q_stacks = 0
        c.ksante_mark_rem = max(0.0, c.ksante_mark_rem - dt)
        c.iceborn_cd = max(0.0, c.iceborn_cd - dt)
        if c.ksante_all_out_rem > 0.0:
            c.ksante_all_out_rem = max(0.0, c.ksante_all_out_rem - dt)
            if c.ksante_all_out_rem <= 0.0:
                c.ksante_r_bonus_ad = 0.0
                c.max_hp = c.computed_max_hp()

        c.aatrox_passive_cd = max(0.0, c.aatrox_passive_cd - dt)
        c.aatrox_r_rem = max(0.0, c.aatrox_r_rem - dt)
        if c.aatrox_q_cast_rem > 0.0:
            c.aatrox_q_cast_rem = max(0.0, c.aatrox_q_cast_rem - dt)
            if c.aatrox_q_cast_rem <= 0.0 and not c.is_dead:
                self._resolve_aatrox_q_impact(c, opp)
        if c.aatrox_q_window > 0.0:
            c.aatrox_q_window = max(0.0, c.aatrox_q_window - dt)
            if c.aatrox_q_window <= 0.0 and c.q_rank > 0:
                c.aatrox_q_stage = 0
                full_q_cd = c.kit.q_cd[c.q_rank - 1] * c.cdr_mult()
                elapsed = max(0.0, self.t - c.aatrox_q_cast_start_t)
                c.q_cd = max(c.q_cd, max(1.0, full_q_cd - elapsed))
        w_proj_dt = dt
        if c.aatrox_w_cast_rem > 0.0:
            used_cast = min(dt, c.aatrox_w_cast_rem)
            c.aatrox_w_cast_rem = max(0.0, c.aatrox_w_cast_rem - dt)
            if c.aatrox_w_cast_rem <= 0.0 and not c.is_dead:
                self._launch_aatrox_w_projectile(c)
                w_proj_dt = max(0.0, dt - used_cast)
            else:
                w_proj_dt = 0.0
        if c.aatrox_w_proj_active and w_proj_dt > 0.0:
            self._step_aatrox_w_projectile(c, opp, w_proj_dt)

        if c.aatrox_w_tether_rem > 0.0:
            if opp.is_dead:
                c.aatrox_w_tether_rem = 0.0
            elif not self._is_inside_aatrox_w_box(c, opp.pos, opp.lat):
                # Authentic LoL rule: leaving the rectangular impact zone breaks the chain immediately
                c.aatrox_w_tether_rem = 0.0
                self._log_replay_event({
                    "type": "w_break",
                    "side": c.side,
                    "pos": round(c.pos, 4),
                    "lat": round(c.lat, 3),
                    "anchor_pos": round(c.aatrox_w_anchor_pos, 4),
                    "anchor_lat": round(c.aatrox_w_anchor_lat, 3),
                    "tx": round(opp.pos, 4),
                    "tlat": round(opp.lat, 3),
                })
            else:
                c.aatrox_w_tether_rem = max(0.0, c.aatrox_w_tether_rem - dt)
                if c.aatrox_w_tether_rem <= 0.0:
                    prev_pos, prev_lat = opp.pos, opp.lat
                    # Drag target to center of the impact rectangle (slightly biased toward Aatrox)
                    pull_pos = c.aatrox_w_anchor_pos
                    pull_lat = c.aatrox_w_anchor_lat
                    dx_pull = c.pos - pull_pos
                    dy_pull = (c.lat - pull_lat) * (LANE_WIDTH_NORM * 0.5)
                    d_pull = math.hypot(dx_pull, dy_pull)
                    if d_pull > 1e-4:
                        bias = min(0.008, d_pull * 0.25)
                        pull_pos += (dx_pull / d_pull) * bias
                        pull_lat += ((dy_pull / d_pull) * bias) / (LANE_WIDTH_NORM * 0.5)
                    opp.pos = max(0.04, min(0.96, pull_pos))
                    opp.lat = max(-0.95, min(0.95, pull_lat))
                    opp.in_bush = bush_index(opp.pos, opp.lat) >= 0
                    ten = opp.tenacity_mult()
                    # Aatrox W pull displacement is immune to Tenacity; follow-up slow is reduced
                    opp.suppress_rem = max(opp.suppress_rem, 0.25)
                    opp.slow_rem = max(opp.slow_rem, 0.35 * ten)
                    w_raw = 30.0 + 10.0 * max(0, c.w_rank - 1) + 0.40 * c.total_ad()
                    w_dealt = self._deal_damage_to_champ(c.side, opp, w_raw, damage_type="magic")
                    if w_dealt > 0.0:
                        self._aatrox_vamp_heal(c, w_dealt)
                        c.aatrox_passive_cd = max(0.0, c.aatrox_passive_cd - 2.0)
                    self._log_replay_event({
                        "type": "w_pull",
                        "side": c.side,
                        "pos": round(c.pos, 4),
                        "lat": round(c.lat, 3),
                        "anchor_pos": round(c.aatrox_w_anchor_pos, 4),
                        "anchor_lat": round(c.aatrox_w_anchor_lat, 3),
                        "from": round(prev_pos, 4),
                        "from_lat": round(prev_lat, 3),
                        "to": round(opp.pos, 4),
                        "to_lat": round(opp.lat, 3),
                    })

        if c.w_shield_rem > 0.0:
            c.w_shield_rem = max(0.0, c.w_shield_rem - dt)
            if c.w_shield_rem <= 0.0:
                c.shield = 0.0
                c.w_counter_ready = False

        # Spellblade & Camille timers
        c.spellblade_cd = max(0.0, c.spellblade_cd - dt)
        c.camille_passive_cd = max(0.0, c.camille_passive_cd - dt)
        if c.camille_passive_shield_rem > 0.0:
            c.camille_passive_shield_rem = max(0.0, c.camille_passive_shield_rem - dt)
            if c.camille_passive_shield_rem <= 0.0:
                c.camille_passive_shield = 0.0
                c.camille_passive_shield_type = ""
        c.camille_q_ms_rem = max(0.0, c.camille_q_ms_rem - dt)
        c.camille_e_as_rem = max(0.0, c.camille_e_as_rem - dt)
        c.camille_r_untargetable_rem = max(0.0, c.camille_r_untargetable_rem - dt)
        if c.camille_q1_buff_rem > 0.0:
            c.camille_q1_buff_rem = max(0.0, c.camille_q1_buff_rem - dt)
            if c.camille_q1_buff_rem <= 0.0 and c.q_rank > 0:
                c.q_cd = max(c.q_cd, c.kit.q_cd[c.q_rank - 1] * c.cdr_mult())
        if c.camille_q2_window_rem > 0.0:
            c.camille_q2_elapsed += dt
            c.camille_q2_window_rem = max(0.0, c.camille_q2_window_rem - dt)
            if c.camille_q2_window_rem <= 0.0 and c.camille_q2_buff_rem <= 0.0 and c.q_rank > 0:
                c.camille_q2_elapsed = 0.0
                c.q_cd = max(c.q_cd, c.kit.q_cd[c.q_rank - 1] * c.cdr_mult())
        if c.camille_q2_buff_rem > 0.0:
            c.camille_q2_buff_rem = max(0.0, c.camille_q2_buff_rem - dt)
            if c.camille_q2_buff_rem <= 0.0 and c.q_rank > 0:
                c.camille_q2_window_rem = 0.0
                c.camille_q2_elapsed = 0.0
                c.q_cd = max(c.q_cd, c.kit.q_cd[c.q_rank - 1] * c.cdr_mult())
        if c.camille_w_cast_rem > 0.0:
            c.camille_w_cast_rem = max(0.0, c.camille_w_cast_rem - dt)
            if c.camille_w_cast_rem <= 0.0 and not c.is_dead:
                self._resolve_camille_w_impact(c, opp)
        if c.camille_e_wall_rem > 0.0:
            c.camille_e_wall_rem = max(0.0, c.camille_e_wall_rem - dt)
            if c.camille_e_wall_rem <= 0.0 and c.e_rank > 0:
                c.e_cd = max(c.e_cd, c.kit.e_cd[c.e_rank - 1] * c.cdr_mult())
        if c.camille_r_zone_rem > 0.0:
            c.camille_r_zone_rem = max(0.0, c.camille_r_zone_rem - dt)
            camille_left_zone = (
                dist_2d(c.pos, c.lat, c.camille_r_zone_pos, c.camille_r_zone_lat) > CAMILLE_R_RADIUS + 0.004
            )
            if c.is_dead or opp.is_dead or camille_left_zone:
                c.camille_r_zone_rem = 0.0
            elif c.camille_r_zone_rem > 0.0:
                # Authentic LoL rule: trapped target cannot exit Hextech Ultimatum by any means
                dx_z = opp.pos - c.camille_r_zone_pos
                dy_z = (opp.lat - c.camille_r_zone_lat) * (LANE_WIDTH_NORM * 0.5)
                d_z = math.hypot(dx_z, dy_z)
                if d_z > CAMILLE_R_RADIUS:
                    scale_z = CAMILLE_R_RADIUS / max(1e-6, d_z)
                    opp.pos = max(0.03, min(0.97, c.camille_r_zone_pos + dx_z * scale_z))
                    opp.lat = max(-0.95, min(0.95, c.camille_r_zone_lat + (dy_z * scale_z) / (LANE_WIDTH_NORM * 0.5)))
                    opp.in_bush = bush_index(opp.pos, opp.lat) >= 0

        # Darius timers (Q windup, W buff expiry, R 20s recast window, Noxian Might, Hemorrhage bleed DoT)
        c.darius_noxian_might_rem = max(0.0, c.darius_noxian_might_rem - dt)
        if c.darius_r_reset_rem > 0.0:
            c.darius_r_reset_rem = max(0.0, c.darius_r_reset_rem - dt)
            if c.darius_r_reset_rem <= 0.0:
                c.r_cd = max(c.r_cd, c.darius_r_saved_cd)
                c.darius_r_saved_cd = 0.0
        if c.darius_w_buff_rem > 0.0:
            c.darius_w_buff_rem = max(0.0, c.darius_w_buff_rem - dt)
            if c.darius_w_buff_rem <= 0.0 and c.w_rank > 0:
                c.w_cd = max(c.w_cd, c.kit.w_cd[c.w_rank - 1] * c.cdr_mult())
        if c.darius_q_cast_rem > 0.0:
            c.darius_q_cast_rem = max(0.0, c.darius_q_cast_rem - dt)
            if c.darius_q_cast_rem <= 0.0 and not c.is_dead:
                self._resolve_darius_q_impact(c, opp)
        if c.darius_bleed_rem > 0.0 and c.darius_bleed_stacks > 0:
            c.darius_bleed_rem = max(0.0, c.darius_bleed_rem - dt)
            if opp.champion_key == "Darius" and not c.is_dead:
                # Official LoL Hemorrhage: (13..30 + 30% bonus AD) physical over 5s per stack
                per_stack_dps = ((13.0 + float(opp.level - 1)) + 0.30 * opp.bonus_ad()) / 5.0
                bleed_raw = per_stack_dps * c.darius_bleed_stacks * dt
                self._deal_damage_to_champ(
                    opp.side,
                    c,
                    bleed_raw,
                    damage_type="physical",
                    armor_pen_pct=self._darius_armor_pen(opp),
                    trigger_runes=False,
                    is_dot=True,
                )
            if c.darius_bleed_rem <= 0.0:
                c.darius_bleed_stacks = 0

        # Fiora timers (Passive Vital, W Parry stance & CC parry, E buff, R 4-Vitals & Victory Heal Zone)
        c.fiora_ms_rem = max(0.0, c.fiora_ms_rem - dt)
        if c.fiora_e_buff_rem > 0.0:
            c.fiora_e_buff_rem = max(0.0, c.fiora_e_buff_rem - dt)
            if c.fiora_e_buff_rem <= 0.0 and c.fiora_e_charges > 0:
                c.fiora_e_charges = 0
                if c.e_rank > 0:
                    c.e_cd = max(c.e_cd, c.kit.e_cd[c.e_rank - 1] * c.cdr_mult())
        if c.fiora_w_parry_rem > 0.0:
            if c.suppress_rem > 0.0:
                c.fiora_w_parried_cc = True
            c.suppress_rem = 0.0
            c.silence_rem = 0.0
            c.blind_rem = 0.0
            c.slow_rem = 0.0
            c.fiora_w_parry_rem = max(0.0, c.fiora_w_parry_rem - dt)
            if c.fiora_w_parry_rem <= 0.0 and not c.is_dead:
                self._resolve_fiora_w_thrust(c, opp)
        if c.fiora_r_rem > 0.0:
            c.fiora_r_rem = max(0.0, c.fiora_r_rem - dt)
            if c.fiora_r_rem <= 0.0:
                c.fiora_r_vitals_mask = 0
                c.fiora_r_procced_any = False
        if c.fiora_r_heal_zone_rem > 0.0:
            c.fiora_r_heal_zone_rem = max(0.0, c.fiora_r_heal_zone_rem - dt)
            if not c.is_dead and dist_2d(c.pos, c.lat, c.fiora_r_heal_pos, c.fiora_r_heal_lat) <= FIORA_R_HEAL_RADIUS:
                gw_m = 0.60 if c.grievous_rem > 0.0 else 1.0
                zone_hps = (75.0 + 35.0 * max(0, c.r_rank - 1) + 0.60 * c.bonus_ad()) * gw_m
                c.hp = min(c.max_hp, c.hp + zone_hps * dt)
        if c.champion_key == "Fiora" and not c.is_dead:
            if opp.is_dead:
                c.fiora_vital_dir = -1
                c.fiora_vital_arm_rem = 0.0
                c.fiora_vital_rem = 0.0
            elif c.fiora_r_rem <= 0.0:
                if c.fiora_vital_arm_rem > 0.0:
                    c.fiora_vital_arm_rem = max(0.0, c.fiora_vital_arm_rem - dt)
                if c.fiora_vital_rem > 0.0:
                    c.fiora_vital_rem = max(0.0, c.fiora_vital_rem - dt)
                    if c.fiora_vital_rem <= 0.0:
                        self._spawn_fiora_vital(c, opp, prev_dir=c.fiora_vital_dir)
                elif c.fiora_vital_dir < 0 and dist_2d(c.pos, c.lat, opp.pos, opp.lat) <= 0.22:
                    self._spawn_fiora_vital(c, opp)

        # Sett timers (Pit Grit decay, Right Punch reset, Q buff/MS, W Haymaker windup)
        c.sett_q_ms_rem = max(0.0, c.sett_q_ms_rem - dt)
        if c.sett_punch_reset_rem > 0.0:
            c.sett_punch_reset_rem = max(0.0, c.sett_punch_reset_rem - dt)
            if c.sett_punch_reset_rem <= 0.0:
                c.sett_right_punch = False
        if c.sett_q_buff_rem > 0.0:
            c.sett_q_buff_rem = max(0.0, c.sett_q_buff_rem - dt)
            if c.sett_q_buff_rem <= 0.0 and c.sett_q_charges > 0:
                c.sett_q_charges = 0
                if c.q_rank > 0:
                    c.q_cd = max(c.q_cd, c.kit.q_cd[c.q_rank - 1] * c.cdr_mult())
        if c.sett_w_cast_rem > 0.0:
            c.sett_w_cast_rem = max(0.0, c.sett_w_cast_rem - dt)
            if c.sett_w_cast_rem <= 0.0 and not c.is_dead:
                self._resolve_sett_w_impact(c, opp)
        if c.sett_grit_decay_delay > 0.0:
            c.sett_grit_decay_delay = max(0.0, c.sett_grit_decay_delay - dt)
        elif c.sett_grit > 0.0:
            c.sett_grit = max(0.0, c.sett_grit - (c.max_hp * 0.50) * 0.30 * dt)

        # Mordekaiser timers (P Darkness Rise aura, Q/E delays, W shield/decay, R Realm & stolen stats)
        if c.morde_q_cast_rem > 0.0:
            c.morde_q_cast_rem = max(0.0, c.morde_q_cast_rem - dt)
            if c.morde_q_cast_rem <= 0.0 and not c.is_dead:
                self._resolve_morde_q_impact(c, opp)
        if c.morde_e_cast_rem > 0.0:
            c.morde_e_cast_rem = max(0.0, c.morde_e_cast_rem - dt)
            if c.morde_e_cast_rem <= 0.0 and not c.is_dead:
                self._resolve_morde_e_impact(c, opp)
        if c.morde_p_stack_rem > 0.0:
            c.morde_p_stack_rem = max(0.0, c.morde_p_stack_rem - dt)
            if c.morde_p_stack_rem <= 0.0:
                c.morde_p_stacks = 0
        if c.morde_p_active_rem > 0.0:
            c.morde_p_active_rem = max(0.0, c.morde_p_active_rem - dt)
            if not c.is_dead:
                pct_max = 0.01 + 0.04 * (min(18, max(1, c.level)) - 1) / 17.0
                base_dps = 5.0 + 0.30 * c.total_ap()
                if not opp.is_dead and dist_2d(c.pos, c.lat, opp.pos, opp.lat) <= MORDE_P_RADIUS:
                    aura_dmg = (base_dps + pct_max * opp.max_hp) * dt
                    aura_dealt = self._deal_damage_to_champ(
                        c.side,
                        opp,
                        aura_dmg,
                        damage_type="magic",
                        trigger_runes=False,
                        apply_item_procs=True,
                        is_dot=True,
                    )
                    if aura_dealt > 0.0:
                        c.morde_p_active_rem = max(c.morde_p_active_rem, 4.0)
                if c.morde_r_rem <= 0.0:
                    for m in self.minions:
                        if m.side != c.side and m.hp > 0.0 and dist_2d(c.pos, c.lat, m.pos, m.lat) <= MORDE_P_RADIUS:
                            m.hp -= base_dps * dt
                            if m.hp <= 0.0:
                                self._award_minion_death(m, killer_side=c.side)
        if c.morde_w_recast_rem > 0.0:
            c.morde_w_recast_rem = max(0.0, c.morde_w_recast_rem - dt)
            if c.morde_w_recast_rem <= 0.0 or c.shield <= 0.0:
                c.morde_w_recast_rem = 0.0
                if c.w_rank > 0 and c.w_cd <= 0.0:
                    c.w_cd = c.kit.w_cd[c.w_rank - 1] * c.cdr_mult()
        if c.morde_w_decay_delay > 0.0:
            c.morde_w_decay_delay = max(0.0, c.morde_w_decay_delay - dt)
        elif c.morde_w_store > 0.0:
            c.morde_w_store = max(0.0, c.morde_w_store - c.max_hp * 0.008 * dt)
        if c.morde_r_rem > 0.0:
            c.morde_r_rem = max(0.0, c.morde_r_rem - dt)
            if c.is_dead or opp.is_dead:
                c.morde_r_rem = 0.0
            elif c.morde_r_rem > 0.0:
                half_w = LANE_WIDTH_NORM * 0.5
                for unit in (c, opp):
                    dx_r = unit.pos - c.morde_r_center_pos
                    dy_r = (unit.lat - c.morde_r_center_lat) * half_w
                    d_r = math.hypot(dx_r, dy_r)
                    if d_r > MORDE_R_RADIUS:
                        sc_r = MORDE_R_RADIUS / max(1e-6, d_r)
                        unit.pos = max(0.03, min(0.97, c.morde_r_center_pos + dx_r * sc_r))
                        unit.lat = max(-0.95, min(0.95, c.morde_r_center_lat + (dy_r * sc_r) / half_w))
        if c.morde_r_stat_rem > 0.0:
            c.morde_r_stat_rem = max(0.0, c.morde_r_stat_rem - dt)
            if c.morde_r_stat_rem <= 0.0:
                c.morde_stolen_hp = 0.0
                c.morde_stolen_ad = 0.0
                c.morde_stolen_ap = 0.0
                c.morde_stolen_armor = 0.0
                c.morde_stolen_mr = 0.0
                c.max_hp = c.computed_max_hp()
                c.hp = min(c.hp, c.max_hp)
        if c.morde_r_debuff_rem > 0.0:
            c.morde_r_debuff_rem = max(0.0, c.morde_r_debuff_rem - dt)
            if c.morde_r_debuff_rem <= 0.0:
                c.morde_lost_hp = 0.0
                c.morde_lost_ad = 0.0
                c.morde_lost_ap = 0.0
                c.morde_lost_armor = 0.0
                c.morde_lost_mr = 0.0
                c.max_hp = c.computed_max_hp()

        # Recall / TP channels
        if c.recall_channel > 0.0:
            c.recall_channel = max(0.0, c.recall_channel - dt)
            if c.recall_channel <= 0.0:
                self._complete_recall_and_shop(c)
        if c.tp_channel > 0.0:
            c.tp_channel = max(0.0, c.tp_channel - dt)
            if c.tp_channel <= 0.0:
                c.pos = BLUE_TURRET_POS if c.side == 0 else RED_TURRET_POS
                c.lat = 0.0
                c.in_bush = False
                c.facing = 0.0 if c.side == 0 else math.pi

        # Garen E spin ticks every sub-tick
        if c.e_spin_rem > 0.0:
            prev_spin = c.e_spin_rem
            c.e_spin_rem = max(0.0, c.e_spin_rem - dt)
            tick_raw = (3.5 + 3.5 * max(0, c.e_rank - 1) + (0.32 + 0.02 * max(0, c.e_rank - 1)) * c.total_ad()) * (dt / 0.5)
            spin_hit_tick = (int(prev_spin / 0.4) != int(c.e_spin_rem / 0.4)) or c.e_spin_rem <= 0.0
            if not opp.is_dead and dist_2d(c.pos, c.lat, opp.pos, opp.lat) <= GAREN_E_RANGE:
                count_3hit = spin_hit_tick and (not c.garen_e_pr_credited)
                e_dealt = self._deal_damage_to_champ(
                    c.side,
                    opp,
                    tick_raw,
                    damage_type="physical",
                    trigger_runes=spin_hit_tick,
                    count_for_3hit=count_3hit,
                )
                hit_connected = opp.camille_r_untargetable_rem <= 0.0 and not (
                    opp.champion_key == "Fiora" and opp.fiora_w_parry_rem > 0.0
                )
                if spin_hit_tick and (e_dealt > 0.0 or hit_connected):
                    c.garen_e_pr_credited = True
                    c.garen_e_hits += 1
                    if c.garen_e_hits >= 6:
                        opp.armor_shred_rem = max(opp.armor_shred_rem, 6.0)
            for m in self.minions:
                if m.side != c.side and m.hp > 0.0 and dist_2d(m.pos, m.lat, c.pos, c.lat) <= GAREN_E_RANGE:
                    m.hp -= tick_raw * 0.90
                    if m.hp <= 0.0:
                        self._award_minion_death(m, killer_side=c.side)

        # Ignite DoT
        if c.ignite_dot_rem > 0.0:
            c.ignite_dot_rem = max(0.0, c.ignite_dot_rem - dt)
            self._deal_damage_to_champ(opp.side, c, c.ignite_dps * dt, damage_type="true", is_dot=True)

        # Teemo Toxic Shot (E) Magic Poison DoT (independent from Noxious Trap R poison)
        if c.poison_dot_rem > 0.0:
            c.poison_dot_rem = max(0.0, c.poison_dot_rem - dt)
            self._deal_damage_to_champ(opp.side, c, c.poison_dps * dt, damage_type="magic", trigger_runes=False, is_dot=True)
            if c.poison_dot_rem <= 0.0:
                c.poison_dps = 0.0

        # Teemo Noxious Trap (R) Magic Poison DoT (stacks independently alongside E poison)
        if c.teemo_shroom_dot_rem > 0.0:
            c.teemo_shroom_dot_rem = max(0.0, c.teemo_shroom_dot_rem - dt)
            self._deal_damage_to_champ(opp.side, c, c.teemo_shroom_dps * dt, damage_type="magic", trigger_runes=False, is_dot=True)
            if c.teemo_shroom_dot_rem <= 0.0:
                c.teemo_shroom_dps = 0.0

        # Liandry's Torment %maxHP magic burn DoT
        if c.liandry_dot_rem > 0.0:
            c.liandry_dot_rem = max(0.0, c.liandry_dot_rem - dt)
            self._deal_damage_to_champ(opp.side, c, 0.02 * c.max_hp * dt, damage_type="magic", trigger_runes=False, is_dot=True)

        # Resource regen (Energy or Mana)
        if c.max_resource > 0.0:
            regen = c.stats.resource_regen_per_sec
            if c.stats.resource_type == "Mana":
                regen += 0.12 * (c.level - 1)
                if c.has_item(1056):  # Doran's Ring passive mana regen
                    regen += 1.25
            c.resource = min(c.max_resource, c.resource + regen * dt)

        # HP regen (base + Spectre's Cowl +100% base regen + fountain + DShield + Garen passive)
        heal_mult = 0.6 if c.grievous_rem > 0.0 else 1.0
        base_hp_regen = lol_stat_at_level(c.stats.hp_regen_5, c.stats.hp_regen_per_level, c.level) / 5.0
        hp_regen_sec = base_hp_regen * (2.0 if c.has_item(3211) else 1.0)
        if c.at_fountain():
            hp_regen_sec += c.max_hp * 0.10
        if c.dshield_regen_rem > 0.0:
            missing_frac = (c.max_hp - c.hp) / max(1.0, c.max_hp)
            hp_regen_sec += 2.5 + 3.0 * missing_frac
        if c.sw_regen_rem > 0.0:
            missing_hp = max(0.0, c.max_hp - c.hp)
            hp_regen_sec += (3.0 + 0.04 * missing_hp) / 10.0
        if c.champion_key == "Garen" and c.passive_ooc_timer >= 8.0:
            # Authentic LoL Perseverance: ~1.5%-4% maxHP / 5s at Lv1-10, scaling up at Lv11
            per_5s = 0.10 if c.level >= 11 else (0.015 + 0.0025 * max(0, c.level - 1))
            hp_regen_sec += c.max_hp * (per_5s / 5.0)
        if c.champion_key == "Sett" and c.hp < c.max_hp:
            # Official LoL Heart of the Half-Beast: +0.15/0.30/0.60/1.20 HP/s per 5% missing HP
            missing_chunks = ((c.max_hp - c.hp) / max(1.0, c.max_hp)) * 20.0
            per_sec = 1.20 if c.level >= 16 else (0.60 if c.level >= 11 else (0.30 if c.level >= 6 else 0.15))
            hp_regen_sec += missing_chunks * per_sec
        c.hp = min(c.max_hp, c.hp + hp_regen_sec * heal_mult * dt)
