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
    source_name="\u5c0f\u7c73",
    source_domain="xiaomi.jobs.f.mioffice.cn",
    allowed_domains=("xiaomi.jobs.f.mioffice.cn",),
    default_referer="https://xiaomi.jobs.f.mioffice.cn/index",
    search_urls=(
        "https://xiaomi.jobs.f.mioffice.cn/index#/job?keyword={keyword}",
        "https://xiaomi.jobs.f.mioffice.cn/index?keyword={keyword}",
    ),
    detail_url_patterns=(
        r"https?://xiaomi\.jobs\.f\.mioffice\.cn/[^\"'<>\\\s]+",
        r"/index#/job/[^\"'<>\\\s]+",
        r"/job/[^\"'<>\\\s]+",
    ),
)


if __name__ == "__main__":
    raise SystemExit(run(CONFIG))
