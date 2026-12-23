import re
from datetime import datetime, timezone
from typing import List, Tuple

from models.job import RawJob, VerificationResult
from services.http_client import http_client
from utils.date_utils import parse_posting_date
from utils.logger import get_logger
from utils.url_utils import is_valid_official_apply_url
from utils.job_page import find_job_posting, enrich_from_posting
from bs4 import BeautifulSoup

logger = get_logger("agents.verification")

CLOSED_JOB_PHRASES = [
    "no longer accepting applications",
    "this job is no longer available",
    "position has been filled",
    "job has expired",
    "application closed",
    "applications are closed",
    "this opening has closed",
    "sorry, this job is closed",
    "page not found",
    "vacancy is closed",
]

SUSPICIOUS_PHRASES = [
    "registration fee",
    "pay to apply",
    "security deposit",
    "whatsapp your resume for fee",
    "guaranteed job placement fee",
]


class JobValidityVerificationAgent:
    """
    Agent 3: Independently verifies whether a vacancy is active, legitimate,
    not expired, and has a valid official employer application link.
    """

    def _check_deadline(self, job: RawJob) -> Tuple[bool, str]:
        if job.deadline:
            dl = job.deadline if job.deadline.tzinfo else job.deadline.replace(tzinfo=timezone.utc)
            if dl < datetime.now(timezone.utc):
                return False, f"Application deadline passed ({dl.isoformat()})"
        if job.deadline_raw:
            parsed = parse_posting_date(job.deadline_raw)
            if parsed and parsed < datetime.now(timezone.utc):
                return False, f"Application deadline passed ({job.deadline_raw})"
        return True, ""

    def _check_text_signals(self, text: str) -> Tuple[bool, str]:
        lower = text.lower()
        for phrase in CLOSED_JOB_PHRASES:
            if phrase in lower:
                return False, f"Vacancy appears closed/expired ('{phrase}')"
        for phrase in SUSPICIOUS_PHRASES:
            if phrase in lower and not re.search(r"(?:no|never|not charge|do not charge|without)\s+(?:any\s+|a\s+|an\s+)?"+re.escape(phrase), lower):
                return False, f"Suspicious/fraudulent indicator ('{phrase}')"
        return True, ""

    async def verify(self, job: RawJob, check_live_url: bool = True, use_cache: bool = True) -> VerificationResult:
        evidence: List[str] = []
        target_url = job.apply_url or job.source_url

        # 1. Check deadline
        dl_ok, dl_reason = self._check_deadline(job)
        if not dl_ok:
            return VerificationResult(is_valid=False, is_active=False, rejection_reason=dl_reason)

        # 2. Check text signals in description/title
        txt_ok, txt_reason = self._check_text_signals(f"{job.title} {job.description}")
        if not txt_ok:
            return VerificationResult(is_valid=False, is_active=False, rejection_reason=txt_reason)

        # 3. Validate official application link structure
        url_ok, url_reason = is_valid_official_apply_url(target_url, job.company)
        if not url_ok:
            return VerificationResult(
                is_valid=False,
                is_active=False,
                is_official_link=False,
                rejection_reason=url_reason,
            )
        evidence.append(url_reason)

        # 4. Live URL verification (never treat HTTP 200 alone as sufficient)
        final_url = target_url
        if check_live_url:
            status, resolved_url, html = await http_client.get_text(target_url, use_cache=use_cache)
            if status in (404, 410):
                return VerificationResult(
                    is_valid=False,
                    is_active=False,
                    is_official_link=True,
                    rejection_reason=f"Official apply URL returned HTTP {status}",
                )
            if status == 200 and html:
                final_url = resolved_url
                live_text = BeautifulSoup(html, "lxml").get_text(" ", strip=True)
                live_ok, live_reason = self._check_text_signals(live_text[:25000])
                if not live_ok:
                    return VerificationResult(
                        is_valid=False,
                        is_active=False,
                        is_official_link=True,
                        rejection_reason=live_reason,
                    )
                # Confirm resolved URL is still official
                res_ok, res_reason = is_valid_official_apply_url(final_url, job.company)
                if not res_ok:
                    return VerificationResult(
                        is_valid=False,
                        is_active=False,
                        is_official_link=False,
                        rejection_reason=f"Redirected to non-official URL: {res_reason}",
                    )
                posting = find_job_posting(html, job)
                if posting:
                    enrich_from_posting(job, posting)
                    dl_ok, dl_reason = self._check_deadline(job)
                    if not dl_ok:
                        return VerificationResult(is_valid=False, rejection_reason=dl_reason)
                    evidence.append("Employer JobPosting metadata matched")
                evidence.append("Live page accessible; no closed/expired markers")
            else:
                return VerificationResult(is_valid=False, rejection_reason=f"Live vacancy not confirmed (HTTP {status})")

        if not job.company or len(job.company.strip()) < 2:
            return VerificationResult(is_valid=False, rejection_reason="Missing or invalid company name")

        return VerificationResult(
            is_valid=True,
            is_active=True,
            is_official_link=True,
            final_apply_url=final_url,
            official_job_id=job.job_id,
            confidence=0.85,
            evidence=evidence,
        )
