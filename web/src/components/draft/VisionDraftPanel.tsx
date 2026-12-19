import { useCallback, useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  Camera,
  CheckCircle2,
  ClipboardPaste,
  ExternalLink,
  KeyRound,
  Loader2,
  Settings2,
  ShieldCheck,
  Trash2,
  Upload,
} from "lucide-react";
import type { AssetsJson, Role } from "../../types/stats";
import {
  analyzeDraftScreenshot,
  clearVisionApiKey,
  compressScreenshotForVision,
  getVisionUsageSnapshot,
  loadVisionApiKey,
  loadVisionSettings,
  saveVisionApiKey,
  saveVisionSettings,
  VisionGuardError,
  type KeyStorageMode,
  type VisionModelId,
  type VisionSettings,
  type VisionUsageSnapshot,
} from "../../utils/draftVision";
import { ROLE_SHORT_LABELS } from "../../utils/search";

interface VisionDraftPanelProps {
  assets: AssetsJson;
  resetSignal: number;
  onApplyVisionResult: (result: {
    myRole: Role | null;
    enemyIds: number[];
    allyIds: number[];
    banIds: number[];
  }) => void;
}

export function VisionDraftPanel({
  assets,
  resetSignal,
  onApplyVisionResult,
}: VisionDraftPanelProps) {
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const [visionSettings, setVisionSettings] = useState<VisionSettings>(() =>
    loadVisionSettings()
  );
  const [savedApiKey, setSavedApiKey] = useState<string>(() =>
    loadVisionApiKey(loadVisionSettings())
  );
  const [apiKeyInput, setApiKeyInput] = useState<string>(() =>
    loadVisionApiKey(loadVisionSettings())
  );
  const [usageSnapshot, setUsageSnapshot] = useState<VisionUsageSnapshot>(() =>
    getVisionUsageSnapshot(loadVisionSettings())
  );
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [analyzing, setAnalyzing] = useState(false);
  const [visionError, setVisionError] = useState<string | null>(null);
  const [visionSummary, setVisionSummary] = useState<string | null>(null);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [pendingBlob, setPendingBlob] = useState<Blob | null>(null);
  const [isDragging, setIsDragging] = useState(false);

  useEffect(() => {
    if (resetSignal === 0) return;
    setPreviewUrl(null);
    setVisionSummary(null);
    setVisionError(null);
    setPendingBlob(null);
  }, [resetSignal]);

  const runScreenshotAnalysis = useCallback(
    async (
      blob: Blob,
      overrideKey?: string,
      overrideSettings?: VisionSettings
    ) => {
      const effectiveSettings = overrideSettings ?? visionSettings;
      const effectiveKey = (overrideKey ?? savedApiKey).trim();

      setVisionError(null);
      setVisionSummary(null);

      let compressed;
      try {
        compressed = await compressScreenshotForVision(blob);
        setPreviewUrl(compressed.previewDataUrl);
      } catch (err) {
        setVisionError(
          err instanceof Error ? err.message : "画像の読み込みに失敗しました。"
        );
        return;
      }

      if (!effectiveKey) {
        setPendingBlob(blob);
        setSettingsOpen(true);
        setVisionError(
          "画像を受け取りました。下の設定から Gemini 無料枠 API キーを登録すると自動で解析を実行します。"
        );
        return;
      }

      setAnalyzing(true);
      setPendingBlob(null);
      try {
        const result = await analyzeDraftScreenshot({
          compressed,
          assets,
          settings: effectiveSettings,
          apiKey: effectiveKey,
        });

        onApplyVisionResult({
          myRole: result.myRole,
          enemyIds: result.enemyIds,
          allyIds: result.allyIds,
          banIds: result.banIds,
        });

        const roleText = result.myRole
          ? `自ロール ${ROLE_SHORT_LABELS[result.myRole]} · `
          : "";
        const cacheTag = result.fromCache
          ? "（同一画像キャッシュ・API消費なし）"
          : "";
        const unresolvedTag =
          result.unresolvedNames.length > 0
            ? ` · 未解決: ${result.unresolvedNames.join(", ")}`
            : "";
        setVisionSummary(
          `認識完了: ${roleText}味方 ${result.allyIds.length}体 / 敵 ${result.enemyIds.length}体 / BAN ${result.banIds.length}体 ${cacheTag}${unresolvedTag}`.trim()
        );
      } catch (err) {
        if (
          err instanceof VisionGuardError &&
          (err.code === "MISSING_KEY" || err.code === "AUTH_ERROR")
        ) {
          setSettingsOpen(true);
        }
        setVisionError(
          err instanceof Error ? err.message : "画像の解析中にエラーが発生しました。"
        );
      } finally {
        setAnalyzing(false);
        setUsageSnapshot(getVisionUsageSnapshot(effectiveSettings));
      }
    },
    [assets, onApplyVisionResult, savedApiKey, visionSettings]
  );

  const analyzeRef = useRef(runScreenshotAnalysis);
  analyzeRef.current = runScreenshotAnalysis;

  useEffect(() => {
    function handleWindowPaste(event: ClipboardEvent) {
      const items = event.clipboardData?.items;
      if (!items) return;
      for (const item of Array.from(items)) {
        if (item.kind === "file" && item.type.startsWith("image/")) {
          const blob = item.getAsFile();
          if (blob) {
            event.preventDefault();
            void analyzeRef.current(blob);
          }
          break;
        }
      }
    }

    window.addEventListener("paste", handleWindowPaste);
    return () => {
      window.removeEventListener("paste", handleWindowPaste);
    };
  }, []);

  function updateVisionSettings(patchSettings: Partial<VisionSettings>) {
    const next: VisionSettings = { ...visionSettings, ...patchSettings };
    setVisionSettings(next);
    saveVisionSettings(next);
    if (savedApiKey) {
      saveVisionApiKey(savedApiKey, next);
    }
    setUsageSnapshot(getVisionUsageSnapshot(next));
  }

  function handleSaveApiKey() {
    const trimmed = apiKeyInput.trim();
    if (!trimmed) {
      clearVisionApiKey();
      setSavedApiKey("");
      setVisionSummary(null);
      return;
    }
    saveVisionApiKey(trimmed, visionSettings);
    setSavedApiKey(trimmed);
    setVisionError(null);
    if (pendingBlob) {
      const blobToAnalyze = pendingBlob;
      setPendingBlob(null);
      void runScreenshotAnalysis(blobToAnalyze, trimmed, visionSettings);
    }
  }

  function handleDeleteApiKey() {
    clearVisionApiKey();
    setSavedApiKey("");
    setApiKeyInput("");
    setPendingBlob(null);
    setVisionError(null);
    setVisionSummary("保存されていた Gemini API キーを削除しました。");
  }

  const keyConfigured = savedApiKey.trim().length > 0;

  return (
    <div
      onDragOver={(e) => {
        e.preventDefault();
        setIsDragging(true);
      }}
      onDragLeave={() => setIsDragging(false)}
      onDrop={(e) => {
        e.preventDefault();
        setIsDragging(false);
        const file = e.dataTransfer.files?.[0];
        if (file) {
          void runScreenshotAnalysis(file);
        }
      }}
      className={`mb-4 rounded-xl border-2 border-dashed p-3 transition ${
        isDragging
          ? "border-blue-500 bg-blue-50/70"
          : "border-slate-200 bg-slate-50/60"
      }`}
    >
      <div className="flex flex-wrap items-center justify-between gap-2.5">
        <div className="flex items-center gap-2.5">
          <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-blue-600/10 text-blue-600">
            {analyzing ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <Camera className="h-4 w-4" />
            )}
          </div>
          <div>
            <div className="flex flex-wrap items-center gap-1.5 text-xs font-bold text-slate-800">
              <span>スクショから自動読み取り（Gemini Flash Vision）</span>
              <span className="inline-flex items-center gap-1 rounded-full border border-emerald-200 bg-emerald-50 px-2 py-0.5 text-[10px] font-semibold text-emerald-700">
                <ShieldCheck className="h-3 w-3" />
                {keyConfigured
                  ? `自動停止ガード稼働中: 本日 ${usageSnapshot.dailyCount}/${visionSettings.dailyLimit}回 · 今月 ${usageSnapshot.monthlyCount}/${visionSettings.monthlyLimit}回`
                  : "無料枠・自動停止ガード付き"}
              </span>
            </div>
            <p className="mt-0.5 text-[11px] text-slate-500">
              <span className="inline-flex items-center gap-1 font-medium text-slate-700">
                <ClipboardPaste className="h-3 w-3" />
                Win+Shift+S のあと画面上で Ctrl+V
              </span>{" "}
              または画像をドロップ / 選択（トップ後出し用に味方4体・敵5体・BANを一括入力）
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <input
            ref={fileInputRef}
            type="file"
            accept="image/*"
            className="hidden"
            onChange={(e) => {
              const file = e.target.files?.[0];
              e.target.value = "";
              if (file) {
                void runScreenshotAnalysis(file);
              }
            }}
          />
          <button
            type="button"
            disabled={analyzing}
            onClick={() => fileInputRef.current?.click()}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-semibold text-slate-700 transition hover:bg-slate-50 disabled:opacity-50"
          >
            <Upload className="h-3.5 w-3.5" />
            画像を選択
          </button>
          <button
            type="button"
            onClick={() => setSettingsOpen((v) => !v)}
            className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-semibold transition ${
              keyConfigured
                ? "border-slate-300 bg-white text-slate-700 hover:bg-slate-50"
                : "border-blue-300 bg-blue-50 text-blue-700 hover:bg-blue-100"
            }`}
          >
            <Settings2 className="h-3.5 w-3.5" />
            {keyConfigured ? "APIキー・上限設定" : "APIキー設定（無料）"}
          </button>
        </div>
      </div>

      {(previewUrl || visionSummary || visionError) && (
        <div className="mt-2.5 flex flex-wrap items-center gap-3 border-t border-slate-200/80 pt-2.5">
          {previewUrl && (
            <img
              src={previewUrl}
              alt="解析したバンピック画像"
              className="h-14 w-24 shrink-0 rounded-lg border border-slate-200 object-cover"
            />
          )}
          <div className="min-w-0 flex-1 space-y-1 text-xs">
            {analyzing && (
              <p className="flex items-center gap-1.5 font-medium text-blue-700">
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
                バンピック画面を解析しています…
              </p>
            )}
            {visionSummary && (
              <p className="flex items-center gap-1.5 font-medium text-emerald-700">
                <CheckCircle2 className="h-3.5 w-3.5 shrink-0" />
                <span>{visionSummary}</span>
              </p>
            )}
            {visionError && (
              <p className="flex items-start gap-1.5 font-medium text-rose-700">
                <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                <span>{visionError}</span>
              </p>
            )}
          </div>
        </div>
      )}

      {settingsOpen && (
        <div className="mt-3 rounded-xl border border-slate-200 bg-white p-3.5 text-xs shadow-2xs">
          <div className="mb-2.5 flex flex-wrap items-start justify-between gap-2">
            <div className="flex items-center gap-1.5 font-bold text-slate-800">
              <KeyRound className="h-3.5 w-3.5 text-blue-600" />
              Gemini API キー & 課金ゼロ自動停止ガード設定
            </div>
            <a
              href="https://aistudio.google.com/apikey"
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1 text-[11px] font-semibold text-blue-600 hover:underline"
            >
              Google AI Studio で無料キー取得
              <ExternalLink className="h-3 w-3" />
            </a>
          </div>

          <div className="mb-3 rounded-lg border border-emerald-200 bg-emerald-50/80 p-2.5 text-[11px] leading-relaxed text-emerald-900">
            <p className="font-bold">放置してもお金がかからないための2重ガード:</p>
            <ul className="mt-1 list-disc space-y-0.5 pl-4">
              <li>
                Google AI Studio で<strong>請求先アカウント（クレジットカード）未連携</strong>
                の無料枠キーを使えば、上限到達時は API 側が{" "}
                <code className="rounded bg-white px-1">429</code> で自動停止するため請求は発生しません。
              </li>
              <li>
                さらに本アプリ内の<strong>自動停止サーキットブレーカー</strong>
                が、設定した 1日/1ヶ月の上限回数に達した時点でリクエスト送信前に強制ブロックします（リトライ送信なし・キーの自動消去も設定可能）。
              </li>
            </ul>
          </div>

          <div className="grid gap-3 md:grid-cols-2">
            <div>
              <label className="mb-1 block text-[11px] font-semibold text-slate-600">
                Gemini API キー（ブラウザ内のみに保持・外部サーバー保存なし）
              </label>
              <div className="flex gap-1.5">
                <input
                  type="password"
                  value={apiKeyInput}
                  onChange={(e) => setApiKeyInput(e.target.value)}
                  placeholder="AIza..."
                  autoComplete="off"
                  className="min-w-0 flex-1 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs text-slate-900 outline-none focus:border-blue-500"
                />
                <button
                  type="button"
                  onClick={handleSaveApiKey}
                  className="shrink-0 rounded-lg bg-blue-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-blue-700"
                >
                  保存
                </button>
                {keyConfigured && (
                  <button
                    type="button"
                    onClick={handleDeleteApiKey}
                    title="保存したキーを削除"
                    className="inline-flex shrink-0 items-center gap-1 rounded-lg border border-rose-200 bg-rose-50 px-2.5 py-1.5 text-xs font-semibold text-rose-700 hover:bg-rose-100"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                    削除
                  </button>
                )}
              </div>
            </div>

            <div className="grid grid-cols-2 gap-2">
              <div>
                <label className="mb-1 block text-[11px] font-semibold text-slate-600">
                  キーの保存方式
                </label>
                <select
                  value={visionSettings.storageMode}
                  onChange={(e) =>
                    updateVisionSettings({
                      storageMode: e.target.value as KeyStorageMode,
                    })
                  }
                  className="w-full rounded-lg border border-slate-300 bg-white px-2 py-1.5 text-xs text-slate-800 outline-none focus:border-blue-500"
                >
                  <option value="local">ブラウザ保存（期限で自動消去）</option>
                  <option value="session">タブを閉じたら自動消去</option>
                </select>
              </div>

              {visionSettings.storageMode === "local" ? (
                <div>
                  <label className="mb-1 block text-[11px] font-semibold text-slate-600">
                    キー自動消去期限
                  </label>
                  <select
                    value={visionSettings.autoExpireDays}
                    onChange={(e) =>
                      updateVisionSettings({
                        autoExpireDays: Number(e.target.value),
                      })
                    }
                    className="w-full rounded-lg border border-slate-300 bg-white px-2 py-1.5 text-xs text-slate-800 outline-none focus:border-blue-500"
                  >
                    <option value={7}>7日後に自動消去</option>
                    <option value={30}>30日後に自動消去（推奨）</option>
                    <option value={0}>無期限</option>
                  </select>
                </div>
              ) : (
                <div>
                  <label className="mb-1 block text-[11px] font-semibold text-slate-600">
                    使用モデル
                  </label>
                  <select
                    value={visionSettings.model}
                    onChange={(e) =>
                      updateVisionSettings({
                        model: e.target.value as VisionModelId,
                      })
                    }
                    className="w-full rounded-lg border border-slate-300 bg-white px-2 py-1.5 text-xs text-slate-800 outline-none focus:border-blue-500"
                  >
                    <option value="gemini-4-hydrogen">gemini-4-hydrogen（推奨・高速）</option>
                    <option value="gemini-4-neon">gemini-4-neon（高精度・有料枠）</option>
                    <option value="gemini-3.5-flash-lite">gemini-3.5-flash-lite（軽量）</option>
                  </select>
                </div>
              )}
            </div>
          </div>

          <div className="mt-2.5 grid gap-2 sm:grid-cols-3">
            <div>
              <label className="mb-1 block text-[11px] font-semibold text-slate-600">
                1日の自動停止上限
              </label>
              <select
                value={visionSettings.dailyLimit}
                onChange={(e) =>
                  updateVisionSettings({ dailyLimit: Number(e.target.value) })
                }
                className="w-full rounded-lg border border-slate-300 bg-white px-2 py-1.5 text-xs text-slate-800 outline-none focus:border-blue-500"
              >
                <option value={5}>5回 / 日（厳格）</option>
                <option value={15}>15回 / 日（標準）</option>
                <option value={30}>30回 / 日</option>
                <option value={50}>50回 / 日</option>
              </select>
            </div>

            <div>
              <label className="mb-1 block text-[11px] font-semibold text-slate-600">
                1ヶ月の自動停止上限
              </label>
              <select
                value={visionSettings.monthlyLimit}
                onChange={(e) =>
                  updateVisionSettings({ monthlyLimit: Number(e.target.value) })
                }
                className="w-full rounded-lg border border-slate-300 bg-white px-2 py-1.5 text-xs text-slate-800 outline-none focus:border-blue-500"
              >
                <option value={50}>50回 / 月</option>
                <option value={150}>150回 / 月（標準）</option>
                <option value={300}>300回 / 月</option>
              </select>
            </div>

            {visionSettings.storageMode === "local" && (
              <div>
                <label className="mb-1 block text-[11px] font-semibold text-slate-600">
                  使用モデル
                </label>
                <select
                  value={visionSettings.model}
                  onChange={(e) =>
                    updateVisionSettings({
                      model: e.target.value as VisionModelId,
                    })
                  }
                  className="w-full rounded-lg border border-slate-300 bg-white px-2 py-1.5 text-xs text-slate-800 outline-none focus:border-blue-500"
                >
                  <option value="gemini-4-hydrogen">gemini-4-hydrogen（推奨・高速）</option>
                  <option value="gemini-4-neon">gemini-4-neon（高精度・有料枠）</option>
                  <option value="gemini-3.5-flash-lite">gemini-3.5-flash-lite（軽量）</option>
                </select>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
