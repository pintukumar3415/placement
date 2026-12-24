from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class RawJob(BaseModel):
    job_id: str = ""
    title: str
    company: str
    location: str = "India"
    work_mode: str = "Not Specified"
    job_type: str = "Full-Time"
    description: str = ""
    source_platform: str
    source_url: str
    apply_url: str = ""
    posted_at: Optional[datetime] = None
    posted_raw: str = ""
    deadline: Optional[datetime] = None
    deadline_raw: str = ""
    discovered_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    salary_raw: str = ""
    experience_raw: str = ""
    qualification_raw: str = ""
    batch_raw: str = ""
    skills_raw: List[str] = Field(default_factory=list)
    is_mnc_direct: bool = False
    raw_metadata: Dict[str, Any] = Field(default_factory=dict)


class VerificationResult(BaseModel):
    is_valid: bool = False
    is_active: bool = False
    is_official_link: bool = False
    final_apply_url: str = ""
    official_job_id: str = ""
    confidence: float = 0.0
    cross_verified: bool = False
    evidence: List[str] = Field(default_factory=list)
    rejection_reason: str = ""


class FreshnessResult(BaseModel):
    is_fresh: bool = False
    age_hours: Optional[float] = None
    priority_tier: int = 0  # 1: <=24h, 2: 24-48h, 3: 48-72h, 4: fallback <=336h, 5: unknown (opt-in), 0: rejected
    posted_label: str = "Unknown"
    rejection_reason: str = ""


class EligibilityResult(BaseModel):
    is_eligible: bool = False
    mca_eligible: bool = False
    bca_eligible: bool = False
    qualification_text: str = "Not Specified"
    eligible_batch: str = "Not Specified"
    experience_text: str = "0-2 years"
    min_experience_years: float = 0.0
    max_experience_years: float = 2.0
    required_skills: List[str] = Field(default_factory=list)
    matched_skills: List[str] = Field(default_factory=list)
    missing_skills: List[str] = Field(default_factory=list)
    location_eligible: bool = True
    rejection_reason: str = ""


class SalaryInfo(BaseModel):
    display_text: str = "Not Disclosed"
    salary_type: str = "Not Disclosed"  # Official CTC, Estimated, Base Salary, Internship Stipend, Not Disclosed
    min_lpa: Optional[float] = None
    max_lpa: Optional[float] = None
    source_url: str = ""
    source_name: str = ""


class CompanyInfo(BaseModel):
    name: str
    website: str = ""
    career_page: str = ""
    industry: str = "Technology"
    description: str = ""
    reputation_score: float = 7.0
    is_mnc_or_reputed: bool = False


class RecommendationScore(BaseModel):
    total_score: float = 0.0
    classification: str = "Below Threshold"  # Excellent Match, Good Match, Moderate Match, Below Threshold
    skill_score: float = 0.0        # max 30
    eligibility_score: float = 0.0  # max 25
    experience_score: float = 0.0   # max 20
    freshness_score: float = 0.0    # max 15
    reputation_score: float = 0.0   # max 10
    reason: str = ""
    concise_job_summary: str = ""


class VerifiedJob(BaseModel):
    raw: RawJob
    verification: VerificationResult
    freshness: FreshnessResult
    eligibility: EligibilityResult
    salary: SalaryInfo = Field(default_factory=SalaryInfo)
    company_info: CompanyInfo
    score: RecommendationScore = Field(default_factory=RecommendationScore)
    content_hash: str = ""
    canonical_url: str = ""
    notification_status: str = "pending"
    telegram_message_id: Optional[int] = None
    notified_at: Optional[datetime] = None


class DailyStats(BaseModel):
    date: str  # YYYY-MM-DD in Asia/Kolkata
    jobs_discovered: int = 0
    verified_jobs: int = 0
    eligible_fresher_jobs: int = 0
    recommended_jobs: int = 0
    mnc_opportunities: int = 0
    jobs_with_salary: int = 0
    total_score_sum: float = 0.0
    duplicates_removed: int = 0
    invalid_jobs_removed: int = 0
    runs_completed: int = 0
    too_old: int = 0
    unknown_date: int = 0
    eligibility_rejected: int = 0
    history_matches: int = 0


class AgentRunSummary(BaseModel):
    run_id: str
    run_type: str  # morning, afternoon, evening, manual, dry_run
    started_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    completed_at: Optional[datetime] = None
    jobs_discovered: int = 0
    verified_jobs: int = 0
    eligible_jobs: int = 0
    duplicates_removed: int = 0
    invalid_removed: int = 0
    recommended_count: int = 0
    errors: List[str] = Field(default_factory=list)
    status: str = "running"
