"""Grounded Spark agent for auditable emerging-role comparisons."""

from __future__ import annotations

from datetime import date, datetime, timezone
import hashlib
import json
from pathlib import Path
import re
from typing import Any, Protocol

from app.core.config import Settings
from app.integrations.spark_factory import build_spark_client
from app.services.emerging_role_radar.knowledge_base import (
    RoleKnowledgeBase,
    normalized_name,
    similarity,
)
from app.services.emerging_role_radar.candidate_catalog import (
    EmergingRoleCandidateCatalog,
)


class JsonGeneratingClient(Protocol):
    async def generate_json(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        response_schema: dict[str, Any] | None = None,
    ) -> dict[str, Any]: ...


DUTY_BY_SKILL = {
    "ROS2 通信机制": "维护机器人数据通信与采集链路",
    "机器人数据采集": "建设机器人真机数据采集流程",
    "仿真数据清洗": "治理仿真与轨迹数据质量",
    "VLA 数据闭环": "维护 VLA 训练、评测与反馈闭环",
    "轨迹数据治理": "建立轨迹数据版本与质量标准",
    "机器人任务评测": "执行机器人任务数据评测",
}

MIN_SIMILAR_ROLE_SCORE = 0.45
SIMILAR_DIMENSION_SCORE = 0.75
MODEL_JUDGEMENTS = {
    "same_role": "模型认为三维信息指向同一既有岗位。",
    "candidate_specialization": "模型认为候选岗位是在既有岗位上的场景专业化。",
    "candidate_new_combination": "模型认为候选岗位形成了新的职责或能力组合。",
    "different_role": "模型认为两者属于差异明显的岗位。",
    "insufficient_evidence": "模型认为当前证据不足以完成稳定判断。",
}


def prepare_candidate(
    role: dict[str, Any],
    detail: dict[str, Any],
    recruitment_evidence: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Convert the live role response into the same three RAG dimensions."""

    service_evidence_ids = [item["id"] for item in detail.get("evidences", [])]
    direct_postings = [
        item
        for item in (recruitment_evidence or {}).get("job_postings", [])
        if item.get("association_type") == "direct_title"
    ]
    scoped_postings = direct_postings or (recruitment_evidence or {}).get(
        "job_postings", []
    )
    posting_evidence_ids = [str(item["id"]) for item in scoped_postings]
    evidence_ids = posting_evidence_ids or service_evidence_ids
    recruitment_statistics = (recruitment_evidence or {}).get("statistics", {})

    skill_values = [str(item["name"]) for item in detail.get("skills", [])]
    if direct_postings:
        skill_values = list(
            dict.fromkeys(
                value
                for posting in direct_postings
                for value in posting.get("capabilities", [])
                if value
            )
        ) or skill_values
    skills = [
        {
            "id": f"skill_{index}",
            "name": name,
            "kind": "skill",
            "evidence_ids": evidence_ids,
        }
        for index, name in enumerate(skill_values, 1)
    ]

    responsibility_values = [
        DUTY_BY_SKILL[name] for name in skill_values if name in DUTY_BY_SKILL
    ]
    if direct_postings:
        responsibility_values = list(
            dict.fromkeys(
                value
                for posting in direct_postings
                for value in posting.get("responsibilities", [])
                if value
            )
        ) or responsibility_values
    if not responsibility_values:
        responsibility_values = [
            str(name) for name in detail.get("responsibilities", []) if name
        ]
    responsibilities = [
        {
            "id": f"resp_{index}",
            "name": name,
            "description": name,
            "kind": "responsibility",
            "evidence_ids": evidence_ids,
        }
        for index, name in enumerate(dict.fromkeys(responsibility_values), 1)
    ]
    return {
        **role,
        "definition": detail.get("definition") or role["name"],
        "first_seen_at": recruitment_statistics.get("first_observed_at"),
        "last_seen_at": recruitment_statistics.get("last_observed_at"),
        "growth_rate": recruitment_statistics.get("growth_rate"),
        "temporal_source": "governed_recruitment_evidence",
        "temporal_evidence_sufficient": (
            recruitment_statistics.get("growth_rate") is not None
        ),
        "core_skills": [item["name"] for item in skills],
        "core_responsibilities": [item["name"] for item in responsibilities],
        "core_features": skills + responsibilities,
        "evidence_ids": evidence_ids,
        "recruitment_evidence": recruitment_evidence,
        "profile_source": (
            "direct_governed_jd" if direct_postings else "radar_role_record"
        ),
    }


def _feature_map(candidate: dict[str, Any], kind: str) -> dict[str, dict[str, Any]]:
    return {
        normalized_name(item["name"]): item
        for item in candidate.get("core_features", [])
        if item["kind"] == kind
    }


def _deterministic_scores(candidate: dict[str, Any], retrieval: list[dict]) -> list[dict]:
    results: list[dict] = []
    for item in retrieval:
        document = item["document"]
        name_score = similarity(candidate["name"], document.graph.role.name)
        responsibility_score = similarity(
            " ".join(candidate["core_responsibilities"]),
            document.responsibility_text,
        )
        capability_score = similarity(
            " ".join(candidate["core_skills"]),
            document.capability_text,
        )
        results.append(
            {
                "document_id": document.graph.graph_id,
                "name_similarity": round(name_score, 4),
                "responsibility_similarity": round(responsibility_score, 4),
                "capability_similarity": round(capability_score, 4),
                "judgement": "insufficient_evidence",
            }
        )
    return results


def _validate_model_scores(value: Any, allowed_document_ids: set[str]) -> list[dict]:
    if not isinstance(value, dict) or set(value) != {"candidates"}:
        raise ValueError("Spark similarity output fields are invalid")
    candidates = value["candidates"]
    if not isinstance(candidates, list) or len(candidates) != len(allowed_document_ids):
        raise ValueError("Spark must score every RAG candidate exactly once")
    required = {
        "document_id",
        "name_similarity",
        "responsibility_similarity",
        "capability_similarity",
        "judgement",
    }
    validated: list[dict] = []
    seen: set[str] = set()
    for item in candidates:
        if not isinstance(item, dict) or set(item) != required:
            raise ValueError("Spark candidate score fields are invalid")
        document_id = item["document_id"]
        if document_id not in allowed_document_ids or document_id in seen:
            raise ValueError("Spark cites an unknown or duplicate RAG document")
        seen.add(document_id)
        scores: dict[str, float] = {}
        for key in (
            "name_similarity",
            "responsibility_similarity",
            "capability_similarity",
        ):
            score = item[key]
            if isinstance(score, bool) or not isinstance(score, (int, float)):
                raise ValueError(f"Spark score is invalid: {key}")
            score = float(score)
            if not 0 <= score <= 1:
                raise ValueError(f"Spark score is outside [0, 1]: {key}")
            scores[key] = round(score, 4)
        judgement = item["judgement"]
        if judgement not in MODEL_JUDGEMENTS:
            raise ValueError("Spark judgement is invalid")
        validated.append(
            {"document_id": document_id, **scores, "judgement": judgement}
        )
    return validated


def _with_overall(scores: list[dict]) -> list[dict]:
    results: list[dict] = []
    for item in scores:
        overall = (
            0.2 * item["name_similarity"]
            + 0.4 * item["responsibility_similarity"]
            + 0.4 * item["capability_similarity"]
        )
        results.append({**item, "overall_similarity": round(overall, 4)})
    return sorted(results, key=lambda item: item["overall_similarity"], reverse=True)


def _exact_names(values: list[str]) -> set[str]:
    return {normalized_name(value) for value in values if normalized_name(value)}


def _baseline_role(graph: Any) -> dict[str, Any]:
    return {
        "id": graph.role.id,
        "name": graph.role.name,
        "definition": graph.role.definition,
        "graph_id": graph.graph_id,
        "version": graph.version_meta.content_version,
        "status": graph.version_meta.status,
        "evidence_refs": [f"{graph.graph_id}:{item.id}" for item in graph.evidences],
    }


def _dimension_status(score: float, exact: bool) -> str:
    if exact:
        return "same"
    return "similar" if score >= SIMILAR_DIMENSION_SCORE else "different"


def _build_differences(
    candidate: dict[str, Any],
    graph: Any | None,
) -> tuple[dict[str, list[dict]], list[dict]]:
    if graph is None:
        return (
            {
                "added": [
                    {
                        "id": item["id"],
                        "name": item["name"],
                        "evidence_ids": item["evidence_ids"],
                    }
                    for item in _feature_map(candidate, "skill").values()
                ],
                "shared": [],
            },
            [
                {
                    "id": item["id"],
                    "name": item["name"],
                    "change_type": "added",
                    "baseline_name": None,
                    "similarity": 0.0,
                    "evidence_ids": item["evidence_ids"],
                    "baseline_refs": [],
                }
                for item in _feature_map(candidate, "responsibility").values()
            ],
        )

    baseline_skills: dict[str, Any] = {}
    for skill in graph.skills:
        for name in (skill.name, *skill.aliases):
            baseline_skills[normalized_name(name)] = skill
    added_skills: list[dict] = []
    shared_skills: list[dict] = []
    for key, feature in _feature_map(candidate, "skill").items():
        result = {
            "id": feature["id"],
            "name": feature["name"],
            "evidence_ids": feature["evidence_ids"],
        }
        if key in baseline_skills:
            result["baseline_ref"] = (
                f"{graph.graph_id}#skill:{baseline_skills[key].id}"
            )
            shared_skills.append(result)
        else:
            added_skills.append(result)

    responsibility_changes: list[dict] = []
    for feature in _feature_map(candidate, "responsibility").values():
        matches = sorted(
            (
                (similarity(feature["name"], item.name), item)
                for item in graph.responsibilities
            ),
            key=lambda pair: pair[0],
            reverse=True,
        )
        score, matched = matches[0] if matches else (0.0, None)
        change_type = "shared" if score >= 0.92 else "specialized" if score >= 0.18 else "added"
        responsibility_changes.append(
            {
                "id": feature["id"],
                "name": feature["name"],
                "change_type": change_type,
                "baseline_name": matched.name if matched and change_type != "added" else None,
                "similarity": round(score, 4),
                "evidence_ids": feature["evidence_ids"],
                "baseline_refs": (
                    [f"{graph.graph_id}#responsibility:{matched.id}"]
                    if matched and change_type != "added"
                    else []
                ),
            }
        )
    return {"added": added_skills, "shared": shared_skills}, responsibility_changes


def _comparison(
    candidate: dict[str, Any],
    retrieval: list[dict],
    scored_candidates: list[dict],
) -> tuple[dict, list[dict]]:
    by_id = {item["document"].graph.graph_id: item["document"] for item in retrieval}
    selected_score = scored_candidates[0] if scored_candidates else None
    selected_document = (
        by_id[selected_score["document_id"]]
        if selected_score
        and selected_score["overall_similarity"] >= MIN_SIMILAR_ROLE_SCORE
        else None
    )
    graph = selected_document.graph if selected_document else None
    baseline = _baseline_role(graph) if graph else None

    name_exact = bool(graph) and normalized_name(candidate["name"]) == normalized_name(graph.role.name)
    responsibility_exact = bool(graph) and _exact_names(
        candidate["core_responsibilities"]
    ) == _exact_names([item.name for item in graph.responsibilities])
    capability_exact = bool(graph) and _exact_names(candidate["core_skills"]) == _exact_names(
        [item.name for item in graph.skills]
    )
    skills, responsibilities = _build_differences(candidate, graph)
    if graph and selected_score:
        semantic_difference_score = (
            1
            - 0.5 * selected_score["responsibility_similarity"]
            - 0.5 * selected_score["capability_similarity"]
        ) * 100
        skill_difference_ratio = len(skills["added"]) / max(
            1,
            len(skills["added"]) + len(skills["shared"]),
        )
        responsibility_difference_units = sum(
            1
            if item["change_type"] == "added"
            else 0.5
            if item["change_type"] == "specialized"
            else 0
            for item in responsibilities
        )
        responsibility_difference_ratio = responsibility_difference_units / max(
            1,
            len(responsibilities),
        )
        set_difference_score = (
            0.6 * skill_difference_ratio
            + 0.4 * responsibility_difference_ratio
        ) * 100
        capability_difference_score = round(
            max(semantic_difference_score, set_difference_score),
            1,
        )
    else:
        capability_difference_score = 100.0

    if graph is None:
        classification = "no_similar_role"
        is_new_role: bool | None = None
        review_required = True
        decision_tags = ["no_similar_old_role", "human_review"]
        model_judgement = "所有 RAG 候选均低于相似岗位阈值，暂不指定旧岗位基线。"
    elif not name_exact and responsibility_exact and capability_exact:
        classification = "rename_only"
        is_new_role = False
        review_required = False
        decision_tags = ["name_different", "responsibility_same", "capability_same", "not_new_role"]
        model_judgement = "名称不同，但职责和能力完全一致；按规则判定为岗位改名，不是新岗位。"
    elif responsibility_exact != capability_exact:
        classification = "single_dimension_change"
        is_new_role = None
        review_required = True
        decision_tags = [
            "single_dimension_change",
            "responsibility_same" if responsibility_exact else "responsibility_different",
            "capability_same" if capability_exact else "capability_different",
            "human_review",
        ]
        model_judgement = MODEL_JUDGEMENTS[selected_score["judgement"]]
        decision_tags.append(f"model_{selected_score['judgement']}")
    elif (
        selected_score["overall_similarity"] >= 0.82
        and selected_score["responsibility_similarity"] >= 0.78
        and selected_score["capability_similarity"] >= 0.78
        and capability_difference_score < 25
    ):
        classification = "similar_existing_role"
        is_new_role = False
        review_required = True
        decision_tags = ["high_similarity", "likely_existing_role", "human_review"]
        model_judgement = MODEL_JUDGEMENTS[selected_score["judgement"]]
        decision_tags.append(f"model_{selected_score['judgement']}")
    else:
        classification = "substantive_change"
        is_new_role = True
        review_required = True
        decision_tags = ["responsibility_or_capability_change", "new_role_candidate", "human_review"]
        model_judgement = MODEL_JUDGEMENTS[selected_score["judgement"]]
        decision_tags.append(f"model_{selected_score['judgement']}")

    dimensions: list[dict] = []
    if graph and selected_score:
        dimension_inputs = (
            (
                "name",
                "岗位名称",
                selected_score["name_similarity"],
                name_exact,
                [candidate["name"]],
                [graph.role.name],
            ),
            (
                "responsibility",
                "岗位职责",
                selected_score["responsibility_similarity"],
                responsibility_exact,
                candidate["core_responsibilities"],
                [item.name for item in graph.responsibilities],
            ),
            (
                "capability",
                "岗位能力",
                selected_score["capability_similarity"],
                capability_exact,
                candidate["core_skills"],
                [item.name for item in graph.skills],
            ),
        )
        dimensions = [
            {
                "key": key,
                "label": label,
                "similarity": score,
                "exact_match": exact,
                "status": _dimension_status(score, exact),
                "candidate_values": candidate_values,
                "baseline_values": baseline_values,
            }
            for key, label, score, exact, candidate_values, baseline_values in dimension_inputs
        ]

    raw_growth_rate = candidate.get("growth_rate")
    time_new = raw_growth_rate is not None and float(raw_growth_rate) >= 0.2
    verdicts = {
        "rename_only": "仅岗位名称不同，职责与能力完全一致：不是新岗位。",
        "single_dimension_change": "职责与能力只有一个维度发生变化，交由大模型说明差异并进入人工审核。",
        "no_similar_role": "RAG 库中无达到阈值的相似旧岗位，需人工确认是否为真正新岗位或知识库缺口。",
        "similar_existing_role": "与既有岗位高度相似，暂不直接认定为新岗位。",
        "substantive_change": "职责或能力形成实质差异，可作为新岗位候选进入人工审核。",
    }
    comparison = {
        "baseline_role": baseline,
        "candidate_role": {
            "id": candidate["id"],
            "name": candidate["name"],
            "definition": candidate["definition"],
            "profile_source": candidate.get("profile_source"),
            "temporal_source": candidate.get("temporal_source"),
        },
        "similarity_analysis": {
            "method": "iflytek_three_dimension_similarity",
            "overall_formula": "岗位名称 20% + 岗位职责 40% + 岗位能力 40%",
            "minimum_similar_role_score": MIN_SIMILAR_ROLE_SCORE,
            "selected_document_id": graph.graph_id if graph else None,
            "candidates": [
                {
                    **item,
                    "role_name": by_id[item["document_id"]].graph.role.name,
                    "selected": bool(graph and item["document_id"] == graph.graph_id),
                }
                for item in scored_candidates
            ],
            "dimensions": dimensions,
        },
        "classification": {
            "status": classification,
            "is_new_role": is_new_role,
            "review_required": review_required,
            "decision_tags": decision_tags,
            "model_judgement": model_judgement,
            "verdict": verdicts[classification],
        },
        "skills": skills,
        "responsibilities": responsibilities,
        "newness": {
            "capability": {
                "status": "new_combination_detected" if capability_difference_score >= 25 else "insufficient_difference",
                "score": capability_difference_score,
                "basis": "取语义差异分与可复算集合差异分的较高值；集合差异按新增能力 60% + 新增/专业化职责 40%",
            },
            "time": {
                "status": (
                    "insufficient_temporal_evidence"
                    if raw_growth_rate is None
                    else "accelerating"
                    if time_new
                    else "persistent_not_accelerating"
                ),
                "first_seen_at": candidate.get("first_seen_at"),
                "last_seen_at": candidate.get("last_seen_at"),
                "growth_rate": (
                    float(raw_growth_rate) if raw_growth_rate is not None else None
                ),
                "basis": (
                    "治理 JD 最近与前一 180 天窗口均有记录，增长率达到 20% 才认定时间加速"
                    if raw_growth_rate is not None
                    else "前一 180 天窗口没有可比治理 JD，时间新颖性证据不足，不以 0% 代替"
                ),
            },
            "primary_signal": (
                "hybrid" if capability_difference_score >= 25 and time_new
                else "capability" if capability_difference_score >= 25
                else "time" if time_new
                else "title"
            ),
            "verdict": verdicts[classification],
        },
    }

    knowledge_refs = [graph.graph_id] if graph else []
    facts: list[dict] = [
        {
            "id": "fact_similarity_selection",
            "type": "similarity_selection",
            "text": (
                f"最高相似旧岗位为{graph.role.name}，综合相似度为{selected_score['overall_similarity']:.0%}。"
                if graph and selected_score
                else f"最高候选相似度低于{MIN_SIMILAR_ROLE_SCORE:.0%}，未指定相似旧岗位。"
            ),
            "evidence_ids": candidate["evidence_ids"],
            "knowledge_refs": knowledge_refs,
        },
        {
            "id": "fact_classification",
            "type": "new_role_classification",
            "text": verdicts[classification],
            "evidence_ids": candidate["evidence_ids"],
            "knowledge_refs": knowledge_refs,
        },
        {
            "id": "fact_time_growth",
            "type": "temporal_newness",
            "text": (
                f"治理 JD 两个 180 天窗口的增长率为 {float(raw_growth_rate):.0%}。"
                if raw_growth_rate is not None
                else "治理 JD 缺少可比的前一 180 天窗口，无法计算增长率。"
            ),
            "evidence_ids": candidate["evidence_ids"],
            "knowledge_refs": [],
        },
    ]
    for item in skills["added"]:
        facts.append(
            {
                "id": f"fact_added_skill_{item['id']}",
                "type": "added_skill",
                "text": f"相对{graph.role.name if graph else 'RAG 岗位库'}新增能力：{item['name']}",
                "evidence_ids": item["evidence_ids"],
                "knowledge_refs": knowledge_refs,
            }
        )
    for item in responsibilities:
        if item["change_type"] != "shared":
            facts.append(
                {
                    "id": f"fact_{item['change_type']}_responsibility_{item['id']}",
                    "type": f"{item['change_type']}_responsibility",
                    "text": f"职责差异：{item['name']}",
                    "evidence_ids": item["evidence_ids"],
                    "knowledge_refs": item["baseline_refs"] or knowledge_refs,
                }
            )
    return comparison, facts


def _narrative(candidate: dict[str, Any], comparison: dict, facts: list[dict]) -> dict:
    classification = comparison["classification"]
    baseline = comparison["baseline_role"]
    baseline_name = baseline["name"] if baseline else "RAG 岗位库"
    return {
        "headline": f"{candidate['name']}：{classification['verdict']}",
        "summary": (
            f"大模型按岗位名称、岗位职责、岗位能力三个维度计算候选相似度，"
            f"并选择{baseline_name}作为对比结果。"
            if baseline
            else "大模型按名称、职责、能力完成候选打分，但没有旧岗位达到相似阈值。"
        ),
        "difference_summary": classification["model_judgement"],
        "caveat": "模型相似度只辅助召回与解释；所有候选结论均保留证据引用，需按审核标签处理。",
        "fact_ids": [item["id"] for item in facts],
    }


class EmergingRoleRadarAgent:
    def __init__(self, settings: Settings, knowledge_base: RoleKnowledgeBase) -> None:
        self._settings = settings
        self._knowledge_base = knowledge_base

    async def analyze(
        self,
        candidate: dict[str, Any],
        *,
        client: JsonGeneratingClient | None = None,
    ) -> dict[str, Any]:
        retrieval = self._knowledge_base.retrieve(
            role_name=candidate["name"],
            skills=candidate["core_skills"],
            responsibilities=candidate["core_responsibilities"],
            top_k=6,
        )
        if not retrieval:
            raise ValueError("RAG 岗位基线为空")
        rag_candidates = [item["document"].profile() for item in retrieval]
        prompt_payload = {
            "instruction": (
                "分别判断岗位名称、岗位职责、岗位能力的语义相似度，分数范围0到1。"
                "不得引用输入外的岗位，不得因为名称相似而忽略职责和能力。"
            ),
            "candidate": {
                "role_name": candidate["name"],
                "responsibilities": candidate["core_responsibilities"],
                "capabilities": candidate["core_skills"],
            },
            "rag_candidates": [
                {
                    "document_id": item["document_id"],
                    "role_name": item["role_name"],
                    "responsibilities": item["responsibilities"],
                    "capabilities": item["capabilities"],
                }
                for item in rag_candidates
            ],
            "output": {
                "candidates": [
                    {
                        "document_id": "必须来自rag_candidates",
                        "name_similarity": "0..1",
                        "responsibility_similarity": "0..1",
                        "capability_similarity": "0..1",
                        "judgement": (
                            "只允许 same_role / candidate_specialization / "
                            "candidate_new_combination / different_role / "
                            "insufficient_evidence"
                        ),
                    }
                ]
            },
        }
        prompt = json.dumps(prompt_payload, ensure_ascii=False, separators=(",", ":"))
        prompt_hash = hashlib.sha256(prompt.encode("utf-8")).hexdigest()
        scores = _deterministic_scores(candidate, retrieval)
        mode = "deterministic_fallback"
        guard: dict[str, Any] = {"passed": True, "rejected_reason": None}
        generator = client or build_spark_client(self._settings)
        if generator is not None:
            try:
                generated = await generator.generate_json(
                    system_prompt=(
                        "你是岗位语义相似度评估器。只输出JSON。对每个RAG候选分别比较"
                        "岗位名称、职责、能力；不得补充候选外事实。judgement只能从用户"
                        "给出的五个枚举值中选择。"
                    ),
                    user_prompt=prompt,
                    response_schema=None,
                )
                scores = _validate_model_scores(
                    generated,
                    {item["document_id"] for item in rag_candidates},
                )
                mode = "spark_similarity"
            except Exception as error:
                guard = {"passed": False, "rejected_reason": str(error)[:220]}
        scored_candidates = _with_overall(scores)
        comparison, facts = _comparison(candidate, retrieval, scored_candidates)

        return {
            "schema_version": "emerging-role-agent.v3",
            "analysis_id": f"role_agent_{hashlib.sha256((candidate['id'] + prompt_hash).encode()).hexdigest()[:16]}",
            "candidate_id": candidate["id"],
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "agent": {
                "name": "emerging-role-radar-agent",
                "provider": "deepseek" if self._settings.llm_provider == "deepseek" else "iflytek_spark",
                "model": self._settings.generation_model,
                "mode": mode,
                "prompt_sha256": prompt_hash,
                "retrieval": {
                    "method": "name-responsibility-capability-shortlist",
                    "namespace": "role-kg-v2-name-responsibility-capability",
                    "top_k": len(retrieval),
                    "documents": [
                        {
                            **item["document"].profile(),
                            "candidate_generation_score": item["score"],
                            "candidate_generation_dimensions": {
                                "name": item["name_score"],
                                "responsibility": item["responsibility_score"],
                                "capability": item["capability_score"],
                            },
                        }
                        for item in retrieval
                    ],
                },
                "hallucination_guard": {
                    **guard,
                    "policy": (
                        "模型只能给已召回 document_id 打分；未知、重复、缺失文档或越界分数"
                        "会触发三维规则兜底。"
                    ),
                },
            },
            "comparison": comparison,
            "facts": facts,
            "narrative": _narrative(candidate, comparison, facts),
        }


def build_agent(settings: Settings) -> EmergingRoleRadarAgent:
    catalog = EmergingRoleCandidateCatalog.from_path(
        settings.governed_jds_path,
        cutoff=date.fromisoformat(settings.emerging_role_cutoff_date),
    )
    # The comparison corpus contains only roles observed on/before the cutoff,
    # plus explicitly curated seed documents.  Loading every generated graph
    # would let a candidate retrieve its own graph and falsely classify itself
    # as an existing role.
    historical_graphs = RoleKnowledgeBase.from_catalog_roles(
        catalog.historical_roles
    )
    curated_rag = RoleKnowledgeBase.from_paths(settings.emerging_role_rag_path)
    return EmergingRoleRadarAgent(
        settings,
        RoleKnowledgeBase.merge(historical_graphs, curated_rag),
    )


def report_path(settings: Settings, role_id: str) -> Path:
    safe_role_id = re.sub(r"[^a-zA-Z0-9_-]", "_", role_id)
    return settings.emerging_role_agent_output_dir / f"{safe_role_id}.json"


def read_report(settings: Settings, role_id: str) -> dict[str, Any] | None:
    path = report_path(settings, role_id)
    if not path.is_file():
        return None
    value = json.loads(path.read_text(encoding="utf-8"))
    return (
        value
        if isinstance(value, dict)
        and value.get("candidate_id") == role_id
        and value.get("schema_version") == "emerging-role-agent.v3"
        else None
    )


def write_report(settings: Settings, role_id: str, report: dict[str, Any]) -> None:
    path = report_path(settings, role_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    import os
    import tempfile
    temporary: str | None = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, prefix=".report-", suffix=".tmp", delete=False) as stream:
            temporary = stream.name
            stream.write(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
        os.replace(temporary, path)
    finally:
        if temporary and os.path.exists(temporary):
            os.unlink(temporary)


__all__ = ["EmergingRoleRadarAgent", "build_agent", "prepare_candidate", "read_report", "write_report"]
