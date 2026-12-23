import json
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, Mock

import pytest
from telegram.error import TimedOut, BadRequest, RetryAfter

from agents.telegram_agent import TelegramNotificationAgent, DeliveryUncertain
from agents.eligibility_agent import EligibilityVerificationAgent
from agents.verification_agent import JobValidityVerificationAgent
from services.database import DatabaseService
from services.gemini_service import GeminiService
from services.http_client import http_client
from sources.official_search_source import resolve_official_url, employer_for_url
from tests.test_dedup_limits_and_telegram import _build_verified_job
from tests.test_freshness_and_eligibility import _make_job
from utils.job_page import find_job_posting, enrich_from_posting
from utils.url_utils import is_valid_official_apply_url


def page(company="Razorpay", title="Software Engineer", age=1, deadline=None):
    obj = {"@type":"JobPosting","title":title,"hiringOrganization":{"name":company},
           "datePosted":(datetime.now(timezone.utc)-timedelta(hours=age)).isoformat(),
           "description":"MCA/BCA freshers, Python and SQL.",
           "jobLocation":{"address":{"addressLocality":"Bengaluru","addressCountry":"IN"}}}
    if deadline:
        obj["validThrough"] = deadline.isoformat()
    return f'<title>{title} at {company}</title><script type="application/ld+json">{json.dumps(obj)}</script><h1>{title} at {company}</h1>'

def test_structured_metadata_never_refreshes_old_listing():
    job = _make_job(posted_at=datetime.now(timezone.utc)-timedelta(days=5))
    posting = find_job_posting(page(), job)
    assert posting
    old = job.posted_at
    enrich_from_posting(job, posting)
    assert job.posted_at == old

def test_metadata_mismatch():
    assert find_job_posting(page(company="OtherCo"), _make_job()) is None

@pytest.mark.asyncio
async def test_structured_deadline_rejects_expired(monkeypatch):
    job = _make_job()
    monkeypatch.setattr(http_client, "get_text", AsyncMock(return_value=(200, job.apply_url, page(deadline=datetime.now(timezone.utc)-timedelta(days=1)))))
    assert not (await JobValidityVerificationAgent().verify(job)).is_valid

@pytest.mark.asyncio
async def test_official_search_resolves_verified_employer(monkeypatch):
    url = "https://job-boards.greenhouse.io/razorpay/jobs/12345"
    monkeypatch.setattr(http_client, "get_text", AsyncMock(return_value=(200, url, page())))
    result = await resolve_official_url(url)
    assert result and result.posted_at and result.company == "Razorpay"
    assert "India" in result.location and result.apply_url == url

@pytest.mark.asyncio
async def test_official_search_rejects_mismatched_employer(monkeypatch):
    url = "https://job-boards.greenhouse.io/razorpay/jobs/12345"
    monkeypatch.setattr(http_client, "get_text", AsyncMock(return_value=(200, url, page(company="Wrong"))))
    assert await resolve_official_url(url) is None

def test_tenant_mismatch():
    assert not is_valid_official_apply_url("https://boards.greenhouse.io/impostor/jobs/123", "Razorpay")[0]
    assert not employer_for_url("https://boards.greenhouse.io.evil.example/razorpay/jobs/123")

@pytest.mark.parametrize("location", ["United States", "Remote - US only", "Not specified"])
def test_location_filter(location):
    assert not EligibilityVerificationAgent(gemini=GeminiService(api_key="")).evaluate(_make_job(location=location)).is_eligible

def test_unpaid_and_wrong_role_filtered():
    agent = EligibilityVerificationAgent(gemini=GeminiService(api_key=""))
    assert not agent.evaluate(_make_job(description="Unpaid internship for MCA freshers")).is_eligible
    assert not agent.evaluate(_make_job(title="Mechanical Engineer")).is_eligible

def test_message_safe_and_short():
    agent = TelegramNotificationAgent(db=DatabaseService(uri=""))
    job = _build_verified_job(1)
    job.raw.title = "<script>" * 1000
    job.score.reason = "x" * 10000
    message = agent.format_job_message(job, 1)
    assert len(message) < 4096
    assert "<script>" not in message
    assert "not employer ATS score" in message
    assert agent.build_inline_keyboard(job).inline_keyboard[0][0].url == job.verification.final_apply_url

@pytest.mark.asyncio
async def test_one_real_delivery_command_format_mock(monkeypatch):
    agent = TelegramNotificationAgent(db=DatabaseService(uri=""))
    agent.token, agent.chat_id = "dummy", "-100123"
    bot = AsyncMock()
    bot.__aenter__.return_value = bot
    bot.send_message.return_value = Mock(message_id=99)
    monkeypatch.setattr("agents.telegram_agent.Bot", Mock(return_value=bot))
    assert await agent.send_test_message() == 99
    assert bot.send_message.await_count == 1
    assert "Delivery Test" in bot.send_message.call_args.kwargs["text"]
    assert "not a job recommendation" in bot.send_message.call_args.kwargs["text"]

@pytest.mark.asyncio
async def test_timeout_does_not_resend():
    agent = TelegramNotificationAgent(db=DatabaseService(uri=""))
    bot = AsyncMock()
    bot.send_message.side_effect = TimedOut()
    with pytest.raises(DeliveryUncertain):
        await agent._send_with_retry(bot, "test")
    assert bot.send_message.await_count == 1

@pytest.mark.asyncio
async def test_rejected_message_no_retry():
    agent = TelegramNotificationAgent(db=DatabaseService(uri=""))
    bot = AsyncMock()
    bot.send_message.side_effect = BadRequest("invalid chat")
    assert await agent._send_with_retry(bot, "test") is None
    assert bot.send_message.await_count == 1

@pytest.mark.asyncio
async def test_rate_limit_retries_only_definite_rejection(monkeypatch):
    monkeypatch.setattr("agents.telegram_agent.asyncio.sleep", AsyncMock())
    agent = TelegramNotificationAgent(db=DatabaseService(uri=""))
    bot = AsyncMock()
    bot.send_message.side_effect = [RetryAfter(1), Mock(message_id=100)]
    assert await agent._send_with_retry(bot, "test") == 100
    assert bot.send_message.await_count == 2

@pytest.mark.asyncio
async def test_actual_pipeline_notification_integration_mock(monkeypatch):
    from orchestrator import PlacementOrchestrator
    db = DatabaseService(uri="")
    monkeypatch.setattr(db, "ping", lambda: True)
    orch = PlacementOrchestrator(db=db, gemini=GeminiService(api_key=""))
    sample = _make_job(posted_at=datetime.now(timezone.utc)-timedelta(hours=2))
    monkeypatch.setattr(orch.platform_agent, "run", AsyncMock(return_value=[sample]))
    monkeypatch.setattr(orch.linkedin_agent, "run", AsyncMock(return_value=[]))
    monkeypatch.setattr(orch.mnc_agent, "run", AsyncMock(return_value=[]))
    monkeypatch.setattr("orchestrator.discover_official_jobs", AsyncMock(return_value=[]))
    monkeypatch.setattr(http_client, "get_text", AsyncMock(return_value=(200, sample.apply_url, page(age=2))))
    orch.telegram_agent.token, orch.telegram_agent.chat_id = "dummy", "-100123"
    bot = AsyncMock()
    bot.__aenter__.return_value = bot
    bot.send_message.return_value = Mock(message_id=77)
    monkeypatch.setattr("agents.telegram_agent.Bot", Mock(return_value=bot))
    monkeypatch.setattr("agents.telegram_agent.asyncio.sleep", AsyncMock())
    summary = await orch.run_pipeline()
    assert summary.recommended_count == 1 and summary.status == "completed"
    assert bot.send_message.await_count == 1
    assert bot.send_message.call_args.kwargs["reply_markup"].inline_keyboard[0][0].url == sample.apply_url
    second = await orch.run_pipeline()
    assert second.recommended_count == 0
    assert bot.send_message.await_count == 1

@pytest.mark.asyncio
async def test_uncertain_reservation_stays_deduped(monkeypatch):
    db = DatabaseService(uri="")
    agent = TelegramNotificationAgent(db=db)
    agent.token, agent.chat_id = "dummy", "-100123"
    bot = AsyncMock()
    bot.__aenter__.return_value = bot
    bot.send_message.side_effect = TimedOut()
    monkeypatch.setattr("agents.telegram_agent.Bot", Mock(return_value=bot))
    job = _build_verified_job(7)
    assert await agent.send_recommendations([job]) == 0
    assert job.notification_status == "delivery_uncertain"
    assert not db.reserve_notification_slot(job, 12)
    assert bot.send_message.await_count == 1


def test_workflow_yaml_and_shell_syntax():
    import subprocess
    from pathlib import Path
    import yaml
    workflow = yaml.load((Path(__file__).parents[1] / ".github/workflows/daily_jobs.yml").read_text(), Loader=yaml.BaseLoader)
    assert "push" in workflow["on"] and "workflow_dispatch" in workflow["on"]
    inputs = workflow["on"]["workflow_dispatch"]["inputs"]
    assert inputs["dry_run"]["default"] == "true" and inputs["test_message"]["default"] == "false"
    command = workflow["jobs"]["run-placement-ai"]["steps"][-1]
    assert "github.run_attempt == 1" in command["env"]["DELIVERY_SMOKE"]
    for provider in ("TAVILY", "SERPER"):
        canonical = f"SEARCH_API_KEY_{provider}"
        assert command["env"][canonical] == (
            "${{ secrets." + canonical + " || secrets." + provider + "_API_KEY }}"
        )
    assert "github.run_attempt == 1" in command["env"]["LIVE_JOB_SMOKE"]
    assert "github.event_name == 'push'" in command["env"]["LIVE_JOB_SMOKE"]
    subprocess.run(["bash", "-n"], input=command["run"], text=True, check=True)

@pytest.mark.asyncio
async def test_public_linkedin_resolves_only_matching_official_posting(monkeypatch):
    from sources.official_search_source import resolve_public_linkedin_job
    lead = _make_job(source_url="https://www.linkedin.com/jobs/view/software-engineer-123",
                     source_platform="LinkedIn Jobs")
    direct = "https://boards.greenhouse.io/razorpay/jobs/12345"
    async def fetch(url, **kwargs):
        if url == lead.source_url:
            return 200, url, f'<a href="{direct}">Apply on company website</a>'
        return 200, url, page()
    monkeypatch.setattr(http_client, "get_text", fetch)
    result = await resolve_public_linkedin_job(lead)
    assert result and result.apply_url == direct
    assert lead.source_url in result.raw_metadata["social_sources"]

@pytest.mark.asyncio
async def test_public_linkedin_no_external_link_does_not_invent_apply(monkeypatch):
    from sources.official_search_source import resolve_public_linkedin_job
    lead = _make_job(source_url="https://www.linkedin.com/jobs/view/software-engineer-123")
    monkeypatch.setattr(http_client, "get_text", AsyncMock(return_value=(200, lead.source_url, '<a href="https://evil.example/jobs/123">Apply</a>')))
    assert await resolve_public_linkedin_job(lead) is None
