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
    source_name="\u817e\u8baf",
    source_domain="careers.tencent.com",
    allowed_domains=("careers.tencent.com",),
    default_referer="https://careers.tencent.com/jobopportunity.html",
    search_urls=(
        "https://careers.tencent.com/jobopportunity.html?keyword={keyword}",
    ),
    search_endpoints=(
        SearchEndpoint(
            url="https://careers.tencent.com/tencentcareer/api/post/Query?keyword={keyword}&pageIndex={page}&pageSize={page_size}&language=zh-cn&area=cn",
            headers={
                "Accept": "application/json,text/plain,*/*",
                "Accept-Language": "zh-CN,zh;q=0.9",
                # The public API currently rejects its own crawler-style UA but
                # accepts the same request made by the official browser client.
                "User-Agent": (
                    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/140.0.0.0 Safari/537.36"
                ),
            },
        ),
    ),
    detail_url_patterns=(
        r"https?://careers\.tencent\.com/jobdesc\.html\?postId=[^\"'<>\\\s]+",
        r"/jobdesc\.html\?postId=[^\"'<>\\\s]+",
    ),
    detail_url_template="https://careers.tencent.com/jobdesc.html?postId={job_id}",
)


if __name__ == "__main__":
    raise SystemExit(run(CONFIG))
