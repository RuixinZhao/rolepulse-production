"""Trace a unified skill to dated evidence and graph versions."""
from __future__ import annotations

from collections import defaultdict
from datetime import date
from typing import Any, Iterable

from app.schemas.data_governance.knowledge_graph import JobKnowledgeGraph


def build_skill_timeline(
    node_id: str, sources: list[dict[str, str]], graphs: Iterable[JobKnowledgeGraph], *, today: date | None = None,
) -> dict[str, Any]:
    # The index preserves each graph/skill pair.  Looking up every source_id
    # independently would mix similarly named skills from unrelated roles.
    current_date = today or date.today()
    role_skill_ids: dict[str, set[str]] = defaultdict(set)
    for source in sources:
        role_skill_ids[source["role_id"]].add(source["skill_id"])

    versions: list[dict[str, Any]] = []
    all_dates: set[str] = set()
    for graph in graphs:
        target_ids = role_skill_ids.get(graph.role.id, set())
        skills = [skill for skill in graph.skills if skill.id in target_ids]
        if not skills:
            continue
        ids = {skill.id for skill in skills}
        requirements = [edge for edge in graph.requirements if edge.skill_id in ids]
        observations = [entry for entry in graph.market_observations if entry.skill_id in ids]
        evidence_ids = {
            evidence_id for item in [*requirements, *observations]
            for evidence_id in item.evidence_ids
        }
        evidences = [{
            "id": evidence.id, "observed_at": evidence.observed_at,
            "source_type": evidence.source_type, "source_ref": evidence.source_ref,
            "company": evidence.company, "excerpt": evidence.excerpt,
            "is_future": date.fromisoformat(evidence.observed_at) > current_date,
        } for evidence in graph.evidences if evidence.id in evidence_ids]
        evidences.sort(key=lambda entry: (entry["observed_at"], entry["id"]))
        dates = sorted({entry["observed_at"] for entry in evidences})
        all_dates.update(dates)
        versions.append({
            "role_id": graph.role.id, "role_name": graph.role.name,
            "graph_id": graph.graph_id, "status": graph.version_meta.status,
            "content_version": graph.version_meta.content_version,
            "version_created_at": graph.version_meta.created_at,
            "skill_ids": sorted(ids), "evidence_dates": dates, "evidences": evidences,
            "market_observations": [entry.model_dump(mode="json") for entry in observations],
        })

    versions.sort(key=lambda entry: (entry["role_name"], entry["role_id"],
                                      -entry["content_version"], entry["graph_id"]))
    dates = sorted(all_dates)
    return {
        "node_id": node_id,
        "first_evidence_date": dates[0] if dates else None,
        "last_evidence_date": dates[-1] if dates else None,
        "evidence_date_count": len(dates),
        "future_evidence_date_count": sum(date.fromisoformat(value) > current_date for value in dates),
        "date_note": "证据日期可能是招聘发布日期或采集日期；已有记录未统一保存日期来源，不能一律认定为发布日期。图谱版本创建日期单独展示。",
        "versions": versions,
    }
