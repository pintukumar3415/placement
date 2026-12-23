from urllib.parse import urlparse
import re
from utils.job_page import find_job_posting

from bs4 import BeautifulSoup

from models.job import RawJob, VerificationResult
from services.http_client import http_client
from utils.logger import get_logger
from utils.url_utils import is_valid_official_apply_url

logger = get_logger("agents.cross_verification")


class IndependentCrossVerificationAgent:
    """
    Agent 4: Performs a second independent verification of company, role,
    location, final redirected URL, and resolves third-party discovery URLs
    to direct official employer application links when possible.
    """

    async def cross_verify(
        self, job: RawJob, initial: VerificationResult, check_live_url: bool = True
    ) -> VerificationResult:
        if not initial.is_valid:
            return initial

        evidence = list(initial.evidence)
        final_url = initial.final_apply_url or job.apply_url or job.source_url

        if check_live_url and final_url:
            status, resolved_url, html = await http_client.get_text(final_url, use_cache=False)
            if status != 200 or not html:
                return VerificationResult(
                    is_valid=False,
                    is_active=False,
                    is_official_link=False,
                    cross_verified=True,
                    rejection_reason=f"Cross-verification failed: HTTP {status}",
                )

            if status == 200 and html:
                final_url = resolved_url
                soup = BeautifulSoup(html[:30000], "lxml")
                page_title = (soup.title.string if soup.title and soup.title.string else "").lower()
                body_text = soup.get_text(separator=" ", strip=True)[:5000].lower()

                # Check if page actually references the company or role
                company_tokens = [t.lower() for t in job.company.split() if len(t) > 2]
                title_tokens = [t.lower() for t in job.title.split() if len(t) > 2]

                posting = find_job_posting(html, job)
                searchable = page_title + " " + body_text
                company_match = bool(company_tokens) and all(re.search(r"(?<![a-z0-9])" + re.escape(t) + r"(?![a-z0-9])", searchable) for t in company_tokens)
                role_match = bool(title_tokens) and sum(bool(re.search(r"(?<![a-z0-9])" + re.escape(t) + r"(?![a-z0-9])", searchable)) for t in title_tokens) / len(title_tokens) >= 0.75
                if posting:
                    company_match = role_match = True

                if not company_match or not role_match:
                    return VerificationResult(
                        is_valid=False,
                        is_active=False,
                        is_official_link=False,
                        cross_verified=True,
                        rejection_reason="Cross-verification mismatch: page content does not match company or role",
                    )

                evidence.append("Cross-checked company & role presence on final URL")

        ok, reason = is_valid_official_apply_url(final_url, job.company)
        if not ok:
            return VerificationResult(
                is_valid=False,
                is_active=False,
                is_official_link=False,
                cross_verified=True,
                rejection_reason=f"Cross-verification URL check failed: {reason}",
            )

        return VerificationResult(
            is_valid=True,
            is_active=True,
            is_official_link=True,
            final_apply_url=final_url,
            official_job_id=initial.official_job_id or job.job_id,
            confidence=min(1.0, initial.confidence + 0.1),
            cross_verified=check_live_url,
            evidence=evidence,
        )
