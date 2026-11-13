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
    source_name="\u5b57\u8282\u8df3\u52a8",
    source_domain="jobs.bytedance.com",
    allowed_domains=("jobs.bytedance.com",),
    default_referer="https://jobs.bytedance.com/experienced/position",
    search_urls=(
        "https://jobs.bytedance.com/experienced/position?keywords={keyword}",
    ),
    search_endpoints=(
        SearchEndpoint(
            url="https://jobs.bytedance.com/api/v1/search/job/posts?keyword={keyword}&limit={page_size}&offset={offset}&portal_type=2",
            headers={"Accept": "application/json"},
        ),
    ),
    detail_url_patterns=(
        r"/experienced/position/\d+",
        r"/society/position/detail/\d+",
    ),
    detail_url_template="https://jobs.bytedance.com/experienced/position/{job_id}",
)


if __name__ == "__main__":
    raise SystemExit(run(CONFIG))
