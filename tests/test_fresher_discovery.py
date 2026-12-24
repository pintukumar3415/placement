from datetime import datetime, timedelta, timezone
from agents.freshness_agent import FreshnessVerificationAgent
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock, patch

from agents.eligibility_agent import EligibilityVerificationAgent
from agents.telegram_agent import TelegramNotificationAgent
from config.settings import get_settings
from models.job import DailyStats, RawJob
from sources.mnc_career_source import MNCCareerSource


class TestFresherDiscovery(IsolatedAsyncioTestCase):
    def setUp(self):
        self.agent = EligibilityVerificationAgent(gemini=Mock())

    def test_fresher_titles_and_resume(self):
        for title in ("SWE Intern", "MERN Intern", "GenAI Intern", "Front-End Intern"):
            job = RawJob(title=title, company="Example", location="Kolkata",
                         source_platform="test", source_url="", description="PostgreSQL and Tailwind CSS")
            result = self.agent.evaluate(job, use_ai=False)
            self.assertTrue(result.is_eligible, title)
            self.assertIn("PostgreSQL", result.matched_skills)
            job.title = "Senior " + title
            self.assertFalse(self.agent.evaluate(job, use_ai=False).is_eligible)

    async def test_amazon_optional_vs_required(self):
        item = dict(title="Software Development Engineer Intern", location="India",
                    preferred_qualifications="2 years of experience")
        with patch("sources.mnc_career_source.http_client.get_json", new_callable=AsyncMock) as fetch:
            fetch.return_value = {"jobs": [item, dict(item, basic_qualifications="4 years of experience")]}
            optional, mandatory = await MNCCareerSource()._fetch_amazon_india()
        self.assertTrue(self.agent.evaluate(optional, use_ai=False).is_eligible)
        self.assertFalse(self.agent.evaluate(mandatory, use_ai=False).is_eligible)

    def test_empty_report(self):
        stats = DailyStats(date="2026-12-25", unknown_date=2, eligibility_rejected=35, history_matches=3)
        agent = Mock(settings=get_settings())
        report = TelegramNotificationAgent.format_daily_report(agent, stats)
        for line in ("Missing or invalid date: 2", "Failed eligibility checks: 35",
                     "Matched notification history: 3"):
            self.assertIn(line, report)
        stats.recommended_jobs = 1
        self.assertNotIn("No new alerts", TelegramNotificationAgent.format_daily_report(agent, stats))

    def test_no_age_cutoff(self):
        now = datetime(2026, 12, 25, tzinfo=timezone.utc)
        agent = FreshnessVerificationAgent()
        for hours, allowed in [(72, True), (192, True), (336, True), (337, True), (8760, True), (-1, False)]:
            job = RawJob(title="SWE Intern", company="Example", source_platform="test",
                         source_url="", posted_at=now - timedelta(hours=hours))
            result = agent.evaluate(job, reference_utc=now)
            self.assertEqual(result.is_fresh, allowed)
            if allowed:
                self.assertEqual(result.priority_tier, 3 if hours == 72 else 4)

    def test_campus_role_requires_cs_evidence(self):
        job = RawJob(title="Graduate Engineer Trainee", company="Example", location="India",
                     source_platform="test", source_url="", description="Mechanical design")
        self.assertFalse(self.agent.evaluate(job, use_ai=False).is_eligible)
        job.description = "Software development with Java and SQL, MCA accepted"
        self.assertTrue(self.agent.evaluate(job, use_ai=False).is_eligible)
        job.description += ". Requires 3 years of experience."
        self.assertFalse(self.agent.evaluate(job, use_ai=False).is_eligible)
        job.title = "Sales Intern"
        job.description = "SQL"
        self.assertFalse(self.agent.evaluate(job, use_ai=False).is_eligible)

    def test_cs_field_without_named_degree(self):
        job = RawJob(title="Software Engineer", company="Example", source_platform="test",
                     source_url="", description="Degree in Computer Science or IT")
        result = self.agent.evaluate(job, use_ai=False)
        self.assertTrue(result.is_eligible and result.cs_degree_match)
        job.description = "Python, SQL"
        self.assertTrue(self.agent.evaluate(job, use_ai=False).is_eligible)
        job.qualification_raw = "Degree in Mechanical Engineering required"
        self.assertFalse(self.agent.evaluate(job, use_ai=False).is_eligible)

    def test_numeric_engineer_levels(self):
        job = RawJob(title="Software Development Engineer 2, Frontend", company="Example",
                     source_platform="test", source_url="", description="React and JavaScript")
        self.assertFalse(self.agent.evaluate(job, use_ai=False).is_eligible)
        job.title = "Software Engineer I"
        self.assertTrue(self.agent.evaluate(job, use_ai=False).is_eligible)
