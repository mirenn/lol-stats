export function Footer() {
  return (
    <footer className="mt-12 border-t border-slate-200 bg-white px-4 py-6 text-xs text-slate-500">
      <div className="mx-auto max-w-6xl space-y-2">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
          <a
            href="/terms.html"
            className="text-slate-600 underline-offset-2 hover:text-blue-600 hover:underline"
          >
            利用規約 (Terms of Service)
          </a>
          <a
            href="/privacy.html"
            className="text-slate-600 underline-offset-2 hover:text-blue-600 hover:underline"
          >
            プライバシーポリシー (Privacy Policy)
          </a>
        </div>
        <p>
          LoL Stats JP は Riot Games の公式サービスではなく、Riot Games または League of Legends
          の制作・管理に正式関与するものではありません。
        </p>
        <p>
          LoL Stats JP isn&apos;t endorsed by Riot Games and doesn&apos;t reflect the views or opinions
          of Riot Games or anyone officially involved in producing or managing Riot Games properties.
          Riot Games, and all associated properties are trademarks or registered trademarks of Riot Games,
          Inc.
        </p>
      </div>
    </footer>
  );
}
