from __future__ import annotations

import math

from .constants import (
    AMBESSA_E_RANGE,
    AMBESSA_Q1_RANGE,
    AMBESSA_Q2_RANGE,
    GAREN_Q_RANGE,
    GAREN_R_RANGE,
    LANE_WIDTH_NORM,
    R_AMBESSA_RANGE,
)
from .entities import (
    ChampionState,
    bush_index,
    dist_2d,
)


class AbilitiesMixin:
    """Shared ability dispatchers, Garen/Ambessa kits, and Ignite."""

    def _face_target(self, c: ChampionState, tx: float, tlat: float) -> None:
        dx = tx - c.pos
        dy = (tlat - c.lat) * (LANE_WIDTH_NORM * 0.5)
        if abs(dx) > 1e-6 or abs(dy) > 1e-6:
            c.facing = math.atan2(dy, dx)

    def _ambessa_passive_dash(self, c: ChampionState, opp: ChampionState) -> None:
        if c.champion_key != "Ambessa" or c.is_dead or c.suppress_rem > 0.0 or opp.is_dead:
            return
        fwd = self._dir_forward(c.side)
        old_pos, old_lat = c.pos, c.lat
        lat_sign = -1.0 if opp.lat >= c.lat else 1.0
        if opp.e_spin_rem > 0.0 or (c.hp / max(1.0, c.max_hp)) < 0.55:
            c.pos = max(0.03, min(0.97, c.pos - 0.024 * fwd))
            c.lat = max(-0.90, min(0.90, c.lat + 0.36 * lat_sign))
            c.in_bush = bush_index(c.pos, c.lat) >= 0
            self._face_target(c, opp.pos, opp.lat)
            self._log_replay_event({
                "type": "dash",
                "side": c.side,
                "from": round(old_pos, 4),
                "from_lat": round(old_lat, 3),
                "to": round(c.pos, 4),
                "to_lat": round(c.lat, 3),
            })
        elif (opp.hp / max(1.0, opp.max_hp)) < 0.35:
            c.pos = max(0.03, min(0.97, c.pos + 0.020 * fwd))
            c.lat = max(-0.90, min(0.90, c.lat + 0.28 * (-lat_sign if abs(c.lat) > 0.65 else lat_sign)))
            c.in_bush = bush_index(c.pos, c.lat) >= 0
            self._face_target(c, opp.pos, opp.lat)
            self._log_replay_event({
                "type": "dash",
                "side": c.side,
                "from": round(old_pos, 4),
                "from_lat": round(old_lat, 3),
                "to": round(c.pos, 4),
                "to_lat": round(c.lat, 3),
            })

    def _apply_eclipse_proc(self, c: ChampionState, opp: ChampionState) -> None:
        if c.has_item(6692) and not opp.is_dead and c.eclipse_cd <= 0.0:
            c.eclipse_cd = 6.0
            armor_pen = 0.12 * c.ambessa_r_passive if c.champion_key == "Ambessa" else 0.0
            self._deal_damage_to_champ(
                c.side,
                opp,
                0.06 * opp.max_hp,
                damage_type="physical",
                armor_pen_pct=armor_pen,
            )
            c.w_shield_rem = max(c.w_shield_rem, 1.5)
            c.shield = max(c.shield, 120.0)

    def _cast_q(self, c: ChampionState, opp: ChampionState) -> None:
        if c.q_rank <= 0 or c.q_cd > 0.0 or c.silence_rem > 0.0:
            return
        if c.champion_key == "KSante":
            self._cast_q_ksante(c, opp)
            return
        if c.champion_key == "Aatrox":
            self._cast_q_aatrox(c, opp)
            return
        if c.champion_key == "Teemo":
            self._cast_q_teemo(c, opp)
            return
        if c.champion_key == "Camille":
            self._cast_q_camille(c, opp)
            return
        if c.champion_key == "Darius":
            self._start_darius_q_cast(c, opp)
            return
        if c.champion_key == "Fiora":
            self._cast_q_fiora(c, opp)
            return
        if c.champion_key == "Sett":
            self._cast_q_sett(c)
            return
        if c.champion_key == "Mordekaiser":
            self._start_morde_q_cast(c, opp)
            return
        if c.champion_key == "Garen":
            if c.resource < c.kit.q_cost:
                return
            c.resource -= c.kit.q_cost
            c.q_cd = c.kit.q_cd[c.q_rank - 1] * c.cdr_mult()
            c.slow_rem = 0.0
            aa_reset = c.aa_cd > 0.05
            c.aa_cd = 0.0
            c.garen_q_buff_rem = 4.5
            ms_durations = (1.0, 1.65, 2.3, 2.95, 3.6)
            c.garen_q_ms_rem = ms_durations[max(0, min(4, c.q_rank - 1))]
            self._log_replay_event({
                "type": "cast",
                "side": c.side,
                "skill": "Q",
                "pos": round(c.pos, 4),
                "lat": round(c.lat, 3),
                "buff": True,
                "aa_reset": aa_reset,
            })
            return

        # Ambessa Q1 -> Q2
        is_q2 = c.ambessa_q2_window > 0.0
        if not is_q2 and c.resource < c.kit.q_cost:
            return
        if is_q2:
            c.ambessa_q2_window = 0.0
            c.q_cd = c.kit.q_cd[c.q_rank - 1] * c.cdr_mult()
        else:
            c.resource -= c.kit.q_cost

        c.ambessa_passive_charges = min(3, c.ambessa_passive_charges + 1)
        dist = dist_2d(c.pos, c.lat, opp.pos, opp.lat)
        ref_pos, ref_lat = opp.pos, opp.lat
        if is_q2 and getattr(self, "_subtick_start_pos", None):
            ref_pos, ref_lat = self._subtick_start_pos[1 - c.side]
        if not opp.is_dead:
            self._face_target(c, ref_pos, ref_lat)

        hit = False
        minion_hit = False
        sweet_spot = False
        if is_q2 and not opp.is_dead:
            dx = opp.pos - c.pos
            dy = (opp.lat - c.lat) * (LANE_WIDTH_NORM * 0.5)
            cos_f = math.cos(c.facing)
            sin_f = math.sin(c.facing)
            fwd_proj = dx * cos_f + dy * sin_f
            perp_dist = abs(-dx * sin_f + dy * cos_f)
            q2_hit = (-0.006 <= fwd_proj <= AMBESSA_Q2_RANGE) and (perp_dist <= 0.022)
        else:
            q2_hit = False

        if not opp.is_dead and ((is_q2 and q2_hit) or (not is_q2 and dist <= AMBESSA_Q1_RANGE)):
            hit = True
            if is_q2:
                raw = (
                    45.0
                    + 22.0 * (c.q_rank - 1)
                    + 0.55 * c.bonus_ad()
                    + (0.035 + 0.005 * c.q_rank) * opp.max_hp
                )
            else:
                sweet_spot = dist >= 0.028
                raw = (
                    30.0
                    + 15.0 * (c.q_rank - 1)
                    + 0.35 * c.bonus_ad()
                    + 0.025 * opp.max_hp
                ) * (1.50 if sweet_spot else 1.0)
            dealt = self._deal_damage_to_champ(
                c.side,
                opp,
                raw,
                damage_type="physical",
                armor_pen_pct=0.10 * c.ambessa_r_passive,
            )
            if c.ambessa_r_passive > 0 and dealt > 0.0:
                gw_m = 0.60 if c.grievous_rem > 0.0 else 1.0
                c.hp = min(c.max_hp, c.hp + dealt * 0.10 * gw_m)
            if is_q2:
                self._apply_eclipse_proc(c, opp)
        for m in self.minions:
            if m.side != c.side and m.hp > 0.0 and dist_2d(m.pos, m.lat, c.pos, c.lat) <= AMBESSA_Q1_RANGE:
                minion_hit = True
                m.hp -= 52.0 + 22.0 * (c.q_rank - 1) + 0.55 * c.bonus_ad()
                if m.hp <= 0.0:
                    self._award_minion_death(m, killer_side=c.side)
        if not is_q2:
            if hit or minion_hit:
                c.q_cd = 1.0
                c.ambessa_q2_window = 3.5
            else:
                c.q_cd = c.kit.q_cd[c.q_rank - 1] * c.cdr_mult()
                c.ambessa_q2_window = 0.0
        self._log_replay_event({
            "type": "cast",
            "side": c.side,
            "skill": "Q2" if is_q2 else "Q1",
            "pos": round(c.pos, 4),
            "lat": round(c.lat, 3),
            "tx": round(ref_pos, 4),
            "tlat": round(ref_lat, 3),
            "facing": round(c.facing, 3),
            "hit": hit,
            "sweet_spot": sweet_spot,
        })
        self._ambessa_passive_dash(c, opp)

    def _cast_w(self, c: ChampionState) -> None:
        if c.w_rank <= 0 or c.w_cd > 0.0 or c.silence_rem > 0.0:
            return
        if c.champion_key == "Camille":
            self._start_camille_w_cast(c, self.champs[1 - c.side])
            return
        if c.champion_key == "Darius":
            self._cast_w_darius(c)
            return
        if c.champion_key == "Fiora":
            self._start_fiora_w_parry(c, self.champs[1 - c.side])
            return
        if c.champion_key == "Sett":
            self._start_sett_w_cast(c, self.champs[1 - c.side])
            return
        if c.champion_key == "Mordekaiser":
            self._cast_w_mordekaiser(c)
            return
        if c.resource < c.kit.w_cost:
            return
        c.resource -= c.kit.w_cost
        c.w_cd = c.kit.w_cd[c.w_rank - 1] * c.cdr_mult()

        if c.champion_key == "Garen":
            c.w_dr_rem = 4.0
            c.w_shield_rem = 0.75
            c.garen_w_tenacity_rem = 0.75
            c.shield = max(c.shield, 65.0 + 20.0 * (c.w_rank - 1) + 0.18 * c.bonus_hp())
            self._log_replay_event({
                "type": "cast",
                "side": c.side,
                "skill": "W",
                "pos": round(c.pos, 4),
                "lat": round(c.lat, 3),
            })
        elif c.champion_key == "KSante":
            self._cast_w_ksante(c, self.champs[1 - c.side])
        elif c.champion_key == "Aatrox":
            if c.aatrox_q_cast_rem > 0.0:
                c.w_cd = 0.0
                return
            self._cast_w_aatrox(c, self.champs[1 - c.side])
        elif c.champion_key == "Teemo":
            self._cast_w_teemo(c)
        else:
            c.ambessa_passive_charges = min(3, c.ambessa_passive_charges + 1)
            c.w_shield_rem = 1.5
            c.w_counter_ready = True
            c.shield = max(c.shield, 75.0 + 30.0 * (c.w_rank - 1) + 1.40 * c.bonus_ad())
            self._log_replay_event({
                "type": "cast",
                "side": c.side,
                "skill": "W",
                "pos": round(c.pos, 4),
                "lat": round(c.lat, 3),
            })
            self._ambessa_passive_dash(c, self.champs[1 - c.side])

    def _cast_e(self, c: ChampionState, opp: ChampionState) -> None:
        if c.e_rank <= 0 or c.e_cd > 0.0 or c.silence_rem > 0.0:
            return
        if c.champion_key == "Camille":
            self._cast_e_camille(c, opp)
            return
        if c.champion_key == "Darius":
            self._cast_e_darius(c, opp)
            return
        if c.champion_key == "Fiora":
            self._cast_e_fiora(c)
            return
        if c.champion_key == "Sett":
            self._cast_e_sett(c, opp)
            return
        if c.champion_key == "Mordekaiser":
            self._start_morde_e_cast(c, opp)
            return
        if c.resource < c.kit.e_cost:
            return
        c.resource -= c.kit.e_cost
        c.e_cd = c.kit.e_cd[c.e_rank - 1] * c.cdr_mult()

        if c.champion_key == "Garen":
            c.e_spin_rem = 3.0
            c.garen_e_hits = 0
            c.garen_e_pr_credited = False
            self._log_replay_event({
                "type": "cast",
                "side": c.side,
                "skill": "E",
                "pos": round(c.pos, 4),
                "lat": round(c.lat, 3),
            })
        elif c.champion_key == "KSante":
            self._cast_e_ksante(c, opp)
        elif c.champion_key == "Aatrox":
            self._cast_e_aatrox(c, opp)
        elif c.champion_key == "Teemo":
            # Toxic Shot is passive-only; EXTENDED_E represents sustained ranged kiting pressure
            c.e_cd = 0.0
            return
        else:
            c.ambessa_passive_charges = min(3, c.ambessa_passive_charges + 1)
            hit = False
            if dist_2d(c.pos, c.lat, opp.pos, opp.lat) <= AMBESSA_E_RANGE and not opp.is_dead:
                hit = True
                raw = 55.0 + 28.0 * (c.e_rank - 1) + 0.65 * c.bonus_ad()
                dealt = self._deal_damage_to_champ(
                    c.side,
                    opp,
                    raw,
                    damage_type="physical",
                    armor_pen_pct=0.10 * c.ambessa_r_passive,
                )
                opp.slow_rem = max(opp.slow_rem, 1.5 * opp.tenacity_mult())
                if c.ambessa_r_passive > 0 and dealt > 0.0:
                    gw_m = 0.60 if c.grievous_rem > 0.0 else 1.0
                    c.hp = min(c.max_hp, c.hp + dealt * 0.10 * gw_m)
                self._apply_eclipse_proc(c, opp)
            for m in self.minions:
                if m.side != c.side and m.hp > 0.0 and dist_2d(m.pos, m.lat, c.pos, c.lat) <= AMBESSA_E_RANGE:
                    m.hp -= 50.0 + 22.0 * (c.e_rank - 1) + 0.50 * c.bonus_ad()
                    if m.hp <= 0.0:
                        self._award_minion_death(m, killer_side=c.side)
            self._log_replay_event({
                "type": "cast",
                "side": c.side,
                "skill": "E",
                "pos": round(c.pos, 4),
                "lat": round(c.lat, 3),
                "hit": hit,
            })
            self._ambessa_passive_dash(c, opp)

    def _try_cast_ignite(self, c: ChampionState, opp: ChampionState) -> None:
        if (
            c.summoner_spell == "ignite"
            and c.ignite_cd <= 0.0
            and not opp.is_dead
            and self._can_see(c, opp)
            and dist_2d(c.pos, c.lat, opp.pos, opp.lat) <= 0.065
            and (opp.hp / max(1.0, opp.max_hp)) < 0.45
        ):
            self._reveal_if_in_bush(c)
            c.ignite_cd = 180.0
            opp.ignite_dot_rem = 5.0
            opp.ignite_dps = (70.0 + 20.0 * c.level) / 5.0
            opp.grievous_rem = 5.0

    def _cast_r(self, c: ChampionState, opp: ChampionState) -> None:
        if c.r_rank <= 0 or c.r_cd > 0.0 or c.silence_rem > 0.0:
            return
        if c.champion_key == "Aatrox":
            self._cast_r_aatrox(c, opp)
            return
        if c.champion_key == "Teemo":
            self._cast_r_teemo(c, opp)
            return
        if opp.is_dead:
            return
        dist = dist_2d(c.pos, c.lat, opp.pos, opp.lat)
        if c.champion_key == "Garen":
            if dist > GAREN_R_RANGE or not self._can_see(c, opp):
                return
            self._face_target(c, opp.pos, opp.lat)
            c.r_cd = c.kit.r_cd[c.r_rank - 1] * c.cdr_mult()
            missing_hp = max(0.0, opp.max_hp - opp.hp)
            raw = 150.0 + 150.0 * (c.r_rank - 1) + (0.25 + 0.05 * (c.r_rank - 1)) * missing_hp
            tx, tlat = opp.pos, opp.lat
            self._deal_damage_to_champ(c.side, opp, raw, damage_type="true", is_targeted=True)
            self._try_cast_ignite(c, opp)
            self._log_replay_event({
                "type": "cast",
                "side": c.side,
                "skill": "R",
                "pos": round(c.pos, 4),
                "lat": round(c.lat, 3),
                "tx": round(tx, 4),
                "tlat": round(tlat, 3),
                "hit": True,
            })
        elif c.champion_key == "KSante":
            self._cast_r_ksante(c, opp)
        elif c.champion_key == "Camille":
            self._cast_r_camille(c, opp)
        elif c.champion_key == "Darius":
            self._cast_r_darius(c, opp)
        elif c.champion_key == "Fiora":
            self._cast_r_fiora(c, opp)
        elif c.champion_key == "Sett":
            self._cast_r_sett(c, opp)
        elif c.champion_key == "Mordekaiser":
            self._cast_r_mordekaiser(c, opp)
        else:
            if dist > R_AMBESSA_RANGE:
                return
            self._face_target(c, opp.pos, opp.lat)
            c.r_cd = c.kit.r_cd[c.r_rank - 1] * c.cdr_mult()
            c.ambessa_r_passive = max(c.ambessa_r_passive, c.r_rank)
            c.ambessa_passive_charges = min(3, c.ambessa_passive_charges + 1)
            from_pos, from_lat = c.pos, c.lat
            # Dash right behind/onto opponent in 2D
            c.pos = max(0.04, min(0.96, opp.pos + 0.01 * self._dir_forward(c.side)))
            c.lat = max(-0.95, min(0.95, opp.lat))
            c.in_bush = bush_index(c.pos, c.lat) >= 0
            opp.suppress_rem = max(opp.suppress_rem, 0.75)
            raw = 125.0 + 100.0 * (c.r_rank - 1) + 0.80 * c.bonus_ad()
            dealt = self._deal_damage_to_champ(
                c.side,
                opp,
                raw,
                damage_type="physical",
                armor_pen_pct=0.10 * c.ambessa_r_passive,
            )
            if dealt > 0.0:
                gw_m = 0.60 if c.grievous_rem > 0.0 else 1.0
                c.hp = min(c.max_hp, c.hp + dealt * 0.15 * gw_m)
            self._try_cast_ignite(c, opp)
            self._apply_eclipse_proc(c, opp)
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
