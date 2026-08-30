from __future__ import annotations

from pathlib import Path

from khaata_discovery.settings import Settings


def upload_tree(local_root: Path, settings: Settings, prefix: str) -> list[str]:
    if not settings.s3_bucket:
        return []
    import boto3

    client = boto3.client("s3", region_name=settings.aws_region)
    keys = []
    for path in local_root.rglob("*"):
        if not path.is_file():
            continue
        rel = path.relative_to(local_root).as_posix()
        key = f"{prefix.rstrip('/')}/{rel}"
        client.upload_file(str(path), settings.s3_bucket, key)
        keys.append(f"s3://{settings.s3_bucket}/{key}")
    return keys
