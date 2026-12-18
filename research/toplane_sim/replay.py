from __future__ import annotations

import html
import json
from pathlib import Path
from typing import Any, Callable

from .champions import ITEMS
from .mechanics import ACTION_NAMES, SIM_VERSION, XP_THRESHOLDS, TopLaneSimEngine


def record_episode_replay(
    engine: TopLaneSimEngine,
    blue_policy: Callable[[list[float], list[bool], TopLaneSimEngine, int], int],
    red_policy: Callable[[list[float], list[bool], TopLaneSimEngine, int], int],
    *,
    seed: int | None = None,
) -> dict[str, Any]:
    """Run one episode with replay recording enabled and return a JSON-serializable payload."""
    prev_flag = engine.record_replay
    engine.record_replay = True
    try:
        engine.reset(seed=seed)
        done = False
        while not done:
            obs_b = engine.get_observation(0)
            mask_b = engine.get_action_mask(0)
            obs_r = engine.get_observation(1)
            mask_r = engine.get_action_mask(1)

            act_b = int(blue_policy(obs_b, mask_b, engine, 0))
            act_r = int(red_policy(obs_r, mask_r, engine, 1))
            _, _, terminated, truncated, _ = engine.step(act_b, act_r, agent_side=0)
            done = terminated or truncated

        frames = list(engine.replay_frames)
    finally:
        engine.record_replay = prev_flag

    return {
        "meta": {
            "sim_version": SIM_VERSION,
            "decision_dt": engine.decision_dt,
            "frame_stack": engine.frame_stack,
            "blue_champ": engine.blue_champ_key,
            "red_champ": engine.red_champ_key,
            "seed": engine.base_seed,
            "duration_sec": round(engine.t, 1),
            "summary": engine.export_timeline_record(side=0),
            "runes": [
                {
                    "keystone": c.runes.keystone,
                    "secondary": c.runes.secondary_defense,
                    "shards": [c.runes.shard_offense, c.runes.shard_flex, c.runes.shard_defense],
                    "label": c.runes.summary(),
                }
                for c in engine.champs
            ],
            "xp_thresholds": list(XP_THRESHOLDS),
        },
        "action_names": list(ACTION_NAMES),
        "items": {str(iid): spec.name for iid, spec in ITEMS.items()},
        "frames": frames,
    }


_HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="ja">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>__TITLE__</title>
  <style>
    :root {
      --bg: #0b1120;
      --panel: #111827;
      --border: #1f2937;
      --text: #e5e7eb;
      --muted: #9ca3af;
      --blue: #3b82f6;
      --red: #ef4444;
      --gold: #f59e0b;
      --green: #10b981;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      background: var(--bg);
      color: var(--text);
      padding: 16px;
    }
    .container { max-width: 1280px; margin: 0 auto; display: flex; flex-direction: column; gap: 12px; }
    .topbar {
      display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between;
      background: var(--panel); border: 1px solid var(--border); border-radius: 10px; padding: 12px 18px;
      gap: 12px;
    }
    .title { font-size: 16px; font-weight: 700; }
    .scoreboard { display: flex; align-items: center; gap: 18px; font-variant-numeric: tabular-nums; font-size: 14px; }
    .clock { font-size: 20px; font-weight: 800; color: #f8fafc; background: #1e293b; padding: 4px 12px; border-radius: 6px; }
    .pill-blue { color: #93c5fd; font-weight: 700; }
    .pill-red { color: #fca5a5; font-weight: 700; }
    .pill-gold { color: #fcd34d; font-weight: 700; }
    .canvas-wrap {
      background: var(--panel); border: 1px solid var(--border); border-radius: 10px; padding: 10px;
    }
    canvas { width: 100%; height: auto; display: block; border-radius: 6px; background: #0f172a; }
    .controls {
      display: flex; flex-wrap: wrap; align-items: center; gap: 10px;
      background: var(--panel); border: 1px solid var(--border); border-radius: 10px; padding: 10px 14px;
    }
    button {
      background: #1e293b; color: var(--text); border: 1px solid #334155;
      border-radius: 6px; padding: 6px 12px; cursor: pointer; font-size: 13px; font-weight: 600;
    }
    button:hover { background: #334155; }
    button.active { background: #2563eb; border-color: #3b82f6; color: #fff; }
    .seek-wrap { flex: 1; min-width: 220px; position: relative; display: flex; flex-direction: column; gap: 4px; }
    input[type="range"] { width: 100%; accent-color: #3b82f6; cursor: pointer; }
    .markers { position: relative; height: 8px; width: 100%; }
    .marker { position: absolute; width: 6px; height: 8px; border-radius: 2px; transform: translateX(-50%); cursor: pointer; }
    .grid { display: grid; grid-template-columns: 1fr 1fr 1.1fr; gap: 12px; }
    @media (max-width: 960px) { .grid { grid-template-columns: 1fr; } }
    .card {
      background: var(--panel); border: 1px solid var(--border); border-radius: 10px; padding: 12px 14px;
      font-size: 13px;
    }
    .card h3 { margin: 0 0 8px 0; font-size: 14px; display: flex; justify-content: space-between; }
    .bar-bg { background: #1f2937; height: 8px; border-radius: 4px; overflow: hidden; margin: 4px 0 8px 0; }
    .bar-fill { height: 100%; transition: width 0.06s linear; }
    .cds { display: grid; grid-template-columns: repeat(5, 1fr); gap: 6px; margin: 8px 0; }
    .cd-box {
      background: #0f172a; border: 1px solid #1e293b; border-radius: 6px; padding: 5px;
      text-align: center; font-variant-numeric: tabular-nums;
    }
    .cd-ready { border-color: #2563eb; color: #93c5fd; }
    .items { display: flex; flex-wrap: wrap; gap: 5px; margin-top: 6px; }
    .item-tag { background: #1e293b; border: 1px solid #334155; border-radius: 4px; padding: 2px 6px; font-size: 11px; }
    .events-list { max-height: 220px; overflow-y: auto; display: flex; flex-direction: column; gap: 4px; }
    .ev-row {
      display: flex; gap: 8px; align-items: center; padding: 4px 6px; border-radius: 5px;
      background: #0f172a; cursor: pointer; font-size: 12px;
    }
    .ev-row:hover { background: #1e293b; }
    .ev-time { color: var(--muted); font-variant-numeric: tabular-nums; min-width: 40px; }
  </style>
</head>
<body>
<div class="container">
  <div class="topbar">
    <div class="title" id="match-title">__TITLE__</div>
    <div class="scoreboard">
      <span class="pill-blue" id="sb-blue">Blue 0/0 | 0 CS</span>
      <span class="clock" id="sb-clock">01:00</span>
      <span class="pill-red" id="sb-red">Red 0/0 | 0 CS</span>
      <span class="pill-gold" id="sb-diff">Gold Diff: +0</span>
      <span class="pill-xp" id="sb-xp-diff" style="color:#c084fc;font-weight:700;">XP Diff: +0</span>
    </div>
  </div>

  <div class="canvas-wrap">
    <canvas id="laneCanvas" width="1200" height="360"></canvas>
  </div>

  <div class="controls">
    <button id="btn-play">Pause</button>
    <button id="btn-prev">-1s</button>
    <button id="btn-next">+1s</button>
    <div class="seek-wrap">
      <input id="seek" type="range" min="0" max="1" value="0" step="1" />
      <div class="markers" id="markers"></div>
    </div>
    <button class="speed-btn" data-speed="1">1x</button>
    <button class="speed-btn active" data-speed="2">2x</button>
    <button class="speed-btn" data-speed="4">4x</button>
    <button class="speed-btn" data-speed="8">8x</button>
    <button class="speed-btn" data-speed="16">16x</button>
  </div>

  <div class="grid">
    <div class="card" id="card-blue"></div>
    <div class="card" id="card-red"></div>
    <div class="card">
      <h3><span>Key Events (Click to Jump)</span><span id="ev-count" style="color:#9ca3af"></span></h3>
      <div class="events-list" id="events-list"></div>
    </div>
  </div>
</div>

<script>
const REPLAY = __REPLAY_JSON__;
const frames = REPLAY.frames;
const actionNames = REPLAY.action_names;
const itemNames = REPLAY.items;
const XP_THRESHOLDS = (REPLAY.meta && REPLAY.meta.xp_thresholds) || [0, 280, 660, 1140, 1720, 2400, 3180, 4060, 5040, 6120, 7300];
function xpProgress(c) {
  const lvl = Math.max(1, c.lvl || 1);
  const xp = c.xp !== undefined ? c.xp : (XP_THRESHOLDS[lvl - 1] || 0);
  if (lvl >= XP_THRESHOLDS.length) return { cur: xp, need: 0, rem: 0, pct: 100, maxLvl: true };
  const prev = XP_THRESHOLDS[lvl - 1] || 0;
  const next = XP_THRESHOLDS[lvl] || prev + 1;
  const span = Math.max(1, next - prev);
  const cur = Math.max(0, xp - prev);
  const rem = Math.max(0, next - xp);
  return { cur, need: span, rem, pct: Math.min(100, (cur / span) * 100), maxLvl: false };
}

const canvas = document.getElementById("laneCanvas");
const ctx = canvas.getContext("2d");
const seek = document.getElementById("seek");
seek.max = Math.max(0, frames.length - 1);

let frameFloat = 0;
let playing = true;
let speed = 2;
let lastTs = performance.now();

function fmtTime(sec) {
  const s = Math.max(0, Math.round(sec));
  const m = Math.floor(s / 60);
  const r = s % 60;
  return String(m).padStart(2, "0") + ":" + String(r).padStart(2, "0");
}

function posToX(pos) {
  return 55 + pos * (canvas.width - 110);
}

// Build key event log and seekbar markers
const keyEvents = [];
const markersEl = document.getElementById("markers");
const evListEl = document.getElementById("events-list");
frames.forEach((f, idx) => {
  (f.events || []).forEach(ev => {
    const isKeyLv = ev.type === "level_up" && (ev.level === 2 || ev.level === 3 || ev.level === 6 || ev.level === 11);
    if (ev.type === "kill" || ev.type === "plate" || ev.type === "recall_done" || isKeyLv || (ev.type === "cast" && ev.skill === "R")) {
      keyEvents.push({ idx, t: f.t, ev });
      const pct = frames.length > 1 ? (idx / (frames.length - 1)) * 100 : 0;
      if (ev.type !== "cast") {
        const dot = document.createElement("div");
        dot.className = "marker";
        dot.style.left = pct + "%";
        dot.style.background = ev.type === "kill" ? (ev.side === 0 ? "#3b82f6" : "#ef4444") : (ev.type === "plate" ? "#f59e0b" : (ev.type === "level_up" ? "#c084fc" : "#10b981"));
        dot.title = fmtTime(f.t) + " " + (ev.type === "level_up" ? ("Lv" + ev.level + (ev.first ? " 先行" : "")) : ev.type);
        dot.onclick = () => { frameFloat = idx; seek.value = idx; };
        markersEl.appendChild(dot);
      }
    }
  });
});
document.getElementById("ev-count").textContent = keyEvents.length + " events";
keyEvents.forEach(item => {
  const row = document.createElement("div");
  row.className = "ev-row";
  const ev = item.ev;
  let desc = "";
  let col = "#e5e7eb";
  if (ev.type === "kill") {
    const who = ev.side === 0 ? REPLAY.meta.blue_champ : REPLAY.meta.red_champ;
    desc = who + " SOLO KILL";
    col = ev.side === 0 ? "#60a5fa" : "#f87171";
  } else if (ev.type === "plate") {
    const who = ev.side === 0 ? REPLAY.meta.blue_champ : REPLAY.meta.red_champ;
    desc = who + " took +" + ev.plates + " Turret Plate (+125g)";
    col = "#fbbf24";
  } else if (ev.type === "recall_done") {
    const who = ev.side === 0 ? REPLAY.meta.blue_champ : REPLAY.meta.red_champ;
    const bought = (ev.items || []).map(id => itemNames[String(id)] || id).join(", ");
    desc = who + " Recall Shop: " + (bought || "Heal");
    col = "#34d399";
  } else if (ev.type === "level_up") {
    const who = ev.side === 0 ? REPLAY.meta.blue_champ : REPLAY.meta.red_champ;
    desc = who + " Lv" + ev.level + (ev.first ? " 先行!" : "");
    col = ev.first ? "#facc15" : "#c084fc";
  } else if (ev.type === "cast") {
    const who = ev.side === 0 ? REPLAY.meta.blue_champ : REPLAY.meta.red_champ;
    desc = who + " cast R";
    col = "#c084fc";
  }
  row.innerHTML = `<span class="ev-time">${fmtTime(item.t)}</span><span style="color:${col};font-weight:600">${desc}</span>`;
  row.onclick = () => { frameFloat = item.idx; seek.value = item.idx; };
  evListEl.appendChild(row);
});

function lerp(a, b, alpha) { return a + (b - a) * alpha; }

function renderChampCard(elId, c, actionIdx, color) {
  const el = document.getElementById(elId);
  const hpPct = Math.max(0, Math.min(100, (c.hp / Math.max(1, c.max_hp)) * 100));
  const resPct = c.max_res > 0 ? Math.max(0, Math.min(100, (c.res / c.max_res) * 100)) : 0;
  const xpInfo = xpProgress(c);
  const aaCd = c.aa_cd || 0;
  const actName = actionNames[actionIdx] || "HOLD";
  const itemTags = (c.items || []).map(id => `<span class="item-tag">${itemNames[String(id)] || id}</span>`).join("");
  el.innerHTML = `
    <h3>
      <span style="color:${color}">${c.key} (Lv ${c.lvl})</span>
      <span style="color:#cbd5e1;font-size:12px">${actName}</span>
    </h3>
    <div>HP: ${Math.round(c.hp)} / ${Math.round(c.max_hp)} ${c.shield > 0 ? `(+${Math.round(c.shield)} shield)` : ""} ${c.dead ? `<b style="color:#f87171">[DEAD ${c.respawn}s]</b>` : ""}</div>
    <div class="bar-bg"><div class="bar-fill" style="width:${hpPct}%;background:${color}"></div></div>
    ${c.max_res > 0 ? `<div>Energy: ${Math.round(c.res)} / ${Math.round(c.max_res)}</div><div class="bar-bg"><div class="bar-fill" style="width:${resPct}%;background:#eab308"></div></div>` : ""}
    <div style="color:#d8b4fe;font-size:11.5px">XP: ${xpInfo.maxLvl ? "MAX" : `${xpInfo.cur} / ${xpInfo.need} (Lv${c.lvl + 1}まで ${xpInfo.rem})`}</div>
    <div class="bar-bg" style="height:6px"><div class="bar-fill" style="width:${xpInfo.pct}%;background:#a855f7"></div></div>
    <div style="color:#9ca3af">Gold: ${c.gold}g (Bag: ${c.cur_gold}g) | CS: ${c.cs} | K/D: ${c.kills}/${c.deaths}</div>
    <div class="cds">
      <div class="cd-box ${aaCd <= 0.05 ? "cd-ready" : ""}">AA<br>${aaCd <= 0.05 ? "RDY" : aaCd.toFixed(1)}</div>
      <div class="cd-box ${c.q_cd <= 0 ? "cd-ready" : ""}">Q<br>${c.q_cd <= 0 ? "RDY" : c.q_cd.toFixed(1)}</div>
      <div class="cd-box ${c.w_cd <= 0 ? "cd-ready" : ""}">W<br>${c.w_cd <= 0 ? "RDY" : c.w_cd.toFixed(1)}</div>
      <div class="cd-box ${c.e_cd <= 0 ? "cd-ready" : ""}">E<br>${c.e_cd <= 0 ? "RDY" : c.e_cd.toFixed(1)}</div>
      <div class="cd-box ${c.r_cd <= 0 ? "cd-ready" : ""}">R<br>${c.r_cd <= 0 ? "RDY" : c.r_cd.toFixed(1)}</div>
    </div>
    <div class="items">${itemTags}</div>
  `;
}

function drawFrame(idxFloat) {
  if (!frames.length) return;
  const i0 = Math.min(frames.length - 1, Math.max(0, Math.floor(idxFloat)));
  const i1 = Math.min(frames.length - 1, i0 + 1);
  const alpha = idxFloat - i0;
  const f0 = frames[i0];
  const f1 = frames[i1];

  const W = canvas.width, H = canvas.height;
  const laneY = H * 0.54;
  ctx.clearRect(0, 0, W, H);

  // Summoner's Rift Top-Lane terrain backdrop
  ctx.fillStyle = "#0b192c";
  ctx.fillRect(0, 0, W, H);
  // Grass margins
  ctx.fillStyle = "#102820";
  ctx.fillRect(0, 24, W, 62);
  ctx.fillRect(0, H - 86, W, 62);
  // Lane stone corridor
  ctx.fillStyle = "#1e293b";
  ctx.fillRect(45, laneY - 78, W - 90, 156);
  // River line at center (0.50)
  const cx = posToX(0.50);
  ctx.strokeStyle = "rgba(56, 189, 248, 0.25)";
  ctx.lineWidth = 4;
  ctx.beginPath(); ctx.moveTo(cx, 20); ctx.lineTo(cx, H - 20); ctx.stroke();
  // Alcove bushes
  ctx.fillStyle = "rgba(22, 163, 74, 0.35)";
  ctx.fillRect(posToX(0.41), laneY - 102, 54, 24);
  ctx.fillRect(posToX(0.54), laneY - 102, 54, 24);

  // Fountains
  ctx.fillStyle = "rgba(59, 130, 246, 0.16)";
  ctx.fillRect(posToX(0.0), laneY - 78, posToX(0.10) - posToX(0.0), 156);
  ctx.fillStyle = "rgba(239, 68, 68, 0.16)";
  ctx.fillRect(posToX(0.90), laneY - 78, posToX(1.0) - posToX(0.90), 156);

  // Axis labels
  ctx.fillStyle = "#64748b";
  ctx.font = "11px sans-serif";
  ctx.textAlign = "center";
  ctx.fillText("BLUE FOUNTAIN", posToX(0.05), laneY + 96);
  ctx.fillText("BLUE T1 (0.28)", posToX(0.28), laneY + 96);
  ctx.fillText("CENTER (0.50)", posToX(0.50), laneY + 96);
  ctx.fillText("RED T1 (0.72)", posToX(0.72), laneY + 96);
  ctx.fillText("RED FOUNTAIN", posToX(0.95), laneY + 96);

  // Turrets
  f0.turrets.forEach(t => {
    const tx = posToX(t.pos);
    const ty = laneY - 26;
    const rangePx = 0.065 * (W - 110);
    ctx.strokeStyle = t.side === 0 ? "rgba(59,130,246,0.18)" : "rgba(239,68,68,0.18)";
    ctx.lineWidth = 1.5;
    ctx.beginPath(); ctx.arc(tx, laneY, rangePx, 0, Math.PI * 2); ctx.stroke();

    ctx.fillStyle = t.hp > 0 ? (t.side === 0 ? "#2563eb" : "#dc2626") : "#374151";
    ctx.beginPath(); ctx.arc(tx, ty, 15, 0, Math.PI * 2); ctx.fill();
    ctx.strokeStyle = "#f8fafc"; ctx.lineWidth = 2; ctx.stroke();
    ctx.fillStyle = "#fff"; ctx.font = "bold 10px sans-serif"; ctx.fillText("T1", tx, ty + 3);

    // Turret HP + Plates
    const bw = 64;
    ctx.fillStyle = "#111827"; ctx.fillRect(tx - bw / 2, ty - 28, bw, 7);
    ctx.fillStyle = t.side === 0 ? "#60a5fa" : "#f87171";
    ctx.fillRect(tx - bw / 2, ty - 28, bw * (t.hp / Math.max(1, t.max_hp)), 7);
    ctx.fillStyle = "#fbbf24"; ctx.font = "10px sans-serif";
    ctx.fillText("Plates: " + t.plates, tx, ty - 33);
  });

  // Turret laser events
  (f0.events || []).forEach(ev => {
    if (ev.type === "turret_shot") {
      ctx.strokeStyle = ev.target_champ ? "#facc15" : (ev.turret_side === 0 ? "#60a5fa" : "#f87171");
      ctx.lineWidth = ev.target_champ ? 3.5 : 1.8;
      ctx.beginPath();
      ctx.moveTo(posToX(ev.from), laneY - 26);
      ctx.lineTo(posToX(ev.to), laneY + 12);
      ctx.stroke();
    }
  });

  // Minions (drawn at f0 positions with subtle vertical lane spread by kind)
  f0.minions.forEach((m, idx) => {
    const mx = posToX(m.pos);
    const yOff = m.kind === "melee" ? 18 : (m.kind === "cannon" ? 28 : 42);
    const jitter = ((idx % 3) - 1) * 7;
    const my = laneY + yOff + jitter - 12;
    const r = m.kind === "cannon" ? 8 : (m.kind === "melee" ? 5.5 : 4.5);

    ctx.fillStyle = m.side === 0 ? "#3b82f6" : "#ef4444";
    if (m.kind === "caster") {
      ctx.beginPath();
      ctx.moveTo(mx, my - r); ctx.lineTo(mx + r, my); ctx.lineTo(mx, my + r); ctx.lineTo(mx - r, my);
      ctx.closePath(); ctx.fill();
    } else {
      ctx.beginPath(); ctx.arc(mx, my, r, 0, Math.PI * 2); ctx.fill();
    }
    if (m.aggro) {
      ctx.strokeStyle = "#f59e0b"; ctx.lineWidth = 2; ctx.stroke();
    } else if (m.kind === "cannon") {
      ctx.strokeStyle = "#fde047"; ctx.lineWidth = 1.5; ctx.stroke();
    }

    const hpFrac = Math.max(0, Math.min(1, m.hp / Math.max(1, m.max_hp)));
    ctx.fillStyle = "#0f172a"; ctx.fillRect(mx - 8, my - r - 6, 16, 3);
    ctx.fillStyle = m.side === 0 ? "#93c5fd" : "#fca5a5";
    ctx.fillRect(mx - 8, my - r - 6, 16 * hpFrac, 3);
  });

  // Champions (smoothly interpolated between f0 and f1)
  f0.champs.forEach((c0, sIdx) => {
    const c1 = f1.champs[sIdx] || c0;
    const sameAlive = !c0.dead && !c1.dead && Math.abs(c0.pos - c1.pos) < 0.15;
    const pos = sameAlive ? lerp(c0.pos, c1.pos, alpha) : c0.pos;
    const cxp = posToX(pos);
    const cyp = laneY - 4 + (sIdx === 0 ? -6 : 6);
    const col = sIdx === 0 ? "#2563eb" : "#dc2626";

    if (c0.e_spin > 0) {
      ctx.fillStyle = "rgba(250, 204, 21, 0.22)";
      ctx.strokeStyle = "#facc15"; ctx.lineWidth = 2;
      ctx.beginPath(); ctx.arc(cxp, cyp, 36, 0, Math.PI * 2); ctx.fill(); ctx.stroke();
    }
    if (c0.w_shield > 0) {
      ctx.strokeStyle = "#e2e8f0"; ctx.lineWidth = 3;
      ctx.beginPath(); ctx.arc(cxp, cyp, 24, 0, Math.PI * 2); ctx.stroke();
    }
    if (c0.recall > 0) {
      ctx.strokeStyle = "#38bdf8"; ctx.lineWidth = 2.5;
      ctx.setLineDash([4, 3]);
      ctx.beginPath(); ctx.arc(cxp, cyp, 27, 0, Math.PI * 2); ctx.stroke();
      ctx.setLineDash([]);
    }
    if (c0.tp > 0) {
      ctx.strokeStyle = "#a855f7"; ctx.lineWidth = 4;
      ctx.beginPath(); ctx.moveTo(cxp, 20); ctx.lineTo(cxp, cyp); ctx.stroke();
    }

    ctx.globalAlpha = c0.dead ? 0.3 : 1.0;
    ctx.fillStyle = col;
    ctx.beginPath(); ctx.arc(cxp, cyp, 18, 0, Math.PI * 2); ctx.fill();
    ctx.strokeStyle = "#f8fafc"; ctx.lineWidth = 2.5; ctx.stroke();
    ctx.fillStyle = "#ffffff"; ctx.font = "bold 13px sans-serif"; ctx.textAlign = "center";
    ctx.fillText(c0.key[0] + c0.lvl, cxp, cyp + 4);
    ctx.globalAlpha = 1.0;

    // Overhead HP + Shield bar
    const bw = 66;
    const hpFrac = Math.max(0, Math.min(1, c0.hp / Math.max(1, c0.max_hp)));
    ctx.fillStyle = "#090d16"; ctx.fillRect(cxp - bw / 2, cyp - 34, bw, 8);
    ctx.fillStyle = sIdx === 0 ? "#3b82f6" : "#ef4444";
    ctx.fillRect(cxp - bw / 2, cyp - 34, bw * hpFrac, 8);
    if (c0.shield > 0) {
      const shFrac = Math.min(1, c0.shield / Math.max(1, c0.max_hp));
      ctx.fillStyle = "#f8fafc";
      ctx.fillRect(cxp - bw / 2, cyp - 34, bw * shFrac, 3);
    }

    // Action badge
    const actText = c0.dead ? ("DEAD " + c0.respawn + "s") : (actionNames[f0.actions[sIdx]] || "");
    ctx.fillStyle = "#cbd5e1"; ctx.font = "bold 10px sans-serif";
    ctx.fillText(actText, cxp, cyp - 40);
    if (c0.silence > 0) {
      ctx.fillStyle = "#f472b6"; ctx.fillText("SILENCED", cxp, cyp + 30);
    }
  });

  // Ability & Dash VFX overlays from current frame events
  (f0.events || []).forEach(ev => {
    if (ev.type === "dash") {
      ctx.strokeStyle = "#f97316"; ctx.lineWidth = 3;
      ctx.beginPath(); ctx.moveTo(posToX(ev.from), laneY + 8); ctx.lineTo(posToX(ev.to), laneY + 8); ctx.stroke();
    } else if (ev.type === "level_up") {
    const who = ev.side === 0 ? REPLAY.meta.blue_champ : REPLAY.meta.red_champ;
    desc = who + " Lv" + ev.level + (ev.first ? " 先行!" : "");
    col = ev.first ? "#facc15" : "#c084fc";
  } else if (ev.type === "cast") {
      const px = posToX(ev.pos);
      ctx.fillStyle = ev.skill === "R" ? "rgba(250, 204, 21, 0.45)" : "rgba(248, 250, 252, 0.35)";
      ctx.beginPath(); ctx.arc(px, laneY, ev.skill === "R" ? 42 : 26, 0, Math.PI * 2); ctx.fill();
      ctx.fillStyle = "#fef08a"; ctx.font = "bold 13px sans-serif";
      ctx.fillText(ev.skill + "!", px, laneY - 52);
    } else if (ev.type === "aa") {
      ctx.strokeStyle = ev.target === "champ" ? "#fde047" : (ev.side === 0 ? "#93c5fd" : "#fca5a5");
      ctx.lineWidth = ev.empowered ? 3.5 : 2.2;
      ctx.beginPath();
      ctx.moveTo(posToX(ev.pos), laneY - 2);
      ctx.lineTo(posToX(ev.tx ?? ev.pos), laneY + (ev.target === "minion" ? 16 : -2));
      ctx.stroke();
    } else if (ev.type === "level_up") {
      const px = posToX(ev.pos);
      ctx.fillStyle = ev.first ? "#fde047" : "#d8b4fe";
      ctx.font = "bold 12px sans-serif";
      ctx.fillText(`Lv${ev.level}${ev.first ? " 先行!" : "!"}`, px, laneY - 62);
    } else if (ev.type === "kill") {
      const px = posToX(ev.pos);
      ctx.fillStyle = "#facc15"; ctx.font = "bold 16px sans-serif";
      ctx.fillText("SOLO KILL!", px, 45);
    }
  });

  // Update scoreboard & champion cards
  const b = f0.champs[0], r = f0.champs[1];
  document.getElementById("sb-clock").textContent = fmtTime(f0.t);
  document.getElementById("sb-blue").textContent = `${b.key} ${b.kills}/${b.deaths} | ${b.cs} CS | ${b.gold}g`;
  document.getElementById("sb-red").textContent = `${r.key} ${r.kills}/${r.deaths} | ${r.cs} CS | ${r.gold}g`;
  const gd = b.gold - r.gold;
  document.getElementById("sb-diff").textContent = `Gold Diff: ${gd >= 0 ? "+" : ""}${gd}g`;
  const xd = (b.xp || 0) - (r.xp || 0);
  document.getElementById("sb-xp-diff").textContent = `XP Diff: ${xd >= 0 ? "+" : ""}${xd}`;
  renderChampCard("card-blue", b, f0.actions[0], "#60a5fa");
  renderChampCard("card-red", r, f0.actions[1], "#f87171");
}

const frameDt = frames.length > 1 ? Math.max(0.1, frames[1].t - frames[0].t) : 1.0;
const framesPerSec = 1.0 / frameDt;

function tick(now) {
  const dt = Math.min(0.1, (now - lastTs) / 1000);
  lastTs = now;
  if (playing && frames.length > 1) {
    frameFloat += dt * speed * framesPerSec;
    if (frameFloat >= frames.length - 1) {
      frameFloat = frames.length - 1;
      playing = false;
      document.getElementById("btn-play").textContent = "Play";
    }
    seek.value = Math.floor(frameFloat);
  }
  drawFrame(frameFloat);
  requestAnimationFrame(tick);
}

document.getElementById("btn-play").onclick = () => {
  if (frameFloat >= frames.length - 1) frameFloat = 0;
  playing = !playing;
  document.getElementById("btn-play").textContent = playing ? "Pause" : "Play";
};
document.getElementById("btn-prev").onclick = () => { playing = false; frameFloat = Math.max(0, Math.floor(frameFloat) - Math.max(1, Math.round(framesPerSec))); seek.value = frameFloat; document.getElementById("btn-play").textContent = "Play"; };
document.getElementById("btn-next").onclick = () => { playing = false; frameFloat = Math.min(frames.length - 1, Math.floor(frameFloat) + Math.max(1, Math.round(framesPerSec))); seek.value = frameFloat; document.getElementById("btn-play").textContent = "Play"; };
seek.oninput = () => { frameFloat = Number(seek.value); };
document.querySelectorAll(".speed-btn").forEach(btn => {
  btn.onclick = () => {
    speed = Number(btn.dataset.speed);
    document.querySelectorAll(".speed-btn").forEach(b => b.classList.remove("active"));
    btn.classList.add("active");
  };
});
window.addEventListener("keydown", e => {
  if (e.code === "Space") { e.preventDefault(); document.getElementById("btn-play").click(); }
});

requestAnimationFrame(tick);
</script>
</body>
</html>
"""


def render_replay_html(
    replay_data: dict[str, Any],
    output_html: Path,
    *,
    title: str | None = None,
) -> Path:
    """Write a standalone interactive HTML5 Canvas replay viewer for a recorded episode."""
    output_html = Path(output_html)
    output_html.parent.mkdir(parents=True, exist_ok=True)
    meta = replay_data.get("meta") or {}
    default_title = f"{meta.get('blue_champ', 'Garen')} vs {meta.get('red_champ', 'Ambessa')} — 1v1 Top Lane Replay"
    safe_title = html.escape(title or default_title)
    payload_json = json.dumps(replay_data, ensure_ascii=False, separators=(",", ":"))
    rendered = _HTML_TEMPLATE.replace("__TITLE__", safe_title).replace("__REPLAY_JSON__", payload_json)
    output_html.write_text(rendered, encoding="utf-8")
    return output_html


def render_replay_gif(
    replay_data: dict[str, Any],
    output_gif: Path,
    *,
    fps: int = 8,
    stride: int = 3,
) -> Path:
    """Export an animated GIF of the recorded 1v1 lane replay (requires matplotlib + Pillow)."""
    import matplotlib

    matplotlib.use("Agg")
    from matplotlib import animation
    import matplotlib.pyplot as plt

    frames = replay_data.get("frames") or []
    if not frames:
        raise ValueError("Replay contains no frames to render.")
    sampled = frames[:: max(1, int(stride))]
    action_names = replay_data.get("action_names") or ACTION_NAMES

    output_gif = Path(output_gif)
    output_gif.parent.mkdir(parents=True, exist_ok=True)

    fig, ax = plt.subplots(figsize=(10, 3.2))

    def _draw(frame_idx: int) -> None:
        f = sampled[frame_idx]
        ax.clear()
        ax.set_facecolor("#0f172a")
        ax.set_xlim(0.0, 1.0)
        ax.set_ylim(-0.6, 0.8)
        ax.axvspan(0.0, 0.10, color="#1d4ed8", alpha=0.18)
        ax.axvspan(0.90, 1.0, color="#b91c1c", alpha=0.18)
        ax.axvline(0.50, color="#38bdf8", linestyle="--", alpha=0.4)

        for t in f["turrets"]:
            col = "#3b82f6" if t["side"] == 0 else "#ef4444"
            ax.scatter([t["pos"]], [0.22], s=140, marker="s", color=col if t["hp"] > 0 else "#4b5563")
            ax.text(t["pos"], 0.34, f"T1 ({int(t['hp'])})", ha="center", fontsize=8, color="#e5e7eb")

        for m in f["minions"]:
            col = "#93c5fd" if m["side"] == 0 else "#fca5a5"
            sz = 42 if m["kind"] == "cannon" else 22
            ax.scatter([m["pos"]], [-0.15], s=sz, color=col, alpha=0.9)

        for s_idx, c in enumerate(f["champs"]):
            col = "#2563eb" if s_idx == 0 else "#dc2626"
            alpha = 0.3 if c["dead"] else 1.0
            ax.scatter([c["pos"]], [0.02], s=220, color=col, edgecolors="white", linewidth=1.5, alpha=alpha, zorder=5)
            act = action_names[f["actions"][s_idx]] if not c["dead"] else "DEAD"
            ax.text(c["pos"], 0.14 if s_idx == 0 else -0.35, f"{c['key']} Lv{c['lvl']} {int(c['hp'])}HP ({act})", ha="center", fontsize=8, color="#f8fafc")

        b, r = f["champs"][0], f["champs"][1]
        mins = int(f["t"]) // 60
        secs = int(f["t"]) % 60
        ax.set_title(
            f"{mins:02d}:{secs:02d} | {b['key']} {b['cs']}CS ({b['gold']}g) vs {r['key']} {r['cs']}CS ({r['gold']}g)",
            fontsize=10,
            fontweight="bold",
        )
        ax.set_yticks([])

    anim = animation.FuncAnimation(fig, _draw, frames=len(sampled), interval=1000 / max(1, fps))
    anim.save(str(output_gif), writer="pillow", fps=fps)
    plt.close(fig)
    return output_gif
