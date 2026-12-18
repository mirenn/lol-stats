import type { AssetsJson, Role } from "../types/stats";
import { ALL_ROLES, scoreChampionMatch } from "./search";

export type VisionModelId =
  | "gemini-4-hydrogen"
  | "gemini-4-neon"
  | "gemini-3.5-flash-lite";
export type KeyStorageMode = "session" | "local";

export interface VisionSettings {
  model: VisionModelId;
  storageMode: KeyStorageMode;
  dailyLimit: number;
  monthlyLimit: number;
  autoExpireDays: number;
}

export interface VisionUsageSnapshot {
  dayKey: string;
  dailyCount: number;
  dailyLimit: number;
  monthKey: string;
  monthlyCount: number;
  monthlyLimit: number;
  lastRequestAt: number;
}

export interface CompressedScreenshot {
  base64Data: string;
  mimeType: "image/jpeg";
  previewDataUrl: string;
  signature: string;
}

export interface ParsedDraftScreenshot {
  myRole: Role | null;
  allyIds: number[];
  enemyIds: number[];
  banIds: number[];
  unresolvedNames: string[];
  note: string;
  fromCache: boolean;
}

export type VisionGuardErrorCode =
  | "MISSING_KEY"
  | "INVALID_IMAGE"
  | "COOLDOWN"
  | "DAILY_LIMIT"
  | "MONTHLY_LIMIT"
  | "QUOTA_429"
  | "AUTH_ERROR"
  | "API_ERROR"
  | "PARSE_ERROR";

export class VisionGuardError extends Error {
  readonly code: VisionGuardErrorCode;

  constructor(code: VisionGuardErrorCode, message: string) {
    super(message);
    this.name = "VisionGuardError";
    this.code = code;
  }
}

const SETTINGS_STORAGE_KEY = "lol_stats_vision_settings_v1";
const KEY_LOCAL_STORAGE_KEY = "lol_stats_gemini_key_local_v1";
const KEY_SESSION_STORAGE_KEY = "lol_stats_gemini_key_session_v1";
const USAGE_STORAGE_KEY = "lol_stats_vision_usage_v1";

const MAX_IMAGE_BYTES = 20 * 1024 * 1024;
const MAX_DIMENSION_PX = 1280;
const JPEG_QUALITY = 0.82;
const COOLDOWN_MS = 3000;

export const DEFAULT_VISION_SETTINGS: VisionSettings = {
  model: "gemini-4-hydrogen",
  storageMode: "local",
  dailyLimit: 15,
  monthlyLimit: 150,
  autoExpireDays: 30,
};

interface StoredUsageRecord {
  dayKey: string;
  dailyCount: number;
  monthKey: string;
  monthlyCount: number;
  lastRequestAt: number;
}

interface StoredLocalKey {
  key: string;
  savedAt: number;
}

let lastAnalyzedCache: {
  signature: string;
  result: ParsedDraftScreenshot;
} | null = null;

function getLocalCalendarKeys(now = new Date()): { dayKey: string; monthKey: string } {
  const year = String(now.getFullYear());
  const month = String(now.getMonth() + 1).padStart(2, "0");
  const day = String(now.getDate()).padStart(2, "0");
  return {
    dayKey: `${year}-${month}-${day}`,
    monthKey: `${year}-${month}`,
  };
}

export function loadVisionSettings(): VisionSettings {
  try {
    const raw = window.localStorage.getItem(SETTINGS_STORAGE_KEY);
    if (!raw) return { ...DEFAULT_VISION_SETTINGS };
    const parsed = JSON.parse(raw) as Partial<VisionSettings>;
    const model: VisionModelId =
      parsed.model === "gemini-4-neon" ||
      parsed.model === "gemini-3.5-flash-lite" ||
      parsed.model === "gemini-4-hydrogen"
        ? parsed.model
        : "gemini-4-hydrogen";
    const storageMode: KeyStorageMode =
      parsed.storageMode === "session" ? "session" : "local";
    const dailyLimit =
      typeof parsed.dailyLimit === "number" && parsed.dailyLimit >= 1 && parsed.dailyLimit <= 200
        ? Math.floor(parsed.dailyLimit)
        : DEFAULT_VISION_SETTINGS.dailyLimit;
    const monthlyLimit =
      typeof parsed.monthlyLimit === "number" &&
      parsed.monthlyLimit >= 1 &&
      parsed.monthlyLimit <= 2000
        ? Math.floor(parsed.monthlyLimit)
        : DEFAULT_VISION_SETTINGS.monthlyLimit;
    const autoExpireDays =
      typeof parsed.autoExpireDays === "number" &&
      parsed.autoExpireDays >= 0 &&
      parsed.autoExpireDays <= 365
        ? Math.floor(parsed.autoExpireDays)
        : DEFAULT_VISION_SETTINGS.autoExpireDays;
    return { model, storageMode, dailyLimit, monthlyLimit, autoExpireDays };
  } catch {
    return { ...DEFAULT_VISION_SETTINGS };
  }
}

export function saveVisionSettings(settings: VisionSettings): void {
  try {
    window.localStorage.setItem(SETTINGS_STORAGE_KEY, JSON.stringify(settings));
  } catch {
    // Ignore storage quota errors in restricted browsing modes
  }
}

export function loadVisionApiKey(settings: VisionSettings): string {
  try {
    if (settings.storageMode === "session") {
      return (window.sessionStorage.getItem(KEY_SESSION_STORAGE_KEY) ?? "").trim();
    }
    const raw = window.localStorage.getItem(KEY_LOCAL_STORAGE_KEY);
    if (!raw) {
      // Fallback if user temporarily saved in session before toggling
      return (window.sessionStorage.getItem(KEY_SESSION_STORAGE_KEY) ?? "").trim();
    }
    const parsed = JSON.parse(raw) as Partial<StoredLocalKey>;
    const key = typeof parsed.key === "string" ? parsed.key.trim() : "";
    const savedAt = typeof parsed.savedAt === "number" ? parsed.savedAt : 0;
    if (!key) return "";
    if (
      settings.autoExpireDays > 0 &&
      savedAt > 0 &&
      Date.now() - savedAt > settings.autoExpireDays * 86_400_000
    ) {
      window.localStorage.removeItem(KEY_LOCAL_STORAGE_KEY);
      return "";
    }
    return key;
  } catch {
    return "";
  }
}

export function saveVisionApiKey(apiKey: string, settings: VisionSettings): void {
  const trimmed = apiKey.trim();
  if (!trimmed) {
    clearVisionApiKey();
    return;
  }
  try {
    if (settings.storageMode === "session") {
      window.sessionStorage.setItem(KEY_SESSION_STORAGE_KEY, trimmed);
      window.localStorage.removeItem(KEY_LOCAL_STORAGE_KEY);
    } else {
      const payload: StoredLocalKey = { key: trimmed, savedAt: Date.now() };
      window.localStorage.setItem(KEY_LOCAL_STORAGE_KEY, JSON.stringify(payload));
      window.sessionStorage.removeItem(KEY_SESSION_STORAGE_KEY);
    }
  } catch {
    // Ignore storage quota errors
  }
}

export function clearVisionApiKey(): void {
  try {
    window.localStorage.removeItem(KEY_LOCAL_STORAGE_KEY);
  } catch {
    // Ignore
  }
  try {
    window.sessionStorage.removeItem(KEY_SESSION_STORAGE_KEY);
  } catch {
    // Ignore
  }
}

function readNormalizedUsage(): StoredUsageRecord {
  const { dayKey, monthKey } = getLocalCalendarKeys();
  try {
    const raw = window.localStorage.getItem(USAGE_STORAGE_KEY);
    if (!raw) {
      return { dayKey, dailyCount: 0, monthKey, monthlyCount: 0, lastRequestAt: 0 };
    }
    const parsed = JSON.parse(raw) as Partial<StoredUsageRecord>;
    const sameDay = parsed.dayKey === dayKey;
    const sameMonth = parsed.monthKey === monthKey;
    return {
      dayKey,
      dailyCount: sameDay && typeof parsed.dailyCount === "number" ? parsed.dailyCount : 0,
      monthKey,
      monthlyCount:
        sameMonth && typeof parsed.monthlyCount === "number" ? parsed.monthlyCount : 0,
      lastRequestAt: typeof parsed.lastRequestAt === "number" ? parsed.lastRequestAt : 0,
    };
  } catch {
    return { dayKey, dailyCount: 0, monthKey, monthlyCount: 0, lastRequestAt: 0 };
  }
}

function writeUsage(record: StoredUsageRecord): void {
  try {
    window.localStorage.setItem(USAGE_STORAGE_KEY, JSON.stringify(record));
  } catch {
    // Ignore
  }
}

export function getVisionUsageSnapshot(settings: VisionSettings): VisionUsageSnapshot {
  const usage = readNormalizedUsage();
  return {
    dayKey: usage.dayKey,
    dailyCount: usage.dailyCount,
    dailyLimit: settings.dailyLimit,
    monthKey: usage.monthKey,
    monthlyCount: usage.monthlyCount,
    monthlyLimit: settings.monthlyLimit,
    lastRequestAt: usage.lastRequestAt,
  };
}

function loadImageElement(objectUrl: string): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.onload = () => resolve(img);
    img.onerror = () => reject(new VisionGuardError("INVALID_IMAGE", "画像を読み込めませんでした。"));
    img.src = objectUrl;
  });
}

function hashString(input: string): string {
  let hash = 2166136261;
  for (let i = 0; i < input.length; i++) {
    hash ^= input.charCodeAt(i);
    hash = Math.imul(hash, 16777619);
  }
  return `${input.length}:${(hash >>> 0).toString(16)}`;
}

export async function compressScreenshotForVision(
  blob: Blob
): Promise<CompressedScreenshot> {
  if (!blob.type.startsWith("image/")) {
    throw new VisionGuardError(
      "INVALID_IMAGE",
      "画像ファイル（PNG / JPEG / WebP など）を指定してください。"
    );
  }
  if (blob.size > MAX_IMAGE_BYTES) {
    throw new VisionGuardError(
      "INVALID_IMAGE",
      "画像サイズが大きすぎます（20MB以下にしてください）。"
    );
  }

  const objectUrl = URL.createObjectURL(blob);
  try {
    const img = await loadImageElement(objectUrl);
    const naturalW = img.naturalWidth || img.width;
    const naturalH = img.naturalHeight || img.height;
    if (naturalW <= 0 || naturalH <= 0) {
      throw new VisionGuardError("INVALID_IMAGE", "画像の縦横サイズを取得できませんでした。");
    }

    const scale = Math.min(1, MAX_DIMENSION_PX / Math.max(naturalW, naturalH));
    const width = Math.max(1, Math.round(naturalW * scale));
    const height = Math.max(1, Math.round(naturalH * scale));

    const canvas = document.createElement("canvas");
    canvas.width = width;
    canvas.height = height;
    const ctx = canvas.getContext("2d");
    if (!ctx) {
      throw new VisionGuardError("INVALID_IMAGE", "画像圧縮用の Canvas 初期化に失敗しました。");
    }
    ctx.drawImage(img, 0, 0, width, height);

    const previewDataUrl = canvas.toDataURL("image/jpeg", JPEG_QUALITY);
    const commaIdx = previewDataUrl.indexOf(",");
    if (commaIdx < 0) {
      throw new VisionGuardError("INVALID_IMAGE", "画像の JPEG 変換に失敗しました。");
    }
    const base64Data = previewDataUrl.slice(commaIdx + 1);
    return {
      base64Data,
      mimeType: "image/jpeg",
      previewDataUrl,
      signature: hashString(base64Data),
    };
  } finally {
    URL.revokeObjectURL(objectUrl);
  }
}

function normalizeRole(raw: unknown): Role | null {
  if (typeof raw !== "string") return null;
  const upper = raw.trim().toUpperCase();
  if (ALL_ROLES.includes(upper as Role)) {
    return upper as Role;
  }
  const map: Record<string, Role> = {
    JG: "JUNGLE",
    JUNG: "JUNGLE",
    MID: "MIDDLE",
    BOT: "BOTTOM",
    ADC: "BOTTOM",
    SUP: "UTILITY",
    SUPPORT: "UTILITY",
    トップ: "TOP",
    ジャングル: "JUNGLE",
    ミッド: "MIDDLE",
    ボット: "BOTTOM",
    サポート: "UTILITY",
  };
  return map[upper] ?? map[raw.trim()] ?? null;
}

function resolveChampionId(rawName: string, assets: AssetsJson): number | null {
  const trimmed = rawName.trim();
  if (!trimmed) return null;

  const lower = trimmed.toLowerCase();
  const compact = lower.replace(/[\s'’.\-・＝=]/g, "");

  for (const [idStr, champ] of Object.entries(assets.champions)) {
    if (
      champ.key.toLowerCase() === lower ||
      champ.name.toLowerCase() === lower ||
      champ.key.toLowerCase().replace(/[\s'’.\-]/g, "") === compact ||
      champ.name.toLowerCase().replace(/[\s'’.\-・＝=]/g, "") === compact
    ) {
      return Number(idStr);
    }
  }

  let bestId: number | null = null;
  let bestScore = 0;
  for (const [idStr, champ] of Object.entries(assets.champions)) {
    const score = scoreChampionMatch(trimmed, champ.name, champ.key);
    if (score >= 75 && score > bestScore) {
      bestScore = score;
      bestId = Number(idStr);
    }
  }
  return bestId;
}

function buildCompactCatalog(assets: AssetsJson): string {
  return Object.values(assets.champions)
    .map((c) => `${c.key}(${c.name})`)
    .sort()
    .join(", ");
}

function extractResponseText(payload: unknown): string {
  if (!payload || typeof payload !== "object") return "";
  const candidates = (payload as { candidates?: unknown[] }).candidates;
  if (!Array.isArray(candidates) || candidates.length === 0) return "";
  const first = candidates[0] as { content?: { parts?: Array<{ text?: string }> } };
  const parts = first?.content?.parts;
  if (!Array.isArray(parts)) return "";
  return parts
    .map((p) => (typeof p?.text === "string" ? p.text : ""))
    .join("")
    .trim();
}

function parseJsonResponse(text: string): {
  myRole?: unknown;
  allies?: unknown;
  enemies?: unknown;
  bans?: unknown;
  note?: unknown;
} {
  const cleaned = text
    .replace(/^```json\s*/i, "")
    .replace(/^```\s*/i, "")
    .replace(/\s*```$/, "")
    .trim();
  return JSON.parse(cleaned) as {
    myRole?: unknown;
    allies?: unknown;
    enemies?: unknown;
    bans?: unknown;
    note?: unknown;
  };
}

export async function analyzeDraftScreenshot(params: {
  compressed: CompressedScreenshot;
  assets: AssetsJson;
  settings: VisionSettings;
  apiKey: string;
}): Promise<ParsedDraftScreenshot> {
  const { compressed, assets, settings, apiKey } = params;
  const trimmedKey = apiKey.trim();
  if (!trimmedKey) {
    throw new VisionGuardError(
      "MISSING_KEY",
      "Gemini API キーが未設定です。下の設定パネルから API キーを登録してください。"
    );
  }

  if (lastAnalyzedCache && lastAnalyzedCache.signature === compressed.signature) {
    return {
      ...lastAnalyzedCache.result,
      fromCache: true,
    };
  }

  const usage = readNormalizedUsage();
  const now = Date.now();
  if (usage.lastRequestAt > 0 && now - usage.lastRequestAt < COOLDOWN_MS) {
    throw new VisionGuardError(
      "COOLDOWN",
      "連続送信を防ぐため数秒待ってからもう一度お試しください。"
    );
  }
  if (usage.dailyCount >= settings.dailyLimit) {
    throw new VisionGuardError(
      "DAILY_LIMIT",
      `本日の自動停止ガード上限（${settings.dailyLimit}回/日）に達したため解析を停止しました。課金やクォータ消費を防ぐブロックです。`
    );
  }
  if (usage.monthlyCount >= settings.monthlyLimit) {
    throw new VisionGuardError(
      "MONTHLY_LIMIT",
      `今月の自動停止ガード上限（${settings.monthlyLimit}回/月）に達したため解析を停止しました。設定変更までリクエストは送信されません。`
    );
  }

  // Record usage BEFORE calling the network and do not retry automatically on error.
  writeUsage({
    dayKey: usage.dayKey,
    dailyCount: usage.dailyCount + 1,
    monthKey: usage.monthKey,
    monthlyCount: usage.monthlyCount + 1,
    lastRequestAt: now,
  });

  const catalog = buildCompactCatalog(assets);
  const prompt = [
    "You are analyzing a League of Legends Champion Select (Ban/Pick) screenshot.",
    "Identify locked-in or clearly shown champions and the user's assigned role.",
    "Return ONLY valid JSON matching this schema:",
    '{"myRole":"TOP"|"JUNGLE"|"MIDDLE"|"BOTTOM"|"UTILITY"|null,"allies":string[],"enemies":string[],"bans":string[],"note":string}',
    "Rules:",
    "- Left vertical column (or blue/gold team side) = allies. Right vertical column (or red team side, often labeled 敵1..5 / Enemy) = enemies.",
    "- Top-left and top-right rows of small square icons (usually dimmed or crossed out) = bans (max 10).",
    "- Identify the user's own highlighted/active slot and role text if visible (トップ/TOP -> TOP, ジャングル/JUNGLE -> JUNGLE, ミッド/MID -> MIDDLE, ボット/ADC/BOT -> BOTTOM, サポート/SUP -> UTILITY).",
    "- Do NOT include the user's own unconfirmed hover champion in allies; allies should only contain teammates (max 4).",
    "- Empty/unknown slots must be omitted, never guessed.",
    "- Use exact English champion keys from this reference list:",
    catalog,
  ].join("\n");

  const endpoint = `https://generativelanguage.googleapis.com/v1beta/models/${encodeURIComponent(
    settings.model
  )}:generateContent`;

  let resp: Response;
  try {
    resp = await fetch(endpoint, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "x-goog-api-key": trimmedKey,
      },
      body: JSON.stringify({
        contents: [
          {
            parts: [
              { text: prompt },
              {
                inlineData: {
                  mimeType: compressed.mimeType,
                  data: compressed.base64Data,
                },
              },
            ],
          },
        ],
        generationConfig: {
          temperature: 0.1,
          maxOutputTokens: 512,
          responseMimeType: "application/json",
          thinkingConfig: {
            thinkingBudget: 0,
          },
        },
      }),
    });
  } catch {
    throw new VisionGuardError(
      "API_ERROR",
      "Gemini API への通信に失敗しました。ネットワーク接続をご確認ください。"
    );
  }

  if (resp.status === 429) {
    throw new VisionGuardError(
      "QUOTA_429",
      "Google AI Studio の無料枠レート上限（429）に達したため自動停止しました。請求先未設定の無料キーであれば課金は発生しません。"
    );
  }
  if (resp.status === 400 || resp.status === 401 || resp.status === 403) {
    throw new VisionGuardError(
      "AUTH_ERROR",
      "API キーが無効または権限エラーです。Google AI Studio のキー設定を確認してください。"
    );
  }
  if (!resp.ok) {
    throw new VisionGuardError(
      "API_ERROR",
      `Gemini API がエラーを返しました（HTTP ${resp.status}）。時間をおいて再度お試しください。`
    );
  }

  let rawPayload: unknown;
  try {
    rawPayload = await resp.json();
  } catch {
    throw new VisionGuardError("PARSE_ERROR", "Gemini API の応答 JSON を読み取れませんでした。");
  }

  const text = extractResponseText(rawPayload);
  if (!text) {
    throw new VisionGuardError("PARSE_ERROR", "画像からドラフト情報を抽出できませんでした。");
  }

  let parsedJson: ReturnType<typeof parseJsonResponse>;
  try {
    parsedJson = parseJsonResponse(text);
  } catch {
    throw new VisionGuardError(
      "PARSE_ERROR",
      "解析結果の JSON フォーマットが不正でした。もう一度お試しください。"
    );
  }

  const myRole = normalizeRole(parsedJson.myRole);
  const pickedSeen = new Set<number>();
  const unresolved: string[] = [];

  const mapList = (rawList: unknown, limit: number): number[] => {
    if (!Array.isArray(rawList)) return [];
    const out: number[] = [];
    for (const item of rawList) {
      if (typeof item !== "string") continue;
      const id = resolveChampionId(item, assets);
      if (id === null) {
        unresolved.push(item.trim());
        continue;
      }
      if (pickedSeen.has(id)) continue;
      pickedSeen.add(id);
      out.push(id);
      if (out.length >= limit) break;
    }
    return out;
  };

  const enemyIds = mapList(parsedJson.enemies, 5);
  const allyIds = mapList(parsedJson.allies, 4);
  const banIds = mapList(parsedJson.bans, 10);

  const result: ParsedDraftScreenshot = {
    myRole,
    allyIds,
    enemyIds,
    banIds,
    unresolvedNames: Array.from(new Set(unresolved.filter(Boolean))),
    note: typeof parsedJson.note === "string" ? parsedJson.note.trim() : "",
    fromCache: false,
  };

  lastAnalyzedCache = {
    signature: compressed.signature,
    result,
  };
  return result;
}
