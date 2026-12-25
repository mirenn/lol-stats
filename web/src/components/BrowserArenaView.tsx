import { useCallback, useEffect, useRef, useState } from "react";
import {
  CheckCircle2,
  Eye,
  Flag,
  Pause,
  Play,
  RotateCcw,
  Shield,
  ShoppingBag,
  Sparkles,
  Swords,
  Zap,
} from "lucide-react";
import type { CoachingReportJson, WebModelManifestJson } from "../types/coach";
import { formatMatchTime } from "../utils/coachSampleData";
import { loadWebPpoModel, type WebPpoModel } from "../utils/ppoInference";
import {
  sharedArenaRuntime,
  type ArenaLivePacket,
} from "../utils/pyodideArena";

const CHAMPS = ["Garen", "Ambessa", "Aatrox", "KSante", "Teemo", "Camille", "Darius", "Fiora", "Sett", "Mordekaiser"] as const;

const TOP_BUSHES: Array<[number, number, number, number]> = [
  [0.405, 0.455, -1.0, -0.58],
  [0.475, 0.525, -1.0, -0.58],
  [0.545, 0.595, -1.0, -0.58],
];

const CANVAS_W = 920;
const CANVAS_H = 380;

// Viewport mapping: show lane from 0.02..0.98 (full) or zoomed around human champion
function getViewRange(
  cameraFollow: boolean,
  humanPos: number
): { minPos: number; maxPos: number } {
  if (!cameraFollow) {
    return { minPos: 0.0, maxPos: 1.0 };
  }
  const halfSpan = 0.24;
  let minPos = humanPos - halfSpan;
  let maxPos = humanPos + halfSpan;
  if (minPos < 0) {
    maxPos -= minPos;
    minPos = 0;
  }
  if (maxPos > 1) {
    minPos -= maxPos - 1;
    maxPos = 1;
  }
  return { minPos: Math.max(0, minPos), maxPos: Math.min(1, maxPos) };
}

function worldToCanvas(
  pos: number,
  lat: number,
  minPos: number,
  maxPos: number
): { x: number; y: number } {
  const padX = 24;
  const padY = 34;
  const x = padX + ((pos - minPos) / Math.max(0.01, maxPos - minPos)) * (CANVAS_W - padX * 2);
  const y = padY + ((lat + 1.0) / 2.0) * (CANVAS_H - padY * 2);
  return { x, y };
}

function canvasToWorld(
  x: number,
  y: number,
  minPos: number,
  maxPos: number
): { pos: number; lat: number } {
  const padX = 24;
  const padY = 34;
  const pos = minPos + ((x - padX) / (CANVAS_W - padX * 2)) * (maxPos - minPos);
  const lat = ((y - padY) / (CANVAS_H - padY * 2)) * 2.0 - 1.0;
  return {
    pos: Math.max(0.02, Math.min(0.98, pos)),
    lat: Math.max(-1.0, Math.min(1.0, lat)),
  };
}

export interface PendingDrillRequest {
  id: number;
  targetT: number;
  origDrop: number;
}

export function BrowserArenaView({
  manifest,
  pendingDrill,
  onDrillConsumed,
  onMatchFinished,
}: {
  manifest: WebModelManifestJson | null;
  pendingDrill: PendingDrillRequest | null;
  onDrillConsumed: () => void;
  onMatchFinished: (report: CoachingReportJson, hasSnapshots: boolean) => void;
}) {
  const [humanChamp, setHumanChamp] = useState<string>("Garen");
  const [aiChamp, setAiChamp] = useState<string>("Ambessa");
  const [humanSide, setHumanSide] = useState<0 | 1>(0);
  const [aiMode, setAiMode] = useState<"ppo" | "scripted">("ppo");
  const [cameraFollow, setCameraFollow] = useState<boolean>(true);
  const [speed, setSpeed] = useState<number>(1.0);

  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [starting, setStarting] = useState<boolean>(false);
  const [running, setRunning] = useState<boolean>(false);
  const [paused, setPaused] = useState<boolean>(false);
  const [packet, setPacket] = useState<ArenaLivePacket | null>(null);

  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const modelCacheRef = useRef<Map<string, WebPpoModel>>(new Map());
  const cursorWorldRef = useRef<{ pos: number; lat: number }>({ pos: 0.5, lat: 0.0 });
  const packetRef = useRef<ArenaLivePacket | null>(null);
  const cameraFollowRef = useRef<boolean>(cameraFollow);
  const finishedNotifiedRef = useRef<boolean>(false);

  packetRef.current = packet;
  cameraFollowRef.current = cameraFollow;

  const getCachedModel = useCallback(
    async (champ: string): Promise<WebPpoModel | null> => {
      if (!manifest) return null;
      const entry = manifest.models.find(
        (m) => m.champion.toLowerCase() === champ.toLowerCase()
      );
      if (!entry) return null;
      const cached = modelCacheRef.current.get(entry.id);
      if (cached) return cached;
      const loaded = await loadWebPpoModel(`/models/${entry.file}`);
      modelCacheRef.current.set(entry.id, loaded);
      return loaded;
    },
    [manifest]
  );

  const handleStartMatch = useCallback(async () => {
    setStarting(true);
    setErrorMsg(null);
    setStatusMsg("準備中...");
    finishedNotifiedRef.current = false;

    try {
      const blueChamp = humanSide === 0 ? humanChamp : aiChamp;
      const redChamp = humanSide === 0 ? aiChamp : humanChamp;

      let aiModel: WebPpoModel | null = null;
      if (aiMode === "ppo") {
        setStatusMsg(`${aiChamp} の AI モデルを読み込み中...`);
        aiModel = await getCachedModel(aiChamp);
      }

      setStatusMsg(`${humanChamp} のコーチングモデルを読み込み中...`);
      const coachModel = (await getCachedModel(humanChamp)) ?? aiModel;

      const initPkt = await sharedArenaRuntime.startMatch({
        blueChamp,
        redChamp,
        humanSide,
        aiModel,
        coachModel,
        aiProfile: "standard",
        onProgress: (m) => setStatusMsg(m),
      });

      setPacket(initPkt);
      setPaused(false);
      setRunning(true);
      setStatusMsg(null);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "対戦の起動に失敗しました");
      setStatusMsg(null);
    } finally {
      setStarting(false);
    }
  }, [aiChamp, aiMode, getCachedModel, humanChamp, humanSide]);

  // Handle incoming "Retry from blunder" drill request
  useEffect(() => {
    if (!pendingDrill) return;
    onDrillConsumed();
    if (!sharedArenaRuntime.isReady()) {
      setErrorMsg("ドリルを開始するには、先にブラウザ対戦を1試合プレイしてください。");
      return;
    }
    const res = sharedArenaRuntime.startDrillAt(
      pendingDrill.targetT,
      pendingDrill.origDrop,
      15
    );
    if (!res.ok || !res.packet) {
      setErrorMsg("スナップショットの復元に失敗しました。");
      return;
    }
    finishedNotifiedRef.current = false;
    setErrorMsg(null);
    setPacket(res.packet);
    setPaused(false);
    setRunning(true);
  }, [pendingDrill, onDrillConsumed]);

  const handleFinishAndReview = useCallback(() => {
    if (!sharedArenaRuntime.isReady()) return;
    setRunning(false);
    setPaused(true);
    try {
      const report = sharedArenaRuntime.buildCoachingReport();
      onMatchFinished(report, (packetRef.current?.snapshotCount ?? 0) > 0);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "振り返りレポートの生成に失敗しました");
    }
  }, [onMatchFinished]);

  // Real-time simulation loop (80ms base tick scaled by speed)
  useEffect(() => {
    if (!running || paused) return;
    const intervalMs = Math.max(25, Math.round(80 / speed));
    const timer = window.setInterval(() => {
      try {
        const nextPkt = sharedArenaRuntime.stepTick();
        setPacket(nextPkt);
        if (nextPkt.drill?.active && nextPkt.drill.finished) {
          setPaused(true);
          return;
        }
        if (nextPkt.live.terminated && !finishedNotifiedRef.current) {
          finishedNotifiedRef.current = true;
          setRunning(false);
          const report = sharedArenaRuntime.buildCoachingReport();
          onMatchFinished(report, (nextPkt.snapshotCount ?? 0) > 0);
        }
      } catch (err) {
        setRunning(false);
        setErrorMsg(err instanceof Error ? err.message : "シミュレーション中にエラーが発生しました");
      }
    }, intervalMs);

    return () => window.clearInterval(timer);
  }, [running, paused, speed, onMatchFinished]);

  // Keyboard controls (Q/W/E/R, A, S, B, D, 4, P)
  useEffect(() => {
    if (!running) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.target instanceof HTMLInputElement || e.target instanceof HTMLTextAreaElement || e.target instanceof HTMLSelectElement) {
        return;
      }
      const code = e.code;
      const key = e.key.toLowerCase();
      const { pos, lat } = cursorWorldRef.current;

      if (e.ctrlKey && (code === "KeyQ" || code === "KeyW" || code === "KeyE" || code === "KeyR")) {
        e.preventDefault();
        const sk = code.slice(3) as "Q" | "W" | "E" | "R";
        sharedArenaRuntime.sendCommand({ cmd: "level_up", skill: sk });
        return;
      }
      if (code === "KeyP" || key === "p") {
        setPaused((p) => !p);
        return;
      }
      if (code === "KeyQ" || key === "q") {
        sharedArenaRuntime.sendCommand({ cmd: "cast_q", pos, lat });
      } else if (code === "KeyW" || key === "w") {
        sharedArenaRuntime.sendCommand({ cmd: "cast_w", pos, lat });
      } else if (code === "KeyE" || key === "e") {
        sharedArenaRuntime.sendCommand({ cmd: "cast_e", pos, lat });
      } else if (code === "KeyR" || key === "r") {
        sharedArenaRuntime.sendCommand({ cmd: "cast_r", pos, lat });
      } else if (code === "KeyA" || key === "a") {
        sharedArenaRuntime.sendCommand({ cmd: "attack_move", pos, lat });
      } else if (code === "KeyS" || key === "s") {
        sharedArenaRuntime.sendCommand({ cmd: "stop" });
      } else if (code === "KeyB" || key === "b") {
        sharedArenaRuntime.sendCommand({ cmd: "recall" });
      } else if (code === "KeyD" || code === "KeyF" || key === "d" || key === "f") {
        sharedArenaRuntime.sendCommand({ cmd: "summoner", pos, lat });
      } else if (code === "Digit4" || key === "4") {
        sharedArenaRuntime.sendCommand({ cmd: "ward", pos, lat });
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [running]);

  // Canvas 2D renderer
  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas || !packet) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    const { frame, live } = packet;
    const hu = frame.champs[live.human_side];
    const { minPos, maxPos } = getViewRange(cameraFollowRef.current, hu.pos);
    const scaleX = (CANVAS_W - 48) / Math.max(0.01, maxPos - minPos);

    // Background (Summoner's Rift stylized top lane)
    ctx.fillStyle = "#0f172a";
    ctx.fillRect(0, 0, CANVAS_W, CANVAS_H);

    // Lane grass / dirt strip
    const laneTop = worldToCanvas(minPos, -0.95, minPos, maxPos).y;
    const laneBot = worldToCanvas(minPos, 0.95, minPos, maxPos).y;
    ctx.fillStyle = "#1e293b";
    ctx.fillRect(24, laneTop, CANVAS_W - 48, laneBot - laneTop);

    // Center lane road
    const roadTop = worldToCanvas(minPos, -0.45, minPos, maxPos).y;
    const roadBot = worldToCanvas(minPos, 0.45, minPos, maxPos).y;
    ctx.fillStyle = "#263348";
    ctx.fillRect(24, roadTop, CANVAS_W - 48, roadBot - roadTop);

    // Center line (pos = 0.5)
    const centerPt = worldToCanvas(0.5, 0, minPos, maxPos);
    if (centerPt.x >= 24 && centerPt.x <= CANVAS_W - 24) {
      ctx.strokeStyle = "rgba(148, 163, 184, 0.25)";
      ctx.setLineDash([5, 5]);
      ctx.beginPath();
      ctx.moveTo(centerPt.x, laneTop);
      ctx.lineTo(centerPt.x, laneBot);
      ctx.stroke();
      ctx.setLineDash([]);
    }

    // Top-lane bushes
    for (const [pMin, pMax, lMin, lMax] of TOP_BUSHES) {
      const p1 = worldToCanvas(pMin, lMin, minPos, maxPos);
      const p2 = worldToCanvas(pMax, lMax, minPos, maxPos);
      ctx.fillStyle = "rgba(22, 163, 74, 0.35)";
      ctx.strokeStyle = "rgba(74, 222, 128, 0.5)";
      ctx.lineWidth = 1.2;
      ctx.fillRect(p1.x, p1.y, p2.x - p1.x, p2.y - p1.y);
      ctx.strokeRect(p1.x, p1.y, p2.x - p1.x, p2.y - p1.y);
    }

    // Turrets
    for (const t of frame.turrets) {
      if (t.hp <= 0) continue;
      const pt = worldToCanvas(t.pos, t.lat, minPos, maxPos);
      const rangePx = 0.065 * scaleX;
      ctx.beginPath();
      ctx.arc(pt.x, pt.y, rangePx, 0, Math.PI * 2);
      ctx.strokeStyle =
        t.side === live.human_side
          ? "rgba(59, 130, 246, 0.22)"
          : "rgba(244, 63, 94, 0.28)";
      ctx.lineWidth = 1.5;
      ctx.stroke();

      ctx.fillStyle = t.side === 0 ? "#2563eb" : "#e11d48";
      ctx.fillRect(pt.x - 11, pt.y - 11, 22, 22);
      ctx.strokeStyle = "#f8fafc";
      ctx.lineWidth = 1.5;
      ctx.strokeRect(pt.x - 11, pt.y - 11, 22, 22);

      // Turret HP bar
      const hpW = 36;
      ctx.fillStyle = "#020617";
      ctx.fillRect(pt.x - hpW / 2, pt.y - 20, hpW, 5);
      ctx.fillStyle = t.side === 0 ? "#60a5fa" : "#fb7185";
      ctx.fillRect(pt.x - hpW / 2, pt.y - 20, hpW * Math.max(0, t.hp / t.max_hp), 5);
    }

    // Wards
    for (const w of frame.wards ?? []) {
      const pt = worldToCanvas(w.pos, w.lat, minPos, maxPos);
      ctx.beginPath();
      ctx.arc(pt.x, pt.y, 5, 0, Math.PI * 2);
      ctx.fillStyle = "#facc15";
      ctx.fill();
    }

    // Minions
    for (const m of frame.minions) {
      const pt = worldToCanvas(m.pos, m.lat, minPos, maxPos);
      if (pt.x < 10 || pt.x > CANVAS_W - 10) continue;
      const isEnemy = m.side !== live.human_side;
      const lastHittable = isEnemy && m.hp <= hu.ad * 1.15;
      const radius = m.kind === "cannon" ? 7 : m.kind === "melee" ? 5.5 : 4.5;

      ctx.beginPath();
      ctx.arc(pt.x, pt.y, radius, 0, Math.PI * 2);
      ctx.fillStyle = m.side === 0 ? "#38bdf8" : "#fb7185";
      ctx.fill();
      if (lastHittable) {
        ctx.strokeStyle = "#fde047";
        ctx.lineWidth = 2;
        ctx.stroke();
      }

      // Minion HP bar
      const mw = 16;
      ctx.fillStyle = "rgba(2, 6, 23, 0.85)";
      ctx.fillRect(pt.x - mw / 2, pt.y - radius - 6, mw, 3);
      ctx.fillStyle = lastHittable ? "#fde047" : m.side === 0 ? "#7dd3fc" : "#fda4af";
      ctx.fillRect(pt.x - mw / 2, pt.y - radius - 6, mw * Math.max(0, m.hp / m.max_hp), 3);
    }

    // Champions
    for (const c of frame.champs) {
      if (c.dead) continue;
      if (c.side !== live.human_side && c.hidden) continue;
      const pt = worldToCanvas(c.pos, c.lat, minPos, maxPos);
      const isHuman = c.side === live.human_side;

      // AA range indicator for human
      if (isHuman) {
        ctx.beginPath();
        ctx.arc(pt.x, pt.y, c.aa_range * scaleX, 0, Math.PI * 2);
        ctx.strokeStyle = "rgba(147, 197, 253, 0.22)";
        ctx.lineWidth = 1;
        ctx.stroke();
      }

      // Garen E spin ring
      if (c.e_spin > 0) {
        ctx.beginPath();
        ctx.arc(pt.x, pt.y, 0.034 * scaleX, 0, Math.PI * 2);
        ctx.fillStyle = "rgba(250, 204, 21, 0.16)";
        ctx.fill();
        ctx.strokeStyle = "rgba(250, 204, 21, 0.8)";
        ctx.lineWidth = 2;
        ctx.stroke();
      }

      // Camille W (Tactical Sweep) 1.1s cone telegraph (inner + outer sweet spot)
      if (c.key === "Camille" && (c.w_cast ?? 0) > 0) {
        const facing = c.w_cast_facing ?? c.facing ?? 1;
        const dirAngle = facing >= 0 ? 0 : Math.PI;
        const halfCone = (35 * Math.PI) / 180;
        const outerR = 0.065 * scaleX;
        const innerR = outerR * 0.5;
        ctx.beginPath();
        ctx.moveTo(pt.x, pt.y);
        ctx.arc(pt.x, pt.y, outerR, dirAngle - halfCone, dirAngle + halfCone);
        ctx.closePath();
        ctx.fillStyle = "rgba(34, 211, 238, 0.22)";
        ctx.fill();
        ctx.strokeStyle = "rgba(34, 211, 238, 0.9)";
        ctx.lineWidth = 1.8;
        ctx.stroke();

        ctx.beginPath();
        ctx.moveTo(pt.x, pt.y);
        ctx.arc(pt.x, pt.y, innerR, dirAngle - halfCone, dirAngle + halfCone);
        ctx.closePath();
        ctx.fillStyle = "rgba(56, 189, 248, 0.14)";
        ctx.fill();
      }

      // Camille R (Hextech Ultimatum) hexagonal cage
      if (c.key === "Camille" && (c.r_zone ?? 0) > 0 && c.r_zone_pos !== undefined && c.r_zone_lat !== undefined) {
        const zPt = worldToCanvas(c.r_zone_pos, c.r_zone_lat, minPos, maxPos);
        const hexR = 0.045 * scaleX;
        ctx.beginPath();
        for (let k = 0; k < 6; k++) {
          const a = (Math.PI / 3) * k - Math.PI / 6;
          const hx = zPt.x + Math.cos(a) * hexR;
          const hy = zPt.y + Math.sin(a) * hexR;
          if (k === 0) ctx.moveTo(hx, hy);
          else ctx.lineTo(hx, hy);
        }
        ctx.closePath();
        ctx.fillStyle = "rgba(14, 165, 233, 0.14)";
        ctx.fill();
        ctx.strokeStyle = "rgba(56, 189, 248, 0.92)";
        ctx.lineWidth = 2.2;
        ctx.stroke();
      }

      // Camille E1 wall perch / Q2 ready / R untargetable aura
      if (c.key === "Camille") {
        if ((c.e_wall ?? 0) > 0) {
          ctx.beginPath();
          ctx.arc(pt.x, pt.y, 19, 0, Math.PI * 2);
          ctx.strokeStyle = "#38bdf8";
          ctx.lineWidth = 2;
          ctx.setLineDash([4, 3]);
          ctx.stroke();
          ctx.setLineDash([]);
        } else if ((c.q2_win ?? 0) > 0 || (c.q2_buff ?? 0) > 0) {
          const q2True = (c.q2_elapsed ?? 0) >= 1.5 || (c.q2_buff ?? 0) > 0;
          ctx.beginPath();
          ctx.arc(pt.x, pt.y, 18, 0, Math.PI * 2);
          ctx.strokeStyle = q2True ? "#67e8f9" : "#fbbf24";
          ctx.lineWidth = 2.2;
          ctx.stroke();
        }
        if ((c.r_untargetable ?? 0) > 0) {
          ctx.beginPath();
          ctx.arc(pt.x, pt.y, 22, 0, Math.PI * 2);
          ctx.strokeStyle = "#e0f2fe";
          ctx.lineWidth = 2.5;
          ctx.stroke();
        }
      }

      // Darius Q (Decimate) 0.75s outer-blade ring telegraph & Noxian Might aura
      if (c.key === "Darius") {
        if ((c.darius_q_cast ?? 0) > 0) {
          const outerR = 0.0385 * scaleX;
          const innerR = 0.020 * scaleX;
          ctx.beginPath();
          ctx.arc(pt.x, pt.y, outerR, 0, Math.PI * 2);
          ctx.fillStyle = "rgba(220, 38, 38, 0.18)";
          ctx.fill();
          ctx.strokeStyle = "rgba(248, 113, 113, 0.92)";
          ctx.lineWidth = 2;
          ctx.stroke();

          ctx.beginPath();
          ctx.arc(pt.x, pt.y, innerR, 0, Math.PI * 2);
          ctx.strokeStyle = "rgba(254, 202, 202, 0.55)";
          ctx.setLineDash([4, 3]);
          ctx.lineWidth = 1.2;
          ctx.stroke();
          ctx.setLineDash([]);
        }
        if ((c.darius_might ?? 0) > 0) {
          ctx.beginPath();
          ctx.arc(pt.x, pt.y, 19, 0, Math.PI * 2);
          ctx.strokeStyle = "#ef4444";
          ctx.lineWidth = 2.6;
          ctx.stroke();
        }
      }

      // Fiora W Riposte parry stance & R Victory Heal Zone
      if (c.key === "Fiora") {
        if ((c.fiora_r_heal_zone ?? 0) > 0 && c.fiora_r_heal_pos !== undefined) {
          const zp = worldToCanvas(c.fiora_r_heal_pos, c.fiora_r_heal_lat ?? 0, minPos, maxPos);
          const zr = 0.046 * scaleX;
          ctx.beginPath();
          ctx.arc(zp.x, zp.y, zr, 0, Math.PI * 2);
          ctx.fillStyle = "rgba(52, 211, 153, 0.16)";
          ctx.fill();
          ctx.strokeStyle = "rgba(52, 211, 153, 0.85)";
          ctx.lineWidth = 2;
          ctx.stroke();
        }
        if ((c.fiora_w_parry ?? 0) > 0) {
          ctx.beginPath();
          ctx.arc(pt.x, pt.y, 19, 0, Math.PI * 2);
          ctx.strokeStyle = "#fef08a";
          ctx.lineWidth = 3;
          ctx.stroke();
        }
      }

      // Sett Grit aura & W Haymaker cone + gold True Damage center strip
      if (c.key === "Sett") {
        const gritPct = (c.sett_max_grit ?? 0) > 0 ? Math.min(1, (c.sett_grit ?? 0) / (c.sett_max_grit ?? 1)) : 0;
        if (gritPct > 0.08) {
          ctx.beginPath();
          ctx.arc(pt.x, pt.y, 17, -Math.PI * 0.5, -Math.PI * 0.5 + Math.PI * 2 * gritPct);
          ctx.strokeStyle = gritPct >= 0.75 ? "#fef08a" : "#f59e0b";
          ctx.lineWidth = 3;
          ctx.stroke();
        }
        if ((c.sett_w_cast ?? 0) > 0) {
          const wAng = c.sett_w_facing ?? c.facing ?? 0;
          const wLen = 0.062 * scaleX;
          const wHalf = 0.026 * scaleX;
          const tHalf = 0.010 * scaleX;
          ctx.save();
          ctx.translate(pt.x, pt.y);
          ctx.rotate(wAng);
          ctx.fillStyle = "rgba(249, 115, 22, 0.25)";
          ctx.fillRect(0, -wHalf, wLen, wHalf * 2);
          ctx.fillStyle = "rgba(254, 240, 138, 0.62)";
          ctx.fillRect(0, -tHalf, wLen, tHalf * 2);
          ctx.restore();
        }
      }

      // Mordekaiser P Darkness Rise aura, Q telegraph, R Realm of Death arena
      if (c.key === "Mordekaiser") {
        if ((c.morde_r_rem ?? 0) > 0 && c.morde_r_cx !== undefined) {
          const rp = worldToCanvas(c.morde_r_cx, c.morde_r_clat ?? 0, minPos, maxPos);
          const rr = 0.085 * scaleX;
          ctx.beginPath();
          ctx.arc(rp.x, rp.y, rr, 0, Math.PI * 2);
          ctx.fillStyle = "rgba(15, 118, 110, 0.14)";
          ctx.fill();
          ctx.strokeStyle = "rgba(45, 212, 191, 0.85)";
          ctx.lineWidth = 2.5;
          ctx.stroke();
        }
        if ((c.morde_p_active ?? 0) > 0) {
          const pr = 0.036 * scaleX;
          ctx.beginPath();
          ctx.arc(pt.x, pt.y, pr, 0, Math.PI * 2);
          ctx.fillStyle = "rgba(20, 184, 166, 0.14)";
          ctx.fill();
          ctx.strokeStyle = "rgba(45, 212, 191, 0.78)";
          ctx.lineWidth = 2;
          ctx.stroke();
        }
        if ((c.morde_q_cast ?? 0) > 0) {
          const qAng = c.morde_q_facing ?? c.facing ?? 0;
          const qLen = 0.0625 * scaleX;
          const qHalf = 0.017 * scaleX;
          ctx.save();
          ctx.translate(pt.x, pt.y);
          ctx.rotate(qAng);
          ctx.fillStyle = "rgba(45, 212, 191, 0.34)";
          ctx.fillRect(0, -qHalf, qLen, qHalf * 2);
          ctx.restore();
        }
      }

      // Fiora Vital arc(s) on enemy champion
      const rVitals = c.fiora_r_vitals ?? 0;
      const pVitalDir = c.fiora_vital_dir ?? -1;
      if (rVitals > 0 || pVitalDir >= 0) {
        const dirs = [0, Math.PI * 0.5, Math.PI, -Math.PI * 0.5];
        for (let d = 0; d < 4; d++) {
          const active = rVitals > 0 ? Boolean(rVitals & (1 << d)) : d === pVitalDir;
          if (!active) continue;
          const ang = dirs[d];
          ctx.beginPath();
          ctx.arc(pt.x, pt.y, 21, ang - 0.65, ang + 0.65);
          ctx.strokeStyle = rVitals > 0 ? "#f43f5e" : (c.fiora_vital_armed === false ? "#94a3b8" : "#fbbf24");
          ctx.lineWidth = 4;
          ctx.stroke();
        }
      }

      // Recall / TP ring
      if (c.recall > 0 || c.tp > 0) {
        ctx.beginPath();
        ctx.arc(pt.x, pt.y, 20, 0, Math.PI * 2);
        ctx.strokeStyle = c.recall > 0 ? "#38bdf8" : "#c084fc";
        ctx.lineWidth = 2.5;
        ctx.stroke();
      }

      // Champion circle
      ctx.beginPath();
      ctx.arc(pt.x, pt.y, 13, 0, Math.PI * 2);
      ctx.fillStyle = c.side === 0 ? "#2563eb" : "#e11d48";
      ctx.fill();
      ctx.strokeStyle = isHuman ? "#fde047" : "#f8fafc";
      ctx.lineWidth = isHuman ? 2.6 : 1.8;
      ctx.stroke();

      // Label
      ctx.fillStyle = "#ffffff";
      ctx.font = "bold 10px sans-serif";
      ctx.textAlign = "center";
      ctx.fillText(c.key.slice(0, 3).toUpperCase(), pt.x, pt.y + 3.5);

      // HP & Shield bar
      const bw = 48;
      const bx = pt.x - bw / 2;
      const by = pt.y - 25;
      ctx.fillStyle = "#020617";
      ctx.fillRect(bx, by, bw, 7);
      const hpFrac = Math.max(0, Math.min(1, c.hp / Math.max(1, c.max_hp)));
      ctx.fillStyle = isHuman ? "#22c55e" : "#f43f5e";
      ctx.fillRect(bx, by, bw * hpFrac, 7);
      if (c.shield > 0) {
        const shFrac = Math.min(1, c.shield / Math.max(1, c.max_hp));
        ctx.fillStyle =
          c.p_shield_type === "physical"
            ? "#fb923c"
            : c.p_shield_type === "magic"
              ? "#c084fc"
              : "#e2e8f0";
        ctx.fillRect(bx + bw * hpFrac, by, bw * Math.min(1 - hpFrac, shFrac), 7);
      }

      // Level badge
      ctx.fillStyle = "#0f172a";
      ctx.fillRect(bx - 15, by - 2, 13, 11);
      ctx.fillStyle = "#f8fafc";
      ctx.font = "bold 9px sans-serif";
      ctx.fillText(String(c.lvl), bx - 8.5, by + 6.5);

      // Hemorrhage bleed stacks indicator (1..5 crimson pips)
      if ((c.bleed_stacks ?? 0) > 0) {
        const stacks = Math.min(5, c.bleed_stacks ?? 0);
        ctx.fillStyle = stacks >= 5 ? "#ef4444" : "#f87171";
        ctx.font = "bold 9px sans-serif";
        ctx.fillText(`BLEED x${stacks}`, pt.x, by - 4);
      }
    }
  }, [packet, cameraFollow]);

  function handleCanvasPointer(
    e: React.MouseEvent<HTMLCanvasElement>,
    isRightClick: boolean
  ) {
    if (!running || !packet || !canvasRef.current) return;
    const rect = canvasRef.current.getBoundingClientRect();
    const cx = ((e.clientX - rect.left) / rect.width) * CANVAS_W;
    const cy = ((e.clientY - rect.top) / rect.height) * CANVAS_H;

    const hu = packet.frame.champs[packet.live.human_side];
    const { minPos, maxPos } = getViewRange(cameraFollow, hu.pos);
    const w = canvasToWorld(cx, cy, minPos, maxPos);
    cursorWorldRef.current = w;

    if (!isRightClick) {
      sharedArenaRuntime.sendCommand({ cmd: "attack_move", pos: w.pos, lat: w.lat });
      return;
    }

    // Check if right-clicked near enemy champion
    const opp = packet.frame.champs[packet.live.ai_side];
    if (!opp.dead && !opp.hidden) {
      const opPt = worldToCanvas(opp.pos, opp.lat, minPos, maxPos);
      if (Math.hypot(cx - opPt.x, cy - opPt.y) <= 22) {
        sharedArenaRuntime.sendCommand({ cmd: "attack_champ" });
        return;
      }
    }

    // Check if right-clicked near enemy minion
    let bestMinion: number | null = null;
    let bestDist = 18;
    for (const m of packet.frame.minions) {
      if (m.side === packet.live.human_side) continue;
      const mPt = worldToCanvas(m.pos, m.lat, minPos, maxPos);
      const d = Math.hypot(cx - mPt.x, cy - mPt.y);
      if (d < bestDist) {
        bestDist = d;
        bestMinion = m.uid;
      }
    }
    if (bestMinion !== null) {
      sharedArenaRuntime.sendCommand({ cmd: "attack_minion", uid: bestMinion });
      return;
    }

    // Otherwise move
    sharedArenaRuntime.sendCommand({ cmd: "move", pos: w.pos, lat: w.lat });
  }

  function handleCanvasMouseMove(e: React.MouseEvent<HTMLCanvasElement>) {
    if (!packet || !canvasRef.current) return;
    const rect = canvasRef.current.getBoundingClientRect();
    const cx = ((e.clientX - rect.left) / rect.width) * CANVAS_W;
    const cy = ((e.clientY - rect.top) / rect.height) * CANVAS_H;
    const hu = packet.frame.champs[packet.live.human_side];
    const { minPos, maxPos } = getViewRange(cameraFollow, hu.pos);
    cursorWorldRef.current = canvasToWorld(cx, cy, minPos, maxPos);
  }

  const hu = packet ? packet.frame.champs[packet.live.human_side] : null;
  const opp = packet ? packet.frame.champs[packet.live.ai_side] : null;
  const drill = packet?.drill;

  return (
    <div className="space-y-4">
      {/* Match Setup Bar */}
      <section className="rounded-2xl border border-slate-200 bg-white p-4 shadow-2xs">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div className="flex flex-wrap items-end gap-3">
            <div>
              <label className="block text-[11px] font-semibold text-slate-500">
                あなたのチャンピオン
              </label>
              <select
                value={humanChamp}
                onChange={(e) => setHumanChamp(e.target.value)}
                disabled={starting}
                className="mt-1 rounded-xl border border-slate-200 bg-white px-3 py-1.5 text-xs font-semibold text-slate-800"
              >
                {CHAMPS.map((c) => (
                  <option key={c} value={c}>
                    {c}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label className="block text-[11px] font-semibold text-slate-500">
                対戦 AI
              </label>
              <select
                value={aiChamp}
                onChange={(e) => setAiChamp(e.target.value)}
                disabled={starting}
                className="mt-1 rounded-xl border border-slate-200 bg-white px-3 py-1.5 text-xs font-semibold text-slate-800"
              >
                {CHAMPS.map((c) => (
                  <option key={c} value={c}>
                    {c}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label className="block text-[11px] font-semibold text-slate-500">
                AI 強さ
              </label>
              <select
                value={aiMode}
                onChange={(e) => setAiMode(e.target.value as "ppo" | "scripted")}
                disabled={starting}
                className="mt-1 rounded-xl border border-slate-200 bg-white px-3 py-1.5 text-xs font-semibold text-slate-800"
              >
                <option value="ppo">学習済み PPO AI（推奨）</option>
                <option value="scripted">Scripted AI（標準）</option>
              </select>
            </div>

            <div>
              <label className="block text-[11px] font-semibold text-slate-500">
                サイド
              </label>
              <select
                value={humanSide}
                onChange={(e) => setHumanSide(Number(e.target.value) as 0 | 1)}
                disabled={starting}
                className="mt-1 rounded-xl border border-slate-200 bg-white px-3 py-1.5 text-xs font-semibold text-slate-800"
              >
                <option value={0}>Blue（左側）</option>
                <option value={1}>Red（右側）</option>
              </select>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              disabled={starting}
              onClick={handleStartMatch}
              className="inline-flex items-center gap-1.5 rounded-xl bg-blue-600 px-4 py-2 text-xs font-semibold text-white shadow-xs transition hover:bg-blue-700 disabled:opacity-50"
            >
              <Swords className="h-3.5 w-3.5" />
              {starting
                ? "起動中..."
                : running
                  ? "新しい試合を開始"
                  : "ブラウザで対戦を開始"}
            </button>

            {packet && (
              <button
                type="button"
                onClick={handleFinishAndReview}
                className="inline-flex items-center gap-1.5 rounded-xl border border-emerald-200 bg-emerald-50 px-3.5 py-2 text-xs font-semibold text-emerald-800 hover:bg-emerald-100"
              >
                <Flag className="h-3.5 w-3.5" />
                終了して AI 振り返りを見る
              </button>
            )}
          </div>
        </div>

        {aiMode === "ppo" &&
          manifest &&
          !manifest.models.some((m) => m.champion.toLowerCase() === aiChamp.toLowerCase()) && (
            <div className="mt-2 text-[11px] text-amber-700">
              ※ {aiChamp} は PPO モデル未学習のため、対戦時は自動的に Scripted AI（標準）で動作します。
            </div>
          )}

        {statusMsg && (
          <div className="mt-3 rounded-xl border border-blue-200 bg-blue-50 px-3.5 py-2 text-xs text-blue-800">
            {statusMsg}
          </div>
        )}

        {errorMsg && (
          <div className="mt-3 rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-2 text-xs text-rose-700">
            {errorMsg}
          </div>
        )}
      </section>

      {/* Drill Mode Banner */}
      {drill?.active && (
        <section
          className={`rounded-2xl border p-4 ${
            drill.finished
              ? drill.improved
                ? "border-emerald-300 bg-emerald-50"
                : "border-amber-300 bg-amber-50"
              : "border-blue-300 bg-blue-50"
          }`}
        >
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="space-y-0.5">
              <div className="flex items-center gap-2 text-sm font-bold text-slate-900">
                {drill.finished ? (
                  <CheckCircle2 className="h-4 w-4 text-emerald-600" />
                ) : (
                  <Sparkles className="h-4 w-4 text-blue-600" />
                )}
                悪手リトライドリル（{formatMatchTime(drill.targetT ?? 0)} 付近のやり直し）
              </div>
              {drill.finished ? (
                <p className="text-xs text-slate-700">
                  前回の評価値変化: <strong className="text-rose-700">-{drill.origDrop?.toFixed(2)}</strong> →{" "}
                  今回の変化:{" "}
                  <strong
                    className={
                      (drill.valueDelta ?? 0) >= 0 ? "text-emerald-700" : "text-amber-800"
                    }
                  >
                    {(drill.valueDelta ?? 0) >= 0
                      ? `+${drill.valueDelta?.toFixed(2)}`
                      : drill.valueDelta?.toFixed(2)}
                  </strong>{" "}
                  （{drill.improved ? "改善成功！" : "もう少し引き際や位置取りを意識して再挑戦してみましょう"}）
                </p>
              ) : (
                <p className="text-xs text-blue-900">
                  残り <strong>{drill.remainingSec?.toFixed(1)} 秒</strong> — AI の推奨手を意識してこの局面を乗り切りましょう！
                </p>
              )}
            </div>

            {drill.finished && (
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => {
                    const res = sharedArenaRuntime.startDrillAt(
                      drill.targetT ?? 120,
                      drill.origDrop ?? 0.4,
                      15
                    );
                    if (res.ok && res.packet) {
                      setPacket(res.packet);
                      setPaused(false);
                      setRunning(true);
                    }
                  }}
                  className="inline-flex items-center gap-1.5 rounded-xl bg-blue-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-blue-700"
                >
                  <RotateCcw className="h-3.5 w-3.5" />
                  もう一度やり直す
                </button>
              </div>
            )}
          </div>
        </section>
      )}

      {/* Arena Canvas & Live HUD */}
      {packet && hu && opp ? (
        <section className="overflow-hidden rounded-2xl border border-slate-200 bg-slate-950 shadow-sm">
          {/* Top Scoreboard */}
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 bg-slate-900 px-4 py-2 text-xs text-slate-100">
            <div className="flex items-center gap-4">
              <span className="font-bold text-blue-400">
                {hu.key} Lv{hu.lvl} · {hu.cs} CS · {hu.kills}/{hu.deaths}
              </span>
              <span className="rounded-md bg-slate-800 px-2 py-0.5 font-mono text-xs font-bold text-white">
                {formatMatchTime(packet.frame.t)}
              </span>
              <span className="font-bold text-rose-400">
                {opp.key} Lv{opp.lvl} · {opp.cs} CS · {opp.kills}/{opp.deaths}
              </span>
            </div>

            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => setCameraFollow((f) => !f)}
                className="rounded-lg border border-slate-700 bg-slate-800 px-2.5 py-1 text-[11px] font-medium text-slate-200 hover:bg-slate-700"
              >
                カメラ: {cameraFollow ? "追従" : "全体"}
              </button>
              <button
                type="button"
                onClick={() => setSpeed((s) => (s === 1 ? 1.5 : 1))}
                className="rounded-lg border border-slate-700 bg-slate-800 px-2.5 py-1 text-[11px] font-medium text-slate-200 hover:bg-slate-700"
              >
                速度: {speed}x
              </button>
              <button
                type="button"
                onClick={() => setPaused((p) => !p)}
                className="inline-flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-800 px-2.5 py-1 text-[11px] font-medium text-slate-200 hover:bg-slate-700"
              >
                {paused ? <Play className="h-3 w-3" /> : <Pause className="h-3 w-3" />}
                {paused ? "再開" : "一時停止"}
              </button>
            </div>
          </div>

          {/* 2D Canvas */}
          <div className="relative select-none">
            <canvas
              ref={canvasRef}
              width={CANVAS_W}
              height={CANVAS_H}
              onContextMenu={(e) => {
                e.preventDefault();
                handleCanvasPointer(e, true);
              }}
              onClick={(e) => handleCanvasPointer(e, false)}
              onMouseMove={handleCanvasMouseMove}
              className="block w-full cursor-crosshair"
            />
          </div>

          {/* Bottom Ability & Shop HUD */}
          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-800 bg-slate-900 px-4 py-2.5 text-xs text-slate-200">
            <div className="flex flex-wrap items-center gap-1.5">
              {(["Q", "W", "E", "R"] as const).map((sk, idx) => {
                const cd = [hu.q_cd, hu.w_cd, hu.e_cd, hu.r_cd][idx];
                const rank = hu.ranks[idx];
                const canLvl = packet.live.can_level[sk];
                return (
                  <div key={sk} className="flex flex-col items-center gap-0.5">
                    {canLvl && (
                      <button
                        type="button"
                        onClick={() =>
                          sharedArenaRuntime.sendCommand({ cmd: "level_up", skill: sk })
                        }
                        className="rounded bg-amber-500 px-1.5 py-0.5 text-[10px] font-bold text-slate-950 hover:bg-amber-400"
                      >
                        +{sk}
                      </button>
                    )}
                    <button
                      type="button"
                      disabled={rank === 0 || cd > 0}
                      onClick={() =>
                        sharedArenaRuntime.sendCommand({
                          cmd: `cast_${sk.toLowerCase()}`,
                          pos: cursorWorldRef.current.pos,
                          lat: cursorWorldRef.current.lat,
                        })
                      }
                      className={`h-9 w-11 rounded-lg border text-center font-bold transition ${
                        rank === 0
                          ? "border-slate-700 bg-slate-800/50 text-slate-500"
                          : cd > 0
                            ? "border-slate-700 bg-slate-800 text-amber-300"
                            : "border-blue-500/60 bg-blue-950 text-blue-200 hover:bg-blue-900"
                      }`}
                    >
                      <div>{cd > 0 ? cd.toFixed(1) : sk}</div>
                      <div className="text-[9px] font-normal text-slate-400">Lv{rank}</div>
                    </button>
                  </div>
                );
              })}

              <button
                type="button"
                onClick={() => sharedArenaRuntime.sendCommand({ cmd: "recall" })}
                className="ml-2 rounded-lg border border-sky-500/40 bg-slate-800 px-2.5 py-2 text-[11px] font-semibold text-sky-300 hover:bg-slate-700"
              >
                B: リコール
              </button>
              <button
                type="button"
                disabled={hu.tp_cd > 0}
                onClick={() =>
                  sharedArenaRuntime.sendCommand({
                    cmd: "summoner",
                    pos: cursorWorldRef.current.pos,
                    lat: cursorWorldRef.current.lat,
                  })
                }
                className="inline-flex items-center gap-1 rounded-lg border border-purple-500/40 bg-slate-800 px-2.5 py-2 text-[11px] font-semibold text-purple-300 hover:bg-slate-700 disabled:opacity-40"
              >
                <Zap className="h-3 w-3" />
                D: TP {hu.tp_cd > 0 ? `(${Math.ceil(hu.tp_cd)}s)` : ""}
              </button>
              <button
                type="button"
                disabled={hu.ward_cd > 0}
                onClick={() =>
                  sharedArenaRuntime.sendCommand({
                    cmd: "ward",
                    pos: cursorWorldRef.current.pos,
                    lat: cursorWorldRef.current.lat,
                  })
                }
                className="inline-flex items-center gap-1 rounded-lg border border-amber-500/40 bg-slate-800 px-2.5 py-2 text-[11px] font-semibold text-amber-300 hover:bg-slate-700 disabled:opacity-40"
              >
                <Eye className="h-3 w-3" />
                4: ワード
              </button>
            </div>

            {/* Shop Controls */}
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-amber-300">
                <ShoppingBag className="h-3.5 w-3.5" />
                {hu.cur_gold}G
              </span>
              {packet.live.can_shop ? (
                (
                  [
                    ["offense", "攻撃"],
                    ["armor", "AR"],
                    ["mr", "MR"],
                    ["antiheal", "重傷"],
                  ] as const
                ).map(([branch, label]) => (
                  <button
                    key={branch}
                    type="button"
                    onClick={() =>
                      sharedArenaRuntime.sendCommand({ cmd: "shop", branch })
                    }
                    className="inline-flex items-center gap-1 rounded-lg border border-amber-400/50 bg-amber-950/60 px-2 py-1 text-[11px] font-semibold text-amber-200 hover:bg-amber-900"
                  >
                    <Shield className="h-3 w-3" />
                    {label}
                  </button>
                ))
              ) : (
                <span className="text-[11px] text-slate-400">
                  ※リコール/デス時に購入可
                </span>
              )}
            </div>
          </div>

          <div className="border-t border-slate-800 bg-slate-950 px-4 py-1.5 text-[11px] text-slate-400">
            操作: 右クリック=移動/攻撃 · 左クリック/A=アタックムーブ · Q/W/E/R=スキル（カーソル方向） · Ctrl+Q/W/E/R=スキル上げ · B=リコール · D=TP · 4=ワード · P=一時停止（日本語IME対応 / 金枠ミニオン=ラストヒット圏内）
          </div>
        </section>
      ) : (
        <section className="rounded-2xl border border-dashed border-slate-300 bg-white p-8 text-center">
          <Swords className="mx-auto h-8 w-8 text-blue-600" />
          <h3 className="mt-2 text-sm font-bold text-slate-900">
            ブラウザ完結 1v1 トップレーン練習アリーナ
          </h3>
          <p className="mx-auto mt-1 max-w-lg text-xs leading-relaxed text-slate-500">
            上の「ブラウザで対戦を開始」を押すと、Pyodide 上で 1v1 シミュレータが起動し、学習済み PPO モデルとサーバーなしでリアルタイム対戦できます。試合終了後は自動で「振り返り・悪手分析」へ切り替わり、損をした場面から 15 秒間だけやり直すドリル練習も可能です。
          </p>
        </section>
      )}
    </div>
  );
}
