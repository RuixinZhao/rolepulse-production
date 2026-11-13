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


RECRUITMENT_URL = "https://www.bydglobal.com/cn/joinbyd/society.html"

CONFIG = EnterpriseCrawlerConfig(
    source_name="比亚迪",
    source_domain="www.bydglobal.com",
    allowed_domains=("www.bydglobal.com", "bydglobal.com", "job.byd.com"),
    default_referer=RECRUITMENT_URL,
    search_urls=(
        RECRUITMENT_URL + "?keyword={keyword}&page={page}",
    ),
    detail_url_patterns=(
        r"/cn/joinbyd/[^\"'<>\\\s]*(?:job|position)[^\"'<>\\\s]*",
        r"https?://job\.byd\.com/[^\"'<>\\\s]*(?:job|position)[^\"'<>\\\s]*",
    ),
    allow_list_only_records=True,
    ocr_enabled=True,
    ocr_source_url=RECRUITMENT_URL,
    ocr_page_wait_ms=10000,
)


if __name__ == "__main__":
    raise SystemExit(run(CONFIG))
