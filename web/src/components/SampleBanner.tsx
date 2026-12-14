import { Info } from "lucide-react";

export function SampleBanner() {
  return (
    <div className="border-b border-amber-200 bg-amber-50 px-4 py-2 text-xs text-amber-900">
      <div className="mx-auto flex max-w-6xl items-center gap-2">
        <Info className="h-4 w-4 shrink-0 text-amber-600" />
        <span>
          現在表示中の数値は UI 動作確認用のサンプルデータです（実際の JP1 ランク戦統計ではありません）。
          <code className="mx-1 rounded border border-amber-200/60 bg-amber-100/80 px-1.5 py-0.5 text-amber-900">
            RIOT_API_KEY
          </code>
          を設定して{" "}
          <code className="rounded border border-amber-200/60 bg-amber-100/80 px-1.5 py-0.5 text-amber-900">
            collect
          </code>{" "}
          を実行すると実データに切り替わります。
        </span>
      </div>
    </div>
  );
}
