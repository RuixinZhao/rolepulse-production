from collections import Counter
from typing import Any


class GlobalDuplicateGovernancePlanner:
    """4.1.3C 周期性全局重复治理任务规划。"""

    def build_plan(
        self,
        records: list[dict[str, Any]] | None = None,
        duplicate_groups: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        records = records or []
        duplicate_groups = duplicate_groups or []
        status_counts = Counter(record.get("cleaning_status", "unknown") for record in records)
        stage_counts = Counter(
            group.get("detection_stage", "batch")
            for group in duplicate_groups
        )
        return {
            "stage": "4.1.3C_global_duplicate_governance",
            "mode": "scheduled_offline_job",
            "target_tables": [
                "core.normalized_jds",
                "core.duplicate_clusters",
                "core.duplicate_cluster_members",
                "core.evidence_clusters",
                "ops.ingestion_tasks",
            ],
            "trigger_policy": {
                "default_frequency": "daily",
                "recommended_window": "last_7_days_plus_open_duplicate_groups",
                "full_rescan": "weekly_or_before_final_demo_snapshot",
            },
            "candidate_windows": [
                "same normalized_source_url or source_job_key",
                "same normalized_hash or content_hash",
                "same source_cluster_key across different source_domain",
                "same normalized_company_name + normalized_title + normalized_city",
                "same history_key with multiple is_latest_version candidates",
            ],
            "actions": [
                "rebuild duplicate clusters across batches",
                "recalculate duplicate_cluster_members",
                "recompute evidence cluster independence weights",
                "repair is_latest_version by history_key and published_at",
                "write governance summary into cleaning report metadata",
            ],
            "preview_stats": {
                "record_count": len(records),
                "status_counts": dict(status_counts),
                "duplicate_group_count": len(duplicate_groups),
                "detection_stage_counts": dict(stage_counts),
            },
            "sql_templates": {
                "candidate_pairs": self.candidate_pairs_sql(),
                "latest_version_repair": self.latest_version_repair_sql(),
                "evidence_cluster_refresh": self.evidence_cluster_refresh_sql(),
            },
        }

    def candidate_pairs_sql(self) -> str:
        return (
            "SELECT a.record_id AS left_record_id, b.record_id AS right_record_id "
            "FROM core.normalized_jds a "
            "JOIN core.normalized_jds b ON a.record_id < b.record_id "
            "WHERE a.cleaning_status IN ('valid', 'expired') "
            "AND b.cleaning_status IN ('valid', 'expired') "
            "AND (a.normalized_source_url = b.normalized_source_url "
            "OR a.source_job_key = b.source_job_key "
            "OR a.normalized_hash = b.normalized_hash "
            "OR a.content_hash = b.content_hash "
            "OR a.source_cluster_key = b.source_cluster_key)"
        )

    def latest_version_repair_sql(self) -> str:
        return (
            "WITH ranked AS ("
            "SELECT record_id, history_key, "
            "row_number() OVER (PARTITION BY history_key "
            "ORDER BY published_at DESC NULLS LAST, crawled_at DESC NULLS LAST, updated_at DESC) AS rn "
            "FROM core.normalized_jds WHERE history_key IS NOT NULL"
            ") "
            "UPDATE core.normalized_jds jd "
            "SET is_latest_version = (ranked.rn = 1) "
            "FROM ranked WHERE ranked.record_id = jd.record_id"
        )

    def evidence_cluster_refresh_sql(self) -> str:
        return (
            "SELECT source_cluster_key, count(*) AS record_count, "
            "count(DISTINCT source_domain) AS independent_source_count, "
            "count(DISTINCT normalized_company_name) AS independent_company_count "
            "FROM core.normalized_jds "
            "WHERE source_cluster_key IS NOT NULL "
            "GROUP BY source_cluster_key"
        )
