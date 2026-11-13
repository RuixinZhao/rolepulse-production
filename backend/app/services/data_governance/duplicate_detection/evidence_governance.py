"""Batch and database-incremental duplicate governance for technical Evidence."""

from __future__ import annotations

from collections import Counter, defaultdict
import hashlib
from typing import Any

from app.services.data_governance.duplicate_detection.evidence import (
    EvidenceDuplicateDetector,
)
from app.services.data_governance.duplicate_detection.models import (
    CONTENT_REUSE,
    CROSS_SOURCE_REPOST,
    DERIVED_SOURCE,
    DISCARDING_RELATIONS,
    EXACT_DUPLICATE,
    NEAR_DUPLICATE,
    RELATION_PRIORITY,
)


INDEPENDENCE_RELATIONS = {
    EXACT_DUPLICATE,
    NEAR_DUPLICATE,
    CROSS_SOURCE_REPOST,
    DERIVED_SOURCE,
}


class EvidenceDuplicateGovernance:
    """Build auditable relations and independence clusters without changing raw data."""

    def __init__(self) -> None:
        self.detector = EvidenceDuplicateDetector(new_id=lambda prefix: f"{prefix}_evidence")

    def govern(
        self,
        records: list[dict[str, Any]],
        candidates: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        candidates = candidates or []
        prepared_records = [self.detector.adapter.from_record(item) for item in records]
        prepared_candidates = [self.detector.adapter.from_record(item) for item in candidates]
        current_ids = {item["id"] for item in prepared_records if item["id"]}
        record_by_id = {
            item["id"]: item
            for item in [*prepared_candidates, *prepared_records]
            if item["id"]
        }

        relations = self.detector.detect(
            records,
            detector_stage="evidence_batch",
        )
        if candidates:
            relations.extend(
                self.detector.detect(
                    records,
                    candidates,
                    detector_stage="evidence_database_incremental",
                )
            )
        relations = self._deduplicate_relations(relations)
        clusters, cluster_by_record = self._clusters(
            relations,
            record_by_id,
            candidates,
        )

        statuses = {record_id: "active" for record_id in current_ids}
        for cluster in clusters:
            members = cluster["record_ids"]
            discarding = any(
                relation["relation_type"] in DISCARDING_RELATIONS
                and relation["record_id"] in members
                and relation["matched_record_id"] in members
                for relation in relations
            )
            if not discarding:
                continue
            historical = sorted(member for member in members if member not in current_ids)
            primary_id = historical[0] if historical else cluster["primary_source_document_id"]
            cluster["primary_source_document_id"] = primary_id
            for member in members:
                if member in current_ids and member != primary_id:
                    statuses[member] = "duplicate"

        for relation in relations:
            relation["independence_cluster_id"] = cluster_by_record.get(
                relation["record_id"]
            ) or cluster_by_record.get(relation["matched_record_id"])
            relation["relation_id"] = self._relation_id(relation)

        relation_counts = Counter(item["relation_type"] for item in relations)
        return {
            "detector_version": "duplicate_v2",
            "batch_record_count": len(records),
            "database_candidate_count": len(candidates),
            "relation_count": len(relations),
            "relation_counts": dict(sorted(relation_counts.items())),
            "independence_cluster_count": len(clusters),
            "duplicate_record_count": sum(status == "duplicate" for status in statuses.values()),
            "relations": relations,
            "clusters": clusters,
            "document_statuses": statuses,
        }

    def enrich_for_candidate_retrieval(
        self,
        records: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        for record in records:
            adapted = self.detector.adapter.from_record(record)
            record["normalized_source_url"] = adapted["normalized_source_url"]
            record["normalized_hash"] = adapted["normalized_hash"]
            record["content_hash"] = adapted["content_hash"]
        return records

    def _clusters(
        self,
        relations: list[dict[str, Any]],
        record_by_id: dict[str, dict[str, Any]],
        candidates: list[dict[str, Any]],
    ) -> tuple[list[dict[str, Any]], dict[str, str]]:
        parent: dict[str, str] = {}

        def find(value: str) -> str:
            parent.setdefault(value, value)
            while parent[value] != value:
                parent[value] = parent[parent[value]]
                value = parent[value]
            return value

        def union(left: str, right: str) -> None:
            left_root = find(left)
            right_root = find(right)
            if left_root != right_root:
                parent[max(left_root, right_root)] = min(left_root, right_root)

        for relation in relations:
            relation_type = relation["relation_type"]
            score = float(relation.get("final_score") or 0)
            if relation_type not in INDEPENDENCE_RELATIONS and not (
                relation_type == CONTENT_REUSE and score >= 0.70
            ):
                continue
            union(str(relation["record_id"]), str(relation["matched_record_id"]))

        components: dict[str, list[str]] = defaultdict(list)
        for record_id in parent:
            components[find(record_id)].append(record_id)

        existing_clusters = {
            str(item.get("source_document_id") or item.get("id") or ""): str(
                item.get("evidence_cluster_id") or ""
            )
            for item in candidates
            if item.get("evidence_cluster_id")
        }
        clusters: list[dict[str, Any]] = []
        cluster_by_record: dict[str, str] = {}
        for members in components.values():
            members = sorted(set(members))
            known = sorted(
                {existing_clusters[member] for member in members if member in existing_clusters}
            )
            cluster_id = known[0] if known else self._cluster_id(members)
            records = [record_by_id[member] for member in members if member in record_by_id]
            primary = max(records, key=self.detector.shared_detector._primary_rank)
            domains = sorted({str(item.get("source_domain") or "") for item in records if item.get("source_domain")})
            clusters.append(
                {
                    "cluster_id": cluster_id,
                    "source_cluster_key": f"independence:{cluster_id}",
                    "primary_source_document_id": primary["id"],
                    "record_ids": members,
                    "record_count": len(members),
                    "source_domains": domains,
                    "independent_source_count": 1,
                    "independence_weight": round(1 / len(members), 4),
                    "reused_existing_cluster": bool(known),
                }
            )
            for member in members:
                cluster_by_record[member] = cluster_id
        return clusters, cluster_by_record

    @staticmethod
    def _deduplicate_relations(relations: list[dict[str, Any]]) -> list[dict[str, Any]]:
        selected: dict[tuple[str, str], dict[str, Any]] = {}
        for relation in relations:
            pair = tuple(sorted((str(relation["record_id"]), str(relation["matched_record_id"]))))
            existing = selected.get(pair)
            rank = (
                RELATION_PRIORITY.get(str(relation["relation_type"]), 0),
                float(relation.get("final_score") or 0),
            )
            existing_rank = (
                RELATION_PRIORITY.get(str(existing["relation_type"]), 0),
                float(existing.get("final_score") or 0),
            ) if existing else (-1, -1.0)
            if rank > existing_rank:
                selected[pair] = relation
        return [selected[key] for key in sorted(selected)]

    @staticmethod
    def _cluster_id(members: list[str]) -> str:
        digest = hashlib.sha256("\n".join(members).encode("utf-8")).hexdigest()[:24]
        return f"evcluster_{digest}"

    @staticmethod
    def _relation_id(relation: dict[str, Any]) -> str:
        payload = "\n".join(
            sorted((str(relation["record_id"]), str(relation["matched_record_id"])))
        ) + f"\n{relation['relation_type']}"
        return f"evrel_{hashlib.sha256(payload.encode('utf-8')).hexdigest()[:24]}"


__all__ = ["EvidenceDuplicateGovernance"]
