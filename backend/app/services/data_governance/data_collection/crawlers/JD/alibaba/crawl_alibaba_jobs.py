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
    source_name="\u963f\u91cc\u5df4\u5df4-\u901a\u4e49\u5343\u95ee",
    source_domain="careers-tongyi.alibaba.com",
    allowed_domains=("careers-tongyi.alibaba.com",),
    default_referer="https://careers-tongyi.alibaba.com/off-campus/position-list?lang=zh&search=",
    search_urls=(
        "https://careers-tongyi.alibaba.com/off-campus/position-list?lang=zh&search={keyword}",
    ),
    detail_url_patterns=(
        r"https?://careers-tongyi\.alibaba\.com/[^\"'<>\\\s]+position-detail[^\"'<>\\\s]+",
        r"/off-campus/position-detail[^\"'<>\\\s]+",
    ),
)


if __name__ == "__main__":
    raise SystemExit(run(CONFIG))
