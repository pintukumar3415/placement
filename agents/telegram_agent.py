import asyncio
from html import escape
from typing import List, Optional
from datetime import datetime, timezone
from urllib.parse import urlsplit

from telegram import Bot, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.constants import ParseMode
from telegram.error import RetryAfter, TelegramError, NetworkError, BadRequest, Forbidden, InvalidToken

from agents.freshness_agent import FreshnessVerificationAgent
from config.settings import get_settings
from models.job import DailyStats, VerifiedJob
from services.database import DatabaseService
from utils.logger import get_logger

logger = get_logger("agents.telegram")


class DeliveryUncertain(Exception):
    """The request might have succeeded; never automatically resend it."""


def _safe(value: str, limit: int = 200) -> str:
    return escape(str(value or "Not specified")[:limit])


def _https(url: str) -> bool:
    try:
        p = urlsplit(url)
        return p.scheme == "https" and bool(p.hostname) and not p.username and not p.password and p.port in (None, 443)
    except ValueError:
        return False


class TelegramNotificationAgent:
    """
    Agent 10: Formats and delivers verified top recommendations to Telegram
    with inline Apply Now buttons, atomic slot reservation, and daily reports.
    """

    def __init__(self, db: Optional[DatabaseService] = None) -> None:
        self.settings = get_settings()
        self.db = db or DatabaseService()
        self.token = (self.settings.TELEGRAM_BOT_TOKEN or "").strip()
        self.chat_id = (self.settings.target_telegram_chat_id or "").strip()

    def format_job_message(self, job: VerifiedJob, rank_index: int) -> str:
        req = ", ".join(job.eligibility.required_skills) or "See the official JD"
        matched = ", ".join(job.eligibility.matched_skills) or "None identified in available JD"
        missing = ", ".join(job.eligibility.missing_skills) or "None identified; review JD"
        deadline = job.raw.deadline_raw or (job.raw.deadline.strftime("%d %b %Y") if job.raw.deadline else "Not disclosed")
        verified = "Verified Active Vacancy — employer page & cross-check" if job.verification.cross_verified else "Official link checked; independent check unavailable"
        salary = job.salary.display_text
        if job.salary.salary_type == "Estimated":
            salary += " (estimate, not an offer)"
        # Per-field bounds preserve valid HTML and keep below Telegram's 4096
        # parsed-character limit even with hostile or very long job text.
        return (
            f"🚀 <b>TOP JOB RECOMMENDATION #{rank_index:02d}</b>\n\n"
            f"🏢 <b>{_safe(job.raw.company, 100)}</b>\n"
            f"💼 <b>{_safe(job.raw.title, 180)}</b>\n"
            f"📍 {_safe(job.raw.location, 160)} | {_safe(job.raw.work_mode, 60)}\n"
            f"📋 {_safe(job.raw.job_type, 60)}\n"
            f"💰 <b>Salary:</b> {_safe(salary, 120)}\n"
            f"🎓 <b>Qualification:</b> {_safe(job.eligibility.qualification_text, 180)}\n"
            f"📅 <b>Batch:</b> {_safe(job.eligibility.eligible_batch, 120)}\n"
            f"👨‍💻 <b>Experience:</b> {_safe(job.eligibility.experience_text, 160)}\n"
            f"🕒 <b>Posted:</b> {_safe(job.freshness.posted_label, 120)} (last 72 hours)\n"
            f"⏳ <b>Deadline:</b> {_safe(deadline, 120)}\n"
            f"🎯 <b>Profile Match:</b> {job.score.total_score:g}/100 (heuristic, not employer ATS score)\n\n"
            f"🛠 <b>Skills:</b> {_safe(req, 240)}\n"
            f"✅ <b>Matched:</b> {_safe(matched, 200)}\n"
            f"⚠️ <b>Improve / review:</b> {_safe(missing, 200)}\n"
            f"📝 <b>Role summary:</b> {_safe(job.score.concise_job_summary, 360)}\n"
            f"⭐ <b>Why this role:</b> {_safe(job.score.reason, 300)}\n\n"
            f"🛡 <b>Verification:</b> {verified}\n"
            f"🔍 <b>Source:</b> {_safe(job.raw.source_platform, 100)}\n"
            f"💰 <b>Salary evidence:</b> {_safe(job.salary.source_name or 'Not disclosed', 100)}\n"
            f"🔗 <b>Direct application:</b> Use the Apply Now button below. "
            f"Verify the final criteria on the employer page before applying."
        )

    def build_inline_keyboard(self, job: VerifiedJob) -> InlineKeyboardMarkup:
        from utils.url_utils import is_valid_official_apply_url
        apply_url = job.verification.final_apply_url
        if not is_valid_official_apply_url(apply_url, job.raw.company)[0]:
            raise ValueError("Invalid official application link")
        buttons = [[InlineKeyboardButton("Apply Now", url=apply_url)]]
        source_url = job.raw.source_url
        if _https(source_url) and source_url != apply_url and is_valid_official_apply_url(source_url, job.raw.company)[0]:
            buttons.append([InlineKeyboardButton("Official Job Description", url=source_url)])
        if job.salary.source_url and _https(job.salary.source_url) and job.salary.source_url != apply_url:
            buttons.append([InlineKeyboardButton("Salary Evidence", url=job.salary.source_url)])
        return InlineKeyboardMarkup(buttons)

    def format_daily_report(self, stats: DailyStats) -> str:
        avg_score = round(stats.total_score_sum / stats.recommended_jobs, 1) if stats.recommended_jobs else 0.0
        details = ""
        if not stats.recommended_jobs:
            details = (
                f"\n\n<b>No new alerts</b>\n"
                f"Older than 72 hours: {stats.too_old}\n"
                f"Missing or invalid date: {stats.unknown_date}\n"
                f"Failed eligibility checks: {stats.eligibility_rejected}\n"
                f"Matched notification history: {stats.history_matches}\n"
                "Only new, verified matches qualify for delivery."
            )
        return (
            f"📊 <b>DAILY PLACEMENT REPORT</b>\n\n"
            f"📅 <b>Date:</b> {escape(stats.date)}\n"
            f"🔍 <b>Jobs Discovered:</b> {stats.jobs_discovered}\n"
            f"✅ <b>Verified Jobs:</b> {stats.verified_jobs}\n"
            f"🎓 <b>Eligible Fresher Jobs:</b> {stats.eligible_fresher_jobs}\n"
            f"🚀 <b>Recommended Jobs:</b> {stats.recommended_jobs}\n"
            f"🏢 <b>MNC Opportunities:</b> {stats.mnc_opportunities}\n"
            f"💰 <b>Jobs With Salary Information:</b> {stats.jobs_with_salary}\n"
            f"⭐ <b>Average Recommendation Score:</b> {avg_score}/100\n"
            f"🚫 <b>Duplicate Jobs Removed:</b> {stats.duplicates_removed}\n"
            f"❌ <b>Invalid Jobs Removed:</b> {stats.invalid_jobs_removed}\n"
            f"🎯 <b>Daily Target:</b> Approximately {self.settings.TARGET_DAILY_JOBS} high-quality jobs{details}"
        )

    async def test_connection(self) -> bool:
        if not self.token or not self.chat_id:
            logger.error("TELEGRAM_BOT_TOKEN or TELEGRAM_CHANNEL_ID/TELEGRAM_CHAT_ID is missing.")
            return False
        try:
            async with Bot(token=self.token) as bot:
                me = await bot.get_me()
                chat = await bot.get_chat(self.chat_id)
                if chat.type == "channel":
                    member = await bot.get_chat_member(chat.id, me.id)
                    if member.status != "creator" and not getattr(member, "can_post_messages", False):
                        logger.error("Bot lacks channel posting permissions")
                        return False
                logger.info(f"Connected to Telegram Bot @{me.username}; target chat accessible")
                return True
        except (TelegramError, ValueError) as exc:
            logger.error(f"Telegram connectivity failed: {type(exc).__name__}")
            return False

    async def _send_with_retry(self, bot: Bot, text: str, reply_markup: Optional[InlineKeyboardMarkup] = None) -> Optional[int]:
        for attempt in range(3):
            try:
                msg = await bot.send_message(
                    chat_id=self.chat_id,
                    text=text,
                    parse_mode=ParseMode.HTML,
                    disable_web_page_preview=True,
                    reply_markup=reply_markup,
                )
                return msg.message_id
            except RetryAfter as exc:
                delay = exc.retry_after.total_seconds() if hasattr(exc.retry_after, "total_seconds") else float(exc.retry_after)
                if delay > 60:
                    logger.warning("Telegram rate limit exceeds retry budget")
                    return None
                await asyncio.sleep(delay + 1.0)
            except (BadRequest, Forbidden, InvalidToken) as exc:
                logger.error("Telegram rejected send: %s", type(exc).__name__)
                return None
            except NetworkError as exc:
                logger.error("Telegram delivery uncertain: %s; no automatic retry", type(exc).__name__)
                raise DeliveryUncertain() from exc
            except TelegramError as exc:
                logger.error("Telegram send rejected: %s", type(exc).__name__)
                return None
        return None

    async def send_test_message(self) -> Optional[int]:
        """Explicit one-message smoke test; never consumes job quota."""
        if not self.token or not self.chat_id:
            return None
        try:
            async with Bot(token=self.token) as bot:
                text = ("✅ <b>Placement AI — Delivery Test</b>\n\n"
                        "Telegram formatting and notification delivery are being tested. "
                        "This is a test message, not a job recommendation.\n"
                        "No action is required.")
                keyboard = InlineKeyboardMarkup([[InlineKeyboardButton(
                    "View project (test link)", url="https://github.com/pintukumar3415/placement")]])
                message_id = await self._send_with_retry(bot, text, keyboard)
                if message_id is not None:
                    logger.info("Telegram test accepted; message_id=%s", message_id)
                return message_id
        except (TelegramError, ValueError, DeliveryUncertain) as exc:
            logger.error("Telegram test failed or uncertain: %s", type(exc).__name__)
            return None

    async def send_recommendations(self, jobs: List[VerifiedJob], dry_run: bool = False) -> int:
        max_per_run = self.settings.MAX_JOBS_PER_RUN
        max_daily = self.settings.MAX_DAILY_JOBS

        freshness = FreshnessVerificationAgent()
        to_send = []
        for job in jobs:
            job.freshness = freshness.evaluate(job.raw)
            if job.freshness.is_fresh:
                to_send.append(job)
            if len(to_send) >= max_per_run:
                break
        if not to_send:
            logger.info("No eligible verified jobs to send.")
            return 0

        if dry_run:
            for idx, job in enumerate(to_send, start=1):
                logger.info(f"[DRY-RUN] Would send #{idx}: {job.raw.company} - {job.raw.title} ({job.score.total_score}/100)")
            return len(to_send)

        if not self.token or not self.chat_id:
            logger.error("Cannot send Telegram notifications: missing bot token or chat/channel ID.")
            return 0

        sent_count = 0
        async with Bot(token=self.token) as bot:
            for idx, job in enumerate(to_send, start=1):
                job.freshness = freshness.evaluate(job.raw)
                if not (job.verification.is_valid and job.verification.is_active and job.verification.is_official_link and job.freshness.is_fresh and job.eligibility.is_eligible):
                    logger.warning("Rejected unsafe delivery candidate")
                    continue
                try:
                    text = self.format_job_message(job, idx)
                    markup = self.build_inline_keyboard(job)
                except ValueError:
                    logger.warning("Skipping unsafe apply button")
                    continue
                if not self.db.reserve_notification_slot(job, max_daily_jobs=max_daily):
                    logger.info("Skipping duplicate or daily cap")
                    continue
                try:
                    msg_id = await self._send_with_retry(bot, text, reply_markup=markup)
                except DeliveryUncertain:
                    # Preserve reservation: a timeout could hide a successful post.
                    job.notification_status = "delivery_uncertain"
                    self.db.mark_notification_uncertain(job.content_hash)
                    continue
                if msg_id is not None:
                    job.notification_status = "sent"
                    job.telegram_message_id = msg_id
                    job.notified_at = datetime.now(timezone.utc)
                    self.db.mark_notification_sent(job.content_hash, msg_id)
                    self.db.save_verified_job(job)
                    sent_count += 1
                    logger.info("Telegram accepted job alert; message_id=%s", msg_id)
                    await asyncio.sleep(1.0)
                else:
                    self.db.release_notification_slot(job.content_hash)

        return sent_count

    async def send_daily_report(self, stats: DailyStats, dry_run: bool = False) -> bool:
        text = self.format_daily_report(stats)
        if dry_run:
            logger.info(f"[DRY-RUN] Daily Report:\n{text}")
            return True
        if not self.token or not self.chat_id:
            return False
        try:
            async with Bot(token=self.token) as bot:
                return await self._send_with_retry(bot, text) is not None
        except (TelegramError, DeliveryUncertain):
            return False
