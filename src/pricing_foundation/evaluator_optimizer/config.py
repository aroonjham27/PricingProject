from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


DEFAULT_OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
DEFAULT_OPENROUTER_MODEL = "z-ai/glm-5.1"


@dataclass(frozen=True)
class LLMProviderConfig:
    openrouter_api_key: str | None
    openrouter_base_url: str
    openrouter_model: str
    llm_timeout_seconds: float
    llm_max_retries: int
    llm_streaming_enabled: bool = True
    llm_stream_timeout_seconds: float | None = None
    llm_stream_reasoning_debug_enabled: bool = False

    @property
    def has_api_key(self) -> bool:
        return bool(self.openrouter_api_key)


def parse_env_file(env_path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not env_path.exists():
        return values

    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip("'").strip('"')
    return values


def load_llm_provider_config(env_path: Path | None = None) -> LLMProviderConfig:
    resolved_env_path = env_path if env_path is not None else Path.cwd() / ".env"
    file_values = parse_env_file(resolved_env_path)

    def read_value(key: str, default: str | None = None) -> str | None:
        return os.getenv(key, file_values.get(key, default))

    timeout_raw = read_value("LLM_TIMEOUT_SECONDS", "30")
    retries_raw = read_value("LLM_MAX_RETRIES", "2")
    stream_enabled_raw = (read_value("LLM_STREAMING_ENABLED", "true") or "true").strip().lower()
    stream_timeout_raw = read_value("LLM_STREAM_TIMEOUT_SECONDS", "0")
    stream_reasoning_debug_raw = (read_value("LLM_STREAM_REASONING_DEBUG_ENABLED", "false") or "false").strip().lower()

    stream_timeout = float(stream_timeout_raw) if stream_timeout_raw is not None else 0.0
    if stream_timeout <= 0:
        stream_timeout = None

    return LLMProviderConfig(
        openrouter_api_key=read_value("OPENROUTER_API_KEY"),
        openrouter_base_url=read_value("OPENROUTER_BASE_URL", DEFAULT_OPENROUTER_BASE_URL) or DEFAULT_OPENROUTER_BASE_URL,
        openrouter_model=read_value("OPENROUTER_MODEL", DEFAULT_OPENROUTER_MODEL) or DEFAULT_OPENROUTER_MODEL,
        llm_timeout_seconds=float(timeout_raw) if timeout_raw is not None else 30.0,
        llm_max_retries=int(retries_raw) if retries_raw is not None else 2,
        llm_streaming_enabled=stream_enabled_raw in {"1", "true", "yes", "on"},
        llm_stream_timeout_seconds=stream_timeout,
        llm_stream_reasoning_debug_enabled=stream_reasoning_debug_raw in {"1", "true", "yes", "on"},
    )
