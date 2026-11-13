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
    source_name="\u4eac\u4e1c",
    source_domain="zhaopin.jd.com",
    allowed_domains=("zhaopin.jd.com", "campus.jd.com"),
    default_referer="https://zhaopin.jd.com/web/job/job_info_list/3",
    search_urls=(
        "https://zhaopin.jd.com/web/job/job_info_list/3?jobSearch={keyword}",
    ),
    search_endpoints=(
        SearchEndpoint(
            url="https://zhaopin.jd.com/web/job/job_list",
            method="POST",
            body={
                "pageIndex": "{page}",
                "pageSize": "{page_size}",
                "workCityJson": "[]",
                "jobTypeJson": "[]",
                "jobSearch": "{keyword_raw}",
                "depTypeJson": "[]",
            },
            headers={
                "Accept": "application/json,text/plain,*/*",
                "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
                "X-Requested-With": "XMLHttpRequest",
            },
        ),
    ),
    detail_url_patterns=(
        r"/web/job-info-detail\?requementId=[^\"'<>\\\s]+",
        r"/web/job/job-info-detail\?requementId=[^\"'<>\\\s]+",
        r"https?://zhaopin\.jd\.com/web/job-info-detail\?requementId=[^\"'<>\\\s]+",
    ),
    detail_url_template="https://zhaopin.jd.com/web/job-info-detail?requementId={job_id}",
    allow_list_only_records=True,
    keyword_aliases={
        "\u4eba\u5de5\u667a\u80fd": ("AI",),
        "\u5927\u6570\u636e": ("\u6570\u636e",),
        "\u8f6f\u4ef6\u5f00\u53d1": ("Java",),
    },
)


if __name__ == "__main__":
    raise SystemExit(run(CONFIG))
