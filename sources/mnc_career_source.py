import asyncio
from typing import List

from config.settings import load_companies
from models.job import RawJob
from services.http_client import http_client
from sources.base_source import JobSourceAdapter
from utils.date_utils import parse_posting_date
from utils.logger import get_logger
from utils.text_utils import strip_html

logger = get_logger("sources.mnc_careers")


class MNCCareerSource(JobSourceAdapter):
    """
    Directly monitors official MNC career endpoints that expose public,
    unauthenticated JSON feeds (e.g., Amazon Jobs JSON, Microsoft Careers API,
    Workday public endpoints).
    """

    name = "mnc_careers"
    display_name = "Direct MNC Career Portals"

    async def _fetch_amazon_india(self, query: str = "Software Development Engineer") -> List[RawJob]:
        url = "https://www.amazon.jobs/en/search.json"
        params = {
            "base_query": query,
            "country": "IND",
            "result_limit": 20,
            "sort": "recent",
        }
        data = await http_client.get_json(url, params=params)
        if not isinstance(data, dict) or "jobs" not in data:
            return []

        results: List[RawJob] = []
        for item in data.get("jobs", []):
            posted_raw = item.get("posted_date") or ""
            posted_at = parse_posting_date(posted_raw)
            job_path = item.get("job_path") or ""
            apply_url = f"https://www.amazon.jobs{job_path}" if job_path.startswith("/") else job_path
            # Keep preferred qualifications out of the mandatory experience check.
            desc = strip_html(
                f"{item.get('description_short', '')} {item.get('basic_qualifications', '')}"
            )
            results.append(
                RawJob(
                    job_id=str(item.get("id_icims") or item.get("id") or ""),
                    title=(item.get("title") or "").strip(),
                    company="Amazon",
                    location=item.get("normalized_location") or item.get("location") or "Not specified",
                    work_mode="Onsite / Hybrid",
                    description=desc,
                    source_platform="Amazon Official Careers",
                    raw_metadata={"preferred_qualifications": strip_html(item.get("preferred_qualifications") or "")},
                    source_url=apply_url,
                    apply_url=apply_url,
                    posted_at=posted_at,
                    posted_raw=posted_raw,
                    is_mnc_direct=True,
                )
            )
        return results

    async def _fetch_nvidia_workday(self) -> List[RawJob]:
        # Workday public JSON search endpoint for NVIDIA India
        url = "https://nvidia.wd5.myworkdayjobs.com/wday/cxs/nvidia/NVIDIAExternalCareerSite/jobs"
        import httpx
        try:
            async with httpx.AsyncClient(timeout=20) as client:
                resp = await client.post(
                    url,
                    json={"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": "India Software"},
                    headers={"Accept": "application/json", "Content-Type": "application/json"},
                )
                if resp.status_code != 200:
                    return []
                data = resp.json()
        except Exception:
            return []

        results: List[RawJob] = []
        for item in data.get("jobPostings", []):
            ext_path = item.get("externalPath") or ""
            apply_url = f"https://nvidia.wd5.myworkdayjobs.com/en-US/NVIDIAExternalCareerSite{ext_path}"
            posted_raw = item.get("postedOn") or ""
            posted_at = parse_posting_date(posted_raw.replace("Posted ", ""))
            results.append(
                RawJob(
                    job_id=ext_path.split("_")[-1] if "_" in ext_path else ext_path,
                    title=(item.get("title") or "").strip(),
                    company="NVIDIA",
                    location=item.get("locationsText") or "Not specified",
                    description="",
                    source_platform="NVIDIA Official Careers (Workday)",
                    source_url=apply_url,
                    apply_url=apply_url,
                    posted_at=posted_at,
                    posted_raw=posted_raw,
                    is_mnc_direct=True,
                )
            )
        return results

    async def fetch_jobs(self, keywords: List[str], country: str = "India") -> List[RawJob]:
        tasks = [
            self._fetch_amazon_india(),
            self._fetch_amazon_india("Software Development Engineer Intern"),
            self._fetch_amazon_india("University Talent Acquisition Software"),
            self._fetch_nvidia_workday(),
        ]
        batches = await asyncio.gather(*tasks, return_exceptions=True)
        jobs: List[RawJob] = []
        for batch in batches:
            if isinstance(batch, list):
                jobs.extend(batch)
        logger.info(f"MNC Career Source fetched {len(jobs)} direct MNC jobs.")
        return jobs

    async def health_check(self) -> bool:
        data = await http_client.get_json("https://www.amazon.jobs/en/search.json?result_limit=1&country=IND")
        return isinstance(data, dict) and "jobs" in data
