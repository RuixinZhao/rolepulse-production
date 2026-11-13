"""Optional, strictly guarded layout normalisation for resume extraction.

The model is only allowed to **regroup and reorder existing lines** into
sections.  It never rewrites a line, never adds facts and never drops content.
Every response is validated against the source line set before use; a single
mismatch (missing line, duplicate line, unknown heading, timeout, network
error) falls back to the untouched document.

This keeps the deterministic rule extractor as the only source of resume
facts, while still fixing the two layouts rules struggle with most: scanned
(two-column) PDFs and documents whose section headings were lost.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable, Iterable

from app.core.config import settings
from app.services.talent_profile.document_parser import ExtractedDocument, SourceLine
from app.services.talent_profile.resume_blocks import ResumeTextBlock

Completer = Callable[[str], dict | None]

SECTION_HEADINGS: tuple[str, ...] = (
    "基本信息",
    "求职意向",
    "教育经历",
    "专业技能",
    "项目经历",
    "工作经历",
    "实习经历",
    "校园经历",
    "获奖情况",
    "证书",
    "自我评价",
    "其他",
)

_SECTION_HEADING_PATTERN = re.compile(
    r"^(?:" + "|".join(SECTION_HEADINGS) + r")\s*[:：]?$",
    re.I,
)
_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_PHONE = re.compile(r"(?<!\d)(?:\+?86[-\s]?)?1[3-9](?:[-\s]?\d){9}(?!\d)")
_ID_NUMBER = re.compile(r"(?<!\d)\d{17}[\dXx](?!\d)")
_CJK_NAME = re.compile(r"^[一-鿿·]{2,8}$")
_LABELED_NAME = re.compile(
    r"((?:姓名|Name)\s*[:：]\s*)([一-鿿·]{2,8}|[A-Za-z][A-Za-z .'-]{1,40})",
    re.I,
)
_SENSITIVE_VALUE_LABEL = re.compile(
    r"((?:出生日期|出生年月|生日|年龄|现居住地|居住地址|家庭住址|联系地址|通讯地址|"
    r"籍贯|身份证号?|证件号码|民族|政治面貌|家庭地址|住址|地址)\s*[:：]\s*).*$",
    re.I,
)
_NAME_LIKE_HEADINGS = {
    "基本信息", "个人信息", "个人资料", "联系方式", "求职意向", "教育背景",
    "教育经历", "学习经历", "工作经历", "实习经历", "项目经历", "项目经验", "其他",
    "专业技能", "技能特长", "自我评价", "获奖情况", "证书", "荣誉",
}


@dataclass(frozen=True)
class LayoutNormalization:
    """Validated layout result: a permutation of the source lines."""

    lines: tuple[str, ...]
    inserted_headings: tuple[str, ...]
    source: str = "llm"


def _document_lines(extracted: ExtractedDocument) -> list[str]:
    lines = [source.text.strip() for source in extracted.source_lines if source.text.strip()]
    if lines:
        return lines
    return [line.strip() for line in extracted.text.splitlines() if line.strip()]


def should_normalize(
    extracted: ExtractedDocument, blocks: Iterable[ResumeTextBlock]
) -> bool:
    """Only spend a model call on inputs where rules demonstrably struggle."""

    if "ocr" in extracted.method.lower():
        return True
    block_list = list(blocks)
    headings = sum(1 for block in block_list if _SECTION_HEADING_PATTERN.match(block.text))
    if headings < 2:
        return True
    if len(block_list) >= 12 and max((len(block.text) for block in block_list), default=0) > 80:
        return True
    return False


def mask_sensitive_lines(lines: list[str]) -> list[str]:
    """Replace personal identifiers before any model call.

    Names are only masked on the first line, where a resume almost always puts
    the candidate name; elsewhere a CJK token is far more likely to be a skill
    or a school name and must survive for section classification.
    """

    masked: list[str] = []
    for index, line in enumerate(lines):
        value = _EMAIL.sub("[邮箱]", line)
        value = _PHONE.sub("[电话]", value)
        value = _ID_NUMBER.sub("[证件号]", value)
        value = _SENSITIVE_VALUE_LABEL.sub(r"\1[个人信息]", value)
        value = _LABELED_NAME.sub(r"\1[姓名]", value)
        if (
            index < 5
            and _CJK_NAME.match(value.strip())
            and value.strip() not in _NAME_LIKE_HEADINGS
        ):
            value = "[姓名]"
        masked.append(value)
    return masked


def guard_sections(source_count: int, sections: object) -> bool:
    """Accept only a permutation of ``0..source_count-1`` under known headings."""

    if not isinstance(sections, list) or not sections:
        return False
    seen: list[int] = []
    for section in sections:
        if not isinstance(section, dict):
            return False
        heading = str(section.get("heading") or "").strip()
        if heading not in SECTION_HEADINGS:
            return False
        indices = section.get("lines")
        if not isinstance(indices, list) or not indices:
            return False
        for value in indices:
            if isinstance(value, bool) or not isinstance(value, int):
                return False
            if value < 0 or value >= source_count:
                return False
            seen.append(value)
    return len(seen) == source_count and len(set(seen)) == source_count


def build_prompt(lines: list[str]) -> str:
    listing = "\n".join(f"{index}: {text}" for index, text in enumerate(lines))
    return (
        "你是简历版式整理器。只允许把已有行重新分组到章节并调整顺序，"
        "禁止改写、删减、翻译或补充任何一行文字。\n"
        f"可选章节名：{'、'.join(SECTION_HEADINGS)}。\n"
        '输出 JSON：{"sections":[{"heading":"章节名","lines":[0,1,2]}]}\n'
        "要求：0 到 N-1 每个行号必须恰好出现一次，且每行只能属于一个章节；"
        "无法判断归属的行放进「其他」。\n\n"
        f"共 {len(lines)} 行：\n{listing}"
    )


def default_completer() -> Completer | None:
    """Build a model call only when the feature is explicitly enabled and keyed."""

    if not settings.resume_layout_normalize:
        return None
    dedicated = bool(settings.resume_llm_base_url.strip())
    base_url = str(settings.resume_llm_base_url if dedicated else settings.spark_api_base_url or "").strip()
    api_key = str(settings.resume_llm_api_key if dedicated else settings.spark_api_password or settings.spark_api_key or "").strip()
    model = settings.resume_llm_model if dedicated else settings.spark_model
    if not base_url or not api_key:
        return None
    from app.integrations.llm.openai_compatible import OpenAICompatibleEnricher

    enricher = OpenAICompatibleEnricher(base_url, api_key, model)
    if not enricher.enabled:
        return None
    timeout = settings.resume_layout_normalize_timeout_seconds
    return lambda prompt: enricher.request_json(prompt, timeout=timeout)


def normalize_layout(
    extracted: ExtractedDocument,
    *,
    complete: Completer | None = None,
) -> LayoutNormalization | None:
    """Return a guarded reordering, or ``None`` to keep the original document."""

    lines = _document_lines(extracted)
    if len(lines) < 3:
        return None
    completer = complete if complete is not None else default_completer()
    if completer is None:
        return None

    payload = completer(build_prompt(mask_sensitive_lines(lines)))
    if not isinstance(payload, dict):
        return None
    sections = payload.get("sections")
    if not guard_sections(len(lines), sections):
        return None

    ordered: list[str] = []
    inserted: list[str] = []
    for section in sections:  # type: ignore[union-attr]
        indices: list[int] = section["lines"]
        heading = str(section["heading"]).strip()
        first_line = lines[indices[0]]
        if not _SECTION_HEADING_PATTERN.match(first_line) and first_line.strip() != heading:
            ordered.append(heading)
            inserted.append(heading)
        ordered.extend(lines[index] for index in indices)

    if len(ordered) - len(inserted) != len(lines):
        return None
    return LayoutNormalization(tuple(ordered), tuple(inserted))


def apply_layout_normalization(
    extracted: ExtractedDocument, normalization: LayoutNormalization
) -> ExtractedDocument:
    """Rebuild the document in normalised order while keeping line metadata."""

    metadata: dict[str, SourceLine] = {
        source.text.strip(): source
        for source in extracted.source_lines
        if source.text.strip()
    }
    sources: list[SourceLine] = []
    for text in normalization.lines:
        original = metadata.get(text)
        kind = "heading" if _SECTION_HEADING_PATTERN.match(text) else (
            original.kind if original else "text"
        )
        sources.append(
            SourceLine(
                text=text,
                page_index=original.page_index if original else None,
                bbox=original.bbox if original else None,
                confidence=original.confidence if original else None,
                kind=kind,
            )
        )
    return ExtractedDocument(
        text="\n".join(source.text for source in sources),
        method=extracted.method,
        source_lines=tuple(sources),
    )
