from agents.linkedin_discovery_agent import LinkedInDiscoveryAgent
from agents.cross_verification_agent import IndependentCrossVerificationAgent
from agents.verification_agent import JobValidityVerificationAgent
from datetime import datetime, timedelta, timezone
import pytest

from models.job import RawJob
from orchestrator import PlacementOrchestrator
from services.database import DatabaseService
from services.gemini_service import GeminiService
from utils.date_utils import today_ist_str, IST, parse_posting_date
from utils.text_utils import compute_content_hash
from utils.url_utils import canonicalize_url


@pytest.mark.asyncio
async def test_orchestrator_end_to_end_with_mocked_discovery_and_source_failure(monkeypatch):
    db = DatabaseService(uri="")
    orchestrator = PlacementOrchestrator(db=db, gemini=GeminiService(api_key=""))

    now = datetime.now(timezone.utc)
    sample_jobs = [
        RawJob(
            job_id="101",
            title="Software Engineer",
            company="Razorpay",
            location="Bangalore, India",
            description="MCA / B.Tech freshers. Python, Java, React.js, Node.js, SQL, Git. CTC: 12 LPA.",
            source_platform="Greenhouse Public Boards",
            source_url="https://boards.greenhouse.io/razorpay/jobs/101",
            apply_url="https://boards.greenhouse.io/razorpay/jobs/101",
            posted_at=now - timedelta(hours=6),
        ),
        # Duplicate of 101
        RawJob(
            job_id="101",
            title="Software Engineer",
            company="Razorpay",
            location="Bangalore, India",
            description="MCA / B.Tech freshers. Python, Java, React.js, Node.js, SQL, Git. CTC: 12 LPA.",
            source_platform="LinkedIn Jobs",
            source_url="https://boards.greenhouse.io/razorpay/jobs/101",
            apply_url="https://boards.greenhouse.io/razorpay/jobs/101",
            posted_at=now - timedelta(hours=6),
        ),
        # Older posting still eligible for verification
        RawJob(
            job_id="102",
            title="Backend Developer",
            company="PhonePe",
            location="Bangalore, India",
            description="Python, SQL, REST APIs",
            source_platform="Greenhouse Public Boards",
            source_url="https://boards.greenhouse.io/phonepe/jobs/102",
            apply_url="https://boards.greenhouse.io/phonepe/jobs/102",
            posted_at=now - timedelta(hours=360),
        ),
    ]

    async def fake_platform_run():
        return sample_jobs

    async def fake_mnc_run():
        return []

    async def fake_linkedin_run():
        return []

    monkeypatch.setattr(orchestrator.platform_agent, "run", fake_platform_run)
    monkeypatch.setattr(orchestrator.mnc_agent, "run", fake_mnc_run)
    monkeypatch.setattr(orchestrator.linkedin_agent, "run", fake_linkedin_run)

    summary = await orchestrator.run_pipeline(
        run_type="manual",
        dry_run=True,
        send_notifications=True,
        check_live_urls=False,
    )
    assert summary.status == "completed"
    assert summary.jobs_discovered == 3
    assert summary.duplicates_removed >= 1
    assert summary.verified_jobs == 2
    assert summary.recommended_count == 2


def test_timezone_and_relative_date_parsing():
    ref = datetime(2026, 12, 9, 10, 0, 0, tzinfo=timezone.utc)
    dt = parse_posting_date("12 hours ago", reference_utc=ref)
    assert dt is not None
    assert (ref - dt).total_seconds() == 12 * 3600
    assert dt.astimezone(IST).tzinfo == IST


def test_linkedin_discovery_agent():
    agent = LinkedInDiscoveryAgent()
    assert agent.settings is not None  # agent should be instantiable
    # The agent uses SEARCH_API_KEY so will return [] if not set
    # This test is mainly to ensure no import errors


def test_orchestrator_includes_linkedin_agent():
    orch = PlacementOrchestrator(db=DatabaseService(uri=""), gemini=GeminiService(api_key=""))
    assert hasattr(orch, "linkedin_agent")
    assert orch.linkedin_agent is not None
    assert isinstance(orch.linkedin_agent, LinkedInDiscoveryAgent)