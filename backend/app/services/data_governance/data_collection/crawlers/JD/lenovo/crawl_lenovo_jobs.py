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


RECRUITMENT_URL = "https://talent.lenovo.com.cn/position?projectType=1"

CONFIG = EnterpriseCrawlerConfig(
    source_name="联想",
    source_domain="talent.lenovo.com.cn",
    allowed_domains=("talent.lenovo.com.cn",),
    default_referer=RECRUITMENT_URL,
    search_urls=(
        "https://talent.lenovo.com.cn/position?projectType=1&keyword={keyword}",
    ),
    detail_url_patterns=(
        r"/position/detail/[A-Za-z0-9_-]+",
        r"/position\?[^\"'<>\\\s]*(?:jobId|positionId)=[A-Za-z0-9_-]+",
    ),
    allow_list_only_records=True,
    ocr_enabled=True,
    ocr_source_url=RECRUITMENT_URL,
    ocr_page_wait_ms=8000,
)


if __name__ == "__main__":
    raise SystemExit(run(CONFIG))
