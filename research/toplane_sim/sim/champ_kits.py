from __future__ import annotations

import math

from ..champions import ITEMS
from .constants import (
    AATROX_E_DASH,
    AATROX_Q1_RANGE,
    AATROX_Q2_RANGE,
    AATROX_Q3_CENTER_OFFSET,
    AATROX_Q3_RADIUS,
    AATROX_Q3_RANGE,
    AATROX_Q3_SWEET_RADIUS,
    AATROX_Q_CAST_TIME,
    AATROX_W_BOX_HALF_LEN,
    AATROX_W_BOX_HALF_WIDTH,
    AATROX_W_CAST_TIME,
    AATROX_W_RANGE,
    AATROX_W_SPEED,
    AATROX_W_TETHER_DURATION,
    AATROX_W_WIDTH,
    CAMILLE_E1_RANGE,
    CAMILLE_E2_BASE_RANGE,
    CAMILLE_E2_CHAMP_RANGE,
    CAMILLE_E_WALL_LAT,
    CAMILLE_E_WALL_WINDOW,
    CAMILLE_Q2_CHARGE_TIME,
    CAMILLE_R_RADIUS,
    CAMILLE_R_RANGE,
    CAMILLE_R_UNTARGETABLE,
    CAMILLE_W_CAST_TIME,
    CAMILLE_W_HALF_ANGLE,
    CAMILLE_W_INNER_RANGE,
    CAMILLE_W_RANGE,
    DARIUS_BLEED_DURATION,
    DARIUS_E_HALF_ANGLE,
    DARIUS_E_RANGE,
    DARIUS_NOXIAN_MIGHT_DURATION,
    DARIUS_Q_CAST_TIME,
    DARIUS_Q_INNER_RANGE,
    DARIUS_Q_OUTER_RANGE,
    DARIUS_R_RANGE,
    FIORA_Q_DASH,
    FIORA_Q_STRIKE_RANGE,
    FIORA_R_DURATION,
    FIORA_R_HEAL_RADIUS,
    FIORA_R_RANGE,
    FIORA_VITAL_ANGLE,
    FIORA_VITAL_DURATION,
    FIORA_W_CAST_TIME,
    FIORA_W_RANGE,
    KSANTE_Q_RANGE,
    LANE_WIDTH_NORM,
    MELEE_RANGE,
    MORDE_E_DELAY,
    MORDE_E_HALF_WIDTH,
    MORDE_E_PULL,
    MORDE_E_RANGE,
    MORDE_P_RADIUS,
    MORDE_Q_CAST_TIME,
    MORDE_Q_HALF_WIDTH,
    MORDE_Q_RANGE,
    MORDE_R_DURATION,
    MORDE_R_RADIUS,
    MORDE_R_RANGE,
    R_KSANTE_RANGE,
    SETT_E_HALF_WIDTH,
    SETT_E_RANGE,
    SETT_R_CARRY,
    SETT_R_RANGE,
    SETT_R_SPLASH_RADIUS,
    SETT_W_CAST_TIME,
    SETT_W_HALF_WIDTH,
    SETT_W_RANGE,
    SETT_W_TRUE_HALF_WIDTH,
    TEEMO_Q_RANGE,
    TEEMO_R_RANGE,
)
from .entities import (
    ChampionState,
    TrapEntity,
    bush_index,
    dist_2d,
)


class ChampionKitsMixin:
    """Dedicated skill kits for K'Sante, Aatrox, and Teemo."""

    def _ksante_dash(self, c: ChampionState, opp: ChampionState, step_dist: float, *, defensive: bool = False) -> None:
        if c.is_dead or c.suppress_rem > 0.0:
            return
        fwd = self._dir_forward(c.side)
        old_pos, old_lat = c.pos, c.lat
        lat_sign = -1.0 if opp.lat >= c.lat else 1.0
        if defensive or opp.e_spin_rem > 0.0:
            c.pos = max(0.03, min(0.97, c.pos - step_dist * fwd))
            c.lat = max(-0.90, min(0.90, c.lat + 0.30 * lat_sign))
        elif not opp.is_dead:
            dx = opp.pos - c.pos
            dy = (opp.lat - c.lat) * (LANE_WIDTH_NORM * 0.5)
            d = math.hypot(dx, dy)
            if d > 1e-6:
                mv = min(step_dist, max(0.0, d - MELEE_RANGE * 0.7))
                c.pos = max(0.03, min(0.97, c.pos + (dx / d) * mv))
                c.lat = max(-0.90, min(0.90, c.lat + ((dy / d) * mv) / (LANE_WIDTH_NORM * 0.5)))
        c.in_bush = bush_index(c.pos, c.lat) >= 0
        if not opp.is_dead:
            self._face_target(c, opp.pos, opp.lat)
        self._log_replay_event({
            "type": "dash",
            "side": c.side,
            "from": round(old_pos, 4),
            "from_lat": round(old_lat, 3),
            "to": round(c.pos, 4),
            "to_lat": round(c.lat, 3),
        })

    def _cast_q_ksante(self, c: ChampionState, opp: ChampionState) -> None:
        if c.resource < c.kit.q_cost:
            return
        c.resource -= c.kit.q_cost
        # Official LoL: Ntofo Strikes CD scales with bonus Armor + bonus MR (unaffected by AH)
        res_bonus = c.bonus_armor() + c.bonus_mr()
        base_cd = max(1.75, c.kit.q_cd[c.q_rank - 1] - 0.01 * res_bonus)
        c.q_cd = base_cd * (0.65 if c.ksante_all_out_rem > 0.0 else 1.0)
        is_q3 = c.ksante_q_stacks >= 2

        dist = dist_2d(c.pos, c.lat, opp.pos, opp.lat)
        if not opp.is_dead:
            self._face_target(c, opp.pos, opp.lat)

        hit = False
        minion_hit = False
        if not opp.is_dead and dist <= (KSANTE_Q_RANGE + (0.010 if is_q3 else 0.0)):
            hit = True
            raw = 50.0 + 25.0 * (c.q_rank - 1) + 0.35 * c.total_ad() + 0.30 * (c.bonus_armor() + c.bonus_mr())
            dealt = self._deal_damage_to_champ(
                c.side,
                opp,
                raw,
                damage_type="physical",
                armor_pen_pct=0.20 if c.ksante_all_out_rem > 0.0 else 0.0,
            )
            if c.ksante_all_out_rem > 0.0 and dealt > 0.0:
                gw_m = 0.60 if c.grievous_rem > 0.0 else 1.0
                c.hp = min(c.max_hp, c.hp + dealt * 0.10 * gw_m)
            if dealt > 0.0:
                c.ksante_mark_rem = 4.0
                if c.ksante_all_out_rem <= 0.0:
                    ten = opp.tenacity_mult()
                    opp.slow_rem = max(opp.slow_rem, 0.6 * ten)
                if is_q3:
                    # Airborne/knockup is immune to Tenacity in LoL
                    opp.suppress_rem = max(opp.suppress_rem, 0.45)
                    dx = c.pos - opp.pos
                    if abs(dx) > 1e-4:
                        opp.pos = max(0.03, min(0.97, opp.pos + math.copysign(min(0.010, abs(dx)), dx)))

        minion_dmg = 55.0 + 20.0 * (c.q_rank - 1) + 0.25 * (c.bonus_armor() + c.bonus_mr())
        for m in self.minions:
            if m.side != c.side and m.hp > 0.0 and dist_2d(m.pos, m.lat, c.pos, c.lat) <= KSANTE_Q_RANGE:
                minion_hit = True
                m.hp -= minion_dmg
                if m.hp <= 0.0:
                    self._award_minion_death(m, killer_side=c.side)

        if is_q3:
            c.ksante_q_stacks = 0
            c.ksante_q_window = 0.0
        elif hit or minion_hit:
            c.ksante_q_stacks += 1
            c.ksante_q_window = 6.0

        self._log_replay_event({
            "type": "cast",
            "side": c.side,
            "skill": "Q3" if is_q3 else "Q",
            "pos": round(c.pos, 4),
            "lat": round(c.lat, 3),
            "tx": round(opp.pos, 4),
            "tlat": round(opp.lat, 3),
            "hit": hit,
            **({"knockup": 0.45} if (is_q3 and hit) else {}),
        })

    def _cast_w_ksante(self, c: ChampionState, opp: ChampionState) -> None:
        c.w_dr_rem = 1.0
        defensive = (c.hp / max(1.0, c.max_hp)) < 0.35 or opp.e_spin_rem > 0.0
        self._ksante_dash(c, opp, 0.014, defensive=defensive)
        hit = False
        if not defensive and not opp.is_dead and dist_2d(c.pos, c.lat, opp.pos, opp.lat) <= 0.036:
            hit = True
            all_out = c.ksante_all_out_rem > 0.0
            raw = (
                40.0
                + 20.0 * (c.w_rank - 1)
                + 0.40 * (c.bonus_armor() + c.bonus_mr())
                + (0.50 * c.bonus_ad() if all_out else 0.0)
                + (0.08 if all_out else 0.05) * opp.max_hp
            )
            dealt = self._deal_damage_to_champ(
                c.side,
                opp,
                raw,
                damage_type="true" if all_out else "physical",
                armor_pen_pct=0.20 if all_out else 0.0,
            )
            if all_out and dealt > 0.0:
                gw_m = 0.60 if c.grievous_rem > 0.0 else 1.0
                c.hp = min(c.max_hp, c.hp + dealt * 0.10 * gw_m)
            if dealt > 0.0:
                c.ksante_mark_rem = 4.0
                # Knockback/airborne is immune to Tenacity in LoL
                opp.suppress_rem = max(opp.suppress_rem, 0.50)
        self._log_replay_event({
            "type": "cast",
            "side": c.side,
            "skill": "W",
            "pos": round(c.pos, 4),
            "lat": round(c.lat, 3),
            "hit": hit,
            **({"knockup": 0.50} if hit else {}),
        })

    def _cast_e_ksante(self, c: ChampionState, opp: ChampionState) -> None:
        c.w_shield_rem = 2.0
        c.shield = max(c.shield, 50.0 + 30.0 * (c.e_rank - 1) + 0.08 * c.bonus_hp())
        defensive = (c.hp / max(1.0, c.max_hp)) < 0.45 or opp.e_spin_rem > 0.0
        self._ksante_dash(c, opp, 0.018, defensive=defensive)
        self._log_replay_event({
            "type": "cast",
            "side": c.side,
            "skill": "E",
            "pos": round(c.pos, 4),
            "lat": round(c.lat, 3),
        })

    def _cast_r_ksante(self, c: ChampionState, opp: ChampionState) -> None:
        if (
            c.resource < c.kit.r_cost
            or dist_2d(c.pos, c.lat, opp.pos, opp.lat) > R_KSANTE_RANGE
            or not self._can_see(c, opp)
        ):
            return
        self._face_target(c, opp.pos, opp.lat)
        c.resource -= c.kit.r_cost
        c.r_cd = c.kit.r_cd[c.r_rank - 1] * c.cdr_mult()
        res_pool = c.bonus_armor() + c.bonus_mr()
        c.ksante_all_out_rem = 12.0
        c.ksante_r_bonus_ad = 12.0 * c.r_rank + 0.35 * res_pool
        c.max_hp = c.computed_max_hp()
        c.hp = min(c.hp, c.max_hp)
        c.w_cd = 0.0  # Official LoL: All Out refreshes Path Maker (W)
        c.ksante_mark_rem = 4.0

        from_pos, from_lat = c.pos, c.lat
        fwd = self._dir_forward(c.side)
        opp.pos = max(0.05, min(0.95, opp.pos + 0.025 * fwd))
        c.pos = max(0.04, min(0.96, opp.pos - 0.012 * fwd))
        c.lat = opp.lat
        c.in_bush = bush_index(c.pos, c.lat) >= 0
        opp.suppress_rem = max(opp.suppress_rem, 0.50)

        raw = 80.0 + 40.0 * (c.r_rank - 1) + 0.65 * c.total_ad()
        dealt = self._deal_damage_to_champ(
            c.side,
            opp,
            raw,
            damage_type="physical",
            armor_pen_pct=0.20,
            is_targeted=True,
        )
        if dealt > 0.0:
            gw_m = 0.60 if c.grievous_rem > 0.0 else 1.0
            c.hp = min(c.max_hp, c.hp + dealt * 0.10 * gw_m)
        self._try_cast_ignite(c, opp)
        self._log_replay_event({
            "type": "cast",
            "side": c.side,
            "skill": "R",
            "pos": round(from_pos, 4),
            "lat": round(from_lat, 3),
            "tx": round(c.pos, 4),
            "tlat": round(c.lat, 3),
            "hit": True,
        })

    def _aatrox_vamp_heal(self, c: ChampionState, dealt: float) -> None:
        if c.champion_key != "Aatrox" or c.e_rank <= 0 or dealt <= 0.0:
            return
        vamp_pct = 0.16 + 0.02 * (c.e_rank - 1)
        r_mult = (1.25 + 0.10 * max(0, c.r_rank - 1)) if c.aatrox_r_rem > 0.0 else 1.0
        gw_mult = 0.60 if c.grievous_rem > 0.0 else 1.0
        c.hp = min(c.max_hp, c.hp + dealt * vamp_pct * r_mult * gw_mult)

    def _start_aatrox_q_cast(
        self,
        c: ChampionState,
        opp: ChampionState,
        *,
        facing: float | None = None,
        with_e_dash: bool = False,
    ) -> bool:
        """Begin Aatrox Q1/Q2/Q3 0.6s windup (telegraph + self-root; E dash allowed during cast)."""
        if c.q_rank <= 0 or c.q_cd > 0.0 or c.silence_rem > 0.0 or c.aatrox_q_cast_rem > 0.0:
            return False
        stage = max(0, min(2, c.aatrox_q_stage))
        q_ranges = (AATROX_Q1_RANGE, AATROX_Q2_RANGE, AATROX_Q3_RANGE)
        sweet_mins = (0.036, 0.028, 0.0)
        sweet_maxs = (AATROX_Q1_RANGE, AATROX_Q2_RANGE, AATROX_Q3_SWEET_RADIUS)
        q_range = q_ranges[stage]

        if stage == 0:
            c.aatrox_q_cast_start_t = self.t
        if stage < 2:
            c.aatrox_q_stage = stage + 1
            c.aatrox_q_window = 4.0 + AATROX_Q_CAST_TIME
            c.q_cd = 0.85 + AATROX_Q_CAST_TIME
        else:
            c.aatrox_q_stage = 0
            c.aatrox_q_window = 0.0
            c.q_cd = c.kit.q_cd[c.q_rank - 1] * c.cdr_mult() + AATROX_Q_CAST_TIME

        if facing is not None:
            c.facing = facing
        elif not opp.is_dead:
            ref_pos, ref_lat = opp.pos, opp.lat
            if stage == 0 and not with_e_dash and getattr(self, "_subtick_start_pos", None):
                ref_pos, ref_lat = self._subtick_start_pos[1 - c.side]
            self._face_target(c, ref_pos, ref_lat)

        # Authentic LoL QE: E dash triggers *during* Q windup to reposition the Q sweet-spot
        # while locking the Q swing direction.
        qe_used = False
        e_from_pos, e_from_lat = c.pos, c.lat
        if (
            with_e_dash
            and c.e_rank > 0
            and c.e_cd <= 0.0
            and c.resource >= c.kit.e_cost
            and not opp.is_dead
        ):
            qe_used = True
            c.resource -= c.kit.e_cost
            c.e_cd = c.kit.e_cd[c.e_rank - 1] * c.cdr_mult()
            dx = opp.pos - c.pos
            dy = (opp.lat - c.lat) * (LANE_WIDTH_NORM * 0.5)
            d_pre = math.hypot(dx, dy)
            target_dist = (0.045, 0.038, 0.015)[stage]
            step = max(-AATROX_E_DASH, min(AATROX_E_DASH, d_pre - target_dist))
            if d_pre > 1e-5:
                c.pos = max(0.04, min(0.96, c.pos + (dx / d_pre) * step))
                lat_step = max(-0.45, min(0.45, (opp.lat - c.lat) * 0.65))
                c.lat = max(-0.95, min(0.95, c.lat + lat_step))
            c.in_bush = bush_index(c.pos, c.lat) >= 0
            if facing is None:
                self._face_target(c, opp.pos, opp.lat)

        c.aatrox_q_cast_rem = AATROX_Q_CAST_TIME
        c.aatrox_q_cast_stage = stage
        c.aatrox_q_cast_facing = c.facing
        c.aatrox_q_cast_qe = qe_used

        windup_ev: dict[str, object] = {
            "type": "cast_windup",
            "side": c.side,
            "skill": ("Q1", "Q2", "Q3")[stage],
            "cast_time": AATROX_Q_CAST_TIME,
            "pos": round(c.pos, 4),
            "lat": round(c.lat, 3),
            "facing": round(c.aatrox_q_cast_facing, 3),
            "q_range": q_range,
            "sweet_min": sweet_mins[stage],
            "sweet_max": sweet_maxs[stage],
            "qe_combo": qe_used,
        }
        if stage == 2:
            windup_ev["q_center_offset"] = AATROX_Q3_CENTER_OFFSET
            windup_ev["q_radius"] = AATROX_Q3_RADIUS
        self._log_replay_event(windup_ev)

        if qe_used:
            self._log_replay_event({
                "type": "dash",
                "side": c.side,
                "from": round(e_from_pos, 4),
                "from_lat": round(e_from_lat, 3),
                "to": round(c.pos, 4),
                "to_lat": round(c.lat, 3),
            })
            self._log_replay_event({
                "type": "cast",
                "side": c.side,
                "skill": "E",
                "pos": round(c.pos, 4),
                "lat": round(c.lat, 3),
                "qe_combo": True,
            })
        return True

    def _resolve_aatrox_q_impact(self, c: ChampionState, opp: ChampionState) -> None:
        """Resolve Aatrox Q1/Q2/Q3 hit & sweet-spot geometry when the 0.6s windup finishes."""
        stage = max(0, min(2, c.aatrox_q_cast_stage))
        facing = c.aatrox_q_cast_facing
        qe_used = c.aatrox_q_cast_qe
        c.aatrox_q_cast_rem = 0.0
        c.aatrox_q_cast_qe = False
        c.facing = facing

        q_ranges = (AATROX_Q1_RANGE, AATROX_Q2_RANGE, AATROX_Q3_RANGE)
        sweet_mins = (0.036, 0.028, 0.0)
        sweet_maxs = (AATROX_Q1_RANGE, AATROX_Q2_RANGE, AATROX_Q3_SWEET_RADIUS)
        stage_mults = (1.0, 1.25, 1.50)
        q_range = q_ranges[stage]
        stage_mult = stage_mults[stage]
        cos_f = math.cos(facing)
        sin_f = math.sin(facing)

        q3_cx = c.pos + cos_f * AATROX_Q3_CENTER_OFFSET
        q3_clat = c.lat + (sin_f * AATROX_Q3_CENTER_OFFSET) / (LANE_WIDTH_NORM * 0.5)

        def _check_point(tx: float, tlat: float) -> tuple[bool, bool]:
            if stage == 2:
                d_q3 = dist_2d(q3_cx, q3_clat, tx, tlat)
                return d_q3 <= AATROX_Q3_RADIUS, d_q3 <= AATROX_Q3_SWEET_RADIUS
            dx = tx - c.pos
            dy = (tlat - c.lat) * (LANE_WIDTH_NORM * 0.5)
            d = math.hypot(dx, dy)
            fwd_proj = dx * cos_f + dy * sin_f
            perp_dist = abs(-dx * sin_f + dy * cos_f)
            if stage == 0:
                in_h = (-0.004 <= fwd_proj <= q_range) and (perp_dist <= 0.015)
                return in_h, in_h and (sweet_mins[0] <= fwd_proj <= sweet_maxs[0])
            # Q2 wide fan (±0.92 rad)
            ang = abs(math.atan2(-dx * sin_f + dy * cos_f, fwd_proj))
            in_h = (d <= q_range) and (ang <= 0.92 or d <= 0.012)
            return in_h, in_h and (sweet_mins[1] <= d <= sweet_maxs[1])

        base_dmg = (10.0 + 15.0 * (c.q_rank - 1)) + (0.60 + 0.05 * (c.q_rank - 1)) * c.total_ad()
        hit = False
        sweet_spot = False
        if not opp.is_dead:
            in_hit, is_sweet = _check_point(opp.pos, opp.lat)
            if in_hit:
                hit = True
                sweet_spot = is_sweet
                raw = base_dmg * stage_mult * (1.50 if sweet_spot else 1.0)
                dealt = self._deal_damage_to_champ(c.side, opp, raw, damage_type="physical")
                self._aatrox_vamp_heal(c, dealt)
                self._apply_eclipse_proc(c, opp)
                c.aatrox_passive_cd = max(0.0, c.aatrox_passive_cd - (4.0 if sweet_spot else 2.0))
                if sweet_spot:
                    ten = opp.tenacity_mult()
                    # Aatrox Q sweet-spot knockup is immune to Tenacity; brief follow-up slow is reduced
                    opp.suppress_rem = max(opp.suppress_rem, 0.25)
                    opp.slow_rem = max(opp.slow_rem, 0.35 * ten)

        minion_dmg = 0.55 * base_dmg * stage_mult
        for m in self.minions:
            if m.side != c.side and m.hp > 0.0:
                m_hit, _ = _check_point(m.pos, m.lat)
                if m_hit:
                    m.hp -= minion_dmg
                    if m.hp <= 0.0:
                        self._award_minion_death(m, killer_side=c.side)

        aim_pos = max(0.03, min(0.97, c.pos + cos_f * q_range))
        aim_lat = max(-0.95, min(0.95, c.lat + (sin_f * q_range) / (LANE_WIDTH_NORM * 0.5)))
        q_ev: dict[str, object] = {
            "type": "cast",
            "side": c.side,
            "skill": ("Q1", "Q2", "Q3")[stage],
            "pos": round(c.pos, 4),
            "lat": round(c.lat, 3),
            "tx": round(opp.pos if hit else aim_pos, 4),
            "tlat": round(opp.lat if hit else aim_lat, 3),
            "facing": round(facing, 3),
            "q_range": q_range,
            "sweet_min": sweet_mins[stage],
            "sweet_max": sweet_maxs[stage],
            "hit": hit,
            "sweet_spot": sweet_spot,
            "qe_combo": qe_used,
        }
        if sweet_spot:
            q_ev["knockup"] = 0.25
        if stage == 2:
            q_ev["q_center_offset"] = AATROX_Q3_CENTER_OFFSET
            q_ev["q_radius"] = AATROX_Q3_RADIUS
        self._log_replay_event(q_ev)

    def _cast_q_aatrox(
        self,
        c: ChampionState,
        opp: ChampionState,
        *,
        with_e_dash: bool = False,
    ) -> None:
        self._start_aatrox_q_cast(c, opp, with_e_dash=with_e_dash)

    def _start_aatrox_w_cast(
        self,
        c: ChampionState,
        opp: ChampionState,
        *,
        facing: float | None = None,
    ) -> None:
        """Begin Aatrox W (Infernal Chains) 0.25s cast windup before launching the chain projectile."""
        if facing is not None:
            c.facing = facing
        elif not opp.is_dead:
            self._face_target(c, opp.pos, opp.lat)
        c.aatrox_w_cast_rem = AATROX_W_CAST_TIME
        c.aatrox_w_cast_facing = c.facing
        aim_pos = max(0.03, min(0.97, c.pos + math.cos(c.facing) * AATROX_W_RANGE))
        aim_lat = max(-0.95, min(0.95, c.lat + (math.sin(c.facing) * AATROX_W_RANGE) / (LANE_WIDTH_NORM * 0.5)))
        self._log_replay_event({
            "type": "cast",
            "side": c.side,
            "skill": "W",
            "phase": "windup",
            "pos": round(c.pos, 4),
            "lat": round(c.lat, 3),
            "tx": round(aim_pos, 4),
            "tlat": round(aim_lat, 3),
            "facing": round(c.facing, 3),
            "w_range": AATROX_W_RANGE,
        })

    def _launch_aatrox_w_projectile(self, c: ChampionState) -> None:
        """Release Aatrox W chain projectile at the end of the 0.25s cast time."""
        c.aatrox_w_cast_rem = 0.0
        c.aatrox_w_proj_active = True
        c.aatrox_w_proj_pos = c.pos
        c.aatrox_w_proj_lat = c.lat
        c.aatrox_w_proj_facing = c.aatrox_w_cast_facing
        c.aatrox_w_proj_traveled = 0.0

    def _is_inside_aatrox_w_box(self, c: ChampionState, pos: float, lat: float) -> bool:
        """Check whether (pos, lat) lies inside Aatrox W's oriented rectangular impact zone."""
        dx = pos - c.aatrox_w_anchor_pos
        dy = (lat - c.aatrox_w_anchor_lat) * (LANE_WIDTH_NORM * 0.5)
        cos_f = math.cos(c.aatrox_w_anchor_facing)
        sin_f = math.sin(c.aatrox_w_anchor_facing)
        fwd = dx * cos_f + dy * sin_f
        side = -dx * sin_f + dy * cos_f
        return abs(fwd) <= AATROX_W_BOX_HALF_LEN and abs(side) <= AATROX_W_BOX_HALF_WIDTH

    def _step_aatrox_w_projectile(self, c: ChampionState, opp: ChampionState, dt: float) -> None:
        """Advance the flying Infernal Chains projectile and resolve first-enemy-hit collision."""
        if not c.aatrox_w_proj_active or dt <= 0.0:
            return
        rem_range = max(0.0, AATROX_W_RANGE - c.aatrox_w_proj_traveled)
        step_dist = min(AATROX_W_SPEED * dt, rem_range)
        cos_f = math.cos(c.aatrox_w_proj_facing)
        sin_f = math.sin(c.aatrox_w_proj_facing)
        p0, l0 = c.aatrox_w_proj_pos, c.aatrox_w_proj_lat

        # Find closest enemy hit along this segment (stops on first enemy unit: champion or minion)
        best_fwd: float | None = None
        best_kind: str | None = None
        best_minion = None

        def _check_segment_hit(tx: float, tlat: float, hit_r: float) -> float | None:
            dx = tx - p0
            dy = (tlat - l0) * (LANE_WIDTH_NORM * 0.5)
            fwd = dx * cos_f + dy * sin_f
            perp = abs(-dx * sin_f + dy * cos_f)
            if -0.004 <= fwd <= step_dist + 0.004 and perp <= hit_r:
                return max(0.0, fwd)
            return None

        if not opp.is_dead:
            champ_fwd = _check_segment_hit(opp.pos, opp.lat, AATROX_W_WIDTH + 0.005)
            if champ_fwd is not None:
                best_fwd = champ_fwd
                best_kind = "champ"

        for m in self.minions:
            if m.side != c.side and m.hp > 0.0:
                m_fwd = _check_segment_hit(m.pos, m.lat, AATROX_W_WIDTH + 0.002)
                if m_fwd is not None and (best_fwd is None or m_fwd < best_fwd):
                    best_fwd = m_fwd
                    best_kind = "minion"
                    best_minion = m

        if best_kind == "champ":
            c.aatrox_w_proj_active = False
            raw = 30.0 + 10.0 * max(0, c.w_rank - 1) + 0.40 * c.total_ad()
            dealt = self._deal_damage_to_champ(c.side, opp, raw, damage_type="magic")
            self._aatrox_vamp_heal(c, dealt)
            self._apply_eclipse_proc(c, opp)
            c.aatrox_passive_cd = max(0.0, c.aatrox_passive_cd - 2.0)
            ten = opp.tenacity_mult()
            opp.slow_rem = max(opp.slow_rem, AATROX_W_TETHER_DURATION * ten)
            c.aatrox_w_tether_rem = AATROX_W_TETHER_DURATION
            c.aatrox_w_anchor_pos = opp.pos
            c.aatrox_w_anchor_lat = opp.lat
            c.aatrox_w_anchor_facing = c.aatrox_w_proj_facing
            self._log_replay_event({
                "type": "w_hit",
                "side": c.side,
                "pos": round(c.pos, 4),
                "lat": round(c.lat, 3),
                "anchor_pos": round(c.aatrox_w_anchor_pos, 4),
                "anchor_lat": round(c.aatrox_w_anchor_lat, 3),
                "anchor_facing": round(c.aatrox_w_anchor_facing, 3),
            })
            return

        if best_kind == "minion" and best_minion is not None:
            c.aatrox_w_proj_active = False
            minion_raw = 2.0 * (30.0 + 10.0 * max(0, c.w_rank - 1) + 0.40 * c.total_ad())
            best_minion.hp -= minion_raw
            if best_minion.hp <= 0.0:
                self._award_minion_death(best_minion, killer_side=c.side)
            self._log_replay_event({
                "type": "w_miss",
                "side": c.side,
                "pos": round(best_minion.pos, 4),
                "lat": round(best_minion.lat, 3),
                "blocked_by": "minion",
            })
            return

        # Advance projectile
        p1 = max(0.02, min(0.98, p0 + cos_f * step_dist))
        l1 = max(-1.05, min(1.05, l0 + (sin_f * step_dist) / (LANE_WIDTH_NORM * 0.5)))
        c.aatrox_w_proj_pos = p1
        c.aatrox_w_proj_lat = l1
        c.aatrox_w_proj_traveled += step_dist
        if c.aatrox_w_proj_traveled >= AATROX_W_RANGE - 1e-6:
            c.aatrox_w_proj_active = False
            self._log_replay_event({
                "type": "w_miss",
                "side": c.side,
                "pos": round(p1, 4),
                "lat": round(l1, 3),
            })

    def _cast_w_aatrox(self, c: ChampionState, opp: ChampionState) -> None:
        self._start_aatrox_w_cast(c, opp)

    def _cast_e_aatrox(self, c: ChampionState, opp: ChampionState) -> None:
        aa_reset = c.aa_cd > 0.05
        c.aa_cd = 0.0
        # Authentic LoL EQ rule: standalone E dash locks Q until the dash completes (~0.25s)
        c.q_cd = max(c.q_cd, 0.25)
        from_pos, from_lat = c.pos, c.lat
        defensive = (c.hp / max(1.0, c.max_hp)) < 0.35 or opp.e_spin_rem > 0.0
        if not opp.is_dead:
            dx = opp.pos - c.pos
            dy = (opp.lat - c.lat) * (LANE_WIDTH_NORM * 0.5)
            dist = math.hypot(dx, dy)
            if defensive:
                dir_x = -self._dir_forward(c.side) if abs(dx) < 1e-5 else -dx / max(1e-6, dist)
                step = AATROX_E_DASH
                c.pos = max(0.04, min(0.96, c.pos + dir_x * step))
            else:
                target_dist = (0.045, 0.038, 0.015)[max(0, min(2, c.aatrox_q_stage))]
                delta = dist - target_dist
                step = max(-AATROX_E_DASH, min(AATROX_E_DASH, delta))
                if dist > 1e-5:
                    c.pos = max(0.04, min(0.96, c.pos + (dx / dist) * step))
                    lat_step = max(-0.20, min(0.20, (opp.lat - c.lat) * 0.4))
                    c.lat = max(-1.0, min(1.0, c.lat + lat_step))
                self._face_target(c, opp.pos, opp.lat)
        else:
            c.pos = max(0.04, min(0.96, c.pos + self._dir_forward(c.side) * AATROX_E_DASH))
        c.in_bush = bush_index(c.pos, c.lat) >= 0
        self._log_replay_event({
            "type": "dash",
            "side": c.side,
            "from": round(from_pos, 4),
            "from_lat": round(from_lat, 3),
            "to": round(c.pos, 4),
            "to_lat": round(c.lat, 3),
        })
        self._log_replay_event({
            "type": "cast",
            "side": c.side,
            "skill": "E",
            "pos": round(c.pos, 4),
            "lat": round(c.lat, 3),
            "aa_reset": aa_reset,
        })

    def _cast_r_aatrox(self, c: ChampionState, opp: ChampionState) -> None:
        c.r_cd = c.kit.r_cd[c.r_rank - 1] * c.cdr_mult()
        c.aatrox_r_rem = 10.0
        for m in self.minions:
            if m.side != c.side and m.aggro_target == "champ":
                m.aggro_target = "minion"
                m.aggro_timer = 0.0
        self._try_cast_ignite(c, opp)
        self._log_replay_event({
            "type": "cast",
            "side": c.side,
            "skill": "R",
            "pos": round(c.pos, 4),
            "lat": round(c.lat, 3),
            "tx": round(opp.pos, 4),
            "tlat": round(opp.lat, 3),
            "hit": True,
        })

    def _cast_q_teemo(self, c: ChampionState, opp: ChampionState) -> None:
        if c.resource < c.kit.q_cost or opp.is_dead or not self._can_see(c, opp):
            return
        dist = dist_2d(c.pos, c.lat, opp.pos, opp.lat)
        if dist > TEEMO_Q_RANGE:
            return
        self._reveal_if_in_bush(c)
        c.resource -= c.kit.q_cost
        c.q_cd = c.kit.q_cd[c.q_rank - 1] * c.cdr_mult()
        self._face_target(c, opp.pos, opp.lat)
        raw = 80.0 + 45.0 * (c.q_rank - 1) + 0.70 * c.total_ap()
        self._deal_damage_to_champ(c.side, opp, raw, damage_type="magic", is_targeted=True)
        ten = opp.tenacity_mult()
        blind_dur = (2.0 + 0.25 * (c.q_rank - 1)) * ten
        opp.blind_rem = max(opp.blind_rem, blind_dur)
        self._log_replay_event({
            "type": "cast",
            "side": c.side,
            "skill": "Q",
            "pos": round(c.pos, 4),
            "lat": round(c.lat, 3),
            "tx": round(opp.pos, 4),
            "tlat": round(opp.lat, 3),
            "hit": True,
            "blind": round(blind_dur, 2),
        })

    def _cast_w_teemo(self, c: ChampionState) -> None:
        c.teemo_w_active_rem = 3.0
        self._log_replay_event({
            "type": "cast",
            "side": c.side,
            "skill": "W",
            "pos": round(c.pos, 4),
            "lat": round(c.lat, 3),
        })

    def _cast_r_teemo(self, c: ChampionState, opp: ChampionState) -> None:
        if c.resource < c.kit.r_cost:
            return
        c.resource -= c.kit.r_cost
        c.r_cd = c.kit.r_cd[c.r_rank - 1] * c.cdr_mult()
        fwd = self._dir_forward(c.side)
        if not opp.is_dead:
            dx = opp.pos - c.pos
            dy = (opp.lat - c.lat) * (LANE_WIDTH_NORM * 0.5)
            d = math.hypot(dx, dy)
            throw_d = min(TEEMO_R_RANGE, max(0.014, d * 0.75))
            if d > 1e-5:
                t_pos = max(0.12, min(0.88, c.pos + (dx / d) * throw_d))
                t_lat = max(-0.85, min(0.85, c.lat + ((dy / d) * throw_d) / (LANE_WIDTH_NORM * 0.5)))
            else:
                t_pos = max(0.12, min(0.88, c.pos + fwd * 0.02))
                t_lat = c.lat
            self._face_target(c, t_pos, t_lat)
        else:
            t_pos = max(0.12, min(0.88, c.pos + fwd * 0.025))
            t_lat = c.lat
        own_traps = [tr for tr in self.traps if tr.side == c.side]
        if len(own_traps) >= 4:
            self.traps.remove(own_traps[0])
        trap = TrapEntity(
            uid=self.next_trap_uid,
            side=c.side,
            pos=t_pos,
            lat=t_lat,
            rank=max(1, c.r_rank),
            ap=c.total_ap(),
            rem=180.0,
            arm_timer=1.0,
        )
        self.next_trap_uid += 1
        self.traps.append(trap)
        self._try_cast_ignite(c, opp)
        self._log_replay_event({
            "type": "cast",
            "side": c.side,
            "skill": "R",
            "pos": round(c.pos, 4),
            "lat": round(c.lat, 3),
            "tx": round(t_pos, 4),
            "tlat": round(t_lat, 3),
            "hit": True,
        })

    # ------------------------------------------------------------------ #
    # Camille (Adaptive Defenses, Q1/Q2, W Tactical Sweep, E1/E2, R Cage)
    # ------------------------------------------------------------------ #

    @staticmethod
    def _trigger_spellblade(c: ChampionState) -> None:
        if (c.has_item(3057) or c.has_item(3078)) and c.spellblade_cd <= 0.0:
            c.spellblade_ready = True

    def _trigger_camille_passive(self, c: ChampionState, target: ChampionState) -> None:
        if c.champion_key != "Camille" or c.camille_passive_cd > 0.0 or target.is_dead:
            return
        # Official LoL v26.16: 10/15/20% max HP shield at Lv1/7/13, 2.0s duration, 14/11/8s static CD
        shield_pct = 0.20 if c.level >= 13 else (0.15 if c.level >= 7 else 0.10)
        static_cd = 8.0 if c.level >= 13 else (11.0 if c.level >= 7 else 14.0)
        shield_type = (
            "magic"
            if (target.champion_key in ("Teemo", "Mordekaiser") or target.total_ap() > target.bonus_ad() + 15.0)
            else "physical"
        )
        c.camille_passive_shield = c.max_hp * shield_pct
        c.camille_passive_shield_type = shield_type
        c.camille_passive_shield_rem = 2.0
        c.camille_passive_cd = static_cd
        self._log_replay_event({
            "type": "passive_shield",
            "side": c.side,
            "shield_type": shield_type,
            "amount": round(c.camille_passive_shield, 1),
            "pos": round(c.pos, 4),
            "lat": round(c.lat, 3),
        })

    def _cast_q_camille(self, c: ChampionState, opp: ChampionState) -> None:
        # Q2 recast (0 mana, AA reset, triggers Spellblade; True Damage locked at cast time if >= 1.5s since Q1 hit)
        if c.camille_q2_window_rem > 0.0 and c.camille_q1_buff_rem <= 0.0 and c.camille_q2_buff_rem <= 0.0:
            aa_reset = c.aa_cd > 0.05
            c.aa_cd = 0.0
            c.camille_q2_buff_rem = c.camille_q2_window_rem
            c.camille_q2_locked_true = c.camille_q2_elapsed >= CAMILLE_Q2_CHARGE_TIME
            self._trigger_spellblade(c)
            self._log_replay_event({
                "type": "cast",
                "side": c.side,
                "skill": "Q2",
                "pos": round(c.pos, 4),
                "lat": round(c.lat, 3),
                "buff": True,
                "aa_reset": aa_reset,
                "empowered_ready": c.camille_q2_locked_true,
            })
            return
        # Q1 cast (25 mana, AA reset, triggers Spellblade; CD starts only after Q2/window ends)
        if c.camille_q1_buff_rem > 0.0 or c.camille_q2_buff_rem > 0.0:
            return
        if c.resource < c.kit.q_cost:
            return
        c.resource -= c.kit.q_cost
        aa_reset = c.aa_cd > 0.05
        c.aa_cd = 0.0
        c.camille_q1_buff_rem = 5.0
        self._trigger_spellblade(c)
        self._log_replay_event({
            "type": "cast",
            "side": c.side,
            "skill": "Q1",
            "pos": round(c.pos, 4),
            "lat": round(c.lat, 3),
            "buff": True,
            "aa_reset": aa_reset,
        })

    def _start_camille_w_cast(
        self,
        c: ChampionState,
        opp: ChampionState,
        *,
        facing: float | None = None,
    ) -> None:
        w_cost = 50.0 + 5.0 * max(0, c.w_rank - 1)
        if c.resource < w_cost or c.camille_w_cast_rem > 0.0:
            return
        c.resource -= w_cost
        c.w_cd = c.kit.w_cd[c.w_rank - 1] * c.cdr_mult()
        self._trigger_spellblade(c)
        if facing is not None:
            c.facing = facing
        elif not opp.is_dead:
            self._face_target(c, opp.pos, opp.lat)
        c.camille_w_cast_facing = c.facing
        c.camille_w_cast_rem = CAMILLE_W_CAST_TIME
        aim_pos = max(0.03, min(0.97, c.pos + math.cos(c.camille_w_cast_facing) * CAMILLE_W_RANGE))
        aim_lat = max(
            -0.95,
            min(0.95, c.lat + (math.sin(c.camille_w_cast_facing) * CAMILLE_W_RANGE) / (LANE_WIDTH_NORM * 0.5)),
        )
        self._log_replay_event({
            "type": "cast",
            "side": c.side,
            "skill": "W",
            "phase": "windup",
            "pos": round(c.pos, 4),
            "lat": round(c.lat, 3),
            "tx": round(aim_pos, 4),
            "tlat": round(aim_lat, 3),
            "facing": round(c.camille_w_cast_facing, 3),
            "w_range": CAMILLE_W_RANGE,
            "w_inner_range": CAMILLE_W_INNER_RANGE,
        })

    def _resolve_camille_w_impact(self, c: ChampionState, opp: ChampionState) -> None:
        facing = c.camille_w_cast_facing
        half_w = LANE_WIDTH_NORM * 0.5

        def _check_cone(tx: float, tlat: float) -> tuple[bool, bool]:
            dx = tx - c.pos
            dy = (tlat - c.lat) * half_w
            d = math.hypot(dx, dy)
            if d > CAMILLE_W_RANGE:
                return False, False
            if d <= 1e-6:
                return True, False
            ang = math.atan2(dy, dx)
            diff = abs(math.atan2(math.sin(ang - facing), math.cos(ang - facing)))
            if diff > CAMILLE_W_HALF_ANGLE:
                return False, False
            return True, d >= CAMILLE_W_INNER_RANGE

        base_raw = 60.0 + 25.0 * max(0, c.w_rank - 1) + 0.60 * c.bonus_ad()
        outer_pct = 0.07 + 0.005 * max(0, c.w_rank - 1) + 0.00025 * c.bonus_ad()

        hit = False
        outer_hit = False
        if not opp.is_dead:
            in_cone, is_outer = _check_cone(opp.pos, opp.lat)
            if in_cone:
                hit = True
                outer_hit = is_outer
                self._deal_damage_to_champ(c.side, opp, base_raw, damage_type="physical")
                if is_outer and not opp.is_dead:
                    extra_raw = opp.max_hp * outer_pct
                    extra_dealt = self._deal_damage_to_champ(
                        c.side,
                        opp,
                        extra_raw,
                        damage_type="physical",
                        trigger_runes=False,
                    )
                    # Official LoL: outer half heals 100% of extra damage dealt to champions + 80% decaying slow (2s)
                    gw_mult = 0.6 if c.grievous_rem > 0.0 else 1.0
                    if extra_dealt > 0.0:
                        c.hp = min(c.max_hp, c.hp + extra_dealt * gw_mult)
                    if not opp.is_dead:
                        opp.slow_rem = max(opp.slow_rem, 2.0 * opp.tenacity_mult())

        for m in self.minions:
            if m.side != c.side and m.hp > 0.0:
                m_in, m_outer = _check_cone(m.pos, m.lat)
                if m_in:
                    m_dmg = base_raw + (m.max_hp * outer_pct if m_outer else 0.0)
                    m.hp -= m_dmg
                    if m.hp <= 0.0:
                        self._award_minion_death(m, killer_side=c.side)

        aim_pos = max(0.03, min(0.97, c.pos + math.cos(facing) * CAMILLE_W_RANGE))
        aim_lat = max(-0.95, min(0.95, c.lat + (math.sin(facing) * CAMILLE_W_RANGE) / half_w))
        self._log_replay_event({
            "type": "cast",
            "side": c.side,
            "skill": "W",
            "phase": "impact",
            "pos": round(c.pos, 4),
            "lat": round(c.lat, 3),
            "tx": round(opp.pos if hit else aim_pos, 4),
            "tlat": round(opp.lat if hit else aim_lat, 3),
            "facing": round(facing, 3),
            "w_range": CAMILLE_W_RANGE,
            "w_inner_range": CAMILLE_W_INNER_RANGE,
            "hit": hit,
            "sweet_spot": outer_hit,
        })

    def _cast_camille_e1(
        self,
        c: ChampionState,
        opp: ChampionState,
        *,
        aim_pos: float | None = None,
        aim_lat: float | None = None,
    ) -> None:
        if c.resource < c.kit.e_cost:
            return
        c.resource -= c.kit.e_cost
        self._trigger_spellblade(c)
        half_w = LANE_WIDTH_NORM * 0.5
        old_pos, old_lat = c.pos, c.lat

        if aim_pos is not None and aim_lat is not None:
            dx = aim_pos - c.pos
            dy = (aim_lat - c.lat) * half_w
            d = math.hypot(dx, dy)
            if d <= 1e-6:
                dir_x, dir_y = 0.0, (-1.0 if c.lat <= 0.0 else 1.0)
            else:
                dir_x, dir_y = dx / d, dy / d
            c.facing = math.atan2(dir_y, dir_x)
            # Intersect ray with top wall (lat = -CAMILLE_E_WALL_LAT) or river wall (lat = +CAMILLE_E_WALL_LAT)
            hit_t: float | None = None
            hit_wall_lat: float = 0.0
            if abs(dir_y) > 1e-5:
                target_wall_lat = -CAMILLE_E_WALL_LAT if dir_y < 0.0 else CAMILLE_E_WALL_LAT
                t_wall = ((target_wall_lat - c.lat) * half_w) / dir_y
                if 0.0 <= t_wall <= CAMILLE_E1_RANGE:
                    hit_t = t_wall
                    hit_wall_lat = target_wall_lat
            if hit_t is None:
                # Hookshot missed terrain -> full cooldown, no wall latch
                c.e_cd = c.kit.e_cd[c.e_rank - 1] * c.cdr_mult()
                c.camille_e_wall_rem = 0.0
                self._log_replay_event({
                    "type": "cast",
                    "side": c.side,
                    "skill": "E1",
                    "pos": round(c.pos, 4),
                    "lat": round(c.lat, 3),
                    "tx": round(max(0.03, min(0.97, c.pos + dir_x * CAMILLE_E1_RANGE)), 4),
                    "tlat": round(max(-0.95, min(0.95, c.lat + (dir_y * CAMILLE_E1_RANGE) / half_w)), 3),
                    "hit": False,
                })
                return
            wall_pos = max(0.04, min(0.96, c.pos + dir_x * hit_t))
            wall_lat = hit_wall_lat
        else:
            # AI/RL: hook nearest reachable lane wall aligned toward opponent (or away if low HP)
            wall_lat = -CAMILLE_E_WALL_LAT if c.lat <= 0.0 else CAMILLE_E_WALL_LAT
            dy_wall = (wall_lat - c.lat) * half_w
            if abs(dy_wall) > CAMILLE_E1_RANGE:
                c.e_cd = c.kit.e_cd[c.e_rank - 1] * c.cdr_mult()
                return
            max_dx = math.sqrt(max(0.0, CAMILLE_E1_RANGE * CAMILLE_E1_RANGE - dy_wall * dy_wall))
            desired_dx = (opp.pos - c.pos) * 0.5 if not opp.is_dead else 0.0
            clamped_dx = max(-max_dx, min(max_dx, desired_dx))
            wall_pos = max(0.04, min(0.96, c.pos + clamped_dx))
            self._face_target(c, wall_pos, wall_lat)

        c.pos = wall_pos
        c.lat = wall_lat
        c.in_bush = bush_index(c.pos, c.lat) >= 0
        c.camille_e_wall_rem = CAMILLE_E_WALL_WINDOW
        c.e_cd = 0.0
        self._log_replay_event({
            "type": "dash",
            "side": c.side,
            "from": round(old_pos, 4),
            "from_lat": round(old_lat, 3),
            "to": round(c.pos, 4),
            "to_lat": round(c.lat, 3),
        })
        self._log_replay_event({
            "type": "cast",
            "side": c.side,
            "skill": "E1",
            "pos": round(old_pos, 4),
            "lat": round(old_lat, 3),
            "tx": round(c.pos, 4),
            "tlat": round(c.lat, 3),
            "hit": True,
        })

    def _cast_camille_e2(
        self,
        c: ChampionState,
        opp: ChampionState,
        *,
        aim_pos: float | None = None,
        aim_lat: float | None = None,
    ) -> None:
        if c.camille_e_wall_rem <= 0.0:
            return
        c.camille_e_wall_rem = 0.0
        c.e_cd = c.kit.e_cd[c.e_rank - 1] * c.cdr_mult()
        self._trigger_spellblade(c)
        half_w = LANE_WIDTH_NORM * 0.5
        old_pos, old_lat = c.pos, c.lat

        if aim_pos is not None and aim_lat is not None:
            dx = aim_pos - c.pos
            dy = (aim_lat - c.lat) * half_w
        elif not opp.is_dead and (c.hp / max(1.0, c.max_hp)) >= 0.30:
            dx = opp.pos - c.pos
            dy = (opp.lat - c.lat) * half_w
        else:
            dx = -self._dir_forward(c.side) * CAMILLE_E2_BASE_RANGE
            dy = (-c.lat) * half_w * 0.5

        d_aim = math.hypot(dx, dy)
        if d_aim <= 1e-6:
            dir_x, dir_y = self._dir_forward(c.side), 0.0
        else:
            dir_x, dir_y = dx / d_aim, dy / d_aim
        dive_angle = math.atan2(dir_y, dir_x)
        c.facing = dive_angle

        # Official LoL: Wall Dive range doubles (450 -> 900u) when leaping toward an enemy champion
        toward_champ = False
        if not opp.is_dead:
            odx = opp.pos - c.pos
            ody = (opp.lat - c.lat) * half_w
            if math.hypot(odx, ody) > 1e-6:
                opp_angle = math.atan2(ody, odx)
                ang_diff = abs(math.atan2(math.sin(opp_angle - dive_angle), math.cos(opp_angle - dive_angle)))
                if ang_diff <= 0.785:  # ~45 deg cone toward enemy champion
                    toward_champ = True
        max_range = CAMILLE_E2_CHAMP_RANGE if toward_champ else CAMILLE_E2_BASE_RANGE

        # Check collision with enemy champion along dive segment
        hit = False
        dash_dist = max_range
        if not opp.is_dead:
            odx = opp.pos - c.pos
            ody = (opp.lat - c.lat) * half_w
            fwd_proj = odx * dir_x + ody * dir_y
            perp_dist = abs(-odx * dir_y + ody * dir_x)
            if -0.006 <= fwd_proj <= max_range + 0.012 and perp_dist <= 0.018:
                hit = True
                dash_dist = max(0.0, min(max_range, fwd_proj))

        c.pos = max(0.04, min(0.96, c.pos + dir_x * dash_dist))
        c.lat = max(-0.95, min(0.95, c.lat + (dir_y * dash_dist) / half_w))
        c.in_bush = bush_index(c.pos, c.lat) >= 0

        e_raw = 60.0 + 30.0 * max(0, c.e_rank - 1) + 0.75 * c.bonus_ad()
        stun_dur = 0.0
        if hit and not opp.is_dead:
            self._deal_damage_to_champ(c.side, opp, e_raw, damage_type="physical")
            if not opp.is_dead:
                # Official LoL: 0.75s Stun (affected by Tenacity) + 40/45/50/55/60% AS for 5s ONLY on champion hit
                stun_dur = 0.75 * opp.tenacity_mult()
                opp.suppress_rem = max(opp.suppress_rem, stun_dur)
            c.camille_e_as_rem = 5.0

        for m in self.minions:
            if m.side != c.side and m.hp > 0.0 and dist_2d(m.pos, m.lat, c.pos, c.lat) <= 0.024:
                m.hp -= e_raw
                if m.hp <= 0.0:
                    self._award_minion_death(m, killer_side=c.side)

        self._log_replay_event({
            "type": "dash",
            "side": c.side,
            "from": round(old_pos, 4),
            "from_lat": round(old_lat, 3),
            "to": round(c.pos, 4),
            "to_lat": round(c.lat, 3),
        })
        self._log_replay_event({
            "type": "cast",
            "side": c.side,
            "skill": "E2",
            "pos": round(old_pos, 4),
            "lat": round(old_lat, 3),
            "tx": round(c.pos, 4),
            "tlat": round(c.lat, 3),
            "hit": hit,
            "toward_champ": toward_champ,
            **({"stun": round(stun_dur, 2)} if hit else {}),
        })

    def _cast_e_camille(self, c: ChampionState, opp: ChampionState) -> None:
        if c.camille_e_wall_rem > 0.0:
            self._cast_camille_e2(c, opp)
        else:
            self._cast_camille_e1(c, opp)

    def _cast_r_camille(self, c: ChampionState, opp: ChampionState) -> None:
        if opp.is_dead or not self._can_see(c, opp):
            return
        if dist_2d(c.pos, c.lat, opp.pos, opp.lat) > CAMILLE_R_RANGE:
            return
        if c.resource < c.kit.r_cost:
            return
        c.resource -= c.kit.r_cost
        c.r_cd = c.kit.r_cd[c.r_rank - 1] * c.cdr_mult()
        self._trigger_spellblade(c)
        self._face_target(c, opp.pos, opp.lat)
        from_pos, from_lat = c.pos, c.lat
        # Official LoL: 0.6s untargetable leap onto target, 0.15s channel-interrupt silence, 0 direct damage
        c.camille_r_untargetable_rem = CAMILLE_R_UNTARGETABLE
        c.pos = max(0.04, min(0.96, opp.pos - 0.008 * self._dir_forward(c.side)))
        c.lat = max(-0.92, min(0.92, opp.lat))
        c.in_bush = bush_index(c.pos, c.lat) >= 0
        opp.silence_rem = max(opp.silence_rem, 0.15)
        opp.recall_channel = 0.0
        zone_durs = (2.5, 3.25, 4.0)
        zone_dur = zone_durs[max(0, min(2, c.r_rank - 1))]
        c.camille_r_zone_rem = zone_dur + CAMILLE_R_UNTARGETABLE
        c.camille_r_zone_pos = opp.pos
        c.camille_r_zone_lat = opp.lat
        self._try_cast_ignite(c, opp)
        self._log_replay_event({
            "type": "cast",
            "side": c.side,
            "skill": "R",
            "pos": round(from_pos, 4),
            "lat": round(from_lat, 3),
            "tx": round(opp.pos, 4),
            "tlat": round(opp.lat, 3),
            "zone_radius": CAMILLE_R_RADIUS,
            "zone_dur": zone_dur,
            "untargetable": CAMILLE_R_UNTARGETABLE,
            "hit": True,
        })

    # ---- Darius (Hemorrhage / Decimate / Crippling Strike / Apprehend / Noxian Guillotine) ----
    @staticmethod
    def _darius_armor_pen(c: ChampionState) -> float:
        if c.champion_key != "Darius" or c.e_rank <= 0:
            return 0.0
        return 0.15 + 0.05 * c.e_rank  # 20% / 25% / 30% / 35% / 40%

    def _apply_darius_bleed(self, c: ChampionState, target: ChampionState, stacks: int = 1) -> None:
        if c.champion_key != "Darius" or target.is_dead or stacks <= 0:
            return
        was_might = c.darius_noxian_might_rem > 0.0
        if was_might:
            target.darius_bleed_stacks = 5
        else:
            target.darius_bleed_stacks = min(5, target.darius_bleed_stacks + stacks)
        target.darius_bleed_rem = DARIUS_BLEED_DURATION
        if target.darius_bleed_stacks >= 5:
            c.darius_noxian_might_rem = DARIUS_NOXIAN_MIGHT_DURATION
            if not was_might:
                self._log_replay_event({
                    "type": "darius_noxian_might",
                    "side": c.side,
                    "pos": round(c.pos, 4),
                    "lat": round(c.lat, 3),
                })

    def _start_darius_q_cast(self, c: ChampionState, opp: ChampionState) -> None:
        if c.q_rank <= 0 or c.q_cd > 0.0 or c.darius_q_cast_rem > 0.0 or c.silence_rem > 0.0:
            return
        q_cost = 25.0 + 5.0 * c.q_rank  # 30 / 35 / 40 / 45 / 50
        if c.resource < q_cost:
            return
        c.resource -= q_cost
        c.q_cd = c.kit.q_cd[c.q_rank - 1] * c.cdr_mult()
        c.darius_q_cast_rem = DARIUS_Q_CAST_TIME
        self._trigger_spellblade(c)
        if not opp.is_dead:
            self._face_target(c, opp.pos, opp.lat)
        self._log_replay_event({
            "type": "cast",
            "side": c.side,
            "skill": "Q_cast",
            "pos": round(c.pos, 4),
            "lat": round(c.lat, 3),
            "q_outer_range": DARIUS_Q_OUTER_RANGE,
            "q_inner_range": DARIUS_Q_INNER_RANGE,
        })

    def _resolve_darius_q_impact(self, c: ChampionState, opp: ChampionState) -> None:
        base_dmg = (50.0, 80.0, 110.0, 140.0, 170.0)[max(0, min(4, c.q_rank - 1))]
        ad_ratio = (1.00, 1.10, 1.20, 1.30, 1.40)[max(0, min(4, c.q_rank - 1))]
        full_raw = base_dmg + ad_ratio * c.total_ad()
        armor_pen = self._darius_armor_pen(c)
        hit = False
        outer_hit = False
        healed = 0.0
        if not opp.is_dead:
            dist = dist_2d(c.pos, c.lat, opp.pos, opp.lat)
            if dist <= DARIUS_Q_OUTER_RANGE:
                hit = True
                outer_hit = dist >= DARIUS_Q_INNER_RANGE
                raw = full_raw if outer_hit else full_raw * 0.35
                dealt = self._deal_damage_to_champ(
                    c.side,
                    opp,
                    raw,
                    damage_type="physical",
                    armor_pen_pct=armor_pen,
                )
                if outer_hit and dealt > 0.0:
                    self._apply_darius_bleed(c, opp, 1)
                    gw_m = 0.60 if c.grievous_rem > 0.0 else 1.0
                    healed = max(0.0, c.max_hp - c.hp) * 0.15 * gw_m
                    c.hp = min(c.max_hp, c.hp + healed)
        for m in self.minions:
            if m.side != c.side and m.hp > 0.0:
                md = dist_2d(c.pos, c.lat, m.pos, m.lat)
                if md <= DARIUS_Q_OUTER_RANGE:
                    m.hp -= full_raw if md >= DARIUS_Q_INNER_RANGE else full_raw * 0.35
                    if m.hp <= 0.0:
                        self._award_minion_death(m, killer_side=c.side)
        self._log_replay_event({
            "type": "cast",
            "side": c.side,
            "skill": "Q",
            "pos": round(c.pos, 4),
            "lat": round(c.lat, 3),
            "hit": hit,
            "outer": outer_hit,
            "healed": round(healed, 1),
            "q_outer_range": DARIUS_Q_OUTER_RANGE,
            "q_inner_range": DARIUS_Q_INNER_RANGE,
        })

    def _cast_w_darius(self, c: ChampionState) -> None:
        if c.w_rank <= 0 or c.w_cd > 0.0 or c.darius_w_buff_rem > 0.0 or c.darius_q_cast_rem > 0.0 or c.silence_rem > 0.0:
            return
        if c.resource < c.kit.w_cost:
            return
        c.resource -= c.kit.w_cost
        aa_reset = c.aa_cd > 0.05
        c.aa_cd = 0.0
        c.darius_w_buff_rem = 4.0
        self._trigger_spellblade(c)
        self._log_replay_event({
            "type": "cast",
            "side": c.side,
            "skill": "W",
            "pos": round(c.pos, 4),
            "lat": round(c.lat, 3),
            "buff": True,
            "aa_reset": aa_reset,
        })

    def _cast_e_darius(self, c: ChampionState, opp: ChampionState, *, facing: float | None = None) -> None:
        if c.e_rank <= 0 or c.e_cd > 0.0 or c.darius_q_cast_rem > 0.0 or c.silence_rem > 0.0:
            return
        e_cost = 80.0 - 10.0 * c.e_rank  # 70 / 60 / 50 / 40 / 30
        if c.resource < e_cost:
            return
        c.resource -= e_cost
        c.e_cd = c.kit.e_cd[c.e_rank - 1] * c.cdr_mult()
        self._trigger_spellblade(c)
        if facing is not None:
            c.facing = facing
        elif not opp.is_dead:
            self._face_target(c, opp.pos, opp.lat)
        aim_dir = c.facing
        half_w = LANE_WIDTH_NORM * 0.5
        hit = False
        from_pos, from_lat = opp.pos, opp.lat
        if not opp.is_dead and opp.camille_r_untargetable_rem <= 0.0:
            dx = opp.pos - c.pos
            dy = (opp.lat - c.lat) * half_w
            dist = math.hypot(dx, dy)
            if dist <= DARIUS_E_RANGE:
                if dist <= 1e-6:
                    in_cone = True
                else:
                    ang = math.atan2(dy, dx)
                    diff = abs((ang - aim_dir + math.pi) % (2.0 * math.pi) - math.pi)
                    in_cone = diff <= DARIUS_E_HALF_ANGLE
                if in_cone:
                    hit = True
                    c.attacked_enemy_champ_timer = 2.0
                    if opp.champion_key == "Fiora" and opp.fiora_w_parry_rem > 0.0:
                        opp.fiora_w_parried_cc = True
                    else:
                        # Pull enemy champion right in front of Darius
                        pull_d = 0.014
                        opp.pos = max(0.03, min(0.97, c.pos + math.cos(aim_dir) * pull_d))
                        opp.lat = max(-0.95, min(0.95, c.lat + (math.sin(aim_dir) * pull_d) / half_w))
                        opp.in_bush = bush_index(opp.pos, opp.lat) >= 0
                        opp.recall_channel = 0.0
                        opp.suppress_rem = max(opp.suppress_rem, 0.40)
                        opp.slow_rem = max(opp.slow_rem, 1.0 * opp.tenacity_mult())
        self._log_replay_event({
            "type": "cast",
            "side": c.side,
            "skill": "E",
            "pos": round(c.pos, 4),
            "lat": round(c.lat, 3),
            "facing": round(aim_dir, 3),
            "e_range": DARIUS_E_RANGE,
            "hit": hit,
            **({"from": round(from_pos, 4), "from_lat": round(from_lat, 3), "tx": round(opp.pos, 4), "tlat": round(opp.lat, 3)} if hit else {}),
        })

    def _cast_r_darius(self, c: ChampionState, opp: ChampionState) -> None:
        if c.r_rank <= 0 or c.r_cd > 0.0 or c.darius_q_cast_rem > 0.0 or c.silence_rem > 0.0 or opp.is_dead:
            return
        if not self._can_see(c, opp) or dist_2d(c.pos, c.lat, opp.pos, opp.lat) > DARIUS_R_RANGE:
            return
        r_cost = 0.0 if (c.r_rank >= 3 or c.darius_r_reset_rem > 0.0) else c.kit.r_cost
        if c.resource < r_cost:
            return
        c.resource -= r_cost
        full_r_cd = c.kit.r_cd[c.r_rank - 1] * c.cdr_mult()
        c.r_cd = full_r_cd
        c.darius_r_reset_rem = 0.0
        c.darius_r_saved_cd = 0.0
        self._trigger_spellblade(c)
        self._face_target(c, opp.pos, opp.lat)
        stacks = opp.darius_bleed_stacks
        base_r = 125.0 * c.r_rank + 0.75 * c.bonus_ad()
        raw = base_r * (1.0 + 0.20 * stacks)
        tx, tlat = opp.pos, opp.lat
        dealt = self._deal_damage_to_champ(c.side, opp, raw, damage_type="true", is_targeted=True)
        executed = opp.is_dead
        if executed:
            c.r_cd = 0.0
            if c.r_rank < 3:
                c.darius_r_reset_rem = 20.0
                c.darius_r_saved_cd = full_r_cd
            c.darius_noxian_might_rem = DARIUS_NOXIAN_MIGHT_DURATION
        elif dealt > 0.0:
            self._apply_darius_bleed(c, opp, 1)
        self._try_cast_ignite(c, opp)
        self._log_replay_event({
            "type": "cast",
            "side": c.side,
            "skill": "R",
            "pos": round(c.pos, 4),
            "lat": round(c.lat, 3),
            "tx": round(tx, 4),
            "tlat": round(tlat, 3),
            "stacks": stacks,
            "dmg": round(dealt, 1),
            "executed": executed,
            "hit": True,
        })

    # ---- Fiora (Duelist's Dance / Lunge / Riposte / Bladework / Grand Challenge) ----
    @staticmethod
    def _fiora_vital_angle(vdir: int) -> float:
        # 0: East (+x), 1: South (+y), 2: West (-x), 3: North (-y)
        return (0.0, math.pi * 0.5, math.pi, -math.pi * 0.5)[vdir & 3]

    def _spawn_fiora_vital(self, c: ChampionState, opp: ChampionState, *, prev_dir: int | None = None) -> None:
        if c.champion_key != "Fiora" or c.is_dead or opp.is_dead:
            return
        # Official LoL: alternates between North/East (3, 0) and South/West (1, 2)
        if prev_dir in (0, 3):
            pool = (1, 2)
        elif prev_dir in (1, 2):
            pool = (0, 3)
        else:
            pool = (0, 3) if c.side == 0 else (1, 2)
        new_dir = int(self.rng.choice(pool))
        c.fiora_vital_dir = new_dir
        c.fiora_vital_arm_rem = 0.5
        c.fiora_vital_rem = FIORA_VITAL_DURATION

    def _trigger_fiora_victory_zone(self, c: ChampionState, pos: float, lat: float) -> None:
        c.fiora_r_heal_zone_rem = 5.0
        c.fiora_r_heal_pos = pos
        c.fiora_r_heal_lat = lat
        self._log_replay_event({
            "type": "fiora_r_zone",
            "side": c.side,
            "pos": round(pos, 4),
            "lat": round(lat, 3),
            "radius": FIORA_R_HEAL_RADIUS,
            "dur": 5.0,
        })

    def _try_proc_fiora_vital(self, c: ChampionState, opp: ChampionState) -> float:
        if c.champion_key != "Fiora" or c.is_dead or opp.is_dead:
            return 0.0
        half_w = LANE_WIDTH_NORM * 0.5
        dx = c.pos - opp.pos
        dy = (c.lat - opp.lat) * half_w
        atk_ang = math.atan2(dy, dx) if (abs(dx) > 1e-6 or abs(dy) > 1e-6) else (c.facing + math.pi)

        hit_dir = -1
        is_r_vital = False
        if c.fiora_r_rem > 0.0 and c.fiora_r_vitals_mask > 0:
            best_diff = FIORA_VITAL_ANGLE + 1e-6
            for d in range(4):
                if not (c.fiora_r_vitals_mask & (1 << d)):
                    continue
                ang = self._fiora_vital_angle(d)
                diff = abs((atk_ang - ang + math.pi) % (2.0 * math.pi) - math.pi)
                if diff <= best_diff:
                    best_diff = diff
                    hit_dir = d
                    is_r_vital = True
        elif c.fiora_vital_dir >= 0 and c.fiora_vital_arm_rem <= 0.0 and c.fiora_vital_rem > 0.0:
            ang = self._fiora_vital_angle(c.fiora_vital_dir)
            diff = abs((atk_ang - ang + math.pi) % (2.0 * math.pi) - math.pi)
            if diff <= FIORA_VITAL_ANGLE:
                hit_dir = c.fiora_vital_dir

        if hit_dir < 0:
            return 0.0

        # Official LoL: 3% + 4% per 100 bonus AD max HP True Damage, heal 35-110, MS burst 1.75s
        vital_pct = 0.03 + 0.04 * (c.bonus_ad() / 100.0)
        raw_true = vital_pct * opp.max_hp
        dealt = self._deal_damage_to_champ(c.side, opp, raw_true, damage_type="true", trigger_runes=False)
        if dealt <= 0.0:
            return 0.0
        gw_m = 0.60 if c.grievous_rem > 0.0 else 1.0
        heal_amt = (35.0 + (75.0 / 17.0) * (c.level - 1)) * gw_m
        c.hp = min(c.max_hp, c.hp + heal_amt)
        c.fiora_ms_rem = 1.75

        self._log_replay_event({
            "type": "fiora_vital_proc",
            "side": c.side,
            "dir": hit_dir,
            "r_vital": is_r_vital,
            "dmg": round(dealt, 1),
            "heal": round(heal_amt, 1),
            "pos": round(opp.pos, 4),
            "lat": round(opp.lat, 3),
        })

        if is_r_vital:
            c.fiora_r_vitals_mask &= ~(1 << hit_dir)
            c.fiora_r_procced_any = True
            if c.fiora_r_vitals_mask == 0:
                c.fiora_r_rem = 0.0
                self._trigger_fiora_victory_zone(c, opp.pos, opp.lat)
        else:
            self._spawn_fiora_vital(c, opp, prev_dir=hit_dir)
        return dealt

    def _cast_q_fiora(
        self,
        c: ChampionState,
        opp: ChampionState,
        *,
        aim_pos: float | None = None,
        aim_lat: float | None = None,
    ) -> None:
        if c.q_rank <= 0 or c.q_cd > 0.0 or c.fiora_w_parry_rem > 0.0 or c.silence_rem > 0.0:
            return
        q_cost = 15.0 + 5.0 * c.q_rank  # 20 / 25 / 30 / 35 / 40
        if c.resource < q_cost:
            return
        c.resource -= q_cost
        c.q_cd = c.kit.q_cd[c.q_rank - 1] * c.cdr_mult()
        self._trigger_spellblade(c)
        half_w = LANE_WIDTH_NORM * 0.5
        old_pos, old_lat = c.pos, c.lat

        if aim_pos is not None and aim_lat is not None:
            tx, tlat = aim_pos, aim_lat
        elif not opp.is_dead:
            # AI/RL: aim toward active Vital side of opponent
            vdir = -1
            if c.fiora_r_rem > 0.0 and c.fiora_r_vitals_mask > 0:
                for d in range(4):
                    if c.fiora_r_vitals_mask & (1 << d):
                        vdir = d
                        break
            elif c.fiora_vital_dir >= 0:
                vdir = c.fiora_vital_dir
            if vdir >= 0:
                vang = self._fiora_vital_angle(vdir)
                tx = max(0.04, min(0.96, opp.pos + math.cos(vang) * 0.018))
                tlat = max(-0.92, min(0.92, opp.lat + (math.sin(vang) * 0.018) / half_w))
            else:
                tx, tlat = opp.pos, opp.lat
        else:
            tx = max(0.04, min(0.96, c.pos + math.cos(c.facing) * FIORA_Q_DASH))
            tlat = max(-0.92, min(0.92, c.lat + (math.sin(c.facing) * FIORA_Q_DASH) / half_w))

        dx = tx - c.pos
        dy = (tlat - c.lat) * half_w
        d = math.hypot(dx, dy)
        if d > 1e-6:
            step = min(FIORA_Q_DASH, d)
            c.facing = math.atan2(dy, dx)
            c.pos = max(0.03, min(0.97, c.pos + (dx / d) * step))
            c.lat = max(-0.95, min(0.95, c.lat + ((dy / d) * step) / half_w))
        c.in_bush = bush_index(c.pos, c.lat) >= 0

        # Auto-strike priority: enemy champion -> nearest minion -> enemy turret
        q_base = 70.0 + 10.0 * max(0, c.q_rank - 1)
        q_ratio = 0.90 + 0.05 * max(0, c.q_rank - 1)
        q_raw = q_base + q_ratio * c.bonus_ad()
        hit = False
        hit_target = ""
        dealt = 0.0
        strike_tx, strike_tlat = c.pos, c.lat

        if (
            not opp.is_dead
            and opp.camille_r_untargetable_rem <= 0.0
            and self._can_see(c, opp)
            and dist_2d(c.pos, c.lat, opp.pos, opp.lat) <= FIORA_Q_STRIKE_RANGE
        ):
            hit = True
            hit_target = "champ"
            strike_tx, strike_tlat = opp.pos, opp.lat
            self._face_target(c, opp.pos, opp.lat)
            if c.blind_rem > 0.0:
                dealt = 0.0
            else:
                sb_bonus = 0.0
                if c.spellblade_ready and (c.has_item(3078) or c.has_item(3057)):
                    sb_bonus = (2.0 if c.has_item(3078) else 1.0) * c.base_ad()
                    c.spellblade_ready = False
                    c.spellblade_cd = 1.5
                dealt = self._deal_damage_to_champ(c.side, opp, q_raw + sb_bonus, damage_type="physical", is_aa=True, is_targeted=True)
                if dealt > 0.0:
                    lifesteal = sum(ITEMS[iid].lifesteal for iid in c.items if iid in ITEMS)
                    if lifesteal > 0.0:
                        gw_m = 0.60 if c.grievous_rem > 0.0 else 1.0
                        c.hp = min(c.max_hp, c.hp + dealt * lifesteal * gw_m)
                    self._apply_eclipse_proc(c, opp)
                    if not opp.is_dead:
                        self._try_proc_fiora_vital(c, opp)
        else:
            near_minions = [
                m for m in self.minions
                if m.side != c.side and m.hp > 0.0 and dist_2d(c.pos, c.lat, m.pos, m.lat) <= FIORA_Q_STRIKE_RANGE
            ]
            if near_minions:
                tm = min(near_minions, key=lambda m: (m.hp, dist_2d(c.pos, c.lat, m.pos, m.lat)))
                hit = True
                hit_target = "minion"
                strike_tx, strike_tlat = tm.pos, tm.lat
                self._face_target(c, tm.pos, tm.lat)
                tm.hp -= q_raw
                dealt = q_raw
                if tm.hp <= 0.0:
                    self._award_minion_death(tm, killer_side=c.side)
            else:
                enemy_turret = self.turrets[1 - c.side]
                if enemy_turret.hp > 0.0 and dist_2d(c.pos, c.lat, enemy_turret.pos, enemy_turret.lat) <= FIORA_Q_STRIKE_RANGE + 0.015:
                    hit = True
                    hit_target = "turret"
                    strike_tx, strike_tlat = enemy_turret.pos, enemy_turret.lat
                    self._face_target(c, enemy_turret.pos, enemy_turret.lat)
                    dealt = self._damage_turret(enemy_turret, q_raw * 0.75, c)

        if hit:
            c.q_cd *= 0.50  # Official LoL: 50% cooldown refund on hit

        self._log_replay_event({
            "type": "dash",
            "side": c.side,
            "from": round(old_pos, 4),
            "from_lat": round(old_lat, 3),
            "to": round(c.pos, 4),
            "to_lat": round(c.lat, 3),
        })
        self._log_replay_event({
            "type": "cast",
            "side": c.side,
            "skill": "Q",
            "pos": round(c.pos, 4),
            "lat": round(c.lat, 3),
            "tx": round(strike_tx, 4),
            "tlat": round(strike_tlat, 3),
            "hit": hit,
            "target": hit_target,
            "dmg": round(dealt, 1),
        })

    def _start_fiora_w_parry(self, c: ChampionState, opp: ChampionState, *, facing: float | None = None) -> None:
        if c.w_rank <= 0 or c.w_cd > 0.0 or c.fiora_w_parry_rem > 0.0 or c.silence_rem > 0.0:
            return
        if c.resource < c.kit.w_cost:
            return
        c.resource -= c.kit.w_cost
        c.w_cd = c.kit.w_cd[c.w_rank - 1] * c.cdr_mult()
        self._trigger_spellblade(c)
        if facing is not None:
            c.facing = facing
        elif not opp.is_dead:
            self._face_target(c, opp.pos, opp.lat)
        c.fiora_w_facing = c.facing
        c.fiora_w_parry_rem = FIORA_W_CAST_TIME
        c.fiora_w_parried_cc = False
        self._log_replay_event({
            "type": "cast",
            "side": c.side,
            "skill": "W_parry",
            "pos": round(c.pos, 4),
            "lat": round(c.lat, 3),
            "facing": round(c.fiora_w_facing, 3),
            "w_range": FIORA_W_RANGE,
        })

    def _resolve_fiora_w_thrust(self, c: ChampionState, opp: ChampionState) -> None:
        if c.suppress_rem > 0.0:
            c.fiora_w_parried_cc = True
            c.suppress_rem = 0.0
        c.silence_rem = 0.0
        c.blind_rem = 0.0
        c.slow_rem = 0.0
        aim_dir = c.fiora_w_facing
        half_w = LANE_WIDTH_NORM * 0.5
        cos_f = math.cos(aim_dir)
        sin_f = math.sin(aim_dir)
        w_raw = 110.0 + 40.0 * max(0, c.w_rank - 1) + 1.0 * c.total_ap()
        hit = False
        stunned = False
        dealt = 0.0
        if not opp.is_dead:
            dx = opp.pos - c.pos
            dy = (opp.lat - c.lat) * half_w
            fwd_proj = dx * cos_f + dy * sin_f
            perp_dist = abs(-dx * sin_f + dy * cos_f)
            if -0.006 <= fwd_proj <= FIORA_W_RANGE and perp_dist <= 0.016:
                hit = True
                dealt = self._deal_damage_to_champ(c.side, opp, w_raw, damage_type="magic")
                if not opp.is_dead:
                    ten = opp.tenacity_mult()
                    if c.fiora_w_parried_cc:
                        stunned = True
                        opp.suppress_rem = max(opp.suppress_rem, 2.0 * ten)
                    else:
                        opp.slow_rem = max(opp.slow_rem, 2.0 * ten)
                    self._try_proc_fiora_vital(c, opp)
        tx = max(0.03, min(0.97, c.pos + cos_f * FIORA_W_RANGE))
        tlat = max(-0.95, min(0.95, c.lat + (sin_f * FIORA_W_RANGE) / half_w))
        c.fiora_w_parried_cc = False
        self._log_replay_event({
            "type": "cast",
            "side": c.side,
            "skill": "W",
            "pos": round(c.pos, 4),
            "lat": round(c.lat, 3),
            "tx": round(opp.pos if hit else tx, 4),
            "tlat": round(opp.lat if hit else tlat, 3),
            "facing": round(aim_dir, 3),
            "w_range": FIORA_W_RANGE,
            "hit": hit,
            "stunned": stunned,
            "dmg": round(dealt, 1),
        })

    def _cast_e_fiora(self, c: ChampionState) -> None:
        if c.e_rank <= 0 or c.e_cd > 0.0 or c.fiora_e_charges > 0 or c.fiora_w_parry_rem > 0.0 or c.silence_rem > 0.0:
            return
        if c.resource < c.kit.e_cost:
            return
        c.resource -= c.kit.e_cost
        aa_reset = c.aa_cd > 0.05
        c.aa_cd = 0.0
        c.fiora_e_charges = 2
        c.fiora_e_buff_rem = 4.0
        self._trigger_spellblade(c)
        self._log_replay_event({
            "type": "cast",
            "side": c.side,
            "skill": "E",
            "pos": round(c.pos, 4),
            "lat": round(c.lat, 3),
            "buff": True,
            "aa_reset": aa_reset,
        })

    def _cast_r_fiora(self, c: ChampionState, opp: ChampionState) -> None:
        if c.r_rank <= 0 or c.r_cd > 0.0 or c.fiora_w_parry_rem > 0.0 or c.silence_rem > 0.0 or opp.is_dead:
            return
        if opp.camille_r_untargetable_rem > 0.0:
            return
        if not self._can_see(c, opp) or dist_2d(c.pos, c.lat, opp.pos, opp.lat) > FIORA_R_RANGE:
            return
        if c.resource < c.kit.r_cost:
            return
        c.resource -= c.kit.r_cost
        c.r_cd = c.kit.r_cd[c.r_rank - 1] * c.cdr_mult()
        self._trigger_spellblade(c)
        self._face_target(c, opp.pos, opp.lat)
        c.fiora_r_rem = FIORA_R_DURATION
        c.fiora_r_vitals_mask = 0b1111
        c.fiora_r_procced_any = False
        self._try_cast_ignite(c, opp)
        self._log_replay_event({
            "type": "cast",
            "side": c.side,
            "skill": "R",
            "pos": round(c.pos, 4),
            "lat": round(c.lat, 3),
            "tx": round(opp.pos, 4),
            "tlat": round(opp.lat, 3),
            "hit": True,
        })

    # ---- Sett (Pit Grit / Knuckle Down / Haymaker / Facebreaker / The Show Stopper) ----
    def _cast_q_sett(self, c: ChampionState) -> None:
        if c.q_rank <= 0 or c.q_cd > 0.0 or c.sett_q_charges > 0 or c.sett_w_cast_rem > 0.0 or c.silence_rem > 0.0:
            return
        aa_reset = c.aa_cd > 0.05
        c.aa_cd = 0.0
        c.sett_q_charges = 2
        c.sett_q_buff_rem = 5.0
        c.sett_q_ms_rem = 1.5
        self._trigger_spellblade(c)
        self._log_replay_event({
            "type": "cast",
            "side": c.side,
            "skill": "Q",
            "pos": round(c.pos, 4),
            "lat": round(c.lat, 3),
            "buff": True,
            "aa_reset": aa_reset,
        })

    def _start_sett_w_cast(self, c: ChampionState, opp: ChampionState, *, facing: float | None = None) -> None:
        if c.w_rank <= 0 or c.w_cd > 0.0 or c.sett_w_cast_rem > 0.0 or c.silence_rem > 0.0:
            return
        c.w_cd = c.kit.w_cd[c.w_rank - 1] * c.cdr_mult()
        self._trigger_spellblade(c)
        if facing is not None:
            c.facing = facing
        elif not opp.is_dead:
            self._face_target(c, opp.pos, opp.lat)
        c.sett_w_facing = c.facing
        c.sett_w_cast_rem = SETT_W_CAST_TIME
        stored = max(0.0, c.sett_grit)
        c.sett_w_stored_grit = stored
        c.sett_grit = 0.0
        if stored > 0.0:
            c.w_shield_rem = 3.0
            c.shield = max(c.shield, stored)
        self._log_replay_event({
            "type": "cast",
            "side": c.side,
            "skill": "W_cast",
            "pos": round(c.pos, 4),
            "lat": round(c.lat, 3),
            "facing": round(c.sett_w_facing, 3),
            "grit": round(stored, 1),
            "w_range": SETT_W_RANGE,
        })

    def _resolve_sett_w_impact(self, c: ChampionState, opp: ChampionState) -> None:
        aim_dir = c.sett_w_facing
        stored = c.sett_w_stored_grit
        c.sett_w_stored_grit = 0.0
        half_w = LANE_WIDTH_NORM * 0.5
        cos_f = math.cos(aim_dir)
        sin_f = math.sin(aim_dir)
        base_w = 80.0 + 20.0 * max(0, c.w_rank - 1)
        grit_ratio = 0.25 + 0.25 * (c.bonus_ad() / 100.0)
        total_raw = base_w + grit_ratio * stored
        hit = False
        center_true = False
        dealt = 0.0
        if not opp.is_dead:
            dx = opp.pos - c.pos
            dy = (opp.lat - c.lat) * half_w
            fwd_proj = dx * cos_f + dy * sin_f
            perp_dist = abs(-dx * sin_f + dy * cos_f)
            if -0.006 <= fwd_proj <= SETT_W_RANGE and perp_dist <= SETT_W_HALF_WIDTH:
                hit = True
                center_true = perp_dist <= SETT_W_TRUE_HALF_WIDTH
                dealt = self._deal_damage_to_champ(
                    c.side,
                    opp,
                    total_raw,
                    damage_type="true" if center_true else "physical",
                )
        for m in self.minions:
            if m.side != c.side and m.hp > 0.0:
                dx = m.pos - c.pos
                dy = (m.lat - c.lat) * half_w
                fwd_proj = dx * cos_f + dy * sin_f
                perp_dist = abs(-dx * sin_f + dy * cos_f)
                if -0.006 <= fwd_proj <= SETT_W_RANGE and perp_dist <= SETT_W_HALF_WIDTH:
                    m.hp -= total_raw
                    if m.hp <= 0.0:
                        self._award_minion_death(m, killer_side=c.side)
        tx = max(0.03, min(0.97, c.pos + cos_f * SETT_W_RANGE))
        tlat = max(-0.95, min(0.95, c.lat + (sin_f * SETT_W_RANGE) / half_w))
        self._log_replay_event({
            "type": "cast",
            "side": c.side,
            "skill": "W",
            "pos": round(c.pos, 4),
            "lat": round(c.lat, 3),
            "tx": round(opp.pos if hit else tx, 4),
            "tlat": round(opp.lat if hit else tlat, 3),
            "facing": round(aim_dir, 3),
            "w_range": SETT_W_RANGE,
            "grit": round(stored, 1),
            "hit": hit,
            "center_true": center_true,
            "dmg": round(dealt, 1),
        })

    def _cast_e_sett(self, c: ChampionState, opp: ChampionState, *, facing: float | None = None) -> None:
        if c.e_rank <= 0 or c.e_cd > 0.0 or c.sett_w_cast_rem > 0.0 or c.silence_rem > 0.0:
            return
        c.e_cd = c.kit.e_cd[c.e_rank - 1] * c.cdr_mult()
        self._trigger_spellblade(c)
        if facing is not None:
            c.facing = facing
        elif not opp.is_dead:
            self._face_target(c, opp.pos, opp.lat)
        aim_dir = c.facing
        half_w = LANE_WIDTH_NORM * 0.5
        cos_f = math.cos(aim_dir)
        sin_f = math.sin(aim_dir)
        e_raw = 50.0 + 20.0 * max(0, c.e_rank - 1) + 0.60 * c.total_ad()

        front_hit = False
        back_hit = False
        champ_hit = False
        champ_side_sign = 1.0
        hit_minions: list[tuple[object, float]] = []

        if not opp.is_dead and opp.camille_r_untargetable_rem <= 0.0:
            dx = opp.pos - c.pos
            dy = (opp.lat - c.lat) * half_w
            fwd_proj = dx * cos_f + dy * sin_f
            perp_dist = abs(-dx * sin_f + dy * cos_f)
            if abs(fwd_proj) <= SETT_E_RANGE and perp_dist <= SETT_E_HALF_WIDTH:
                champ_hit = True
                if fwd_proj >= 0.0:
                    front_hit = True
                    champ_side_sign = 1.0
                else:
                    back_hit = True
                    champ_side_sign = -1.0

        in_death_realm = any(ch.morde_r_rem > 0.0 for ch in self.champs)
        if not in_death_realm:
            for m in self.minions:
                if m.side != c.side and m.hp > 0.0:
                    dx = m.pos - c.pos
                    dy = (m.lat - c.lat) * half_w
                    fwd_proj = dx * cos_f + dy * sin_f
                    perp_dist = abs(-dx * sin_f + dy * cos_f)
                    if abs(fwd_proj) <= SETT_E_RANGE and perp_dist <= SETT_E_HALF_WIDTH:
                        if fwd_proj >= 0.0:
                            front_hit = True
                            hit_minions.append((m, 1.0))
                        else:
                            back_hit = True
                            hit_minions.append((m, -1.0))

        stunned = front_hit and back_hit
        dealt = 0.0
        if champ_hit and not opp.is_dead:
            if opp.champion_key == "Fiora" and opp.fiora_w_parry_rem > 0.0:
                opp.fiora_w_parried_cc = True
            else:
                pull_d = 0.012 * champ_side_sign
                opp.pos = max(0.03, min(0.97, c.pos + cos_f * pull_d))
                opp.lat = max(-0.95, min(0.95, c.lat + (sin_f * pull_d) / half_w))
                opp.in_bush = bush_index(opp.pos, opp.lat) >= 0
                opp.recall_channel = 0.0
                dealt = self._deal_damage_to_champ(c.side, opp, e_raw, damage_type="physical")
                if not opp.is_dead and dealt > 0.0:
                    ten = opp.tenacity_mult()
                    if stunned:
                        opp.suppress_rem = max(opp.suppress_rem, 1.0 * ten)
                    else:
                        opp.slow_rem = max(opp.slow_rem, 0.5 * ten)

        for m, sign in hit_minions:
            pull_d = 0.012 * sign
            m.pos = max(0.05, min(0.95, c.pos + cos_f * pull_d))
            m.lat = max(-0.55, min(0.55, c.lat + (sin_f * pull_d) / half_w))
            m.hp -= e_raw
            if m.hp <= 0.0:
                self._award_minion_death(m, killer_side=c.side)

        self._log_replay_event({
            "type": "cast",
            "side": c.side,
            "skill": "E",
            "pos": round(c.pos, 4),
            "lat": round(c.lat, 3),
            "facing": round(aim_dir, 3),
            "e_range": SETT_E_RANGE,
            "hit": champ_hit or bool(hit_minions),
            "stunned": stunned,
            "dmg": round(dealt, 1),
        })

    def _cast_r_sett(self, c: ChampionState, opp: ChampionState) -> None:
        if c.r_rank <= 0 or c.r_cd > 0.0 or c.sett_w_cast_rem > 0.0 or c.silence_rem > 0.0 or opp.is_dead:
            return
        if opp.camille_r_untargetable_rem > 0.0:
            return
        if not self._can_see(c, opp) or dist_2d(c.pos, c.lat, opp.pos, opp.lat) > SETT_R_RANGE:
            return
        c.r_cd = c.kit.r_cd[c.r_rank - 1] * c.cdr_mult()
        self._trigger_spellblade(c)
        self._face_target(c, opp.pos, opp.lat)
        if opp.champion_key == "Fiora" and opp.fiora_w_parry_rem > 0.0:
            opp.fiora_w_parried_cc = True
            self._log_replay_event({
                "type": "cast",
                "side": c.side,
                "skill": "R",
                "pos": round(c.pos, 4),
                "lat": round(c.lat, 3),
                "tx": round(opp.pos, 4),
                "tlat": round(opp.lat, 3),
                "hit": False,
                "dmg": 0.0,
            })
            return
        half_w = LANE_WIDTH_NORM * 0.5
        from_pos, from_lat = c.pos, c.lat
        cos_f = math.cos(c.facing)
        sin_f = math.sin(c.facing)
        slam_pos = max(0.04, min(0.96, opp.pos + cos_f * SETT_R_CARRY))
        slam_lat = max(-0.92, min(0.92, opp.lat + (sin_f * SETT_R_CARRY) / half_w))
        c.pos, c.lat = slam_pos, slam_lat
        opp.pos, opp.lat = slam_pos, slam_lat
        c.in_bush = bush_index(c.pos, c.lat) >= 0
        opp.in_bush = bush_index(opp.pos, opp.lat) >= 0
        opp.recall_channel = 0.0
        # Official LoL: 1.0s airborne carry suppresses target and locks Sett during carry animation
        opp.suppress_rem = max(opp.suppress_rem, 1.0)
        c.suppress_rem = max(c.suppress_rem, 0.85)
        r_raw = (
            200.0
            + 100.0 * max(0, c.r_rank - 1)
            + 1.20 * c.bonus_ad()
            + (0.40 + 0.10 * max(0, c.r_rank - 1)) * opp.bonus_hp()
        )
        dealt = self._deal_damage_to_champ(c.side, opp, r_raw, damage_type="physical", is_targeted=True)
        if not opp.is_dead:
            opp.slow_rem = max(opp.slow_rem, 1.0 * opp.tenacity_mult())
        for m in self.minions:
            if m.side != c.side and m.hp > 0.0 and dist_2d(m.pos, m.lat, slam_pos, slam_lat) <= SETT_R_SPLASH_RADIUS:
                m.hp -= r_raw * 0.75
                if m.hp <= 0.0:
                    self._award_minion_death(m, killer_side=c.side)
        self._try_cast_ignite(c, opp)
        self._log_replay_event({
            "type": "dash",
            "side": c.side,
            "from": round(from_pos, 4),
            "from_lat": round(from_lat, 3),
            "to": round(slam_pos, 4),
            "to_lat": round(slam_lat, 3),
        })
        self._log_replay_event({
            "type": "cast",
            "side": c.side,
            "skill": "R",
            "pos": round(from_pos, 4),
            "lat": round(from_lat, 3),
            "tx": round(slam_pos, 4),
            "tlat": round(slam_lat, 3),
            "dmg": round(dealt, 1),
            "hit": True,
        })

    # ------------------------------------------------------------------ #
    # Mordekaiser Authentic LoL Kit (P Darkness Rise, Q, W, E, R)        #
    # ------------------------------------------------------------------ #
    def _add_morde_passive_stack(self, c: ChampionState, opp: ChampionState) -> None:
        if c.champion_key != "Mordekaiser" or c.is_dead:
            return
        if c.morde_p_active_rem > 0.0:
            c.morde_p_active_rem = 4.0
            return
        c.morde_p_stacks = min(3, c.morde_p_stacks + 1)
        c.morde_p_stack_rem = 4.0
        if c.morde_p_stacks >= 3:
            c.morde_p_stacks = 0
            c.morde_p_stack_rem = 0.0
            c.morde_p_active_rem = 4.0
            self._log_replay_event({
                "type": "passive_proc",
                "side": c.side,
                "champ": "Mordekaiser",
                "pos": round(c.pos, 4),
                "lat": round(c.lat, 3),
            })

    def _start_morde_q_cast(self, c: ChampionState, opp: ChampionState, *, facing: float | None = None) -> None:
        if c.q_rank <= 0 or c.q_cd > 0.0 or c.morde_q_cast_rem > 0.0 or c.silence_rem > 0.0:
            return
        c.q_cd = c.kit.q_cd[c.q_rank - 1] * c.cdr_mult()
        self._trigger_spellblade(c)
        if facing is not None:
            c.facing = facing
        elif not opp.is_dead:
            self._face_target(c, opp.pos, opp.lat)
        c.morde_q_facing = c.facing
        c.morde_q_cast_rem = MORDE_Q_CAST_TIME
        self._log_replay_event({
            "type": "cast",
            "side": c.side,
            "skill": "Q_cast",
            "pos": round(c.pos, 4),
            "lat": round(c.lat, 3),
            "facing": round(c.morde_q_facing, 3),
            "q_range": MORDE_Q_RANGE,
        })

    def _resolve_morde_q_impact(self, c: ChampionState, opp: ChampionState) -> None:
        aim_dir = c.morde_q_facing
        half_w = LANE_WIDTH_NORM * 0.5
        cos_f = math.cos(aim_dir)
        sin_f = math.sin(aim_dir)
        base_q = 75.0 + 20.0 * max(0, c.q_rank - 1) + 5.0 * c.level + 0.70 * c.total_ap()
        iso_mult = 1.40 + 0.05 * max(0, c.q_rank - 1)

        champ_hit = False
        if not opp.is_dead:
            dx = opp.pos - c.pos
            dy = (opp.lat - c.lat) * half_w
            fwd_proj = dx * cos_f + dy * sin_f
            perp_dist = abs(-dx * sin_f + dy * cos_f)
            if -0.006 <= fwd_proj <= MORDE_Q_RANGE and perp_dist <= MORDE_Q_HALF_WIDTH:
                champ_hit = True

        hit_minions = []
        if c.morde_r_rem <= 0.0:
            for m in self.minions:
                if m.side != c.side and m.hp > 0.0:
                    dx = m.pos - c.pos
                    dy = (m.lat - c.lat) * half_w
                    fwd_proj = dx * cos_f + dy * sin_f
                    perp_dist = abs(-dx * sin_f + dy * cos_f)
                    if -0.006 <= fwd_proj <= MORDE_Q_RANGE and perp_dist <= MORDE_Q_HALF_WIDTH:
                        hit_minions.append(m)

        total_hits = (1 if champ_hit else 0) + len(hit_minions)
        isolated = total_hits == 1
        dmg_raw = base_q * (iso_mult if isolated else 1.0)

        dealt = 0.0
        if champ_hit and not opp.is_dead:
            dealt = self._deal_damage_to_champ(c.side, opp, dmg_raw, damage_type="magic")
            self._add_morde_passive_stack(c, opp)
        for m in hit_minions:
            m.hp -= dmg_raw
            if m.hp <= 0.0:
                self._award_minion_death(m, killer_side=c.side)

        tx = max(0.03, min(0.97, c.pos + cos_f * MORDE_Q_RANGE))
        tlat = max(-0.95, min(0.95, c.lat + (sin_f * MORDE_Q_RANGE) / half_w))
        self._log_replay_event({
            "type": "cast",
            "side": c.side,
            "skill": "Q",
            "pos": round(c.pos, 4),
            "lat": round(c.lat, 3),
            "tx": round(opp.pos if champ_hit else tx, 4),
            "tlat": round(opp.lat if champ_hit else tlat, 3),
            "facing": round(aim_dir, 3),
            "hit": champ_hit or bool(hit_minions),
            "isolated": isolated,
            "dmg": round(dealt, 1),
        })

    def _cast_w_mordekaiser(self, c: ChampionState) -> None:
        if c.w_rank <= 0 or c.silence_rem > 0.0:
            return
        # Recast: consume remaining shield to heal 40/42.5/45/47.5/50% of remaining shield
        if c.morde_w_recast_rem > 0.0 and c.shield > 0.0:
            heal_ratio = 0.40 + 0.025 * max(0, c.w_rank - 1)
            rem_shield = c.shield
            gw_mult = 0.60 if c.grievous_rem > 0.0 else 1.0
            healed = min(c.max_hp - c.hp, rem_shield * heal_ratio * gw_mult)
            c.hp += healed
            c.shield = 0.0
            c.w_shield_rem = 0.0
            c.morde_w_recast_rem = 0.0
            c.w_cd = c.kit.w_cd[c.w_rank - 1] * c.cdr_mult()
            self._log_replay_event({
                "type": "cast",
                "side": c.side,
                "skill": "W_recast",
                "pos": round(c.pos, 4),
                "lat": round(c.lat, 3),
                "healed": round(healed, 1),
            })
            return
        if c.w_cd > 0.0:
            return
        shield_val = max(c.max_hp * 0.05, c.morde_w_store)
        c.morde_w_store = 0.0
        c.shield = max(c.shield, shield_val)
        c.w_shield_rem = 4.0
        c.morde_w_recast_rem = 4.0
        self._trigger_spellblade(c)
        self._log_replay_event({
            "type": "cast",
            "side": c.side,
            "skill": "W",
            "pos": round(c.pos, 4),
            "lat": round(c.lat, 3),
            "shield": round(shield_val, 1),
        })

    def _start_morde_e_cast(self, c: ChampionState, opp: ChampionState, *, facing: float | None = None) -> None:
        if c.e_rank <= 0 or c.e_cd > 0.0 or c.morde_e_cast_rem > 0.0 or c.silence_rem > 0.0:
            return
        c.e_cd = c.kit.e_cd[c.e_rank - 1] * c.cdr_mult()
        self._trigger_spellblade(c)
        if facing is not None:
            c.facing = facing
        elif not opp.is_dead:
            self._face_target(c, opp.pos, opp.lat)
        c.morde_e_facing = c.facing
        c.morde_e_origin_pos = c.pos
        c.morde_e_origin_lat = c.lat
        c.morde_e_cast_rem = MORDE_E_DELAY
        self._log_replay_event({
            "type": "cast",
            "side": c.side,
            "skill": "E_cast",
            "pos": round(c.pos, 4),
            "lat": round(c.lat, 3),
            "facing": round(c.morde_e_facing, 3),
            "e_range": MORDE_E_RANGE,
        })

    def _resolve_morde_e_impact(self, c: ChampionState, opp: ChampionState) -> None:
        aim_dir = c.morde_e_facing
        orig_pos = c.morde_e_origin_pos
        orig_lat = c.morde_e_origin_lat
        half_w = LANE_WIDTH_NORM * 0.5
        cos_f = math.cos(aim_dir)
        sin_f = math.sin(aim_dir)
        e_raw = 70.0 + 15.0 * max(0, c.e_rank - 1) + 0.60 * c.total_ap()

        champ_hit = False
        dealt = 0.0
        if not opp.is_dead and opp.camille_r_untargetable_rem <= 0.0:
            dx = opp.pos - orig_pos
            dy = (opp.lat - orig_lat) * half_w
            fwd_proj = dx * cos_f + dy * sin_f
            perp_dist = abs(-dx * sin_f + dy * cos_f)
            if 0.0 <= fwd_proj <= MORDE_E_RANGE and perp_dist <= MORDE_E_HALF_WIDTH:
                champ_hit = True
                if opp.champion_key == "Fiora" and opp.fiora_w_parry_rem > 0.0:
                    opp.fiora_w_parried_cc = True
                else:
                    opp.pos = max(0.03, min(0.97, opp.pos - cos_f * MORDE_E_PULL))
                    opp.lat = max(-0.95, min(0.95, opp.lat - (sin_f * MORDE_E_PULL) / half_w))
                    opp.in_bush = bush_index(opp.pos, opp.lat) >= 0
                    opp.recall_channel = 0.0
                    opp.suppress_rem = max(opp.suppress_rem, 0.25)
                    dealt = self._deal_damage_to_champ(c.side, opp, e_raw, damage_type="magic")
                    if dealt > 0.0:
                        self._add_morde_passive_stack(c, opp)

        if c.morde_r_rem <= 0.0:
            for m in self.minions:
                if m.side != c.side and m.hp > 0.0:
                    dx = m.pos - orig_pos
                    dy = (m.lat - orig_lat) * half_w
                    fwd_proj = dx * cos_f + dy * sin_f
                    perp_dist = abs(-dx * sin_f + dy * cos_f)
                    if 0.0 <= fwd_proj <= MORDE_E_RANGE and perp_dist <= MORDE_E_HALF_WIDTH:
                        m.pos = max(0.05, min(0.95, m.pos - cos_f * MORDE_E_PULL))
                        m.lat = max(-0.55, min(0.55, m.lat - (sin_f * MORDE_E_PULL) / half_w))
                        m.hp -= e_raw
                        if m.hp <= 0.0:
                            self._award_minion_death(m, killer_side=c.side)

        self._log_replay_event({
            "type": "cast",
            "side": c.side,
            "skill": "E",
            "pos": round(c.pos, 4),
            "lat": round(c.lat, 3),
            "facing": round(aim_dir, 3),
            "hit": champ_hit,
            "dmg": round(dealt, 1),
        })

    def _cast_r_mordekaiser(self, c: ChampionState, opp: ChampionState) -> None:
        if c.r_rank <= 0 or c.r_cd > 0.0 or c.silence_rem > 0.0 or opp.is_dead:
            return
        if opp.camille_r_untargetable_rem > 0.0:
            return
        if not self._can_see(c, opp) or dist_2d(c.pos, c.lat, opp.pos, opp.lat) > MORDE_R_RANGE:
            return
        c.r_cd = c.kit.r_cd[c.r_rank - 1] * c.cdr_mult()
        self._trigger_spellblade(c)
        self._face_target(c, opp.pos, opp.lat)
        if opp.champion_key == "Fiora" and opp.fiora_w_parry_rem > 0.0:
            opp.fiora_w_parried_cc = True
            self._log_replay_event({
                "type": "cast",
                "side": c.side,
                "skill": "R",
                "pos": round(c.pos, 4),
                "lat": round(c.lat, 3),
                "tx": round(opp.pos, 4),
                "tlat": round(opp.lat, 3),
                "hit": False,
            })
            return

        # Official LoL: steal 10% of target's core stats for 7.0s (kept until respawn if killed in Realm)
        steal_hp = opp.computed_max_hp() * 0.10
        steal_ad = opp.total_ad() * 0.10
        steal_ap = opp.total_ap() * 0.10
        steal_armor = opp.total_armor() * 0.10
        steal_mr = opp.total_mr() * 0.10

        c.morde_stolen_hp = steal_hp
        c.morde_stolen_ad = steal_ad
        c.morde_stolen_ap = steal_ap
        c.morde_stolen_armor = steal_armor
        c.morde_stolen_mr = steal_mr
        c.morde_r_stat_rem = MORDE_R_DURATION
        c.morde_r_rem = MORDE_R_DURATION
        c.morde_r_center_pos = max(0.08, min(0.92, (c.pos + opp.pos) * 0.5))
        c.morde_r_center_lat = max(-0.70, min(0.70, (c.lat + opp.lat) * 0.5))

        opp.morde_lost_hp = steal_hp
        opp.morde_lost_ad = steal_ad
        opp.morde_lost_ap = steal_ap
        opp.morde_lost_armor = steal_armor
        opp.morde_lost_mr = steal_mr
        opp.morde_r_debuff_rem = MORDE_R_DURATION

        c.max_hp = c.computed_max_hp()
        c.hp = min(c.max_hp, c.hp + steal_hp)
        opp.max_hp = opp.computed_max_hp()
        opp.hp = min(opp.max_hp, opp.hp)

        opp.slow_rem = max(opp.slow_rem, 0.5 * opp.tenacity_mult())
        self._add_morde_passive_stack(c, opp)
        self._try_cast_ignite(c, opp)
        self._log_replay_event({
            "type": "cast",
            "side": c.side,
            "skill": "R",
            "pos": round(c.pos, 4),
            "lat": round(c.lat, 3),
            "tx": round(opp.pos, 4),
            "tlat": round(opp.lat, 3),
            "cx": round(c.morde_r_center_pos, 4),
            "clat": round(c.morde_r_center_lat, 3),
            "steal_hp": round(steal_hp, 1),
            "hit": True,
        })
