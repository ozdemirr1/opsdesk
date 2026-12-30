from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class JobSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="OPSDESK_JOBS_", env_file=None, hide_input_in_errors=True
    )

    # Explicit local broker target; no accidental localhost/default broker.
    broker_host: str = Field(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9.-]{0,252}$")
    broker_port: int = Field(default=6379, ge=1, le=65535)
    queue: str = Field(
        default="opsdesk.notifications.demo", pattern=r"^[a-zA-Z0-9_.-]{1,100}$"
    )
    socket_timeout_seconds: float = Field(default=3, ge=0.1, le=10)

    enable_lab_tasks: bool = False
    enable_analysis_simulation: bool = False
