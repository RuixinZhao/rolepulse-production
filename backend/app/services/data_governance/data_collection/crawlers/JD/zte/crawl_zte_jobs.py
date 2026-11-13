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


RECRUITMENT_URL = "https://app.mokahr.com/social-recruitment/zte/47588"

CONFIG = EnterpriseCrawlerConfig(
    source_name="中兴通讯",
    source_domain="app.mokahr.com",
    allowed_domains=("app.mokahr.com", "job.zte.com.cn"),
    default_referer="https://job.zte.com.cn/cn/",
    search_urls=(
        "https://job.zte.com.cn/cn/",
        RECRUITMENT_URL + "?keyword={keyword}",
    ),
    detail_url_patterns=(
        r"https?://app\.mokahr\.com/social-recruitment/zte/47588#/job/[A-Za-z0-9-]+",
        r"https?://app\.mokahr\.com/social-recruitment/zte/47588#/jobs/[A-Za-z0-9-]+",
    ),
    allow_list_only_records=True,
    ocr_enabled=True,
    ocr_source_url=RECRUITMENT_URL,
    ocr_page_wait_ms=8000,
)


if __name__ == "__main__":
    raise SystemExit(run(CONFIG))
