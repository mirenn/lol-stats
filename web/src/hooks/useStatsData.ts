import { useCallback, useEffect, useRef, useState } from "react";
import type {
  AssetsJson,
  ChampionDetailJson,
  MetaJson,
  Role,
  RoleFilterValue,
  SummaryJson,
} from "../types/stats";
import { ALL_ROLES, buildDataPath } from "../utils/search";

export type MainTab = "tier" | "duos" | "draft" | "coach";
const VALID_TABS: readonly MainTab[] = ["tier", "duos", "draft", "coach"];

interface UrlSelection {
  patch: string | null;
  region: string | null;
  champId: number | null;
  role: Role | null;
  vsId?: number | null;
  tab: MainTab;
}

function readUrlSelection(): UrlSelection {
  const params = new URLSearchParams(window.location.search);
  const patch = params.get("patch");
  const regionRaw = params.get("region");
  const champRaw = params.get("champ");
  const roleRaw = params.get("role");
  const vsRaw = params.get("vs");
  const tabRaw = params.get("tab");
  const region = regionRaw && regionRaw.trim() ? regionRaw.trim().toUpperCase() : null;
  const champId = champRaw && /^\d+$/.test(champRaw) ? Number(champRaw) : null;
  const role =
    roleRaw && ALL_ROLES.includes(roleRaw as Role) ? (roleRaw as Role) : null;
  const vsId = champId && vsRaw && /^\d+$/.test(vsRaw) ? Number(vsRaw) : null;
  const tab: MainTab =
    tabRaw && VALID_TABS.includes(tabRaw as MainTab) ? (tabRaw as MainTab) : "tier";
  return { patch, region, champId, role, vsId, tab };
}

function writeUrlSelection(selection: UrlSelection, replace = false): void {
  const params = new URLSearchParams();
  if (selection.patch) params.set("patch", selection.patch);
  if (selection.region && selection.region !== "ALL") params.set("region", selection.region);
  if (selection.champId) {
    params.set("champ", String(selection.champId));
    if (selection.role) params.set("role", selection.role);
    if (selection.vsId) params.set("vs", String(selection.vsId));
  } else if (selection.tab && selection.tab !== "tier") {
    params.set("tab", selection.tab);
  }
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
  const [selectedRegion, setSelectedRegion] = useState<string>(
    initialUrl.current.region ?? "ALL"
  );
  const [selectedChampId, setSelectedChampId] = useState<number | null>(
    initialUrl.current.champId
  );
  const [selectedRole, setSelectedRole] = useState<Role | null>(initialUrl.current.role);
  const [selectedVsId, setSelectedVsId] = useState<number | null>(
    initialUrl.current.vsId ?? null
  );
  const [activeTab, setActiveTab] = useState<MainTab>(initialUrl.current.tab);
  const [championDetail, setChampionDetail] = useState<ChampionDetailJson | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [detailLoading, setDetailLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  const hasRegionSubdirs = Boolean(meta?.totalMatchesByPatchAndRegion);
  const effectiveRegion =
    selectedRegion === "ALL" || (!hasRegionSubdirs && meta?.region === selectedRegion)
      ? "ALL"
      : selectedRegion;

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

        const availableRegions =
          metaData.regions && metaData.regions.length > 0
            ? metaData.regions
            : [metaData.region || "JP1"];
        const defaultRegion = availableRegions.includes("ALL")
          ? "ALL"
          : (metaData.region || availableRegions[0] || "JP1");
        const requestedRegion = initialUrl.current.region;
        const patchRegionMap = targetPatch
          ? metaData.totalMatchesByPatchAndRegion?.[targetPatch]
          : undefined;
        const isRequestedValid =
          Boolean(requestedRegion) &&
          availableRegions.includes(requestedRegion!) &&
          (!patchRegionMap || (patchRegionMap[requestedRegion!] ?? 0) > 0);
        const targetRegion = isRequestedValid ? requestedRegion! : defaultRegion;

        setSelectedPatch(targetPatch);
        setSelectedRegion(targetRegion);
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
    if (!selectedPatch || !meta) return;
    let active = true;
    async function loadSummary() {
      try {
        const basePath = buildDataPath(selectedPatch!, effectiveRegion);
        const resp = await fetch(`${basePath}/summary.json`);
        if (!resp.ok) {
          throw new Error(
            `パッチ ${selectedPatch} (${selectedRegion}) のデータが見つかりません。`
          );
        }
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
  }, [selectedPatch, selectedRegion, effectiveRegion, meta]);

  useEffect(() => {
    if (!selectedPatch || !selectedChampId || !meta) {
      setChampionDetail(null);
      return;
    }

    const cacheKey = `${selectedPatch}:${effectiveRegion}:${selectedChampId}`;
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
        const basePath = buildDataPath(selectedPatch!, effectiveRegion);
        const resp = await fetch(`${basePath}/champions/${selectedChampId}.json`);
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
  }, [selectedPatch, effectiveRegion, selectedChampId, preferredRole, meta]);

  useEffect(() => {
    function onPopState() {
      const next = readUrlSelection();
      if (next.patch) setSelectedPatch(next.patch);
      setSelectedRegion(next.region ?? "ALL");
      setSelectedChampId(next.champId);
      setSelectedRole(next.role);
      setSelectedVsId(next.vsId ?? null);
      setActiveTab(next.tab);
      setError(null);
    }
    window.addEventListener("popstate", onPopState);
    return () => window.removeEventListener("popstate", onPopState);
  }, []);

  const changeTab = useCallback(
    (tab: MainTab) => {
      setError(null);
      setActiveTab(tab);
      setSelectedChampId(null);
      setSelectedRole(null);
      setSelectedVsId(null);
      writeUrlSelection({
        patch: selectedPatch,
        region: selectedRegion,
        champId: null,
        role: null,
        tab,
      });
    },
    [selectedPatch, selectedRegion]
  );

  const openChampion = useCallback(
    (championId: number, role?: Role | null, vsId?: number | null) => {
      setError(null);
      setSelectedChampId(championId);
      setSelectedRole(role ?? null);
      setSelectedVsId(vsId ?? null);
      writeUrlSelection({
        patch: selectedPatch,
        region: selectedRegion,
        champId: championId,
        role: role ?? null,
        vsId: vsId ?? null,
        tab: activeTab,
      });
      window.scrollTo({ top: 0, behavior: "smooth" });
    },
    [selectedPatch, selectedRegion, activeTab]
  );

  const changeVsOpponent = useCallback(
    (vsId: number | null) => {
      setSelectedVsId(vsId);
      writeUrlSelection(
        {
          patch: selectedPatch,
          region: selectedRegion,
          champId: selectedChampId,
          role: selectedRole,
          vsId,
          tab: activeTab,
        },
        true
      );
    },
    [selectedPatch, selectedRegion, selectedChampId, selectedRole, activeTab]
  );

  const changeDetailRole = useCallback(
    (role: Role) => {
      // Matchup breakdowns are per-role lane opponents, so drop the vs filter.
      setSelectedRole(role);
      setSelectedVsId(null);
      writeUrlSelection(
        {
          patch: selectedPatch,
          region: selectedRegion,
          champId: selectedChampId,
          role,
          tab: activeTab,
        },
        true
      );
    },
    [selectedPatch, selectedRegion, selectedChampId, activeTab]
  );

  const backToList = useCallback(() => {
    setError(null);
    setSelectedChampId(null);
    setSelectedRole(null);
    setSelectedVsId(null);
    writeUrlSelection({
      patch: selectedPatch,
      region: selectedRegion,
      champId: null,
      role: null,
      tab: activeTab,
    });
  }, [selectedPatch, selectedRegion, activeTab]);

  const changePatch = useCallback(
    (patch: string) => {
      let nextRegion = selectedRegion;
      const byPatch = meta?.totalMatchesByPatchAndRegion?.[patch];
      if (byPatch && nextRegion !== "ALL" && (byPatch[nextRegion] ?? 0) <= 0) {
        nextRegion = "ALL";
        setSelectedRegion("ALL");
      }
      setError(null);
      setSelectedPatch(patch);
      writeUrlSelection({
        patch,
        region: nextRegion,
        champId: selectedChampId,
        role: selectedRole,
        vsId: selectedVsId,
        tab: activeTab,
      });
    },
    [meta, selectedRegion, selectedChampId, selectedRole, selectedVsId, activeTab]
  );

  const changeRegion = useCallback(
    (region: string) => {
      setError(null);
      setSelectedRegion(region);
      writeUrlSelection({
        patch: selectedPatch,
        region,
        champId: selectedChampId,
        role: selectedRole,
        vsId: selectedVsId,
        tab: activeTab,
      });
    },
    [selectedPatch, selectedChampId, selectedRole, selectedVsId, activeTab]
  );

  return {
    meta,
    assets,
    summary,
    selectedPatch,
    selectedRegion,
    effectiveRegion,
    selectedChampId,
    selectedRole,
    selectedVsId,
    activeTab,
    championDetail,
    loading,
    detailLoading,
    error,
    changeTab,
    openChampion,
    changeVsOpponent,
    changeDetailRole,
    backToList,
    changePatch,
    changeRegion,
  };
}
