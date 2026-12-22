"""Runtime settings, read from environment variables (see .env.example)."""
from __future__ import annotations

import os
from dataclasses import dataclass


def _bool(name: str, default: bool) -> bool:
    return os.getenv(name, str(default)).strip().lower() in ("1", "true", "yes", "on")


def _float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, default))
    except ValueError:
        return default


_HOOK_FLAGS = ("EVAL_HOOKS_ENABLED", "EVAL_MODE", "ENABLE_EVAL_HOOKS", "ENABLE_EVAL_API", "EVAL_API_ENABLED", "TEST_HOOKS")


def _eval_hooks_from_env() -> bool:
    """The brief says the test hooks are enabled "with an env flag" but does not name it.
    So: ON unless a known flag is explicitly set to a false value (EVAL_HOOKS_ENABLED=false turns them off)."""
    vals = [os.getenv(k) for k in _HOOK_FLAGS if os.getenv(k) is not None]
    if not vals:
        return True
    return any(v.strip().lower() in ("1", "true", "yes", "on") for v in vals)


@dataclass(frozen=True)
class Settings:
    # TMS
    tms_base_url: str = "https://d2fx6o52qv8n2b.cloudfront.net"
    tms_api_key: str = ""            # key used by the poller; eval hooks bring their own
    rate_limit_per_min: int = 28     # TMS allows 30/min per key; keep a safety margin
    # Storage
    db_path: str = "ndr.db"
    # Behaviour
    eval_hooks_enabled: bool = False  # enables POST /api/eval/conversations...
    pincode_lookup: bool = True       # optional pincode -> district lookup (fails open)
    pincode_lookup_url: str = "https://api.postalpincode.in/pincode"
    demo_mode: bool = False           # use an in-memory fake TMS (no network)
    poll_enabled: bool = False
    poll_interval_s: int = 30
    reminder_after_min: int = 60      # one reminder if the customer has not replied
    handoff_after_min: int = 180      # then hand to the ops desk
    # Optional LLM fallback (rules handle the common cases)
    llm_provider: str = "none"        # none | anthropic | openai | gemini
    llm_api_key: str = ""             # placeholder: put your own key in .env
    llm_model: str = ""
    llm_inr_per_mtok_in: float = 0.0
    llm_inr_per_mtok_out: float = 0.0
    # Cost model (assumption, change to the real price list)
    msg_cost_inr: float = 0.35
    # Per-brand configuration file (tone, allowed actions, languages)
    brand_config_path: str = "config/brands.json"
    public_url: str = ""

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            tms_base_url=os.getenv("TMS_BASE_URL", cls.tms_base_url).rstrip("/"),
            tms_api_key=os.getenv("TMS_API_KEY", ""),
            rate_limit_per_min=int(_float("TMS_RATE_LIMIT_PER_MIN", cls.rate_limit_per_min)),
            db_path=os.getenv("DB_PATH", cls.db_path),
            eval_hooks_enabled=_eval_hooks_from_env(),
            pincode_lookup=_bool("PINCODE_LOOKUP", True),
            pincode_lookup_url=os.getenv("PINCODE_LOOKUP_URL", "https://api.postalpincode.in/pincode"),
            demo_mode=_bool("DEMO_MODE", False),
            poll_enabled=_bool("POLL_ENABLED", False),
            poll_interval_s=int(_float("POLL_INTERVAL_S", cls.poll_interval_s)),
            reminder_after_min=int(_float("REMINDER_AFTER_MIN", cls.reminder_after_min)),
            handoff_after_min=int(_float("HANDOFF_AFTER_MIN", cls.handoff_after_min)),
            llm_provider=os.getenv("LLM_PROVIDER", "none").strip().lower(),
            llm_api_key=os.getenv("LLM_API_KEY", ""),
            llm_model=os.getenv("LLM_MODEL", ""),
            llm_inr_per_mtok_in=_float("LLM_INR_PER_MTOK_IN", 0.0),
            llm_inr_per_mtok_out=_float("LLM_INR_PER_MTOK_OUT", 0.0),
            msg_cost_inr=_float("MSG_COST_INR", cls.msg_cost_inr),
            brand_config_path=os.getenv("BRAND_CONFIG_PATH", cls.brand_config_path),
            public_url=os.getenv("PUBLIC_URL", ""),
        )
