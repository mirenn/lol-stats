import type { ReactNode } from "react";
import { useMemo, useState } from "react";
import { Search, X } from "lucide-react";
import type { AssetsJson } from "../../types/stats";
import { championIconUrl, scoreChampionMatch } from "../../utils/search";

interface TeamPickerProps {
  title: string;
  placeholder: string;
  selectedIds: number[];
  excludedIds: number[];
  maxCount: number;
  assets: AssetsJson;
  chipTone: "rose" | "blue" | "slate";
  icon?: ReactNode;
  onAdd: (id: number) => void;
  onRemove: (id: number) => void;
}

export function TeamPicker({
  title,
  placeholder,
  selectedIds,
  excludedIds,
  maxCount,
  assets,
  chipTone,
  icon,
  onAdd,
  onRemove,
}: TeamPickerProps) {
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState(false);

  const hits = useMemo(() => {
    if (!query.trim()) return [];
    const excluded = new Set(excludedIds);
    return Object.entries(assets.champions)
      .filter(([idStr]) => !excluded.has(Number(idStr)))
      .map(([idStr, champ]) => ({
        id: Number(idStr),
        champ,
        score: scoreChampionMatch(query, champ.name, champ.key),
      }))
      .filter((x) => x.score > 0)
      .sort((a, b) => b.score - a.score)
      .slice(0, 6);
  }, [query, excludedIds, assets.champions]);

  const chipStyle =
    chipTone === "rose"
      ? "border-rose-200 bg-rose-50/70 text-rose-900"
      : chipTone === "blue"
        ? "border-blue-200 bg-blue-50/70 text-blue-900"
        : "border-slate-300 bg-slate-100/90 text-slate-700";

  return (
    <div className="rounded-xl border border-slate-200 bg-slate-50/60 p-3">
      <div className="mb-2 flex items-center justify-between text-xs font-semibold text-slate-700">
        <span className="inline-flex items-center gap-1.5">
          {icon}
          {title}
        </span>
        <span className="text-[11px] text-slate-400">
          {selectedIds.length} / {maxCount}
        </span>
      </div>

      <div className="relative mb-2.5">
        <Search className="pointer-events-none absolute top-1/2 left-2.5 h-3.5 w-3.5 -translate-y-1/2 text-slate-400" />
        <input
          type="text"
          disabled={selectedIds.length >= maxCount}
          value={query}
          onFocus={() => setOpen(true)}
          onBlur={() => window.setTimeout(() => setOpen(false), 150)}
          onChange={(e) => {
            setQuery(e.target.value);
            setOpen(true);
          }}
          onKeyDown={(e) => {
            if (e.key === "Enter" && hits.length > 0) {
              e.preventDefault();
              onAdd(hits[0].id);
              setQuery("");
              setOpen(false);
            }
          }}
          placeholder={
            selectedIds.length >= maxCount ? "最大数に達しました" : placeholder
          }
          className="w-full rounded-lg border border-slate-300 bg-white py-1.5 pr-3 pl-8 text-xs text-slate-900 placeholder-slate-400 outline-none focus:border-blue-500 disabled:bg-slate-100"
        />

        {open && hits.length > 0 && (
          <div className="absolute right-0 left-0 z-30 mt-1 overflow-hidden rounded-xl border border-slate-200 bg-white shadow-lg">
            {hits.map(({ id, champ }) => (
              <button
                key={id}
                type="button"
                onMouseDown={(e) => {
                  e.preventDefault();
                  onAdd(id);
                  setQuery("");
                  setOpen(false);
                }}
                className="flex w-full items-center gap-2 px-3 py-1.5 text-left text-xs hover:bg-slate-50"
              >
                <img
                  src={championIconUrl(assets.version, champ.image)}
                  alt={champ.name}
                  className="h-6 w-6 rounded object-cover ring-1 ring-slate-200"
                />
                <span className="font-semibold text-slate-900">{champ.name}</span>
                <span className="text-[11px] text-slate-400">{champ.key}</span>
              </button>
            ))}
          </div>
        )}
      </div>

      <div className="flex min-h-8 flex-wrap gap-1.5">
        {selectedIds.length === 0 ? (
          <span className="text-[11px] text-slate-400">未選択</span>
        ) : (
          selectedIds.map((id) => {
            const champ = assets.champions[String(id)];
            if (!champ) return null;
            return (
              <span
                key={id}
                className={`inline-flex items-center gap-1.5 rounded-lg border py-1 pr-1 pl-1.5 text-xs font-medium ${chipStyle}`}
              >
                <img
                  src={championIconUrl(assets.version, champ.image)}
                  alt={champ.name}
                  className="h-5 w-5 rounded object-cover"
                />
                <span>{champ.name}</span>
                <button
                  type="button"
                  aria-label={`${champ.name} を削除`}
                  onClick={() => onRemove(id)}
                  className="rounded p-0.5 opacity-60 hover:bg-white/70 hover:opacity-100"
                >
                  <X className="h-3 w-3" />
                </button>
              </span>
            );
          })
        )}
      </div>
    </div>
  );
}
