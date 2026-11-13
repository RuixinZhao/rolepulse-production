import os
from pathlib import Path

from app.services.data_governance.data_collection.service import (
    SOURCE_METADATA_BY_KEY,
    LlmUpdateService,
)


BACKEND_ROOT = Path(__file__).resolve().parents[1]
SERVICE_PATH = BACKEND_ROOT / "app/services/data_governance/data_collection/service.py"
COMMON_CRAWLER = (
    BACKEND_ROOT
    / "app/services/data_governance/data_collection/crawlers/JD/common/enterprise_job_crawler.mjs"
)


NODE_SOURCES = {
    "dji": "we.dji.com",
    "oppo": "career.oppo.com",
    "bilibili": "jobs.bilibili.com",
    "vivo": "hr.vivo.com",
    "didi": "talent.didiglobal.com",
    "ctrip": "job.ctrip.com",
    "deepseek": "talent.deepseek.com",
    "unitree": "www.unitree.com",
}

NODE_DYNAMIC_SOURCES = {
    "catl": "talent.catl.com",
    "byd": "job.byd.com",
    "sf": "hr.sf-express.com",
    "lenovo": "talent.lenovo.com.cn",
    "zte": "app.mokahr.com",
    "moonshot": "app.mokahr.com",
    "iflytek": "iflytek.zhiye.com",
    "inspur": "inspur.hcmcloud.cn",
    "mihoyo": "jobs.mihoyo.com",
    "cambricon": "app.mokahr.com",
    "sensetime": "hr.sensetime.com",
    "hikvision": "talent.hikvision.com",
}

NEW_SOURCES = {**NODE_SOURCES, **NODE_DYNAMIC_SOURCES}

LATEST_ENTERPRISE_SOURCES = {
    "minimax": "vrfi1sk8a0.jobs.feishu.cn",
    "zhipu": "zhipu-ai.jobs.feishu.cn",
    "hypergryph": "jobs.hypergryph.com",
    "pwrd": "app.mokahr.com",
    "lilith": "lilithgames.jobs.feishu.cn",
    "shengqu": "app.mokahr.com",
    "papegames": "career.papegames.com",
    "yostar": "app.mokahr.com",
    "kurogame": "kurogame.jobs.feishu.cn",
}

NEWEST_ENTERPRISE_SOURCES = {
    "xiaohongshu": "job.xiaohongshu.com",
    "antgroup": "talent.antgroup.com",
    "honor": "career.honor.com",
    "h3c": "career.h3c.com",
    "smic": "smics.zhiye.com",
    "gbits": "hr.g-bits.com",
    "chinatelecom": "job.chinatelecom.com.cn",
    "chinamobile": "job.10086.cn",
    "icbc": "job.icbc.com.cn",
    "bankcomm": "job.bankcomm.com",
    "ccb": "job2.ccb.com",
    "amap": "talent.amap.com",
    "haier": "maker.haier.net",
}


def test_all_node_company_entries_use_provider_modules() -> None:
    crawler_root = BACKEND_ROOT / "app/services/data_governance/data_collection/crawlers/JD"
    scripts = [path for path in crawler_root.glob("*/*.mjs") if path.parent.name != "common"]

    assert scripts
    for script_path in scripts:
        script = script_path.read_text(encoding="utf-8")
        assert "../common/providers/index.mjs" in script
        assert "../common/enterprise_job_crawler.mjs" not in script
        assert "kind: '" not in script


def test_node_runtime_is_split_by_responsibility() -> None:
    common_root = BACKEND_ROOT / "app/services/data_governance/data_collection/crawlers/JD/common"

    for relative_path in (
        "runtime/cli.mjs",
        "runtime/keywords.mjs",
        "runtime/output.mjs",
        "providers/feishu_ats.mjs",
        "providers/moka.mjs",
        "providers/json_api.mjs",
        "providers/browser_dom.mjs",
    ):
        assert (common_root / relative_path).exists()


def test_latest_enterprise_sources_use_official_ats_integrations() -> None:
    service = LlmUpdateService()
    moka_sources = {"hypergryph", "pwrd", "shengqu", "yostar"}

    for source, domain in LATEST_ENTERPRISE_SOURCES.items():
        crawler = service.source_crawlers[source]
        script = crawler.script.read_text(encoding="utf-8")
        assert crawler.runner == "node"
        assert crawler.script.exists()
        assert SOURCE_METADATA_BY_KEY[source]["source_domain"] == domain
        if source in moka_sources:
            assert "runMokaCrawler" in script
            assert "orgId:" in script and "siteId:" in script
        else:
            assert "runFeishuAtsCrawler" in script
            assert "detailUrlTemplate:" in script


def test_newest_enterprise_sources_are_registered_with_isolated_scripts() -> None:
    service = LlmUpdateService()

    for source, domain in NEWEST_ENTERPRISE_SOURCES.items():
        crawler = service.source_crawlers[source]
        assert crawler.runner == "node"
        assert crawler.script == (
            service.service_root
            / "crawlers"
            / "JD"
            / source
            / f"crawl_{source}_jobs.mjs"
        )
        assert crawler.script.exists()
        assert SOURCE_METADATA_BY_KEY[source]["source_domain"] == domain
        script = crawler.script.read_text(encoding="utf-8")
        assert "../common/providers/index.mjs" in script
        assert domain in script


def test_new_enterprise_sources_are_registered_as_node_crawlers() -> None:
    service = LlmUpdateService()

    for source, domain in NODE_SOURCES.items():
        crawler = service.source_crawlers[source]
        assert crawler.runner == "node"
        assert crawler.script.exists()
        assert crawler.script.suffix == ".mjs"
        assert SOURCE_METADATA_BY_KEY[source]["source_domain"] == domain
        assert SOURCE_METADATA_BY_KEY[source]["source_layer"] == "leading_company"


def test_dynamic_sources_prefer_rendered_job_list_crawlers() -> None:
    service = LlmUpdateService()

    for source, domain in NODE_DYNAMIC_SOURCES.items():
        crawler = service.source_crawlers[source]
        script = crawler.script.read_text(encoding="utf-8")
        assert crawler.runner == "node"
        assert crawler.script.suffix == ".mjs"
        if source == "byd":
            assert "runBydCrawler" in script
            assert "/portal-api/position/queryList" in script
            assert "/portal-api/position/queryDetail" in script
        elif source in {"catl", "zte", "moonshot", "cambricon"}:
            assert "runMokaCrawler" in script
            assert "orgId:" in script
            assert "siteId:" in script
        elif source == "lenovo":
            assert "runLenovoCrawler" in script
            assert "/gateway/jobBase/list" in script
        elif source == "sf":
            assert "runSfCrawler" in script
            assert "/api2/recruitcenter/job/jobList" in script
        elif source == "sensetime":
            assert "runStaticRolePageCrawler" in script
            assert "hr.sensetime.com/top-talent" in script
        elif source in {"iflytek", "mihoyo"}:
            assert "runJsonApiCrawler" in script
            assert "official_public_api" in script
        elif source == "hikvision":
            assert "runBrowserJsonApiCrawler" in script
            assert "getPostInfoForSys" in script
        else:
            assert "runBrowserDomCrawler" in script
            assert "fetchDomDetails: true" in script
        assert "keywordAliases" in script
        assert SOURCE_METADATA_BY_KEY[source]["source_domain"] == domain


def test_new_enterprise_sources_use_the_common_crawl_contract() -> None:
    service = LlmUpdateService()

    for source in NEW_SOURCES:
        command = service._build_crawl_command(
            source,
            {
                "keywords": ["前端开发"],
                "pages": 2,
                "page_size": 5,
                "crawl_limit": 3,
                "crawl_delay": 0,
                "crawl_jitter": 0,
            },
            Path(f"Data/test/{source}_raw_jobs.txt"),
        )
        assert command[0].endswith("node") or command[0] == "node"
        assert "--keyword" in command
        assert "前端开发" in command
        assert command[command.index("--limit") + 1] == "3"
        assert command[command.index("--output") + 1].endswith(
            f"{source}_raw_jobs.txt"
        )


def test_oppo_uses_official_api_with_local_fulltext_fallback() -> None:
    script = LlmUpdateService().source_crawlers["oppo"].script.read_text(
        encoding="utf-8"
    )

    assert "queryPositionList" in script
    assert "buildEmptyResultFallbackRequest" in script
    assert "fallbackFilterItem" in script
    assert "oppo_official_api_local_fulltext_filter" in script


def test_bilibili_uses_csrf_protected_official_api_without_browser_dependency() -> None:
    script = LlmUpdateService().source_crawlers["bilibili"].script.read_text(
        encoding="utf-8"
    )

    assert "runJsonApiCrawler" in script
    assert "/api/auth/v1/csrf/token" in script
    assert "/api/rts/position/query/list" in script
    assert "positionName: keyword" in script
    assert "X-CSRF" in script
    assert "bilibili_official_csrf_json_api" in script
    assert "browser-dom" not in script


def test_added_node_company_crawlers_use_official_pages_and_common_dom_contract() -> None:
    service = LlmUpdateService()

    for source in ("deepseek", "unitree"):
        script = service.source_crawlers[source].script.read_text(encoding="utf-8")
        assert "runBrowserDomCrawler" in script
        assert "fetchDomDetails: true" in script
        assert "filterDomText: true" in script
        assert SOURCE_METADATA_BY_KEY[source]["source_domain"] in script


def test_common_node_crawler_resolves_available_playwright_runtime() -> None:
    service = LlmUpdateService()
    common_script = (
        service.service_root
        / "crawlers"
        / "JD"
        / "common"
        / "enterprise_job_crawler.mjs"
    )
    frontend_playwright = (
        service.repo_root
        / "frontend"
        / "node_modules"
        / "@playwright"
        / "test"
        / "index.mjs"
    )
    node_path_roots = [
        Path(value)
        for value in os.getenv("NODE_PATH", "").split(os.pathsep)
        if value
    ]
    global_playwright = [
        candidate
        for root in node_path_roots
        for candidate in (
            root / "playwright" / "index.mjs",
            root / "playwright" / "index.js",
        )
    ] + [
        Path("/usr/local/lib/node_modules/playwright/index.mjs"),
        Path("/usr/local/lib/node_modules/playwright/index.js"),
    ]

    assert common_script.exists()
    assert frontend_playwright.exists() or any(
        path.exists() for path in global_playwright
    )
    script = common_script.read_text(encoding="utf-8")
    assert "../../../../../../../../" in script
    assert "/usr/local/lib/node_modules/playwright/index.mjs" in script
    assert "await import('playwright')" in script
    assert "PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH" in script
    assert "channel: 'chrome'" not in script
    assert "channel: 'msedge'" not in script


def test_dynamic_company_crawlers_fall_back_to_rendered_job_cards() -> None:
    service = LlmUpdateService()
    common_script = (
        service.service_root
        / "crawlers"
        / "JD"
        / "common"
        / "enterprise_job_crawler.mjs"
    ).read_text(encoding="utf-8")

    assert "config.jobCardSelector" in common_script
    assert "rendered_job_card" in common_script
    assert "navigation timed out after content became available" in common_script


def test_moka_sources_use_explicit_chinese_locale() -> None:
    service = LlmUpdateService()

    for source in ("catl", "zte", "moonshot", "cambricon"):
        script = service.source_crawlers[source].script.read_text(encoding="utf-8")
        assert "?locale=zh-CN" in script

    common_script = COMMON_CRAWLER.read_text(encoding="utf-8")
    assert "moka_official_public_api" in common_script
    assert "/api/outer/ats-apply/website/jobs/v2" in common_script
    assert "/api/outer/ats-apply/website/job" in common_script
    assert "createDecipheriv" in common_script


def test_keyword_no_result_is_backend_log_only() -> None:
    common_script = COMMON_CRAWLER.read_text(encoding="utf-8")
    service_script = SERVICE_PATH.read_text(encoding="utf-8")

    assert "isExpectedKeywordNoResult" in common_script
    assert "[crawler-debug]" in common_script
    assert 'message.startswith("[crawler-debug]")' in service_script


def test_byd_uses_official_public_job_api() -> None:
    service = LlmUpdateService()
    script = service.source_crawlers["byd"].script.read_text(encoding="utf-8")
    common_script = (
        service.service_root
        / "crawlers"
        / "JD"
        / "common"
        / "enterprise_job_crawler.mjs"
    ).read_text(encoding="utf-8")

    assert "runBydCrawler" in script
    assert "byd_official_public_api" in common_script
    assert "payload?.data?.data" in common_script


def test_common_node_crawler_expands_keywords_and_stops_at_source_limit() -> None:
    service = LlmUpdateService()
    common_script = (
        service.service_root
        / "crawlers"
        / "JD"
        / "common"
        / "enterprise_job_crawler.mjs"
    ).read_text(encoding="utf-8")

    assert "buildKeywordQueryPlan(config, keywords)" in common_script
    assert "requested_keyword: requestedKeyword" in common_script
    assert "dedupeSeeds(seeds).length >= args.limit" in common_script
