"""Evidence-preserving human definitions for discovered role prototypes."""
from __future__ import annotations

import hashlib
import json
import unicodedata
from typing import Any
from uuid import uuid4

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.domain.emerging_role_radar.prototype_models import PrototypeDefinition, PrototypeDefinitionRevision
from app.services.auth import AuthError


FIELDS = ("role_name", "summary", "core_responsibilities", "required_skills", "preferred_skills", "industry_scenarios")


def _normalized(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def _source(item: dict[str, Any]) -> dict[str, Any]:
    return {key: item.get(key) for key in (
        "id", "suggested_name", "name_kind", "responsibilities", "capabilities", "scenarios",
        "evidences", "first_observed_at", "last_observed_at",
    )}


def _fingerprint(source: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(source, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _source_evidence_ids(source: dict[str, Any]) -> set[str]:
    return {str(row.get("source_document_id")) for row in source.get("evidences") or [] if row.get("source_document_id")}


def _text_list(source: dict[str, Any], key: str) -> list[str]:
    return [str(item["text"]).strip() for item in source.get(key) or [] if isinstance(item, dict) and str(item.get("text") or "").strip()]


def _default_definition(source: dict[str, Any]) -> dict[str, Any]:
    return {
        "role_name": str(source.get("suggested_name") or "").strip(),
        "summary": "",
        "core_responsibilities": _text_list(source, "responsibilities"),
        # Community evidence does not reliably distinguish required from preferred.
        "required_skills": [],
        "preferred_skills": [],
        "industry_scenarios": _text_list(source, "scenarios"),
    }


def _definition(source: dict[str, Any], overrides: dict[str, Any]) -> dict[str, Any]:
    return {**_default_definition(source), **{key: value for key, value in overrides.items() if key in FIELDS}}


def _serialize(item: dict[str, Any], record: PrototypeDefinition | None) -> dict[str, Any]:
    source = _source(item)
    overrides = record.overrides if record else {}
    definition = _definition(source, overrides)
    classified = {_normalized(value) for value in definition["required_skills"] + definition["preferred_skills"]}
    return {
        **item,
        "definition": definition,
        "unclassified_skills": [feature for feature in item.get("capabilities", []) if _normalized(feature.get("text", "")) not in classified],
        "definition_meta": {
            "version": record.version if record else 0,
            "manual_fields": sorted(overrides),
            "updated_at": record.updated_at.isoformat() if record else None,
            "source_changed": bool(record and record.source_fingerprint != _fingerprint(source)),
        },
    }


class PrototypeDefinitionService:
    def __init__(self, session: Session):
        self.session = session

    def _find(self, item: dict[str, Any], records: list[PrototypeDefinition]) -> PrototypeDefinition | None:
        exact = [record for record in records if record.source_candidate_id == item.get("id")]
        if len(exact) == 1:
            return exact[0]
        source = _source(item)
        ids = _source_evidence_ids(source)
        name = _normalized(str(source.get("suggested_name") or ""))
        matches = []
        for record in records:
            prior = record.source_snapshot
            shared = ids & _source_evidence_ids(prior)
            same_name = name and name == _normalized(str(prior.get("suggested_name") or ""))
            # Different proposals can cite the same community documents.
            # Require both the original candidate name and shared evidence.
            if same_name and shared:
                matches.append(record)
        return matches[0] if len(matches) == 1 else None

    def _matches(self, report: dict[str, Any], records: list[PrototypeDefinition]) -> dict[str, PrototypeDefinition]:
        proposed = {item["id"]: self._find(item, records) for item in report.get("items", [])}
        counts: dict[str, int] = {}
        for record in proposed.values():
            if record is not None:
                counts[record.id] = counts.get(record.id, 0) + 1
        return {item_id: record for item_id, record in proposed.items()
                if record is not None and counts[record.id] == 1}

    def enrich(self, report: dict[str, Any]) -> dict[str, Any]:
        if not report.get("items"):
            return {**report, "items": []}
        records = list(self.session.scalars(select(PrototypeDefinition)).all())
        matches = self._matches(report, records)
        return {**report, "items": [_serialize(item, matches.get(item["id"])) for item in report.get("items", [])]}

    def _revision(self, record: PrototypeDefinition, action: str, actor: Any | None) -> None:
        self.session.add(PrototypeDefinitionRevision(
            id=str(uuid4()), prototype_id=record.id, version=record.version,
            action=action, actor_id=getattr(actor, "id", None), actor_name=getattr(actor, "display_name", None),
            snapshot={"source_snapshot": record.source_snapshot, "overrides": record.overrides,
                      "definition": _definition(record.source_snapshot, record.overrides)},
        ))

    def synchronize(self, report: dict[str, Any]) -> None:
        records = list(self.session.scalars(select(PrototypeDefinition)).all())
        matches = self._matches(report, records)
        for item in report.get("items", []):
            record = matches.get(item["id"])
            if record is None:
                continue
            source = _source(item)
            fingerprint = _fingerprint(source)
            if fingerprint == record.source_fingerprint:
                continue
            previous_version = record.version
            result = self.session.execute(update(PrototypeDefinition).where(
                PrototypeDefinition.id == record.id, PrototypeDefinition.version == previous_version,
            ).values(source_candidate_id=item["id"], source_snapshot=source,
                     source_fingerprint=fingerprint, version=previous_version + 1),
                execution_options={"synchronize_session": False})
            if result.rowcount != 1:
                self.session.rollback()
                raise AuthError("岗位雏形已被其他人修改，请刷新后重试", 409341, 409)
            self.session.expire(record)
            self.session.refresh(record)
            self._revision(record, "source_refresh", None)
        self.session.commit()

    def save(self, report: dict[str, Any], source_id: str, values: dict[str, Any], expected: int, actor: Any, reset_fields: list[str] | None = None) -> dict[str, Any]:
        item = next((entry for entry in report.get("items", []) if entry.get("id") == source_id), None)
        if item is None:
            raise AuthError("岗位雏形已更新或不存在，请刷新列表", 404341, 404)
        records = list(self.session.scalars(select(PrototypeDefinition)).all())
        record = self._matches(report, records).get(source_id)
        if record is None and self._find(item, records) is not None:
            raise AuthError("来源对应关系不唯一，请先人工核实", 409342, 409)
        if (record.version if record else 0) != expected:
            raise AuthError("岗位定义已更新，请刷新后重新编辑", 409341, 409)
        source = _source(item)
        existing = _definition(source, record.overrides if record else {})
        overrides = dict(record.overrides) if record else {}
        for key in FIELDS:
            if key in (reset_fields or []):
                overrides.pop(key, None)
            elif values[key] != existing[key]:
                overrides[key] = values[key]
        if record is None:
            record = PrototypeDefinition(
                id=f"prototype_def_{uuid4().hex}", source_candidate_id=item["id"],
                source_snapshot=source, source_fingerprint=_fingerprint(source),
                overrides=overrides, version=1,
            )
            self.session.add(record)
            self.session.flush()
        else:
            result = self.session.execute(update(PrototypeDefinition).where(
                PrototypeDefinition.id == record.id, PrototypeDefinition.version == expected,
            ).values(source_candidate_id=item["id"], source_snapshot=source, source_fingerprint=_fingerprint(source),
                     overrides=overrides, version=expected + 1), execution_options={"synchronize_session": False})
            if result.rowcount != 1:
                self.session.rollback()
                raise AuthError("岗位定义已更新，请刷新后重新编辑", 409341, 409)
            self.session.expire(record)
            self.session.refresh(record)
        self._revision(record, "human_edit", actor)
        self.session.commit()
        self.session.refresh(record)
        return _serialize(item, record)

    def archived(self, report: dict[str, Any]) -> list[dict[str, Any]]:
        records = list(self.session.scalars(select(PrototypeDefinition)).all())
        active = {record.id for record in self._matches(report, records).values()}
        return [{"id": record.id, "source_candidate_id": record.source_candidate_id,
                 "definition": _definition(record.source_snapshot, record.overrides),
                 "version": record.version, "updated_at": record.updated_at.isoformat()}
                for record in records if record.id not in active]

    def history(self, report: dict[str, Any], item: dict[str, Any]) -> list[dict[str, Any]]:
        records = list(self.session.scalars(select(PrototypeDefinition)).all())
        record = next((entry for entry in records if entry.id == item["id"]), None)
        if record is None:
            record = self._matches(report, records).get(item["id"])
        if record is None:
            return []
        revisions = self.session.scalars(select(PrototypeDefinitionRevision).where(
            PrototypeDefinitionRevision.prototype_id == record.id,
        ).order_by(PrototypeDefinitionRevision.version.desc())).all()
        return [{"version": rev.version, "action": rev.action, "actor_name": rev.actor_name,
                 "created_at": rev.created_at.isoformat(), "definition": rev.snapshot["definition"],
                 "source_snapshot": rev.snapshot["source_snapshot"]} for rev in revisions]
