from typing import List, Union

from config.settings import load_sources_config
from sources.arbeitnow_source import ArbeitnowSource
from sources.ashby_source import AshbySource
from sources.base_source import JobSourceAdapter
from sources.greenhouse_source import GreenhouseSource
from sources.lever_source import LeverSource
from sources.instagram_search_api_source import InstagramSearchAPISource
from sources.linkedin_public_source import LinkedInPublicSource
from sources.linkedin_search_api_source import LinkedInSearchAPISource
from sources.mnc_career_source import MNCCareerSource
from sources.remotive_source import RemotiveSource
from sources.smartrecruiters_source import SmartRecruitersSource

ALL_SOURCE_CLASSES: dict[str, type[JobSourceAdapter]] = {
    "greenhouse": GreenhouseSource,
    "lever": LeverSource,
    "ashby": AshbySource,
    "smartrecruiters": SmartRecruitersSource,
    "remotive": RemotiveSource,
    "arbeitnow": ArbeitnowSource,
    "linkedin_public": LinkedInPublicSource,
    "linkedin_search_api": LinkedInSearchAPISource,
    "instagram_search_api": InstagramSearchAPISource,
    "mnc_careers": MNCCareerSource,
}


def get_enabled_platform_sources() -> List[JobSourceAdapter]:
    cfg = load_sources_config()
    enabled_names = {
        s["name"] for s in cfg.get("sources", []) if s.get("enabled", True) and s["name"] not in ("mnc_careers", "linkedin_search_api") and s["name"] != "search_api"
    }
    enabled_names.add("linkedin_search_api")  # enabled via SEARCH_API_KEY only
    return [cls() for name, cls in ALL_SOURCE_CLASSES.items() if name in enabled_names]


def get_mnc_source() -> MNCCareerSource:
    return MNCCareerSource()