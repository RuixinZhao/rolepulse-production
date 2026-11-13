from pathlib import Path
from types import SimpleNamespace

from app.services.data_governance.data_collection.crawlers.JD.common.enterprise_job_crawler import (
    CrawlIssue,
    EnterpriseCrawlerConfig,
    discover_from_ocr_inputs,
)
from app.services.data_governance.data_collection.service import LlmUpdateService


def test_huawei_source_is_registered_and_builds_ocr_args() -> None:
    service = LlmUpdateService()

    assert "huawei" in service.source_crawlers

    command = service._build_crawl_command(
        "huawei",
        {
            "keywords": ["AI"],
            "pages": 1,
            "page_size": 10,
            "crawl_limit": 2,
            "crawl_delay": 0,
            "crawl_jitter": 0,
            "enable_ocr": True,
            "ocr_images": ["D:/tmp/huawei.png"],
            "ocr_screenshot_url": "https://career.huawei.com/cn/social-recruitment-job-list?keyWord=",
        },
        Path("Data/test/huawei_raw_jobs.txt"),
    )

    assert "crawl_huawei_jobs.py" in command[2]
    assert "--enable-ocr" in command
    assert command[command.index("--ocr-image") + 1] == "D:/tmp/huawei.png"
    assert "--ocr-screenshot-url" in command


def test_ocr_args_are_not_passed_to_non_huawei_sources() -> None:
    service = LlmUpdateService()

    source_payload = service._payload_for_source(
        {
            "keywords": ["AI"],
            "pages": 1,
            "page_size": 10,
            "crawl_limit": 2,
            "crawl_delay": 0,
            "crawl_jitter": 0,
            "enable_ocr": True,
            "ocr_images": ["D:/tmp/huawei.png"],
            "ocr_screenshot_url": "https://career.huawei.com/cn/social-recruitment-job-list?keyWord=",
        },
        "ncss",
        2,
    )
    command = service._build_crawl_command(
        "ncss",
        source_payload,
        Path("Data/test/ncss_raw_jobs.txt"),
    )

    assert "--enable-ocr" not in command
    assert "--ocr-image" not in command
    assert "--ocr-screenshot-url" not in command


def test_ocr_input_is_wrapped_as_job_seed(monkeypatch, tmp_path: Path) -> None:
    image = tmp_path / "huawei.png"
    image.write_bytes(b"fake image")

    monkeypatch.setattr(
        "app.services.data_governance.data_collection.crawlers.JD.common.enterprise_job_crawler.extract_text_from_image",
        lambda path: "AI算法工程师\n岗位职责：负责大模型推理优化\n任职要求：熟悉 Python 和深度学习",
    )

    config = EnterpriseCrawlerConfig(
        source_name="Huawei",
        source_domain="career.huawei.com",
        allowed_domains=("career.huawei.com",),
        ocr_source_url="https://career.huawei.com/cn/social-recruitment-job-list?keyWord=",
    )
    args = SimpleNamespace(
        ocr_image=[str(image)],
        ocr_image_dir=None,
        ocr_screenshot_url=None,
        output=str(tmp_path / "raw.txt"),
        ocr_wait_ms=0,
    )

    seeds, issues = discover_from_ocr_inputs(config, args)

    assert issues == []
    assert len(seeds) == 1
    assert seeds[0].metadata["ingestion_method"] == "screenshot_ocr"
    assert "大模型推理优化" in seeds[0].detail_text
