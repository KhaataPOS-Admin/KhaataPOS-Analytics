from __future__ import annotations

from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PACKAGE_ROOT = Path(__file__).resolve().parent.parent
ANALYTICS_ROOT = PACKAGE_ROOT.parent
DEFAULT_OUTPUT = PACKAGE_ROOT / "outputs"


def _candidate_env_files() -> tuple[str, ...]:
    files = [
        PACKAGE_ROOT / ".env",
        ANALYTICS_ROOT / ".env",
        ANALYTICS_ROOT.parent.parent / "apps" / "api" / ".env",
    ]
    return tuple(str(path) for path in files if path.is_file())


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=_candidate_env_files(),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    mongodb_uri: str = ""
    mongodb_database: str = "saasaurant"
    mongodb_env_file: str = ""
    aws_region: str = "ap-south-1"
    s3_bucket: str = ""
    athena_database: str = "khaatapos_analytics"
    schema_sample_size: int = Field(default=2000, ge=1, le=20000)
    batch_size: int = Field(default=5000, ge=100, le=50000)
    max_concurrent_collections: int = Field(default=2, ge=1, le=8)
    max_query_ms: int = Field(default=15000, ge=1000, le=120000)
    dry_run: bool = True
    sync_mode: str = "incremental"
    enable_pii_filter: bool = True
    enable_schema_drift: bool = True
    mongo_read_preference: str = "secondaryPreferred"
    output_dir: Path = DEFAULT_OUTPUT
    overlap_minutes: int = Field(default=5, ge=0, le=60)
    max_documents_per_second: int = Field(default=200, ge=1, le=5000)
    athena_output_s3: str = ""
    athena_workgroup: str = "primary"
    execute_athena: bool = False

    @property
    def has_mongo(self) -> bool:
        return bool(self.mongodb_uri.strip())
