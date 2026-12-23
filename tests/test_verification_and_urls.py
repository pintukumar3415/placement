from datetime import datetime, timedelta, timezone
import pytest

from agents.cross_verification_agent import IndependentCrossVerificationAgent
from agents.verification_agent import JobValidityVerificationAgent
from models.job import RawJob


@pytest.mark.asyncio
async def test_reject_generic_links_expired_and_fake_jobs():
    verif_agent = JobValidityVerificationAgent()
    cross_agent = IndependentCrossVerificationAgent()

    # Generic LinkedIn search URL -> Reject
    generic_linkedin = RawJob(
        title="Software Engineer",
        company="Google",
        source_platform="LinkedIn",
        source_url="https://www.linkedin.com/jobs/search?keywords=Software+Engineer",
        apply_url="https://www.linkedin.com/jobs/search?keywords=Software+Engineer",
    )
    res1 = await verif_agent.verify(generic_linkedin, check_live_url=False)
    assert res1.is_valid is False

    # Generic career homepage -> Reject
    generic_home = RawJob(
        title="Software Engineer",
        company="TCS",
        source_platform="TCS",
        source_url="https://www.tcs.com/careers",
        apply_url="https://www.tcs.com/careers",
    )
    res2 = await verif_agent.verify(generic_home, check_live_url=False)
    assert res2.is_valid is False

    # Expired application -> Reject
    expired = RawJob(
        job_id="999",
        title="Software Engineer",
        company="Postman",
        source_platform="Greenhouse",
        source_url="https://boards.greenhouse.io/postman/jobs/999",
        apply_url="https://boards.greenhouse.io/postman/jobs/999",
        deadline=datetime.now(timezone.utc) - timedelta(days=1),
    )
    res3 = await verif_agent.verify(expired, check_live_url=False)
    assert res3.is_valid is False

    # Fake/suspicious job -> Reject
    fake = RawJob(
        job_id="888",
        title="Junior Developer",
        company="FakeTech",
        description="Pay registration fee of Rs 500 to apply.",
        source_platform="Web",
        source_url="https://boards.greenhouse.io/faketech/jobs/888",
        apply_url="https://boards.greenhouse.io/faketech/jobs/888",
    )
    res4 = await verif_agent.verify(fake, check_live_url=False)
    assert res4.is_valid is False

    # Valid official Greenhouse vacancy -> Accept & Cross-verify
    valid = RawJob(
        job_id="777",
        title="Associate Software Engineer",
        company="Razorpay",
        description="We are hiring freshers.",
        source_platform="Greenhouse",
        source_url="https://boards.greenhouse.io/razorpay/jobs/777",
        apply_url="https://boards.greenhouse.io/razorpay/jobs/777",
    )
    res5 = await verif_agent.verify(valid, check_live_url=False)
    assert res5.is_valid is True
    res5_cross = await cross_agent.cross_verify(valid, res5, check_live_url=False)
    assert res5_cross.is_valid is True
    assert res5_cross.cross_verified is False
