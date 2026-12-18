from __future__ import annotations

import html
import json
from pathlib import Path
from typing import Any

_HTML_3D_TEMPLATE = r"""<!DOCTYPE html>
<html lang="ja">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>__TITLE__</title>
  <style>
    :root {
      --bg: #050a14;
      --panel: rgba(11, 18, 32, 0.92);
      --border: #24324a;
      --gold: #c89b3c;
      --gold-bright: #f0e6d2;
      --blue: #3b82f6;
      --red: #ef4444;
      --green: #10b981;
      --text: #e2e8f0;
      --muted: #94a3b8;
    }
    * { box-sizing: border-box; user-select: none; }
    html, body {
      margin: 0;
      padding: 0;
      width: 100%;
      height: 100%;
      overflow: hidden;
      background: var(--bg);
      color: var(--text);
      font-family: "Segoe UI", -apple-system, BlinkMacSystemFont, Roboto, sans-serif;
    }
    #app {
      position: relative;
      width: 100vw;
      height: 100vh;
      overflow: hidden;
    }
    #viewport {
      position: absolute;
      inset: 0;
      width: 100%;
      height: 100%;
      display: block;
    }
    #overlay-layer {
      position: absolute;
      inset: 0;
      pointer-events: none;
      overflow: hidden;
    }

    #cdn-error {
      position: absolute;
      top: 50%;
      left: 50%;
      transform: translate(-50%, -50%);
      background: #1e1b2e;
      border: 2px solid #ef4444;
      border-radius: 12px;
      padding: 20px 26px;
      max-width: 520px;
      display: none;
      z-index: 100;
      pointer-events: auto;
      box-shadow: 0 20px 50px rgba(0, 0, 0, 0.75);
    }

    /* Top Scoreboard (LoL Spectator Style) */
    .scoreboard-bar {
      position: absolute;
      top: 10px;
      left: 50%;
      transform: translateX(-50%);
      display: flex;
      align-items: center;
      gap: 10px;
      background: linear-gradient(180deg, rgba(15, 23, 42, 0.96) 0%, rgba(9, 14, 24, 0.92) 100%);
      border: 1px solid #3d4f6e;
      box-shadow: 0 6px 24px rgba(0, 0, 0, 0.55), inset 0 1px 0 rgba(200, 155, 60, 0.25);
      border-radius: 10px;
      padding: 6px 14px;
      z-index: 25;
      pointer-events: auto;
      font-variant-numeric: tabular-nums;
      white-space: nowrap;
      max-width: calc(100vw - 590px);
    }
    @media (max-width: 1360px) {
      .scoreboard-bar {
        gap: 6px;
        padding: 5px 10px;
        max-width: none;
        flex-wrap: wrap;
        justify-content: center;
      }
      .sb-team { font-size: 11.5px; gap: 6px; }
      .sb-team img { width: 22px; height: 22px; }
      .sb-clock { font-size: 14px; padding: 2px 8px; min-width: 58px; }
      .sb-diff { font-size: 10.5px; padding: 2px 7px; }
    }
    .sb-team {
      display: flex;
      align-items: center;
      gap: 10px;
      font-size: 13px;
      font-weight: 700;
    }
    .sb-team img {
      width: 28px;
      height: 28px;
      border-radius: 50%;
      border: 2px solid currentColor;
      background: #0f172a;
    }
    .sb-blue { color: #60a5fa; }
    .sb-red { color: #f87171; }
    .sb-clock {
      font-size: 18px;
      font-weight: 800;
      color: var(--gold-bright);
      background: #162033;
      border: 1px solid var(--gold);
      border-radius: 6px;
      padding: 3px 12px;
      min-width: 74px;
      text-align: center;
    }
    .sb-diff {
      font-size: 12px;
      font-weight: 700;
      padding: 3px 9px;
      border-radius: 999px;
      background: rgba(245, 158, 11, 0.14);
      border: 1px solid rgba(245, 158, 11, 0.45);
      color: #fcd34d;
    }
    .sb-xp {
      background: rgba(168, 85, 247, 0.16);
      border-color: rgba(192, 132, 252, 0.5);
      color: #e9d5ff;
    }
    .sb-xp.lead-blue { border-color: rgba(96, 165, 250, 0.65); color: #ddd6fe; }
    .sb-xp.lead-red { border-color: rgba(248, 113, 113, 0.65); color: #f5d0fe; }

    /* Top-left Camera & Minimap */
    .left-rail {
      position: absolute;
      top: 10px;
      left: 12px;
      display: flex;
      flex-direction: column;
      gap: 8px;
      z-index: 20;
      pointer-events: auto;
    }
    .cam-panel { max-width: 268px; }
    .panel-box {
      background: var(--panel);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 7px 10px;
      backdrop-filter: blur(8px);
      box-shadow: 0 6px 18px rgba(0, 0, 0, 0.45);
    }
    .cam-title {
      font-size: 11px;
      font-weight: 700;
      color: var(--gold);
      letter-spacing: 0.04em;
      margin-bottom: 5px;
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
    }
    .btn-row { display: flex; flex-wrap: wrap; gap: 4px; }
    .cam-btn { padding: 3px 7px; font-size: 11px; }
    button {
      background: #172338;
      color: var(--text);
      border: 1px solid #2e405e;
      border-radius: 5px;
      padding: 4px 9px;
      font-size: 11.5px;
      font-weight: 600;
      cursor: pointer;
      transition: background 0.12s, border-color 0.12s;
    }
    button:hover { background: #223352; border-color: #4f6b96; }
    button.active {
      background: #1d4ed8;
      border-color: #60a5fa;
      color: #fff;
    }
    .minimap-wrap {
      width: 174px;
      padding: 6px;
      display: flex;
      flex-direction: column;
      gap: 4px;
    }
    #minimapCanvas {
      width: 160px;
      height: 160px;
      border-radius: 6px;
      border: 1px solid #364761;
      background: #0b1620;
      display: block;
      cursor: pointer;
    }

    /* Top-right Model Drawer + Events */
    .right-rail {
      position: absolute;
      top: 10px;
      right: 12px;
      width: 295px;
      display: flex;
      flex-direction: column;
      gap: 8px;
      z-index: 20;
      pointer-events: auto;
      max-height: calc(100vh - 185px);
    }
    .drawer-header {
      display: flex;
      justify-content: space-between;
      align-items: center;
      cursor: pointer;
      font-size: 12px;
      font-weight: 700;
      color: var(--gold-bright);
    }
    .model-body {
      margin-top: 8px;
      display: flex;
      flex-direction: column;
      gap: 8px;
      font-size: 11px;
    }
    .model-body.collapsed { display: none; }
    .drop-zone {
      border: 1px dashed #475569;
      border-radius: 6px;
      padding: 7px 8px;
      background: rgba(15, 23, 42, 0.7);
      display: flex;
      flex-direction: column;
      gap: 5px;
    }
    .drop-zone.dragover {
      border-color: var(--gold);
      background: rgba(200, 155, 60, 0.15);
    }
    .slider-grid {
      display: grid;
      grid-template-columns: 54px 1fr 38px;
      gap: 4px 6px;
      align-items: center;
      color: var(--muted);
      font-size: 10.5px;
    }
    .slider-grid input[type="range"] { width: 100%; margin: 0; accent-color: var(--gold); }

    .events-list {
      max-height: 195px;
      overflow-y: auto;
      display: flex;
      flex-direction: column;
      gap: 4px;
      margin-top: 6px;
    }
    .ev-row {
      display: flex;
      gap: 7px;
      align-items: center;
      padding: 4px 7px;
      border-radius: 5px;
      background: rgba(15, 23, 42, 0.8);
      border: 1px solid transparent;
      cursor: pointer;
      font-size: 11px;
    }
    .ev-row:hover { background: #1e293b; border-color: #334155; }
    .ev-time { color: var(--muted); font-variant-numeric: tabular-nums; min-width: 36px; }

    /* Bottom LoL Spectator HUD + Playback */
    .bottom-dock {
      position: absolute;
      bottom: 10px;
      left: 50%;
      transform: translateX(-50%);
      width: min(1180px, calc(100vw - 24px));
      display: flex;
      flex-direction: column;
      gap: 7px;
      z-index: 20;
      pointer-events: auto;
    }
    .playback-bar {
      display: flex;
      align-items: center;
      gap: 8px;
      padding: 7px 12px;
      background: var(--panel);
      border: 1px solid var(--border);
      border-radius: 8px;
    }
    .seek-wrap {
      flex: 1;
      display: flex;
      flex-direction: column;
      gap: 3px;
      position: relative;
    }
    .seek-wrap input[type="range"] { width: 100%; accent-color: var(--gold); cursor: pointer; margin: 0; }
    .markers { position: relative; height: 7px; width: 100%; }
    .marker {
      position: absolute;
      width: 6px;
      height: 7px;
      border-radius: 2px;
      transform: translateX(-50%);
      cursor: pointer;
    }

    .hud-pair {
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 10px;
    }
    .champ-hud {
      background: linear-gradient(180deg, rgba(13, 21, 36, 0.94) 0%, rgba(8, 13, 24, 0.95) 100%);
      border: 1px solid var(--border);
      border-radius: 9px;
      padding: 8px 11px;
      display: flex;
      align-items: center;
      gap: 10px;
      box-shadow: 0 8px 24px rgba(0, 0, 0, 0.5);
    }
    .champ-hud.blue { border-left: 3px solid var(--blue); }
    .champ-hud.red { border-right: 3px solid var(--red); flex-direction: row-reverse; text-align: right; }
    .portrait-wrap {
      position: relative;
      width: 52px;
      height: 52px;
      flex-shrink: 0;
    }
    .portrait-wrap img {
      width: 52px;
      height: 52px;
      border-radius: 50%;
      border: 2px solid var(--gold);
      background: #0f172a;
    }
    .lvl-badge {
      position: absolute;
      bottom: -2px;
      right: -2px;
      background: #0b1220;
      border: 1px solid var(--gold);
      color: var(--gold-bright);
      font-size: 10.5px;
      font-weight: 800;
      width: 20px;
      height: 20px;
      border-radius: 50%;
      display: flex;
      align-items: center;
      justify-content: center;
    }
    .lvl-badge.lvl-lead {
      background: #78350f;
      border-color: #fde047;
      color: #fef08a;
      box-shadow: 0 0 8px rgba(250, 204, 21, 0.8);
    }
    .hud-center { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 4px; }
    .hud-top-row {
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 6px;
      font-size: 12px;
      font-weight: 700;
    }
    .red .hud-top-row { flex-direction: row-reverse; }
    .action-pill {
      font-size: 10px;
      font-weight: 700;
      padding: 1px 7px;
      border-radius: 999px;
      background: rgba(59, 130, 246, 0.16);
      border: 1px solid rgba(96, 165, 250, 0.45);
      color: #bfdbfe;
    }
    .red .action-pill {
      background: rgba(239, 68, 68, 0.16);
      border-color: rgba(248, 113, 113, 0.45);
      color: #fecaca;
    }
    .hp-track {
      position: relative;
      height: 11px;
      background: #141c2b;
      border: 1px solid #2b3952;
      border-radius: 3px;
      overflow: hidden;
    }
    .hp-fill { height: 100%; transition: width 0.05s linear; }
    .hp-text {
      position: absolute;
      inset: 0;
      font-size: 9.5px;
      font-weight: 700;
      line-height: 9px;
      text-align: center;
      color: #fff;
      text-shadow: 0 1px 2px #000;
    }
    .xp-track {
      position: relative;
      height: 11px;
      background: #141226;
      border: 1px solid #3b2d59;
      border-radius: 3px;
      overflow: hidden;
    }
    .xp-track.near-lvl {
      border-color: #fbbf24;
      box-shadow: 0 0 6px rgba(250, 204, 21, 0.55);
    }
    .xp-fill {
      height: 100%;
      background: linear-gradient(90deg, #6b21a8 0%, #a855f7 100%);
      transition: width 0.08s linear;
    }
    .xp-track.near-lvl .xp-fill {
      background: linear-gradient(90deg, #7e22ce 0%, #d97706 100%);
    }
    .xp-text {
      position: absolute;
      inset: 0;
      font-size: 8.5px;
      font-weight: 800;
      line-height: 9.5px;
      text-align: center;
      color: #ffffff;
      text-shadow: 0 1px 2px #000, 0 0 3px #000;
    }
    .skill-item-row {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      margin-top: 2px;
    }
    .red .skill-item-row { flex-direction: row-reverse; }
    .skills { display: flex; gap: 4px; }
    .skill-slot {
      position: relative;
      width: 28px;
      height: 28px;
      border-radius: 4px;
      border: 1px solid #3c4c69;
      overflow: hidden;
      background: #0f172a;
    }
    .skill-slot img { width: 100%; height: 100%; display: block; }
    .skill-slot .cd-mask {
      position: absolute;
      inset: 0;
      background: rgba(2, 6, 23, 0.76);
      display: flex;
      align-items: center;
      justify-content: center;
      font-size: 10px;
      font-weight: 800;
      color: #fbbf24;
    }
    .skill-slot .key-tag {
      position: absolute;
      bottom: 0;
      right: 1px;
      font-size: 8.5px;
      font-weight: 800;
      color: #f8fafc;
      text-shadow: 0 1px 2px #000;
    }
    .skill-slot.aa-slot {
      border-color: #34d399;
      background: radial-gradient(circle at 50% 45%, #1e293b 0%, #090d16 100%);
      display: flex;
      align-items: center;
      justify-content: center;
    }
    .skill-slot.aa-slot.on-cd {
      border-color: #334155;
    }
    .skill-slot.aa-slot svg {
      width: 17px;
      height: 17px;
      display: block;
    }
    .hud-runes { display: flex; gap: 3px; align-items: center; }
    .hud-rune-slot {
      position: relative;
      width: 24px;
      height: 24px;
      border-radius: 50%;
      border: 1.5px solid #475569;
      overflow: hidden;
      background: #090d16;
      flex-shrink: 0;
    }
    .hud-rune-slot.sec { width: 20px; height: 20px; }
    .hud-rune-slot img { width: 100%; height: 100%; display: block; }
    .hud-rune-slot.active { border-color: #fbbf24; box-shadow: 0 0 6px rgba(251, 191, 36, 0.7); }
    .hud-rune-slot.grasp-rdy { border-color: #4ade80; box-shadow: 0 0 6px rgba(74, 222, 128, 0.75); }
    .hud-rune-slot .rune-badge {
      position: absolute;
      inset: 0;
      display: flex;
      align-items: center;
      justify-content: center;
      font-size: 9px;
      font-weight: 900;
      color: #f8fafc;
      background: rgba(2, 6, 23, 0.52);
      text-shadow: 0 1px 2px #000;
    }
    .hud-rune-slot .rune-badge:empty { display: none; }
    .items-row { display: flex; gap: 3px; flex-wrap: wrap; }
    .item-slot {
      width: 24px;
      height: 24px;
      border-radius: 4px;
      border: 1px solid #475569;
      overflow: hidden;
      background: #0f172a;
      position: relative;
    }
    .item-slot img { width: 100%; height: 100%; display: block; }

    /* Projected 3D Overhead Bars & Floating Combat Text */
    .overhead-bar {
      position: absolute;
      transform: translate(-50%, -100%);
      width: 162px;
      pointer-events: none;
      will-change: left, top;
    }
    .oh-meta {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 4px;
      font-size: 10.5px;
      font-weight: 800;
      color: #f8fafc;
      text-shadow: 0 1px 3px #000;
      margin-bottom: 2px;
    }
    .oh-name { white-space: nowrap; }
    .oh-action {
      font-size: 9px;
      padding: 1px 5px;
      border-radius: 4px;
      background: rgba(15, 23, 42, 0.85);
      border: 1px solid rgba(148, 163, 184, 0.35);
      color: #e2e8f0;
    }
    .oh-hp-box {
      position: relative;
      height: 11px;
      background: #090d16;
      border: 1.5px solid #1e293b;
      border-radius: 3px;
      overflow: hidden;
      box-shadow: 0 2px 6px rgba(0, 0, 0, 0.7);
    }
    .oh-hp-fill { height: 100%; }
    .oh-shield-fill {
      position: absolute;
      top: 0;
      bottom: 0;
      background: rgba(248, 250, 252, 0.85);
    }
    .oh-exec-marker {
      position: absolute;
      top: -1px;
      bottom: -1px;
      width: 2.5px;
      background: #fde047;
      box-shadow: 0 0 6px #ef4444;
      z-index: 4;
      display: none;
    }
    .oh-ticks {
      position: absolute;
      inset: 0;
      background-image: repeating-linear-gradient(
        to right,
        transparent,
        transparent 18px,
        rgba(0, 0, 0, 0.45) 18px,
        rgba(0, 0, 0, 0.45) 19px
      );
      pointer-events: none;
    }
    .oh-res-box {
      height: 4px;
      background: #090d16;
      border: 1px solid #1e293b;
      border-top: none;
      overflow: hidden;
    }
    .oh-res-fill { height: 100%; }
    .oh-xp-box {
      height: 3.5px;
      background: #120c1f;
      border: 1px solid #2e1f47;
      border-top: none;
      border-radius: 0 0 3px 3px;
      overflow: hidden;
    }
    .oh-xp-fill {
      height: 100%;
      background: linear-gradient(90deg, #9333ea 0%, #d8b4fe 100%);
    }
    .oh-xp-box.near-lvl {
      border-color: #fde047;
      box-shadow: 0 0 5px rgba(250, 204, 21, 0.85);
    }
    .oh-xp-box.near-lvl .oh-xp-fill {
      background: linear-gradient(90deg, #c084fc 0%, #fde047 100%);
    }
    .oh-skills {
      display: flex;
      justify-content: center;
      gap: 3px;
      margin-top: 3px;
    }
    .oh-sk {
      position: relative;
      width: 20px;
      height: 20px;
      border-radius: 4px;
      border: 1.5px solid #fbbf24;
      overflow: hidden;
      background: #0f172a;
      box-shadow: 0 1px 4px rgba(0, 0, 0, 0.8);
      transition: border-color 0.1s;
    }
    .oh-sk.oh-aa {
      border-color: #34d399;
      background: radial-gradient(circle at 50% 45%, #1e293b 0%, #090d16 100%);
      display: flex;
      align-items: center;
      justify-content: center;
    }
    .oh-sk.oh-aa svg { width: 13px; height: 13px; display: block; }
    .oh-sk.oh-aa.on-cd { border-color: #334155; }
    .oh-sk.oh-aa.on-cd svg { opacity: 0.45; }
    .oh-sk.oh-aa.aa-firing {
      border-color: #fde047;
      box-shadow: 0 0 7px rgba(250, 204, 21, 0.95);
    }
    .oh-sk img { width: 100%; height: 100%; display: block; }
    .oh-sk.on-cd { border-color: #334155; }
    .oh-sk.on-cd img { filter: grayscale(0.55) brightness(0.8); }
    .oh-sk.on-cd .oh-sk-key { display: none; }
    .oh-sk.locked { border-color: #1e293b; opacity: 0.4; }
    .oh-sk.locked img { filter: grayscale(1) brightness(0.6); }
    .oh-sk.silenced { border-color: #a855f7; }
    .oh-sk.silenced::after {
      content: "";
      position: absolute;
      inset: 0;
      background: rgba(126, 34, 206, 0.45);
    }
    .oh-sk-sweep {
      position: absolute;
      inset: 0;
      background: conic-gradient(rgba(2, 6, 23, 0.8) var(--cdp, 0deg), transparent 0);
    }
    .oh-sk-num {
      position: absolute;
      inset: 0;
      display: flex;
      align-items: center;
      justify-content: center;
      font-size: 10px;
      font-weight: 900;
      color: #f8fafc;
      text-shadow: 0 0 2px #000, 0 1px 2px #000;
    }
    .oh-sk-key {
      position: absolute;
      left: 1px;
      bottom: -1px;
      font-size: 7px;
      font-weight: 900;
      color: #e2e8f0;
      text-shadow: 0 1px 1px #000;
    }
    .oh-sk-flash {
      position: absolute;
      inset: 0;
      background: radial-gradient(circle, rgba(255, 255, 255, 0.95), rgba(253, 224, 71, 0.5) 60%, transparent);
      opacity: 0;
      pointer-events: none;
    }
    .oh-status {
      text-align: center;
      font-size: 9.5px;
      font-weight: 800;
      color: #fde047;
      text-shadow: 0 1px 3px #000;
      margin-top: 2px;
      display: flex;
      justify-content: center;
      gap: 4px;
      flex-wrap: wrap;
    }
    .oh-aggro-pill {
      background: rgba(220, 38, 38, 0.88);
      border: 1px solid #fca5a5;
      color: #fff;
      font-size: 8.5px;
      font-weight: 900;
      padding: 0 4px;
      border-radius: 3px;
      line-height: 13px;
    }
    .oh-lvl-pill {
      background: rgba(126, 34, 206, 0.9);
      border: 1px solid #fde047;
      color: #fef08a;
      font-size: 8.5px;
      font-weight: 900;
      padding: 0 4px;
      border-radius: 3px;
      line-height: 13px;
      box-shadow: 0 0 5px rgba(250, 204, 21, 0.65);
    }
    .oh-rune-div {
      width: 1px;
      background: rgba(148, 163, 184, 0.35);
      margin: 2px 1px;
    }
    .oh-rune {
      position: relative;
      width: 20px;
      height: 20px;
      border-radius: 50%;
      border: 1.5px solid #475569;
      overflow: hidden;
      background: #090d16;
      box-shadow: 0 1px 4px rgba(0, 0, 0, 0.85);
    }
    .oh-rune.sec { width: 16px; height: 16px; align-self: center; }
    .oh-rune img { width: 100%; height: 100%; display: block; }
    .oh-rune.dim img { filter: grayscale(0.65) brightness(0.65); }
    .oh-rune.rune-active {
      border-color: #fbbf24;
      box-shadow: 0 0 7px rgba(251, 191, 36, 0.9);
      transform: scale(1.08);
    }
    .oh-rune.rune-grasp {
      border-color: #4ade80;
      box-shadow: 0 0 7px rgba(74, 222, 128, 0.9);
    }
    .oh-rune.rune-pr {
      border-color: #38bdf8;
      box-shadow: 0 0 7px rgba(56, 189, 248, 0.9);
    }
    .oh-rune.rune-bp {
      border-color: #a3e635;
      box-shadow: 0 0 6px rgba(163, 230, 53, 0.85);
    }
    .oh-rune-sweep {
      position: absolute;
      inset: 0;
      background: conic-gradient(rgba(2, 6, 23, 0.78) var(--rcp, 0deg), transparent 0);
    }
    .oh-rune-num {
      position: absolute;
      inset: 0;
      display: flex;
      align-items: center;
      justify-content: center;
      font-size: 9px;
      font-weight: 900;
      color: #f8fafc;
      text-shadow: 0 0 2px #000, 0 1px 2px #000;
    }

    .minion-oh {
      position: absolute;
      transform: translate(-50%, -100%);
      width: 34px;
      height: 5px;
      pointer-events: none;
    }
    .minion-oh-track {
      width: 100%;
      height: 100%;
      background: rgba(9, 13, 22, 0.85);
      border: 1px solid rgba(15, 23, 42, 0.9);
      border-radius: 2px;
      overflow: hidden;
    }
    .minion-oh-fill { height: 100%; }
    .minion-aggro-bang {
      display: none;
      position: absolute;
      left: 50%;
      bottom: 6px;
      transform: translateX(-50%);
      background: #dc2626;
      color: #fef08a;
      border: 1px solid #fca5a5;
      border-radius: 3px;
      font-size: 9px;
      font-weight: 900;
      line-height: 11px;
      padding: 0 3px;
      box-shadow: 0 1px 4px rgba(0,0,0,0.8);
    }
    .minion-oh.aggro .minion-aggro-bang { display: block; }
    .minion-oh.aggro .minion-oh-track { border-color: #f97316; }

    /* LoL-style Target Inspect Panel (Top-Left) */
    .target-panel {
      width: 256px;
      padding: 8px 10px;
      font-size: 11px;
      border-color: #3b4f6e;
      background: linear-gradient(180deg, rgba(11, 18, 32, 0.95) 0%, rgba(7, 11, 20, 0.96) 100%);
    }
    .tp-head {
      display: flex;
      align-items: center;
      gap: 8px;
      margin-bottom: 6px;
    }
    .tp-ava {
      position: relative;
      width: 34px;
      height: 34px;
      border-radius: 50%;
      border: 2px solid var(--gold);
      background: #0f172a;
      flex-shrink: 0;
      display: flex;
      align-items: center;
      justify-content: center;
      font-weight: 900;
      font-size: 12px;
      color: #e2e8f0;
    }
    .tp-ava img { width: 100%; height: 100%; border-radius: 50%; display: block; }
    .tp-lvl {
      position: absolute;
      bottom: -3px;
      right: -3px;
      width: 15px;
      height: 15px;
      border-radius: 50%;
      background: #090d16;
      border: 1px solid var(--gold);
      color: var(--gold-bright);
      font-size: 9px;
      font-weight: 800;
      display: flex;
      align-items: center;
      justify-content: center;
    }
    .tp-title { flex: 1; min-width: 0; }
    .tp-name { font-size: 12px; font-weight: 800; color: #f8fafc; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .tp-sub { font-size: 10px; color: var(--muted); }
    .tp-close {
      background: transparent;
      border: 1px solid #334155;
      color: #94a3b8;
      width: 20px;
      height: 20px;
      padding: 0;
      font-size: 12px;
      line-height: 18px;
      border-radius: 4px;
    }
    .tp-bars { display: flex; flex-direction: column; gap: 2px; margin-bottom: 6px; }
    .tp-hp-bg {
      position: relative;
      height: 12px;
      background: #090d16;
      border: 1px solid #2b3952;
      border-radius: 3px;
      overflow: hidden;
    }
    .tp-hp-fill { height: 100%; }
    .tp-hp-txt {
      position: absolute;
      inset: 0;
      font-size: 9px;
      font-weight: 800;
      line-height: 10px;
      text-align: center;
      color: #fff;
      text-shadow: 0 1px 2px #000;
    }
    .tp-res-bg {
      height: 4px;
      background: #090d16;
      border: 1px solid #1e293b;
      border-radius: 2px;
      overflow: hidden;
    }
    .tp-res-fill { height: 100%; }
    .tp-xp-bg {
      position: relative;
      height: 11px;
      background: #141226;
      border: 1px solid #3b2d59;
      border-radius: 2px;
      overflow: hidden;
    }
    .tp-xp-fill { height: 100%; background: linear-gradient(90deg, #6b21a8 0%, #a855f7 100%); }
    .tp-xp-txt {
      position: absolute;
      inset: 0;
      font-size: 8.5px;
      font-weight: 800;
      line-height: 9.5px;
      text-align: center;
      color: #ffffff;
      text-shadow: 0 1px 2px #000, 0 0 3px #000;
    }
    .tp-stats {
      display: grid;
      grid-template-columns: repeat(3, 1fr);
      gap: 3px 6px;
      background: rgba(15, 23, 42, 0.72);
      border: 1px solid #1e293b;
      border-radius: 5px;
      padding: 4px 6px;
      font-size: 10px;
      font-variant-numeric: tabular-nums;
      margin-bottom: 5px;
    }
    .tp-stat-k { color: #64748b; font-weight: 700; margin-right: 3px; }
    .tp-stat-v { color: #e2e8f0; font-weight: 800; }
    .tp-row { display: flex; align-items: center; justify-content: space-between; gap: 6px; flex-wrap: wrap; }
    .tp-tags { display: flex; gap: 4px; flex-wrap: wrap; margin-top: 4px; }
    .tp-tag {
      font-size: 9.5px;
      font-weight: 700;
      padding: 1px 5px;
      border-radius: 4px;
      background: rgba(30, 41, 59, 0.85);
      border: 1px solid #334155;
      color: #cbd5e1;
    }
    .sb-team { cursor: pointer; }
    .portrait-wrap { cursor: pointer; }

    .float-txt {
      position: absolute;
      transform: translate(-50%, -50%);
      font-weight: 900;
      pointer-events: none;
      text-shadow: 0 2px 4px rgba(0, 0, 0, 0.95);
      white-space: nowrap;
    }
  </style>
  <script type="importmap">
  {
    "imports": {
      "three": "https://cdn.jsdelivr.net/npm/three@0.170.0/build/three.module.js",
      "three/addons/": "https://cdn.jsdelivr.net/npm/three@0.170.0/examples/jsm/"
    }
  }
  </script>
</head>
<body>
<div id="app">
  <canvas id="viewport"></canvas>
  <div id="overlay-layer"></div>

  <div id="cdn-error">
    <h3 style="margin:0 0 8px 0;color:#fca5a5;">3D ビューア (Three.js) の読み込みに失敗しました</h3>
    <p style="margin:0 0 8px 0;font-size:13px;line-height:1.5;">
      インターネット接続または CDN (<code>cdn.jsdelivr.net</code>) へのアクセスを確認してください。
    </p>
    <p id="cdn-error-detail" style="margin:0;font-size:11px;color:#94a3b8;word-break:break-all;"></p>
  </div>

  <!-- Top-left Camera Panel, Target Inspect Panel & Summoner's Rift Top-Lane Minimap -->
  <div class="left-rail">
    <div class="panel-box cam-panel">
      <div class="cam-title" id="match-title">__TITLE__</div>
      <div class="btn-row">
        <button class="cam-btn active" data-cam="auto">Auto Duel</button>
        <button class="cam-btn" data-cam="blue">Follow Blue</button>
        <button class="cam-btn" data-cam="red">Follow Red</button>
        <button class="cam-btn" data-cam="overview">Overview</button>
      </div>
      <div style="font-size:10px;color:#94a3b8;margin-top:4px;">
        Click: Inspect | Drag Left: Pan | Right: Tilt | Wheel: Zoom
      </div>
    </div>

    <div class="panel-box target-panel" id="target-panel" style="display:none;"></div>

    <div class="panel-box minimap-wrap">
      <div style="display:flex;justify-content:space-between;align-items:center;font-size:10.5px;font-weight:700;color:#cbd5e1;">
        <span>Summoner's Rift Top</span>
        <span style="color:#64748b;">1v1</span>
      </div>
      <canvas id="minimapCanvas" width="160" height="160"></canvas>
    </div>
  </div>

  <!-- Top Center Scoreboard -->
  <div class="scoreboard-bar">
    <div class="sb-team sb-blue">
      <img id="sb-blue-img" alt="Blue" />
      <span id="sb-blue-txt">Garen 0/0 | 0 CS | 500g</span>
    </div>
    <div class="sb-clock" id="sb-clock">01:00</div>
    <div class="sb-team sb-red">
      <span id="sb-red-txt">Ambessa 0/0 | 0 CS | 500g</span>
      <img id="sb-red-img" alt="Red" />
    </div>
    <div class="sb-diff" id="sb-diff">Diff +0g</div>
    <div class="sb-diff sb-xp" id="sb-xp-diff">XP +0</div>
  </div>

  <!-- Top-right Models & Key Events -->
  <div class="right-rail">
    <div class="panel-box">
      <div class="drawer-header" id="models-toggle">
        <span>3D Models (.glb Hot-Swap)</span>
        <span id="models-arrow">▼</span>
      </div>
      <div class="model-body collapsed" id="models-body">
        <div style="color:#94a3b8;font-size:10.5px;line-height:1.35;">
          ローカル専用: 手持ちの <code>.glb</code> をドロップまたは選択すると即座に差し替えできます（未選択時は内蔵3Dモデルを使用）。
        </div>
        <div class="drop-zone" id="drop-blue">
          <div style="display:flex;justify-content:space-between;align-items:center;">
            <strong style="color:#93c5fd;" id="lbl-model-blue">Blue (Garen)</strong>
            <button id="reset-blue" style="padding:2px 6px;font-size:10px;">Built-in</button>
          </div>
          <input type="file" id="file-blue" accept=".glb,.gltf" style="font-size:10px;" />
          <div id="status-blue" style="color:#cbd5e1;font-size:10px;">Built-in Stylized Model</div>
          <div class="slider-grid">
            <span>Scale</span><input type="range" id="scale-blue" min="0.1" max="5.0" step="0.05" value="1.0" /><span id="val-scale-blue">1.00</span>
            <span>Yaw°</span><input type="range" id="yaw-blue" min="-180" max="180" step="5" value="0" /><span id="val-yaw-blue">0°</span>
            <span>Y-Off</span><input type="range" id="yoff-blue" min="-1.0" max="2.0" step="0.05" value="0" /><span id="val-yoff-blue">0.00</span>
          </div>
        </div>
        <div class="drop-zone" id="drop-red">
          <div style="display:flex;justify-content:space-between;align-items:center;">
            <strong style="color:#fca5a5;" id="lbl-model-red">Red (Ambessa)</strong>
            <button id="reset-red" style="padding:2px 6px;font-size:10px;">Built-in</button>
          </div>
          <input type="file" id="file-red" accept=".glb,.gltf" style="font-size:10px;" />
          <div id="status-red" style="color:#cbd5e1;font-size:10px;">Built-in Stylized Model</div>
          <div class="slider-grid">
            <span>Scale</span><input type="range" id="scale-red" min="0.1" max="5.0" step="0.05" value="1.0" /><span id="val-scale-red">1.00</span>
            <span>Yaw°</span><input type="range" id="yaw-red" min="-180" max="180" step="5" value="0" /><span id="val-yaw-red">0°</span>
            <span>Y-Off</span><input type="range" id="yoff-red" min="-1.0" max="2.0" step="0.05" value="0" /><span id="val-yoff-red">0.00</span>
          </div>
        </div>
      </div>
    </div>

    <div class="panel-box">
      <div class="drawer-header" id="events-toggle">
        <span>Key Events (<span id="ev-count">0</span>)</span>
        <span id="events-arrow">▲</span>
      </div>
      <div class="events-list" id="events-list"></div>
    </div>
  </div>

  <!-- Bottom HUD + Playback Controls -->
  <div class="bottom-dock">
    <div class="hud-pair">
      <div class="champ-hud blue" id="hud-blue"></div>
      <div class="champ-hud red" id="hud-red"></div>
    </div>
    <div class="playback-bar">
      <button id="btn-play">Pause</button>
      <button id="btn-prev">-1s</button>
      <button id="btn-next">+1s</button>
      <div class="seek-wrap">
        <input id="seek" type="range" min="0" max="1" value="0" step="1" />
        <div class="markers" id="markers"></div>
      </div>
      <button class="speed-btn" data-speed="0.5">0.5x</button>
      <button class="speed-btn" data-speed="1">1x</button>
      <button class="speed-btn active" data-speed="2">2x</button>
      <button class="speed-btn" data-speed="4">4x</button>
      <button class="speed-btn" data-speed="8">8x</button>
    </div>
  </div>
</div>

<script type="module">
const REPLAY = __REPLAY_JSON__;
const DDRAGON_VER = "__DDRAGON_VER__";
const AUTO_ASSETS_BASE = "__AUTO_ASSETS_BASE__";
const frames = REPLAY.frames || [];
const actionNames = REPLAY.action_names || [];
const itemNames = REPLAY.items || {};
const XP_THRESHOLDS = (REPLAY.meta && REPLAY.meta.xp_thresholds) || [0, 280, 660, 1140, 1720, 2400, 3180, 4060, 5040, 6120, 7300];
const AA_SWORD_SVG = `<svg viewBox="0 0 24 24" fill="none" stroke="#f8fafc" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"><path d="M14.5 17.5L3 6V3h3l11.5 11.5"/><path d="M13 19l6-6"/><path d="M16 16l4 4"/><path d="M19 21l2-2"/></svg>`;
function getXpInfo(c) {
  const lvl = Math.max(1, c.lvl || 1);
  const xp = c.xp !== undefined ? c.xp : (XP_THRESHOLDS[lvl - 1] || 0);
  if (lvl >= XP_THRESHOLDS.length) {
    return { lvl, xp, cur: 0, need: 0, rem: 0, pct: 100, maxLvl: true };
  }
  const prev = XP_THRESHOLDS[lvl - 1] || 0;
  const next = XP_THRESHOLDS[lvl] || prev + 1;
  const span = Math.max(1, next - prev);
  const cur = Math.max(0, xp - prev);
  const rem = Math.max(0, next - xp);
  return { lvl, xp, cur, need: span, rem, pct: Math.min(100, (cur / span) * 100), maxLvl: false };
}
const frameDt = frames.length > 1 ? Math.max(0.1, frames[1].t - frames[0].t) : 0.5;
const framesPerSec = 1.0 / frameDt;

let THREE, OrbitControls, GLTFLoader;
try {
  THREE = await import("three");
  ({ OrbitControls } = await import("three/addons/controls/OrbitControls.js"));
  ({ GLTFLoader } = await import("three/addons/loaders/GLTFLoader.js"));
} catch (err) {
  document.getElementById("cdn-error").style.display = "block";
  document.getElementById("cdn-error-detail").textContent = String(err);
  throw err;
}

function fmtTime(sec) {
  const s = Math.max(0, Math.round(sec));
  return String(Math.floor(s / 60)).padStart(2, "0") + ":" + String(s % 60).padStart(2, "0");
}
function ddChampImg(key) {
  return `https://ddragon.leagueoflegends.com/cdn/${DDRAGON_VER}/img/champion/${key}.png`;
}
const SPELL_ICON_OVERRIDES = {
  Teemo: { Q: "BlindingDart", W: "MoveQuick", E: "ToxicShot", R: "TeemoRCast" },
};
function ddSpellImg(key, letter) {
  const fname = (SPELL_ICON_OVERRIDES[key] && SPELL_ICON_OVERRIDES[key][letter]) || `${key}${letter}`;
  return `https://ddragon.leagueoflegends.com/cdn/${DDRAGON_VER}/img/spell/${fname}.png`;
}
function ddItemImg(id) {
  return `https://ddragon.leagueoflegends.com/cdn/${DDRAGON_VER}/img/item/${id}.png`;
}
function lerp(a, b, t) { return a + (b - a) * t; }
function lerpAngle(a, b, t) {
  let d = b - a;
  while (d > Math.PI) d -= Math.PI * 2;
  while (d < -Math.PI) d += Math.PI * 2;
  return a + d * t;
}

// Init scoreboard portraits
const metaBlue = REPLAY.meta?.blue_champ || "Garen";
const metaRed = REPLAY.meta?.red_champ || "Ambessa";
document.getElementById("sb-blue-img").src = ddChampImg(metaBlue);
document.getElementById("sb-red-img").src = ddChampImg(metaRed);
document.getElementById("lbl-model-blue").textContent = `Blue (${metaBlue})`;
document.getElementById("lbl-model-red").textContent = `Red (${metaRed})`;
document.getElementById("sb-blue-txt").textContent = `${metaBlue} 0/0 | 0 CS | 500g`;
document.getElementById("sb-red-txt").textContent = `${metaRed} 0/0 | 0 CS | 500g`;

// Summoner's Rift Top Lane Waypoints (matching collector/timeline.py TOP_LANE_WAYPOINTS)
// SR coords [0..14870] -> World XZ [-55..+55]: Blue Base bottom-left (-X,+Z), NW bend (-X,-Z), Red Base top-right (+X,-Z)
const SR_MAX = 14870.0;
const WORLD_SPAN = 110.0;
const srToXZ = (sx, sy) => [
  (sx / SR_MAX - 0.5) * WORLD_SPAN,
  -(sy / SR_MAX - 0.5) * WORLD_SPAN,
];
const TOP_LANE_WAYPOINTS_SR = [
  [400, 400],     // Blue Fountain
  [1150, 4500],   // Blue Base Gate
  [1512, 6699],   // Blue Inner Turret (T2)
  [981, 10441],   // Blue Outer Turret (T1)
  [1750, 12150],  // Blue-side top bend
  [2350, 12950],  // Top Lane Center
  [3250, 13550],  // Red-side top bend
  [4318, 13875],  // Red Outer Turret (T1)
  [7943, 13411],  // Red Inner Turret (T2)
  [10500, 13600], // Red Base Gate
  [14400, 14400], // Red Fountain
];
const curvePts = TOP_LANE_WAYPOINTS_SR.map(([sx, sy]) => {
  const [wx, wz] = srToXZ(sx, sy);
  return new THREE.Vector3(wx, 0, wz);
});
const topCurve = new THREE.CatmullRomCurve3(curvePts, false, "catmullrom", 0.35);
const CURVE_LEN = topCurve.getLength();
const LANE_HALF_WIDTH = 0.095 * 0.5 * CURVE_LEN; // Exact 1:1 lateral scale with mechanics.py

function clampU(pos) { return Math.max(0.0, Math.min(1.0, pos || 0.0)); }
function curveTangentAt(pos) {
  return topCurve.getTangentAt(clampU(pos)).setY(0).normalize();
}
function innerNormalAt(pos) {
  // Tangent goes Blue->Red (up West edge then East along North edge)
  // (-T.z, 0, T.x) points inward (+lat = Jungle/River); negative points outward (-lat = Outer Wall/Bushes)
  const t = curveTangentAt(pos);
  return new THREE.Vector3(-t.z, 0, t.x).normalize();
}
function laneToWorld(pos, lat = 0.0) {
  const u = clampU(pos);
  const c = topCurve.getPointAt(u);
  const n = innerNormalAt(u);
  return c.addScaledVector(n, (lat || 0.0) * LANE_HALF_WIDTH);
}
function localFacingToWorldDir(pos, facing) {
  const t = curveTangentAt(pos);
  const n = innerNormalAt(pos);
  return new THREE.Vector3()
    .addScaledVector(t, Math.cos(facing))
    .addScaledVector(n, Math.sin(facing))
    .normalize();
}
function worldDirToYaw(dir) {
  return Math.atan2(-dir.z, dir.x);
}

// Three.js Scene Setup
const canvas = document.getElementById("viewport");
const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, powerPreference: "high-performance" });
renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
renderer.setSize(window.innerWidth, window.innerHeight);
renderer.shadowMap.enabled = true;
renderer.shadowMap.type = THREE.PCFSoftShadowMap;
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.toneMappingExposure = 1.12;

const scene = new THREE.Scene();
scene.background = new THREE.Color(0x09131c);
scene.fog = new THREE.FogExp2(0x09131c, 0.0048);

const centerWorld = laneToWorld(0.50, 0.0);
const camera = new THREE.PerspectiveCamera(44, window.innerWidth / window.innerHeight, 0.5, 320);
camera.position.set(centerWorld.x + 8, 30, centerWorld.z + 30);

const controls = new OrbitControls(camera, renderer.domElement);
controls.enableDamping = true;
controls.dampingFactor = 0.08;
controls.maxPolarAngle = Math.PI * 0.44;
controls.minPolarAngle = 0.25;
controls.minDistance = 10;
controls.maxDistance = 115;
controls.target.copy(centerWorld);
controls.mouseButtons = {
  LEFT: THREE.MOUSE.PAN,
  MIDDLE: THREE.MOUSE.DOLLY,
  RIGHT: THREE.MOUSE.ROTATE,
};

// Lights
const hemiLight = new THREE.HemisphereLight(0xa3c9f5, 0x1b2b1d, 1.08);
scene.add(hemiLight);
const dirLight = new THREE.DirectionalLight(0xfff1d6, 1.65);
dirLight.position.set(-20, 52, 28);
dirLight.castShadow = true;
dirLight.shadow.mapSize.set(2048, 2048);
dirLight.shadow.camera.left = -75;
dirLight.shadow.camera.right = 75;
dirLight.shadow.camera.top = 75;
dirLight.shadow.camera.bottom = -75;
dirLight.shadow.camera.near = 2;
dirLight.shadow.camera.far = 150;
scene.add(dirLight);

// Procedural Summoner's Rift Road & Grass Textures
function makeLaneTexture() {
  const c = document.createElement("canvas");
  c.width = 512; c.height = 256;
  const g = c.getContext("2d");
  g.fillStyle = "#343e35";
  g.fillRect(0, 0, 512, 256);
  for (let i = 0; i < 650; i++) {
    const x = Math.random() * 512;
    const y = Math.random() * 256;
    const r = 4 + Math.random() * 14;
    g.fillStyle = Math.random() > 0.5 ? "rgba(78, 92, 74, 0.18)" : "rgba(24, 31, 27, 0.22)";
    g.beginPath(); g.arc(x, y, r, 0, Math.PI * 2); g.fill();
  }
  g.fillStyle = "rgba(176, 155, 102, 0.26)";
  g.fillRect(0, 8, 512, 7);
  g.fillRect(0, 241, 512, 7);
  const tex = new THREE.CanvasTexture(c);
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.RepeatWrapping;
  return tex;
}

// Summoner's Rift Base Ground
const ground = new THREE.Mesh(
  new THREE.PlaneGeometry(156, 156),
  new THREE.MeshStandardMaterial({ color: 0x16271d, roughness: 0.96 })
);
ground.rotation.x = -Math.PI / 2;
ground.position.y = -0.05;
ground.receiveShadow = true;
scene.add(ground);

// Curved Top-Lane Road Ribbon Geometry along L-shaped spline
function buildRibbonGeometry(uStart, uEnd, l0, l1, steps, yHeight = 0.01) {
  const positions = [];
  const uvs = [];
  const indices = [];
  for (let i = 0; i <= steps; i++) {
    const f = i / steps;
    const u = lerp(uStart, uEnd, f);
    const pA = laneToWorld(u, l0);
    const pB = laneToWorld(u, l1);
    positions.push(pA.x, yHeight, pA.z, pB.x, yHeight, pB.z);
    uvs.push(f * 16.0, 0.0, f * 16.0, 1.0);
    if (i < steps) {
      const base = i * 2;
      indices.push(base, base + 1, base + 2, base + 1, base + 3, base + 2);
    }
  }
  const geo = new THREE.BufferGeometry();
  geo.setAttribute("position", new THREE.Float32BufferAttribute(positions, 3));
  geo.setAttribute("uv", new THREE.Float32BufferAttribute(uvs, 2));
  geo.setIndex(indices);
  geo.computeVertexNormals();
  return geo;
}

const roadMesh = new THREE.Mesh(
  buildRibbonGeometry(0.01, 0.99, -1.06, 1.06, 160, 0.0),
  new THREE.MeshStandardMaterial({ map: makeLaneTexture(), roughness: 0.88, metalness: 0.04, side: THREE.DoubleSide })
);
roadMesh.receiveShadow = true;
scene.add(roadMesh);

// Summoner's Rift Diagonal River (from top inner bend southeast toward Baron Pit & mid)
const [rivStartX, rivStartZ] = srToXZ(2800, 12100);
const [rivEndX, rivEndZ] = srToXZ(8200, 6800);
const riverLen = Math.hypot(rivEndX - rivStartX, rivEndZ - rivStartZ);
const riverMesh = new THREE.Mesh(
  new THREE.PlaneGeometry(riverLen, 10.5),
  new THREE.MeshStandardMaterial({
    color: 0x104c66,
    roughness: 0.18,
    metalness: 0.35,
    transparent: true,
    opacity: 0.86,
  })
);
riverMesh.rotation.x = -Math.PI / 2;
riverMesh.rotation.z = -Math.atan2(rivEndZ - rivStartZ, rivEndX - rivStartX);
riverMesh.position.set((rivStartX + rivEndX) * 0.5, -0.02, (rivStartZ + rivEndZ) * 0.5);
scene.add(riverMesh);

// Iconic Top-Lane Alcove (outside the NW corner bend behind middle bush)
const alcoveCenter = laneToWorld(0.50, -1.48);
const alcovePad = new THREE.Mesh(
  new THREE.CylinderGeometry(5.6, 6.0, 0.16, 20),
  new THREE.MeshStandardMaterial({ color: 0x2d3730, roughness: 0.92 })
);
alcovePad.position.set(alcoveCenter.x, 0.02, alcoveCenter.z);
alcovePad.receiveShadow = true;
scene.add(alcovePad);

// Outer West & North Rift Cliffs + Inner Jungle Rock Walls & Trees
const cliffMat = new THREE.MeshStandardMaterial({ color: 0x252d36, roughness: 0.92, flatShading: true });
const treeLeafMat = new THREE.MeshStandardMaterial({ color: 0x1e4a2b, roughness: 0.85, flatShading: true });
const curveSamples = Array.from({ length: 141 }, (_, i) => topCurve.getPointAt(i / 140));
function distToLaneCenter(x, z) {
  let minD2 = Infinity;
  for (let i = 0; i < curveSamples.length; i++) {
    const dx = x - curveSamples[i].x;
    const dz = z - curveSamples[i].z;
    const d2 = dx * dx + dz * dz;
    if (d2 < minD2) minD2 = d2;
  }
  return Math.sqrt(minD2);
}
function addCliffRock(x, z, r = 2.6, h = 2.5) {
  if (distToLaneCenter(x, z) < LANE_HALF_WIDTH + r * 1.2 + 1.8) return;
  const rock = new THREE.Mesh(new THREE.DodecahedronGeometry(r, 0), cliffMat);
  rock.position.set(x, h * 0.42, z);
  rock.scale.set(1.25, h / (r * 1.4), 1.1);
  rock.castShadow = true;
  rock.receiveShadow = true;
  scene.add(rock);
}
function addRiftTree(x, z, scale = 1.0) {
  if (distToLaneCenter(x, z) < LANE_HALF_WIDTH + 1.6 * scale + 1.5) return;
  const cone = new THREE.Mesh(new THREE.ConeGeometry(1.45 * scale, 3.6 * scale, 6), treeLeafMat);
  cone.position.set(x, 1.8 * scale, z);
  cone.castShadow = true;
  scene.add(cone);
}
// Curve-relative outer cliff wall (-lat side) staying well clear of the road & alcove opening
for (let u = 0.04, idx = 0; u <= 0.96; u += 0.045, idx++) {
  if (u >= 0.42 && u <= 0.58) continue;
  const p = laneToWorld(u, -1.78);
  addCliffRock(p.x, p.z, 2.3 + (idx % 3) * 0.25, 2.2 + (idx % 3) * 0.3);
}
// Alcove outer crescent wall
for (let ang = -Math.PI * 0.92; ang <= -Math.PI * 0.15; ang += 0.35) {
  addCliffRock(alcoveCenter.x + Math.cos(ang) * 8.4, alcoveCenter.z + Math.sin(ang) * 8.4, 1.8, 2.1);
}
// Inner Blue & Red Jungle Walls / Tri-bush & Topsides (stay clear of road & river)
const innerWallPtsSR = [
  [2800, 5600], [2950, 7400], [3100, 9000], [3800, 10200],
  [5400, 11800], [7400, 11700], [9200, 11400], [10800, 10600],
  [5200, 7200], [6400, 8600], [8800, 9200],
];
innerWallPtsSR.forEach(([sx, sy], idx) => {
  let [wx, wz] = srToXZ(sx, sy);
  const r = 2.5 + (idx % 2) * 0.4;
  const minClear = LANE_HALF_WIDTH + r * 1.2 + 1.8;
  const d = distToLaneCenter(wx, wz);
  if (d < minClear) {
    const len = Math.hypot(wx, wz) || 1;
    const shift = minClear - d + 0.8;
    wx += (-wx / len) * shift;
    wz += (-wz / len) * shift;
  }
  addCliffRock(wx, wz, r, 2.4);
  addRiftTree(wx + 2.8, wz + 2.2, 1.15);
  addRiftTree(wx - 2.6, wz + 2.4, 0.95);
});

// Curved Top-Lane 3 Bushes matching TOP_BUSHES exactly
const BUSH_DEFS = [
  [0.405, 0.455, -1.0, -0.58],
  [0.475, 0.525, -1.0, -0.58],
  [0.545, 0.595, -1.0, -0.58],
];
const bushVisuals = BUSH_DEFS.map(([p0, p1, l0, l1]) => {
  const grp = new THREE.Group();
  const pad = new THREE.Mesh(
    buildRibbonGeometry(p0, p1, l0, l1, 10, 0.025),
    new THREE.MeshStandardMaterial({ color: 0x163d22, roughness: 0.95, side: THREE.DoubleSide })
  );
  grp.add(pad);

  const tuftMat = new THREE.MeshStandardMaterial({
    color: 0x2f8545,
    roughness: 0.78,
    transparent: true,
    opacity: 0.92,
  });
  const tufts = [];
  for (let i = 0; i < 18; i++) {
    const fp = lerp(p0 + 0.004, p1 - 0.004, (i % 9) / 8);
    const fl = lerp(l0 + 0.06, l1 - 0.06, Math.floor(i / 9));
    const wp = laneToWorld(fp, fl);
    const cone = new THREE.Mesh(new THREE.ConeGeometry(0.55, 1.25, 6), tuftMat);
    cone.position.set(wp.x, 0.58, wp.z);
    cone.rotation.z = (Math.random() - 0.5) * 0.25;
    cone.castShadow = true;
    grp.add(cone);
    tufts.push(cone);
  }
  scene.add(grp);
  return { p0, p1, l0, l1, mat: tuftMat, tufts };
});

// Blue & Red Fountains placed on curve
function buildFountain(pos, colorHex) {
  const wp = laneToWorld(pos, 0.0);
  const grp = new THREE.Group();
  const pad = new THREE.Mesh(
    new THREE.CylinderGeometry(5.0, 5.5, 0.28, 24),
    new THREE.MeshStandardMaterial({ color: 0x1e293b, roughness: 0.7 })
  );
  pad.position.set(wp.x, 0.12, wp.z);
  pad.receiveShadow = true;
  grp.add(pad);

  const ring = new THREE.Mesh(
    new THREE.RingGeometry(4.1, 4.7, 32),
    new THREE.MeshBasicMaterial({ color: colorHex, side: THREE.DoubleSide, transparent: true, opacity: 0.65 })
  );
  ring.rotation.x = -Math.PI / 2;
  ring.position.set(wp.x, 0.28, wp.z);
  grp.add(ring);

  const obelisk = new THREE.Mesh(
    new THREE.OctahedronGeometry(1.15, 0),
    new THREE.MeshStandardMaterial({ color: colorHex, emissive: colorHex, emissiveIntensity: 0.75 })
  );
  obelisk.position.set(wp.x, 2.6, wp.z);
  grp.add(obelisk);
  scene.add(grp);
  return obelisk;
}
const blueObelisk = buildFountain(0.04, 0x3b82f6);
const redObelisk = buildFountain(0.96, 0xef4444);

// Blue & Red Outer Turrets (placed on curve with proportional TURRET_RANGE ring)
const TURRET_RADIUS_WORLD = 0.065 * CURVE_LEN;
function buildTurretMesh(side, pos) {
  const colorHex = side === 0 ? 0x3b82f6 : 0xef4444;
  const wp = laneToWorld(pos, 0.0);
  const grp = new THREE.Group();
  grp.position.set(wp.x, 0, wp.z);

  const base = new THREE.Mesh(
    new THREE.CylinderGeometry(1.3, 1.65, 0.85, 10),
    new THREE.MeshStandardMaterial({ color: 0x3b4454, roughness: 0.75 })
  );
  base.position.y = 0.425;
  base.castShadow = true;
  base.receiveShadow = true;
  grp.add(base);

  const pillar = new THREE.Mesh(
    new THREE.CylinderGeometry(0.76, 1.05, 3.0, 8),
    new THREE.MeshStandardMaterial({ color: 0x525e73, roughness: 0.65 })
  );
  pillar.position.y = 2.25;
  pillar.castShadow = true;
  grp.add(pillar);

  const trim = new THREE.Mesh(
    new THREE.TorusGeometry(0.84, 0.13, 8, 20),
    new THREE.MeshStandardMaterial({ color: colorHex, emissive: colorHex, emissiveIntensity: 0.45 })
  );
  trim.rotation.x = Math.PI / 2;
  trim.position.y = 3.65;
  grp.add(trim);

  const crystal = new THREE.Mesh(
    new THREE.OctahedronGeometry(0.72, 0),
    new THREE.MeshStandardMaterial({ color: colorHex, emissive: colorHex, emissiveIntensity: 0.9, roughness: 0.2 })
  );
  crystal.position.y = 4.65;
  grp.add(crystal);

  const plates = [];
  for (let i = 0; i < 5; i++) {
    const ang = -0.8 + i * 0.4 + (side === 0 ? 0 : Math.PI);
    const pip = new THREE.Mesh(
      new THREE.BoxGeometry(0.32, 0.52, 0.16),
      new THREE.MeshStandardMaterial({ color: 0xf59e0b, emissive: 0xb45309, emissiveIntensity: 0.4 })
    );
    pip.position.set(Math.cos(ang) * 1.5, 1.05, Math.sin(ang) * 1.5);
    pip.rotation.y = -ang + Math.PI / 2;
    grp.add(pip);
    plates.push(pip);
  }

  const rangeMat = new THREE.MeshBasicMaterial({
    color: side === 0 ? 0x3b82f6 : 0xef4444,
    side: THREE.DoubleSide,
    transparent: true,
    opacity: 0.16,
  });
  const rangeRing = new THREE.Mesh(
    new THREE.RingGeometry(TURRET_RADIUS_WORLD - 0.22, TURRET_RADIUS_WORLD, 64),
    rangeMat
  );
  rangeRing.rotation.x = -Math.PI / 2;
  rangeRing.position.y = 0.04;
  grp.add(rangeRing);

  scene.add(grp);
  return { grp, crystal, plates, rangeMat, alertTimer: 0 };
}
const turretMeshes = [buildTurretMesh(0, 0.28), buildTurretMesh(1, 0.72)];

// Built-in Stylized 3D Champions (proportional to curve scale)
function buildStylizedChampion(champKey, side) {
  const root = new THREE.Group();
  const rig = new THREE.Group();
  rig.scale.setScalar(1.22);
  root.add(rig);

  const isGaren = champKey === "Garen";
  const isKSante = champKey === "KSante";
  const isAatrox = champKey === "Aatrox";
  const isTeemo = champKey === "Teemo";
  if (isTeemo) rig.scale.setScalar(0.92);
  const primaryCol = isGaren ? 0x1d4ed8 : (isKSante ? 0x27272a : (isAatrox ? 0x7f1d1d : (isTeemo ? 0x15803d : 0x991b1b)));
  const trimCol = isGaren ? 0xd97706 : (isKSante ? 0xf59e0b : (isAatrox ? 0xdc2626 : (isTeemo ? 0x84cc16 : 0xd4af37)));
  const armorMat = new THREE.MeshStandardMaterial({ color: primaryCol, roughness: 0.45, metalness: isTeemo ? 0.1 : 0.35 });
  const darkMat = new THREE.MeshStandardMaterial({ color: 0x1f2937, roughness: 0.6, metalness: 0.3 });
  const trimMat = new THREE.MeshStandardMaterial({ color: trimCol, roughness: 0.32, metalness: isTeemo ? 0.25 : 0.75 });
  const skinMat = new THREE.MeshStandardMaterial({ color: isGaren ? 0xeabf9f : (isKSante ? 0x6f432c : (isAatrox ? 0x991b1b : (isTeemo ? 0xd6b08a : 0x9c6b4e))), roughness: 0.65 });

  const footRing = new THREE.Mesh(
    new THREE.RingGeometry(0.95, 1.16, 28),
    new THREE.MeshBasicMaterial({
      color: side === 0 ? 0x3b82f6 : 0xef4444,
      side: THREE.DoubleSide,
      transparent: true,
      opacity: 0.85,
    })
  );
  footRing.rotation.x = -Math.PI / 2;
  footRing.position.y = 0.05;
  root.add(footRing);

  const leftLeg = new THREE.Mesh(new THREE.CylinderGeometry(0.18, 0.15, 0.72, 8), darkMat);
  leftLeg.position.set(0, 0.36, -0.22);
  leftLeg.castShadow = true;
  const rightLeg = leftLeg.clone();
  rightLeg.position.set(0, 0.36, 0.22);
  rig.add(leftLeg, rightLeg);

  const torso = new THREE.Mesh(new THREE.BoxGeometry(0.68, 0.88, isGaren ? 0.88 : (isKSante ? 0.94 : (isAatrox ? 0.90 : 0.72))), armorMat);
  torso.position.y = 1.12;
  torso.castShadow = true;
  rig.add(torso);

  const pauldronGeo = new THREE.SphereGeometry(isGaren ? 0.34 : (isKSante ? 0.36 : (isAatrox ? 0.35 : 0.28)), 10, 8);
  const pL = new THREE.Mesh(pauldronGeo, trimMat);
  pL.position.set(0, 1.48, -0.52);
  pL.scale.set(1.0, 0.85, 1.0);
  const pR = pL.clone();
  pR.position.z = 0.52;
  rig.add(pL, pR);

  const cape = new THREE.Mesh(new THREE.BoxGeometry(0.1, isAatrox ? 1.18 : 0.95, isAatrox ? 1.15 : 0.72), new THREE.MeshStandardMaterial({
    color: isGaren ? 0x1e40af : (isKSante ? 0x0f766e : (isAatrox ? 0x450a0a : 0x450a0a)),
    roughness: 0.8,
  }));
  cape.position.set(-0.42, 1.02, 0);
  cape.rotation.z = 0.22;
  rig.add(cape);

  const head = new THREE.Mesh(new THREE.SphereGeometry(isTeemo ? 0.34 : 0.26, 12, 10), skinMat);
  head.position.set(0.05, 1.78, 0);
  head.castShadow = true;
  rig.add(head);
  if (isTeemo) {
    const hatCap = new THREE.Mesh(
      new THREE.ConeGeometry(0.42, 0.46, 10),
      new THREE.MeshStandardMaterial({ color: 0x166534, roughness: 0.75 })
    );
    hatCap.position.set(0.02, 2.16, 0);
    const feather = new THREE.Mesh(
      new THREE.BoxGeometry(0.08, 0.32, 0.14),
      new THREE.MeshStandardMaterial({ color: 0xef4444, roughness: 0.6 })
    );
    feather.position.set(-0.08, 2.24, 0.32);
    feather.rotation.x = 0.35;
    rig.add(hatCap, feather);
  }

  const weaponPivot = new THREE.Group();
  weaponPivot.position.set(0.1, 1.25, 0.52);
  rig.add(weaponPivot);
  const offhandPivot = new THREE.Group();
  offhandPivot.position.set(0.1, 1.25, -0.52);
  rig.add(offhandPivot);

  if (isGaren) {
    const hilt = new THREE.Mesh(new THREE.CylinderGeometry(0.06, 0.06, 0.45, 8), trimMat);
    hilt.rotation.z = -Math.PI / 2;
    hilt.position.set(0.2, 0, 0);
    const guard = new THREE.Mesh(new THREE.BoxGeometry(0.12, 0.12, 0.55), trimMat);
    guard.position.set(0.45, 0, 0);
    const blade = new THREE.Mesh(
      new THREE.BoxGeometry(1.45, 0.08, 0.28),
      new THREE.MeshStandardMaterial({ color: 0xe2e8f0, metalness: 0.85, roughness: 0.2 })
    );
    blade.position.set(1.18, 0, 0);
    blade.castShadow = true;
    weaponPivot.add(hilt, guard, blade);
  } else if (isKSante) {
    const makeTonfa = () => {
      const g = new THREE.Group();
      const body = new THREE.Mesh(
        new THREE.BoxGeometry(0.88, 0.14, 0.24),
        new THREE.MeshStandardMaterial({ color: 0x0f766e, emissive: 0x134e4a, metalness: 0.65, roughness: 0.3 })
      );
      body.position.set(0.55, 0, 0);
      body.castShadow = true;
      const edge = new THREE.Mesh(new THREE.BoxGeometry(0.92, 0.05, 0.28), trimMat);
      edge.position.set(0.55, 0.08, 0);
      g.add(body, edge);
      return g;
    };
    weaponPivot.add(makeTonfa());
    offhandPivot.add(makeTonfa());
  } else if (isAatrox) {
    const makeDarkinBlade = () => {
      const g = new THREE.Group();
      const hilt = new THREE.Mesh(new THREE.CylinderGeometry(0.06, 0.06, 0.50, 8), darkMat);
      hilt.rotation.z = -Math.PI / 2;
      hilt.position.set(0.22, 0, 0);
      const blade = new THREE.Mesh(
        new THREE.BoxGeometry(1.75, 0.10, 0.34),
        new THREE.MeshStandardMaterial({ color: 0x991b1b, emissive: 0x450a0a, metalness: 0.7, roughness: 0.25 })
      );
      blade.position.set(1.28, 0, 0);
      blade.castShadow = true;
      const core = new THREE.Mesh(
        new THREE.BoxGeometry(0.45, 0.13, 0.38),
        new THREE.MeshStandardMaterial({ color: 0xef4444, emissive: 0x991b1b, roughness: 0.2 })
      );
      core.position.set(0.62, 0, 0);
      g.add(hilt, core, blade);
      return g;
    };
    weaponPivot.add(makeDarkinBlade());
  } else if (isTeemo) {
    const makeBlowgun = () => {
      const g = new THREE.Group();
      const tube = new THREE.Mesh(
        new THREE.CylinderGeometry(0.055, 0.065, 1.35, 8),
        new THREE.MeshStandardMaterial({ color: 0x65a30d, roughness: 0.65 })
      );
      tube.rotation.z = -Math.PI / 2;
      tube.position.set(0.72, 0, 0);
      tube.castShadow = true;
      const tip = new THREE.Mesh(
        new THREE.CylinderGeometry(0.08, 0.08, 0.14, 8),
        new THREE.MeshStandardMaterial({ color: 0xa855f7, emissive: 0x6b21a8, roughness: 0.3 })
      );
      tip.rotation.z = -Math.PI / 2;
      tip.position.set(1.36, 0, 0);
      g.add(tube, tip);
      return g;
    };
    weaponPivot.add(makeBlowgun());
  } else {
    const makeBlade = () => {
      const g = new THREE.Group();
      const handle = new THREE.Mesh(new THREE.CylinderGeometry(0.05, 0.05, 0.35, 8), trimMat);
      handle.rotation.z = -Math.PI / 2;
      handle.position.set(0.2, 0, 0);
      const curved = new THREE.Mesh(
        new THREE.BoxGeometry(0.92, 0.06, 0.18),
        new THREE.MeshStandardMaterial({ color: 0xb91c1c, emissive: 0x450a0a, metalness: 0.75, roughness: 0.25 })
      );
      curved.position.set(0.74, 0, 0);
      curved.rotation.y = 0.18;
      curved.castShadow = true;
      g.add(handle, curved);
      return g;
    };
    weaponPivot.add(makeBlade());
    offhandPivot.add(makeBlade());
  }

  const shieldMesh = new THREE.Mesh(
    new THREE.SphereGeometry(1.48, 18, 14),
    new THREE.MeshBasicMaterial({
      color: isGaren ? 0xfacc15 : (isKSante ? 0x2dd4bf : (isAatrox ? 0xf87171 : 0xef4444)),
      transparent: true,
      opacity: 0.26,
      wireframe: true,
    })
  );
  shieldMesh.position.y = 1.25;
  shieldMesh.visible = false;
  root.add(shieldMesh);

  const spinGroup = new THREE.Group();
  const spinRing = new THREE.Mesh(
    new THREE.RingGeometry(1.6, 5.2, 32),
    new THREE.MeshBasicMaterial({ color: 0xfde047, side: THREE.DoubleSide, transparent: true, opacity: 0.34 })
  );
  spinRing.rotation.x = -Math.PI / 2;
  spinRing.position.y = 0.18;
  spinGroup.add(spinRing);
  spinGroup.visible = false;
  root.add(spinGroup);

  const startPos = laneToWorld(side === 0 ? 0.27 : 0.73, 0.0);
  scene.add(root);
  return {
    root,
    builtinRig: rig,
    customGroup: null,
    mixer: null,
    actions: {},
    activeAction: null,
    leftLeg,
    rightLeg,
    weaponPivot,
    offhandPivot,
    shieldMesh,
    spinGroup,
    footRing,
    scale: 1.0,
    yaw: 0.0,
    yOff: 0.0,
    aaTimer: 0.0,
    aaDuration: 0.42,
    aaYaw: null,
    aaHand: 0,
    aaEmpowered: false,
    aaTargetKind: "champ",
    skillTimer: 0.0,
    lastSkill: "",
    worldX: startPos.x,
    worldZ: startPos.z,
    worldYaw: worldDirToYaw(localFacingToWorldDir(side === 0 ? 0.27 : 0.73, side === 0 ? 0 : Math.PI)),
  };
}

const champObjs = [
  buildStylizedChampion(metaBlue, 0),
  buildStylizedChampion(metaRed, 1),
];

// External GLB Hot-Swap + AnimationMixer
const gltfLoader = new GLTFLoader();
function mapGlbAnimations(mixer, animations) {
  const mapped = {};
  if (!animations || !animations.length) return mapped;
  const rules = [
    ["death", /(death|die|dead)/i],
    ["recall", /(recall|back|teleport)/i],
    ["r", /(spell4|_r\b|^r$|ult)/i],
    ["e", /(spell3|_e\b|^e$|spin|whirl)/i],
    ["w", /(spell2|_w\b|^w$|shield)/i],
    ["q", /(spell1|_q\b|^q$)/i],
    ["attack", /(attack|aa|crit|slash)/i],
    ["run", /(run|walk|move)/i],
    ["idle", /(idle|stand|breath)/i],
  ];
  for (const [slot, rx] of rules) {
    const clip = animations.find((c) => rx.test(c.name));
    if (clip) {
      const act = mixer.clipAction(clip);
      if (slot === "death") act.setLoop(THREE.LoopOnce);
      mapped[slot] = act;
    }
  }
  if (!mapped.idle) mapped.idle = mixer.clipAction(animations[0]);
  if (!mapped.run) mapped.run = mapped.idle;
  return mapped;
}

function playGlbSlot(ch, slot) {
  if (!ch.mixer || !ch.actions) return;
  const next = ch.actions[slot] || ch.actions.idle;
  if (!next || next === ch.activeAction) return;
  if (ch.activeAction) ch.activeAction.fadeOut(0.15);
  next.reset().fadeIn(0.15).play();
  ch.activeAction = next;
}

function applyGlbTransform(ch) {
  if (!ch.customGroup) return;
  ch.customGroup.scale.setScalar(ch.scale);
  ch.customGroup.rotation.y = ch.yaw;
  ch.customGroup.position.y = ch.yOff;
}

async function loadGlbForSide(side, url, label) {
  const ch = champObjs[side];
  const sideKey = side === 0 ? "blue" : "red";
  const statusEl = document.getElementById(`status-${sideKey}`);
  return new Promise((resolve) => {
    gltfLoader.load(
      url,
      (gltf) => {
        if (ch.customGroup) ch.root.remove(ch.customGroup);
        const model = gltf.scene;
        const box = new THREE.Box3().setFromObject(model);
        const h = Math.max(0.01, box.max.y - box.min.y);
        const autoScale = 2.6 / h;
        model.position.set(0, -box.min.y * autoScale, 0);
        model.traverse((n) => {
          if (n.isMesh) { n.castShadow = true; n.receiveShadow = true; }
        });
        const holder = new THREE.Group();
        holder.add(model);
        ch.customGroup = holder;
        ch.scale = autoScale;
        document.getElementById(`scale-${sideKey}`).value = Math.min(5, Math.max(0.1, autoScale)).toFixed(2);
        document.getElementById(`val-scale-${sideKey}`).textContent = autoScale.toFixed(2);
        applyGlbTransform(ch);
        ch.builtinRig.visible = false;
        ch.root.add(holder);

        if (gltf.animations && gltf.animations.length > 0) {
          ch.mixer = new THREE.AnimationMixer(model);
          ch.actions = mapGlbAnimations(ch.mixer, gltf.animations);
          ch.activeAction = null;
          playGlbSlot(ch, "idle");
          statusEl.textContent = `${label} (${gltf.animations.length} clips)`;
        } else {
          ch.mixer = null;
          ch.actions = {};
          statusEl.textContent = `${label} (static mesh)`;
        }
        resolve(true);
      },
      undefined,
      () => {
        statusEl.textContent = "Built-in Stylized Model";
        resolve(false);
      }
    );
  });
}

function resetBuiltinSide(side) {
  const ch = champObjs[side];
  const sideKey = side === 0 ? "blue" : "red";
  if (ch.customGroup) {
    ch.root.remove(ch.customGroup);
    ch.customGroup = null;
  }
  ch.mixer = null;
  ch.actions = {};
  ch.activeAction = null;
  ch.builtinRig.visible = true;
  document.getElementById(`status-${sideKey}`).textContent = "Built-in Stylized Model";
}

if (AUTO_ASSETS_BASE) {
  loadGlbForSide(0, `${AUTO_ASSETS_BASE}/${metaBlue.toLowerCase()}.glb`, `${metaBlue}.glb`);
  loadGlbForSide(1, `${AUTO_ASSETS_BASE}/${metaRed.toLowerCase()}.glb`, `${metaRed}.glb`);
}

[0, 1].forEach((side) => {
  const key = side === 0 ? "blue" : "red";
  const fileInput = document.getElementById(`file-${key}`);
  const dropZone = document.getElementById(`drop-${key}`);
  const handleFile = (file) => {
    if (!file) return;
    const url = URL.createObjectURL(file);
    loadGlbForSide(side, url, file.name);
  };
  fileInput.addEventListener("change", (e) => handleFile(e.target.files?.[0]));
  dropZone.addEventListener("dragover", (e) => { e.preventDefault(); dropZone.classList.add("dragover"); });
  dropZone.addEventListener("dragleave", () => dropZone.classList.remove("dragover"));
  dropZone.addEventListener("drop", (e) => {
    e.preventDefault();
    dropZone.classList.remove("dragover");
    handleFile(e.dataTransfer.files?.[0]);
  });
  document.getElementById(`reset-${key}`).onclick = () => resetBuiltinSide(side);

  const sEl = document.getElementById(`scale-${key}`);
  const yEl = document.getElementById(`yaw-${key}`);
  const oEl = document.getElementById(`yoff-${key}`);
  sEl.oninput = () => {
    champObjs[side].scale = Number(sEl.value);
    document.getElementById(`val-scale-${key}`).textContent = champObjs[side].scale.toFixed(2);
    applyGlbTransform(champObjs[side]);
  };
  yEl.oninput = () => {
    const deg = Number(yEl.value);
    champObjs[side].yaw = (deg * Math.PI) / 180;
    document.getElementById(`val-yaw-${key}`).textContent = `${deg}°`;
    applyGlbTransform(champObjs[side]);
  };
  oEl.oninput = () => {
    champObjs[side].yOff = Number(oEl.value);
    document.getElementById(`val-yoff-${key}`).textContent = champObjs[side].yOff.toFixed(2);
    applyGlbTransform(champObjs[side]);
  };
});

document.getElementById("models-toggle").onclick = () => {
  const b = document.getElementById("models-body");
  b.classList.toggle("collapsed");
  document.getElementById("models-arrow").textContent = b.classList.contains("collapsed") ? "▼" : "▲";
};
document.getElementById("events-toggle").onclick = () => {
  const el = document.getElementById("events-list");
  const hide = el.style.display === "none";
  el.style.display = hide ? "flex" : "none";
  document.getElementById("events-arrow").textContent = hide ? "▲" : "▼";
};

// Dynamic Minions Pool (keyed by uid)
const minionPool = new Map();
function getOrCreateMinionObj(m) {
  let obj = minionPool.get(m.uid);
  if (obj) return obj;
  const grp = new THREE.Group();
  grp.scale.setScalar(1.22);
  const teamCol = m.side === 0 ? 0x3b82f6 : 0xef4444;
  const trimCol = m.side === 0 ? 0x93c5fd : 0xfca5a5;
  const bodyMat = new THREE.MeshStandardMaterial({ color: teamCol, roughness: 0.55 });
  const trimMat = new THREE.MeshStandardMaterial({ color: trimCol, roughness: 0.4 });

  if (m.kind === "cannon") {
    const cart = new THREE.Mesh(new THREE.BoxGeometry(0.75, 0.42, 0.62), bodyMat);
    cart.position.y = 0.28;
    cart.castShadow = true;
    const barrel = new THREE.Mesh(new THREE.CylinderGeometry(0.13, 0.16, 0.72, 10), trimMat);
    barrel.rotation.z = -Math.PI / 2.6;
    barrel.position.set(0.25, 0.56, 0);
    grp.add(cart, barrel);
  } else if (m.kind === "caster") {
    const robe = new THREE.Mesh(new THREE.ConeGeometry(0.26, 0.72, 8), bodyMat);
    robe.position.y = 0.36;
    robe.castShadow = true;
    const orb = new THREE.Mesh(new THREE.SphereGeometry(0.11, 8, 8), new THREE.MeshBasicMaterial({ color: trimCol }));
    orb.position.set(0.22, 0.65, 0);
    grp.add(robe, orb);
  } else {
    const body = new THREE.Mesh(new THREE.CylinderGeometry(0.22, 0.26, 0.56, 8), bodyMat);
    body.position.y = 0.28;
    body.castShadow = true;
    const shield = new THREE.Mesh(new THREE.BoxGeometry(0.08, 0.36, 0.32), trimMat);
    shield.position.set(0.24, 0.32, 0);
    grp.add(body, shield);
  }

  const aggroRing = new THREE.Mesh(
    new THREE.RingGeometry(0.42, 0.54, 18),
    new THREE.MeshBasicMaterial({ color: 0xef4444, side: THREE.DoubleSide })
  );
  aggroRing.rotation.x = -Math.PI / 2;
  aggroRing.position.y = 0.03;
  aggroRing.visible = false;
  grp.add(aggroRing);

  const beamGeo = new THREE.BufferGeometry();
  beamGeo.setAttribute("position", new THREE.BufferAttribute(new Float32Array(6), 3));
  const aggroBeam = new THREE.Line(
    beamGeo,
    new THREE.LineBasicMaterial({ color: 0xf97316, transparent: true, opacity: 0.72 })
  );
  aggroBeam.frustumCulled = false;
  aggroBeam.visible = false;
  scene.add(aggroBeam);

  const dom = document.createElement("div");
  dom.className = "minion-oh";
  dom.innerHTML = `<div class="minion-aggro-bang">!</div><div class="minion-oh-track"><div class="minion-oh-fill" style="background:${m.side === 0 ? "#60a5fa" : "#f87171"}"></div></div>`;
  document.getElementById("overlay-layer").appendChild(dom);

  const wp = laneToWorld(m.pos, m.lat || 0);
  scene.add(grp);
  obj = { grp, aggroRing, aggroBeam, dom, x: wp.x, z: wp.z, lungeTimer: 0, atkYaw: null };
  minionPool.set(m.uid, obj);
  return obj;
}

const selectionRing = new THREE.Mesh(
  new THREE.RingGeometry(1.15, 1.38, 32),
  new THREE.MeshBasicMaterial({ color: 0x38bdf8, side: THREE.DoubleSide, transparent: true, opacity: 0.9 })
);
selectionRing.rotation.x = -Math.PI / 2;
selectionRing.position.y = 0.06;
selectionRing.visible = false;
scene.add(selectionRing);

// VFX & Projectiles
const vfxList = [];
function spawnRingVfx(x, z, colorHex, maxRadius, duration = 0.55) {
  const mat = new THREE.MeshBasicMaterial({ color: colorHex, side: THREE.DoubleSide, transparent: true, opacity: 0.75 });
  const mesh = new THREE.Mesh(new THREE.RingGeometry(maxRadius * 0.45, maxRadius, 32), mat);
  mesh.rotation.x = -Math.PI / 2;
  mesh.position.set(x, 0.1, z);
  mesh.scale.setScalar(0.25);
  scene.add(mesh);
  vfxList.push({
    mesh,
    age: 0,
    maxAge: duration,
    update: (dt, age, p) => {
      mesh.scale.setScalar(0.25 + p * 0.85);
      mat.opacity = 0.75 * (1.0 - p);
    },
  });
}

function spawnArcSlashVfx(x, z, worldYaw, colorHex, radius = 5.8, duration = 0.48) {
  const mat = new THREE.MeshBasicMaterial({ color: colorHex, side: THREE.DoubleSide, transparent: true, opacity: 0.82 });
  const mesh = new THREE.Mesh(new THREE.RingGeometry(radius * 0.52, radius, 28, 1, -1.1, 2.2), mat);
  mesh.rotation.x = -Math.PI / 2;
  mesh.rotation.z = worldYaw;
  mesh.position.set(x, 0.16, z);
  scene.add(mesh);
  vfxList.push({
    mesh,
    age: 0,
    maxAge: duration,
    update: (dt, age, p) => {
      mesh.scale.setScalar(0.8 + p * 0.35);
      mat.opacity = 0.82 * (1.0 - p);
    },
  });
}

function spawnQ2SlamVfx(x, z, worldDir, duration = 0.6) {
  const mat = new THREE.MeshBasicMaterial({ color: 0xf97316, side: THREE.DoubleSide, transparent: true, opacity: 0.85 });
  const mesh = new THREE.Mesh(new THREE.PlaneGeometry(7.2, 2.0), mat);
  mesh.rotation.x = -Math.PI / 2;
  mesh.rotation.z = worldDirToYaw(worldDir);
  mesh.position.set(x + worldDir.x * 3.4, 0.14, z + worldDir.z * 3.4);
  scene.add(mesh);
  vfxList.push({
    mesh,
    age: 0,
    maxAge: duration,
    update: (dt, age, p) => { mat.opacity = 0.85 * (1.0 - p); },
  });
}

function spawnDemacianJusticeSword(tx, tz) {
  const grp = new THREE.Group();
  const bladeMat = new THREE.MeshBasicMaterial({ color: 0xfef08a, transparent: true, opacity: 0.92 });
  const blade = new THREE.Mesh(new THREE.ConeGeometry(0.85, 6.4, 4), bladeMat);
  blade.rotation.x = Math.PI;
  blade.position.y = 3.2;
  const hilt = new THREE.Mesh(new THREE.BoxGeometry(2.5, 0.32, 0.42), bladeMat);
  hilt.position.y = 6.3;
  grp.add(blade, hilt);
  grp.position.set(tx, 10.5, tz);
  scene.add(grp);
  vfxList.push({
    mesh: grp,
    age: 0,
    maxAge: 0.95,
    update: (dt, age, p) => {
      const fall = Math.min(1.0, p * 3.2);
      grp.position.y = 10.5 * (1.0 - fall);
      bladeMat.opacity = p < 0.55 ? 0.95 : 0.95 * (1.0 - (p - 0.55) / 0.45);
    },
  });
  spawnRingVfx(tx, tz, 0xfacc15, 5.2, 0.8);
}

function spawnDashAfterimage(x0, z0, x1, z1, colorHex) {
  const mat = new THREE.MeshBasicMaterial({ color: colorHex, transparent: true, opacity: 0.65 });
  const len = Math.hypot(x1 - x0, z1 - z0) || 0.1;
  const line = new THREE.Mesh(new THREE.CylinderGeometry(0.11, 0.11, len, 8), mat);
  line.position.set((x0 + x1) * 0.5, 1.0, (z0 + z1) * 0.5);
  line.rotation.z = Math.PI / 2;
  line.rotation.y = Math.atan2(-(z1 - z0), x1 - x0);
  scene.add(line);
  vfxList.push({
    mesh: line,
    age: 0,
    maxAge: 0.5,
    update: (dt, age, p) => { mat.opacity = 0.65 * (1.0 - p); },
  });
}

function spawnTurretShot(x0, z0, x1, z1, side, targetChamp) {
  const col = targetChamp ? 0xfacc15 : (side === 0 ? 0x60a5fa : 0xf87171);
  const mat = new THREE.MeshBasicMaterial({ color: col });
  const orb = new THREE.Mesh(new THREE.SphereGeometry(targetChamp ? 0.42 : 0.28, 10, 10), mat);
  orb.position.set(x0, 4.65, z0);
  scene.add(orb);
  vfxList.push({
    mesh: orb,
    age: 0,
    maxAge: 0.32,
    update: (dt, age, p) => {
      orb.position.set(lerp(x0, x1, p), lerp(4.65, 0.8, p), lerp(z0, z1, p));
    },
  });
}

function spawnMinionShot(x0, z0, x1, z1, side, kind, toChamp) {
  const col = toChamp ? 0xfb923c : (side === 0 ? 0x60a5fa : 0xf87171);
  const rad = kind === "cannon" ? 0.22 : (toChamp ? 0.16 : 0.12);
  const orb = new THREE.Mesh(
    new THREE.SphereGeometry(rad, 8, 8),
    new THREE.MeshBasicMaterial({ color: col })
  );
  orb.position.set(x0, 0.75, z0);
  scene.add(orb);
  vfxList.push({
    mesh: orb,
    age: 0,
    maxAge: 0.26,
    update: (dt, age, p) => {
      orb.position.set(lerp(x0, x1, p), lerp(0.75, toChamp ? 1.05 : 0.65, p), lerp(z0, z1, p));
    },
  });
}

function spawnAaDartVfx(x0, z0, x1, z1, colorHex = 0x84cc16, size = 0.18, duration = 0.24) {
  const grp = new THREE.Group();
  const mat = new THREE.MeshBasicMaterial({ color: colorHex });
  const body = new THREE.Mesh(new THREE.ConeGeometry(size, size * 3.4, 8), mat);
  body.rotation.z = -Math.PI / 2;
  grp.add(body);
  const yaw = Math.atan2(-(z1 - z0), x1 - x0);
  grp.rotation.y = yaw;
  grp.position.set(x0, 1.15, z0);
  scene.add(grp);
  vfxList.push({
    mesh: grp,
    age: 0,
    maxAge: duration,
    update: (dt, age, p) => {
      grp.position.set(lerp(x0, x1, p), lerp(1.15, 0.95, p), lerp(z0, z1, p));
    },
  });
  const spMat = new THREE.MeshBasicMaterial({ color: colorHex, transparent: true, opacity: 0.85 });
  const spark = new THREE.Mesh(new THREE.SphereGeometry(size * 1.3, 8, 8), spMat);
  spark.position.set(x1, 0.95, z1);
  scene.add(spark);
  vfxList.push({
    mesh: spark,
    age: 0,
    maxAge: duration + 0.12,
    update: (dt, age, p) => {
      spark.scale.setScalar(0.4 + p * 1.4);
      spMat.opacity = 0.85 * (1.0 - p);
    },
  });
}

// Dynamic Teemo Noxious Trap (Mushroom) Pool
const trapPool = new Map();
function getOrCreateTrapObj(tr) {
  let obj = trapPool.get(tr.uid);
  if (obj) return obj;
  const grp = new THREE.Group();
  const stem = new THREE.Mesh(
    new THREE.CylinderGeometry(0.18, 0.24, 0.36, 10),
    new THREE.MeshStandardMaterial({ color: 0xe2e8f0, roughness: 0.7 })
  );
  stem.position.y = 0.18;
  const capMat = new THREE.MeshStandardMaterial({
    color: 0x9333ea,
    emissive: 0x4c1d95,
    emissiveIntensity: 0.55,
    roughness: 0.35,
  });
  const cap = new THREE.Mesh(new THREE.SphereGeometry(0.46, 12, 8, 0, Math.PI * 2, 0, Math.PI * 0.58), capMat);
  cap.position.y = 0.34;
  const ring = new THREE.Mesh(
    new THREE.RingGeometry(0.75, 0.92, 22),
    new THREE.MeshBasicMaterial({ color: 0x84cc16, side: THREE.DoubleSide, transparent: true, opacity: 0.35 })
  );
  ring.rotation.x = -Math.PI / 2;
  ring.position.y = 0.04;
  grp.add(stem, cap, ring);
  scene.add(grp);
  obj = { grp, capMat, ring };
  trapPool.set(tr.uid, obj);
  return obj;
}

function spawnAaSlashVfx(x0, z0, x1, z1, side, targetKind, empowered) {
  const dx = x1 - x0;
  const dz = z1 - z0;
  const dist = Math.hypot(dx, dz);
  const yaw = dist > 1e-4 ? Math.atan2(-dz, dx) : (side === 0 ? 0 : Math.PI);
  const isChamp = targetKind === "champ";
  const slashCol = empowered
    ? 0xf97316
    : (isChamp ? (side === 0 ? 0xfde047 : 0xfb7185) : (side === 0 ? 0x93c5fd : 0xfca5a5));
  const rad = empowered ? 3.1 : (isChamp ? 2.6 : 2.15);
  const dur = empowered ? 0.36 : 0.30;

  // 1. Dynamic tilted 3D melee cleave arc sweeping across target direction
  const arcMat = new THREE.MeshBasicMaterial({
    color: slashCol,
    side: THREE.DoubleSide,
    transparent: true,
    opacity: isChamp || empowered ? 0.92 : 0.78,
  });
  const arc = new THREE.Mesh(new THREE.RingGeometry(rad * 0.42, rad, 22, 1, -0.95, 1.9), arcMat);
  arc.rotation.order = "YXZ";
  arc.rotation.x = -Math.PI / 2 + 0.26;
  arc.rotation.z = yaw - 0.55;
  arc.position.set(x0 + Math.cos(yaw) * 0.35, 1.15, z0 - Math.sin(yaw) * 0.35);
  scene.add(arc);
  vfxList.push({
    mesh: arc,
    age: 0,
    maxAge: dur,
    update: (dt, age, p) => {
      arc.rotation.z = yaw - 0.55 + p * 1.15;
      arc.scale.setScalar(0.72 + p * 0.42);
      arcMat.opacity = (isChamp || empowered ? 0.92 : 0.78) * (1.0 - p);
    },
  });

  // 2. Crisp impact slash + tracer connecting attacker weapon to exact target
  if (dist > 0.25) {
    const beamMat = new THREE.MeshBasicMaterial({
      color: empowered ? 0xfef08a : slashCol,
      transparent: true,
      opacity: isChamp ? 0.72 : 0.52,
    });
    const beam = new THREE.Mesh(
      new THREE.CylinderGeometry(0.05, isChamp ? 0.14 : 0.09, Math.min(dist, 5.5), 6),
      beamMat
    );
    beam.position.set((x0 + x1) * 0.5, 1.0, (z0 + z1) * 0.5);
    beam.rotation.z = Math.PI / 2;
    beam.rotation.y = yaw;
    scene.add(beam);
    vfxList.push({
      mesh: beam,
      age: 0,
      maxAge: 0.22,
      update: (dt, age, p) => { beamMat.opacity = (isChamp ? 0.72 : 0.52) * (1.0 - p); },
    });
  }

  // 3. Target impact spark burst
  const sparkMat = new THREE.MeshBasicMaterial({
    color: empowered ? 0xfef08a : (isChamp ? 0xffffff : slashCol),
    transparent: true,
    opacity: 0.9,
  });
  const spark = new THREE.Mesh(new THREE.OctahedronGeometry(isChamp || empowered ? 0.46 : 0.30, 0), sparkMat);
  spark.position.set(x1, isChamp ? 1.2 : 0.72, z1);
  scene.add(spark);
  vfxList.push({
    mesh: spark,
    age: 0,
    maxAge: 0.26,
    update: (dt, age, p) => {
      spark.scale.setScalar(0.5 + p * 1.65);
      spark.rotation.y += dt * 10;
      sparkMat.opacity = 0.9 * (1.0 - p);
    },
  });
}

function spawnLevelUpVfx(x, z, level, isFirst) {
  const isMajor = level === 2 || level === 6 || level === 11;
  const col = isFirst || isMajor ? 0xfde047 : 0xc084fc;
  const pillarH = isMajor ? 11.5 : 8.0;
  const pillarMat = new THREE.MeshBasicMaterial({
    color: col,
    side: THREE.DoubleSide,
    transparent: true,
    opacity: isMajor ? 0.58 : 0.44,
  });
  const pillar = new THREE.Mesh(
    new THREE.CylinderGeometry(isMajor ? 1.05 : 0.85, isMajor ? 1.55 : 1.2, pillarH, 20, 1, true),
    pillarMat
  );
  pillar.position.set(x, pillarH * 0.5, z);
  scene.add(pillar);
  vfxList.push({
    mesh: pillar,
    age: 0,
    maxAge: isMajor ? 1.25 : 0.95,
    update: (dt, age, p) => {
      pillar.scale.set(1.0 + p * 0.35, 1.0 + p * 0.25, 1.0 + p * 0.35);
      pillarMat.opacity = (isMajor ? 0.58 : 0.44) * (1.0 - p);
    },
  });
  spawnRingVfx(x, z, col, isMajor ? 4.8 : 3.2, isMajor ? 0.95 : 0.65);
  if (isMajor) spawnRingVfx(x, z, 0xfef08a, 3.0, 0.75);
}

const floatTexts = [];
function spawnFloatText(wx, wy, wz, text, color, fontSize = 14, duration = 1.05) {
  const el = document.createElement("div");
  el.className = "float-txt";
  el.textContent = text;
  el.style.color = color;
  el.style.fontSize = `${fontSize}px`;
  document.getElementById("overlay-layer").appendChild(el);
  floatTexts.push({ el, wx, wy, wz, age: 0, maxAge: duration });
}

// Projected Champion Overhead Bars
const ohEls = [0, 1].map(() => {
  const el = document.createElement("div");
  el.className = "overhead-bar";
  el.innerHTML = `
    <div class="oh-meta">
      <span class="oh-name"></span>
      <span class="oh-action"></span>
    </div>
    <div class="oh-hp-box">
      <div class="oh-hp-fill"></div>
      <div class="oh-shield-fill"></div>
      <div class="oh-exec-marker"></div>
      <div class="oh-ticks"></div>
    </div>
    <div class="oh-res-box"><div class="oh-res-fill"></div></div>
    <div class="oh-xp-box"><div class="oh-xp-fill"></div></div>
    <div class="oh-skills"></div>
    <div class="oh-status"></div>
  `;
  document.getElementById("overlay-layer").appendChild(el);
  return el;
});

// Overhead QWER icons: lets viewers see skill usage + cooldowns while watching the champion.
const SKILL_KEYS = ["Q", "W", "E", "R"];
const SKILL_FLASH_SEC = 0.6;
// Derive the full cooldown of each cast from upward jumps in the per-frame cd value
// (robust to resets / reductions such as Garen Q or K'Sante All Out).
// Also collect cast timestamps per side/skill for the "just cast" flash.
const skillCastTimes = [0, 1].map(() => SKILL_KEYS.map(() => []));
const aaEventTimes = [[], []];
const aaResetTimes = [[], []];
{
  const prevCd = [0, 1].map(() => [0, 0, 0, 0]);
  const curMax = [0, 1].map(() => [0, 0, 0, 0]);
  frames.forEach((f) => {
    (f.champs || []).forEach((c, side) => {
      c.cd_max = SKILL_KEYS.map((sk, i) => {
        const cd = c[`${sk.toLowerCase()}_cd`] || 0;
        if (cd > prevCd[side][i] + 0.05) curMax[side][i] = cd;
        if (cd <= 0) curMax[side][i] = 0;
        prevCd[side][i] = cd;
        return curMax[side][i];
      });
      c.aa_max = 1.0 / Math.max(0.5, c.as || 0.65);
    });
    (f.events || []).forEach((ev) => {
      if (ev.side === undefined || ev.side === null) return;
      if (ev.type === "aa") {
        aaEventTimes[ev.side].push(f.t);
      } else if (ev.type === "cast" && ev.skill) {
        const i = SKILL_KEYS.indexOf(String(ev.skill).charAt(0).toUpperCase());
        if (i >= 0) skillCastTimes[ev.side][i].push(f.t);
        if (ev.aa_reset) aaResetTimes[ev.side].push(f.t);
      }
    });
  });
}
function lastTimeAt(arr, t) {
  let lo = 0, hi = arr.length - 1, best = -Infinity;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if (arr[mid] <= t) { best = arr[mid]; lo = mid + 1; } else { hi = mid - 1; }
  }
  return best;
}
function lastCastAt(side, i, t) {
  return lastTimeAt(skillCastTimes[side][i], t);
}
const RUNE_META = {
  conqueror: { name: "Conqueror", img: "https://ddragon.leagueoflegends.com/cdn/img/perk-images/Styles/Precision/Conqueror/Conqueror.png" },
  phase_rush: { name: "Phase Rush", img: "https://ddragon.leagueoflegends.com/cdn/img/perk-images/Styles/Sorcery/PhaseRush/PhaseRush.png" },
  grasp: { name: "Grasp of the Undying", img: "https://ddragon.leagueoflegends.com/cdn/img/perk-images/Styles/Resolve/GraspOfTheUndying/GraspOfTheUndying.png" },
  electrocute: { name: "Electrocute", img: "https://ddragon.leagueoflegends.com/cdn/img/perk-images/Styles/Domination/Electrocute/Electrocute.png" },
  bone_plating: { name: "Bone Plating", img: "https://ddragon.leagueoflegends.com/cdn/img/perk-images/Styles/Resolve/BonePlating/BonePlating.png" },
  second_wind: { name: "Second Wind", img: "https://ddragon.leagueoflegends.com/cdn/img/perk-images/Styles/Resolve/SecondWind/SecondWind.png" },
};
const metaRunes = REPLAY.meta?.runes || [
  { keystone: "phase_rush", secondary: "second_wind", label: "phase_rush + second_wind" },
  { keystone: "conqueror", secondary: "bone_plating", label: "conqueror + bone_plating" },
];

const ohSkillEls = ohEls.map((el, side) => {
  const wrap = el.querySelector(".oh-skills");
  const champKey = frames.length ? frames[0].champs[side].key : "";
  const aaSlotEl = document.createElement("div");
  aaSlotEl.className = "oh-sk oh-aa";
  aaSlotEl.innerHTML = `
    ${AA_SWORD_SVG}
    <div class="oh-sk-sweep"></div>
    <div class="oh-sk-num"></div>
    <div class="oh-sk-key">AA</div>
    <div class="oh-sk-flash"></div>`;
  wrap.appendChild(aaSlotEl);
  const aaSlot = {
    slot: aaSlotEl,
    sweep: aaSlotEl.querySelector(".oh-sk-sweep"),
    num: aaSlotEl.querySelector(".oh-sk-num"),
    flash: aaSlotEl.querySelector(".oh-sk-flash"),
  };
  const slots = SKILL_KEYS.map((sk) => {
    const slot = document.createElement("div");
    slot.className = "oh-sk";
    slot.innerHTML = `
      <img src="${ddSpellImg(champKey, sk)}" alt="${sk}" />
      <div class="oh-sk-sweep"></div>
      <div class="oh-sk-num"></div>
      <div class="oh-sk-key">${sk}</div>
      <div class="oh-sk-flash"></div>`;
    wrap.appendChild(slot);
    return {
      slot,
      sweep: slot.querySelector(".oh-sk-sweep"),
      num: slot.querySelector(".oh-sk-num"),
      flash: slot.querySelector(".oh-sk-flash"),
    };
  });
  const rCfg = metaRunes[side] || {};
  const ksMeta = RUNE_META[rCfg.keystone];
  const secMeta = RUNE_META[rCfg.secondary];
  let ksEl = null, secEl = null;
  if (ksMeta || secMeta) {
    const div = document.createElement("div");
    div.className = "oh-rune-div";
    wrap.appendChild(div);
  }
  const mkRuneSlot = (meta, isSec) => {
    const d = document.createElement("div");
    d.className = isSec ? "oh-rune sec" : "oh-rune";
    d.innerHTML = `<img src="${meta.img}" alt="${meta.name}" /><div class="oh-rune-sweep"></div><div class="oh-rune-num"></div>`;
    wrap.appendChild(d);
    return { el: d, sweep: d.querySelector(".oh-rune-sweep"), num: d.querySelector(".oh-rune-num") };
  };
  if (ksMeta) ksEl = mkRuneSlot(ksMeta, false);
  if (secMeta) secEl = mkRuneSlot(secMeta, true);
  return { aaSlot, slots, ksEl, secEl, rCfg };
});
function computeRuneState(rCfg, rState) {
  const rs = rState || {};
  const ks = rCfg.keystone || "none";
  const sec = rCfg.secondary || "none";
  let ksCls = "", ksFrac = 0, ksTxt = "", ksDim = false;
  if (ks === "conqueror") {
    const st = rs.conq || 0;
    ksDim = st <= 0;
    if (st >= 12) { ksCls = "rune-active"; ksTxt = "12"; }
    else if (st > 0) { ksTxt = String(st); }
  } else if (ks === "grasp") {
    const g = rs.grasp || 0;
    if (g >= 4.0) { ksCls = "rune-grasp"; ksTxt = "RDY"; }
    else if (g > 0) { ksFrac = 1 - g / 4.0; ksTxt = `${Math.floor(g)}`; }
    else { ksDim = true; }
  } else if (ks === "phase_rush") {
    const on = rs.pr_on || 0, cd = rs.pr_cd || 0, hits = rs.pr_hits || 0;
    if (on > 0) { ksCls = "rune-pr"; ksTxt = on.toFixed(1); }
    else if (cd > 0.05) { ksDim = true; ksFrac = Math.min(1, cd / 30); ksTxt = cd < 1 ? cd.toFixed(1) : String(Math.ceil(cd)); }
    else if (hits > 0) { ksTxt = `${hits}/3`; }
  } else if (ks === "electrocute") {
    const cd = rs.elec_cd || 0, hits = rs.elec_hits || 0;
    if (cd > 0.05) { ksDim = true; ksFrac = Math.min(1, cd / 20); ksTxt = cd < 1 ? cd.toFixed(1) : String(Math.ceil(cd)); }
    else if (hits > 0) { ksTxt = `${hits}/3`; }
  }
  let secCls = "", secFrac = 0, secTxt = "", secDim = false;
  if (sec === "bone_plating") {
    const on = rs.bp_on || 0, cd = rs.bp_cd || 0;
    if (on > 0) { secCls = "rune-bp"; secTxt = "ON"; }
    else if (cd > 0.05) { secDim = true; secFrac = Math.min(1, cd / 55); secTxt = String(Math.ceil(cd)); }
  } else if (sec === "second_wind") {
    const sw = rs.sw || 0;
    if (sw > 0) { secCls = "rune-grasp"; secTxt = String(Math.ceil(sw)); }
    else { secDim = true; }
  }
  return { ksCls, ksFrac, ksTxt, ksDim, secCls, secFrac, secTxt, secDim };
}
function updateOverheadSkills(side, c0, c1, alpha, tNow) {
  const pack = ohSkillEls[side];
  if (pack.aaSlot) {
    const aaA = c0.aa_cd || 0;
    const aaB = c1.aa_cd || 0;
    const aaCd = aaB <= aaA ? lerp(aaA, aaB, alpha) : aaA;
    const aaMax = c0.aa_max || (1.0 / Math.max(0.5, c0.as || 0.65));
    const onAaCd = aaCd > 0.05;
    const aaSince = tNow - lastTimeAt(aaEventTimes[side], tNow + 1e-6);
    const rstSince = tNow - lastTimeAt(aaResetTimes[side], tNow + 1e-6);
    const aaFl = aaSince >= 0 && aaSince < 0.42 ? 1 - aaSince / 0.42 : 0;
    const rstFl = rstSince >= 0 && rstSince < 0.55 ? 1 - rstSince / 0.55 : 0;
    const fl = Math.max(aaFl, rstFl);
    pack.aaSlot.slot.classList.toggle("on-cd", onAaCd);
    pack.aaSlot.slot.classList.toggle("aa-firing", aaFl > 0.15);
    const frac = onAaCd && aaMax > 0 ? Math.min(1, aaCd / aaMax) : 0;
    pack.aaSlot.sweep.style.setProperty("--cdp", `${(frac * 360).toFixed(1)}deg`);
    pack.aaSlot.num.textContent = onAaCd ? aaCd.toFixed(1) : "";
    pack.aaSlot.flash.style.opacity = fl.toFixed(2);
    pack.aaSlot.slot.style.transform = fl > 0 ? `scale(${(1 + 0.24 * fl).toFixed(3)})` : "";
  }
  pack.slots.forEach((s, i) => {
    const key = SKILL_KEYS[i].toLowerCase();
    const cdA = c0[`${key}_cd`] || 0;
    const cdB = c1[`${key}_cd`] || 0;
    // Interpolate only while counting down; a jump up means a new cast happens at the next frame.
    const cd = cdB <= cdA ? lerp(cdA, cdB, alpha) : cdA;
    const maxCd = (c0.cd_max && c0.cd_max[i]) || cd;
    const rank = c0.ranks ? c0.ranks[i] : 1;
    const onCd = cd > 0.05;
    s.slot.classList.toggle("locked", rank <= 0);
    s.slot.classList.toggle("on-cd", rank > 0 && onCd);
    s.slot.classList.toggle("silenced", rank > 0 && (c0.silence || 0) > 0);
    const frac = onCd && maxCd > 0 ? Math.min(1, cd / maxCd) : 0;
    s.sweep.style.setProperty("--cdp", `${(frac * 360).toFixed(1)}deg`);
    s.num.textContent = onCd ? (cd < 1 ? cd.toFixed(1) : String(Math.ceil(cd))) : "";
    const since = tNow - lastCastAt(side, i, tNow + 1e-6);
    const fl = since >= 0 && since < SKILL_FLASH_SEC ? 1 - since / SKILL_FLASH_SEC : 0;
    s.flash.style.opacity = fl.toFixed(2);
    s.slot.style.transform = fl > 0 ? `scale(${(1 + 0.25 * fl).toFixed(3)})` : "";
  });
  const rst = computeRuneState(pack.rCfg, c0.rune);
  if (pack.ksEl) {
    pack.ksEl.el.className = `oh-rune${rst.ksDim ? " dim" : ""}${rst.ksCls ? " " + rst.ksCls : ""}`;
    pack.ksEl.sweep.style.setProperty("--rcp", `${(rst.ksFrac * 360).toFixed(1)}deg`);
    pack.ksEl.num.textContent = rst.ksTxt;
  }
  if (pack.secEl) {
    pack.secEl.el.className = `oh-rune sec${rst.secDim ? " dim" : ""}${rst.secCls ? " " + rst.secCls : ""}`;
    pack.secEl.sweep.style.setProperty("--rcp", `${(rst.secFrac * 360).toFixed(1)}deg`);
    pack.secEl.num.textContent = rst.secTxt;
  }
}

// Minimap Renderer (Summoner's Rift Top-Left + River View)
const mmCanvas = document.getElementById("minimapCanvas");
const mmCtx = mmCanvas.getContext("2d");
const worldToMM = (wx, wz) => [
  ((wx / WORLD_SPAN) + 0.5) * mmCanvas.width,
  ((wz / WORLD_SPAN) + 0.5) * mmCanvas.height,
];
const laneToMM = (pos, lat = 0.0) => {
  const w = laneToWorld(pos, lat);
  return worldToMM(w.x, w.z);
};
function drawMinimap(f) {
  const W = mmCanvas.width, H = mmCanvas.height;
  mmCtx.fillStyle = "#0a151d";
  mmCtx.fillRect(0, 0, W, H);

  // River diagonal
  mmCtx.strokeStyle = "#165c7a";
  mmCtx.lineWidth = 10;
  mmCtx.lineCap = "round";
  mmCtx.beginPath();
  const [r0x, r0y] = worldToMM(rivStartX, rivStartZ);
  const [r1x, r1y] = worldToMM(rivEndX, rivEndZ);
  mmCtx.moveTo(r0x, r0y);
  mmCtx.lineTo(r1x, r1y);
  mmCtx.stroke();

  // Mid & Bot subtle reference lines so Top Lane L-shape pops as Summoner's Rift
  mmCtx.strokeStyle = "rgba(71, 85, 105, 0.35)";
  mmCtx.lineWidth = 4;
  mmCtx.beginPath();
  mmCtx.moveTo(12, H - 12); mmCtx.lineTo(W - 12, 12);
  mmCtx.moveTo(12, H - 12); mmCtx.lineTo(W - 12, H - 12); mmCtx.lineTo(W - 12, 12);
  mmCtx.stroke();

  // L-shaped Top Lane path
  mmCtx.strokeStyle = "#3c493e";
  mmCtx.lineWidth = 11;
  mmCtx.lineJoin = "round";
  mmCtx.beginPath();
  for (let i = 0; i <= 40; i++) {
    const [mx, my] = laneToMM(i / 40, 0);
    if (i === 0) mmCtx.moveTo(mx, my);
    else mmCtx.lineTo(mx, my);
  }
  mmCtx.stroke();

  // 3 Top bushes on minimap
  mmCtx.fillStyle = "#22c55e";
  BUSH_DEFS.forEach(([p0, p1]) => {
    const [bx, by] = laneToMM((p0 + p1) * 0.5, -0.8);
    mmCtx.fillRect(bx - 2.5, by - 2.5, 5, 5);
  });

  // Turrets
  (f.turrets || []).forEach((t) => {
    const [tx, ty] = laneToMM(t.pos, t.lat || 0);
    mmCtx.fillStyle = t.hp > 0 ? (t.side === 0 ? "#60a5fa" : "#f87171") : "#475569";
    mmCtx.fillRect(tx - 3.5, ty - 3.5, 7, 7);
  });

  // Minions
  (f.minions || []).forEach((m) => {
    const [mx, my] = laneToMM(m.pos, m.lat || 0);
    mmCtx.fillStyle = m.side === 0 ? "#93c5fd" : "#fca5a5";
    mmCtx.beginPath();
    mmCtx.arc(mx, my, m.kind === "cannon" ? 2.2 : 1.4, 0, Math.PI * 2);
    mmCtx.fill();
  });

  // Champions
  (f.champs || []).forEach((c, sIdx) => {
    if (c.dead) return;
    const [cx, cy] = laneToMM(c.pos, c.lat || 0);
    mmCtx.fillStyle = sIdx === 0 ? "#2563eb" : "#dc2626";
    mmCtx.beginPath();
    mmCtx.arc(cx, cy, 4.8, 0, Math.PI * 2);
    mmCtx.fill();
    mmCtx.strokeStyle = "#f8fafc";
    mmCtx.lineWidth = 1.4;
    mmCtx.stroke();
  });
}

// Click minimap to jump camera to clicked spot
mmCanvas.onclick = (e) => {
  const rect = mmCanvas.getBoundingClientRect();
  const nx = (e.clientX - rect.left) / rect.width;
  const ny = (e.clientY - rect.top) / rect.height;
  const wx = (nx - 0.5) * WORLD_SPAN;
  const wz = (ny - 0.5) * WORLD_SPAN;
  camMode = "manual";
  document.querySelectorAll(".cam-btn").forEach((b) => b.classList.remove("active"));
  const delta = new THREE.Vector3(wx - controls.target.x, 0, wz - controls.target.z);
  controls.target.set(wx, 0.5, wz);
  camera.position.add(delta);
};

// Key Events & Seek Markers
const seek = document.getElementById("seek");
seek.max = Math.max(0, frames.length - 1);
const markersEl = document.getElementById("markers");
const evListEl = document.getElementById("events-list");
let evCount = 0;

frames.forEach((f, idx) => {
  (f.events || []).forEach((ev) => {
    const isKeyLv = ev.type === "level_up" && (ev.level === 2 || ev.level === 3 || ev.level === 6 || ev.level === 11);
    const isKey =
      ev.type === "kill" ||
      ev.type === "plate" ||
      ev.type === "recall_done" ||
      ev.type === "bush_aggro_drop" ||
      isKeyLv ||
      (ev.type === "cast" && ev.skill === "R");
    if (!isKey) return;
    evCount += 1;

    const pct = frames.length > 1 ? (idx / (frames.length - 1)) * 100 : 0;
    if (ev.type !== "cast") {
      const dot = document.createElement("div");
      dot.className = "marker";
      dot.style.left = pct + "%";
      dot.style.background =
        ev.type === "kill" ? (ev.side === 0 ? "#3b82f6" : "#ef4444")
        : ev.type === "plate" ? "#f59e0b"
        : ev.type === "level_up" ? ((ev.level === 2 || ev.level === 6) && ev.first ? "#fde047" : "#c084fc")
        : ev.type === "bush_aggro_drop" ? "#22c55e"
        : "#10b981";
      dot.title = ev.type === "level_up"
        ? `${fmtTime(f.t)} ${ev.side === 0 ? metaBlue : metaRed} Lv${ev.level}${ev.first ? " 先行" : ""}`
        : `${fmtTime(f.t)} ${ev.type}`;
      dot.onclick = () => { frameFloat = idx; seek.value = idx; lastAppliedEventFrame = -1; };
      markersEl.appendChild(dot);
    }

    const row = document.createElement("div");
    row.className = "ev-row";
    let desc = ev.type;
    let col = "#e2e8f0";
    if (ev.type === "kill") {
      const who = ev.side === 0 ? metaBlue : metaRed;
      desc = `${who} SOLO KILL`;
      col = ev.side === 0 ? "#60a5fa" : "#f87171";
    } else if (ev.type === "plate") {
      const who = ev.side === 0 ? metaBlue : metaRed;
      desc = `${who} +${ev.plates} Plate (+${125 * ev.plates}g)`;
      col = "#fbbf24";
    } else if (ev.type === "recall_done") {
      const who = ev.side === 0 ? metaBlue : metaRed;
      const bought = (ev.items || []).map((id) => itemNames[String(id)] || id).join(", ");
      desc = `${who} Shop: ${bought || "Heal"}`;
      col = "#34d399";
    } else if (ev.type === "bush_aggro_drop") {
      const who = ev.side === 0 ? metaBlue : metaRed;
      desc = `${who} Bush Aggro Drop`;
      col = "#4ade80";
    } else if (ev.type === "level_up") {
      const who = ev.side === 0 ? metaBlue : metaRed;
      const rTag = ev.level === 6 ? " (R解禁)" : "";
      desc = `${who} Lv${ev.level}${ev.first ? " 先行!" : ""}${rTag}`;
      col = ev.first ? "#fde047" : "#d8b4fe";
    } else if (ev.type === "cast") {
      const who = ev.side === 0 ? metaBlue : metaRed;
      desc = `${who} Cast R`;
      col = "#c084fc";
    }
    row.innerHTML = `<span class="ev-time">${fmtTime(f.t)}</span><span style="color:${col};font-weight:600">${desc}</span>`;
    row.onclick = () => { frameFloat = idx; seek.value = idx; lastAppliedEventFrame = -1; };
    evListEl.appendChild(row);
  });
});
document.getElementById("ev-count").textContent = String(evCount);

function updateChampHud(domId, c, opp, actionIdx, isBlue) {
  const el = document.getElementById(domId);
  const side = isBlue ? 0 : 1;
  const rCfg = metaRunes[side] || {};
  const rst = computeRuneState(rCfg, c.rune);
  const xpInfo = getXpInfo(c);
  const nearLvl = !xpInfo.maxLvl && xpInfo.rem <= 60;
  const lvlLead = opp && c.lvl > opp.lvl;
  const hpPct = Math.max(0, Math.min(100, (c.hp / Math.max(1, c.max_hp)) * 100));
  const actName = c.dead ? `RESPAWN ${Math.ceil(c.respawn)}s` : (actionNames[actionIdx] || "IDLE");
  const hpColor = isBlue ? "#2563eb" : "#dc2626";
  const aaCd = c.aa_cd || 0;
  const aaSlotHtml = `
    <div class="skill-slot aa-slot${aaCd > 0.05 ? " on-cd" : ""}" title="${c.key} AA (AS ${(c.as || 0.65).toFixed(2)}/s • CD ${aaCd > 0.05 ? aaCd.toFixed(2) + "s" : "READY"})">
      ${AA_SWORD_SVG}
      ${aaCd > 0.05 ? `<div class="cd-mask">${aaCd.toFixed(1)}</div>` : ""}
      <div class="key-tag">AA</div>
    </div>`;
  const skillsHtml = aaSlotHtml + ["Q", "W", "E", "R"].map((sk) => {
    const cd = c[`${sk.toLowerCase()}_cd`] || 0;
    return `
      <div class="skill-slot" title="${c.key} ${sk}">
        <img src="${ddSpellImg(c.key, sk)}" alt="${sk}" />
        ${cd > 0.1 ? `<div class="cd-mask">${Math.ceil(cd)}</div>` : ""}
        <div class="key-tag">${sk}</div>
      </div>`;
  }).join("");
  const ksMeta = RUNE_META[rCfg.keystone];
  const secMeta = RUNE_META[rCfg.secondary];
  const runeTip = rCfg.label || `${rCfg.keystone || ""} + ${rCfg.secondary || ""}`;
  const runesHtml = `
    <div class="hud-runes" title="${runeTip}">
      ${ksMeta ? `<div class="hud-rune-slot${rst.ksCls === "rune-active" ? " active" : (rst.ksCls === "rune-grasp" ? " grasp-rdy" : "")}"><img src="${ksMeta.img}" alt="${ksMeta.name}" /><div class="rune-badge">${rst.ksTxt}</div></div>` : ""}
      ${secMeta ? `<div class="hud-rune-slot sec${rst.secCls ? " grasp-rdy" : ""}"><img src="${secMeta.img}" alt="${secMeta.name}" /><div class="rune-badge">${rst.secTxt}</div></div>` : ""}
    </div>`;
  const itemsHtml = (c.items || []).slice(0, 6).map((id) => {
    const nm = itemNames[String(id)] || id;
    return `<div class="item-slot" title="${nm}"><img src="${ddItemImg(id)}" alt="${nm}" /></div>`;
  }).join("");
  const xpLabel = xpInfo.maxLvl
    ? `XP MAX (Lv${c.lvl})`
    : `XP ${xpInfo.cur}/${xpInfo.need} (Lv${c.lvl + 1}まで ${xpInfo.rem})`;

  el.innerHTML = `
    <div class="portrait-wrap" title="Click to inspect ${c.key}">
      <img src="${ddChampImg(c.key)}" alt="${c.key}" />
      <div class="lvl-badge${lvlLead ? " lvl-lead" : ""}">${c.lvl}</div>
    </div>
    <div class="hud-center">
      <div class="hud-top-row">
        <span>${c.key} <span style="color:#94a3b8;font-weight:500;">(${c.kills}/${c.deaths} • ${c.cs} CS • ${c.gold}g)</span></span>
        <span class="action-pill">${actName}</span>
      </div>
      <div class="hp-track">
        <div class="hp-fill" style="width:${hpPct}%;background:${hpColor};"></div>
        <div class="hp-text">${Math.round(c.hp)} / ${Math.round(c.max_hp)}${c.shield > 1 ? ` (+${Math.round(c.shield)})` : ""}</div>
      </div>
      <div class="xp-track${nearLvl ? " near-lvl" : ""}">
        <div class="xp-fill" style="width:${xpInfo.pct.toFixed(1)}%;"></div>
        <div class="xp-text">${xpLabel}</div>
      </div>
      <div class="skill-item-row">
        <div class="skills">${skillsHtml}</div>
        ${runesHtml}
        <div class="items-row">${itemsHtml}</div>
      </div>
    </div>
  `;
}

// LoL-style Left-Click Target Inspect Panel
let selectedTarget = null; // null | { kind: "champ", side } | { kind: "minion", uid } | { kind: "turret", side }
const targetPanelEl = document.getElementById("target-panel");
targetPanelEl.onclick = (e) => {
  if (e.target.closest("#tp-close")) {
    selectedTarget = null;
    targetPanelEl.style.display = "none";
  }
};
document.getElementById("hud-blue").onclick = (e) => {
  if (e.target.closest(".portrait-wrap")) { selectedTarget = { kind: "champ", side: 0 }; lastUiIdx = -1; }
};
document.getElementById("hud-red").onclick = (e) => {
  if (e.target.closest(".portrait-wrap")) { selectedTarget = { kind: "champ", side: 1 }; lastUiIdx = -1; }
};
document.querySelector(".sb-blue").onclick = () => { selectedTarget = { kind: "champ", side: 0 }; lastUiIdx = -1; };
document.querySelector(".sb-red").onclick = () => { selectedTarget = { kind: "champ", side: 1 }; lastUiIdx = -1; };

function updateTargetPanel(f) {
  if (!selectedTarget || !f) {
    targetPanelEl.style.display = "none";
    return;
  }
  if (selectedTarget.kind === "champ") {
    const side = selectedTarget.side;
    const c = f.champs[side];
    if (!c) { targetPanelEl.style.display = "none"; return; }
    const hpPct = Math.max(0, Math.min(100, (c.hp / Math.max(1, c.max_hp)) * 100));
    const resPct = c.max_res > 0 ? Math.max(0, Math.min(100, (c.res / c.max_res) * 100)) : 100;
    const hpCol = side === 0 ? "#2563eb" : "#dc2626";
    const resCol = c.max_res > 0 ? "#eab308" : "#38bdf8";
    const rCfg = metaRunes[side] || {};
    const rs = c.rune || {};
    const aggroN = (f.minions || []).filter((m) => m.aggro && m.side !== side).length;
    const spellTxt = c.spell === "ignite"
      ? `Ignite ${c.ig_cd > 0.1 ? Math.ceil(c.ig_cd) + "s" : "RDY"}`
      : `TP ${c.tp_cd > 0.1 ? Math.ceil(c.tp_cd) + "s" : "RDY"}`;
    const xpInfo = getXpInfo(c);
    const aaCd = c.aa_cd || 0;
    const xpTxt = xpInfo.maxLvl
      ? `XP MAX (${xpInfo.xp})`
      : `XP ${xpInfo.cur}/${xpInfo.need} (Lv${c.lvl + 1}まで ${xpInfo.rem})`;
    const tags = [];
    tags.push(aaCd > 0.05 ? `AA CD ${aaCd.toFixed(2)}s` : "AA READY");
    if (c.dead) tags.push(`DEAD (${Math.ceil(c.respawn)}s)`);
    if (aggroN > 0) tags.push(`MINION AGGRO ×${aggroN}`);
    if (rCfg.keystone === "conqueror" && (rs.conq || 0) > 0) tags.push(`Conq ${rs.conq}/12`);
    if (rCfg.keystone === "grasp") tags.push(`Grasp +${Math.round(rs.grasp_hp || 0)} HP`);
    if ((rs.pr_on || 0) > 0) tags.push(`Phase Rush ${rs.pr_on.toFixed(1)}s`);
    if ((rs.bp_on || 0) > 0) tags.push(`Bone Plating ON`);
    if ((rs.sw || 0) > 0) tags.push(`Second Wind ${rs.sw.toFixed(0)}s`);
    if ((c.silence || 0) > 0) tags.push("SILENCED");
    if ((c.blind || 0) > 0) tags.push(`BLINDED ${c.blind.toFixed(1)}s`);
    if ((c.poison || 0) > 0) tags.push(`POISON ${c.poison.toFixed(1)}s`);
    if ((c.ap || 0) > 0) tags.push(`AP ${Math.round(c.ap)}`);
    if (c.in_bush) tags.push("IN BUSH");
    const itemsHtml = (c.items || []).slice(0, 6).map((id) => {
      const nm = itemNames[String(id)] || id;
      return `<div class="item-slot" style="width:20px;height:20px;" title="${nm}"><img src="${ddItemImg(id)}" alt="${nm}" /></div>`;
    }).join("");
    targetPanelEl.innerHTML = `
      <div class="tp-head">
        <div class="tp-ava" style="border-color:${side === 0 ? "#60a5fa" : "#f87171"}">
          <img src="${ddChampImg(c.key)}" alt="${c.key}" />
          <div class="tp-lvl">${c.lvl}</div>
        </div>
        <div class="tp-title">
          <div class="tp-name">${c.key} <span style="color:#94a3b8;font-weight:600;font-size:10px;">(${side === 0 ? "Blue" : "Red"})</span></div>
          <div class="tp-sub">${c.kills}/${c.deaths} • ${c.cs} CS • ${c.gold}g (${c.cur_gold ?? 0}g)</div>
        </div>
        <button class="tp-close" id="tp-close" title="Close (Esc)">×</button>
      </div>
      <div class="tp-bars">
        <div class="tp-hp-bg"><div class="tp-hp-fill" style="width:${hpPct}%;background:${hpCol}"></div><div class="tp-hp-txt">${Math.round(c.hp)} / ${Math.round(c.max_hp)}${c.shield > 1 ? ` (+${Math.round(c.shield)})` : ""}</div></div>
        <div class="tp-res-bg"><div class="tp-res-fill" style="width:${resPct}%;background:${resCol}"></div></div>
        <div class="tp-xp-bg"><div class="tp-xp-fill" style="width:${xpInfo.pct.toFixed(1)}%"></div><div class="tp-xp-txt">${xpTxt}</div></div>
      </div>
      <div class="tp-stats">
        <div><span class="tp-stat-k">AD</span><span class="tp-stat-v">${c.ad !== undefined ? Math.round(c.ad) : "-"}</span></div>
        <div><span class="tp-stat-k">AR</span><span class="tp-stat-v">${c.ar !== undefined ? Math.round(c.ar) : "-"}</span></div>
        <div><span class="tp-stat-k">MR</span><span class="tp-stat-v">${c.mr !== undefined ? Math.round(c.mr) : "-"}</span></div>
        <div><span class="tp-stat-k">AS</span><span class="tp-stat-v">${c.as !== undefined ? c.as.toFixed(2) : "-"}</span></div>
        <div><span class="tp-stat-k">AH</span><span class="tp-stat-v">${c.ah !== undefined ? c.ah : "-"}</span></div>
        <div><span class="tp-stat-k">MS</span><span class="tp-stat-v">${c.ms !== undefined ? c.ms : "-"}</span></div>
      </div>
      <div class="tp-row">
        <span style="font-size:10px;color:#cbd5e1;font-weight:700;">${rCfg.label || rCfg.keystone || "Runes"}</span>
        <span class="tp-tag">${spellTxt}</span>
      </div>
      ${itemsHtml ? `<div class="items-row" style="margin-top:4px;">${itemsHtml}</div>` : ""}
      ${tags.length ? `<div class="tp-tags">${tags.map((t) => `<span class="tp-tag">${t}</span>`).join("")}</div>` : ""}
    `;
    targetPanelEl.style.display = "block";
  } else if (selectedTarget.kind === "minion") {
    const m = (f.minions || []).find((x) => x.uid === selectedTarget.uid);
    if (!m) {
      selectedTarget = null;
      targetPanelEl.style.display = "none";
      return;
    }
    const hpPct = Math.max(0, Math.min(100, (m.hp / Math.max(1, m.max_hp)) * 100));
    const kindLbl = m.kind === "cannon" ? "Cannon Minion" : (m.kind === "caster" ? "Caster Minion" : "Melee Minion");
    targetPanelEl.innerHTML = `
      <div class="tp-head">
        <div class="tp-ava" style="border-color:${m.side === 0 ? "#60a5fa" : "#f87171"}">${m.kind[0].toUpperCase()}</div>
        <div class="tp-title">
          <div class="tp-name">${kindLbl} #${m.uid}</div>
          <div class="tp-sub">${m.side === 0 ? "Blue Wave" : "Red Wave"}</div>
        </div>
        <button class="tp-close" id="tp-close" title="Close (Esc)">×</button>
      </div>
      <div class="tp-bars">
        <div class="tp-hp-bg"><div class="tp-hp-fill" style="width:${hpPct}%;background:${m.side === 0 ? "#2563eb" : "#dc2626"}"></div><div class="tp-hp-txt">${Math.round(m.hp)} / ${Math.round(m.max_hp)}</div></div>
      </div>
      <div class="tp-stats">
        <div><span class="tp-stat-k">AD</span><span class="tp-stat-v">${m.ad !== undefined ? Math.round(m.ad) : "-"}</span></div>
        <div><span class="tp-stat-k">TGT</span><span class="tp-stat-v">${m.aggro ? "CHAMP" : (m.atk === "t" ? "TURRET" : "MINION")}</span></div>
        <div><span class="tp-stat-k">AGGRO</span><span class="tp-stat-v">${m.aggro ? `${(m.aggro_t || 0).toFixed(1)}s` : "-"}</span></div>
      </div>
    `;
    targetPanelEl.style.display = "block";
  } else if (selectedTarget.kind === "turret") {
    const t = f.turrets && f.turrets[selectedTarget.side];
    if (!t) { targetPanelEl.style.display = "none"; return; }
    const hpPct = Math.max(0, Math.min(100, (t.hp / Math.max(1, t.max_hp)) * 100));
    targetPanelEl.innerHTML = `
      <div class="tp-head">
        <div class="tp-ava" style="border-color:${t.side === 0 ? "#60a5fa" : "#f87171"}">T1</div>
        <div class="tp-title">
          <div class="tp-name">${t.side === 0 ? "Blue" : "Red"} Outer Turret</div>
          <div class="tp-sub">Plates Remaining: ${t.plates} / 5</div>
        </div>
        <button class="tp-close" id="tp-close" title="Close (Esc)">×</button>
      </div>
      <div class="tp-bars">
        <div class="tp-hp-bg"><div class="tp-hp-fill" style="width:${hpPct}%;background:${t.side === 0 ? "#2563eb" : "#dc2626"}"></div><div class="tp-hp-txt">${Math.round(t.hp)} / ${Math.round(t.max_hp)}</div></div>
      </div>
      <div class="tp-stats">
        <div><span class="tp-stat-k">AD</span><span class="tp-stat-v">${t.ad || 162}</span></div>
        <div><span class="tp-stat-k">HEAT</span><span class="tp-stat-v">${t.heat || 0}</span></div>
        <div><span class="tp-stat-k">PLATES</span><span class="tp-stat-v">${t.plates}</span></div>
      </div>
    `;
    targetPanelEl.style.display = "block";
  }
}

let ptrDownPos = null;
renderer.domElement.addEventListener("pointerdown", (e) => {
  if (e.button === 0) ptrDownPos = { x: e.clientX, y: e.clientY };
});
renderer.domElement.addEventListener("pointerup", (e) => {
  if (e.button !== 0 || !ptrDownPos) return;
  const dist = Math.hypot(e.clientX - ptrDownPos.x, e.clientY - ptrDownPos.y);
  ptrDownPos = null;
  if (dist >= 6 || !frames.length) return;
  const idx = Math.max(0, Math.min(frames.length - 1, Math.floor(frameFloat)));
  const f = frames[idx];
  if (!f) return;

  let best = null, bestDist = Infinity;
  [0, 1].forEach((side) => {
    const c = f.champs[side];
    if (!c || c.dead) return;
    const scr = projectToScreen(champObjs[side].worldX, 1.1, champObjs[side].worldZ);
    if (!scr.visible) return;
    const d = Math.hypot(e.clientX - scr.x, e.clientY - scr.y);
    if (d <= 36 && d < bestDist) { bestDist = d; best = { kind: "champ", side }; }
  });
  if (!best) {
    bestDist = Infinity;
    (f.turrets || []).forEach((t, side) => {
      if (!t || t.hp <= 0) return;
      const wp = laneToWorld(t.pos, t.lat || 0);
      const scr = projectToScreen(wp.x, 2.1, wp.z);
      if (!scr.visible) return;
      const d = Math.hypot(e.clientX - scr.x, e.clientY - scr.y);
      if (d <= 36 && d < bestDist) { bestDist = d; best = { kind: "turret", side }; }
    });
  }
  if (!best) {
    bestDist = Infinity;
    (f.minions || []).forEach((m) => {
      const obj = minionPool.get(m.uid);
      if (!obj) return;
      const scr = projectToScreen(obj.x, 0.5, obj.z);
      if (!scr.visible) return;
      const d = Math.hypot(e.clientX - scr.x, e.clientY - scr.y);
      if (d <= 22 && d < bestDist) { bestDist = d; best = { kind: "minion", uid: m.uid }; }
    });
  }
  selectedTarget = best;
  updateTargetPanel(f);
});

let frameFloat = 0;
let playing = true;
let speed = 2;
let camMode = "auto";
let lastAppliedEventFrame = -1;
let lastTs = performance.now();

document.querySelectorAll(".cam-btn").forEach((btn) => {
  btn.onclick = () => {
    camMode = btn.dataset.cam;
    document.querySelectorAll(".cam-btn").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
  };
});
document.getElementById("btn-play").onclick = () => {
  if (frameFloat >= frames.length - 1) frameFloat = 0;
  playing = !playing;
  document.getElementById("btn-play").textContent = playing ? "Pause" : "Play";
};
document.getElementById("btn-prev").onclick = () => {
  playing = false;
  frameFloat = Math.max(0, Math.floor(frameFloat) - Math.max(1, Math.round(framesPerSec)));
  seek.value = frameFloat;
  lastAppliedEventFrame = Math.floor(frameFloat);
  document.getElementById("btn-play").textContent = "Play";
};
document.getElementById("btn-next").onclick = () => {
  playing = false;
  frameFloat = Math.min(frames.length - 1, Math.floor(frameFloat) + Math.max(1, Math.round(framesPerSec)));
  seek.value = frameFloat;
  lastAppliedEventFrame = Math.floor(frameFloat);
  document.getElementById("btn-play").textContent = "Play";
};
seek.oninput = () => {
  frameFloat = Number(seek.value);
  lastAppliedEventFrame = Math.floor(frameFloat);
};
document.querySelectorAll(".speed-btn").forEach((btn) => {
  btn.onclick = () => {
    speed = Number(btn.dataset.speed);
    document.querySelectorAll(".speed-btn").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
  };
});
window.addEventListener("keydown", (e) => {
  if (e.code === "Space") { e.preventDefault(); document.getElementById("btn-play").click(); }
  else if (e.code === "Escape" && selectedTarget) { selectedTarget = null; targetPanelEl.style.display = "none"; }
});
window.addEventListener("resize", () => {
  camera.aspect = window.innerWidth / window.innerHeight;
  camera.updateProjectionMatrix();
  renderer.setSize(window.innerWidth, window.innerHeight);
});

function triggerFrameEvents(fIdx) {
  const f = frames[fIdx];
  if (!f || !f.events) return;
  for (const ev of f.events) {
    const ch = ev.side !== undefined && ev.side !== null ? champObjs[ev.side] : null;
    const pPos = ev.pos !== undefined ? ev.pos : 0.5;
    const pLat = ev.lat !== undefined ? ev.lat : 0.0;
    const wp = laneToWorld(pPos, pLat);
    if (ev.type === "cast") {
      if (ch) { ch.skillTimer = 0.45; ch.lastSkill = ev.skill; }
      const tw = ev.tx !== undefined ? laneToWorld(ev.tx, ev.tlat || 0.0) : wp;
      const wDir = localFacingToWorldDir(pPos, ev.facing !== undefined ? ev.facing : (ev.side === 0 ? 0 : Math.PI));
      const wYaw = worldDirToYaw(wDir);
      const castChamp = f.champs && ev.side !== undefined && f.champs[ev.side] ? f.champs[ev.side].key : "";
      if (ev.skill === "Q" || ev.skill === "Q1") {
        if (castChamp === "Teemo") {
          spawnAaDartVfx(wp.x, wp.z, tw.x, tw.z, 0xc084fc, 0.24, 0.28);
          spawnRingVfx(tw.x, tw.z, 0xa855f7, 2.2, 0.45);
        } else {
          spawnArcSlashVfx(wp.x, wp.z, wYaw, ev.side === 0 ? 0xfacc15 : 0xef4444, 5.8);
        }
      } else if (ev.skill === "Q2" || ev.skill === "Q3") {
        spawnQ2SlamVfx(wp.x, wp.z, wDir);
      } else if (ev.skill === "W") {
        spawnRingVfx(wp.x, wp.z, castChamp === "Teemo" ? 0x84cc16 : (ev.side === 0 ? 0xfbbf24 : 0xdc2626), 2.8, 0.55);
      } else if (ev.skill === "E") {
        spawnRingVfx(wp.x, wp.z, ev.side === 0 ? 0xfde047 : 0xf87171, 5.2, 0.55);
      } else if (ev.skill === "R") {
        if (ev.side === 0 && metaBlue === "Garen") {
          spawnDemacianJusticeSword(tw.x, tw.z);
        } else if (castChamp === "Teemo") {
          spawnAaDartVfx(wp.x, wp.z, tw.x, tw.z, 0xa855f7, 0.28, 0.32);
          spawnRingVfx(tw.x, tw.z, 0x84cc16, 2.4, 0.5);
        } else {
          spawnDashAfterimage(wp.x, wp.z, tw.x, tw.z, 0xdc2626);
          spawnRingVfx(tw.x, tw.z, 0xef4444, 5.2, 0.7);
        }
      }
      if (ev.missed) {
        spawnFloatText(tw.x, 3.5, tw.z, "MISS (BLIND)", "#c084fc", 12, 0.95);
      }
      if (ev.aa_reset) {
        spawnFloatText(wp.x, 3.6, wp.z, "AA RESET!", "#38bdf8", 11, 0.95);
      }
    } else if (ev.type === "aa") {
      const tw = ev.tx !== undefined ? laneToWorld(ev.tx, ev.tlat || 0.0) : null;
      const tgtKind = ev.target || "champ";
      let aaYaw = ch ? ch.worldYaw : (ev.side === 0 ? 0 : Math.PI);
      if (tw && Math.hypot(tw.x - wp.x, tw.z - wp.z) > 1e-4) {
        aaYaw = Math.atan2(-(tw.z - wp.z), tw.x - wp.x);
      }
      if (ch) {
        ch.aaDuration = 0.42;
        ch.aaTimer = 0.42;
        ch.aaYaw = aaYaw;
        ch.aaHand = 1 - (ch.aaHand || 0);
        ch.aaEmpowered = Boolean(ev.empowered);
        ch.aaTargetKind = tgtKind;
      }
      const txW = tw ? tw.x : wp.x + Math.cos(aaYaw) * 2.1;
      const tzW = tw ? tw.z : wp.z - Math.sin(aaYaw) * 2.1;
      if (ev.ranged) {
        const dartCol = ev.empowered ? 0x84cc16 : (ev.side === 0 ? 0x93c5fd : 0xfca5a5);
        spawnAaDartVfx(wp.x, wp.z, txW, tzW, dartCol, tgtKind === "champ" ? 0.19 : 0.14, 0.22);
      } else {
        spawnAaSlashVfx(wp.x, wp.z, txW, tzW, ev.side, tgtKind, Boolean(ev.empowered));
      }
      if (ev.missed) {
        spawnFloatText(txW, 3.2, tzW, "MISS (BLIND)", "#c084fc", 11, 0.85);
      } else if (ev.empowered && tw && !ev.ranged) {
        spawnRingVfx(tw.x, tw.z, 0xf97316, 2.0, 0.38);
      }
    } else if (ev.type === "trap_detonate") {
      spawnRingVfx(wp.x, wp.z, 0xa855f7, 4.2, 0.85);
      spawnRingVfx(wp.x, wp.z, 0x84cc16, 2.8, 0.65);
      spawnFloatText(wp.x, 3.4, wp.z, ev.hit_champ ? "SHROOM POISON!" : "SHROOM!", "#a3e635", 13, 1.2);
    } else if (ev.type === "level_up") {
      const lv = ev.level || 2;
      const isFirst = Boolean(ev.first);
      spawnLevelUpVfx(wp.x, wp.z, lv, isFirst);
      let lvTxt = `LEVEL UP! Lv${lv}`;
      let lvCol = "#e9d5ff";
      let lvSize = 13;
      let lvDur = 1.25;
      if (lv === 2 && isFirst) {
        lvTxt = "LV 2 先行!";
        lvCol = "#fde047";
        lvSize = 16;
        lvDur = 1.6;
      } else if (lv === 6 && isFirst) {
        lvTxt = "LV 6 先行! (R解禁)";
        lvCol = "#fde047";
        lvSize = 17;
        lvDur = 1.8;
      } else if (lv === 6) {
        lvTxt = "LEVEL 6! (R解禁)";
        lvCol = "#fbbf24";
        lvSize = 15;
        lvDur = 1.5;
      } else if (isFirst) {
        lvTxt = `LV ${lv} 先行!`;
        lvCol = "#fde047";
        lvSize = 14;
        lvDur = 1.4;
      }
      spawnFloatText(wp.x, 5.4, wp.z, lvTxt, lvCol, lvSize, lvDur);
    } else if (ev.type === "dash") {
      const pFrom = laneToWorld(ev.from, ev.from_lat || 0.0);
      const pTo = laneToWorld(ev.to, ev.to_lat || 0.0);
      spawnDashAfterimage(pFrom.x, pFrom.z, pTo.x, pTo.z, 0xf97316);
    } else if (ev.type === "dmg") {
      const col = ev.dtype === "true" ? "#f8fafc" : (ev.turret ? "#facc15" : "#fb7185");
      spawnFloatText(wp.x, 3.2, wp.z, `-${Math.round(ev.dmg)}`, col, ev.dmg >= 140 ? 17 : 13, 0.95);
    } else if (ev.type === "cs") {
      spawnFloatText(wp.x, 1.6, wp.z, `+${ev.gold}g`, "#facc15", 12, 0.85);
    } else if (ev.type === "plate") {
      spawnFloatText(wp.x, 5.2, wp.z, `PLATE +${125 * ev.plates}g`, "#fbbf24", 16, 1.4);
      spawnRingVfx(wp.x, wp.z, 0xfbbf24, 4.4, 0.7);
    } else if (ev.type === "bush_aggro_drop") {
      spawnFloatText(wp.x, 3.6, wp.z, "AGGRO DROP", "#4ade80", 13, 1.2);
    } else if (ev.type === "kill") {
      spawnFloatText(wp.x, 4.2, wp.z, "SOLO KILL!", "#fde047", 19, 1.8);
      spawnRingVfx(wp.x, wp.z, ev.side === 0 ? 0x3b82f6 : 0xef4444, 6.0, 1.0);
    } else if (ev.type === "turret_shot") {
      const pFrom = laneToWorld(ev.from, ev.from_lat || 0.0);
      const pTo = laneToWorld(ev.to, ev.to_lat || 0.0);
      spawnTurretShot(pFrom.x, pFrom.z, pTo.x, pTo.z, ev.turret_side, ev.target_champ);
      if (ev.target_champ && turretMeshes[ev.turret_side]) {
        turretMeshes[ev.turret_side].alertTimer = 1.2;
      }
    } else if (ev.type === "minion_hit") {
      const tc = f.champs && f.champs[ev.side];
      if (tc) {
        const tw = laneToWorld(tc.pos, tc.lat || 0.0);
        const uid = ev.uid || 0;
        const jx = ((uid % 5) - 2) * 0.25;
        const jz = (((uid * 7) % 5) - 2) * 0.25;
        spawnFloatText(tw.x + jx, 2.5, tw.z + jz, `-${Math.round(ev.dmg)}`, "#fdba74", 10, 0.65);
      }
    } else if (ev.type === "rune_proc") {
      if (ev.rune === "grasp") spawnFloatText(wp.x, 3.8, wp.z, `+${ev.hp || 7} HP (GRASP)`, "#4ade80", 12, 1.15);
      else if (ev.rune === "phase_rush") spawnFloatText(wp.x, 3.8, wp.z, "PHASE RUSH!", "#38bdf8", 12, 1.15);
      else if (ev.rune === "electrocute") spawnFloatText(wp.x, 3.8, wp.z, `ELECTROCUTE -${Math.round(ev.dmg || 0)}`, "#f43f5e", 12, 1.15);
      else if (ev.rune === "bone_plating") spawnFloatText(wp.x, 3.5, wp.z, "BONE PLATING", "#a3e635", 11, 1.0);
    }
  }
  const curMinionMap = new Map((f.minions || []).map((m) => [m.uid, m]));
  for (const m of f.minions || []) {
    if (!m.atk) continue;
    const obj = minionPool.get(m.uid) || getOrCreateMinionObj(m);
    const mw = laneToWorld(m.pos, m.lat || 0);
    let tw = null;
    const toChamp = m.atk === "c";
    if (toChamp) {
      const tc = f.champs && f.champs[1 - m.side];
      if (tc) tw = laneToWorld(tc.pos, tc.lat || 0);
    } else if (m.atk === "t") {
      const tt = f.turrets && f.turrets[1 - m.side];
      if (tt) tw = laneToWorld(tt.pos, tt.lat || 0);
    } else if (m.atk.startsWith("m")) {
      const tm = curMinionMap.get(Number(m.atk.slice(1)));
      if (tm) tw = laneToWorld(tm.pos, tm.lat || 0);
    }
    if (!tw) {
      const tan = curveTangentAt(m.pos);
      const fd = m.side === 0 ? tan : tan.clone().negate();
      tw = mw.clone().addScaledVector(fd, 1.8);
    }
    obj.atkYaw = Math.atan2(-(tw.z - mw.z), tw.x - mw.x);
    if (m.kind === "caster" || m.kind === "cannon") {
      spawnMinionShot(mw.x, mw.z, tw.x, tw.z, m.side, m.kind, toChamp);
    } else {
      obj.lungeTimer = 0.22;
      if (toChamp) spawnRingVfx(tw.x, tw.z, 0xfb923c, 0.9, 0.22);
    }
  }
}

const projVec = new THREE.Vector3();
function projectToScreen(wx, wy, wz) {
  projVec.set(wx, wy, wz).project(camera);
  return {
    x: (projVec.x * 0.5 + 0.5) * window.innerWidth,
    y: (-projVec.y * 0.5 + 0.5) * window.innerHeight,
    visible: projVec.z < 1.0,
  };
}

let lastUiIdx = -1;

function animate(now) {
  requestAnimationFrame(animate);
  const dt = Math.max(0, Math.min(0.08, (now - lastTs) / 1000));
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

  if (frames.length === 0) {
    renderer.render(scene, camera);
    return;
  }

  const idx0 = Math.max(0, Math.min(frames.length - 1, Math.floor(frameFloat)));
  const idx1 = Math.max(0, Math.min(frames.length - 1, idx0 + 1));
  const alpha = Math.max(0, Math.min(1, frameFloat - idx0));
  const f0 = frames[idx0];
  const f1 = frames[idx1];
  if (!f0 || !f1) {
    renderer.render(scene, camera);
    return;
  }

  if (idx0 !== lastAppliedEventFrame) {
    triggerFrameEvents(idx0);
    lastAppliedEventFrame = idx0;
  }

  blueObelisk.rotation.y += dt * 1.4;
  redObelisk.rotation.y -= dt * 1.4;
  turretMeshes.forEach((tm, sIdx) => {
    const tData = f0.turrets[sIdx];
    const alive = tData && tData.hp > 0;
    tm.crystal.visible = alive;
    tm.crystal.rotation.y += dt * 1.8;
    tm.plates.forEach((p, pi) => { p.visible = tData && pi < tData.plates; });
    if (tm.alertTimer > 0) {
      tm.alertTimer = Math.max(0, tm.alertTimer - dt);
      tm.rangeMat.color.setHex(0xfacc15);
      tm.rangeMat.opacity = 0.42;
    } else {
      tm.rangeMat.color.setHex(sIdx === 0 ? 0x3b82f6 : 0xef4444);
      tm.rangeMat.opacity = alive ? 0.16 : 0.03;
    }
  });

  bushVisuals.forEach((bv, bi) => {
    const occupied = f0.champs.some((c) => {
      if (c.dead) return false;
      return c.pos >= bv.p0 && c.pos <= bv.p1 && (c.lat || 0) >= bv.l0 && (c.lat || 0) <= bv.l1;
    });
    bv.mat.opacity = occupied ? 0.42 : 0.92;
    bv.tufts.forEach((t, ti) => {
      t.rotation.x = Math.sin(now * 0.0022 + ti + bi) * 0.07;
    });
  });

  const aggroCount = [0, 0];
  const aggroMaxT = [0, 0];
  (f0.minions || []).forEach((m) => {
    if (m.aggro) {
      const targetSide = 1 - m.side;
      aggroCount[targetSide] += 1;
      aggroMaxT[targetSide] = Math.max(aggroMaxT[targetSide], m.aggro_t || 0);
    }
  });

  const f1MinionMap = new Map((f1.minions || []).map((m) => [m.uid, m]));
  [0, 1].forEach((side) => {
    const c0 = f0.champs[side];
    const c1 = f1.champs[side];
    const ch = champObjs[side];
    const jumpReset = Math.abs(c1.pos - c0.pos) > 0.25;
    const tAlpha = jumpReset ? 0.0 : alpha;
    const iPos = lerp(c0.pos, c1.pos, tAlpha);
    const iLat = lerp(c0.lat || 0, c1.lat || 0, tAlpha);
    const wp = laneToWorld(iPos, iLat);
    const wp0 = laneToWorld(c0.pos, c0.lat || 0);
    const wp1 = laneToWorld(c1.pos, c1.lat || 0);
    const mdx = wp1.x - wp0.x, mdz = wp1.z - wp0.z;
    const mDist = Math.hypot(mdx, mdz);
    const moved = Math.hypot(wp.x - ch.worldX, wp.z - ch.worldZ) > 0.004;
    ch.worldX = wp.x;
    ch.worldZ = wp.z;

    let targetYaw;
    if (ch.aaTimer > 0 && ch.aaYaw !== null && (c0.e_spin || 0) <= 0) {
      targetYaw = ch.aaYaw;
    } else if (!jumpReset && mDist > 0.08 && ch.aaTimer <= 0 && ch.skillTimer <= 0 && (c0.e_spin || 0) <= 0) {
      targetYaw = Math.atan2(-mdz, mdx);
    } else {
      const useFacing = c1.facing !== undefined ? c1.facing : (c0.facing !== undefined ? c0.facing : (side === 0 ? 0 : Math.PI));
      targetYaw = worldDirToYaw(localFacingToWorldDir(iPos, useFacing));
    }
    ch.worldYaw = jumpReset ? targetYaw : lerpAngle(ch.worldYaw, targetYaw, ch.aaTimer > 0 ? 0.62 : 0.38);

    ch.root.position.set(wp.x, c0.dead ? -0.9 : 0, wp.z);
    ch.root.rotation.y = ch.worldYaw;
    ch.root.visible = !c0.dead;
    ch.shieldMesh.visible = !c0.dead && (c0.w_shield > 0 || c0.shield > 1);
    ch.spinGroup.visible = !c0.dead && c0.e_spin > 0;
    if (ch.spinGroup.visible) ch.spinGroup.rotation.y += dt * 13.0;
    if (ch.aaTimer > 0) ch.aaTimer = Math.max(0, ch.aaTimer - dt);
    if (ch.skillTimer > 0) ch.skillTimer = Math.max(0, ch.skillTimer - dt);

    if (ch.mixer) {
      ch.mixer.update(dt * Math.min(2.5, speed * 0.65));
      if (c0.dead) playGlbSlot(ch, "death");
      else if (c0.e_spin > 0) playGlbSlot(ch, "e");
      else if (ch.skillTimer > 0 && ch.lastSkill) playGlbSlot(ch, ch.lastSkill.toLowerCase().slice(0, 1));
      else if (ch.aaTimer > 0) playGlbSlot(ch, "attack");
      else if (c0.recall > 0) playGlbSlot(ch, "recall");
      else if (moved) playGlbSlot(ch, "run");
      else playGlbSlot(ch, "idle");
    } else {
      const walkSwing = moved ? Math.sin(now * 0.015) * 0.45 : 0;
      ch.leftLeg.rotation.z = walkSwing;
      ch.rightLeg.rotation.z = -walkSwing;
      if (c0.e_spin > 0) {
        ch.builtinRig.position.x = 0;
        ch.builtinRig.rotation.y += dt * 15.0;
        ch.weaponPivot.rotation.set(0, 0.8, 0);
        ch.offhandPivot.rotation.set(0, -0.8, 0);
      } else if (ch.aaTimer > 0) {
        const p = 1.0 - ch.aaTimer / Math.max(0.01, ch.aaDuration || 0.42);
        let wZ = 0, wY = 0, bodyY = 0, lungeX = 0;
        if (p < 0.30) {
          // Windup: coil back and raise weapon
          const u = p / 0.30;
          wZ = 0.78 * u;
          wY = -0.68 * u;
          bodyY = -0.34 * u;
          lungeX = -0.14 * u;
        } else if (p < 0.62) {
          // Strike: fast forward cleave + lunge
          const u = (p - 0.30) / 0.32;
          wZ = lerp(0.78, -1.42, u);
          wY = lerp(-0.68, 1.18, u);
          bodyY = lerp(-0.34, 0.50, u);
          lungeX = lerp(-0.14, 0.40, u);
        } else {
          // Recovery: ease back to combat stance
          const u = (p - 0.62) / 0.38;
          wZ = lerp(-1.42, 0.0, u);
          wY = lerp(1.18, 0.0, u);
          bodyY = lerp(0.50, 0.0, u);
          lungeX = lerp(0.40, 0.0, u);
        }
        const useOffhand = ch.offhandPivot.children.length > 0 && ch.aaHand === 1;
        ch.builtinRig.position.x = lungeX;
        ch.builtinRig.rotation.y = useOffhand ? -bodyY : bodyY;
        if (useOffhand) {
          ch.weaponPivot.rotation.set(0, 0, 0);
          ch.offhandPivot.rotation.set(0, -wY, wZ);
        } else {
          ch.weaponPivot.rotation.set(0, wY, wZ);
          ch.offhandPivot.rotation.set(0, 0, 0);
        }
      } else {
        ch.builtinRig.position.x = 0;
        ch.builtinRig.rotation.y = 0;
        ch.weaponPivot.rotation.set(0, 0, 0);
        ch.offhandPivot.rotation.set(0, 0, 0);
      }
      if (c0.recall > 0) {
        spawnRingVfx(wp.x, wp.z, 0x38bdf8, 1.8, 0.15);
      }
    }

    const oh = ohEls[side];
    if (c0.dead) {
      oh.style.display = "none";
    } else {
      const scr = projectToScreen(wp.x, 3.35, wp.z);
      oh.style.display = scr.visible ? "block" : "none";
      oh.style.left = `${scr.x}px`;
      oh.style.top = `${scr.y}px`;
      const hpFrac = Math.max(0, Math.min(1, c0.hp / Math.max(1, c0.max_hp)));
      const shFrac = Math.max(0, Math.min(1 - hpFrac, (c0.shield || 0) / Math.max(1, c0.max_hp)));
      oh.querySelector(".oh-name").textContent = `Lv${c0.lvl} ${c0.key}`;
      oh.querySelector(".oh-action").textContent = c0.in_bush ? "BUSH" : (actionNames[f0.actions[side]] || "");
      const hpFill = oh.querySelector(".oh-hp-fill");
      hpFill.style.width = `${hpFrac * 100}%`;
      hpFill.style.background = side === 0 ? "#22c55e" : "#ef4444";
      const shFill = oh.querySelector(".oh-shield-fill");
      shFill.style.left = `${hpFrac * 100}%`;
      shFill.style.width = `${shFrac * 100}%`;
      const resFill = oh.querySelector(".oh-res-fill");
      const resPct = c0.max_res > 0 ? Math.max(0, Math.min(100, (c0.res / c0.max_res) * 100)) : 100;
      resFill.style.width = `${resPct}%`;
      resFill.style.background = c0.max_res > 0 ? "#eab308" : "#38bdf8";

      const xpInfo = getXpInfo(c0);
      const nearLvl = !xpInfo.maxLvl && xpInfo.rem <= 60;
      const xpBox = oh.querySelector(".oh-xp-box");
      if (xpBox) {
        xpBox.classList.toggle("near-lvl", nearLvl);
        xpBox.querySelector(".oh-xp-fill").style.width = `${xpInfo.pct.toFixed(1)}%`;
      }

      const st = [];
      if (nearLvl && (c0.lvl === 1 || c0.lvl === 2 || c0.lvl === 5)) {
        st.push(`<span class="oh-lvl-pill">→Lv${c0.lvl + 1} (-${xpInfo.rem}xp)</span>`);
      }
      if (aggroCount[side] > 0) st.push(`<span class="oh-aggro-pill">AGGRO ×${aggroCount[side]} (${aggroMaxT[side].toFixed(1)}s)</span>`);
      if (c0.blind > 0) st.push(`<span style="color:#d8b4fe;">BLIND ${c0.blind.toFixed(1)}s</span>`);
      if (c0.poison > 0) st.push(`<span style="color:#86efac;">POISON</span>`);
      if (c0.silence > 0) st.push("<span>SILENCED</span>");
      if (c0.recall > 0) st.push(`<span>RECALL ${c0.recall.toFixed(1)}s</span>`);
      if (c0.tp > 0) st.push(`<span>TP ${c0.tp.toFixed(1)}s</span>`);
      oh.querySelector(".oh-status").innerHTML = st.join("");
      updateOverheadSkills(side, c0, c1, tAlpha, lerp(f0.t, f1.t, alpha));

      const execEl = oh.querySelector(".oh-exec-marker");
      if (side === 1 && f0.champs[0].lvl >= 6 && f0.champs[0].r_cd <= 0.1 && metaBlue === "Garen") {
        const g = f0.champs[0];
        const rRank = g.lvl >= 11 ? 2 : 1;
        const rBase = 150 * rRank;
        const rRatio = 0.25 + 0.05 * (rRank - 1);
        const execHp = (rBase + rRatio * c0.max_hp) / (1.0 + rRatio);
        const execPct = Math.max(5, Math.min(95, (execHp / Math.max(1, c0.max_hp)) * 100));
        execEl.style.display = "block";
        execEl.style.left = `${execPct}%`;
      } else {
        execEl.style.display = "none";
      }
    }
  });

  // Update Minions along curved L-lane
  const activeUids = new Set();
  (f0.minions || []).forEach((m0) => {
    activeUids.add(m0.uid);
    const obj = getOrCreateMinionObj(m0);
    const m1 = f1MinionMap.get(m0.uid);
    const mp = m1 ? lerp(m0.pos, m1.pos, alpha) : m0.pos;
    const ml = m1 ? lerp(m0.lat || 0, m1.lat || 0, alpha) : (m0.lat || 0);
    const wp = laneToWorld(mp, ml);
    const tan = curveTangentAt(mp);
    const dir = m0.side === 0 ? tan : tan.clone().negate();
    let yaw = worldDirToYaw(dir);
    if (m0.aggro && f0.champs[1 - m0.side] && !f0.champs[1 - m0.side].dead) {
      const ec = champObjs[1 - m0.side];
      yaw = Math.atan2(-(ec.worldZ - wp.z), ec.worldX - wp.x);
    } else if (obj.atkYaw !== null && (m0.atk || obj.lungeTimer > 0)) {
      yaw = obj.atkYaw;
    }
    let lx = 0, lz = 0;
    if (obj.lungeTimer > 0) {
      obj.lungeTimer = Math.max(0, obj.lungeTimer - dt);
      const off = Math.sin((obj.lungeTimer / 0.22) * Math.PI) * 0.38;
      lx = Math.cos(yaw) * off;
      lz = -Math.sin(yaw) * off;
    }
    obj.x = wp.x;
    obj.z = wp.z;
    obj.grp.position.set(wp.x + lx, 0, wp.z + lz);
    obj.grp.rotation.y = yaw;
    obj.aggroRing.visible = Boolean(m0.aggro);

    const enemyChamp = f0.champs[1 - m0.side];
    if (m0.aggro && enemyChamp && !enemyChamp.dead) {
      const ec = champObjs[1 - m0.side];
      const posAttr = obj.aggroBeam.geometry.getAttribute("position");
      posAttr.setXYZ(0, wp.x, 0.72, wp.z);
      posAttr.setXYZ(1, ec.worldX, 1.05, ec.worldZ);
      posAttr.needsUpdate = true;
      obj.aggroBeam.visible = true;
    } else {
      obj.aggroBeam.visible = false;
    }

    const scr = projectToScreen(wp.x, 1.3, wp.z);
    obj.dom.style.display = scr.visible ? "block" : "none";
    obj.dom.style.left = `${scr.x}px`;
    obj.dom.style.top = `${scr.y}px`;
    obj.dom.classList.toggle("aggro", Boolean(m0.aggro));
    const mHpPct = Math.max(0, Math.min(100, (m0.hp / Math.max(1, m0.max_hp)) * 100));
    obj.dom.querySelector(".minion-oh-fill").style.width = `${mHpPct}%`;
  });
  for (const [uid, obj] of minionPool.entries()) {
    if (!activeUids.has(uid)) {
      scene.remove(obj.grp);
      scene.remove(obj.aggroBeam);
      obj.aggroBeam.geometry.dispose();
      obj.dom.remove();
      minionPool.delete(uid);
    }
  }

  // Update Teemo Noxious Traps
  const activeTraps = new Set();
  (f0.traps || []).forEach((tr) => {
    activeTraps.add(tr.uid);
    const obj = getOrCreateTrapObj(tr);
    const wp = laneToWorld(tr.pos, tr.lat || 0);
    obj.grp.position.set(wp.x, 0, wp.z);
    const pulse = tr.armed ? (1.0 + Math.sin(now * 0.006 + tr.uid) * 0.08) : 0.72;
    obj.grp.scale.setScalar(pulse);
    obj.capMat.emissiveIntensity = tr.armed ? 0.65 : 0.2;
    obj.ring.visible = Boolean(tr.armed);
  });
  for (const [uid, obj] of trapPool.entries()) {
    if (!activeTraps.has(uid)) {
      scene.remove(obj.grp);
      trapPool.delete(uid);
    }
  }

  selectionRing.visible = false;
  if (selectedTarget) {
    if (selectedTarget.kind === "champ") {
      const c = f0.champs[selectedTarget.side];
      const ch = champObjs[selectedTarget.side];
      if (c && !c.dead && ch) {
        selectionRing.position.set(ch.worldX, 0.06, ch.worldZ);
        selectionRing.scale.setScalar(1.0);
        selectionRing.visible = true;
      }
    } else if (selectedTarget.kind === "minion") {
      const obj = minionPool.get(selectedTarget.uid);
      if (obj) {
        selectionRing.position.set(obj.x, 0.06, obj.z);
        selectionRing.scale.setScalar(0.55);
        selectionRing.visible = true;
      }
    } else if (selectedTarget.kind === "turret") {
      const t = f0.turrets && f0.turrets[selectedTarget.side];
      if (t && t.hp > 0) {
        const wp = laneToWorld(t.pos, t.lat || 0);
        selectionRing.position.set(wp.x, 0.06, wp.z);
        selectionRing.scale.setScalar(1.7);
        selectionRing.visible = true;
      }
    }
  }

  for (let i = vfxList.length - 1; i >= 0; i--) {
    const v = vfxList[i];
    v.age += dt;
    const p = Math.min(1.0, v.age / v.maxAge);
    v.update(dt, v.age, p);
    if (v.age >= v.maxAge) {
      scene.remove(v.mesh);
      vfxList.splice(i, 1);
    }
  }

  for (let i = floatTexts.length - 1; i >= 0; i--) {
    const ft = floatTexts[i];
    ft.age += dt;
    const p = Math.min(1.0, ft.age / ft.maxAge);
    const scr = projectToScreen(ft.wx, ft.wy + p * 1.6, ft.wz);
    ft.el.style.display = scr.visible ? "block" : "none";
    ft.el.style.left = `${scr.x}px`;
    ft.el.style.top = `${scr.y}px`;
    ft.el.style.opacity = String(1.0 - p);
    if (ft.age >= ft.maxAge) {
      ft.el.remove();
      floatTexts.splice(i, 1);
    }
  }

  // Camera tracking (LoL isometric view looking northwest at lane)
  let targetX = null;
  let targetZ = null;
  let desiredOffset = new THREE.Vector3(6.0, 27.0, 27.0);
  if (camMode === "blue") {
    targetX = champObjs[0].worldX;
    targetZ = champObjs[0].worldZ;
  } else if (camMode === "red") {
    targetX = champObjs[1].worldX;
    targetZ = champObjs[1].worldZ;
  } else if (camMode === "overview") {
    targetX = centerWorld.x + 8.0;
    targetZ = centerWorld.z + 18.0;
    desiredOffset.set(16.0, 72.0, 56.0);
  } else if (camMode === "auto") {
    const b0 = f0.champs[0], r0 = f0.champs[1];
    if (!b0.dead && !r0.dead && Math.abs(b0.pos - r0.pos) <= 0.24) {
      targetX = (champObjs[0].worldX + champObjs[1].worldX) * 0.5;
      targetZ = (champObjs[0].worldZ + champObjs[1].worldZ) * 0.5;
    } else if (!b0.dead) {
      targetX = champObjs[0].worldX;
      targetZ = champObjs[0].worldZ;
    } else {
      targetX = champObjs[1].worldX;
      targetZ = champObjs[1].worldZ;
    }
  }
  if (targetX !== null) {
    const prevTgt = controls.target.clone();
    const newTgt = new THREE.Vector3(lerp(prevTgt.x, targetX, 0.08), 0.5, lerp(prevTgt.z, targetZ, 0.08));
    const delta = newTgt.clone().sub(prevTgt);
    controls.target.copy(newTgt);
    if (camMode === "overview") {
      camera.position.lerp(newTgt.clone().add(desiredOffset), 0.06);
    } else {
      camera.position.add(delta);
    }
  }
  controls.update();

  if (idx0 !== lastUiIdx) {
    lastUiIdx = idx0;
    const b = f0.champs[0], r = f0.champs[1];
    document.getElementById("sb-clock").textContent = fmtTime(f0.t);
    document.getElementById("sb-blue-txt").textContent = `Lv${b.lvl} ${b.key} ${b.kills}/${b.deaths} | ${b.cs} CS | ${b.gold}g`;
    document.getElementById("sb-red-txt").textContent = `Lv${r.lvl} ${r.key} ${r.kills}/${r.deaths} | ${r.cs} CS | ${r.gold}g`;
    const gd = b.gold - r.gold;
    document.getElementById("sb-diff").textContent = `Gold ${gd >= 0 ? "+" : ""}${gd}g`;
    const xd = (b.xp || 0) - (r.xp || 0);
    const xpEl = document.getElementById("sb-xp-diff");
    const lvLeadTxt = b.lvl !== r.lvl ? `Lv${b.lvl}-${r.lvl} • ` : "";
    xpEl.textContent = `${lvLeadTxt}XP ${xd >= 0 ? "+" : ""}${xd}`;
    xpEl.classList.toggle("lead-blue", xd > 0);
    xpEl.classList.toggle("lead-red", xd < 0);
    updateChampHud("hud-blue", b, r, f0.actions[0], true);
    updateChampHud("hud-red", r, b, f0.actions[1], false);
    updateTargetPanel(f0);
    drawMinimap(f0);
  }

  renderer.render(scene, camera);
}

requestAnimationFrame(animate);
</script>
</body>
</html>
"""


def render_replay_3d_html(
    replay_data: dict[str, Any],
    output_path: str | Path,
    *,
    title: str = "Top-Lane 3D Replay",
    ddragon_version: str = "16.24.1",
    auto_load_assets_base: str | None = None,
) -> Path:
    """Write a standalone Three.js 3D isometric Summoner's Rift Top-Lane replay viewer HTML."""
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    meta = replay_data.get("meta") or {}
    if title == "Top-Lane 3D Replay" and meta.get("blue_champ") and meta.get("red_champ"):
        title = f"{meta['blue_champ']} vs {meta['red_champ']} — 3D Top-Lane Replay"
    safe_title = html.escape(title)
    payload_json = (
        json.dumps(replay_data, ensure_ascii=False, separators=(",", ":"))
        .replace("</", "<\\/")
    )
    rendered = (
        _HTML_3D_TEMPLATE
        .replace("__TITLE__", safe_title)
        .replace("__REPLAY_JSON__", payload_json)
        .replace("__DDRAGON_VER__", html.escape(ddragon_version))
        .replace("__AUTO_ASSETS_BASE__", html.escape(auto_load_assets_base or ""))
    )
    out.write_text(rendered, encoding="utf-8")
    return out
