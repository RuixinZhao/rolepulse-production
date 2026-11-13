#!/usr/bin/env python
from __future__ import annotations

import sys
from pathlib import Path

for parent in Path(__file__).resolve().parents:
    if (parent / "app").is_dir():
        sys.path.insert(0, str(parent))
        break

from app.services.data_governance.data_collection.crawlers.JD.common.enterprise_job_crawler import (
    EnterpriseCrawlerConfig,
    run,
)


RECRUITMENT_URL = "https://talent.catl.com/social-recruitment/catlhr/98098"

CONFIG = EnterpriseCrawlerConfig(
    source_name="宁德时代",
    source_domain="talent.catl.com",
    allowed_domains=("talent.catl.com",),
    default_referer="https://talent.catl.com/",
    search_urls=(
        RECRUITMENT_URL + "?keyword={keyword}",
    ),
    detail_url_patterns=(
        r"/social-recruitment/catlhr/98098#/job/[A-Za-z0-9-]+",
        r"/social-recruitment/catlhr/98098#/jobs/[A-Za-z0-9-]+",
    ),
    allow_list_only_records=True,
    ocr_enabled=True,
    ocr_source_url=RECRUITMENT_URL,
    ocr_page_wait_ms=8000,
)


if __name__ == "__main__":
    raise SystemExit(run(CONFIG))
