from pathlib import Path
from typing import Literal

from pydantic import PositiveInt
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="OPSDESK_",
        env_file=None,
        hide_input_in_errors=True,
    )

    environment: Literal["development", "test", "production"] = "development"
    docs_enabled: bool = True
    frontend_dist_dir: Path | None = None
    analysis_user_hourly_limit: PositiveInt = 5
    analysis_org_hourly_limit: PositiveInt = 20
