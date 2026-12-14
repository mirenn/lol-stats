import { useCallback, useEffect, useRef, useState } from "react";
import type {
  AssetsJson,
  ChampionDetailJson,
  MetaJson,
  Role,
  RoleFilterValue,
  SummaryJson,
} from "../types/stats";
import { ALL_ROLES } from "../utils/search";

interface UrlSelection {
  patch: string | null;
  champId: number | null;
  role: Role | null;
}

function readUrlSelection(): UrlSelection {
  const params = new URLSearchParams(window.location.search);
  const patch = params.get("patch");
  const champRaw = params.get("champ");
  const roleRaw = params.get("role");
  const champId = champRaw && /^\d+$/.test(champRaw) ? Number(champRaw) : null;
  const role =
    roleRaw && ALL_ROLES.includes(roleRaw as Role) ? (roleRaw as Role) : null;
  return { patch, champId, role };
}

function writeUrlSelection(selection: UrlSelection, replace = false): void {
  const params = new URLSearchParams();
  if (selection.patch) params.set("patch", selection.patch);
  if (selection.champId) params.set("champ", String(selection.champId));
  if (selection.role) params.set("role", selection.role);
  const query = params.toString();
  const nextUrl = query ? `${window.location.pathname}?${query}` : window.location.pathname;
  if (replace) {
    window.history.replaceState(null, "", nextUrl);
  } else {
    window.history.pushState(null, "", nextUrl);
  }
}

export function useStatsData(preferredRole: RoleFilterValue) {
  const initialUrl = useRef<UrlSelection>(readUrlSelection());
  const detailCache = useRef<Map<string, ChampionDetailJson>>(new Map());

  const [meta, setMeta] = useState<MetaJson | null>(null);
  const [assets, setAssets] = useState<AssetsJson | null>(null);
  const [summary, setSummary] = useState<SummaryJson | null>(null);
  const [selectedPatch, setSelectedPatch] = useState<string | null>(initialUrl.current.patch);
  const [selectedChampId, setSelectedChampId] = useState<number | null>(
    initialUrl.current.champId
  );
  const [selectedRole, setSelectedRole] = useState<Role | null>(initialUrl.current.role);
  const [championDetail, setChampionDetail] = useState<ChampionDetailJson | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [detailLoading, setDetailLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    async function init() {
      setLoading(true);
      setError(null);
      try {
        const [metaResp, assetsResp] = await Promise.all([
          fetch("/data/meta.json"),
          fetch("/data/assets.json"),
        ]);
        if (!metaResp.ok || !assetsResp.ok) {
          throw new Error("統計データの読み込みに失敗しました。");
        }
        const metaData = (await metaResp.json()) as MetaJson;
        const assetsData = (await assetsResp.json()) as AssetsJson;
        if (!active) return;

        setMeta(metaData);
        setAssets(assetsData);

        const targetPatch =
          initialUrl.current.patch && metaData.patches.includes(initialUrl.current.patch)
            ? initialUrl.current.patch
            : metaData.latestPatch;

        setSelectedPatch(targetPatch);
      } catch (err) {
        if (!active) return;
        setError(err instanceof Error ? err.message : "不明なエラーが発生しました。");
      } finally {
        if (active) setLoading(false);
      }
    }
    void init();
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (!selectedPatch) return;
    let active = true;
    async function loadSummary() {
      try {
        const resp = await fetch(`/data/${selectedPatch}/summary.json`);
        if (!resp.ok) throw new Error(`パッチ ${selectedPatch} のデータが見つかりません。`);
        const data = (await resp.json()) as SummaryJson;
        if (active) setSummary(data);
      } catch (err) {
        if (active) {
          setError(err instanceof Error ? err.message : "サマリー読み込みエラー");
        }
      }
    }
    void loadSummary();
    return () => {
      active = false;
    };
  }, [selectedPatch]);

  useEffect(() => {
    if (!selectedPatch || !selectedChampId) {
      setChampionDetail(null);
      return;
    }

    const cacheKey = `${selectedPatch}:${selectedChampId}`;
    const cached = detailCache.current.get(cacheKey);
    if (cached) {
      setChampionDetail(cached);
      if (!selectedRole || !cached.roles[selectedRole]) {
        const fallbackRole =
          preferredRole !== "ALL" && cached.roles[preferredRole]
            ? preferredRole
            : cached.defaultRole;
        setSelectedRole(fallbackRole);
      }
      return;
    }

    let active = true;
    async function loadDetail() {
      setDetailLoading(true);
      try {
        const resp = await fetch(
          `/data/${selectedPatch}/champions/${selectedChampId}.json`
        );
        if (!resp.ok) {
          throw new Error("このチャンピオンの統計データはまだ十分にありません。");
        }
        const detail = (await resp.json()) as ChampionDetailJson;
        detailCache.current.set(cacheKey, detail);
        if (!active) return;
        setChampionDetail(detail);
        setSelectedRole((prev) => {
          if (prev && detail.roles[prev]) return prev;
          if (preferredRole !== "ALL" && detail.roles[preferredRole]) return preferredRole;
          return detail.defaultRole;
        });
      } catch (err) {
        if (active) {
          setError(err instanceof Error ? err.message : "詳細読み込みエラー");
          setChampionDetail(null);
        }
      } finally {
        if (active) setDetailLoading(false);
      }
    }
    void loadDetail();
    return () => {
      active = false;
    };
  }, [selectedPatch, selectedChampId, preferredRole]);

  useEffect(() => {
    function onPopState() {
      const next = readUrlSelection();
      if (next.patch) setSelectedPatch(next.patch);
      setSelectedChampId(next.champId);
      setSelectedRole(next.role);
      setError(null);
    }
    window.addEventListener("popstate", onPopState);
    return () => window.removeEventListener("popstate", onPopState);
  }, []);

  const openChampion = useCallback(
    (championId: number, role?: Role | null) => {
      setError(null);
      setSelectedChampId(championId);
      setSelectedRole(role ?? null);
      writeUrlSelection({
        patch: selectedPatch,
        champId: championId,
        role: role ?? null,
      });
      window.scrollTo({ top: 0, behavior: "smooth" });
    },
    [selectedPatch]
  );

  const changeDetailRole = useCallback(
    (role: Role) => {
      setSelectedRole(role);
      writeUrlSelection(
        {
          patch: selectedPatch,
          champId: selectedChampId,
          role,
        },
        true
      );
    },
    [selectedPatch, selectedChampId]
  );

  const backToList = useCallback(() => {
    setError(null);
    setSelectedChampId(null);
    setSelectedRole(null);
    writeUrlSelection({ patch: selectedPatch, champId: null, role: null });
  }, [selectedPatch]);

  const changePatch = useCallback(
    (patch: string) => {
      setSelectedPatch(patch);
      writeUrlSelection({
        patch,
        champId: selectedChampId,
        role: selectedRole,
      });
    },
    [selectedChampId, selectedRole]
  );

  return {
    meta,
    assets,
    summary,
    selectedPatch,
    selectedChampId,
    selectedRole,
    championDetail,
    loading,
    detailLoading,
    error,
    openChampion,
    changeDetailRole,
    backToList,
    changePatch,
  };
}
