from app.core.config import settings
from app.services.talent_profile.layout_normalizer import mask_sensitive_lines
from app.services.talent_profile.profile_service import _apply_semantic_records, _extract_name
from app.services.talent_profile.resume_blocks import ResumeTextBlock, annotate_payload
from app.services.talent_profile.resume_semantic_assistant import assist_unclassified


def _blocks() -> tuple[ResumeTextBlock, ...]:
    return (
        ResumeTextBlock("b0001", 1, "基本信息"),
        ResumeTextBlock("b0002", 2, "教育背景"),
        ResumeTextBlock("b0003", 3, "2018.09-2022.06 XX大学 软件工程 本科"),
        ResumeTextBlock("b0004", 4, "工作经历"),
        ResumeTextBlock("b0005", 5, "2022.07-至今 在某科技公司担任后端工程师，负责 API 开发。"),
    )


def test_semantic_assistant_accepts_only_target_grounded_records() -> None:
    blocks = _blocks()

    def complete(_prompt: str) -> dict:
        return {
            "classifications": [
                {
                    "block_id": "b0003",
                    "category": "教育经历",
                    "confidence": 0.94,
                    "evidence_quote": "XX大学 软件工程 本科",
                },
                {
                    "block_id": "b0005",
                    "category": "工作经历",
                    "confidence": 0.9,
                    "evidence_quote": "某科技公司担任后端工程师",
                },
            ],
            "records": [
                {
                    "kind": "education",
                    "block_ids": ["b0003"],
                    "fields": {"school": "XX大学", "major": "软件工程", "degree_label": "本科"},
                    "confidence": 0.91,
                    "evidence_quote": "XX大学 软件工程 本科",
                },
                {
                    "kind": "work_experience",
                    "block_ids": ["b0005"],
                    "fields": {
                        "company": "某科技公司",
                        "title": "后端工程师",
                        "responsibilities": ["负责 API 开发"],
                        "description": "熟悉分布式架构",
                    },
                    "confidence": 0.9,
                    "evidence_quote": "某科技公司担任后端工程师，负责 API 开发。",
                },
                {
                    "kind": "project",
                    "block_ids": ["unknown"],
                    "fields": {"name": "虚构项目"},
                    "confidence": 0.99,
                    "evidence_quote": "虚构项目",
                },
            ],
        }

    result = assist_unclassified(blocks, ["b0003", "b0005"], complete=complete)
    payload = {"basic_info": {}, "education": [], "experience": [], "projects": [], "skills": [], "tools": [], "certificates": []}
    _apply_semantic_records(payload, result, blocks)
    summary = annotate_payload(payload, blocks, semantic_classifications=result.classifications)

    assert len(result.records) == 2
    assert payload["education"][0]["review_status"] == "extracted"
    assert payload["education"][0]["evidence_refs"] == ["b0003"]
    assert payload["experience"][0]["review_status"] == "extracted"
    assert payload["experience"][0]["evidence_refs"] == ["b0005"]
    assert "description" not in payload["experience"][0]
    assert summary["unclassified_blocks"] == []
    assert result.classifications["b0005"]["source"] == f"{settings.llm_provider}_semantic"


def test_semantic_assistant_rejects_unquoted_or_unsupported_fields() -> None:
    blocks = _blocks()

    result = assist_unclassified(
        blocks,
        ["b0005"],
        complete=lambda _prompt: {
            "classifications": [
                {
                    "block_id": "b0005",
                    "category": "工作经历",
                    "confidence": 0.9,
                    "evidence_quote": "某科技公司",
                }
            ],
            "records": [
                {
                    "kind": "work_experience",
                    "block_ids": ["b0005"],
                    "fields": {"company": "某科技公司", "title": "CTO"},
                    "confidence": 0.98,
                    "evidence_quote": "某科技公司",
                }
            ],
        },
    )

    assert result.classifications == {"b0005": {"category": "工作经历", "confidence": 0.9, "source": f"{settings.llm_provider}_semantic"}}
    assert len(result.records) == 1
    assert result.records[0]["fields"] == {"company": "某科技公司"}


def test_semantic_failure_falls_back_and_masks_personal_identifiers() -> None:
    blocks = _blocks()
    result = assist_unclassified(blocks, ["b0005"], complete=lambda _prompt: (_ for _ in ()).throw(TimeoutError()))

    assert result.attempted is True
    assert result.response_received is False
    assert result.records == []
    assert mask_sensitive_lines([
        "基本信息", "张三", "姓名：李四 电话：13800138000",
        "现居住地：上海市浦东新区某路 生日：1998-01-01",
    ]) == [
        "基本信息", "[姓名]", "姓名：[姓名] 电话：[电话]",
        "现居住地：[个人信息]",
    ]


def test_semantic_assistant_ignores_malformed_json_value_types() -> None:
    blocks = _blocks()
    result = assist_unclassified(
        blocks,
        ["b0005"],
        complete=lambda _prompt: {
            "classifications": [{
                "block_id": "b0005", "category": [], "confidence": 0.9,
                "evidence_quote": "后端工程师",
            }],
            "records": [{"kind": [], "block_ids": [], "fields": {}, "confidence": 0.9}],
        },
    )

    assert result.response_received is True
    assert result.classifications == {}
    assert result.records == []


def test_section_titles_are_not_extracted_as_candidate_names() -> None:
    assert _extract_name(["基本信息", "个人信息", "联系方式", "教育经历", "项目经历"]) == "无"
    assert _extract_name(["基本信息", "姓名：张伟", "软件工程师"]) == "张伟"
