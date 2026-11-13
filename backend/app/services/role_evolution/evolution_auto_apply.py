"""Apply evidence-backed market observations to immutable graph versions."""
from __future__ import annotations

import hashlib
import json
import math
import unicodedata
import os
from contextlib import contextmanager
from datetime import date
from typing import Any

from sqlalchemy import update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.domain.role_evolution.models import EvolutionReviewCandidate
from app.repositories.data_governance.file_knowledge_graph import FileKnowledgeGraphRepository
from app.repositories.data_governance.local_knowledge_graph_index import LocalKnowledgeGraphIndex
from app.schemas.data_governance.knowledge_graph import JobKnowledgeGraph
from app.services.data_governance.graph_governance import _LOCK
from app.services.data_governance.job_catalog_publisher import publish_graph_to_job_catalog
from app.services.data_governance.knowledge_graph_mutation import KnowledgeGraphMutationService


@contextmanager
def _publication_lock(root):
    """Serialize automatic graph publications between worker processes."""
    root.mkdir(parents=True, exist_ok=True)
    with (root / ".evolution-publication.lock").open("a+b") as handle:
        if os.name == "nt":
            import msvcrt
            if handle.seek(0, os.SEEK_END) == 0:
                handle.write(b"0")
                handle.flush()
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
            try:
                yield
            finally:
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(handle, fcntl.LOCK_UN)


def _normalized(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).strip().casefold().split())


def _build_graph(item: EvolutionReviewCandidate, repository: FileKnowledgeGraphRepository) -> JobKnowledgeGraph:
    snapshot = item.snapshot
    if not snapshot.get("eligible_for_automation") or not math.isfinite(item.confidence) or not 0.90 <= item.confidence <= 1:
        raise ValueError("该候选未达到自动更新条件")
    graph = repository.latest_for_source_role(item.role_id, item.role_name)
    if graph is None:
        raise ValueError("未找到对应的岗位图谱")
    if graph.version_meta.status != "published":
        raise ValueError("岗位已有未发布草稿，需要人工处理")
    matches = [skill for skill in graph.skills if _normalized(item.skill_name) in {
        _normalized(name) for name in [skill.name, *skill.aliases]
    }]
    if len(matches) != 1:
        raise ValueError("技能无法唯一匹配图谱节点，需要人工处理")
    change = snapshot["change"]
    if change.get("change_kind") not in {"add", "enhance", "decrease"}:
        raise ValueError("此类变化需要人工审核")
    mapping = change.get("evidence_record_ids") or {}
    evidence_rows = []
    current = snapshot["current_window"]
    window_start = date.fromisoformat(current["start"])
    window_end = date.fromisoformat(current["end"])
    for evidence in snapshot.get("evidences", []):
        record_id = str(mapping.get(evidence.get("id")) or "")
        source = str(evidence.get("source") or "").strip()
        company = str(evidence.get("company") or "").strip()
        raw = str(evidence.get("raw_text") or evidence.get("excerpt") or "").strip()
        index = raw.casefold().find(item.skill_name.casefold())
        excerpt = raw[max(0, index - 70):index + len(item.skill_name) + 70].strip() if index >= 0 else ""
        observed = str(evidence.get("date") or "")[:10]
        try:
            observation_date = date.fromisoformat(observed)
        except ValueError:
            continue
        if not window_start <= observation_date <= window_end:
            continue
        if not record_id or not excerpt or not company or company == "企业未披露" or not source or source == "来源未披露":
            continue
        evidence_rows.append((record_id, source, company, excerpt, observed, evidence))
    if len({row[0] for row in evidence_rows}) < 5 or len({_normalized(row[2]) for row in evidence_rows}) < 3 or len({_normalized(row[1]) for row in evidence_rows}) < 2:
        raise ValueError("变化项自身可追溯证据、企业或来源不足，需人工审核")
    payload = KnowledgeGraphMutationService._next_payload(graph, [])
    graph_evidence = {entry["id"]: entry for entry in payload["evidences"]}
    refs = []
    for record_id, _source, company, excerpt, observed, evidence in evidence_rows:
        ref = f"postgresql:core.normalized_jds:{record_id}"
        ev_id = "ev_" + str(int(hashlib.sha256(ref.encode()).hexdigest()[:20], 16))
        prior = graph_evidence.get(ev_id)
        if prior is not None and prior["source_ref"] != ref:
            raise ValueError("证据编号冲突，需要人工处理")
        if prior is None:
            confidence = evidence.get("confidence")
            if not isinstance(confidence, (int, float)) or not 0 <= confidence <= 1:
                raise ValueError("证据质量分数无效")
            prior = {"id": ev_id, "source_type": "jd", "source_ref": ref,
                     "company": company, "observed_at": observed, "stance": "support",
                     "excerpt": excerpt[:200], "confidence": float(confidence)}
            payload["evidences"].append(prior)
            graph_evidence[ev_id] = prior
        refs.append(ev_id)
    previous = snapshot["previous_window"]
    current = snapshot["current_window"]
    payload.setdefault("market_observations", []).append({
        "candidate_id": item.id, "skill_id": matches[0].id,
        "change_kind": change["change_kind"], "score_before": float(change["weight_before"]),
        "score_after": float(change["weight_after"]), "confidence": float(item.confidence),
        "previous_start": previous["start"], "previous_end": previous["end"],
        "current_start": current["start"], "current_end": current["end"],
        "algorithm_version": snapshot["algorithm_version"], "evidence_ids": list(dict.fromkeys(refs)),
    })
    updated = JobKnowledgeGraph.model_validate(payload)
    updated.validate_semantics().raise_for_errors()
    return updated


def apply_candidate(session: Session, candidate_id: str, *, repository: FileKnowledgeGraphRepository | None = None) -> tuple[bool, str]:
    """Publish one candidate, recording enough intent to retry after interruption."""
    repository = repository or FileKnowledgeGraphRepository(settings.knowledge_graph_store_path)
    with _LOCK, _publication_lock(repository.root):
        session.expire_all()
        item = session.get(EvolutionReviewCandidate, candidate_id)
        if item is None:
            return False, "候选不存在"
        if item.status == "auto_applied":
            return True, item.graph_id or ""
        if item.status not in {"pending", "apply_failed", "applying"}:
            return False, "该候选已进入人工审核"
        payload: dict[str, Any] | None = item.snapshot.get("publication_payload")
        if payload is None:
            try:
                graph = _build_graph(item, repository)
            except (ValueError, OSError, KeyError, TypeError) as error:
                item.reasons = list(dict.fromkeys([*(r for r in item.reasons if "尚未启用" not in r), str(error)]))
                session.commit()
                return False, str(error)
            payload = graph.model_dump(mode="json")
            updated_snapshot = {**item.snapshot, "publication_payload": payload}
            claim = session.execute(update(EvolutionReviewCandidate).where(
                EvolutionReviewCandidate.id == item.id,
                EvolutionReviewCandidate.status == "pending",
            ).values(status="applying", graph_id=graph.graph_id, snapshot=updated_snapshot),
                execution_options={"synchronize_session": False})
            if claim.rowcount != 1:
                session.rollback()
                return False, "候选状态已改变"
            session.commit()
            session.expire_all()
            item = session.get(EvolutionReviewCandidate, candidate_id)
        try:
            draft = JobKnowledgeGraph.model_validate(payload)
            draft.validate_semantics().raise_for_errors()
            existing = repository.get(draft.graph_id)
            published_payload = draft.model_dump(mode="json")
            published_payload["version_meta"]["status"] = "published"
            published = JobKnowledgeGraph.model_validate(published_payload)
            if existing is None:
                parent = repository.get(draft.version_meta.based_on or "")
                latest = next((g for g in repository.latest() if g.role.id == draft.role.id), None)
                if parent is None or latest is None or latest.graph_id != parent.graph_id:
                    raise ValueError("图谱版本已变化，无法安全应用候选")
                repository.bind_source_role(item.role_id, draft.role.id)
                repository.save(draft)
            elif existing.model_dump(mode="json") not in (draft.model_dump(mode="json"), published.model_dump(mode="json")):
                raise ValueError("目标图谱版本已被其他操作修改")
            latest = next((g for g in repository.latest() if g.role.id == draft.role.id), None)
            if latest is None or latest.graph_id != draft.graph_id:
                raise ValueError("图谱已有更新版本，无法继续发布")
            publish_graph_to_job_catalog(session, published)
            existing = repository.get(draft.graph_id)
            if existing and existing.version_meta.status == "draft":
                repository.replace_draft(published)
            warnings = []
            try:
                LocalKnowledgeGraphIndex(settings.knowledge_graph_index_path).refresh(repository.latest())
            except Exception:
                warnings.append("图谱索引刷新失败，请检查索引服务")
            if getattr(settings, "knowledge_graph_sync_neo4j", False):
                try:
                    from app.services.data_governance.knowledge_graph_sync import KnowledgeGraphSyncManager
                    KnowledgeGraphSyncManager(settings).mirror_graph(published)
                except Exception:
                    warnings.append("Neo4j 镜像同步失败，请检查图数据库")
            item.status = "auto_applied"
            item.reasons = warnings
            session.commit()
            return True, published.graph_id
        except Exception as error:
            session.rollback()
            item = session.get(EvolutionReviewCandidate, candidate_id)
            detail = str(error) if isinstance(error, (ValueError, OSError)) else "请检查图谱和岗位库服务后重试"
            message = f"自动更新未完成：{detail}"
            if item is not None and item.status != "auto_applied":
                item.status = "apply_failed"
                item.reasons = [message]
                session.commit()
            return False, message
