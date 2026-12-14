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
                ? "bg-blue-600 text-white shadow-xs"
                : "border border-slate-200 bg-white text-slate-600 hover:border-slate-300 hover:bg-slate-50 hover:text-slate-900"
            }`}
          >
            {ROLE_SHORT_LABELS[role]}
          </button>
        );
      })}
    </div>
  );
}
