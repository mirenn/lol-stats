from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path

from dotenv import load_dotenv

TARGET_TIERS: tuple[str, ...] = (
    "EMERALD",
    "DIAMOND",
    "MASTER",
    "GRANDMASTER",
    "CHALLENGER",
)
APEX_TIERS: tuple[str, ...] = ("CHALLENGER", "GRANDMASTER", "MASTER")
DIVISION_TIERS: tuple[str, ...] = ("DIAMOND", "EMERALD")
DIVISIONS: tuple[str, ...] = ("I", "II", "III", "IV")
VALID_ROLES: tuple[str, ...] = ("TOP", "JUNGLE", "MIDDLE", "BOTTOM", "UTILITY")
DEFAULT_COLLECT_PLATFORMS: tuple[str, ...] = ("jp1", "kr", "euw1", "na1")
RANKED_SOLO_QUEUE = "RANKED_SOLO_5x5"
RANKED_SOLO_QUEUE_ID = 420


def find_repo_root(start: Path | None = None) -> Path:
    """Locate the repository root containing PLAN.md or collector/."""
    current = (start or Path.cwd()).resolve()
    for candidate in (current, *current.parents):
        if (candidate / "collector").is_dir() and (candidate / "web").is_dir():
            return candidate
        if (candidate / "pyproject.toml").is_file() and candidate.name == "collector":
            return candidate.parent
    return current


def parse_rate_limits(raw: str) -> list[tuple[int, float]]:
    """Parse comma-separated 'max_requests:window_seconds' strings."""
    limits: list[tuple[int, float]] = []
    for part in raw.split(","):
        item = part.strip()
        if not item:
            continue
        req_str, win_str = item.split(":", maxsplit=1)
        max_req = int(req_str.strip())
        win_sec = float(win_str.strip())
        if max_req <= 0 or win_sec <= 0:
            raise ValueError(f"Rate limit values must be positive: {item}")
        limits.append((max_req, win_sec))
    if not limits:
        raise ValueError("At least one rate limit window must be configured")
    return limits


def parse_platforms(raw: str) -> list[str]:
    """Parse comma-separated platform region codes, deduplicated in order."""
    seen: set[str] = set()
    platforms: list[str] = []
    for part in raw.split(","):
        item = part.strip().lower()
        if item and item not in seen:
            seen.add(item)
            platforms.append(item)
    if not platforms:
        raise ValueError("At least one platform region must be configured")
    return platforms


@dataclass(slots=True)
class Settings:
    riot_api_key: str
    platform_region: str
    regional_routing: str
    collect_platforms: list[str]
    rate_limits: list[tuple[int, float]]
    db_path: Path
    ddragon_cache_path: Path
    output_dir: Path
    r2_endpoint_url: str
    r2_access_key_id: str
    r2_secret_access_key: str
    r2_bucket_name: str
    r2_db_key: str
    gemini_api_key: str = ""
    gemini_guide_model: str = "gemini-4-neon"
    gemini_vertex_project: str = ""
    gemini_vertex_location: str = "global"
    google_credentials_path: str = ""
    google_credentials_json: str = ""


def load_settings(
    *,
    db_path: Path | None = None,
    ddragon_cache_path: Path | None = None,
    output_dir: Path | None = None,
) -> Settings:
    """Load configuration from .env and environment variables."""
    repo_root = find_repo_root()
    env_file = repo_root / ".env"
    if env_file.is_file():
        load_dotenv(env_file, override=False)
    else:
        load_dotenv(override=False)

    default_db = repo_root / "collector" / "data" / "lol_stats.db"
    default_ddragon = repo_root / "collector" / "data" / "ddragon_cache.json"
    default_output = repo_root / "web" / "public" / "data"

    rate_raw = os.getenv("RIOT_RATE_LIMITS", "18:1,95:120")
    cf_account_id = os.getenv("CLOUDFLARE_ACCOUNT_ID", "").strip()
    r2_endpoint_url = os.getenv("R2_ENDPOINT_URL", "").strip()
    if (not r2_endpoint_url or "<ACCOUNT_ID>" in r2_endpoint_url) and cf_account_id:
        r2_endpoint_url = f"https://{cf_account_id}.r2.cloudflarestorage.com"

    platform_region = os.getenv("RIOT_PLATFORM_REGION", "jp1").strip().lower()
    platforms_raw = os.getenv("RIOT_PLATFORMS", "").strip()
    collect_platforms = (
        parse_platforms(platforms_raw) if platforms_raw else [platform_region]
    )

    return Settings(
        riot_api_key=os.getenv("RIOT_API_KEY", "").strip(),
        platform_region=platform_region,
        regional_routing=os.getenv("RIOT_REGIONAL_ROUTING", "asia").strip().lower(),
        collect_platforms=collect_platforms,
        rate_limits=parse_rate_limits(rate_raw),
        db_path=(db_path or Path(os.getenv("LOL_STATS_DB_PATH", default_db))).resolve(),
        ddragon_cache_path=(
            ddragon_cache_path
            or Path(os.getenv("LOL_STATS_DDRAGON_CACHE", default_ddragon))
        ).resolve(),
        output_dir=(
            output_dir or Path(os.getenv("LOL_STATS_OUTPUT_DIR", default_output))
        ).resolve(),
        r2_endpoint_url=r2_endpoint_url,
        r2_access_key_id=os.getenv("R2_ACCESS_KEY_ID", "").strip(),
        r2_secret_access_key=os.getenv("R2_SECRET_ACCESS_KEY", "").strip(),
        r2_bucket_name=os.getenv("R2_BUCKET_NAME", "lol-stats-state").strip(),
        r2_db_key=os.getenv("R2_DB_KEY", "state/lol_stats.sqlite.gz").strip(),
        gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
        gemini_guide_model=(
            os.getenv("GEMINI_GUIDE_MODEL", "gemini-4-neon").strip()
            or "gemini-4-neon"
        ),
        gemini_vertex_project=os.getenv("GEMINI_VERTEX_PROJECT", "").strip(),
        gemini_vertex_location=(
            os.getenv("GEMINI_VERTEX_LOCATION", "global").strip() or "global"
        ),
        google_credentials_path=os.getenv("GOOGLE_APPLICATION_CREDENTIALS", "").strip(),
        google_credentials_json=os.getenv("GOOGLE_APPLICATION_CREDENTIALS_JSON", "").strip(),
    )
