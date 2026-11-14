from argparse import Namespace

from app.services.data_governance.data_cleaning.processor import JdCleaningProcessor
from app.services.data_governance.data_collection.normalizers.normalize_ncss_jobs_with_spark import (
    RawJD,
    _should_use_raw_fallback,
    finalize_record,
)


def _processor() -> JdCleaningProcessor:
    return JdCleaningProcessor(lambda _: "doc_test", lambda: "2026-08-29T00:00:00Z")


def _model_record() -> dict:
    return {
        "source_name": "国家大学生就业服务平台", "source_domain": "", "source_url": "",
        "job_id": "", "company_name": "", "job_title": "后端开发工程师", "normalized_title": "",
        "recruitment_type": "", "city": "", "salary": "", "industry": "", "job_category": "",
        "domain": "", "published_at": "", "crawled_at": "", "date_confidence": "low",
        "responsibilities": [], "requirements": [], "education": "", "experience": "", "skills": [],
        "raw_text": "", "compliance_status": "public_page_collected",
    }


def test_manual_upload_company_metadata_is_authoritative() -> None:
    item = RawJD(1, {"record_type": "manual_upload", "source_name": "小红书", "list_item_raw": {}}, "JD")
    record = finalize_record(_model_record(), item, "xsparkx2")
    assert record["source_name"] == "小红书"
    assert record["company_name"] == "小红书"


def test_manual_upload_title_hint_is_authoritative() -> None:
    item = RawJD(
        1,
        {
            "record_type": "manual_upload", "source_name": "示例公司",
            "list_item_raw": {"raw_title_hint": "高级Java工程师（上海）"},
        },
        "JD",
    )
    model_record = _model_record()
    model_record["job_title"] = "Java工程师"
    record = finalize_record(model_record, item, "xsparkx2")
    assert record["job_title"] == "高级Java工程师（上海）"
    assert record["normalized_title"] == "高级Java工程师（上海）"
    assert record["raw_text"] == "JD"


def test_manual_upload_company_normalization_preserves_authoritative_brand() -> None:
    raw = {
        "normalization_input": "manual_upload", "company_name": "商汤科技",
        "job_title": "算法工程师", "raw_text": "任职要求\n熟悉算法",
    }
    result = _processor().normalize_record(raw, "dataset", 1)
    assert result["normalized_company_name"] == "商汤科技"


def test_existing_requirements_are_supplemented_and_skills_are_merged() -> None:
    raw = {
        "company_name": "示例公司", "job_title": "Java开发工程师",
        "raw_text": "岗位职责\n负责服务开发\n任职要求\n1. 熟练掌握 Java 和 MySQL\n加分项\n2. 熟悉 Redis 优先",
        "responsibilities": ["负责服务开发"], "requirements": ["熟练掌握 Java 和 MySQL"],
        "skills": ["Java"],
    }
    result = _processor().normalize_record(raw, "dataset", 1)
    assert "熟悉 Redis 优先" in result["requirements"]
    assert {"Java", "MySQL", "Redis"} <= set(result["skills"])


def test_existing_responsibilities_contribute_explicit_skills() -> None:
    raw = {
        "company_name": "示例公司", "job_title": "平台研发工程师",
        "raw_text": "岗位职责\n1. 负责支付平台建设\n2. 建设可观测性体系\n任职要求\n熟悉 Java",
        "responsibilities": ["负责支付平台建设", "建设可观测性体系"],
        "requirements": ["熟悉 Java"],
        "skills": ["Java"],
    }
    result = _processor().normalize_record(raw, "dataset", 1)
    assert {"Java", "支付", "可观测性"} <= set(result["skills"])


def test_raw_source_text_contributes_explicit_skills_even_if_model_lists_omit_them() -> None:
    raw = {
        "company_name": "示例公司", "job_title": "平台研发工程师",
        "raw_text": "技术生态：Kafka、Redis、可观测性",
        "responsibilities": ["负责平台建设"], "requirements": ["三年以上开发经验"],
        "skills": [],
    }
    result = _processor().normalize_record(raw, "dataset", 1)
    assert {"Kafka", "Redis", "可观测性"} <= set(result["skills"])


def test_provider_content_filter_error_uses_deterministic_raw_fallback() -> None:
    error = RuntimeError('Spark X2 HTTP 400: {"error":{"code":10014,"type":"invalid_request_error"}}')
    assert _should_use_raw_fallback(error)


def test_skill_dictionary_covers_common_chinese_jd_concepts() -> None:
    skills = _processor().extract_skills(
        "要求掌握算法与数据结构，熟悉分布式系统、高并发、微服务、可观测性和模型训练。"
    )
    assert {"算法", "数据结构", "分布式系统", "高并发", "微服务", "可观测性", "模型训练"} <= set(skills)


def test_requirement_filter_removes_json_and_privacy_noise() -> None:
    processor = _processor()
    assert processor._is_candidate_requirement("熟练掌握 Java，有三年以上开发经验")
    assert processor._is_candidate_requirement("有大型项目经验者优先")
    assert not processor._is_candidate_requirement('"locationIds": [')
    assert not processor._is_candidate_requirement("本公司将依法处理求职者个人信息和隐私")
    assert not processor._is_candidate_requirement("岗位职责：")


def test_official_publish_time_overrides_invented_quarter_and_preserves_crawl_time() -> None:
    from datetime import datetime, timezone

    # The UTC timestamp falls on September 30, while the employer published it on October 1 in China.
    timestamp = int(datetime(2025, 9, 30, 16, 30, tzinfo=timezone.utc).timestamp() * 1000)
    item = RawJD(1, {"record_type": "enterprise_job_detail_raw", "source_name": "小米",
                     "crawled_at": "2026-08-11T19:08:30Z", "list_item_raw": {"publish_time": timestamp}}, "JD")
    model = dict(_model_record(), published_at="2025-09-30", crawled_at="2027-01-01", date_confidence="high")
    result = finalize_record(model, item, "test")
    assert result["published_at"] == "2025-10-01"
    assert result["crawled_at"] == item.metadata["crawled_at"]
    assert result["date_confidence"] == "high"
    assert result["company_name"] == "小米"


def test_invalid_or_update_only_source_never_creates_a_quarterly_publication() -> None:
    for field, value in [("publishDate", "2026-02-30"), ("publish_time", 2025), ("publishDate", "2026-12-01"),
                         ("LastUpdateTime", "2025-12-11"), ("publishDate", "2025")]:
        item = RawJD(1, {"record_type": "ncss_job_detail_raw", "crawled_at": "2026-08-12",
                         "list_item_raw": {field: value}}, "招聘2027届，更新日期：2025-12-11")
        result = finalize_record(dict(_model_record(), published_at="2025-12-11", date_confidence="high"), item, "test")
        assert result["published_at"] == ""
        assert result["date_confidence"] == "low"


def test_publisher_label_and_manual_source_date_are_preserved() -> None:
    ncss = RawJD(1, {"record_type": "ncss_job_detail_raw", "list_item_raw": {}}, "发布日期：2025年12月5日")
    assert finalize_record(_model_record(), ncss, "test")["published_at"] == "2025-12-05"
    upload = RawJD(1, {"record_type": "manual_upload", "list_item_raw": {"published_at": "2025-10-01"}},
                   "2026-04-02更新")
    assert finalize_record(dict(_model_record(), published_at="2026-04-02"), upload, "test")["published_at"] == "2025-10-01"


def test_public_platform_is_not_treated_as_employer_and_label_respects_offset() -> None:
    item = RawJD(1, {"record_type": "enterprise_job_detail_raw", "source_domain": "job.ncss.cn",
                     "source_name": "国家大学生就业服务平台", "list_item_raw": {}},
                 "发布时间：2025-09-30T23:59:00Z")
    result = finalize_record(_model_record(), item, "test")
    assert result["company_name"] == ""
    assert result["published_at"] == "2025-10-01"
