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
    SearchEndpoint,
    run,
)


CONFIG = EnterpriseCrawlerConfig(
    source_name="\u7f51\u6613",
    source_domain="hr.163.com",
    allowed_domains=("hr.163.com",),
    default_referer="https://hr.163.com/job-list.html",
    search_urls=(
        "https://hr.163.com/job-list.html?keyword={keyword}",
    ),
    search_endpoints=(
        SearchEndpoint(
            url="https://hr.163.com/api/hr163/position/queryPage",
            method="POST",
            body={
                "currentPage": "{page}",
                "pageSize": "{page_size}",
                "keyword": "{keyword_raw}",
            },
            headers={"Accept": "application/json,text/plain,*/*"},
        ),
    ),
    detail_url_patterns=(
        r"https?://hr\.163\.com/job-detail\.html\?id=[^\"'<>\\\s]+",
        r"/job-detail\.html\?id=[^\"'<>\\\s]+",
    ),
    detail_url_template="https://hr.163.com/job-detail.html?id={job_id}",
)


if __name__ == "__main__":
    raise SystemExit(run(CONFIG))
