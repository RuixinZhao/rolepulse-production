"""Evidence-grounded Spark synthesis for exact schema-v2 role graphs."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
import hashlib
import json
import re
from typing import Any, Literal, Mapping, Protocol, Sequence

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from app.schemas.data_governance.knowledge_graph import (
    EducationLevel,
    JobKnowledgeGraph,
    RequirementType,
    SkillCategory,
    validate_knowledge_graph,
)


SYSTEM_PROMPT = """你是岗位知识图谱的数据治理助手。
KNOWLEDGE_GRAPH_SCHEMA.md v2.0 是唯一最高优先级规范。你的输出只是待校验的语义草稿，
不能发布，也不能绕过证据、补造事实或改写证据原文。只能返回一个 JSON 对象，不要输出
Markdown、解释或额外字段。无法被证据支持的职责、技能或要求必须省略。

技能节点不是对职位原文的逐项复制。必须先提取候选技能，再执行一次专业技能清洗；只有具有
明确专业对象、可通过学习或实践掌握、能够被测试或验证的技术、工具、平台、方法和领域知识
才能进入技能节点。团队协作、学习能力、细节把控、责任心、执行能力等通用素质不得进入技能
节点，应保留在岗位定义中。"""


class JsonGeneratingClient(Protocol):
    async def generate_json(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        response_schema: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]: ...


class _DraftModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DraftResponsibility(_DraftModel):
    name: str
    description: str
    evidence_ids: list[str]

    @field_validator("name", "description")
    @classmethod
    def not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("must not be blank")
        return value


class DraftSkill(_DraftModel):
    name: str
    aliases: list[str]
    category: SkillCategory

    @field_validator("name")
    @classmethod
    def not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("must not be blank")
        return value


class DraftRequirement(_DraftModel):
    skill_name: str
    required_level: int = Field(ge=1, le=4)
    requirement_type: RequirementType
    weight: float = Field(ge=0, le=1)
    evidence_ids: list[str]


class DraftPrerequisite(_DraftModel):
    from_skill_name: str
    to_skill_name: str
    evidence_ids: list[str]


class DraftResponsibilitySkill(_DraftModel):
    responsibility_name: str
    skill_name: str


class SparkRoleDraft(_DraftModel):
    graph_eligible: bool = True
    definition: str
    general_qualities: list[str] = Field(default_factory=list)
    experience_years_min: int | None
    experience_years_max: int | None
    education_min: EducationLevel | None
    industries: list[str]
    responsibilities: list[DraftResponsibility]
    skills: list[DraftSkill]
    requirements: list[DraftRequirement]
    prerequisites: list[DraftPrerequisite]
    responsibility_skills: list[DraftResponsibilitySkill]

    @field_validator("definition")
    @classmethod
    def definition_not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("must not be blank")
        return value


@dataclass(frozen=True, slots=True)
class RoleCandidate:
    title: str
    records: tuple[Mapping[str, Any], ...]
    role_id: str | None = None


@dataclass(frozen=True, slots=True)
class EvidenceCatalog:
    records: tuple[dict[str, Any], ...]
    prompt_items: tuple[dict[str, str], ...]


@dataclass(frozen=True, slots=True)
class SynthesizedGraph:
    graph: JobKnowledgeGraph
    warnings: tuple[dict[str, Any], ...]


def _record_id(record: Mapping[str, Any]) -> str:
    value = str(record.get("record_id") or record.get("id") or "").strip()
    if not value:
        raise ValueError("governed JD record is missing record_id")
    return value


def _split_role_titles(value: str) -> tuple[str, ...]:
    title = value.strip()
    if not title:
        return ()
    parts = [
        part.strip()
        for part in re.split(r"[、，,/；;]+", title)
        if part.strip()
    ]
    if len(parts) > 1 and all(len(part) >= 2 for part in parts):
        return tuple(dict.fromkeys(parts))
    return (title,)


def select_role_candidates(
    payload: Mapping[str, Any],
) -> tuple[tuple[RoleCandidate, ...], tuple[dict[str, Any], ...]]:
    raw_records = payload.get("records")
    if not isinstance(raw_records, list) or not all(
        isinstance(record, dict) for record in raw_records
    ):
        raise ValueError("governed_jds.json 必须包含 records 对象数组")

    accepted: dict[tuple[str | None, str], list[Mapping[str, Any]]] = {}
    excluded: list[dict[str, Any]] = []
    for record in sorted(raw_records, key=_record_id):
        record_id = _record_id(record)
        canonical = "canonical_role_id" in record
        role_id = record.get("canonical_role_id") if canonical else None
        title = str(
            (record.get("canonical_role_name") if canonical else record.get("normalized_title"))
            or ""
        ).strip()
        reason: str | None = None
        if record.get("compliance_status") != "public_page_collected":
            reason = "compliance_status_not_allowed"
        elif record.get("is_latest_version") is not True:
            reason = "latest_version_not_confirmed"
        elif record.get("discard_reason") not in (None, ""):
            reason = "discarded_upstream"
        elif record.get("cleaning_status") != "valid":
            reason = f"cleaning_status_{record.get('cleaning_status') or 'missing'}"
        elif canonical and (not role_id or not record.get("canonical_role_name")):
            reason = "approved_primary_role_missing"
        elif not title:
            reason = "normalized_title_missing"
        if reason is not None:
            excluded.append(
                {
                    "record_id": record_id,
                    "normalized_title": title or None,
                    "reason": reason,
                }
            )
            continue
        titles = (title,) if canonical else _split_role_titles(title)
        for role_title in titles:
            accepted.setdefault((role_id, role_title), []).append(record)

    candidates = tuple(
        RoleCandidate(title, tuple(records), role_id)
        for (role_id, title), records in sorted(
            accepted.items(), key=lambda item: (item[0][1], item[0][0] or "")
        )
    )
    return candidates, tuple(excluded)


def _observed_at(record: Mapping[str, Any]) -> str:
    for field in ("published_at", "published_at_parsed", "crawled_at"):
        value = str(record.get(field) or "").strip()
        if value:
            try:
                return date.fromisoformat(value[:10]).isoformat()
            except ValueError:
                continue
    raise ValueError(f"record {_record_id(record)!r} has no observation date")


def _string_items(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value.strip()] if value.strip() else []
    if isinstance(value, list):
        return [
            item.strip()
            for item in value
            if isinstance(item, str) and item.strip()
        ]
    return []


def build_evidence_catalog(candidate: RoleCandidate) -> EvidenceCatalog:
    rows: list[tuple[str, Mapping[str, Any], str]] = []
    for record in sorted(candidate.records, key=_record_id):
        candidates = [
            ("岗位名称", str(record.get("job_title") or "").strip()),
            *[
                ("岗位职责", value)
                for value in _string_items(record.get("responsibilities"))
            ],
            *[
                ("任职要求", value)
                for value in _string_items(record.get("requirements"))
            ],
            *[
                ("显式技能", value)
                for value in _string_items(record.get("skills"))
            ],
            ("学历要求", str(record.get("education") or "").strip()),
        ]
        seen: set[str] = set()
        for kind, excerpt in candidates:
            excerpt = excerpt[:200].strip()
            if not excerpt or excerpt in seen:
                continue
            seen.add(excerpt)
            rows.append((kind, record, excerpt))

    records: list[dict[str, Any]] = []
    prompt_items: list[dict[str, str]] = []
    for index, (kind, record, excerpt) in enumerate(rows, start=1):
        evidence_id = f"ev_{index:06d}"
        published = str(record.get("published_at") or "").strip()
        records.append(
            {
                "id": evidence_id,
                "source_type": "jd",
                "source_ref": str(record.get("source_url") or _record_id(record)),
                "company": str(record.get("company_name") or "").strip() or None,
                "observed_at": _observed_at(record),
                "stance": "support",
                "excerpt": excerpt,
                "confidence": 0.85 if published else 0.75,
            }
        )
        prompt_items.append(
            {
                "id": evidence_id,
                "kind": kind,
                "excerpt": excerpt,
            }
        )
    return EvidenceCatalog(tuple(records), tuple(prompt_items))


def _source_observations(candidate: RoleCandidate) -> dict[str, list[Any]]:
    return {
        "experience_years_min": sorted(
            {
                record["experience_min_years"]
                for record in candidate.records
                if record.get("experience_min_years") is not None
            }
        ),
        "experience_years_max": sorted(
            {
                record["experience_max_years"]
                for record in candidate.records
                if record.get("experience_max_years") is not None
            }
        ),
        "education": sorted(
            {
                str(
                    record.get("normalized_education")
                    or record.get("education")
                ).strip()
                for record in candidate.records
                if str(
                    record.get("normalized_education")
                    or record.get("education")
                    or ""
                ).strip()
            }
        ),
        "industries": sorted(
            {
                str(record.get("industry") or "").strip()
                for record in candidate.records
                if str(record.get("industry") or "").strip()
            }
        ),
    }


def graph_input_digest(
    candidate: RoleCandidate, catalog: EvidenceCatalog, *, provider: str, model: str,
) -> str:
    # Evidence IDs are assigned in traversal order. Hash the actual source and
    # excerpt instead, so reordering a JD's requirements does not trigger a run.
    def canonical(value: Any) -> str:
        return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))

    facts = sorted(
        canonical({**{k: v for k, v in evidence.items() if k != "id"}, "kind": prompt["kind"]})
        for evidence, prompt in zip(catalog.records, catalog.prompt_items, strict=True)
    )
    payload = {
        "policy": "two-stage-professional-v1",  # bump when synthesis rules change
        "provider": provider, "model": model, "role": candidate.title,
        "observations": _source_observations(candidate), "evidence": facts,
    }
    return hashlib.sha256(canonical(payload).encode("utf-8")).hexdigest()


def _prompt(candidate: RoleCandidate, catalog: EvidenceCatalog) -> str:
    schema_example = {
        "graph_eligible": True,
        "definition": "岗位定义（包含从技能候选中移出的通用素质）",
        "general_qualities": ["不进入技能节点的通用素质"],
        "experience_years_min": None,
        "experience_years_max": None,
        "education_min": None,
        "industries": [],
        "responsibilities": [
            {
                "name": "简短职责名",
                "description": "职责描述",
                "evidence_ids": ["ev_000001"],
            }
        ],
        "skills": [
            {
                "name": "规范技能名",
                "aliases": [],
                "category": "domain",
            }
        ],
        "requirements": [
            {
                "skill_name": "必须与 skills.name 完全一致",
                "required_level": 2,
                "requirement_type": "required",
                "weight": 0.8,
                "evidence_ids": ["ev_000001"],
            }
        ],
        "prerequisites": [
            {
                "from_skill_name": "基础技能",
                "to_skill_name": "目标技能",
                "evidence_ids": [],
            }
        ],
        "responsibility_skills": [
            {
                "responsibility_name": "必须与 responsibilities.name 完全一致",
                "skill_name": "必须与 skills.name 完全一致",
            }
        ],
    }
    source_observations = _source_observations(candidate)
    return f"""目标岗位：{candidate.title}

证据目录（只能引用其中的 id，摘录不得改写）：
{json.dumps(catalog.prompt_items, ensure_ascii=False, indent=2)}

上游已归一化观测：
{json.dumps(source_observations, ensure_ascii=False, indent=2)}

只返回以下结构的 JSON 对象：
{json.dumps(schema_example, ensure_ascii=False, indent=2)}

规则：
1. 先从证据中提取候选技能，再逐项执行第二次专业性清洗，禁止把原文 skills 或任职要求直接整表映射为图谱技能。
2. 专业技能必须同时满足：有明确专业名称或对象；可经学习、训练或实践掌握；可通过任务、作品、考试或操作验证；与岗位专业工作直接相关。
3. 可以进入 skills 的示例包括 Python、Java、SQL、MySQL、数据库设计、PyTorch、数据标注工具、Spark、RAG、大模型微调等具体技术、工具、平台、协议、算法、专业方法或领域知识。
4. 团队协作、团队合作、沟通能力、学习能力、细节把控、认真细致、责任心、执行能力、抗压能力、主动性、自驱力、时间管理等态度或通用素质不得进入 skills、requirements、prerequisites、responsibility_skills。
5. 被清洗掉的通用素质去重后写入 general_qualities，并自然合并进 definition；不得丢失其岗位介绍语义。skills 中不要输出 soft_skill。category 枚举仍只能是 programming_language/framework/tool/foundation/domain/soft_skill。
6. education_min 只能是 none/associate/bachelor/master/phd/null。
7. required_level 只能是 1、2、3、4；weight 在 0 到 1。
8. 每条职责和岗位技能要求必须有直接支持它的 evidence_ids；无直接证据就不要输出。
9. prerequisite 只表示“基础技能 -> 目标技能”，不得自环或形成环；专家常识关系可用空证据。
10. 不生成相邻岗位、新岗位指标、ID、版本信息或证据正文，这些由严格校验器生成。
11. 这是 draft；只总结当前岗位，不把公司、地点、薪资、福利当作职责或技能。
12. graph_eligible 只有在最终至少存在一项“有直接证据的专业技能岗位要求”时才能为 true。若清洗后没有这种技能，必须设为 false，并把 skills、requirements、prerequisites、responsibility_skills 全部返回空数组；绝不能为了保留岗位而猜测、补造或把通用素质改名成专业技能。"""


async def _generate_validated_draft(
    client: JsonGeneratingClient,
    prompt: str,
) -> SparkRoleDraft:
    first = await client.generate_json(
        system_prompt=SYSTEM_PROMPT,
        user_prompt=prompt,
        response_schema=SparkRoleDraft.model_json_schema(),
    )
    try:
        return SparkRoleDraft.model_validate(first)
    except ValidationError as first_error:
        repair_prompt = (
            prompt
            + "\n\n上次返回未通过结构校验。请修正后仍只返回 JSON。校验错误：\n"
            + json.dumps(
                first_error.errors(
                    include_url=False,
                    include_input=False,
                ),
                ensure_ascii=False,
            )
            + "\n上次返回：\n"
            + json.dumps(first, ensure_ascii=False)
        )
        repaired = await client.generate_json(
            system_prompt=SYSTEM_PROMPT,
            user_prompt=repair_prompt,
            response_schema=SparkRoleDraft.model_json_schema(),
        )
        return SparkRoleDraft.model_validate(repaired)


def _professional_skill_review_prompt(
    candidate: RoleCandidate,
    initial_draft: SparkRoleDraft,
) -> str:
    return f"""这是岗位“{candidate.title}”图谱同步的强制第二阶段：专业技能复核。
每次有新数据并执行同步时都必须重新执行本阶段，不能复用上一次清洗结果，也不能跳过。

请逐项复核下方第一阶段草稿中的 skills，并同步检查 requirements、prerequisites、responsibility_skills 的技能引用：
1. skills 只保留可学习、可训练、可通过任务/作品/考试/实际操作验证，并与岗位专业工作直接相关的具体技术、工具、平台、协议、算法、专业方法或领域知识。
2. Python、Java、SQL、MySQL、数据库设计、PyTorch、数据标注工具、Spark、RAG、大模型微调等可以保留。
3. 团队协作、沟通能力、学习能力、细节把控、认真细致、责任心、执行力、抗压能力、主动性、自驱力、时间管理等通用素质必须从所有技能和技能关系中移除。
4. 被移除的通用素质去重后加入 general_qualities，并自然写入 definition，保留岗位介绍语义。
5. 删除技能时同时删除引用它的 requirements、prerequisites、responsibility_skills；不得留下悬空引用。
6. 不得补充证据未支持的职责、技能或事实，不得改写 evidence_ids，不得改变 draft 字段结构。
7. 复核结束后，只有至少一项专业技能同时存在于 requirements 且带有直接 evidence_ids，graph_eligible 才能为 true。
8. 若没有任何符合条件的专业技能，graph_eligible 必须为 false，同时清空 skills、requirements、prerequisites、responsibility_skills。不要为了让岗位进入图谱而推断技能。
9. 最终仍只返回符合给定 schema 的 JSON 对象，不要输出解释。

第一阶段草稿：
{json.dumps(initial_draft.model_dump(mode="json"), ensure_ascii=False, indent=2)}"""


async def synthesize_role_draft(
    client: JsonGeneratingClient,
    candidate: RoleCandidate,
    catalog: EvidenceCatalog,
) -> SparkRoleDraft:
    # Every synchronization deliberately performs two Spark stages. The
    # deterministic finalizer is only a safety net if the model overlooks a
    # generic quality; it does not replace this mandatory model review.
    initial_draft = await _generate_validated_draft(
        client,
        _prompt(candidate, catalog),
    )
    return await _generate_validated_draft(
        client,
        _professional_skill_review_prompt(candidate, initial_draft),
    )


def _hash_suffix(value: str, length: int = 12) -> str:
    return hashlib.sha256(value.strip().casefold().encode("utf-8")).hexdigest()[
        :length
    ]


def _normalized_capability_name(value: str) -> str:
    normalized = re.sub(r"[\s\-_/·，,、。；;：:（）()]+", "", value).casefold()
    for prefix in ("良好的", "较强的", "优秀的", "较好的", "具备", "拥有"):
        if normalized.startswith(prefix):
            normalized = normalized.removeprefix(prefix)
            break
    return normalized


_GENERAL_QUALITY_NAMES = frozenset(
    _normalized_capability_name(value)
    for value in (
        "团队协作",
        "团队协作能力",
        "团队合作",
        "团队合作能力",
        "沟通能力",
        "沟通协调能力",
        "学习能力",
        "快速学习能力",
        "细节把控",
        "细节把控能力",
        "认真细致",
        "工作细致",
        "责任心",
        "执行能力",
        "抗压能力",
        "主动性",
        "积极主动",
        "自驱力",
        "自我驱动",
        "时间管理",
        "逻辑思维",
        "问题解决能力",
        "创新能力",
    )
)


def _is_professional_skill(skill: DraftSkill) -> bool:
    if skill.category == "soft_skill":
        return False
    return _normalized_capability_name(skill.name) not in _GENERAL_QUALITY_NAMES


def _definition_with_general_qualities(
    definition: str,
    qualities: Sequence[str],
) -> str:
    base = definition.strip()
    unique: list[str] = []
    seen: set[str] = set()
    for value in qualities:
        label = value.strip()
        key = _normalized_capability_name(label)
        if not label or not key or key in seen or label in base:
            continue
        seen.add(key)
        unique.append(label)
    if not unique:
        return base
    return f"{base.rstrip('。；; ')}。岗位同时重视{'、'.join(unique)}等通用素质。"


def _education_from_records(
    records: Sequence[Mapping[str, Any]],
) -> EducationLevel | None:
    ranks: dict[str, EducationLevel] = {
        "不限": "none",
        "无": "none",
        "专科": "associate",
        "大专": "associate",
        "本科": "bachelor",
        "硕士": "master",
        "研究生": "master",
        "博士": "phd",
    }
    values: list[EducationLevel] = []
    for record in records:
        raw = str(
            record.get("normalized_education")
            or record.get("education")
            or ""
        )
        for label, normalized in ranks.items():
            if label in raw:
                values.append(normalized)
                break
    if not values:
        return None
    order = ["none", "associate", "bachelor", "master", "phd"]
    return max(values, key=order.index)


def _experience_from_records(
    records: Sequence[Mapping[str, Any]],
    field: Literal["experience_min_years", "experience_max_years"],
) -> int | None:
    values = [
        value
        for record in records
        if isinstance((value := record.get(field)), int)
        and not isinstance(value, bool)
        and value >= 0
    ]
    if not values:
        return None
    return min(values) if field == "experience_min_years" else max(values)


def _semantic_payload(graph: JobKnowledgeGraph) -> dict[str, Any]:
    value = graph.model_dump(mode="json")
    value.pop("graph_id")
    value.pop("version_meta")
    return value


def _change_summary(
    previous: JobKnowledgeGraph,
    *,
    skills: list[dict[str, Any]],
    requirements: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    previous_skills = {skill.id: skill for skill in previous.skills}
    current_skills = {skill["id"]: skill for skill in skills}
    previous_weights = {
        requirement.skill_id: requirement.weight
        for requirement in previous.requirements
    }
    current_weights = {
        requirement["skill_id"]: requirement["weight"]
        for requirement in requirements
    }
    current_evidence = {
        requirement["skill_id"]: requirement["evidence_ids"]
        for requirement in requirements
    }
    changes: list[dict[str, Any]] = []
    for skill_id in sorted(current_skills.keys() - previous_skills.keys()):
        changes.append(
            {
                "change_type": "added",
                "target_skill_id": skill_id,
                "note": f"新增技能：{current_skills[skill_id]['name']}",
                "evidence_ids": current_evidence.get(skill_id, []),
            }
        )
    for skill_id in sorted(previous_skills.keys() - current_skills.keys()):
        changes.append(
            {
                "change_type": "removed",
                "target_skill_id": skill_id,
                "note": f"移除技能：{previous_skills[skill_id].name}",
                "evidence_ids": [],
            }
        )
    for skill_id in sorted(current_skills.keys() & previous_skills.keys()):
        before = previous_weights.get(skill_id)
        after = current_weights.get(skill_id)
        if before is None or after is None or before == after:
            continue
        changes.append(
            {
                "change_type": "strengthened" if after > before else "weakened",
                "target_skill_id": skill_id,
                "note": f"技能权重由 {before:.2f} 调整为 {after:.2f}",
                "evidence_ids": current_evidence.get(skill_id, []),
            }
        )
    return changes


def _would_create_cycle(
    adjacency: dict[str, set[str]],
    source: str,
    target: str,
) -> bool:
    stack = [target]
    visited: set[str] = set()
    while stack:
        node = stack.pop()
        if node == source:
            return True
        if node in visited:
            continue
        visited.add(node)
        stack.extend(adjacency.get(node, ()))
    return False


def finalize_role_graph(
    *,
    candidate: RoleCandidate,
    catalog: EvidenceCatalog,
    draft: SparkRoleDraft,
    previous: JobKnowledgeGraph | None,
) -> SynthesizedGraph:
    allowed_evidence = {
        evidence["id"]: evidence for evidence in catalog.records
    }
    if previous is None:
        role_key = (
            candidate.role_id.removeprefix("role_")
            if candidate.role_id else f"job_{_hash_suffix(candidate.title)}"
        )
        version = 1
    else:
        role_key = previous.role.id.removeprefix("role_")
        version = previous.version_meta.content_version + 1
    role_id = f"role_{role_key}"
    graph_id = f"{role_key}_v{version}"

    removed_general_qualities = [
        item.name.strip()
        for item in draft.skills
        if not _is_professional_skill(item)
    ]
    definition = _definition_with_general_qualities(
        draft.definition,
        [*draft.general_qualities, *removed_general_qualities],
    )

    skill_by_name: dict[str, dict[str, Any]] = {}
    draft_skills = draft.skills if draft.graph_eligible else []
    for item in draft_skills:
        if not _is_professional_skill(item):
            continue
        key = item.name.strip().casefold()
        if key in skill_by_name:
            continue
        skill_by_name[key] = {
            "id": f"skill_{_hash_suffix(item.name)}",
            "type": "skill",
            "name": item.name.strip(),
            "aliases": list(
                dict.fromkeys(
                    alias.strip()
                    for alias in item.aliases
                    if alias.strip()
                    and alias.strip().casefold() != key
                )
            ),
            "category": item.category,
        }

    responsibilities: list[dict[str, Any]] = []
    responsibility_by_name: dict[str, dict[str, Any]] = {}
    for item in draft.responsibilities:
        key = item.name.strip().casefold()
        evidence_ids = list(
            dict.fromkeys(
                evidence_id
                for evidence_id in item.evidence_ids
                if evidence_id in allowed_evidence
            )
        )
        if key in responsibility_by_name or not evidence_ids:
            continue
        responsibility = {
            "id": (
                f"resp_{role_key}_{_hash_suffix(item.name, length=10)}"
            ),
            "type": "responsibility",
            "name": item.name.strip(),
            "description": item.description.strip(),
            "evidence_ids": evidence_ids,
        }
        responsibilities.append(responsibility)
        responsibility_by_name[key] = responsibility

    requirements: list[dict[str, Any]] = []
    requirement_skill_names: set[str] = set()
    for item in sorted(
        draft.requirements,
        key=lambda value: (-value.weight, value.skill_name.casefold()),
    ):
        skill_key = item.skill_name.strip().casefold()
        skill = skill_by_name.get(skill_key)
        evidence_ids = list(
            dict.fromkeys(
                evidence_id
                for evidence_id in item.evidence_ids
                if evidence_id in allowed_evidence
            )
        )
        if (
            skill is None
            or skill_key in requirement_skill_names
            or not evidence_ids
        ):
            continue
        requirement_skill_names.add(skill_key)
        requirements.append(
            {
                "id": (
                    f"req_{role_key}_{skill['id'].removeprefix('skill_')}"
                ),
                "role_id": role_id,
                "skill_id": skill["id"],
                "required_level": item.required_level,
                "requirement_type": item.requirement_type,
                "weight": item.weight,
                "evidence_ids": evidence_ids,
            }
        )

    responsibility_skills: list[dict[str, Any]] = []
    relation_pairs: set[tuple[str, str]] = set()
    for item in draft.responsibility_skills:
        responsibility = responsibility_by_name.get(
            item.responsibility_name.strip().casefold()
        )
        skill = skill_by_name.get(item.skill_name.strip().casefold())
        if responsibility is None or skill is None:
            continue
        pair = (responsibility["id"], skill["id"])
        if pair in relation_pairs:
            continue
        relation_pairs.add(pair)
        responsibility_skills.append(
            {
                "id": (
                    f"rs_{responsibility['id'].removeprefix('resp_')}_"
                    f"{skill['id'].removeprefix('skill_')}"
                ),
                "responsibility_id": responsibility["id"],
                "skill_id": skill["id"],
            }
        )

    prerequisites: list[dict[str, Any]] = []
    prerequisite_pairs: set[tuple[str, str]] = set()
    adjacency: dict[str, set[str]] = {}
    for item in draft.prerequisites:
        source = skill_by_name.get(item.from_skill_name.strip().casefold())
        target = skill_by_name.get(item.to_skill_name.strip().casefold())
        if source is None or target is None:
            continue
        pair = (source["id"], target["id"])
        if (
            pair[0] == pair[1]
            or pair in prerequisite_pairs
            or _would_create_cycle(adjacency, pair[0], pair[1])
        ):
            continue
        prerequisite_pairs.add(pair)
        adjacency.setdefault(pair[0], set()).add(pair[1])
        prerequisites.append(
            {
                "id": (
                    f"pre_{pair[0].removeprefix('skill_')}_"
                    f"{pair[1].removeprefix('skill_')}"
                ),
                "from_skill_id": pair[0],
                "to_skill_id": pair[1],
                "evidence_ids": list(
                    dict.fromkeys(
                        evidence_id
                        for evidence_id in item.evidence_ids
                        if evidence_id in allowed_evidence
                    )
                ),
            }
        )

    # A role enters the visual knowledge graph only when at least one
    # professional skill has an evidence-backed role requirement.  Preserve
    # the schema-v2 responsibility summary, but do not leave skill-only
    # fragments that could make an ineligible role look connected.
    if not requirements:
        responsibility_skills = []
        prerequisites = []

    used_skill_ids = {
        requirement["skill_id"] for requirement in requirements
    } | {
        relation["skill_id"] for relation in responsibility_skills
    } | {
        skill_id
        for relation in prerequisites
        for skill_id in (
            relation["from_skill_id"],
            relation["to_skill_id"],
        )
    }
    skills = [
        skill
        for skill in skill_by_name.values()
        if skill["id"] in used_skill_ids
    ]
    used_evidence_ids = {
        evidence_id
        for collection in (responsibilities, requirements, prerequisites)
        for item in collection
        for evidence_id in item["evidence_ids"]
    }
    evidences = [
        allowed_evidence[evidence_id]
        for evidence_id in allowed_evidence
        if evidence_id in used_evidence_ids
    ]

    industries = sorted(
        {
            str(record.get("industry") or "").strip()
            for record in candidate.records
            if str(record.get("industry") or "").strip()
        }
    )
    change_summary = (
        []
        if previous is None
        else _change_summary(
            previous,
            skills=skills,
            requirements=requirements,
        )
    )
    payload = {
        "schema_version": "2.0",
        "graph_id": graph_id,
        "version_meta": {
            "content_version": version,
            "based_on": None if previous is None else previous.graph_id,
            "status": "draft",
            "created_at": date.today().isoformat(),
            "effective_from": None,
            "change_summary": change_summary,
        },
        "role": {
            "id": role_id,
            "type": "role",
            "name": candidate.title,
            "definition": definition,
            "experience_years_min": _experience_from_records(
                candidate.records,
                "experience_min_years",
            ),
            "experience_years_max": _experience_from_records(
                candidate.records,
                "experience_max_years",
            ),
            "education_min": _education_from_records(candidate.records),
            "industries": industries,
        },
        "responsibilities": responsibilities,
        "skills": skills,
        "requirements": requirements,
        "prerequisites": prerequisites,
        "responsibility_skills": responsibility_skills,
        "related_roles": [],
        "evidences": evidences,
        "emerging_metrics": None,
    }
    graph, report = validate_knowledge_graph(payload)
    if graph is None or not report.is_valid:
        messages = "; ".join(
            f"{issue.path}: {issue.message}" for issue in report.errors
        )
        raise ValueError(f"模型图谱未通过 v2.0 严格校验：{messages}")
    return SynthesizedGraph(
        graph=graph,
        warnings=tuple(issue.to_dict() for issue in report.warnings),
    )


def graph_content_is_unchanged(
    previous: JobKnowledgeGraph,
    current: JobKnowledgeGraph,
) -> bool:
    return _semantic_payload(previous) == _semantic_payload(current)


__all__ = [
    "EvidenceCatalog",
    "JsonGeneratingClient",
    "RoleCandidate",
    "SparkRoleDraft",
    "SynthesizedGraph",
    "build_evidence_catalog",
    "finalize_role_graph",
    "graph_content_is_unchanged",
    "select_role_candidates",
    "synthesize_role_draft",
]
