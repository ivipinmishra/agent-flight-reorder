from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="", extra="ignore")

    database_url: str = "postgresql+psycopg://flight:flight@localhost:5432/flight_recorder"
    retention_days: int = 30
    allow_full_capture: bool = False
    max_event_bytes: int = 32 * 1024
    max_string_length: int = 2048
    max_batch_size: int = 100
    custom_redact_patterns: str = ""
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:8080"

    def custom_pattern_list(self) -> list[str]:
        if not self.custom_redact_patterns.strip():
            return []
        return [p.strip() for p in self.custom_redact_patterns.split(";;") if p.strip()]


def get_settings() -> Settings:
    return Settings(
        database_url=__import__("os").environ.get(
            "DATABASE_URL",
            "postgresql+psycopg://flight:flight@localhost:5432/flight_recorder",
        ),
        retention_days=int(__import__("os").environ.get("FLIGHT_RECORDER_RETENTION_DAYS", "30")),
        allow_full_capture=__import__("os").environ.get(
            "FLIGHT_RECORDER_ALLOW_FULL_CAPTURE", "false"
        ).lower()
        in {"1", "true", "yes"},
        max_event_bytes=int(__import__("os").environ.get("FLIGHT_RECORDER_MAX_EVENT_BYTES", str(32 * 1024))),
        max_string_length=int(__import__("os").environ.get("FLIGHT_RECORDER_MAX_STRING_LENGTH", "2048")),
        max_batch_size=int(__import__("os").environ.get("FLIGHT_RECORDER_MAX_BATCH_SIZE", "100")),
        custom_redact_patterns=__import__("os").environ.get("FLIGHT_RECORDER_REDACT_PATTERNS", ""),
        cors_origins=__import__("os").environ.get(
            "FLIGHT_RECORDER_CORS_ORIGINS",
            "http://localhost:5173,http://127.0.0.1:5173,http://localhost:8080",
        ),
    )
