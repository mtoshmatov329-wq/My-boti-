"""Копия базы и ключа в Railway Bucket: у сервиса без диска они переживают перезапуски."""
import asyncio
import hashlib
import logging
import os
import sqlite3
import tempfile

import donatix
from db import DB_PATH

BUCKET = os.getenv("S3_BUCKET", "")
_sent: dict[str, str] = {}
_lock = asyncio.Lock()


def _files() -> dict[str, str]:
    return {"shop.db": DB_PATH, "donatix_key.txt": donatix.SAVED_KEY_FILE}


def _client():
    import boto3
    from botocore.config import Config

    return boto3.client(
        "s3",
        endpoint_url=os.environ["S3_ENDPOINT"],
        region_name=os.getenv("S3_REGION") or "auto",
        aws_access_key_id=os.environ["S3_ACCESS_KEY_ID"],
        aws_secret_access_key=os.environ["S3_SECRET_ACCESS_KEY"],
        config=Config(s3={"addressing_style": os.getenv("S3_STYLE", "virtual")}, retries={"max_attempts": 5}),
    )


def _read(name: str, path: str) -> bytes:
    if name != "shop.db":
        with open(path, "rb") as f:
            return f.read()
    # Целый снимок базы, даже если в неё сейчас пишут.
    with tempfile.TemporaryDirectory() as tmp:
        copy = os.path.join(tmp, "copy.db")
        src, dst = sqlite3.connect(path), sqlite3.connect(copy)
        try:
            src.backup(dst)
        finally:
            src.close()
            dst.close()
        with open(copy, "rb") as f:
            return f.read()


def _restore():
    s3 = _client()
    stored = {o["Key"] for o in s3.list_objects_v2(Bucket=BUCKET).get("Contents", [])}
    for name, path in _files().items():
        if name in stored:
            data = s3.get_object(Bucket=BUCKET, Key=name)["Body"].read()
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "wb") as f:
                f.write(data)
            logging.info(f"Restored {name}")


def _save():
    s3 = None
    for name, path in _files().items():
        if not os.path.exists(path):
            continue
        data = _read(name, path)
        digest = hashlib.sha256(data).hexdigest()
        if _sent.get(name) == digest:
            continue
        s3 = s3 or _client()
        s3.put_object(Bucket=BUCKET, Key=name, Body=data)
        _sent[name] = digest


async def restore():
    # Ошибку не глотаем: пустая база не должна затереть сохранённую.
    if BUCKET:
        await asyncio.to_thread(_restore)


async def save():
    if not BUCKET:
        return
    async with _lock:
        try:
            await asyncio.to_thread(_save)
        except Exception as e:
            logging.error(f"Backup failed: {e}")
