import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from app.services.data_governance.provenance import REPORT, SNAPSHOT, get_batch, get_batch_execution, list_batches


class DataProvenanceTest(TestCase):
    def test_projects_only_auditable_batch_metadata(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            task_id = "llm_update_123456789abc"
            task_dir = root / task_id

            def write(relative: str, data: dict):
                path = task_dir / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps(data), encoding="utf-8")

            write(REPORT, {
                "task_id": task_id, "report_id": "clean_1", "created_at": "2026-08-29",
                "raw_count": 1, "valid_count": 1, "source_stats": [
                    {"source_name": "careers", "raw_count": 1, "valid_count": 1, "valid_rate": 1},
                ],
            })
            write(SNAPSHOT, {
                "source_task_id": task_id,
                "records": [{
                    "id": "jd_1", "freshness_status": "fresh", "source_name": "careers",
                    "source_url": "https://careers.example/jobs?id=123",
                    "raw_text": "excluded", "raw_payload": {"internal": "excluded"},
                }],
                "duplicate_groups": [
                    {"group_id": "dup_1", "detection_stage": "database_incremental", "record_ids": ["jd_1", "old"]},
                ],
            })
            raw = task_dir / "raw/careers_raw_jobs.txt"
            raw.parent.mkdir()
            raw.write_text(
                '===== JD 1 START =====\nmetadata_and_list_item_raw:\n{}\n'
                'detail_jd_text_raw:\nDeveloper\n===== JD 1 END =====\n'
                '===== CRAWL ISSUE 1 START =====\n{}\n===== CRAWL ISSUE 1 END =====\n',
                encoding="utf-8",
            )
            write("normalized/normalized_jds.json", {"retry_record_count": 0})
            write("governed/database_incremental_deduplicated_jds.json", {
                "source_task_id": task_id,
                "candidate_record_count": 0,
                "candidate_warning": "diagnostics intentionally private",
            })
            execution = get_batch_execution(task_id, root)
            self.assertEqual(execution, {"history_candidate_count": 0, "history_lookup_degraded": True})
            write("graph/role_v1.json", {})
            write("graph/job_knowledge_graph.json", {})

            self.assertEqual([batch["task_id"] for batch in list_batches(root)], [task_id])
            batch = get_batch(task_id, root)
            self.assertEqual(batch["records"][0]["record_id"], "jd_1")
            self.assertNotIn("raw_text", batch["records"][0])
            self.assertNotIn("raw_payload", batch["records"][0])
            self.assertEqual(batch["freshness_counts"], {"fresh": 1})
            self.assertEqual(batch["duplicate_stage_counts"], {"database_incremental": 1})
            self.assertEqual(batch["graph_artifact_count"], 1)
            self.assertEqual(batch["source_stats"][0]["domains"], ["careers.example"])
            self.assertEqual(batch["acquisition"]["raw_record_count"], 1)
            self.assertEqual(batch["acquisition"]["retry_recovered_count"], 0)
            self.assertIsNone(batch["acquisition"]["retry_failed_count"])
            self.assertFalse(batch["has_database_export"])
            self.assertIsNone(get_batch(f"../{task_id}", root))

            (task_dir / SNAPSHOT).unlink()
            self.assertFalse(get_batch(task_id, root)["records_available"])
            self.assertIsNone(get_batch(task_id, root)["duplicate_stage_counts"])
