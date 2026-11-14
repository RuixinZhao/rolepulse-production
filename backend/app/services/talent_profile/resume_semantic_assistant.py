"""Evidence-constrained semantic recovery for rule-unclassified resume text."""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from typing import Callable

from app.core.config import settings
from app.services.talent_profile.layout_normalizer import mask_sensitive_lines
from app.services.talent_profile.resume_blocks import ResumeTextBlock

SemanticCompleter = Callable[[str], dict | None]

CLASSIFICATION_CATEGORIES = {
    "基本信息",
    "教育经历",
    "工作经历",
    "项目经历",
    "技能",
    "工具",
    "证书",
    "获奖",
    "自我评价",
    "其他",
}

ENTITY_CATEGORY = {
    "education": "教育经历",
    "work_experience": "工作经历",
    "project": "项目经历",
    "skill": "技能",
    "tool": "工具",
    "certificate": "证书",
    "award": "获奖",
}

ENTITY_FIELDS = {
    "education": {"school", "major", "degree_label", "start_date", "end_date"},
    "work_experience": {
        "company", "title", "start_date", "end_date", "description", "responsibilities",
    },
    "project": {
        "name", "role", "start_date", "end_date", "technologies", "description",
        "responsibilities",
    },
    "skill": {"name"},
    "tool": {"name"},
    "certificate": {"name", "issuer", "date"},
    "award": {"name", "issuer", "date"},
}

_ENTITY_REQUIRED = {
    "education": ("school",),
    "work_experience": ("company", "title"),
    "project": ("name",),
    "skill": ("name",),
    "tool": ("name",),
    "certificate": ("name",),
    "award": ("name",),
}
_MAX_TARGET_BLOCKS = 80
_MAX_PROMPT_CHARS = 18000
_MIN_CLASSIFICATION_CONFIDENCE = 0.65
_MIN_ENTITY_CONFIDENCE = 0.72
logger = logging.getLogger(__name__)


@dataclass
class SemanticAssistResult:
    attempted: bool = False
    response_received: bool = False
    classifications: dict[str, dict] = field(default_factory=dict)
    records: list[dict] = field(default_factory=list)
    omitted_block_count: int = 0

    @property
    def accepted_block_ids(self) -> set[str]:
        return set(self.classifications)


def default_semantic_completer() -> SemanticCompleter | None:
    if not settings.resume_semantic_enrichment:
        return None
    base_url = settings.resume_llm_base_url
    api_key = settings.resume_llm_api_key
    if not base_url or not api_key:
        return None

    from app.integrations.llm.openai_compatible import OpenAICompatibleEnricher

    client = OpenAICompatibleEnricher(
        base_url, api_key, settings.resume_llm_model
    )
    if not client.enabled:
        return None
    timeout = settings.resume_semantic_timeout_seconds
    return lambda prompt: client.request_json(prompt, timeout=timeout)


def _normalise(value: object) -> str:
    return re.sub(r"\s+", "", str(value or "")).casefold()


def _confidence(value: object, threshold: float) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    if not 0 <= number <= 1 or number < threshold:
        return None
    return number


def _is_supported(value: str, source: str) -> bool:
    return bool(value.strip()) and _normalise(value) in _normalise(source)


def _prompt_blocks(
    blocks: tuple[ResumeTextBlock, ...], target_ids: set[str]
) -> tuple[list[dict], list[ResumeTextBlock], int]:
    masked = mask_sensitive_lines([block.text for block in blocks])
    target_indices = [
        index for index, block in enumerate(blocks) if block.block_id in target_ids
    ]
    selected_targets: list[int] = []
    prompt_characters = 0
    for index in target_indices:
        text = masked[index]
        if len(selected_targets) >= _MAX_TARGET_BLOCKS:
            break
        if selected_targets and prompt_characters + len(text) > _MAX_PROMPT_CHARS:
            break
        selected_targets.append(index)
        prompt_characters += len(text)

    selected_target_ids = {blocks[index].block_id for index in selected_targets}
    context_indices = {
        neighbor
        for index in selected_targets
        for neighbor in (index - 1, index + 1)
        if 0 <= neighbor < len(blocks)
        and blocks[neighbor].block_id not in selected_target_ids
    }
    selected_indices = sorted(set(selected_targets) | context_indices)
    rows = [
        {
            "block_id": blocks[index].block_id,
            "target": index in selected_targets,
            "text": masked[index],
        }
        for index in selected_indices
    ]
    return rows, [blocks[index] for index in selected_targets], len(target_indices) - len(selected_targets)


def _build_prompt(rows: list[dict], target_ids: set[str]) -> str:
    schema = {
        "classifications": [
            {
                "block_id": "b0001",
                "category": "教育经历",
                "confidence": 0.92,
                "evidence_quote": "从该原文块逐字复制的短句",
            }
        ],
        "records": [
            {
                "kind": "education",
                "block_ids": ["b0001"],
                "fields": {"school": "原文中的学校名称", "major": "原文中的专业"},
                "confidence": 0.9,
                "evidence_quote": "从所引原文块逐字复制的连续片段",
            }
        ],
    }
    return (
        "你是简历语义归类与结构化助手。规则程序已经处理了大部分内容；"
        "现在只分析 target=true 的原文块，context 块仅用于理解相邻语境。\n"
        f"可用 block_id：{json.dumps(sorted(target_ids), ensure_ascii=False)}\n"
        f"允许的归类：{json.dumps(sorted(CLASSIFICATION_CATEGORIES), ensure_ascii=False)}。\n"
        "请尽可能为每个 target 块给出最合适的归类。标题、空泛模板语句可归为其他。"
        "分类必须引用该块内真实存在的 evidence_quote。\n"
        "可抽取的记录 kind 仅限 education、work_experience、project、skill、tool、certificate、award。"
        "记录只能引用 target 块，block_ids 必须来自可用 block_id；不能引用 context 块。\n"
        "字段值必须逐字出现在所引用的 target 原文中，不要改写、总结、推断、补全或翻译。"
        "日期也先按原文格式返回。教育经历至少包含 school；项目至少包含 name；"
        "工作经历至少包含 company 或 title；其他记录至少包含 name。"
        "个人姓名、电话、邮箱、证件号码不需要提取。\n"
        "证据必须是所引用原文的连续原句；不确定时省略记录或省略字段。"
        "confidence 为 0 到 1 的数值，不要把猜测写成高置信度。\n"
        f"只返回 JSON，结构示例：{json.dumps(schema, ensure_ascii=False)}\n"
        f"原文块：{json.dumps(rows, ensure_ascii=False)}"
    )


def _validated_record(
    raw: object,
    eligible_ids: set[str],
    blocks_by_id: dict[str, ResumeTextBlock],
    classifications: dict[str, dict],
) -> dict | None:
    if not isinstance(raw, dict):
        return None
    kind = raw.get("kind")
    if not isinstance(kind, str) or kind not in ENTITY_FIELDS:
        return None
    confidence = _confidence(raw.get("confidence"), _MIN_ENTITY_CONFIDENCE)
    block_ids = raw.get("block_ids")
    if confidence is None or not isinstance(block_ids, list):
        return None
    references = list(dict.fromkeys(
        value for value in block_ids if isinstance(value, str) and value in eligible_ids
    ))
    if not references or len(references) != len(block_ids):
        return None

    category = ENTITY_CATEGORY[kind]
    if any(
        block_id in classifications
        and classifications[block_id]["category"] != category
        for block_id in references
    ):
        return None

    sources = [blocks_by_id[block_id].text for block_id in references]
    quote = raw.get("evidence_quote")
    if not isinstance(quote, str) or not any(_is_supported(quote, text) for text in sources):
        return None
    raw_fields = raw.get("fields")
    if not isinstance(raw_fields, dict):
        return None

    fields: dict[str, str | list[str]] = {}
    for name, value in raw_fields.items():
        if not isinstance(name, str) or name not in ENTITY_FIELDS[kind]:
            continue
        if isinstance(value, str):
            text = value.strip()
            if text and len(text) <= 600 and any(_is_supported(text, source) for source in sources):
                fields[name] = text
        elif isinstance(value, list) and name in {"technologies", "responsibilities"}:
            accepted = [
                item.strip()
                for item in value[:20]
                if isinstance(item, str)
                and item.strip()
                and len(item.strip()) <= 300
                and any(_is_supported(item.strip(), source) for source in sources)
            ]
            if accepted:
                fields[name] = list(dict.fromkeys(accepted))

    required = _ENTITY_REQUIRED[kind]
    if kind == "work_experience":
        if not any(fields.get(name) for name in required):
            return None
    elif not fields.get(required[0]):
        return None

    return {
        "kind": kind,
        "block_ids": references,
        "fields": fields,
        "confidence": confidence,
        "evidence_quote": quote.strip(),
    }


def assist_unclassified(
    blocks: tuple[ResumeTextBlock, ...],
    unclassified_ids: list[str],
    *,
    complete: SemanticCompleter | None = None,
) -> SemanticAssistResult:
    """Classify and recover facts only from blocks not consumed by rule extraction."""

    result = SemanticAssistResult()
    if not unclassified_ids:
        return result
    completer = complete if complete is not None else default_semantic_completer()
    if completer is None:
        return result

    result.attempted = True
    blocks_by_id = {block.block_id: block for block in blocks}
    target_ids = {block_id for block_id in unclassified_ids if block_id in blocks_by_id}
    if not target_ids:
        return result
    rows, target_blocks, result.omitted_block_count = _prompt_blocks(blocks, target_ids)
    eligible_ids = {block.block_id for block in target_blocks}
    try:
        payload = completer(_build_prompt(rows, eligible_ids))
    except Exception as error:
        logger.warning("resume semantic enrichment failed (%s)", type(error).__name__)
        return result
    if not isinstance(payload, dict):
        return result
    result.response_received = True

    raw_classifications = payload.get("classifications")
    if isinstance(raw_classifications, list):
        for item in raw_classifications:
            if not isinstance(item, dict):
                continue
            block_id = item.get("block_id")
            category = item.get("category")
            confidence = _confidence(
                item.get("confidence"), _MIN_CLASSIFICATION_CONFIDENCE
            )
            quote = item.get("evidence_quote")
            block = blocks_by_id.get(block_id) if isinstance(block_id, str) else None
            if (
                block is None
                or block_id not in eligible_ids
                or not isinstance(category, str)
                or category == "其他"
                or category not in CLASSIFICATION_CATEGORIES
                or confidence is None
                or not isinstance(quote, str)
                or not _is_supported(quote, block.text)
            ):
                continue
            result.classifications.setdefault(
                block_id,
                {
                    "category": category,
                    "confidence": confidence,
                    "source": f"{settings.llm_provider}_semantic",
                },
            )

    raw_records = payload.get("records")
    if isinstance(raw_records, list):
        for raw in raw_records:
            record = _validated_record(
                raw, eligible_ids, blocks_by_id, result.classifications
            )
            if record is None:
                continue
            result.records.append(record)
            category = ENTITY_CATEGORY[record["kind"]]
            for block_id in record["block_ids"]:
                result.classifications.setdefault(
                    block_id,
                    {
                        "category": category,
                        "confidence": record["confidence"],
                        "source": f"{settings.llm_provider}_semantic",
                    },
                )

    return result
