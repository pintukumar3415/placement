from datetime import datetime, timedelta, timezone
import pytest

from agents.deduplication_agent import DuplicateDetectionAgent
from agents.recommendation_agent import IntelligentRecommendationAgent
from agents.telegram_agent import TelegramNotificationAgent
from models.job import (
    CompanyInfo,
    EligibilityResult,
    FreshnessResult,
    RawJob,
    SalaryInfo,
    VerificationResult,
    VerifiedJob,
)
from services.database import DatabaseService
from services.gemini_service import GeminiService
from utils.text_utils import compute_content_hash
from utils.url_utils import canonicalize_url


def _build_verified_job(idx: int, age_hours: float = 5.0, matched_count: int = 5, rep: float = 9.5) -> VerifiedJob:
    skills = ["Python", "Java", "React.js", "Node.js", "SQL", "Git"][:matched_count]
    raw = RawJob(
        job_id=f"job-{idx}",
        title=f"Software Engineer {idx}",
        company="PhonePe",
        location="Bangalore, India",
        description="Build scalable systems with Python, Java, React.js, Node.js, SQL, Git.",
        source_platform="Greenhouse",
        source_url=f"https://boards.greenhouse.io/phonepe/jobs/{idx}",
        apply_url=f"https://boards.greenhouse.io/phonepe/jobs/{idx}",
        posted_at=datetime.now(timezone.utc) - timedelta(hours=age_hours),
    )
    return VerifiedJob(
        raw=raw,
        verification=VerificationResult(
            is_valid=True,
            is_active=True,
            is_official_link=True,
            final_apply_url=raw.apply_url,
            official_job_id=raw.job_id,
            cross_verified=True,
        ),
        freshness=FreshnessResult(is_fresh=True, age_hours=age_hours, priority_tier=1, posted_label="Today"),
        eligibility=EligibilityResult(
            is_eligible=True,
            cs_degree_match=True,
            required_skills=skills,
            matched_skills=skills,
            missing_skills=[],
        ),
        salary=SalaryInfo(display_text="12–16 LPA", salary_type="Official CTC", min_lpa=12.0, max_lpa=16.0),
        company_info=CompanyInfo(name="PhonePe", website="https://www.phonepe.com", reputation_score=rep, is_mnc_or_reputed=True),
        content_hash=compute_content_hash(raw.company, raw.title, raw.location, raw.description),
        canonical_url=canonicalize_url(raw.apply_url),
    )


def test_low_score_rejection_and_max_5_per_run():
    rec_agent = IntelligentRecommendationAgent(gemini=GeminiService(api_key=""))

    # Low score job (old tier 3, 0 skills, low rep, 2 yrs exp)
    low_job = _build_verified_job(99, age_hours=70.0, matched_count=0, rep=5.0)
    low_job.freshness.priority_tier = 3
    low_job.eligibility.cs_degree_match = False
    low_job.eligibility.min_experience_years = 2.0
    low_job.raw.title = "Analyst"
    score_low = rec_agent.score_job(low_job, use_ai_summary=False)
    assert score_low.total_score < 75.0

    # 6 high-scoring jobs -> only top 5 selected
    jobs = [_build_verified_job(i) for i in range(1, 7)]
    selected = rec_agent.select_top_jobs(jobs, use_ai_summary=False)
    assert len(selected) == 5


def test_duplicate_detection_and_16th_daily_notification_rejected():
    db = DatabaseService(uri="")
    dedup = DuplicateDetectionAgent(db=db)

    from config.settings import get_settings
    limit = get_settings().MAX_DAILY_JOBS
    assert limit == get_settings().TARGET_DAILY_JOBS == 15
    j1 = _build_verified_job(1)
    assert db.reserve_notification_slot(j1, max_daily_jobs=limit, date_str="2026-12-09") is True
    # Duplicate job rejected
    assert db.reserve_notification_slot(j1, max_daily_jobs=limit, date_str="2026-12-09") is False
    _, dups = dedup.filter_previously_sent([j1])
    assert dups == 1

    # Fill up to 15 daily notifications
    for i in range(2, 16):
        ji = _build_verified_job(i)
        assert db.reserve_notification_slot(ji, max_daily_jobs=limit, date_str="2026-12-09") is True

    # 16th daily notification -> Rejected
    j16 = _build_verified_job(16)
    assert db.reserve_notification_slot(j16, max_daily_jobs=limit, date_str="2026-12-09") is False


@pytest.mark.asyncio
async def test_telegram_formatting_and_no_eligible_jobs():
    db = DatabaseService(uri="")
    tg = TelegramNotificationAgent(db=db)
    job = _build_verified_job(1)
    rec_agent = IntelligentRecommendationAgent(gemini=GeminiService(api_key=""))
    job.score = rec_agent.score_job(job, use_ai_summary=False)

    msg = tg.format_job_message(job, 1)
    assert "TOP JOB RECOMMENDATION #01" in msg
    assert "PhonePe" in msg
    assert "12–16 LPA" in msg
    assert "Verified Active Vacancy" in msg

    kb = tg.build_inline_keyboard(job)
    assert kb.inline_keyboard[0][0].text == "Apply Now"

    # No eligible jobs -> 0 sent
    sent = await tg.send_recommendations([], dry_run=True)
    assert sent == 0


def test_settings_strips_trailing_newlines():
    from config.settings import Settings
    s = Settings(TELEGRAM_BOT_TOKEN="12345:ABCdef\n", TELEGRAM_CHAT_ID=" 987654\r\n")
    assert s.TELEGRAM_BOT_TOKEN == "12345:ABCdef"
    assert s.TELEGRAM_CHAT_ID == "987654"

def test_recent_jobs_rank_before_extended_fallback_and_label():
    agent = IntelligentRecommendationAgent(gemini=GeminiService(api_key=""))
    recent = _build_verified_job(1, age_hours=71, rep=5)
    recent.freshness.priority_tier = 3
    older = _build_verified_job(2, age_hours=80)
    older.freshness.priority_tier = 4
    assert agent.select_top_jobs([older, recent], max_count=2, use_ai_summary=False) == [recent, older]
    telegram = TelegramNotificationAgent(db=DatabaseService(uri=""))
    assert "Extended search fallback" in telegram.format_job_message(older, 1)
    assert "72-hour priority" in telegram.format_job_message(recent, 1)
