from __future__ import annotations

import gzip
import logging
from pathlib import Path
import shutil
import sqlite3
import tempfile

import boto3
from botocore.exceptions import ClientError

from .config import Settings

logger = logging.getLogger(__name__)


def _create_s3_client(settings: Settings):
    if not settings.r2_endpoint_url or not settings.r2_access_key_id or not settings.r2_secret_access_key:
        raise ValueError(
            "R2 credentials (R2_ENDPOINT_URL, R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY) must be configured."
        )
    return boto3.client(
        "s3",
        endpoint_url=settings.r2_endpoint_url,
        aws_access_key_id=settings.r2_access_key_id,
        aws_secret_access_key=settings.r2_secret_access_key,
        region_name="auto",
    )


def pull_db_from_r2(settings: Settings) -> bool:
    """Download and decompress SQLite snapshot from Cloudflare R2. Returns False if not found."""
    client = _create_s3_client(settings)
    settings.db_path.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory() as tmpdir:
        gz_path = Path(tmpdir) / "snapshot.sqlite.gz"
        try:
            client.download_file(settings.r2_bucket_name, settings.r2_db_key, str(gz_path))
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code", "")
            if code in ("404", "NoSuchKey", "NotFound"):
                logger.info(
                    "No existing DB snapshot at r2://%s/%s; starting fresh.",
                    settings.r2_bucket_name,
                    settings.r2_db_key,
                )
                return False
            raise

        tmp_db = Path(tmpdir) / "snapshot.sqlite"
        with gzip.open(gz_path, "rb") as src, open(tmp_db, "wb") as dst:
            shutil.copyfileobj(src, dst)

        for sidecar in (
            settings.db_path.with_suffix(settings.db_path.suffix + "-wal"),
            settings.db_path.with_suffix(settings.db_path.suffix + "-shm"),
        ):
            if sidecar.exists():
                sidecar.unlink()

        shutil.move(str(tmp_db), str(settings.db_path))

    logger.info("Pulled DB snapshot to %s", settings.db_path)
    return True


def push_db_to_r2(settings: Settings) -> int:
    """Create a WAL-consistent SQLite backup, gzip it, and upload to Cloudflare R2."""
    if not settings.db_path.is_file():
        raise FileNotFoundError(f"SQLite DB does not exist at {settings.db_path}")

    client = _create_s3_client(settings)

    with tempfile.TemporaryDirectory() as tmpdir:
        backup_db = Path(tmpdir) / "backup.sqlite"
        gz_path = Path(tmpdir) / "backup.sqlite.gz"

        src_conn = sqlite3.connect(str(settings.db_path), timeout=30.0)
        dst_conn = sqlite3.connect(str(backup_db))
        try:
            src_conn.backup(dst_conn)
        finally:
            dst_conn.close()
            src_conn.close()

        with open(backup_db, "rb") as src, gzip.open(gz_path, "wb", compresslevel=6) as dst:
            shutil.copyfileobj(src, dst)

        size_bytes = gz_path.stat().st_size
        client.upload_file(str(gz_path), settings.r2_bucket_name, settings.r2_db_key)

    logger.info(
        "Pushed DB snapshot (%d bytes) to r2://%s/%s",
        size_bytes,
        settings.r2_bucket_name,
        settings.r2_db_key,
    )
    return size_bytes
