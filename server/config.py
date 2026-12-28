"""Environment-backed settings. This is the only module that reads os.environ."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

SERVER_DIR = Path(__file__).resolve().parent
PROJECT_DIR = SERVER_DIR.parent
PROVIDERS = ("openai", "anthropic", "gemini", "groq")


def load_dotenv_file(path: Path = SERVER_DIR / ".env") -> None:
    """Load server/.env without overriding variables supplied by the shell."""
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip().strip('"').strip("'")
        if key and value and key not in os.environ:
            os.environ[key] = value


def _flag(name: str, default: bool) -> bool:
    value = os.getenv(name)
    return default if value is None else value.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class ProviderLimits:
    max_concurrent: int
    min_interval: float
    failure_threshold: int = 3
    cooldown_seconds: float = 45.0


def _limits(provider: str, concurrent: int, interval: float, cooldown: float = 45.0) -> ProviderLimits:
    prefix = provider.upper()
    return ProviderLimits(
        max_concurrent=int(os.getenv(f"{prefix}_MAX_CONCURRENT", concurrent)),
        min_interval=float(os.getenv(f"{prefix}_MIN_INTERVAL_SECONDS", interval)),
        failure_threshold=int(os.getenv(f"{prefix}_CIRCUIT_FAILURE_THRESHOLD", 3)),
        cooldown_seconds=float(os.getenv(f"{prefix}_CIRCUIT_COOLDOWN_SECONDS", cooldown)),
    )


@dataclass(frozen=True)
class Settings:
    llm_provider: str = "groq"
    # Secrets are excluded from repr so settings can be logged safely.
    api_keys: dict[str, str] = field(default_factory=dict, repr=False)
    models: dict[str, str] = field(default_factory=dict)
    # Groq uses a different chat model per stage. These must be chat-completion
    # models: classifiers such as llama-prompt-guard fail on that endpoint.
    groq_stage_models: dict[str, str] = field(default_factory=dict)
    provider_limits: dict[str, ProviderLimits] = field(default_factory=dict)
    tavily_key: str | None = field(default=None, repr=False)
    exa_key: str | None = field(default=None, repr=False)
    brave_key: str | None = field(default=None, repr=False)
    scholar_enabled: bool = True
    openalex_key: str | None = field(default=None, repr=False)
    semantic_scholar_key: str | None = field(default=None, repr=False)
    wikipedia_enabled: bool = True
    reranker_enabled: bool = True
    reranker_dir: Path = PROJECT_DIR / "rag-reranker-crossencoder"
    database_path: Path = SERVER_DIR / "data" / "synthesis.db"
    allow_registration: bool = True
    cookie_secure: bool = False  # set when the API is served over HTTPS
    cors_origins: tuple[str, ...] = ("http://localhost:8443", "http://127.0.0.1:8443")
    max_active_jobs: int = 4
    jobs_per_hour: int = 30

    @classmethod
    def from_env(cls) -> "Settings":
        load_dotenv_file()
        defaults = cls()
        return cls(
            llm_provider=os.getenv("LLM_PROVIDER", "groq").lower(),
            api_keys={p: key for p in PROVIDERS if (key := os.getenv(f"{p.upper()}_API_KEY"))},
            models={
                "openai": os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
                "anthropic": os.getenv("ANTHROPIC_MODEL", "claude-3-5-haiku-latest"),
                "gemini": os.getenv("GEMINI_MODEL", "gemini-2.5-flash"),
                "groq": os.getenv("GROQ_MODEL", "openai/gpt-oss-120b"),
            },
            groq_stage_models={
                "planner": os.getenv("GROQ_PLANNER_MODEL", "openai/gpt-oss-20b"),
                "critic": os.getenv("GROQ_CRITIC_MODEL", "openai/gpt-oss-120b"),
                "writer": os.getenv("GROQ_WRITER_MODEL", "qwen/qwen3.8-27b"),
                "verifier": os.getenv("GROQ_VERIFIER_MODEL", "openai/gpt-oss-20b"),
                "extractor": os.getenv("GROQ_EXTRACTOR_MODEL", "openai/gpt-oss-20b"),
                "analyst": os.getenv("GROQ_ANALYST_MODEL", "openai/gpt-oss-120b"),
            },
            provider_limits={
                "groq": _limits("groq", 2, 0.5),
                "gemini": _limits("gemini", 1, 4.0, cooldown=60.0),
                "openai": _limits("openai", 3, 0.2),
                "anthropic": _limits("anthropic", 3, 0.2),
            },
            tavily_key=os.getenv("TAVILY_API_KEY"),
            exa_key=os.getenv("EXA_API_KEY"),
            brave_key=os.getenv("BRAVE_API_KEY"),
            scholar_enabled=_flag("SCHOLARLY_SEARCH_ENABLED", True),
            openalex_key=os.getenv("OPENALEX_API_KEY") or None,
            semantic_scholar_key=os.getenv("SEMANTIC_SCHOLAR_API_KEY") or None,
            wikipedia_enabled=_flag("ENABLE_WIKIPEDIA_ENRICHMENT", True),
            reranker_enabled=_flag("RERANKER_ENABLED", True),
            database_path=Path(os.getenv("DATABASE_PATH") or defaults.database_path),
            allow_registration=_flag("ALLOW_REGISTRATION", True),
            cookie_secure=_flag("COOKIE_SECURE", False),
            cors_origins=tuple(
                origin.strip()
                for origin in os.getenv("CORS_ORIGINS", ",".join(defaults.cors_origins)).split(",")
                if origin.strip()
            ),
            max_active_jobs=int(os.getenv("MAX_ACTIVE_JOBS", defaults.max_active_jobs)),
            jobs_per_hour=int(os.getenv("JOBS_PER_HOUR_PER_USER", defaults.jobs_per_hour)),
        )
