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


HUAWEI_SOCIAL_RECRUITMENT_URL = (
    "https://career.huawei.com/cn/social-recruitment"
)


CONFIG = EnterpriseCrawlerConfig(
    source_name="\u534e\u4e3a",
    source_domain="career.huawei.com",
    allowed_domains=("career.huawei.com", "apigw-dgg-b0.huawei.com"),
    default_referer=HUAWEI_SOCIAL_RECRUITMENT_URL,
    search_endpoints=(
        SearchEndpoint(
            url=(
                "https://apigw-dgg-b0.huawei.com/api/apig/channelhw/"
                "recruitmentPosition/pub/getJobPage?X-HW-ID=app_000000035886"
            ),
            method="POST",
            body={"curPage": "{page}", "pageSize": "{page_size}", "keyWord": "{keyword_raw}"},
            headers={
                "Accept": "application/json,text/plain,*/*",
                "Origin": "https://career.huawei.com",
                "X-HW-ID": "app_000000035886",
                "x-jalor-tenantAlias": "hcm",
                "x-language": "zh_CN",
                "x-Referer": "https://career.huawei.com/cn",
                "x-alb-gray": "prod",
            },
        ),
    ),
    detail_url_patterns=(
        r"https?://career\.huawei\.com/cn/social-recruitment-detail[^\"'<>\\\s]+",
        r"/cn/social-recruitment-detail[^\"'<>\\\s]+",
    ),
    detail_url_template=(
        "https://career.huawei.com/cn/job-details?advertisementId={job_id_raw}"
    ),
    job_id_keys=("advertisementId",),
)


if __name__ == "__main__":
    raise SystemExit(run(CONFIG))
