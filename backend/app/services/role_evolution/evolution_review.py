"""Persist role-evolution candidates and their review decisions."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.domain.auth.models import AuthUser
from app.domain.role_evolution.models import EvolutionReviewCandidate
from app.services.auth import AuthError, ROLE_ADMIN


def serialize_candidate(item: EvolutionReviewCandidate) -> dict[str, Any]:
    return {
        "id": item.id, "role_id": item.role_id, "role_name": item.role_name,
        "skill_name": item.skill_name, "confidence": item.confidence,
        "status": item.status, "source_run_id": item.source_run_id,
        "snapshot": item.snapshot, "reasons": item.reasons,
        "reviewer_name": item.reviewer_name, "review_note": item.review_note,
        "graph_id": item.graph_id, "created_at": item.created_at.isoformat(),
        "updated_at": item.updated_at.isoformat(),
    }


class EvolutionReviewService:
    def __init__(self, session: Session):
        self.session = session

    def record(self, *, role_id: str, role_name: str, run_id: str | None,
               summary: dict, routing: list[dict], evidences: list[dict]) -> list[EvolutionReviewCandidate]:
        by_skill = {item["skill_id"]: item for item in routing}
        evidence_by_id = {item["id"]: item for item in evidences}
        output = []
        for change in summary["changes"]:
            decision = by_skill[change["skill_id"]]
            scope = {"role_id": role_id, "algorithm_version": summary["algorithm_version"],
                     "previous": [summary["previous"]["start"], summary["previous"]["end"]],
                     "current": [summary["current"]["start"], summary["current"]["end"]],
                     "change": change}
            key = hashlib.sha256(json.dumps(scope, ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()
            candidate_id = "evo_review_" + key
            item = self.session.get(EvolutionReviewCandidate, candidate_id)
            if item is None:
                snapshot = {
                    "change": change,
                    "evidences": [evidence_by_id[id] for id in change.get("evidence_ids", []) if id in evidence_by_id],
                    "previous_window": {key: value for key, value in summary["previous"].items() if key != "skills"},
                    "current_window": {key: value for key, value in summary["current"].items() if key != "skills"},
                    "algorithm_version": summary["algorithm_version"],
                    "eligible_for_automation": decision["eligible_for_automation"],
                }
                reasons = list(decision["reasons"])
                item = EvolutionReviewCandidate(
                    id=candidate_id, role_id=role_id, role_name=role_name,
                    skill_name=change["skill"], confidence=float(change["confidence"]),
                    status="pending", source_run_id=run_id, snapshot=snapshot, reasons=reasons,
                )
                try:
                    with self.session.begin_nested():
                        self.session.add(item)
                        self.session.flush()
                except IntegrityError:
                    item = self.session.get(EvolutionReviewCandidate, candidate_id)
                    if item is None:
                        raise
            output.append(item)
        self.session.commit()
        return output

    def list(self) -> list[EvolutionReviewCandidate]:
        return list(self.session.scalars(
            select(EvolutionReviewCandidate).order_by(EvolutionReviewCandidate.created_at.desc())
        ))

    def decide(self, candidate_id: str, decision: str, note: str, user: AuthUser) -> EvolutionReviewCandidate:
        if user.role != ROLE_ADMIN:
            raise AuthError("只有专家管理员可以审核演化候选", 403203, 403)
        if decision not in {"accepted_for_governance", "rejected"}:
            raise AuthError("不支持的审核决定", 400302, 400)
        if not note.strip():
            raise AuthError("请填写审核意见", 400303, 400)
        result = self.session.execute(update(EvolutionReviewCandidate).where(
            EvolutionReviewCandidate.id == candidate_id,
            EvolutionReviewCandidate.status == "pending",
        ).values(status=decision, reviewer_id=user.id, reviewer_name=user.display_name,
                 review_note=note.strip(), updated_at=datetime.now(timezone.utc)),
            execution_options={"synchronize_session": False})
        if result.rowcount != 1:
            self.session.rollback()
            if self.session.get(EvolutionReviewCandidate, candidate_id) is None:
                raise AuthError("演化候选不存在", 404302, 404)
            raise AuthError("候选已被审核，请刷新后查看", 409306, 409)
        self.session.commit()
        return self.session.get(EvolutionReviewCandidate, candidate_id)
