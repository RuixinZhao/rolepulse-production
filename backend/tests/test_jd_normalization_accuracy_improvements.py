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
