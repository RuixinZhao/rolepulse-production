import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from sqlalchemy import create_engine, text

from app.repositories.data_governance.governance_storage import GovernanceStorageRepository
from app.services.data_governance.provenance import REPORT, get_batch_storage_receipt
from app.services.data_governance.storage_receipt import record_storage_outcome, verify_storage


class StorageReceiptTest(TestCase):
    def test_readback_matches_ids_and_scopes_by_task_and_dataset(self):
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        with engine.begin() as connection:
            connection.exec_driver_sql("ATTACH DATABASE ':memory:' AS core")
            connection.exec_driver_sql("""
                CREATE TABLE core.normalized_jds (
                    record_id TEXT PRIMARY KEY, normalized_title TEXT, job_title TEXT,
                    cleaning_status TEXT, dataset_id TEXT, source_task_id TEXT
                )
            """)
            connection.execute(text("""
                INSERT INTO core.normalized_jds VALUES
                ('jd_1', 'Engineer', 'Raw 1', 'valid', 'dataset_1', 'task_1'),
                ('extra', NULL, 'Wrong', 'valid', 'dataset_1', 'task_1'),
                ('jd_2', NULL, 'Raw 2', 'valid', 'dataset_2', 'task_1'),
                ('old', NULL, 'Old', 'valid', 'dataset_1', 'task_2')
            """))
        repository = GovernanceStorageRepository("", engine=engine)
        expected = [{"record_id": "jd_1"}, {"record_id": "jd_2"}]
        receipt = verify_storage(repository, "task_1", "dataset_1", expected, include_samples=True)

        self.assertEqual(receipt["status"], "mismatch")
        self.assertEqual(receipt["stored_count"], 2)
        self.assertEqual(receipt["matched_count"], 1)
        self.assertEqual(receipt["samples"][0]["title"], "Engineer")
        self.assertEqual(receipt["matched_record_ids"], ["jd_1"])
        self.assertEqual(receipt["valid_stored_count"], 1)
        with engine.begin() as connection:
            connection.execute(text("DELETE FROM core.normalized_jds WHERE record_id = 'extra'"))
            connection.execute(text("UPDATE core.normalized_jds SET dataset_id = 'dataset_1' WHERE record_id = 'jd_2'"))
        confirmed = verify_storage(repository, "task_1", "dataset_1", expected)
        self.assertEqual(confirmed["status"], "verified")
        self.assertEqual(confirmed["matched_count"], 2)
        self.assertNotIn("samples", confirmed)
        self.assertNotIn("matched_record_ids", confirmed)
        empty = verify_storage(repository, "task_missing", "dataset_1", expected, include_samples=True)
        self.assertEqual(empty["status"], "not_found")
        self.assertEqual(empty["stored_count"], 0)
        self.assertEqual(empty["samples"], [])
        self.assertIsNotNone(empty["checked_at"])

    def test_file_only_outcome_survives_task_registry_restart(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            task_dir = root / "task_123456789abc"
            report = task_dir / REPORT
            report.parent.mkdir(parents=True)
            report.write_text(json.dumps({"task_id": task_dir.name}), encoding="utf-8")
            result = {"persist_to_db": False, "record_count": 5}
            record_storage_outcome(task_dir, result, None)
            self.assertEqual(get_batch_storage_receipt(task_dir.name, root), result["storage_receipt"])
            self.assertEqual(result["storage_receipt"]["status"], "file_only")
            self.assertEqual(result["storage_receipt"]["planned_count"], 0)
            self.assertIsNone(result["storage_receipt"]["stored_count"])
