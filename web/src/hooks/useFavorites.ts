import { useCallback, useEffect, useState } from "react";
import type { RoleFilterValue } from "../types/stats";
import { ALL_ROLES } from "../utils/search";

const STORAGE_KEY = "lol_stats_favorites_v1";

interface StoredPreferences {
  pinnedChampionIds: number[];
  preferredRole: RoleFilterValue;
}

function loadPreferences(): StoredPreferences {
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) {
      return { pinnedChampionIds: [], preferredRole: "ALL" };
    }
    const parsed = JSON.parse(raw) as Partial<StoredPreferences>;
    const pinned = Array.isArray(parsed.pinnedChampionIds)
      ? parsed.pinnedChampionIds.filter((id): id is number => typeof id === "number")
      : [];
    const role =
      parsed.preferredRole === "ALL" ||
      (typeof parsed.preferredRole === "string" &&
        ALL_ROLES.includes(parsed.preferredRole as (typeof ALL_ROLES)[number]))
        ? parsed.preferredRole
        : "ALL";
    return { pinnedChampionIds: pinned, preferredRole: role };
  } catch {
    return { pinnedChampionIds: [], preferredRole: "ALL" };
  }
}

export function useFavorites() {
  const [prefs, setPrefs] = useState<StoredPreferences>(() => loadPreferences());

  useEffect(() => {
    try {
      window.localStorage.setItem(STORAGE_KEY, JSON.stringify(prefs));
    } catch {
      // Ignore storage quota errors in restricted browsing modes
    }
  }, [prefs]);

  const togglePin = useCallback((championId: number) => {
    setPrefs((prev) => {
      const exists = prev.pinnedChampionIds.includes(championId);
      return {
        ...prev,
        pinnedChampionIds: exists
          ? prev.pinnedChampionIds.filter((id) => id !== championId)
          : [...prev.pinnedChampionIds, championId],
      };
    });
  }, []);

  const isPinned = useCallback(
    (championId: number) => prefs.pinnedChampionIds.includes(championId),
    [prefs.pinnedChampionIds]
  );

  const setPreferredRole = useCallback((role: RoleFilterValue) => {
    setPrefs((prev) => ({ ...prev, preferredRole: role }));
  }, []);

  return {
    pinnedChampionIds: prefs.pinnedChampionIds,
    preferredRole: prefs.preferredRole,
    togglePin,
    isPinned,
    setPreferredRole,
  };
}
