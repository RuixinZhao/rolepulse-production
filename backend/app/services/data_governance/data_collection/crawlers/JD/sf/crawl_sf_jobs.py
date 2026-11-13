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


RECRUITMENT_URL = "https://hr.sf-express.com/JobSearch.do"

CONFIG = EnterpriseCrawlerConfig(
    source_name="顺丰",
    source_domain="hr.sf-express.com",
    allowed_domains=("hr.sf-express.com", "crs-pub.sf-express.com"),
    default_referer=RECRUITMENT_URL,
    search_urls=(
        "https://hr.sf-express.com/JobSearch.do",
        "https://crs-pub.sf-express.com/recruitcenter/?role=3&keyword={keyword}",
    ),
    detail_url_patterns=(
        r"/JobSearchById/[A-Za-z0-9,%_-]+",
        r"https?://hr\.sf-express\.com/JobSearchById/[A-Za-z0-9,%_-]+",
    ),
    allow_list_only_records=True,
    ocr_enabled=True,
    ocr_source_url="https://crs-pub.sf-express.com/recruitcenter/?role=3",
    ocr_page_wait_ms=8000,
)


if __name__ == "__main__":
    raise SystemExit(run(CONFIG))
