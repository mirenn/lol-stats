from __future__ import annotations

from pathlib import Path
import sqlite3

BASE_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS players (
    puuid TEXT PRIMARY KEY,
    platform_region TEXT NOT NULL DEFAULT 'JP1',
    tier TEXT NOT NULL,
    division TEXT NOT NULL,
    lp INTEGER NOT NULL DEFAULT 0,
    seed_updated_at INTEGER NOT NULL,
    matches_checked_at INTEGER NOT NULL DEFAULT 0,
    latest_match_timestamp INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS match_queue (
    match_id TEXT PRIMARY KEY,
    platform_region TEXT NOT NULL DEFAULT 'JP1',
    status TEXT NOT NULL DEFAULT 'pending',
    discovered_tier TEXT,
    added_at INTEGER NOT NULL,
    processed_at INTEGER,
    error_msg TEXT
);

CREATE INDEX IF NOT EXISTS idx_match_queue_status
    ON match_queue(status, added_at);

CREATE TABLE IF NOT EXISTS matches (
    match_id TEXT PRIMARY KEY,
    platform_region TEXT NOT NULL DEFAULT 'JP1',
    patch TEXT NOT NULL,
    queue_id INTEGER NOT NULL,
    game_creation INTEGER NOT NULL,
    game_duration INTEGER NOT NULL,
    match_tier TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_matches_patch_tier
    ON matches(patch, match_tier);

CREATE TABLE IF NOT EXISTS match_participants (
    match_id TEXT NOT NULL REFERENCES matches(match_id) ON DELETE CASCADE,
    participant_id INTEGER NOT NULL,
    puuid TEXT NOT NULL,
    team_id INTEGER NOT NULL,
    champion_id INTEGER NOT NULL,
    role TEXT NOT NULL,
    opponent_champion_id INTEGER,
    win INTEGER NOT NULL,
    kills INTEGER NOT NULL,
    deaths INTEGER NOT NULL,
    assists INTEGER NOT NULL,
    item0 INTEGER NOT NULL,
    item1 INTEGER NOT NULL,
    item2 INTEGER NOT NULL,
    item3 INTEGER NOT NULL,
    item4 INTEGER NOT NULL,
    item5 INTEGER NOT NULL,
    summoner1_id INTEGER NOT NULL,
    summoner2_id INTEGER NOT NULL,
    keystone_id INTEGER NOT NULL,
    primary_style_id INTEGER NOT NULL,
    sub_style_id INTEGER NOT NULL,
    PRIMARY KEY (match_id, participant_id)
);

CREATE INDEX IF NOT EXISTS idx_mp_champ_role
    ON match_participants(champion_id, role);

CREATE TABLE IF NOT EXISTS match_bans (
    match_id TEXT NOT NULL REFERENCES matches(match_id) ON DELETE CASCADE,
    team_id INTEGER NOT NULL,
    pick_turn INTEGER NOT NULL,
    champion_id INTEGER NOT NULL,
    PRIMARY KEY (match_id, team_id, pick_turn)
);

CREATE INDEX IF NOT EXISTS idx_mb_champ
    ON match_bans(champion_id);

CREATE TABLE IF NOT EXISTS meta_kv (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ai_guides (
    patch TEXT NOT NULL,
    champion_id INTEGER NOT NULL,
    role TEXT NOT NULL,
    model TEXT NOT NULL,
    sample_games INTEGER NOT NULL DEFAULT 0,
    generated_at TEXT NOT NULL,
    guide_json TEXT NOT NULL,
    PRIMARY KEY (patch, champion_id, role)
);
"""

INDEXES_SQL = """
CREATE INDEX IF NOT EXISTS idx_players_region_checked
    ON players(platform_region, matches_checked_at, lp);

CREATE INDEX IF NOT EXISTS idx_match_queue_region_status
    ON match_queue(platform_region, status, added_at);

CREATE INDEX IF NOT EXISTS idx_matches_patch_region
    ON matches(patch, platform_region);
"""


def extract_platform_from_match_id(match_id: str) -> str:
    """Derive platform region (e.g. 'JP1', 'KR', 'EUW1', 'NA1') from match_id prefix."""
    if "_" in match_id:
        prefix = match_id.split("_", 1)[0].strip().upper()
        if prefix:
            return prefix
    return "JP1"


def connect_db(db_path: Path | str) -> sqlite3.Connection:
    """Open an SQLite connection configured with WAL mode and foreign keys."""
    if str(db_path) != ":memory:":
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=30000;")
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    """Initialize all tables and indexes idempotently, migrating legacy DBs."""
    conn.executescript(BASE_SCHEMA_SQL)

    for table in ("players", "match_queue", "matches"):
        cols = {
            str(r["name"])
            for r in conn.execute(f"PRAGMA table_info({table})").fetchall()
        }
        if "platform_region" not in cols:
            conn.execute(
                f"ALTER TABLE {table} ADD COLUMN platform_region TEXT NOT NULL DEFAULT 'JP1'"
            )

    for table in ("matches", "match_queue"):
        conn.execute(
            f"""
            UPDATE {table}
            SET platform_region = UPPER(SUBSTR(match_id, 1, INSTR(match_id, '_') - 1))
            WHERE INSTR(match_id, '_') > 1
              AND platform_region = 'JP1'
              AND UPPER(SUBSTR(match_id, 1, INSTR(match_id, '_') - 1)) != 'JP1'
            """
        )

    conn.executescript(INDEXES_SQL)
    conn.commit()


def parse_patch_key(patch: str) -> tuple[int, int]:
    """Convert patch string like '16.12' to a comparable numeric tuple."""
    parts = patch.split(".")
    try:
        major = int(parts[0])
        minor = int(parts[1]) if len(parts) > 1 else 0
        return (major, minor)
    except ValueError:
        return (0, 0)


def set_meta_kv(conn: sqlite3.Connection, key: str, value: str) -> None:
    """Insert or update a metadata key-value entry."""
    conn.execute(
        "INSERT INTO meta_kv(key, value) VALUES (?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, value),
    )
    conn.commit()


def get_meta_kv(conn: sqlite3.Connection, key: str, default: str | None = None) -> str | None:
    """Fetch a metadata key-value entry."""
    row = conn.execute("SELECT value FROM meta_kv WHERE key = ?", (key,)).fetchone()
    return row["value"] if row is not None else default


def upsert_ai_guide(
    conn: sqlite3.Connection,
    *,
    patch: str,
    champion_id: int,
    role: str,
    model: str,
    sample_games: int,
    generated_at: str,
    guide_json: str,
) -> None:
    """Insert or update a cached AI champion guide in SQLite."""
    conn.execute(
        """
        INSERT INTO ai_guides(
            patch, champion_id, role, model, sample_games, generated_at, guide_json
        ) VALUES (?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(patch, champion_id, role) DO UPDATE SET
            model = excluded.model,
            sample_games = excluded.sample_games,
            generated_at = excluded.generated_at,
            guide_json = excluded.guide_json
        """,
        (patch, champion_id, role, model, sample_games, generated_at, guide_json),
    )
    conn.commit()


def load_ai_guides_for_patch(
    conn: sqlite3.Connection,
    patch: str,
) -> dict[tuple[int, str], dict[str, object]]:
    """Load cached AI guide records for a given patch keyed by (champion_id, role)."""
    try:
        rows = conn.execute(
            """
            SELECT champion_id, role, model, sample_games, generated_at, guide_json
            FROM ai_guides
            WHERE patch = ?
            """,
            (patch,),
        ).fetchall()
    except sqlite3.OperationalError:
        return {}

    result: dict[tuple[int, str], dict[str, object]] = {}
    for row in rows:
        result[(int(row["champion_id"]), str(row["role"]))] = {
            "model": str(row["model"]),
            "sample_games": int(row["sample_games"]),
            "generated_at": str(row["generated_at"]),
            "guide_json": str(row["guide_json"]),
        }
    return result


def cleanup_old_patches(
    conn: sqlite3.Connection,
    *,
    keep_patches: int = 6,
    trim_queue_days: int = 30,
    now_ts: int | None = None,
) -> dict[str, int]:
    """Delete matches older than the newest `keep_patches` patches and compact DB."""
    if keep_patches < 1:
        raise ValueError("keep_patches must be >= 1")

    rows = conn.execute("SELECT DISTINCT patch FROM matches").fetchall()
    patches = sorted((r["patch"] for r in rows), key=parse_patch_key, reverse=True)
    to_keep = set(patches[:keep_patches])
    to_delete = [p for p in patches if p not in to_keep]

    deleted_matches = 0
    if to_delete:
        placeholders = ",".join("?" for _ in to_delete)
        cur = conn.execute(
            f"DELETE FROM matches WHERE patch IN ({placeholders})",
            to_delete,
        )
        deleted_matches = cur.rowcount
        try:
            conn.execute(
                f"DELETE FROM ai_guides WHERE patch IN ({placeholders})",
                to_delete,
            )
        except sqlite3.OperationalError:
            pass

    import time

    cutoff = int(now_ts if now_ts is not None else time.time()) - (trim_queue_days * 86400)
    queue_cur = conn.execute(
        "DELETE FROM match_queue WHERE status != 'pending' AND processed_at IS NOT NULL AND processed_at < ?",
        (cutoff,),
    )
    deleted_queue = queue_cur.rowcount
    conn.commit()

    if deleted_matches > 0 or deleted_queue > 0:
        conn.execute("VACUUM;")

    return {
        "deleted_matches": deleted_matches,
        "deleted_queue": deleted_queue,
        "kept_patches": len(to_keep),
    }
