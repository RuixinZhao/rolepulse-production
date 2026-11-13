"""Recruitment-JD evidence used by the emerging-role radar."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta
import json
from pathlib import Path
from typing import Any, Iterable

from app.services.emerging_role_radar.knowledge_base import (
    normalized_name,
    similarity,
    tokens,
)


UNDISCLOSED_COMPANY = "企业未披露"


def _strings(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item).strip() for item in value if str(item).strip()]


def _valid_source_url(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    source_url = value.strip()
    if not source_url.startswith(("https://", "http://")) or "..." in source_url:
        return None
    return source_url


def _published_date(value: Any, *, today: date) -> tuple[date | None, str]:
    if not value:
        return None, "missing"
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00")).date()
    except (TypeError, ValueError):
        return None, "invalid"
    return (None, "future") if parsed > today else (parsed, "valid")


def _best_feature_similarity(query: Iterable[str], values: Iterable[str]) -> float:
    query_values = [item for item in query if item]
    target_values = [item for item in values if item]
    if not query_values or not target_values:
        return 0.0
    scores = [
        max(
            max(
                similarity(query_item, target_item),
                len(tokens(query_item) & tokens(target_item))
                / max(1, min(len(tokens(query_item)), len(tokens(target_item)))),
            )
            for target_item in target_values
        )
        for query_item in query_values
    ]
    return sum(scores) / len(scores)


def load_governed_jds(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return []
    records = payload.get("records") if isinstance(payload, dict) else None
    return [item for item in records or [] if isinstance(item, dict)]


def _statistics(postings: list[dict[str, Any]], *, today: date) -> dict[str, Any]:
    direct_postings = [
        item for item in postings if item["association_type"] == "direct_title"
    ]
    scoped = direct_postings or postings
    if direct_postings:
        scope, scope_label = "direct_evidence", "同名直接招聘证据"
    elif scoped:
        scope, scope_label = "related_evidence", "能力关联招聘证据"
    else:
        scope, scope_label = "no_evidence", "暂无招聘证据"

    valid_dates = [
        item["_published_date"]
        for item in scoped
        if item["_published_date"] is not None
    ]
    recent_boundary = today - timedelta(days=180)
    previous_boundary = today - timedelta(days=360)
    recent_count = sum(value >= recent_boundary for value in valid_dates)
    previous_count = sum(
        previous_boundary <= value < recent_boundary for value in valid_dates
    )
    growth_rate = (
        round((recent_count - previous_count) / previous_count, 4)
        if previous_count
        else None
    )
    named_companies = {
        item["company"] for item in scoped if item["company"] != UNDISCLOSED_COMPANY
    }
    sources = {item["source"] for item in scoped if item["source"] != "来源未披露"}
    average_match = (
        round(sum(item["match_score"] for item in scoped) / len(scoped), 4)
        if scoped
        else 0.0
    )
    return {
        "scope": scope,
        "scope_label": scope_label,
        "first_observed_at": min(valid_dates).isoformat() if valid_dates else None,
        "last_observed_at": max(valid_dates).isoformat() if valid_dates else None,
        "company_count": len(named_companies),
        "jd_count": len(scoped),
        "source_count": len(sources),
        "average_match_score": average_match,
        "future_date_count": sum(item["date_status"] == "future" for item in scoped),
        "missing_date_count": sum(
            item["date_status"] in {"missing", "invalid"} for item in scoped
        ),
        "recent_180d_count": recent_count,
        "previous_180d_count": previous_count,
        "growth_rate": growth_rate,
        "metric_note": (
            f"以上数字仅统计当前召回的{scope_label}：首次观察日期是治理 JD 中最早的有效发布日期，"
            "不是岗位在市场上的诞生日期；企业数是已披露企业去重数，不代表全市场企业总量。"
        ),
    }


def build_recruitment_evidence(
    path: Path,
    candidate: dict[str, Any],
    *,
    limit: int = 12,
    today: date | None = None,
) -> dict[str, Any]:
    """Match governed JDs and retain directness, complete fields and provenance."""

    observed_today = today or date.today()
    candidate_name = str(candidate.get("name") or "")
    candidate_skills = [str(item) for item in candidate.get("core_skills", [])]
    candidate_responsibilities = [
        str(item) for item in candidate.get("core_responsibilities", [])
    ]
    normalized_candidate_name = normalized_name(candidate_name)
    anchor_vocabulary = (
        "数据",
        "安全",
        "云原生",
        "多模态",
        "大模型",
        "机器人",
        "机器学习",
        "产品",
        "评测",
        "实时",
        "治理",
        "agent",
        "智能体",
    )
    role_anchors = {
        anchor for anchor in anchor_vocabulary if anchor in normalized_candidate_name
    }
    ranked: list[dict[str, Any]] = []

    for record in load_governed_jds(path):
        # Recruitment cards must use the governed current set.  Historical,
        # duplicate and expired rows remain available to the candidate catalog
        # for first-observed evidence, but must not inflate displayed JD counts.
        cleaning_status = record.get("cleaning_status")
        if cleaning_status is not None and cleaning_status != "valid":
            continue
        if record.get("is_latest_version") is False:
            continue
        title = str(record.get("normalized_title") or record.get("job_title") or "").strip()
        if not title:
            continue
        record_skills = _strings(record.get("skills"))
        record_responsibilities = _strings(record.get("responsibilities"))
        name_score = similarity(candidate_name, title)
        capability_score = _best_feature_similarity(candidate_skills, record_skills)
        responsibility_score = _best_feature_similarity(
            candidate_responsibilities,
            record_responsibilities,
        )
        exact_title = normalized_candidate_name == normalized_name(title)
        contains_title = bool(normalized_candidate_name) and (
            normalized_candidate_name in normalized_name(title)
            or normalized_name(title) in normalized_candidate_name
        )
        title_anchors = {
            anchor for anchor in anchor_vocabulary if anchor in normalized_name(title)
        }
        if (
            role_anchors
            and not role_anchors & title_anchors
            and not contains_title
            and capability_score < 0.55
        ):
            continue
        match_score = min(
            1.0,
            0.45 * name_score
            + 0.4 * capability_score
            + 0.15 * responsibility_score
            + (0.15 if exact_title else 0.05 if contains_title else 0),
        )
        if exact_title:
            association_type = "direct_title"
        elif contains_title and capability_score >= 0.12:
            association_type = "title_and_capability"
        else:
            association_type = "capability_related"
        if not exact_title and match_score < 0.08:
            continue

        responsibilities = record_responsibilities
        requirements = _strings(record.get("requirements"))
        excerpt_parts = responsibilities[:1] + requirements[:1]
        published_date, date_status = _published_date(
            record.get("published_at"), today=observed_today
        )
        # A future publication date is an invalid temporal claim at the time of
        # observation, so it is quarantined instead of shown as recruitment
        # evidence or counted as demand.
        if date_status == "future":
            continue
        ranked.append(
            {
                "id": str(record.get("record_id") or record.get("content_hash") or title),
                "title": str(record.get("job_title") or title),
                "normalized_title": title,
                "company": str(record.get("company_name") or UNDISCLOSED_COMPANY),
                "source": str(record.get("source_name") or "来源未披露"),
                "source_domain": record.get("source_domain"),
                "source_url": _valid_source_url(record.get("source_url")),
                "published_at": record.get("published_at"),
                "date_status": date_status,
                "city": record.get("city") or record.get("normalized_city"),
                "salary": record.get("salary"),
                "normalized_salary": record.get("normalized_salary"),
                "education": record.get("education"),
                "normalized_education": record.get("normalized_education"),
                "experience": record.get("experience"),
                "experience_label": record.get("experience_label"),
                "recruitment_type": record.get("recruitment_type"),
                "industry": record.get("industry"),
                "responsibilities": responsibilities,
                "requirements": requirements,
                "capabilities": record_skills,
                "raw_text": str(record.get("raw_text") or ""),
                "excerpt": "；".join(excerpt_parts)[:500],
                "association_type": association_type,
                "match_score": round(match_score, 4),
                "match_dimensions": {
                    "name": round(name_score, 4),
                    "responsibility": round(responsibility_score, 4),
                    "capability": round(capability_score, 4),
                },
                "quality_score": record.get("quality_score"),
                "compliance_status": record.get("compliance_status"),
                "_published_date": published_date,
            }
        )

    ranked.sort(
        key=lambda item: (
            item["association_type"] == "direct_title",
            item["match_score"],
            item.get("published_at") or "",
        ),
        reverse=True,
    )
    postings = ranked[: max(1, limit)]
    statistics = _statistics(postings, today=observed_today)

    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for posting in postings:
        grouped[posting["company"]].append(posting)
    companies = []
    for company, items in grouped.items():
        valid_company_dates = [
            item["_published_date"]
            for item in items
            if item["_published_date"] is not None
        ]
        companies.append(
            {
                "name": company,
                "jd_count": len(items),
                "first_published_at": (
                    min(valid_company_dates).isoformat() if valid_company_dates else None
                ),
                "latest_published_at": (
                    max(valid_company_dates).isoformat() if valid_company_dates else None
                ),
                "source_count": len({item["source"] for item in items}),
                "average_match_score": round(
                    sum(item["match_score"] for item in items) / len(items), 4
                ),
                "association_types": sorted(
                    {item["association_type"] for item in items}
                ),
                "posting_ids": [item["id"] for item in items],
            }
        )
    companies.sort(key=lambda item: (-item["jd_count"], item["name"]))
    named_company_count = sum(
        1 for company in companies if company["name"] != UNDISCLOSED_COMPANY
    )
    undisclosed_company_jd_count = sum(
        company["jd_count"]
        for company in companies
        if company["name"] == UNDISCLOSED_COMPANY
    )
    direct_count = sum(
        1 for item in postings if item["association_type"] == "direct_title"
    )
    for posting in postings:
        posting.pop("_published_date", None)
    return {
        "schema_version": "emerging-role-recruitment-evidence.v2",
        "role_id": candidate.get("id"),
        "role_name": candidate_name,
        "statistics": statistics,
        "company_count": named_company_count,
        "undisclosed_company_jd_count": undisclosed_company_jd_count,
        "jd_count": len(postings),
        "direct_jd_count": direct_count,
        "related_jd_count": len(postings) - direct_count,
        "evidence_gap": (
            None
            if direct_count
            else "治理库中暂无同名直接招聘 JD；以下为名称、职责或能力相关记录，不能单独证明该岗位已经形成。"
            if postings
            else "治理库中未召回可展示的招聘 JD，需补充企业与招聘证据。"
        ),
        "companies": companies,
        "job_postings": postings,
        "matching_policy": (
            "岗位名称、职责描述、岗位能力三维召回；同名记录标记为直接证据，"
            "其余记录只作为能力关联证据。"
        ),
    }


__all__ = ["build_recruitment_evidence", "load_governed_jds"]
