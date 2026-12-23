from datetime import datetime
from typing import Optional

from config.settings import get_settings
from models.job import FreshnessResult, RawJob
from utils.date_utils import compute_age_hours, format_age_label, now_utc, parse_posting_date


class FreshnessVerificationAgent:
    """
    Agent 5: Prioritizes 72-hour jobs, with a verified seven-day fallback.
    Never treats discovery date as posting date.
    """

    def __init__(self) -> None:
        self.settings = get_settings()

    def evaluate(self, job: RawJob, reference_utc: Optional[datetime] = None) -> FreshnessResult:
        ref = reference_utc or now_utc()
        posted_at = job.posted_at or parse_posting_date(job.posted_raw, reference_utc=job.discovered_at)
        if posted_at is not None:
            from datetime import timezone
            if posted_at.tzinfo is None:
                posted_at = posted_at.replace(tzinfo=timezone.utc)
            if posted_at > ref:
                return FreshnessResult(is_fresh=False, rejection_reason="Posting date is in the future")
            job.posted_at = posted_at

        if posted_at is None:
            if self.settings.ALLOW_UNKNOWN_POSTING_DATE:
                return FreshnessResult(
                    is_fresh=True,
                    age_hours=None,
                    priority_tier=5,
                    posted_label="Unknown",
                )
            return FreshnessResult(
                is_fresh=False,
                age_hours=None,
                priority_tier=0,
                posted_label="Unknown",
                rejection_reason="Unknown or unverifiable posting date",
            )

        age_hours = compute_age_hours(posted_at, reference_utc=ref)
        if age_hours is None:
            return FreshnessResult(
                is_fresh=False,
                priority_tier=0,
                posted_label="Unknown",
                rejection_reason="Could not compute job age",
            )

        max_age = float(self.settings.MAX_JOB_AGE_HOURS)
        if age_hours > max_age:
            return FreshnessResult(
                is_fresh=False,
                age_hours=age_hours,
                priority_tier=0,
                posted_label=format_age_label(posted_at, age_hours),
                rejection_reason=f"Job is {age_hours:.1f}h old, exceeding {max_age:.0f}h limit",
            )

        if age_hours <= 24.0:
            tier = 1
        elif age_hours <= 48.0:
            tier = 2
        elif age_hours <= self.settings.PRIORITY_JOB_AGE_HOURS:
            tier = 3
        else:
            tier = 4

        return FreshnessResult(
            is_fresh=True,
            age_hours=age_hours,
            priority_tier=tier,
            posted_label=format_age_label(posted_at, age_hours),
        )
