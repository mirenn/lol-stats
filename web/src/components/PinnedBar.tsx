import { Star, X } from "lucide-react";
import type { AssetsJson } from "../types/stats";
import { championIconUrl } from "../utils/search";

interface PinnedBarProps {
  pinnedIds: number[];
  assets: AssetsJson;
  onSelect: (championId: number) => void;
  onUnpin: (championId: number) => void;
}

export function PinnedBar({
  pinnedIds,
  assets,
  onSelect,
  onUnpin,
}: PinnedBarProps) {
  if (pinnedIds.length === 0) return null;

  return (
    <div className="flex flex-wrap items-center gap-2 rounded-xl border border-slate-800 bg-slate-900/60 px-3 py-2">
      <span className="flex items-center gap-1 text-xs font-semibold text-amber-300">
        <Star className="h-3.5 w-3.5 fill-amber-400 text-amber-400" />
        お気に入り
      </span>
      {pinnedIds.map((id) => {
        const champ = assets.champions[String(id)];
        if (!champ) return null;
        return (
          <div
            key={id}
            className="flex items-center gap-1.5 rounded-lg border border-slate-700/80 bg-slate-800/80 pl-1.5 pr-1 py-1 text-xs transition hover:border-amber-400/50"
          >
            <button
              type="button"
              onClick={() => onSelect(id)}
              className="flex items-center gap-1.5 font-medium text-slate-100 hover:text-amber-200"
            >
              <img
                src={championIconUrl(assets.version, champ.image)}
                alt={champ.name}
                className="h-5 w-5 rounded object-cover"
              />
              <span>{champ.name}</span>
            </button>
            <button
              type="button"
              aria-label={`${champ.name} のピン留めを解除`}
              onClick={() => onUnpin(id)}
              className="rounded p-0.5 text-slate-400 hover:bg-slate-700 hover:text-slate-100"
            >
              <X className="h-3 w-3" />
            </button>
          </div>
        );
      })}
    </div>
  );
}
