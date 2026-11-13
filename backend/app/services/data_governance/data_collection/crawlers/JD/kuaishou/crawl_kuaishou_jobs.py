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
    source_name="\u5feb\u624b",
    source_domain="zhaopin.kuaishou.cn",
    allowed_domains=("zhaopin.kuaishou.cn",),
    default_referer="https://zhaopin.kuaishou.cn/recruit/e/#/official/social/",
    search_urls=(
        "https://zhaopin.kuaishou.cn/recruit/e/#/official/social/?keyword={keyword}",
        "https://zhaopin.kuaishou.cn/recruit/e/official/social?keyword={keyword}&page={page}",
    ),
    detail_url_patterns=(
        r"https?://zhaopin\.kuaishou\.cn/[^\"'<>\\\s]+/(?:job|position|social)[^\"'<>\\\s]+",
        r"/recruit/e/#/official/social/[^\"'<>\\\s]+",
        r"/recruit/e/official/social/[^\"'<>\\\s]+",
    ),
)


if __name__ == "__main__":
    raise SystemExit(run(CONFIG))
