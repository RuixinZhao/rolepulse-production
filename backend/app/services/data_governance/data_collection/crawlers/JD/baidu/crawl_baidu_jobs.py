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


CONFIG = EnterpriseCrawlerConfig(
    source_name="\u767e\u5ea6",
    source_domain="talent.baidu.com",
    allowed_domains=("talent.baidu.com",),
    default_referer="https://talent.baidu.com/jobs/social-list",
    search_urls=(
        "https://talent.baidu.com/jobs/social-list?search={keyword}",
    ),
    detail_url_patterns=(
        r"https?://talent\.baidu\.com/jobs/detail/[^\"'<>\\\s]+",
        r"/jobs/detail/[^\"'<>\\\s]+",
    ),
    detail_url_template="https://talent.baidu.com/jobs/detail/SOCIAL/{job_id}",
)


if __name__ == "__main__":
    raise SystemExit(run(CONFIG))
