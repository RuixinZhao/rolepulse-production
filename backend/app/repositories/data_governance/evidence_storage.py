"""PostgreSQL persistence for independently collected technical evidence."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine


class EvidenceStorageRepository:
    def __init__(self, database_url: str, engine: Engine | None = None) -> None:
        if not database_url and engine is None:
            raise ValueError("Evidence storage database URL is required.")
        self.engine = engine or create_engine(database_url, pool_pre_ping=True)

    def persist(
        self,
        *,
        task: dict[str, Any],
        source_documents: list[dict[str, Any]],
        evidence_items: list[dict[str, Any]],
        governance: dict[str, Any] | None = None,
        freshness: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        governance = governance or {}
        freshness = freshness or {}
        task_id = str(task["task_id"])
        dataset_id = f"dataset_{task_id}"
        now = datetime.now(timezone.utc).isoformat()
        sources = sorted({str(item["source_platform"]) for item in source_documents})
        storage_result = {
            "dataset_id": dataset_id,
            "source_document_count": len(source_documents),
            "evidence_item_count": len(evidence_items),
            "duplicate_relation_count": len(governance.get("relations", [])),
            "independence_cluster_count": len(governance.get("clusters", [])),
            "freshness_status_counts": freshness.get("status_counts", {}),
        }
        task_result = {
            **task.get("result", {}),
            "persisted_count": len(evidence_items),
            "storage_result": storage_result,
        }

        with self.engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO core.datasets (dataset_id, name, source_type, source_mode, "
                    "source_layer, record_count, status, metadata, created_at, updated_at) "
                    "VALUES (:dataset_id, :name, 'external_evidence', 'static', 'technology', "
                    ":record_count, 'governed', CAST(:metadata AS jsonb), :now, :now) "
                    "ON CONFLICT (dataset_id) DO UPDATE SET record_count = EXCLUDED.record_count, "
                    "status = EXCLUDED.status, metadata = EXCLUDED.metadata, updated_at = EXCLUDED.updated_at"
                ),
                {
                    "dataset_id": dataset_id,
                    "name": f"External evidence {task_id}",
                    "record_count": len(source_documents),
                    "metadata": json.dumps(
                        {
                            "sources": sources,
                            "duplicate_governance": {
                                "detector_version": governance.get("detector_version"),
                                "relation_count": governance.get("relation_count", 0),
                                "duplicate_record_count": governance.get("duplicate_record_count", 0),
                                "independence_cluster_count": governance.get("independence_cluster_count", 0),
                            },
                            "freshness_governance": {
                                "rule_version": freshness.get("rule_version"),
                                "analysis_time": freshness.get("analysis_time"),
                                "status_counts": freshness.get("status_counts", {}),
                                "expired_count": freshness.get("expired_count", 0),
                                "unknown_count": freshness.get("unknown_count", 0),
                                "invalid_time_count": freshness.get("invalid_time_count", 0),
                            },
                        },
                        ensure_ascii=False,
                    ),
                    "now": now,
                },
            )
            connection.execute(
                text(
                    "INSERT INTO ops.ingestion_tasks (task_id, task_type, dataset_id, status, stage, "
                    "progress, message, total_records, processed_records, options, result, error, "
                    "created_at, updated_at, finished_at) VALUES (:task_id, 'external_evidence', "
                    ":dataset_id, :status, :stage, :progress, :message, :total_records, "
                    ":processed_records, CAST(:options AS jsonb), CAST(:result AS jsonb), :error, "
                    ":created_at, :updated_at, :finished_at) ON CONFLICT (task_id) DO UPDATE SET "
                    "status = EXCLUDED.status, stage = EXCLUDED.stage, progress = EXCLUDED.progress, "
                    "message = EXCLUDED.message, total_records = EXCLUDED.total_records, "
                    "processed_records = EXCLUDED.processed_records, options = EXCLUDED.options, "
                    "result = EXCLUDED.result, error = EXCLUDED.error, updated_at = EXCLUDED.updated_at, "
                    "finished_at = EXCLUDED.finished_at"
                ),
                {
                    "task_id": task_id,
                    "dataset_id": dataset_id,
                    "status": task.get("status", "success"),
                    "stage": task.get("stage", "completed"),
                    "progress": int(task.get("progress", 100)),
                    "message": task.get("message", "Evidence collection persisted."),
                    "total_records": len(source_documents),
                    "processed_records": len(evidence_items),
                    "options": json.dumps(task.get("options", {}), ensure_ascii=False),
                    "result": json.dumps(task_result, ensure_ascii=False),
                    "error": task.get("error"),
                    "created_at": task.get("created_at", now),
                    "updated_at": task.get("updated_at", now),
                    "finished_at": now,
                },
            )
            for item in source_documents:
                connection.execute(
                    text(
                        "INSERT INTO core.source_documents (source_document_id, dataset_id, source_mode, "
                        "source_layer, source_name, source_domain, source_url, normalized_source_url, "
                        "published_at, crawled_at, date_confidence, raw_hash, normalized_hash, content_hash, "
                        "raw_text, compliance_status, metadata, created_at, updated_at) VALUES ("
                        ":id, :dataset_id, 'static', 'technology', :source_name, :source_domain, "
                        ":source_url, :normalized_source_url, :published_at, :crawled_at, :date_confidence, "
                        ":content_hash, :normalized_hash, :content_hash, :raw_text, :compliance_status, "
                        "CAST(:metadata AS jsonb), :now, :now) ON CONFLICT (source_document_id) DO UPDATE SET "
                        "dataset_id = EXCLUDED.dataset_id, source_name = EXCLUDED.source_name, "
                        "normalized_source_url = EXCLUDED.normalized_source_url, "
                        "published_at = EXCLUDED.published_at, crawled_at = EXCLUDED.crawled_at, "
                        "normalized_hash = EXCLUDED.normalized_hash, content_hash = EXCLUDED.content_hash, "
                        "raw_text = EXCLUDED.raw_text, metadata = EXCLUDED.metadata, updated_at = EXCLUDED.updated_at"
                    ),
                    {
                        "id": item["source_document_id"],
                        "dataset_id": dataset_id,
                        "source_name": item["source_name"],
                        "source_domain": item["source_domain"],
                        "source_url": item["source_url"],
                        "normalized_source_url": item.get("normalized_source_url") or item["source_url"],
                        "published_at": item.get("published_at"),
                        "crawled_at": item["crawled_at"],
                        "date_confidence": item.get("date_confidence", "low"),
                        "content_hash": item["content_hash"],
                        "normalized_hash": item.get("normalized_hash") or item["content_hash"],
                        "raw_text": item["raw_text"],
                        "compliance_status": item.get("compliance_status", "public_api_collected"),
                        "metadata": json.dumps(item.get("metadata", {}), ensure_ascii=False),
                        "now": now,
                    },
                )

            cluster_by_document: dict[str, str] = {}
            for cluster in governance.get("clusters", []):
                cluster_id = str(cluster["cluster_id"])
                for record_id in cluster.get("record_ids", []):
                    cluster_by_document[str(record_id)] = cluster_id
                connection.execute(
                    text(
                        "INSERT INTO core.evidence_clusters (cluster_id, dataset_id, source_cluster_key, "
                        "primary_record_id, record_count, independent_source_count, independent_company_count, "
                        "independence_weight, status, metadata, created_at, updated_at) VALUES ("
                        ":cluster_id, :dataset_id, :source_cluster_key, NULL, :record_count, "
                        ":independent_source_count, 0, :independence_weight, 'active', "
                        "CAST(:metadata AS jsonb), :now, :now) ON CONFLICT (cluster_id) DO UPDATE SET "
                        "record_count = EXCLUDED.record_count, independent_source_count = EXCLUDED.independent_source_count, "
                        "independence_weight = EXCLUDED.independence_weight, metadata = EXCLUDED.metadata, "
                        "updated_at = EXCLUDED.updated_at"
                    ),
                    {
                        "cluster_id": cluster_id,
                        "dataset_id": dataset_id,
                        "source_cluster_key": cluster["source_cluster_key"],
                        "record_count": int(cluster["record_count"]),
                        "independent_source_count": int(cluster.get("independent_source_count", 1)),
                        "independence_weight": float(cluster.get("independence_weight", 1)),
                        "metadata": json.dumps(
                            {
                                "primary_source_document_id": cluster.get("primary_source_document_id"),
                                "record_ids": cluster.get("record_ids", []),
                                "source_domains": cluster.get("source_domains", []),
                                "detector_version": governance.get("detector_version"),
                            },
                            ensure_ascii=False,
                        ),
                        "now": now,
                    },
                )

            document_statuses = governance.get("document_statuses", {})
            for item in evidence_items:
                source_document_id = str(item["source_document_id"])
                connection.execute(
                    text(
                        "INSERT INTO core.evidence_items (evidence_id, evidence_cluster_id, source_document_id, source_type, "
                        "source_ref, source_name, company, observed_at, excerpt, stance, confidence, status, "
                        "metadata, created_at) VALUES (:id, :evidence_cluster_id, :source_document_id, 'other', :source_ref, "
                        ":source_name, NULL, :observed_at, :excerpt, :stance, :confidence, :status, "
                        "CAST(:metadata AS jsonb), :now) ON CONFLICT (evidence_id) DO UPDATE SET "
                        "evidence_cluster_id = EXCLUDED.evidence_cluster_id, source_document_id = EXCLUDED.source_document_id, "
                        "excerpt = EXCLUDED.excerpt, stance = EXCLUDED.stance, confidence = EXCLUDED.confidence, "
                        "status = EXCLUDED.status, metadata = EXCLUDED.metadata"
                    ),
                    {
                        "id": item["evidence_id"],
                        "evidence_cluster_id": cluster_by_document.get(source_document_id),
                        "source_document_id": source_document_id,
                        "source_ref": item["source_ref"],
                        "source_name": item["source_name"],
                        "observed_at": item["observed_at"],
                        "excerpt": item["excerpt"][:200],
                        "stance": item.get("stance", "support"),
                        "confidence": float(item.get("confidence", 0.5)),
                        "status": document_statuses.get(source_document_id, "active"),
                        "metadata": json.dumps(
                            {
                                **item.get("metadata", {}),
                                "duplicate_governance_status": document_statuses.get(source_document_id, "active"),
                            },
                            ensure_ascii=False,
                        ),
                        "now": now,
                    },
                )

            for source_document_id, cluster_id in cluster_by_document.items():
                connection.execute(
                    text(
                        "UPDATE core.evidence_items SET evidence_cluster_id = :cluster_id "
                        "WHERE source_document_id = :source_document_id"
                    ),
                    {
                        "cluster_id": cluster_id,
                        "source_document_id": source_document_id,
                    },
                )

            for relation in governance.get("relations", []):
                connection.execute(
                    text(
                        "INSERT INTO core.evidence_duplicate_relations (relation_id, dataset_id, "
                        "record_source_document_id, matched_source_document_id, primary_source_document_id, "
                        "relation_type, final_score, reason_code, independence_cluster_id, probable_direction, "
                        "detector_stage, detector_version, evidence, created_at, updated_at) VALUES ("
                        ":relation_id, :dataset_id, :record_id, :matched_record_id, :primary_record_id, "
                        ":relation_type, :final_score, :reason_code, :cluster_id, :probable_direction, "
                        ":detector_stage, :detector_version, CAST(:evidence AS jsonb), :now, :now) "
                        "ON CONFLICT (relation_id) DO UPDATE SET final_score = EXCLUDED.final_score, "
                        "reason_code = EXCLUDED.reason_code, independence_cluster_id = EXCLUDED.independence_cluster_id, "
                        "probable_direction = EXCLUDED.probable_direction, detector_stage = EXCLUDED.detector_stage, "
                        "detector_version = EXCLUDED.detector_version, evidence = EXCLUDED.evidence, "
                        "updated_at = EXCLUDED.updated_at"
                    ),
                    {
                        "relation_id": relation["relation_id"],
                        "dataset_id": dataset_id,
                        "record_id": relation["record_id"],
                        "matched_record_id": relation["matched_record_id"],
                        "primary_record_id": relation.get("primary_record_id"),
                        "relation_type": relation["relation_type"],
                        "final_score": relation.get("final_score"),
                        "reason_code": relation["reason_code"],
                        "cluster_id": relation.get("independence_cluster_id"),
                        "probable_direction": relation.get("probable_direction"),
                        "detector_stage": relation.get("detector_stage", "evidence_batch"),
                        "detector_version": relation.get("detector_version", "duplicate_v2"),
                        "evidence": json.dumps(relation.get("evidence", {}), ensure_ascii=False),
                        "now": now,
                    },
                )
        return storage_result


__all__ = ["EvidenceStorageRepository"]
