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
    source_name="\u7f8e\u56e2",
    source_domain="zhaopin.meituan.com",
    allowed_domains=("zhaopin.meituan.com",),
    default_referer="https://zhaopin.meituan.com/web/social",
    search_urls=(
        "https://zhaopin.meituan.com/web/social?keyword={keyword}",
    ),
    search_endpoints=(
        SearchEndpoint(
            url="https://zhaopin.meituan.com/api/official/job/getJobList",
            method="POST",
            body={
                "page": {"pageNo": "{page}", "pageSize": "{page_size}"},
                "jobShareType": "1",
                "keywords": "{keyword_raw}",
                "cityList": [],
                "department": [],
                "jfJgList": [],
                "jobType": [{"code": "3", "subCode": []}],
                "typeCode": [],
                "specialCode": [],
            },
            headers={"Accept": "application/json,text/plain,*/*"},
        ),
    ),
    detail_url_patterns=(
        r"https?://zhaopin\.meituan\.com/web/position/detail\?jobUnionId=[^\"'<>\\\s]+",
    ),
    detail_url_template="https://zhaopin.meituan.com/web/position/detail?jobUnionId={job_id}",
)


if __name__ == "__main__":
    raise SystemExit(run(CONFIG))
