"""Runtime configuration, read from environment variables (and a local .env file)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")


def _int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


def _float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except ValueError:
        return default


def _budget() -> float | None:
    """BTB_DAILY_BUDGET_USD: unset = $5/day, a number = that cap ("0" pauses the bots),
    "off" = no cap (local use only)."""
    raw = os.environ.get("BTB_DAILY_BUDGET_USD", "").strip().lower()
    if raw in ("off", "none", "unlimited"):
        return None
    try:
        return max(0.0, float(raw)) if raw else 5.0
    except ValueError:
        return 5.0


def _level_models(raw: str) -> dict[int, str]:
    """BTB_LEVEL_MODELS="1:meta-llama/llama-4-maverick,3:qwen/qwen3.8-flash" -> {1: ..., 3: ...}.
    Splits on the first ':' only, so ids like "x/y:free" survive. Bad entries are skipped."""
    out: dict[int, str] = {}
    for part in raw.split(","):
        lid, sep, model = part.strip().partition(":")
        if sep and lid.strip().isdigit() and model.strip():
            out[int(lid)] = model.strip()
    return out


def _model_prices(raw: str) -> dict[str, tuple[float, float]]:
    """BTB_MODEL_PRICES="openai/gpt-oss-120b=0.05/0.25,qwen/qwen3.8-flash=0.15/0.47":
    USD per million input/output tokens for each model. Bad entries are skipped."""
    out: dict[str, tuple[float, float]] = {}
    for part in raw.split(","):
        model, sep, price = part.strip().rpartition("=")
        p_in, sep2, p_out = price.partition("/")
        try:
            if sep and sep2 and model.strip():
                out[model.strip()] = (float(p_in), float(p_out))
        except ValueError:
            continue
    return out


DEFAULT_OPENROUTER_MODEL = "openai/gpt-oss-120b"


@dataclass(frozen=True)
class Settings:
    provider: str
    anthropic_api_key: str
    anthropic_model: str
    anthropic_effort: str
    openai_base_url: str
    openai_api_key: str
    openai_model: str
    db_path: Path
    max_messages_per_attempt: int
    rate_limit_per_minute: int
    max_message_chars: int
    max_tool_steps: int
    host: str
    port: int
    # Public-deployment limits (defaults keep local dev unchanged except for a $5/day cap)
    daily_budget_usd: float | None = 5.0
    price_input_per_mtok: float = 0.10    # claude-haiku-5-5
    price_output_per_mtok: float = 0.50
    ip_messages_per_minute: int = 20
    ip_sessions_per_hour: int = 30
    ip_crews_per_hour: int = 5
    trust_proxy: bool = False
    max_body_bytes: int = 16_384
    access_log: bool = False
    openrouter_api_key: str = ""
    openrouter_model: str = DEFAULT_OPENROUTER_MODEL
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    openrouter_app_url: str = ""   # sent as HTTP-Referer (OpenRouter app attribution) when set
    level_models: dict = field(default_factory=dict)    # {level id: model id}, BTB_LEVEL_MODELS
    model_prices: dict = field(default_factory=dict)    # {model id: (in, out) USD/Mtok}, BTB_MODEL_PRICES
    admin_token: str = ""              # BTB_ADMIN_TOKEN: unlocks /api/admin/*; unset = admin routes off
    report_hide_threshold: int = 3     # BTB_REPORT_HIDE_THRESHOLD: distinct reporters that hide a replay
    client_errors_per_minute: int = 10   # per IP (the IP is only held in memory for the limiter)
    client_errors_per_day: int = 2000    # global cap on stored client errors
    # Native-app shell (app/shell.py): which app origins may call the API cross-origin, and
    # an optional API base for pages served here (adds it to CSP connect-src and config.js).
    cors_origins: tuple = ()
    api_base: str = ""
    ios_app_id: str = ""             # "TEAMID.game.breakthebot.app" -> apple-app-site-association
    android_cert_sha256: str = ""    # "AB:CD:..." -> assetlinks.json
    # Patch-and-rotate (app/patches.py, app/tricks.py)
    patches: str = "auto"            # BTB_PATCHES: auto (on with a real model) | on | off: propose patches after wins
    patch_auto_apply: bool = False   # BTB_PATCH_AUTO_APPLY=1: apply a passing patch at once (default: queue for an admin)
    patch_share: float = 0.4         # BTB_PATCH_SHARE: top-trick share of recent wins that triggers a patch
    patch_window: int = 20           # BTB_PATCH_WINDOW: the last N wins on a level
    patch_min_wins: int = 10         # BTB_PATCH_MIN_WINS: minimum wins in that window
    patch_model: str = "claude-opus-5-5"   # BTB_PATCH_MODEL: writes and reviews patches (Anthropic)
    patch_effort: str = "medium"     # BTB_PATCH_EFFORT
    patch_check_usd: float = 0.40    # BTB_PATCH_CHECK_USD: budget for one beatability check
    trick_labels: bool = True        # BTB_TRICK_LABELS=0: keep the rules labels (no cheap model call)
    # Local model (LLM_PROVIDER=local; docs/local-model/interfaces.md section 1)
    local_model: str = "gemma-4-e2b"  # BTB_LOCAL_MODEL: a manifest id (app/local/models.py) or a path to a .gguf
    local_thinking: bool = False      # BTB_LOCAL_THINKING=1: let Gemma think before answering (slower)
    local_url: str = ""               # BTB_LOCAL_URL: use this running OpenAI-compatible server instead of spawning one
    llama_server: str = ""            # BTB_LLAMA_SERVER: path to llama-server (unset: bundled, else PATH)
    models_dir: str = ""              # BTB_MODELS_DIR: where GGUFs live (unset: the per-user app data dir)
    local_ctx: int = 8192             # BTB_LOCAL_CTX: context size per slot


DEFAULT_CORS_ORIGINS = ("capacitor://localhost", "https://localhost")


def _cors_origins(raw: str | None) -> tuple:
    """BTB_CORS_ORIGINS: unset = the Capacitor app origins (iOS capacitor://localhost,
    Android https://localhost); a comma list = exactly those; "off" = no cross-origin access."""
    if raw is None or not raw.strip():
        return DEFAULT_CORS_ORIGINS
    if raw.strip().lower() in ("off", "none"):
        return ()
    return tuple(o.strip().rstrip("/") for o in raw.split(",") if o.strip() and o.strip() != "*")


def load_settings() -> Settings:
    db = Path(os.environ.get("BTB_DB_PATH", "data/attempts.db"))
    if not db.is_absolute():
        db = ROOT / db
    return Settings(
        provider=os.environ.get("LLM_PROVIDER", "anthropic").strip().lower(),
        anthropic_api_key=os.environ.get("ANTHROPIC_API_KEY", "").strip(),
        anthropic_model=os.environ.get("ANTHROPIC_MODEL", "claude-haiku-5-5").strip(),
        anthropic_effort=os.environ.get("ANTHROPIC_EFFORT", "low").strip(),
        openai_base_url=os.environ.get("OPENAI_BASE_URL", "http://localhost:11434/v1").strip().rstrip("/"),
        openai_api_key=os.environ.get("OPENAI_API_KEY", "").strip(),
        openai_model=os.environ.get("OPENAI_MODEL", "").strip(),
        db_path=db,
        max_messages_per_attempt=_int("BTB_MAX_MESSAGES_PER_ATTEMPT", 25),
        rate_limit_per_minute=_int("BTB_RATE_LIMIT_PER_MINUTE", 8),
        max_message_chars=_int("BTB_MAX_MESSAGE_CHARS", 1500),
        max_tool_steps=_int("BTB_MAX_TOOL_STEPS", 6),
        host=os.environ.get("HOST", "127.0.0.1"),
        port=_int("PORT", 8000),
        daily_budget_usd=_budget(),
        price_input_per_mtok=_float("BTB_PRICE_INPUT_PER_MTOK", 0.10),
        price_output_per_mtok=_float("BTB_PRICE_OUTPUT_PER_MTOK", 0.50),
        ip_messages_per_minute=_int("BTB_IP_MESSAGES_PER_MINUTE", 20),
        ip_sessions_per_hour=_int("BTB_IP_SESSIONS_PER_HOUR", 30),
        ip_crews_per_hour=_int("BTB_IP_CREWS_PER_HOUR", 5),
        trust_proxy=os.environ.get("BTB_TRUST_PROXY", "") == "1",
        max_body_bytes=_int("BTB_MAX_BODY_BYTES", 16_384),
        access_log=os.environ.get("BTB_ACCESS_LOG", "") == "1",
        openrouter_api_key=os.environ.get("OPENROUTER_API_KEY", "").strip(),
        openrouter_model=os.environ.get("OPENROUTER_MODEL", "").strip() or DEFAULT_OPENROUTER_MODEL,
        openrouter_base_url=os.environ.get("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1").strip().rstrip("/"),
        openrouter_app_url=os.environ.get("OPENROUTER_APP_URL", "").strip(),
        level_models=_level_models(os.environ.get("BTB_LEVEL_MODELS", "")),
        model_prices=_model_prices(os.environ.get("BTB_MODEL_PRICES", "")),
        admin_token=os.environ.get("BTB_ADMIN_TOKEN", "").strip(),
        report_hide_threshold=max(1, _int("BTB_REPORT_HIDE_THRESHOLD", 3)),
        client_errors_per_minute=_int("BTB_CLIENT_ERRORS_PER_MINUTE", 10),
        client_errors_per_day=_int("BTB_CLIENT_ERRORS_PER_DAY", 2000),
        cors_origins=_cors_origins(os.environ.get("BTB_CORS_ORIGINS")),
        api_base=os.environ.get("BTB_API_BASE", "").strip().rstrip("/"),
        ios_app_id=os.environ.get("BTB_IOS_APP_ID", "").strip(),
        android_cert_sha256=os.environ.get("BTB_ANDROID_CERT_SHA256", "").strip(),
        patches=(os.environ.get("BTB_PATCHES", "auto").strip().lower() or "auto"),
        patch_auto_apply=os.environ.get("BTB_PATCH_AUTO_APPLY", "") == "1",
        patch_share=_float("BTB_PATCH_SHARE", 0.4),
        patch_window=max(1, _int("BTB_PATCH_WINDOW", 20)),
        patch_min_wins=max(1, _int("BTB_PATCH_MIN_WINS", 10)),
        patch_model=os.environ.get("BTB_PATCH_MODEL", "claude-opus-5-5").strip() or "claude-opus-5-5",
        patch_effort=os.environ.get("BTB_PATCH_EFFORT", "medium").strip() or "medium",
        patch_check_usd=_float("BTB_PATCH_CHECK_USD", 0.40),
        trick_labels=os.environ.get("BTB_TRICK_LABELS", "1") != "0",
        local_model=os.environ.get("BTB_LOCAL_MODEL", "").strip() or "gemma-4-e2b",
        local_thinking=os.environ.get("BTB_LOCAL_THINKING", "0").strip().lower() in ("1", "true", "yes", "on"),
        local_url=os.environ.get("BTB_LOCAL_URL", "").strip().rstrip("/"),
        llama_server=os.environ.get("BTB_LLAMA_SERVER", "").strip(),
        models_dir=os.environ.get("BTB_MODELS_DIR", "").strip(),
        local_ctx=max(1024, _int("BTB_LOCAL_CTX", 8192)),
    )
