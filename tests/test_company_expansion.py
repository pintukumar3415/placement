from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from config.settings import load_companies
from sources.official_search_source import employer_for_url, employer_search_queries
from utils.job_page import same_company
from utils.url_utils import is_valid_official_apply_url


def test_company_registry_expanded_and_no_duplicate_names():
    cfg = load_companies()
    names = [e["name"] for entries in cfg["categories"].values() for e in entries]
    assert len(names) == len(set(names))
    all_names = set(names) | {e["company"] for boards in cfg["public_ats_boards"].values() for e in boards}
    assert len(all_names) >= 151
    assert {"Citi", "Bank of America", "NatWest Group", "Standard Chartered", "Nomura", "LSEG", "Target"} <= all_names


def test_citi_and_bank_urls_are_employer_specific():
    for company, url in [
        ("Citi", "https://jobs.citi.com/job/chennai/software-engineer/287/123456"),
        ("Nomura", "https://careers.nomura.com/job/Mumbai-Software-Engineer/123456"),
        ("Standard Chartered", "https://jobs.standardchartered.com/job/Bengaluru-Software-Engineer/123456"),
        ("BNP Paribas", "https://group.bnpparibas/en/careers/job-offer/software-engineer"),
    ]:
        assert employer_for_url(url) == company
        assert is_valid_official_apply_url(url, company)[0]
    assert not employer_for_url("https://jobs.citi.com.evil.example/job/123")
    assert not employer_for_url("https://jobs.citi.com/")
    assert same_company("Citi", "Citigroup Inc")
    assert not same_company("Citi", "Other Bank")


def test_citi_priority_and_bounded_rotation():
    now = datetime(2026, 12, 23, 8, tzinfo=ZoneInfo("Asia/Kolkata"))
    morning = employer_search_queries("morning", now)
    afternoon = employer_search_queries("afternoon", now)
    assert len(morning) == len(afternoon) == 4
    assert "site:jobs.citi.com/job" in morning[0] and morning[0] == afternoon[0]
    assert morning[1:] != afternoon[1:]
    queries = " ".join(q for i in range(20) for slot in ("morning", "afternoon", "evening") for q in employer_search_queries(slot, now + timedelta(days=i)))
    for host in ("careers.bankofamerica.com", "jobs.natwestgroup.com", "jobs.standardchartered.com", "careers.nomura.com", "indiajobs.target.com"):
        assert f"site:{host}" in queries
