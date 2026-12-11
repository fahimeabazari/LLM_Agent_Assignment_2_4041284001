"""Configuration: environment variables, .env loading and model-client creation."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent

DEFAULT_BASE_URL = "https://api.avalai.ir/v1"
DEFAULT_MODEL = "gpt-4o-mini"


def load_dotenv(*paths: Path) -> None:
    """Minimal .env loader (no extra dependency). Real env vars always win."""
    for path in paths:
        if not path.is_file():
            continue
        for raw in path.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip().removeprefix("export ").strip()
            value = value.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = value


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except ValueError:
        return default


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


@dataclass
class Settings:
    api_key: str | None
    base_url: str
    model: str
    author_temperature: float
    editor_temperature: float
    storyteller_temperature: float
    max_revisions: int          # Author revision rounds after the first draft (assignment: max 2)
    max_storyteller_revisions: int

    @classmethod
    def from_env(cls) -> "Settings":
        load_dotenv(Path.cwd() / ".env", PROJECT_ROOT / ".env")
        return cls(
            api_key=os.environ.get("AVALAI_API_KEY"),
            base_url=os.environ.get("AVALAI_BASE_URL", DEFAULT_BASE_URL),
            model=os.environ.get("AVALAI_MODEL", DEFAULT_MODEL),
            author_temperature=_env_float("AUTHOR_TEMPERATURE", 0.85),
            editor_temperature=_env_float("EDITOR_TEMPERATURE", 0.2),
            storyteller_temperature=_env_float("STORYTELLER_TEMPERATURE", 0.7),
            max_revisions=min(max(_env_int("MAX_REVISIONS", 2), 0), 2),
            max_storyteller_revisions=max(_env_int("MAX_STORYTELLER_REVISIONS", 1), 0),
        )


def make_model_client(settings: Settings, temperature: float):
    """OpenAI-compatible client pointed at AvalAI.

    Each agent gets its own client so it can use its own temperature
    (creative Author, strict Editor); all share the same base model.
    """
    from autogen_core.models import ModelInfo
    from autogen_ext.models.openai import OpenAIChatCompletionClient

    if not settings.api_key:
        raise RuntimeError(
            "AVALAI_API_KEY is not set. Export it or put it in a .env file (see .env.example)."
        )
    kwargs = dict(
        model=settings.model,
        api_key=settings.api_key,
        base_url=settings.base_url,
        temperature=temperature,
        timeout=180,
        max_retries=3,
    )
    try:
        return OpenAIChatCompletionClient(**kwargs)
    except ValueError:
        # Non-OpenAI model names served by AvalAI (e.g. gemini, claude, qwen) need explicit model_info.
        return OpenAIChatCompletionClient(
            **kwargs,
            model_info=ModelInfo(
                vision=False,
                function_calling=False,
                json_output=False,
                family="unknown",
                structured_output=False,
            ),
        )
