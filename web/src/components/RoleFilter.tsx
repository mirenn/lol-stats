import type { RoleFilterValue } from "../types/stats";
import { ALL_ROLES, ROLE_SHORT_LABELS } from "../utils/search";

interface RoleFilterProps {
  value: RoleFilterValue;
  onChange: (role: RoleFilterValue) => void;
}

const OPTIONS: RoleFilterValue[] = ["ALL", ...ALL_ROLES];

export function RoleFilter({ value, onChange }: RoleFilterProps) {
  return (
    <div className="flex flex-wrap items-center gap-1.5" role="tablist" aria-label="ロール絞り込み">
      {OPTIONS.map((role) => {
        const active = value === role;
        return (
          <button
            key={role}
            type="button"
            role="tab"
            aria-selected={active}
            onClick={() => onChange(role)}
            className={`rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
              active
                ? "bg-amber-500 text-slate-950 shadow-sm"
                : "border border-slate-800 bg-slate-900 text-slate-300 hover:border-slate-700 hover:text-slate-100"
            }`}
          >
            {ROLE_SHORT_LABELS[role]}
          </button>
        );
      })}
    </div>
  );
}
