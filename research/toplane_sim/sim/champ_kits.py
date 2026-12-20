from __future__ import annotations

import math

from .constants import (
    AATROX_E_DASH,
    AATROX_Q1_RANGE,
    AATROX_Q2_RANGE,
    AATROX_Q3_CENTER_OFFSET,
    AATROX_Q3_RADIUS,
    AATROX_Q3_RANGE,
    AATROX_Q3_SWEET_RADIUS,
    AATROX_W_RANGE,
    KSANTE_Q_RANGE,
    LANE_WIDTH_NORM,
    MELEE_RANGE,
    R_KSANTE_RANGE,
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
        base_cd = c.kit.q_cd[c.q_rank - 1] * c.cdr_mult()
        c.q_cd = base_cd * (0.65 if c.ksante_all_out_rem > 0.0 else 1.0)
        is_q3 = c.ksante_q_stacks >= 2
        if is_q3:
            c.ksante_q_stacks = 0
            c.ksante_q_window = 0.0
        else:
            c.ksante_q_stacks += 1
            c.ksante_q_window = 6.0

        dist = dist_2d(c.pos, c.lat, opp.pos, opp.lat)
        if not opp.is_dead:
            self._face_target(c, opp.pos, opp.lat)

        hit = False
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
                c.hp = min(c.max_hp, c.hp + dealt * 0.10)
            c.ksante_mark_rem = 4.0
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
            if m.side != c.side and dist_2d(m.pos, m.lat, c.pos, c.lat) <= KSANTE_Q_RANGE:
                m.hp -= minion_dmg
                if m.hp <= 0.0:
                    self._award_minion_death(m, killer_side=c.side)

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
            raw = (
                40.0
                + 20.0 * (c.w_rank - 1)
                + 0.40 * (c.bonus_armor() + c.bonus_mr())
                + 0.05 * opp.max_hp
            )
            dealt = self._deal_damage_to_champ(
                c.side,
                opp,
                raw,
                damage_type="physical",
                armor_pen_pct=0.20 if c.ksante_all_out_rem > 0.0 else 0.0,
            )
            if c.ksante_all_out_rem > 0.0 and dealt > 0.0:
                c.hp = min(c.max_hp, c.hp + dealt * 0.10)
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
        c.q_cd = 0.0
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
        )
        c.hp = min(c.max_hp, c.hp + dealt * 0.10)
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

    def _cast_q_aatrox(
        self,
        c: ChampionState,
        opp: ChampionState,
        *,
        with_e_dash: bool = False,
    ) -> None:
        if c.q_rank <= 0 or c.q_cd > 0.0 or c.silence_rem > 0.0:
            return
        stage = max(0, min(2, c.aatrox_q_stage))
        q_ranges = (AATROX_Q1_RANGE, AATROX_Q2_RANGE, AATROX_Q3_RANGE)
        sweet_mins = (0.036, 0.028, 0.0)
        sweet_maxs = (AATROX_Q1_RANGE, AATROX_Q2_RANGE, AATROX_Q3_SWEET_RADIUS)
        stage_mults = (1.0, 1.25, 1.50)

        q_range = q_ranges[stage]
        stage_mult = stage_mults[stage]
        if stage < 2:
            c.aatrox_q_stage = stage + 1
            c.aatrox_q_window = 4.0
            c.q_cd = 0.85
        else:
            c.aatrox_q_stage = 0
            c.aatrox_q_window = 0.0
            c.q_cd = c.kit.q_cd[c.q_rank - 1] * c.cdr_mult()

        # Authentic LoL QE: E dash triggers *during* Q windup to reposition the Q sweet-spot
        # and track lateral sidesteps (unlike EQ, which cannot cancel E dash into Q).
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

        dist = dist_2d(c.pos, c.lat, opp.pos, opp.lat)
        ref_pos, ref_lat = opp.pos, opp.lat
        if stage == 0 and not qe_used and getattr(self, "_subtick_start_pos", None):
            ref_pos, ref_lat = self._subtick_start_pos[1 - c.side]
        if not opp.is_dead:
            self._face_target(c, ref_pos, ref_lat)

        base_dmg = (10.0 + 15.0 * (c.q_rank - 1)) + (0.60 + 0.05 * (c.q_rank - 1)) * c.total_ad()
        hit = False
        sweet_spot = False
        q1_aligned = True
        q3_cx = c.pos
        q3_clat = c.lat
        if stage == 2:
            # Q3 slams in a circle centered in front of Aatrox (LoL: 200u offset, 300u outer / 180u sweetspot = 60% radius)
            q3_cx = c.pos + math.cos(c.facing) * AATROX_Q3_CENTER_OFFSET
            q3_clat = c.lat + (math.sin(c.facing) * AATROX_Q3_CENTER_OFFSET) / (LANE_WIDTH_NORM * 0.5)
        if stage == 0 and not qe_used and not opp.is_dead and getattr(self, "_subtick_start_pos", None):
            dx = opp.pos - c.pos
            dy = (opp.lat - c.lat) * (LANE_WIDTH_NORM * 0.5)
            cos_f = math.cos(c.facing)
            sin_f = math.sin(c.facing)
            fwd_proj = dx * cos_f + dy * sin_f
            perp_dist = abs(-dx * sin_f + dy * cos_f)
            q1_aligned = (-0.006 <= fwd_proj <= q_range) and (perp_dist <= 0.022)
        if not opp.is_dead:
            if stage == 2:
                d_q3 = dist_2d(q3_cx, q3_clat, opp.pos, opp.lat)
                in_hit = d_q3 <= AATROX_Q3_RADIUS
                is_sweet = d_q3 <= AATROX_Q3_SWEET_RADIUS
            else:
                in_hit = dist <= q_range and q1_aligned
                is_sweet = sweet_mins[stage] <= dist <= sweet_maxs[stage]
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
            if m.side != c.side:
                m_dist = (
                    dist_2d(m.pos, m.lat, q3_cx, q3_clat)
                    if stage == 2
                    else dist_2d(m.pos, m.lat, c.pos, c.lat)
                )
                m_lim = AATROX_Q3_RADIUS if stage == 2 else q_range
                if m_dist <= m_lim:
                    m.hp -= minion_dmg
                    if m.hp <= 0.0:
                        self._award_minion_death(m, killer_side=c.side)

        q_ev: dict[str, object] = {
            "type": "cast",
            "side": c.side,
            "skill": ("Q1", "Q2", "Q3")[stage],
            "pos": round(c.pos, 4),
            "lat": round(c.lat, 3),
            "tx": round(opp.pos, 4),
            "tlat": round(opp.lat, 3),
            "facing": round(c.facing, 3),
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

    def _cast_w_aatrox(self, c: ChampionState, opp: ChampionState) -> None:
        hit = False
        if not opp.is_dead:
            self._face_target(c, opp.pos, opp.lat)
        dist = dist_2d(c.pos, c.lat, opp.pos, opp.lat)
        if not opp.is_dead and dist <= AATROX_W_RANGE:
            hit = True
            raw = 30.0 + 10.0 * (c.w_rank - 1) + 0.40 * c.total_ad()
            dealt = self._deal_damage_to_champ(c.side, opp, raw, damage_type="physical")
            self._aatrox_vamp_heal(c, dealt)
            self._apply_eclipse_proc(c, opp)
            c.aatrox_passive_cd = max(0.0, c.aatrox_passive_cd - 2.0)
            ten = opp.tenacity_mult()
            opp.slow_rem = max(opp.slow_rem, 1.5 * ten)
            c.aatrox_w_tether_rem = 1.5
            c.aatrox_w_anchor_pos = opp.pos
            c.aatrox_w_anchor_lat = opp.lat
        if (c.hp / max(1.0, c.max_hp)) < 0.45 and not opp.is_dead:
            dx = opp.pos - c.pos
            c.pos = max(0.04, min(0.96, c.pos - math.copysign(0.008, dx if abs(dx) > 1e-4 else self._dir_forward(c.side))))
            c.in_bush = bush_index(c.pos, c.lat) >= 0
        w_ev = {
            "type": "cast",
            "side": c.side,
            "skill": "W",
            "pos": round(c.pos, 4),
            "lat": round(c.lat, 3),
            "tx": round(opp.pos, 4),
            "tlat": round(opp.lat, 3),
            "facing": round(c.facing, 3),
            "w_range": AATROX_W_RANGE,
            "hit": hit,
        }
        if hit:
            w_ev["anchor_pos"] = round(c.aatrox_w_anchor_pos, 4)
            w_ev["anchor_lat"] = round(c.aatrox_w_anchor_lat, 3)
        self._log_replay_event(w_ev)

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
        self._deal_damage_to_champ(c.side, opp, raw, damage_type="magic")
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
