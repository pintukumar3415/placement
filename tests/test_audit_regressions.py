from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, Mock

import httpx
import pytest

from agents.cross_verification_agent import IndependentCrossVerificationAgent
from agents.freshness_agent import FreshnessVerificationAgent
from agents.recommendation_agent import IntelligentRecommendationAgent
from agents.telegram_agent import TelegramNotificationAgent
from agents.verification_agent import JobValidityVerificationAgent
from models.job import VerificationResult
from services.database import DatabaseService
from services.gemini_service import GeminiService
from services.http_client import HttpClientService, http_client
from tests.test_dedup_limits_and_telegram import _build_verified_job
from tests.test_freshness_and_eligibility import _make_job
from utils.url_utils import is_valid_official_apply_url

@pytest.mark.parametrize("url", [
    "https://boards.greenhouse.io.evil.example/razorpay/jobs/123",
    "https://evil.example/jobs/123",
    "https://boards.greenhouse.io@evil.example/jobs/123",
    "http://boards.greenhouse.io/razorpay/jobs/123",
    "https://boards.greenhouse.io/razorpay/jobs",
    "https://boards.greenhouse.io:bad/razorpay/jobs/123",
])
def test_fake_or_generic_apply_urls(url):
    assert not is_valid_official_apply_url(url, "Razorpay")[0]

@pytest.mark.asyncio
@pytest.mark.parametrize("status", [0, 403, 429, 500])
async def test_unconfirmed_live_job_rejected(monkeypatch, status):
    job = _make_job()
    monkeypatch.setattr(http_client, "get_text", AsyncMock(return_value=(status, job.apply_url, "")))
    result = await JobValidityVerificationAgent().verify(job)
    assert not result.is_valid

@pytest.mark.asyncio
async def test_cross_check_rejects_wrong_company(monkeypatch):
    job = _make_job()
    monkeypatch.setattr(http_client, "get_text", AsyncMock(return_value=(200, job.apply_url, "<title>Software Engineer at OtherCo</title>")))
    initial = VerificationResult(is_valid=True, final_apply_url=job.apply_url)
    result = await IndependentCrossVerificationAgent().cross_verify(job, initial)
    assert not result.is_valid

def test_date_future_and_relative_stability():
    now = datetime.now(timezone.utc)
    agent = FreshnessVerificationAgent()
    assert not agent.evaluate(_make_job(posted_at=now + timedelta(days=1)), now).is_fresh
    job = _make_job(posted_raw="71 hours ago", discovered_at=now)
    assert agent.evaluate(job, now).is_fresh
    later = agent.evaluate(job, now + timedelta(hours=2))
    assert later.age_hours == 73 and not later.is_fresh

def test_released_reservation_can_be_retried():
    db = DatabaseService(uri="")
    job = _build_verified_job(5)
    assert db.reserve_notification_slot(job, 12)
    db.release_notification_slot(job.content_hash)
    assert db.reserve_notification_slot(job, 12)
    db.mark_notification_sent(job.content_hash, 123)
    db.release_notification_slot(job.content_hash)
    assert not db.reserve_notification_slot(job, 12)

def test_ai_called_only_for_selected_jobs():
    gemini = Mock(is_configured=True)
    gemini.generate_json.return_value = {"why_recommended": ["invalid"], "about_job": "Valid summary"}
    agent = IntelligentRecommendationAgent(gemini=gemini)
    selected = agent.select_top_jobs([_build_verified_job(i) for i in range(8)], max_count=3)
    assert len(selected) == 3
    assert gemini.generate_json.call_count == 3
    assert all(job.score.concise_job_summary == "Valid summary" for job in selected)

@pytest.mark.asyncio
async def test_private_network_destination_rejected():
    client = HttpClientService()
    with pytest.raises(ValueError):
        await client._validate_public_request(httpx.Request("GET", "https://127.0.0.1/"))

@pytest.mark.asyncio
async def test_telegram_channel_post_permission(monkeypatch):
    agent = TelegramNotificationAgent(db=DatabaseService(uri=""))
    agent.token, agent.chat_id = "dummy", "-100123"
    bot = AsyncMock()
    bot.__aenter__.return_value = bot
    bot.get_me.return_value = Mock(id=1, username="test")
    bot.get_chat.return_value = Mock(type="channel", id=-100123)
    bot.get_chat_member.return_value = Mock(status="administrator", can_post_messages=False)
    monkeypatch.setattr("agents.telegram_agent.Bot", Mock(return_value=bot))
    assert not await agent.test_connection()
    bot.get_chat_member.return_value.can_post_messages = True
    assert await agent.test_connection()

@pytest.mark.asyncio
async def test_greenhouse_update_not_posting_date(monkeypatch):
    from sources.greenhouse_source import GreenhouseSource
    monkeypatch.setattr(http_client, "get_json", AsyncMock(return_value={"jobs":[{"id":1,"title":"Software Engineer","location":{"name":"India"},"updated_at":"2026-12-23T03:00:00Z","absolute_url":"https://boards.greenhouse.io/razorpay/jobs/1"}]}))
    jobs = await GreenhouseSource()._fetch_board("Razorpay", "razorpay", "India")
    assert len(jobs) == 1 and jobs[0].posted_at is None

@pytest.mark.asyncio
async def test_mongo_failure_blocks_live_send():
    from orchestrator import PlacementOrchestrator
    orch = PlacementOrchestrator(db=DatabaseService(uri=""), gemini=GeminiService(api_key=""))
    summary = await orch.run_pipeline()
    assert summary.status == "failed"
    assert summary.recommended_count == 0
