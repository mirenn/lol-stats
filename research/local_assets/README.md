# Local 3D Champion Assets (Git-ignored)

このフォルダはローカル再生専用です（`.glb` / `.gltf` / `.bin` / テクスチャ等は `.gitignore` により Git にコミットされません）。

## 使い方
1. `garen.glb` と `ambessa.glb` をこのディレクトリ（`research/local_assets/`）に配置するか、再生 HTML 右上の **「3D Models (.glb Hot-Swap)」** パネルから直接ドラッグ＆ドロップ / ファイル選択します。
2. ローカルサーバー付きで自動読み込みしたい場合:
   ```powershell
   cd research
   .venv\Scripts\python.exe render_replay.py --model outputs/quick_rl/model.zip --serve
   ```
3. `--serve` を使わず HTML ファイルを直接ブラウザで開く場合は、右上のパネルから `.glb` をドロップするだけで差し替えできます。
