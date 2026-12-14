import { Info } from "lucide-react";

export function SampleBanner() {
  return (
    <div className="border-b border-amber-500/25 bg-amber-500/10 px-4 py-2 text-xs text-amber-200">
      <div className="mx-auto flex max-w-6xl items-center gap-2">
        <Info className="h-4 w-4 shrink-0 text-amber-400" />
        <span>
          現在表示中の数値は UI 動作確認用のサンプルデータです（実際の JP1 ランク戦統計ではありません）。
          <code className="mx-1 rounded bg-slate-900/80 px-1.5 py-0.5 text-amber-300">
            RIOT_API_KEY
          </code>
          を設定して <code className="rounded bg-slate-900/80 px-1.5 py-0.5 text-amber-300">collect</code>{" "}
          を実行すると実データに切り替わります。
        </span>
      </div>
    </div>
  );
}
