"""Evidence anchors for resume extraction.

Every extracted item must point back to a source block.  A block is one
non-empty source line, numbered exactly like the line list used by
``_build_profile`` (``source_location.line`` is 1-based over the same filtered
lines).  Blocks therefore stay cheap to build and comparable across runs while
still carrying layout metadata (page, OCR box, confidence).

The three exported helpers are deliberately pure: they never touch the
database, never call a model, and never invent text.  A block's ``text`` is the
normalised slice of the document that produced it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Iterable

from app.services.talent_profile.document_parser import ExtractedDocument, SourceLine

# Structural headings are expected to stay unreferenced; they are not
# "unclassified content" the user has to fix.
_SECTION_HEADING = re.compile(
    r"^(?:基本信息|个人信息|联系方式|个人资料|教育(?:背景|经历)?|学习经历|"
    r"工作经历|实习经历|项目(?:经历|经验|实践|作品)|专业技能|技能(?:特长)?|"
    r"技术栈|核心技能|证书|荣誉|获奖(?:情况)?|自我评价|求职意向|"
    r"校园经历|社会实践|研究经历|开源经历|其他)\s*[:：]?$",
    re.I,
)

# Basic-info fields that can be anchored by an exact substring search.
_BASIC_FIELDS = ("name", "title", "phone", "email", "gender")

# Placeholder values written by the rule extractor when a field is missing.
_EMPTY_VALUES = {"", "无", "待确认", "待确认候选人"}


@dataclass(frozen=True)
class ResumeTextBlock:
    block_id: str
    line: int
    text: str
    page_index: int | None = None
    bbox: tuple[float, float, float, float] | None = None
    confidence: float | None = None
    kind: str = "text"

    def as_dict(self) -> dict[str, Any]:
        return {
            "block_id": self.block_id,
            "line": self.line,
            "text": self.text,
            "page_index": self.page_index,
            "bbox": list(self.bbox) if self.bbox else None,
            "confidence": self.confidence,
            "kind": self.kind,
        }


def classify_by_heading(blocks: tuple[ResumeTextBlock, ...], remaining: set[str]) -> dict:
    sections = {
        "教育经历": ("教育", "教育背景", "教育经历", "学习经历"),
        "工作经历": ("工作经历", "实习经历"),
        "项目经历": ("项目经历", "项目经验", "项目实践", "项目作品"),
        "技能": ("专业技能", "技能", "技能特长", "技术栈", "核心技能"),
        "获奖": ("荣誉", "获奖", "获奖情况"),
        "证书": ("证书",), "自我评价": ("自我评价",),
    }
    headings = {heading: category for category, aliases in sections.items() for heading in aliases}
    category = None
    classified = {}
    for block in blocks:
        heading = block.text.strip().rstrip("：:").strip()
        if _SECTION_HEADING.fullmatch(block.text.strip()):
            category = headings.get(heading)
        elif category and block.block_id in remaining:
            classified[block.block_id] = {"category": category, "source": "section_heading", "confidence": 1.0}
    return classified


def _normalise(value: object) -> str:
    return re.sub(r"\s+", "", str(value or "")).lower()


def _source_lines(extracted: ExtractedDocument) -> Iterable[SourceLine]:
    if extracted.source_lines:
        yield from extracted.source_lines
        return
    for line in extracted.text.splitlines():
        if line.strip():
            yield SourceLine(line)


def build_blocks(extracted: ExtractedDocument) -> tuple[ResumeTextBlock, ...]:
    """Turn an extracted document into numbered, non-empty source blocks."""

    blocks: list[ResumeTextBlock] = []
    for source in _source_lines(extracted):
        text = source.text.strip()
        if not text:
            continue
        blocks.append(
            ResumeTextBlock(
                block_id=f"b{len(blocks) + 1:04d}",
                line=len(blocks) + 1,
                text=text,
                page_index=source.page_index,
                bbox=source.bbox,
                confidence=source.confidence,
                kind=source.kind,
            )
        )
    return tuple(blocks)


def _quote(blocks: list[ResumeTextBlock], limit: int = 160) -> str:
    joined = " ".join(block.text for block in blocks).strip()
    return joined if len(joined) <= limit else f"{joined[:limit]}…"


def _find_blocks(blocks: Iterable[ResumeTextBlock], needle: object, limit: int = 3) -> list[ResumeTextBlock]:
    target = _normalise(needle)
    # Gender is a single CJK character; keep it anchored nonetheless.
    if len(target) < 2 and target not in {"男", "女"}:
        return []
    return [block for block in blocks if target in _normalise(block.text)][:limit]


def _line_block(by_line: dict[int, ResumeTextBlock], value: object) -> ResumeTextBlock | None:
    if isinstance(value, int) and value in by_line:
        return by_line[value]
    return None


def _referenced_blocks(
    blocks_by_id: dict[str, ResumeTextBlock], references: object
) -> list[ResumeTextBlock]:
    if not isinstance(references, list):
        return []
    return [
        blocks_by_id[block_id]
        for block_id in dict.fromkeys(value for value in references if isinstance(value, str))
        if block_id in blocks_by_id
    ]


def annotate_payload(
    payload: dict,
    blocks: tuple[ResumeTextBlock, ...],
    *,
    semantic_classifications: dict[str, dict] | None = None,
) -> dict:
    """Attach ``evidence_refs``/``evidence_quote`` to every extracted item.

    Returns a summary dict used for the review progress bar.  The payload is
    mutated in place, mirroring how the rest of the extraction pipeline works.
    """

    by_line = {block.line: block for block in blocks}
    by_id = {block.block_id: block for block in blocks}
    used: set[str] = set()
    used.update(block_id for block_id in (semantic_classifications or {}) if block_id in by_id)

    def mark(block: ResumeTextBlock | None) -> str | None:
        if block is None:
            return None
        used.add(block.block_id)
        return block.block_id

    basic = payload.setdefault("basic_info", {})
    anchors: dict[str, str] = {}
    for key in _BASIC_FIELDS:
        value = basic.get(key)
        if str(value or "").strip() in _EMPTY_VALUES:
            continue
        block = next(iter(_find_blocks(blocks, value, limit=1)), None)
        block_id = mark(block)
        if block_id:
            anchors[key] = block_id
    basic["_anchors"] = anchors

    for project in payload.get("projects") or []:
        refs = _referenced_blocks(by_id, project.get("evidence_refs"))
        if not refs:
            location = project.get("source_location") or {}
            start = _line_block(by_line, location.get("line"))
            end_line = location.get("end_line")
            if start is not None:
                stop = int(end_line) if isinstance(end_line, int) else start.line
                refs = [
                    block
                    for line, block in by_line.items()
                    if start.line <= line <= max(start.line, stop)
                ]
        if not refs:
            refs = _find_blocks(blocks, project.get("name"))
        for block in refs:
            mark(block)
        project["evidence_refs"] = [block.block_id for block in refs]
        project["evidence_quote"] = project.get("evidence_quote") or _quote(refs)
        project.setdefault("review_status", "extracted")

    for record in payload.get("education") or []:
        refs = _referenced_blocks(by_id, record.get("evidence_refs"))
        if not refs:
            location = record.get("source_location") or {}
            block = _line_block(by_line, location.get("line"))
            if block is None:
                block = next(iter(_find_blocks(blocks, record.get("school"), limit=1)), None)
            refs = [block] if block else []
        for block in refs:
            mark(block)
        record["evidence_refs"] = list(dict.fromkeys(block.block_id for block in refs))
        record["evidence_quote"] = record.get("evidence_quote") or _quote(refs) or str(record.get("evidence") or "")
        record.setdefault("review_status", "extracted")

    for record in payload.get("experience") or []:
        refs = _referenced_blocks(by_id, record.get("evidence_refs"))
        for block in refs:
            mark(block)
        record["evidence_refs"] = list(dict.fromkeys(block.block_id for block in refs))
        record["evidence_quote"] = record.get("evidence_quote") or _quote(refs) or str(record.get("evidence") or "")
        record.setdefault("review_status", "extracted")

    # ``education_level`` is derived from the education records; anchor it to the
    # first record so the field is not the only untraceable basic value.
    education_records = payload.get("education") or []
    if education_records and education_records[0].get("evidence_refs"):
        anchors["education_level"] = education_records[0]["evidence_refs"][0]

    for skill in payload.get("skills") or []:
        refs = _referenced_blocks(by_id, skill.get("evidence_refs"))
        for item in skill.get("evidence_items") or []:
            location = item.get("source_location") or {}
            block = _line_block(by_line, location.get("line"))
            if block is None:
                block = next(iter(_find_blocks(blocks, item.get("description"), limit=1)), None)
            if block is None and item.get("description"):
                block = next(iter(_find_blocks(blocks, skill.get("name"), limit=1)), None)
            if block is None:
                continue
            item["block_id"] = block.block_id
            refs.append(block)
        if not refs:
            refs = _find_blocks(blocks, skill.get("name"), limit=1)
        for block in refs:
            mark(block)
        skill["evidence_refs"] = list(dict.fromkeys(block.block_id for block in refs))
        skill["evidence_quote"] = skill.get("evidence_quote") or _quote(refs) or str(skill.get("evidence") or "")
        skill.setdefault("review_status", "pending")

    for tool in payload.get("tools") or []:
        for block in _find_blocks(blocks, tool, limit=1):
            mark(block)

    unclassified = [
        block.block_id
        for block in blocks
        if block.block_id not in used
        and not _SECTION_HEADING.match(block.text)
        and len(block.text.strip()) >= 3
    ]

    return {
        "blocks": len(blocks),
        "anchored_skills": sum(1 for skill in payload.get("skills") or [] if skill.get("evidence_refs")),
        "anchored_projects": sum(1 for project in payload.get("projects") or [] if project.get("evidence_refs")),
        "anchored_education": sum(1 for record in payload.get("education") or [] if record.get("evidence_refs")),
        "anchored_experience": sum(1 for record in payload.get("experience") or [] if record.get("evidence_refs")),
        "semantic_classified": len(semantic_classifications or {}),
        "unclassified": len(unclassified),
        "unclassified_blocks": unclassified,
    }


def build_diagnostics(
    payload: dict,
    blocks: tuple[ResumeTextBlock, ...],
    *,
    method: str,
    unclassified: Iterable[str],
    semantic_classifications: dict[str, dict] | None = None,
) -> list[dict]:
    """Structured parse diagnostics the UI can turn into concrete next actions."""

    diagnostics: list[dict] = []

    def add(code: str, severity: str, message: str, *, block_ids: list[str] | None = None) -> None:
        diagnostics.append(
            {
                "code": code,
                "severity": severity,
                "message": message,
                "block_ids": block_ids or [],
            }
        )

    if not blocks:
        add("empty_text", "error", "未能从文件中提取到任何可读文本")
    low_confidence = [
        block for block in blocks if block.confidence is not None and block.confidence < 0.7
    ]
    if low_confidence:
        add(
            "ocr_low_confidence",
            "warning",
            f"{len(low_confidence)} 行 OCR 识别置信度低于 0.7，建议人工核对",
            block_ids=[block.block_id for block in low_confidence[:20]],
        )
    if not payload.get("education"):
        add("missing_section", "warning", "未识别到教育经历")
    if not payload.get("experience"):
        add("missing_section", "info", "未识别到工作经历")
    if not payload.get("projects"):
        add("missing_section", "warning", "未识别到项目经历")
    if not payload.get("skills"):
        add("missing_section", "warning", "未识别到专业技能")

    for project in payload.get("projects") or []:
        if not project.get("start_date") and not project.get("end_date"):
            add(
                "date_unparsed",
                "info",
                f"项目「{project.get('name')}」未能解析起止时间",
                block_ids=list(project.get("evidence_refs") or [])[:3],
            )

    skills_without_project = [
        skill.get("name")
        for skill in payload.get("skills") or []
        if not any(item.get("project_id") for item in skill.get("evidence_items") or [])
    ]
    if skills_without_project:
        add(
            "skill_without_project_evidence",
            "info",
            f"{len(skills_without_project)} 项技能只在技能栏出现，缺少项目佐证",
        )

    low_fields = [
        key
        for key, value in (payload.get("basic_info", {}).get("_confidence") or {}).items()
        if float(value or 0) < 0.6
    ]
    if low_fields:
        add("low_confidence_field", "info", f"基本信息字段置信度偏低：{', '.join(low_fields)}")

    semantic_ids = list(semantic_classifications or {})
    if semantic_ids:
        add(
            "semantic_classification",
            "info",
            f"已根据标题或原文语义归类了 {len(semantic_ids)} 段内容，结构化候选仍需人工确认",
            block_ids=semantic_ids[:20],
        )

    unclassified_list = list(unclassified)
    if unclassified_list:
        add(
            "unclassified_blocks",
            "info",
            f"{len(unclassified_list)} 段原文未能归入任何章节，可在页面中手动归入",
            block_ids=unclassified_list[:20],
        )

    return diagnostics


def review_summary(
    payload: dict, *, block_count: int, unclassified: Iterable[str]
) -> dict:
    skills = payload.get("skills") or []
    projects = payload.get("projects") or []
    education = payload.get("education") or []
    experience = payload.get("experience") or []
    statuses = [str(skill.get("review_status") or "pending") for skill in skills]
    return {
        "blocks": block_count,
        "skills": {
            "total": len(skills),
            "confirmed": statuses.count("confirmed"),
            "needs_evidence": statuses.count("needs_evidence"),
            "pending": statuses.count("pending"),
            "rejected": statuses.count("rejected"),
        },
        "projects": {
            "total": len(projects),
            "confirmed": sum(1 for item in projects if item.get("review_status") == "confirmed"),
        },
        "education": {
            "total": len(education),
            "confirmed": sum(1 for item in education if item.get("review_status") == "confirmed"),
        },
        "experience": {
            "total": len(experience),
            "confirmed": sum(1 for item in experience if item.get("review_status") == "confirmed"),
        },
        "unclassified": len(list(unclassified)),
        "anchored": sum(1 for item in [*skills, *projects, *education, *experience] if item.get("evidence_refs")),
        "items": len(skills) + len(projects) + len(education) + len(experience),
    }
