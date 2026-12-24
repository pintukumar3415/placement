import json
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG_DIR = BASE_DIR / "config"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "Placement-AI"
    APP_ENV: str = "development"

    TELEGRAM_BOT_TOKEN: str = ""
    TELEGRAM_CHAT_ID: str = ""
    TELEGRAM_CHANNEL_ID: str = ""
    TELEGRAM_ADMIN_USER_ID: str = ""

    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-3.8-flash"

    MONGODB_URI: str = ""
    MONGODB_DB_NAME: str = "placement_ai"

    SEARCH_API_KEY: str = ""
    SEARCH_API_PROVIDER: str = ""
    
    # Backup provider for failover
    SEARCH_API_KEY_SERPER: str = ""
    SEARCH_API_KEY_TAVILY: str = ""

    ENABLE_INSTAGRAM_DISCOVERY: bool = False
    TARGET_DAILY_JOBS: int = 10
    MAX_DAILY_JOBS: int = 12

    MIN_JOBS_PER_RUN: int = 3
    MAX_JOBS_PER_RUN: int = 4

    MAX_JOB_AGE_HOURS: int = 336
    PRIORITY_JOB_AGE_HOURS: int = 72
    PREFERRED_JOB_AGE_HOURS: int = 24
    MAX_EXPERIENCE_YEARS: int = 0

    MIN_RECOMMENDATION_SCORE: float = 65.0
    PRIORITY_RECOMMENDATION_SCORE: float = 75.0

    COUNTRY: str = "India"
    PREFERRED_QUALIFICATIONS: str = "MCA,BCA"

    OFFICIAL_APPLY_LINK_ONLY: bool = True
    ENABLE_CROSS_VERIFICATION: bool = True
    ALLOW_UNKNOWN_POSTING_DATE: bool = False
    ALLOW_DUPLICATE_JOBS: bool = False
    ALLOW_EXPIRED_JOBS: bool = False
    ALLOW_UNPAID_JOBS: bool = False

    PRIORITIZE_REPUTED_COMPANIES: bool = True
    PRIORITIZE_MCA_ELIGIBILITY: bool = True
    RANK_BY_CANDIDATE_MATCH: bool = True

    INCLUDE_SALARY: bool = True
    SALARY_FORMAT: str = "LPA"
    ALLOW_ESTIMATED_SALARY: bool = True
    REQUIRE_SALARY_SOURCE: bool = True

    TIMEZONE: str = "Asia/Kolkata"

    MORNING_RUN_TIME: str = "08:00"
    AFTERNOON_RUN_TIME: str = "14:00"
    EVENING_RUN_TIME: str = "19:00"

    MAX_CONCURRENT_REQUESTS: int = 10
    REQUEST_TIMEOUT_SECONDS: int = 30
    MAX_RETRIES: int = 3

    LOG_LEVEL: str = "INFO"

    @field_validator(
        "TELEGRAM_BOT_TOKEN",
        "TELEGRAM_CHAT_ID",
        "TELEGRAM_CHANNEL_ID",
        "TELEGRAM_ADMIN_USER_ID",
        "GEMINI_API_KEY",
        "GEMINI_MODEL",
        "MONGODB_URI",
        "MONGODB_DB_NAME",
        "SEARCH_API_KEY",
        "SEARCH_API_KEY_TAVILY",
        "SEARCH_API_KEY_SERPER",
        mode="before",
    )
    @classmethod
    def _strip_whitespace(cls, v: Any) -> Any:
        return v.strip() if isinstance(v, str) else v

    @property
    def target_telegram_chat_id(self) -> str:
        return self.TELEGRAM_CHANNEL_ID or self.TELEGRAM_CHAT_ID

    @property
    def preferred_qualifications_list(self) -> List[str]:
        return [q.strip().upper() for q in self.PREFERRED_QUALIFICATIONS.split(",") if q.strip()]


@lru_cache()
def get_settings() -> Settings:
    return Settings()


def _load_json_config(filename: str) -> Dict[str, Any]:
    path = CONFIG_DIR / filename
    if not path.exists():
        return {}
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


@lru_cache()
def load_candidate_profile() -> Dict[str, Any]:
    return _load_json_config("candidate_profile.json")


@lru_cache()
def load_job_roles() -> Dict[str, Any]:
    return _load_json_config("job_roles.json")


@lru_cache()
def load_companies() -> Dict[str, Any]:
    return _load_json_config("companies.json")


@lru_cache()
def load_sources_config() -> Dict[str, Any]:
    return _load_json_config("sources.json")
