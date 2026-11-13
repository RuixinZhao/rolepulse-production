"""Freshness governance adapter for normalized technical Evidence."""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
from typing import Any

from app.services.data_governance.freshness.service import FreshnessService


class EvidenceFreshnessGovernance:
    """Apply one deterministic analysis time to an Evidence batch."""

    def __init__(self, service: FreshnessService | None = None) -> None:
        self.service = service or FreshnessService()

    def apply(
        self,
        source_documents: list[dict[str, Any]],
        evidence_items: list[dict[str, Any]],
        *,
        analysis_time: datetime | None = None,
    ) -> dict[str, Any]:
        effective_analysis_time = self._analysis_time(analysis_time)
        results: list[dict[str, Any]] = []
        result_by_document: dict[str, dict[str, Any]] = {}

        for document in source_documents:
            result = self.service.process(
                document,
                analysis_time=effective_analysis_time,
            )
            payload = result.to_dict()
            document_id = str(document.get("source_document_id") or document.get("id") or "")
            freshness = {
                "reference_time": payload["reference_time"],
                "reference_time_source": result.reference_time_source,
                "source_category": result.source_category,
                "weight": result.freshness_weight,
                "status": result.freshness_status,
                "calculated_at": effective_analysis_time.isoformat(),
                "rule_version": result.rule_version,
                "warnings": result.warnings,
            }
            metadata = document.get("metadata")
            if not isinstance(metadata, dict):
                metadata = {}
            document["metadata"] = {**metadata, "freshness": freshness}
            audit_result = {
                "record_id": document_id,
                "record_type": "technical_evidence",
                **payload,
                "freshness_calculated_at": effective_analysis_time.isoformat(),
                "freshness_rule_version": result.rule_version,
            }
            results.append(audit_result)
            if document_id:
                result_by_document[document_id] = audit_result

        for evidence in evidence_items:
            document_id = str(evidence.get("source_document_id") or "")
            audit_result = result_by_document.get(document_id)
            if audit_result is None:
                continue
            metadata = evidence.get("metadata")
            if not isinstance(metadata, dict):
                metadata = {}
            evidence["metadata"] = {
                **metadata,
                "freshness": {
                    "reference_time": audit_result["reference_time"],
                    "reference_time_source": audit_result["reference_time_source"],
                    "source_category": audit_result["source_category"],
                    "weight": audit_result["freshness_weight"],
                    "status": audit_result["freshness_status"],
                    "calculated_at": audit_result["freshness_calculated_at"],
                    "rule_version": audit_result["freshness_rule_version"],
                    "warnings": audit_result["warnings"],
                },
            }

        status_counts = Counter(item["freshness_status"] for item in results)
        reference_time_source_counts = Counter(
            item["reference_time_source"] for item in results
        )
        return {
            "rule_version": self.service.config.rule_version,
            "analysis_time": effective_analysis_time.isoformat(),
            "record_count": len(results),
            "status_counts": dict(sorted(status_counts.items())),
            "reference_time_source_counts": dict(
                sorted(reference_time_source_counts.items())
            ),
            "expired_count": status_counts.get("expired", 0),
            "unknown_count": status_counts.get("unknown", 0),
            "invalid_time_count": status_counts.get("invalid_time", 0),
            "results": results,
        }

    @staticmethod
    def _analysis_time(value: datetime | None) -> datetime:
        if value is None:
            return datetime.now(timezone.utc)
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)


__all__ = ["EvidenceFreshnessGovernance"]
