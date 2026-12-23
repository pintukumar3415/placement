import asyncio
import uuid
from datetime import datetime, timezone
from typing import List, Optional

from agents.cross_verification_agent import IndependentCrossVerificationAgent
from agents.deduplication_agent import DuplicateDetectionAgent
from agents.eligibility_agent import EligibilityVerificationAgent
from agents.freshness_agent import FreshnessVerificationAgent
from agents.linkedin_discovery_agent import LinkedInDiscoveryAgent
from agents.instagram_discovery_agent import InstagramDiscoveryAgent
from agents.mnc_discovery_agent import MNCDiscoveryAgent
from agents.platform_discovery_agent import PlatformDiscoveryAgent
from agents.recommendation_agent import IntelligentRecommendationAgent
from agents.salary_company_agent import SalaryAndCompanyAgent
from agents.telegram_agent import TelegramNotificationAgent
from agents.verification_agent import JobValidityVerificationAgent
from config.settings import get_settings
from models.job import AgentRunSummary, DailyStats, RawJob, VerifiedJob
from services.database import DatabaseService
from services.gemini_service import GeminiService
from utils.date_utils import today_ist_str
from utils.logger import get_logger
from utils.text_utils import compute_content_hash
from utils.url_utils import canonicalize_url

logger = get_logger("orchestrator")


class PlacementOrchestrator:
    """Central 10-agent orchestrator for Placement AI."""

    def __init__(self, db: Optional[DatabaseService] = None, gemini: Optional[GeminiService] = None) -> None:
        self.settings = get_settings()
        self.db = db or DatabaseService()
        self.gemini = gemini or GeminiService()

        self.platform_agent = PlatformDiscoveryAgent()
        self.linkedin_agent = LinkedInDiscoveryAgent()
        self.instagram_agent = InstagramDiscoveryAgent()
        self.mnc_agent = MNCDiscoveryAgent()
        self.verification_agent = JobValidityVerificationAgent()
        self.cross_verification_agent = IndependentCrossVerificationAgent()
        self.freshness_agent = FreshnessVerificationAgent()
        self.eligibility_agent = EligibilityVerificationAgent(gemini=self.gemini)
        self.salary_company_agent = SalaryAndCompanyAgent(db=self.db, gemini=self.gemini)
        self.dedup_agent = DuplicateDetectionAgent(db=self.db)
        self.recommendation_agent = IntelligentRecommendationAgent(gemini=self.gemini)
        self.telegram_agent = TelegramNotificationAgent(db=self.db)

    async def run_pipeline(
        self,
        run_type: str = "manual",
        dry_run: bool = False,
        send_notifications: bool = True,
        check_live_urls: bool = True,
        max_candidates_to_verify: int = 40,
    ) -> AgentRunSummary:
        run_id = str(uuid.uuid4())[:8]
        summary = AgentRunSummary(run_id=run_id, run_type=run_type)
        date_str = today_ist_str()

        logger.info(f"Starting Placement AI run {run_id} (type={run_type}, dry_run={dry_run})")

        # Check daily limit before doing heavy work
        already_sent_today = self.db.get_daily_sent_count(date_str)
        if send_notifications and not dry_run and already_sent_today >= self.settings.MAX_DAILY_JOBS:
            logger.info(f"Daily notification limit ({self.settings.MAX_DAILY_JOBS}) already reached for {date_str}.")
            summary.status = "skipped_daily_limit"
            summary.completed_at = datetime.now(timezone.utc)
            return summary

        # 1. Concurrent discovery from platforms, LinkedIn (Search API), and MNC career portals
        if send_notifications and not dry_run and not self.db.ping():
            summary.status = "failed"
            summary.errors.append("Persistent MongoDB unavailable; refusing to send duplicate-prone alerts")
            return summary

        discovery_results = await asyncio.gather(
            self.platform_agent.run(),
            self.linkedin_agent.run(),
            self.mnc_agent.run(),
            *([self.instagram_agent.run()] if self.settings.ENABLE_INSTAGRAM_DISCOVERY else []),
            return_exceptions=True,
        )
        all_raw: List[RawJob] = []
        for result in discovery_results:
            if isinstance(result, Exception):
                summary.errors.append(f"Discovery failed: {type(result).__name__}")
            else:
                all_raw.extend(result)
        if not all_raw and all(isinstance(r, Exception) for r in discovery_results):
            summary.status = "failed"
            return summary
        summary.jobs_discovered = len(all_raw)
        # Social posts are leads, not proof of an active vacancy. Match exact
        # official application URLs against the independently discovered ATS jobs.
        official = {canonicalize_url(j.apply_url): j for j in all_raw if j.apply_url and j.is_mnc_direct}
        for lead in all_raw:
            for link in lead.raw_metadata.get("external_links", []):
                match = official.get(canonicalize_url(link.rstrip(".,)")))
                if match:
                    match.raw_metadata.setdefault("social_sources", []).append(lead.source_url)
        all_raw = [j for j in all_raw if j.apply_url]


        # 2. In-batch deduplication
        unique_raw, dup_count = self.dedup_agent.deduplicate_raw_batch(all_raw)
        summary.duplicates_removed += dup_count

        # 3. Strict 72-hour freshness filter + deterministic eligibility pre-filter
        fresh_candidates: List[tuple[RawJob, object, object]] = []
        invalid_count = 0
        for job in unique_raw:
            fresh = self.freshness_agent.evaluate(job)
            if not fresh.is_fresh:
                invalid_count += 1
                continue
            pre_elig = self.eligibility_agent.evaluate(job, use_ai=False)
            if not pre_elig.is_eligible:
                invalid_count += 1
                continue
            fresh_candidates.append((job, fresh, pre_elig))

        # Prioritize freshest (<=24h), direct MNC jobs, and highest skill match before live URL checks
        fresh_candidates.sort(
            key=lambda item: (item[1].priority_tier, not item[0].is_mnc_direct, -len(item[2].matched_skills))
        )
        fresh_candidates = fresh_candidates[:max_candidates_to_verify]

        # 4. AI Eligibility refinement, Validity Verification, Cross-Verification, Salary & Company
        verified_jobs: List[VerifiedJob] = []
        eligible_count = 0

        for job, fresh, pre_elig in fresh_candidates:
            elig = pre_elig
            eligible_count += 1

            verif = await self.verification_agent.verify(job, check_live_url=check_live_urls)
            if not verif.is_valid:
                invalid_count += 1
                continue

            if self.settings.ENABLE_CROSS_VERIFICATION:
                verif = await self.cross_verification_agent.cross_verify(
                    job, verif, check_live_url=check_live_urls
                )
                if not verif.is_valid:
                    invalid_count += 1
                    continue

            if job.raw_metadata.get("social_sources"):
                verif.evidence.append("Matching official vacancy URL also found in social search")
            salary_info, company_info = self.salary_company_agent.evaluate(job)
            c_url = canonicalize_url(verif.final_apply_url or job.apply_url or job.source_url)
            c_hash = compute_content_hash(job.company, job.title, job.location, job.description)

            vjob = VerifiedJob(
                raw=job,
                verification=verif,
                freshness=fresh,
                eligibility=elig,
                salary=salary_info,
                company_info=company_info,
                content_hash=c_hash,
                canonical_url=c_url,
            )
            verified_jobs.append(vjob)

        summary.verified_jobs = len(verified_jobs)
        summary.eligible_jobs = eligible_count
        summary.invalid_removed = invalid_count

        # 5. Permanent MongoDB duplicate check
        unseen_jobs, hist_dups = self.dedup_agent.filter_previously_sent(verified_jobs)
        summary.duplicates_removed += hist_dups

        # 6. Score & select top 3-4 jobs
        remaining_daily = max(0, self.settings.MAX_DAILY_JOBS - already_sent_today)
        run_cap = min(self.settings.MAX_JOBS_PER_RUN, remaining_daily) if send_notifications and not dry_run else self.settings.MAX_JOBS_PER_RUN
        top_jobs = self.recommendation_agent.select_top_jobs(
            unseen_jobs, max_count=run_cap, use_ai_summary=self.gemini.is_configured
        )

        # 7. Final freshness recheck immediately before delivery
        final_jobs: List[VerifiedJob] = []
        for job in top_jobs:
            recheck = self.freshness_agent.evaluate(job.raw)
            if recheck.is_fresh:
                job.freshness = recheck
                final_jobs.append(job)

        # 8. Deliver to Telegram
        sent_count = 0
        if send_notifications:
            sent_count = await self.telegram_agent.send_recommendations(final_jobs, dry_run=dry_run)
        summary.recommended_count = sent_count
        if send_notifications and not dry_run and sent_count < len(final_jobs):
            summary.errors.append("Some selected jobs were not delivered; check Telegram logs")

        # 9. Update daily statistics & run log
        if not dry_run:
            delivered = [j for j in final_jobs if j.notification_status == "sent"]
            mnc_count = sum(1 for j in delivered if j.company_info.is_mnc_or_reputed)
            sal_count = sum(1 for j in delivered if j.salary.salary_type != "Not Disclosed")
            score_sum = sum(j.score.total_score for j in delivered)
            self.db.update_daily_stats(
                DailyStats(
                    date=date_str,
                    jobs_discovered=summary.jobs_discovered,
                    verified_jobs=summary.verified_jobs,
                    eligible_fresher_jobs=summary.eligible_jobs,
                    mnc_opportunities=mnc_count,
                    jobs_with_salary=sal_count,
                    total_score_sum=score_sum,
                    duplicates_removed=summary.duplicates_removed,
                    invalid_jobs_removed=summary.invalid_removed,
                )
            )
            if run_type == "evening" and send_notifications:
                stats = self.db.get_daily_stats(date_str)
                if not await self.telegram_agent.send_daily_report(stats, dry_run=dry_run):
                    summary.errors.append("Daily Telegram report was not delivered")

        summary.status = "failed" if summary.errors else "completed"
        summary.completed_at = datetime.now(timezone.utc)
        if not dry_run:
            self.db.save_agent_run(summary)

        logger.info(
            f"Run {run_id} finished: discovered={summary.jobs_discovered}, "
            f"verified={summary.verified_jobs}, sent={summary.recommended_count}"
        )
        return summary
