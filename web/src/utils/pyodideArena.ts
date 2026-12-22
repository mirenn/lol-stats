import type { CoachingReportJson } from "../types/coach";
import type { WebPpoModel } from "./ppoInference";

export interface ArenaChampFrame {
  side: number;
  key: string;
  pos: number;
  lat: number;
  facing: number;
  in_bush: boolean;
  hidden: boolean;
  hp: number;
  max_hp: number;
  shield: number;
  res: number;
  max_res: number;
  lvl: number;
  xp: number;
  cs: number;
  gold: number;
  cur_gold: number;
  kills: number;
  deaths: number;
  dead: boolean;
  respawn: number;
  recall: number;
  tp: number;
  e_spin: number;
  w_shield: number;
  q_cd: number;
  w_cd: number;
  e_cd: number;
  r_cd: number;
  tp_cd: number;
  ward_cd: number;
  ranks: [number, number, number, number];
  sp: number;
  aa_range: number;
  ad: number;
  q_cast?: number;
  q_cast_stage?: number;
  q_cast_facing?: number;
  q_buff?: number;
  w_cast?: number;
  w_cast_facing?: number;
  w_tether?: number;
  w_anchor?: number;
  w_anchor_lat?: number;
  q1_buff?: number;
  q2_win?: number;
  q2_elapsed?: number;
  q2_buff?: number;
  e_wall?: number;
  e_as?: number;
  r_untargetable?: number;
  r_zone?: number;
  r_zone_pos?: number;
  r_zone_lat?: number;
  p_shield_type?: string;
  darius_q_cast?: number;
  darius_w_buff?: number;
  darius_might?: number;
  bleed_stacks?: number;
  bleed_rem?: number;
  fiora_w_parry?: number;
  fiora_w_facing?: number;
  fiora_e_charges?: number;
  fiora_r_rem?: number;
  fiora_r_heal_zone?: number;
  fiora_r_heal_pos?: number;
  fiora_r_heal_lat?: number;
  fiora_vital_dir?: number;
  fiora_vital_armed?: boolean;
  fiora_r_vitals?: number;
  sett_grit?: number;
  sett_max_grit?: number;
  sett_right_punch?: boolean;
  sett_q_charges?: number;
  sett_w_cast?: number;
  sett_w_facing?: number;
  morde_p_stacks?: number;
  morde_p_active?: number;
  morde_q_cast?: number;
  morde_q_facing?: number;
  morde_w_store?: number;
  morde_w_max?: number;
  morde_w_recast?: number;
  morde_e_cast?: number;
  morde_e_facing?: number;
  morde_r_rem?: number;
  morde_r_cx?: number;
  morde_r_clat?: number;
  items: number[];
}

export interface ArenaTurretFrame {
  side: number;
  pos: number;
  lat: number;
  hp: number;
  max_hp: number;
  plates: number;
}

export interface ArenaMinionFrame {
  uid: number;
  side: number;
  kind: string;
  pos: number;
  lat: number;
  hp: number;
  max_hp: number;
  aggro: boolean;
}

export interface ArenaWardFrame {
  uid: number;
  side: number;
  pos: number;
  lat: number;
  rem: number;
}

export interface ArenaFrame {
  t: number;
  actions: [number, number];
  champs: [ArenaChampFrame, ArenaChampFrame];
  turrets: [ArenaTurretFrame, ArenaTurretFrame];
  minions: ArenaMinionFrame[];
  wards?: ArenaWardFrame[];
}

export interface ArenaDrillInfo {
  active: boolean;
  remainingSec?: number;
  finished?: boolean;
  targetT?: number;
  origDrop?: number;
  startValue?: number;
  endValue?: number;
  valueDelta?: number;
  improved?: boolean;
}

export interface ArenaLivePacket {
  seq: number;
  frame: ArenaFrame;
  live: {
    human_side: number;
    ai_side: number;
    paused: boolean;
    speed: number;
    terminated: boolean;
    tick_ms: number;
    mode: string;
    at_fountain: boolean;
    can_shop: boolean;
    skill_points: number;
    can_level: Record<"Q" | "W" | "E" | "R", boolean>;
  };
  drill?: ArenaDrillInfo;
  snapshotCount?: number;
}

interface PyodideInstance {
  FS: {
    mkdirTree: (path: string) => void;
    writeFile: (path: string, data: string, opts?: { encoding: string }) => void;
  };
  globals: {
    set: (key: string, val: unknown) => void;
    get: (key: string) => unknown;
  };
  runPython: (code: string) => unknown;
  runPythonAsync: (code: string) => Promise<unknown>;
}

declare global {
  interface Window {
    loadPyodide?: (opts?: { indexURL?: string }) => Promise<PyodideInstance>;
  }
}

const PYODIDE_CDN = "https://cdn.jsdelivr.net/pyodide/v0.27.5/full/";

let pyodideSingleton: Promise<PyodideInstance> | null = null;
let simMounted = false;

function loadPyodideScript(): Promise<void> {
  if (typeof window.loadPyodide === "function") {
    return Promise.resolve();
  }
  return new Promise((resolve, reject) => {
    const existing = document.querySelector<HTMLScriptElement>(
      'script[data-pyodide-cdn="true"]'
    );
    if (existing) {
      existing.addEventListener("load", () => resolve(), { once: true });
      existing.addEventListener(
        "error",
        () => reject(new Error("Pyodide CDN の読み込みに失敗しました")),
        { once: true }
      );
      return;
    }
    const script = document.createElement("script");
    script.src = `${PYODIDE_CDN}pyodide.js`;
    script.async = true;
    script.dataset.pyodideCdn = "true";
    script.onload = () => resolve();
    script.onerror = () =>
      reject(new Error("Pyodide CDN の読み込みに失敗しました（ネット接続をご確認ください）"));
    document.head.appendChild(script);
  });
}

async function getPyodide(onProgress?: (msg: string) => void): Promise<PyodideInstance> {
  if (!pyodideSingleton) {
    pyodideSingleton = (async () => {
      onProgress?.("Pyodide ランタイムを読み込み中（初回のみ数秒かかります）...");
      await loadPyodideScript();
      if (typeof window.loadPyodide !== "function") {
        throw new Error("window.loadPyodide が利用できません");
      }
      return window.loadPyodide({ indexURL: PYODIDE_CDN });
    })();
  }
  const py = await pyodideSingleton;

  if (!simMounted) {
    onProgress?.("シミュレータエンジン（toplane_sim）を展開中...");
    const res = await fetch("/sim/toplane_sim_bundle.json");
    if (!res.ok) {
      throw new Error(
        `シミュレータバンドルが見つかりません (${res.status})。research/export_web_sim.py を実行してください。`
      );
    }
    const bundle = (await res.json()) as {
      format: string;
      files: Record<string, string>;
    };
    if (bundle.format !== "lol_stats_pyodide_sim_v1" || !bundle.files) {
      throw new Error("toplane_sim_bundle.json の形式が不正です");
    }

    const root = "/sim_pkg";
    py.FS.mkdirTree(root);
    for (const [relPath, content] of Object.entries(bundle.files)) {
      const fullPath = `${root}/${relPath}`;
      const dir = fullPath.slice(0, fullPath.lastIndexOf("/"));
      py.FS.mkdirTree(dir);
      py.FS.writeFile(fullPath, content, { encoding: "utf8" });
    }
    py.runPython(`
import sys
if "/sim_pkg" not in sys.path:
    sys.path.insert(0, "/sim_pkg")
from toplane_sim.browser_bridge import BrowserArenaSession
`);
    simMounted = true;
  }

  return py;
}

function makePredictBridge(model: WebPpoModel) {
  return (obsProxy: Iterable<number> & { destroy?: () => void }, maskProxy: Iterable<boolean> & { destroy?: () => void }) => {
    try {
      const obs = Float32Array.from(obsProxy);
      const mask = Array.from(maskProxy, Boolean);
      const pred = model.predict(obs, mask);
      return {
        action: pred.action,
        probs: pred.probs,
        value: pred.value,
      };
    } finally {
      obsProxy?.destroy?.();
      maskProxy?.destroy?.();
    }
  };
}

export interface StartMatchOptions {
  blueChamp: string;
  redChamp: string;
  humanSide: 0 | 1;
  aiModel: WebPpoModel | null;
  coachModel: WebPpoModel | null;
  aiProfile?: "passive_farmer" | "standard" | "aggressive";
  seed?: number;
  onProgress?: (msg: string) => void;
}

export class PyodideArenaRuntime {
  private py: PyodideInstance | null = null;
  private active = false;

  isReady(): boolean {
    return this.py !== null && this.active;
  }

  async startMatch(opts: StartMatchOptions): Promise<ArenaLivePacket> {
    const py = await getPyodide(opts.onProgress);
    this.py = py;

    opts.onProgress?.("対戦セッションを初期化中...");
    const frameStack =
      opts.aiModel?.meta.frame_stack ??
      opts.coachModel?.meta.frame_stack ??
      3;

    py.globals.set(
      "_js_ai_predict",
      opts.aiModel ? makePredictBridge(opts.aiModel) : null
    );
    py.globals.set(
      "_js_coach_predict",
      opts.coachModel ? makePredictBridge(opts.coachModel) : null
    );
    py.globals.set("_init_cfg_json", JSON.stringify({
      blue_champ: opts.blueChamp,
      red_champ: opts.redChamp,
      human_side: opts.humanSide,
      ai_profile: opts.aiProfile ?? "standard",
      frame_stack: frameStack,
      seed: opts.seed ?? Math.floor(Math.random() * 100000),
    }));

    const initJson = py.runPython(`
import json
_cfg = json.loads(_init_cfg_json)
_browser_arena = BrowserArenaSession(
    blue_champ=_cfg["blue_champ"],
    red_champ=_cfg["red_champ"],
    human_side=_cfg["human_side"],
    ai_predict_cb=_js_ai_predict,
    coach_predict_cb=_js_coach_predict,
    ai_profile=_cfg["ai_profile"],
    frame_stack=_cfg["frame_stack"],
    sub_dt=0.08,
    seed=_cfg["seed"],
)
_browser_arena.get_initial_packet_json()
`) as string;

    this.active = true;
    return JSON.parse(initJson) as ArenaLivePacket;
  }

  stepTick(): ArenaLivePacket {
    if (!this.py || !this.active) {
      throw new Error("Arena session is not initialized");
    }
    const raw = this.py.runPython("_browser_arena.step_tick_json()") as string;
    return JSON.parse(raw) as ArenaLivePacket;
  }

  sendCommand(cmd: Record<string, unknown>): Record<string, unknown> {
    if (!this.py || !this.active) {
      return { ok: false, reason: "not_initialized" };
    }
    this.py.globals.set("_cmd_json", JSON.stringify(cmd));
    const raw = this.py.runPython("_browser_arena.apply_command_json(_cmd_json)") as string;
    return JSON.parse(raw) as Record<string, unknown>;
  }

  buildCoachingReport(): CoachingReportJson {
    if (!this.py || !this.active) {
      throw new Error("Arena session is not initialized");
    }
    const raw = this.py.runPython("_browser_arena.build_coaching_report_json()") as string;
    return JSON.parse(raw) as CoachingReportJson;
  }

  startDrillAt(
    targetT: number,
    origDrop: number,
    durationSec = 15
  ): { ok: boolean; restoredT?: number; packet?: ArenaLivePacket; reason?: string } {
    if (!this.py || !this.active) {
      return { ok: false, reason: "not_initialized" };
    }
    this.py.globals.set("_drill_t", targetT);
    this.py.globals.set("_drill_drop", origDrop);
    this.py.globals.set("_drill_dur", durationSec);
    const raw = this.py.runPython(
      "_browser_arena.start_drill_at_json(_drill_t, _drill_drop, _drill_dur)"
    ) as string;
    return JSON.parse(raw) as {
      ok: boolean;
      restoredT?: number;
      packet?: ArenaLivePacket;
      reason?: string;
    };
  }
}

export const sharedArenaRuntime = new PyodideArenaRuntime();
