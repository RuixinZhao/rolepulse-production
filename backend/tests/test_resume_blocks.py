from __future__ import annotations

from app.services.talent_profile.document_parser import ExtractedDocument, SourceLine
from app.services.talent_profile.resume_blocks import (
    ResumeTextBlock,
    annotate_payload,
    build_blocks,
    build_diagnostics,
    review_summary,
)


RESUME_TEXT = """张伟
求职意向：AI 应用开发工程师
电话：13800138000  邮箱：zhangwei@example.com

教育背景
2021.09 - 2025.06  西安电子科技大学  计算机科学与技术  工学学士

专业技能
编程语言：Python、C++、Java

项目经历
2024.03 - 2024.09  企业知识库问答系统
应用技术：Python、FastAPI
项目描述：面向企业内部文档的检索增强问答系统。
主要工作：
1. 设计文档解析与分块管线。
2. 实现混合检索与重排序，Top-5 命中率提升 18%。

课程项目：ROS2 通信实验，未体现生产链路。
"""


def _document() -> ExtractedDocument:
    lines = [line for line in RESUME_TEXT.splitlines() if line.strip()]
    return ExtractedDocument(
        "\n".join(lines),
        "docx-python-docx",
        tuple(SourceLine(line) for line in lines),
    )


def _payload() -> dict:
    return {
        "basic_info": {
            "name": "张伟",
            "title": "AI 应用开发工程师",
            "phone": "13800138000",
            "email": "zhangwei@example.com",
            "gender": "无",
            "_confidence": {"name": 0.4, "title": 0.4},
            "_source": {"name": "heuristic", "title": "heuristic"},
        },
        "education": [
            {
                "school": "西安电子科技大学",
                "source_location": {"line": 5},
                "evidence": "2021.09 - 2025.06  西安电子科技大学  计算机科学与技术  工学学士",
            }
        ],
        "projects": [
            {
                "id": "project_1",
                "name": "企业知识库问答系统",
                "start_date": "2024-03",
                "end_date": "2024-09",
                "source_location": {"line": 9, "end_line": 14},
                "evidence": "企业知识库问答系统",
            }
        ],
        "skills": [
            {
                "name": "Python",
                "evidence": "编程语言：Python、C++、Java",
                "evidence_items": [
                    {
                        "description": "编程语言：Python、C++、Java",
                        "source_location": {"line": 7},
                        "project_id": None,
                    }
                ],
            }
        ],
        "tools": [],
    }


def _blocks() -> tuple[ResumeTextBlock, ...]:
    return build_blocks(_document())


def test_blocks_are_numbered_and_preserve_every_line() -> None:
    document = _document()
    blocks = build_blocks(document)

    assert [block.line for block in blocks] == list(range(1, len(blocks) + 1))
    assert [block.block_id for block in blocks][:2] == ["b0001", "b0002"]
    assert "\n".join(block.text for block in blocks) == document.text


def test_blocks_keep_page_metadata() -> None:
    document = ExtractedDocument(
        "第一行\n第二行",
        "pdf-rapidocr",
        (
            SourceLine("第一行", page_index=0, bbox=(10.0, 20.0, 30.0, 40.0), confidence=0.91),
            SourceLine("第二行", page_index=1, bbox=None, confidence=0.55),
        ),
    )
    blocks = build_blocks(document)

    assert blocks[0].page_index == 0
    assert blocks[0].bbox == (10.0, 20.0, 30.0, 40.0)
    assert blocks[1].confidence == 0.55


def test_every_item_receives_an_evidence_anchor() -> None:
    payload = _payload()
    blocks = _blocks()

    summary = annotate_payload(payload, blocks)

    assert payload["basic_info"]["_anchors"]["name"] == "b0001"
    assert payload["education"][0]["evidence_refs"] == ["b0005"]
    assert payload["projects"][0]["evidence_refs"] == [
        "b0009",
        "b0010",
        "b0011",
        "b0012",
        "b0013",
        "b0014",
    ]
    assert payload["skills"][0]["evidence_refs"] == ["b0007"]
    assert summary["anchored_skills"] == 1
    assert summary["anchored_projects"] == 1
    assert summary["anchored_education"] == 1


def test_unclassified_excludes_referenced_blocks_and_headings() -> None:
    payload = _payload()
    blocks = _blocks()

    summary = annotate_payload(payload, blocks)
    unclassified = set(summary["unclassified_blocks"])

    assert "b0005" not in unclassified  # education anchor
    assert "b0007" not in unclassified  # skill anchor
    assert "b0004" not in unclassified  # section heading
    assert "b0008" not in unclassified  # section heading
    assert "b0015" in unclassified      # stray line, nobody consumed it


def test_diagnostics_report_actionable_parse_state() -> None:
    payload = _payload()
    blocks = _blocks()

    summary = annotate_payload(payload, blocks)
    diagnostics = build_diagnostics(
        payload, blocks, method="docx-python-docx", unclassified=summary["unclassified_blocks"]
    )
    codes = {item["code"] for item in diagnostics}

    assert "unclassified_blocks" in codes
    assert "skill_without_project_evidence" in codes
    # Every project has both dates in this fixture, so no date warning is raised.
    assert "date_unparsed" not in codes


def test_review_summary_counts_review_states() -> None:
    payload = _payload()
    blocks = _blocks()
    annotate_payload(payload, blocks)
    payload["skills"][0]["review_status"] = "needs_evidence"
    payload["projects"][0]["review_status"] = "confirmed"

    summary = review_summary(payload, block_count=len(blocks), unclassified=[])

    assert summary["skills"]["total"] == 1
    assert summary["skills"]["needs_evidence"] == 1
    assert summary["projects"]["confirmed"] == 1
    assert summary["unclassified"] == 0
    assert summary["blocks"] == len(blocks)
