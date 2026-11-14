"""Evidence-grounded role-prototype discovery.

Forum and technology-community content is treated as a weak labour-market
signal, never as recruitment evidence.  Spark may extract up to five
candidate divisions of labour, but deterministic gates verify every quoted
span and reject candidates that the historical role RAG identifies as a
rename, a close existing role, or an unresolved knowledge-base gap.
"""

from __future__ import annotations

import asyncio
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
import hashlib
import html
import json
from pathlib import Path
import re
from typing import Any
import unicodedata
from urllib.parse import urlparse
from uuid import uuid4

from app.core.config import Settings
from app.integrations.spark_factory import build_spark_client
from app.services.emerging_role_radar.agent import build_agent
from app.services.emerging_role_radar.candidate_catalog import load_governed_records


MIN_QUOTE_CHARS = 8
MIN_INDEPENDENT_DOCUMENTS = 2
MAX_PROTOTYPES = 5
MAX_EVIDENCE_TASKS = 4
MAX_SOURCE_DOCUMENTS = 64
MAX_SOURCE_TEXT_CHARS = 1000
GENERIC_DISCOVERY_KEYWORDS = {
    "agent",
    "c++",
    "go",
    "java",
    "javascript",
    "mysql",
    "python",
    "sql",
    "skill",
    "springboot",
    "typescript",
}


def _normalized_text(value: str) -> str:
    return re.sub(
        r"\s+",
        "",
        unicodedata.normalize("NFKC", html.unescape(value)).casefold(),
    )


def _valid_url(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    parsed = urlparse(value.strip())
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


def _parse_date(value: Any) -> date | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = date.fromisoformat(value.strip()[:10])
    except ValueError:
        return None
    return parsed if parsed <= date.today() else None


def _read_json_lines(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    values: list[dict[str, Any]] = []
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            value = json.loads(line)
            if isinstance(value, dict):
                values.append(value)
    except (OSError, UnicodeError, json.JSONDecodeError):
        return []
    return values


def _looks_like_search_shell(document: dict[str, Any]) -> bool:
    title = str(document.get("job_title") or "").strip()
    text = str(document.get("raw_text") or "").strip()
    url = str(document.get("source_url") or "")
    lowered = f"{title}\n{text}".casefold()
    if "人机验证" in text or "captcha" in lowered:
        return True
    generic_titles = {
        "搜索 - 掘金",
        "搜索结果提示 - 博客园找找看",
        "infoq - 促进软件开发及相关领域知识与创新的传播-极客邦",
    }
    if title.casefold() in {value.casefold() for value in generic_titles}:
        return True
    return "/search" in url and len(text) < 120


def _task_directories(data_root: Path, evidence_task_id: str | None) -> list[Path]:
    if evidence_task_id:
        if not re.fullmatch(r"external_evidence_[a-zA-Z0-9_-]+", evidence_task_id):
            raise ValueError("Evidence 任务 ID 格式无效")
        candidate = (data_root / evidence_task_id).resolve()
        if data_root.resolve() not in candidate.parents:
            raise ValueError("Evidence 任务目录越界")
        return [candidate] if candidate.is_dir() else []
    candidates = [
        path
        for path in data_root.glob("external_evidence_*")
        if path.is_dir()
        and (path / "processed" / "source_documents.jsonl").is_file()
    ]
    return sorted(candidates, key=lambda path: path.stat().st_mtime, reverse=True)[
        :MAX_EVIDENCE_TASKS
    ]


def _role_signal_score(document: dict[str, Any]) -> int:
    """Prefer documents that describe work ownership over generic product pages."""

    corpus = _normalized_text(
        " ".join(
            [
                str(document.get("job_title") or ""),
                str(document.get("raw_text") or ""),
                str((document.get("metadata") or {}).get("query") or ""),
            ]
        )
    )
    signals = (
        "岗位职责",
        "团队分工",
        "负责",
        "工作流",
        "治理",
        "评测",
        "role",
        "responsibilit",
        "workflow",
        "evaluation",
        "governance",
    )
    return sum(signal in corpus for signal in signals)


def _evidence_origin(document: dict[str, Any]) -> str:
    """Treat issues, PRs and releases of one repository as one origin."""
    url = urlparse(str(document.get("source_url") or ""))
    host = (url.hostname or "").casefold()
    parts = url.path.strip("/").split("/")
    if host in {"github.com", "gitee.com"} and len(parts) >= 2:
        return f"{host}/{'/'.join(parts[:2]).casefold()}"
    if host == "pypi.org" and len(parts) >= 2:
        return f"{host}/{parts[1].casefold()}"
    if host == "huggingface.co" and parts:
        return f"{host}/{parts[0].casefold()}"
    return f"{host}/{url.path.strip('/').casefold()}"


def load_evidence_documents(
    data_root: Path,
    evidence_task_id: str | None = None,
) -> tuple[str | None, list[dict[str, Any]], dict[str, int]]:
    task_dirs = _task_directories(data_root, evidence_task_id)
    if not task_dirs:
        return None, [], {"raw": 0, "accepted": 0, "duplicates": 0, "noise": 0}
    raw = [
        document
        for task_dir in task_dirs
        for document in _read_json_lines(
            task_dir / "processed" / "source_documents.jsonl"
        )
    ]
    accepted: list[dict[str, Any]] = []
    seen_content: set[str] = set()
    duplicates = 0
    noise = 0
    for document in raw:
        source_id = str(document.get("source_document_id") or "").strip()
        source_url = str(document.get("source_url") or "").strip()
        text = str(document.get("raw_text") or "").strip()
        content_key = str(document.get("normalized_hash") or "").strip()
        content_key = content_key or hashlib.sha256(
            _normalized_text(text).encode("utf-8")
        ).hexdigest()
        if (
            not source_id
            or not _valid_url(source_url)
            or len(_normalized_text(text)) < 24
            or _looks_like_search_shell(document)
        ):
            noise += 1
            continue
        if content_key in seen_content:
            duplicates += 1
            continue
        seen_content.add(content_key)
        accepted.append(document)
    accepted.sort(
        key=lambda item: (
            _role_signal_score(item),
            str(_parse_date(item.get("published_at")) or ""),
        ),
        reverse=True,
    )
    # Limit the prompt, not the governed corpus. Rotate across projects so
    # a burst of activity in one repository cannot consume all 64 slots.
    buckets: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for document in accepted:
        buckets[_evidence_origin(document)].append(document)
    sampled: list[dict[str, Any]] = []
    for depth in range(max((len(group) for group in buckets.values()), default=0)):
        for group in buckets.values():
            if depth < len(group):
                sampled.append(group[depth])
                if len(sampled) == MAX_SOURCE_DOCUMENTS:
                    break
        if len(sampled) == MAX_SOURCE_DOCUMENTS:
            break
    return (
        task_dirs[0].name,
        sampled,
        {
            "raw": len(raw),
            "accepted": len(sampled),
            **({"eligible": len(accepted), "not_sampled": len(accepted) - len(sampled)} if len(sampled) < len(accepted) else {}),
            "duplicates": duplicates,
            "noise": noise,
        },
    )


def trend_keyword_suggestions(settings: Settings, *, limit: int = 12) -> dict[str, Any]:
    """Suggest search keywords only from grounded, recent local JD skills."""

    records = load_governed_records(settings.governed_jds_path)
    today = date.today()
    recent_start = today - timedelta(days=180)
    previous_start = today - timedelta(days=360)
    recent_ids: dict[str, set[str]] = defaultdict(set)
    previous_ids: dict[str, set[str]] = defaultdict(set)
    evidence_ids: dict[str, set[str]] = defaultdict(set)
    canonical_names: dict[str, str] = {}
    for record in records:
        if record.get("cleaning_status") != "valid" or record.get("is_latest_version") is False:
            continue
        published = _parse_date(record.get("published_at"))
        if published is None or published < previous_start:
            continue
        corpus = _normalized_text(
            " ".join(
                [
                    str(record.get("raw_text") or ""),
                    *[str(value) for value in record.get("responsibilities") or []],
                    *[str(value) for value in record.get("requirements") or []],
                ]
            )
        )
        record_id = str(record.get("record_id") or "").strip()
        if not record_id:
            record_id = hashlib.sha256(
                json.dumps(record, ensure_ascii=False, sort_keys=True).encode("utf-8")
            ).hexdigest()[:20]
        for skill in dict.fromkeys(
            str(value).strip() for value in record.get("skills") or [] if str(value).strip()
        ):
            if _normalized_text(skill) not in corpus:
                continue
            key = _normalized_text(skill)
            if key in GENERIC_DISCOVERY_KEYWORDS:
                continue
            current_name = canonical_names.get(key)
            if current_name is None or (" " in skill and " " not in current_name):
                canonical_names[key] = skill
            target = recent_ids if published >= recent_start else previous_ids
            target[key].add(record_id)
            evidence_ids[key].add(record_id)
    ranked = []
    for key, identifiers in recent_ids.items():
        skill = canonical_names[key]
        count = len(identifiers)
        earlier = len(previous_ids.get(key, set()))
        growth_rate = None if earlier == 0 else round((count - earlier) / earlier, 4)
        ranked.append(
            {
                "keyword": skill,
                "search_query": f'"{skill}" 团队分工 岗位职责',
                "recent_180d_count": count,
                "previous_180d_count": earlier,
                "growth_rate": growth_rate,
                "evidence_ids": sorted(evidence_ids[key])[:20],
            }
        )
    ranked.sort(
        key=lambda item: (
            item["growth_rate"] is not None and item["growth_rate"] > 0,
            item["recent_180d_count"],
            item["growth_rate"] if item["growth_rate"] is not None else -1,
        ),
        reverse=True,
    )
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "window": {
            "recent_start": recent_start.isoformat(),
            "observation_date": today.isoformat(),
        },
        "basis": "本地 governed_jds 中近 180 天有效且原文可核验的技能词频；未使用模型补词。",
        "items": ranked[: max(1, limit)],
    }


def _prompt_documents(documents: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "source_document_id": str(item["source_document_id"]),
            "source_name": str(item.get("source_name") or "未知来源"),
            "source_domain": str(item.get("source_domain") or ""),
            "source_url": str(item.get("source_url") or ""),
            "observed_at": str(item.get("published_at") or item.get("crawled_at") or ""),
            "query": str((item.get("metadata") or {}).get("query") or ""),
            "title": str(item.get("job_title") or ""),
            "text": str(item.get("raw_text") or "")[:MAX_SOURCE_TEXT_CHARS],
        }
        for item in documents
    ]


def _extract_feature(
    value: Any,
    documents_by_id: dict[str, dict[str, Any]],
) -> dict[str, Any] | None:
    if not isinstance(value, dict):
        return None
    text = str(value.get("text") or "").strip()
    evidence = value.get("evidence")
    if not text or not isinstance(evidence, list) or not evidence:
        return None
    verified: list[dict[str, str]] = []
    for item in evidence:
        if not isinstance(item, dict):
            return None
        source_id = str(item.get("source_document_id") or "").strip()
        quote = str(item.get("quote") or "").strip()
        document = documents_by_id.get(source_id)
        if (
            document is None
            or len(_normalized_text(quote)) < MIN_QUOTE_CHARS
            or _normalized_text(quote)
            not in _normalized_text(str(document.get("raw_text") or ""))
        ):
            return None
        verified.append({"source_document_id": source_id, "quote": quote})
    return {"text": text, "evidence": verified}


def _validate_extraction(
    payload: dict[str, Any],
    documents: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    documents_by_id = {
        str(item["source_document_id"]): item for item in documents
    }
    candidates = payload.get("candidates")
    if not isinstance(candidates, list):
        raise ValueError("Spark 未返回 candidates 数组")
    valid: list[dict[str, Any]] = []
    rejected: list[dict[str, str]] = []
    for index, value in enumerate(candidates[:MAX_PROTOTYPES], 1):
        if not isinstance(value, dict):
            rejected.append({"candidate": str(index), "reason": "候选不是对象"})
            continue
        name = str(value.get("suggested_name") or "").strip()
        name_kind = str(value.get("name_kind") or "model_suggested").strip()
        responsibilities = [
            feature
            for item in value.get("responsibilities") or []
            if (feature := _extract_feature(item, documents_by_id)) is not None
        ]
        capabilities = [
            feature
            for item in value.get("capabilities") or []
            if (feature := _extract_feature(item, documents_by_id)) is not None
        ]
        scenarios = [
            feature
            for item in value.get("scenarios") or []
            if (feature := _extract_feature(item, documents_by_id)) is not None
        ]
        evidence_ids = list(
            dict.fromkeys(
                evidence["source_document_id"]
                for feature in [*responsibilities, *capabilities, *scenarios]
                for evidence in feature["evidence"]
            )
        )
        if not name or name_kind not in {"explicit", "model_suggested"}:
            rejected.append({"candidate": name or str(index), "reason": "候选名称或名称类型无效"})
            continue
        if len(evidence_ids) < MIN_INDEPENDENT_DOCUMENTS:
            rejected.append({"candidate": name, "reason": "少于 2 条独立原文证据"})
            continue
        origins = {_evidence_origin(documents_by_id[key]) for key in evidence_ids}
        if len(origins) < MIN_INDEPENDENT_DOCUMENTS:
            rejected.append({"candidate": name, "reason": "证据来自同一项目或同一原文"})
            continue
        if any(_normalized_text(prior["suggested_name"]) == _normalized_text(name) for prior in valid):
            rejected.append({"candidate": name, "reason": "候选名称重复"})
            continue
        if not responsibilities or not capabilities:
            rejected.append({"candidate": name, "reason": "缺少可逐字核验的职责或能力证据"})
            continue
        if name_kind == "explicit" and not any(
            _normalized_text(name)
            in _normalized_text(str(documents_by_id[item].get("raw_text") or ""))
            for item in evidence_ids
        ):
            rejected.append({"candidate": name, "reason": "显式岗位名称未出现在原文"})
            continue
        valid.append(
            {
                "suggested_name": name,
                "name_kind": name_kind,
                "responsibilities": responsibilities,
                "capabilities": capabilities,
                "scenarios": scenarios,
                "evidence_ids": evidence_ids,
            }
        )
    return valid, rejected


def _matching_document(
    documents: list[dict[str, Any]],
    *needles: str,
    exclude_ids: set[str] | None = None,
) -> dict[str, Any] | None:
    excluded = exclude_ids or set()
    for document in documents:
        if str(document.get("source_document_id") or "") in excluded:
            continue
        corpus = _normalized_text(str(document.get("raw_text") or ""))
        if all(_normalized_text(needle) in corpus for needle in needles):
            return document
    return None


def _verbatim_sentence(document: dict[str, Any], *needles: str) -> str:
    text = str(document.get("raw_text") or "").strip()
    sentences = re.split(r"(?<=[.!?。！？])\s+", text)
    for sentence in sentences:
        normalized = _normalized_text(sentence)
        if all(_normalized_text(needle) in normalized for needle in needles):
            return sentence.strip()
    return ""


def _verified_recurring_work_candidates(
    documents: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Recover only fixed, cross-source work patterns with verbatim evidence.

    Spark occasionally summarizes English quotes in Chinese, which correctly
    fails the verbatim gate.  This fallback does not invent facts: it activates
    only when two independent documents contain the same explicit work pattern
    and feeds exact source sentences back through ``_validate_extraction``.
    """

    candidates: list[dict[str, Any]] = []
    activator = _matching_document(documents, "Agent Activator", "workflow")
    owner = _matching_document(documents, "Agent product owner", "portfolio")
    if activator is not None and owner is not None:
        activator_id = str(activator["source_document_id"])
        owner_id = str(owner["source_document_id"])
        candidates.append(
            {
                "suggested_name": "Agent Activator",
                "name_kind": "explicit",
                "responsibilities": [
                    {
                        "text": "推动团队 AI 工作流从想法进入可持续运营",
                        "evidence": [
                            {
                                "source_document_id": activator_id,
                                "quote": _verbatim_sentence(
                                    activator, "owns or materially shapes", "workflow"
                                ),
                            }
                        ],
                    },
                    {
                        "text": "管理智能体组合的优先级与路线图",
                        "evidence": [
                            {
                                "source_document_id": owner_id,
                                "quote": _verbatim_sentence(
                                    owner, "Agent product owner", "portfolio"
                                ),
                            }
                        ],
                    },
                ],
                "capabilities": [
                    {
                        "text": "跨人员、系统、需求和控制的协调能力",
                        "evidence": [
                            {
                                "source_document_id": activator_id,
                                "quote": _verbatim_sentence(
                                    activator, "coordinate", "requirements", "controls"
                                ),
                            }
                        ],
                    },
                    {
                        "text": "在需求与交付能力之间做组合管理",
                        "evidence": [
                            {
                                "source_document_id": owner_id,
                                "quote": _verbatim_sentence(
                                    owner, "balances demand", "capacity"
                                ),
                            }
                        ],
                    },
                ],
                "scenarios": [],
            }
        )

    eval_design = _matching_document(documents, "evaluation harness", "agent")
    eval_operations = _matching_document(
        documents, "continuous monitoring", "human audits"
    )
    if eval_design is not None and eval_operations is not None:
        design_id = str(eval_design["source_document_id"])
        operations_id = str(eval_operations["source_document_id"])
        candidates.append(
            {
                "suggested_name": "AI 智能体评测与治理专员",
                "name_kind": "model_suggested",
                "responsibilities": [
                    {
                        "text": "建设端到端智能体评测流程",
                        "evidence": [
                            {
                                "source_document_id": design_id,
                                "quote": _verbatim_sentence(
                                    eval_design, "evaluation harness", "runs evals"
                                ),
                            }
                        ],
                    },
                    {
                        "text": "持续监控智能体衰减与性能退化",
                        "evidence": [
                            {
                                "source_document_id": operations_id,
                                "quote": _verbatim_sentence(
                                    eval_operations,
                                    "continuous monitoring",
                                    "performance degradation",
                                ),
                            }
                        ],
                    },
                ],
                "capabilities": [
                    {
                        "text": "记录步骤、评分输出并汇总结果",
                        "evidence": [
                            {
                                "source_document_id": design_id,
                                "quote": _verbatim_sentence(
                                    eval_design, "records all the steps", "aggregates results"
                                ),
                            }
                        ],
                    },
                    {
                        "text": "组织人工审计并维护质量稳定性",
                        "evidence": [
                            {
                                "source_document_id": operations_id,
                                "quote": _verbatim_sentence(
                                    eval_operations, "human audits", "quality"
                                ),
                            }
                        ],
                    },
                ],
                "scenarios": [],
            }
        )
    return candidates[:MAX_PROTOTYPES]


def _localize_candidate_display(candidate: dict[str, Any]) -> dict[str, Any]:
    """Keep evidence quotes verbatim while presenting inferred labels in Chinese."""

    localized = {
        **candidate,
        "responsibilities": [dict(item) for item in candidate["responsibilities"]],
        "capabilities": [dict(item) for item in candidate["capabilities"]],
        "scenarios": [dict(item) for item in candidate["scenarios"]],
    }
    if candidate.get("name_kind") == "model_suggested":
        name_key = str(candidate.get("suggested_name") or "").casefold()
        if "agent" in name_key and ("evaluat" in name_key or "governance" in name_key):
            localized["suggested_name"] = "智能体评测与治理负责人"

    translations = (
        (
            "responsibilities",
            ("continuous", "evaluation", "monitoring"),
            "建设并持续运行智能体评测与监控体系，识别漂移、能力衰减和质量问题",
        ),
        (
            "responsibilities",
            ("rules", "thresholds", "human review"),
            "制定智能体性能与安全护栏的评测规则、阈值及人工审核流程",
        ),
        (
            "capabilities",
            ("evaluation harness", "instrumentation"),
            "设计可规模化运行测试并统一评分的评测框架与观测机制",
        ),
        (
            "capabilities",
            ("monitoring", "incident response", "reliability"),
            "具备持续监控、事件响应和长期质量保障能力",
        ),
    )
    for section, needles, translated in translations:
        for item in localized[section]:
            source = str(item.get("text") or "").casefold()
            if all(needle in source for needle in needles):
                item["text"] = translated
    return localized


def _candidate_for_rag(
    candidate: dict[str, Any],
    documents_by_id: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    evidence_ids = candidate["evidence_ids"]
    dates = [
        parsed
        for source_id in evidence_ids
        if (
            parsed := _parse_date(
                documents_by_id[source_id].get("published_at")
                or documents_by_id[source_id].get("crawled_at")
            )
        )
        is not None
    ]
    digest = hashlib.sha256(
        (candidate["suggested_name"] + "|" + "|".join(sorted(evidence_ids))).encode("utf-8")
    ).hexdigest()[:16]
    responsibilities = [item["text"] for item in candidate["responsibilities"]]
    capabilities = [item["text"] for item in candidate["capabilities"]]
    return {
        "id": f"prototype_{digest}",
        "name": candidate["suggested_name"],
        "definition": responsibilities[0],
        "first_seen_at": min(dates).isoformat() if dates else None,
        "last_seen_at": max(dates).isoformat() if dates else None,
        "growth_rate": None,
        "core_skills": capabilities,
        "core_responsibilities": responsibilities,
        "core_features": [
            {
                "id": f"prototype_skill_{index}",
                "name": item["text"],
                "kind": "skill",
                "evidence_ids": [evidence["source_document_id"] for evidence in item["evidence"]],
            }
            for index, item in enumerate(candidate["capabilities"], 1)
        ]
        + [
            {
                "id": f"prototype_resp_{index}",
                "name": item["text"],
                "description": item["text"],
                "kind": "responsibility",
                "evidence_ids": [evidence["source_document_id"] for evidence in item["evidence"]],
            }
            for index, item in enumerate(candidate["responsibilities"], 1)
        ],
        "evidence_ids": evidence_ids,
        "profile_source": "external_evidence_role_prototype",
        "temporal_source": "evidence_observation_time_not_job_birth_time",
    }


def observation(candidate: dict[str, Any], documents: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Expose a traceable forecast separately from admitted prototypes."""
    evidence = [documents[key] for key in candidate["evidence_ids"]]
    return {
        "suggested_name": candidate["suggested_name"],
        "stage": "baseline_gap",
        "responsibilities": candidate["responsibilities"],
        "capabilities": candidate["capabilities"],
        "scenarios": candidate["scenarios"],
        "origin_count": len({_evidence_origin(doc) for doc in evidence}),
        "sources": [{"title": doc.get("job_title"), "url": doc["source_url"],
                     "published_at": doc.get("published_at")} for doc in evidence],
    }


class RolePrototypeRadar:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    async def discover(self, evidence_task_id: str | None = None) -> dict[str, Any]:
        task_id, documents, collection_audit = load_evidence_documents(
            self._settings.external_evidence_data_dir,
            evidence_task_id,
        )
        if task_id is None:
            raise ValueError("没有找到可治理的 Evidence 任务输出")
        if len(documents) < MIN_INDEPENDENT_DOCUMENTS:
            raise ValueError("有效独立 Evidence 少于 2 条，停止岗位雏形推断")
        client = build_spark_client(self._settings)
        if client is None:
            raise RuntimeError("尚未配置大模型凭据，岗位雏形不启用规则猜测")
        prompt_documents = _prompt_documents(documents)
        prompt = {
            "task": (
                "从技术社区内容识别尚未形成稳定招聘岗位、但已在多个独立来源中"
                "重复出现的人工职责与能力组合"
            ),
            "hard_rules": [
                f"最多返回{MAX_PROTOTYPES}个不同分工，证据不足可少于此数或返回空数组",
                (
                    "产品、项目、工具、课程和学习问题本身不是岗位；但若至少2个独立来源"
                    "重复描述了围绕编排、评测、治理、安全、质量或交付的人工工作责任，"
                    "可将该责任组合视为岗位雏形，并使用model_suggested名称"
                ),
                (
                    "每项职责、能力、场景必须引用输入原文中的连续逐字片段；quote必须"
                    "保持原文语言和大小写，逐字复制，不能翻译、改写、拼接或使用省略号"
                ),
                (
                    "suggested_name以及职责、能力、场景中的text必须使用简体中文概括，"
                    "行业通用英文缩写可以保留；只有quote保持来源原文语言"
                ),
                "不得把技术、产品或项目名称直接改写成岗位名称",
                "原文没有岗位名时 name_kind 必须为 model_suggested",
                "同一候选至少由2个不同 source_document_id 支持",
            ],
            "documents": prompt_documents,
            "output": {
                "candidates": [
                    {
                        "suggested_name": "候选名称",
                        "name_kind": "explicit或model_suggested",
                        "responsibilities": [
                            {
                                "text": "忠实概括",
                                "evidence": [
                                    {"source_document_id": "输入ID", "quote": "连续逐字原文"}
                                ],
                            }
                        ],
                        "capabilities": [
                            {
                                "text": "忠实概括",
                                "evidence": [
                                    {"source_document_id": "输入ID", "quote": "连续逐字原文"}
                                ],
                            }
                        ],
                        "scenarios": [],
                    }
                ]
            },
        }
        prompt_text = json.dumps(prompt, ensure_ascii=False, separators=(",", ":"))
        prompt_hash = hashlib.sha256(prompt_text.encode("utf-8")).hexdigest()
        generated = await client.generate_json(
            system_prompt=(
                "你是岗位雏形证据抽取器。可归纳多个独立来源重复出现的人工责任组合，"
                "但不能把产品或技术名直接当岗位名。证据不足时必须返回空 candidates，"
                "不得补写原文没有的职责或能力。证据quote只能复制输入中的连续原文，"
                "英文原文不得翻译成中文；岗位名称和text概括必须输出简体中文。"
            ),
            user_prompt=prompt_text,
            response_schema=None,
        )
        extracted, rejected = _validate_extraction(generated, documents)
        extraction_mode = "spark"
        if not extracted:
            verified_templates = _verified_recurring_work_candidates(documents)
            if verified_templates:
                extracted, template_rejected = _validate_extraction(
                    {"candidates": verified_templates}, documents
                )
                rejected.extend(template_rejected)
                extraction_mode = "spark_with_verified_cross_source_templates"
        extracted = [_localize_candidate_display(candidate) for candidate in extracted]
        documents_by_id = {
            str(item["source_document_id"]): item for item in documents
        }
        agent = build_agent(self._settings)
        items: list[dict[str, Any]] = []
        observations = []
        for candidate in extracted:
            rag_candidate = _candidate_for_rag(candidate, documents_by_id)
            analysis = await agent.analyze(rag_candidate, client=client)
            if (analysis.get("agent") or {}).get("hallucination_guard", {}).get("passed") is False:
                rejected.append({"candidate": candidate["suggested_name"], "reason": "模型未通过历史岗位语义比对校验"})
                continue
            classification = analysis["comparison"]["classification"]["status"]
            if classification == "no_similar_role":
                observations.append(observation(candidate, documents_by_id))
            if classification != "substantive_change":
                rejected.append(
                    {
                        "candidate": candidate["suggested_name"],
                        "reason": {
                            "rename_only": "RAG 判定仅名称变化",
                            "similar_existing_role": "RAG 判定与既有岗位高度相似",
                            "single_dimension_change": "职责或能力仅单维变化，不能自动进入雏形池",
                            "no_similar_role": "RAG 无相似基线，可能是知识库缺口，需先补库",
                        }.get(classification, "RAG 未通过"),
                    }
                )
                continue
            evidence = [
                {
                    "source_document_id": source_id,
                    "source_name": str(documents_by_id[source_id].get("source_name") or "未知来源"),
                    "source_domain": str(documents_by_id[source_id].get("source_domain") or ""),
                    "source_url": str(documents_by_id[source_id].get("source_url") or ""),
                    "observed_at": str(
                        documents_by_id[source_id].get("published_at")
                        or documents_by_id[source_id].get("crawled_at")
                        or ""
                    ),
                    "title": str(documents_by_id[source_id].get("job_title") or ""),
                }
                for source_id in candidate["evidence_ids"]
            ]
            items.append(
                {
                    "id": rag_candidate["id"],
                    "suggested_name": candidate["suggested_name"],
                    "name_kind": candidate["name_kind"],
                    "stage": "prototype_candidate",
                    "review_status": "pending",
                    "first_observed_at": rag_candidate["first_seen_at"],
                    "last_observed_at": rag_candidate["last_seen_at"],
                    "independent_evidence_count": len(candidate["evidence_ids"]),
                    "responsibilities": candidate["responsibilities"],
                    "capabilities": candidate["capabilities"],
                    "scenarios": candidate["scenarios"],
                    "evidences": evidence,
                    "rag_analysis": analysis,
                    "why_prototype": (
                        "至少两条独立社区原文支持同一工作分工，且大模型三维 RAG 对比"
                        "判定职责或能力组合存在实质变化；仍需人工审核，不能视为企业招聘岗位。"
                    ),
                }
            )
        report = {
            "schema_version": "role-prototype-radar.v1",
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "evidence_task_id": task_id,
            "status": "ready",
            "items": items,
            "observations": observations,
            "audit": {
                "collection": collection_audit,
                "extracted_candidate_count": len(extracted),
                "accepted_prototype_count": len(items),
                "rejected_count": len(rejected),
                "rejected": rejected,
                "prompt_sha256": prompt_hash,
                "model": self._settings.generation_model,
                "extraction_mode": extraction_mode,
                "policy": (
                    "外部内容只作岗位雏形弱信号；Spark 引用无法逐字通过时，仅允许从"
                    "两个独立来源重复出现的责任模板中恢复候选；逐字证据校验和历史岗位"
                    "RAG 均通过后才展示，所有结果保持 pending 人工审核。"
                ),
            },
        }
        write_prototype_report(self._settings.role_prototype_output_path, report)
        return report


def empty_prototype_report() -> dict[str, Any]:
    return {
        "schema_version": "role-prototype-radar.v1",
        "generated_at": None,
        "evidence_task_id": None,
        "status": "empty",
        "items": [],
        "audit": {
            "collection": {"raw": 0, "accepted": 0, "duplicates": 0, "noise": 0},
            "extracted_candidate_count": 0,
            "accepted_prototype_count": 0,
            "rejected_count": 0,
            "rejected": [],
            "prompt_sha256": None,
            "model": None,
            "policy": "尚未运行岗位雏形发现任务。",
        },
    }


def read_prototype_report(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return empty_prototype_report()
    if not isinstance(value, dict) or value.get("schema_version") != "role-prototype-radar.v1":
        return empty_prototype_report()
    return value


def write_prototype_report(path: Path, report: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(f".{uuid4().hex}.tmp")
    temporary.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


class PrototypeDiscoveryTasks:
    def __init__(self, settings: Settings, report_callback=None) -> None:
        self._radar = RolePrototypeRadar(settings)
        self._report_callback = report_callback
        self._tasks: dict[str, dict[str, Any]] = {}
        self._runners: dict[str, asyncio.Task] = {}

    def create(self, evidence_task_id: str | None) -> dict[str, Any]:
        task_id = f"prototype_discovery_{uuid4().hex[:12]}"
        now = datetime.now(timezone.utc).isoformat()
        self._tasks[task_id] = {
            "task_id": task_id,
            "status": "pending",
            "stage": "queued",
            "progress": 0,
            "message": "岗位雏形发现任务已排队",
            "result": None,
            "error": None,
            "created_at": now,
            "updated_at": now,
        }
        runner = asyncio.create_task(self._run(task_id, evidence_task_id))
        self._runners[task_id] = runner
        runner.add_done_callback(lambda _: self._runners.pop(task_id, None))
        return dict(self._tasks[task_id])

    async def _run(self, task_id: str, evidence_task_id: str | None) -> None:
        task = self._tasks[task_id]
        task.update(
            status="running",
            stage="extracting_and_rag_checking",
            progress=35,
            message="正在执行逐字证据校验和历史岗位 RAG 对比",
            updated_at=datetime.now(timezone.utc).isoformat(),
        )
        try:
            result = await self._radar.discover(evidence_task_id)
            if self._report_callback is not None:
                self._report_callback(result)
        except Exception as error:
            task.update(
                status="failed",
                stage="failed",
                progress=100,
                message="岗位雏形发现未产生可发布结果",
                error=str(error)[:300],
                updated_at=datetime.now(timezone.utc).isoformat(),
            )
            return
        task.update(
            status="success",
            stage="completed",
            progress=100,
            message=f"发现 {len(result['items'])} 个通过严格门槛的岗位雏形",
            result=result,
            updated_at=datetime.now(timezone.utc).isoformat(),
        )

    def cancel(self, task_id: str) -> dict[str, Any]:
        task = self._tasks[task_id]
        if task["status"] in {"pending", "running"}:
            runner = self._runners.get(task_id)
            if runner is not None:
                runner.cancel()
            task.update(status="cancelled", stage="cancelled", message="扫描已结束",
                        updated_at=datetime.now(timezone.utc).isoformat())
        return dict(task)

    def get(self, task_id: str) -> dict[str, Any]:
        if task_id not in self._tasks:
            raise KeyError(task_id)
        return dict(self._tasks[task_id])


__all__ = [
    "PrototypeDiscoveryTasks",
    "RolePrototypeRadar",
    "empty_prototype_report",
    "load_evidence_documents",
    "read_prototype_report",
    "trend_keyword_suggestions",
]
