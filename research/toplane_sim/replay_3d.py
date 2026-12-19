from __future__ import annotations

from functools import lru_cache
import html
import json
from pathlib import Path
from typing import Any

_ASSETS_DIR = Path(__file__).resolve().parent / "replay_3d_assets"
_JS_PARTS: tuple[str, ...] = (
    "01_bootstrap.js",
    "02_scene.js",
    "03_models.js",
    "04_vfx.js",
    "05_hud.js",
    "06_playback.js",
)


@lru_cache(maxsize=1)
def _load_html_template() -> str:
    """Assemble the standalone 3D replay HTML template from external asset files."""
    template = (_ASSETS_DIR / "template.html").read_text(encoding="utf-8")
    styles = (_ASSETS_DIR / "styles.css").read_text(encoding="utf-8").removesuffix("\n")
    js_dir = _ASSETS_DIR / "js"
    app_js = "\n".join(
        (js_dir / name).read_text(encoding="utf-8") for name in _JS_PARTS
    ).removesuffix("\n")
    return (
        template
        .replace("__STYLE_CSS__", styles, 1)
        .replace("__APP_JS__", app_js, 1)
    )


def render_replay_3d_html(
    replay_data: dict[str, Any],
    output_path: str | Path,
    *,
    title: str = "Top-Lane 3D Replay",
    ddragon_version: str = "16.24.1",
    auto_load_assets_base: str | None = None,
) -> Path:
    """Write a standalone Three.js 3D isometric Summoner's Rift Top-Lane replay viewer HTML."""
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    meta = replay_data.get("meta") or {}
    if title == "Top-Lane 3D Replay" and meta.get("blue_champ") and meta.get("red_champ"):
        title = f"{meta['blue_champ']} vs {meta['red_champ']} — 3D Top-Lane Replay"
    safe_title = html.escape(title)
    payload_json = (
        json.dumps(replay_data, ensure_ascii=False, separators=(",", ":"))
        .replace("</", "<\\/")
    )
    rendered = (
        _load_html_template()
        .replace("__TITLE__", safe_title)
        .replace("__REPLAY_JSON__", payload_json)
        .replace("__DDRAGON_VER__", html.escape(ddragon_version))
        .replace("__AUTO_ASSETS_BASE__", html.escape(auto_load_assets_base or ""))
    )
    out.write_text(rendered, encoding="utf-8")
    return out
