from __future__ import annotations

from datetime import datetime, timezone
import json
import unittest

from pydantic import BaseModel

from app.domain.job_posting_graph import GraphWriteResult
from app.schemas.data_governance.job_posting import ScrapedJobPosting
from app.services.data_governance.graph_ingestion import (
    KnowledgeGraphIngestionService,
    build_job_posting_graph_batch,
)


def posting(**overrides):
    value = {
        "jd_id": "REMOTIVE-abc123",
        "title": "Senior Python Engineer",
        "company": "Example Robotics",
        "source": "Remotive",
        "city": "Remote",
        "salary": "$100k-$130k",
        "publish_date": "2026-07-20T10:00:00Z",
        "description": "Build reliable Python services.",
        "raw_text": "Build reliable Python services.",
        "url": "https://example.test/jobs/abc123",
    }
    value.update(overrides)
    return value


class RecordingRepository:
    def __init__(self) -> None:
        self.batches = []

    def store_batch(self, batch):
        self.batches.append(batch)
        return GraphWriteResult(
            batch_id=batch.batch_id,
            input_hash=batch.input_hash,
            record_count=batch.record_count,
            evidence_count=batch.evidence_count,
            job_count=batch.job_count,
            company_count=batch.company_count,
            source_count=batch.source_count,
            committed_at=datetime(2026, 7, 27, tzinfo=timezone.utc),
        )


class HistoricalJobPosting(BaseModel):
    jd_id: str
    title: str
    company: str
    source: str | None = None
    city: str | None = None
    salary: str | None = None
    publish_date: datetime | None = None
    description: str
    raw_text: str | None = None
    url: str | None = None


class ScrapedJobPostingTests(unittest.TestCase):
    def test_historical_ten_field_contract_and_extra_fields_are_preserved(self):
        model = ScrapedJobPosting.model_validate(posting(mocked=True))

        self.assertEqual(model.jd_id, "REMOTIVE-abc123")
        self.assertEqual(model.publish_date.year, 2026)
        self.assertEqual(model.model_extra, {"mocked": True})

        batch = build_job_posting_graph_batch(
            [model],
            batch_id="crawl_20260727",
            observed_at=datetime(2026, 7, 27, tzinfo=timezone.utc),
        )
        properties = batch.rows[0].evidence_properties
        payload = json.loads(properties["payload_json"])
        self.assertEqual(payload["mocked"], True)
        self.assertEqual(payload["raw_text"], "Build reliable Python services.")
        for field in (
            "jd_id",
            "title",
            "company",
            "source",
            "city",
            "salary",
            "publish_date",
            "description",
            "raw_text",
            "url",
        ):
            self.assertIn(field, properties)

    def test_aliases_remain_compatible_with_renamed_crawler_fields(self):
        model = ScrapedJobPosting.model_validate(
            {
                "source_id": "source-1",
                "job_title": "Data Engineer",
                "company_name": "Example Data",
                "source_platform": "ExampleBoard",
                "published_at": "2026-07-20T10:00:00Z",
                "content": "Maintain data pipelines.",
                "source_url": "https://example.test/jobs/1",
            }
        )

        self.assertEqual(model.jd_id, "source-1")
        self.assertEqual(model.title, "Data Engineer")
        self.assertEqual(model.description, "Maintain data pipelines.")
        self.assertIsNone(model.raw_text)

    def test_historical_empty_values_are_preserved_without_blank_entities(self):
        batch = build_job_posting_graph_batch(
            [
                posting(
                    title="",
                    company="",
                    source="",
                    city="",
                    salary="",
                    description="",
                    raw_text="",
                    url="",
                )
            ],
            batch_id="crawl_empty_values",
        )

        row = batch.rows[0]
        payload = json.loads(row.evidence_properties["payload_json"])
        for field in (
            "title",
            "company",
            "source",
            "city",
            "salary",
            "description",
            "raw_text",
            "url",
        ):
            self.assertEqual(payload[field], "")
        self.assertEqual(row.evidence_properties["raw_text"], "")
        self.assertEqual(batch.job_count, 0)
        self.assertEqual(batch.company_count, 0)
        self.assertEqual(batch.source_count, 0)
        self.assertIsNone(row.job_row())
        self.assertIsNone(row.company_row())
        self.assertIsNone(row.source_row())

    def test_raw_text_none_is_not_replaced_by_description(self):
        batch = build_job_posting_graph_batch(
            [posting(raw_text=None)],
            batch_id="crawl_null_raw_text",
        )

        properties = batch.rows[0].evidence_properties
        payload = json.loads(properties["payload_json"])
        self.assertIsNone(payload["raw_text"])
        self.assertNotIn("raw_text", properties)

    def test_historical_pydantic_jobposting_can_be_passed_directly(self):
        historical = HistoricalJobPosting.model_validate(posting())

        batch = build_job_posting_graph_batch(
            [historical],
            batch_id="crawl_historical_model",
        )

        self.assertEqual(batch.record_count, 1)
        self.assertEqual(batch.rows[0].evidence_properties["jd_id"], historical.jd_id)


class GraphBatchBuilderTests(unittest.TestCase):
    def test_input_order_does_not_change_batch_identity(self):
        first = posting()
        second = posting(
            jd_id="ARBEITNOW-def456",
            source="Arbeitnow",
            url="https://example.test/jobs/def456",
        )

        left = build_job_posting_graph_batch(
            [first, second],
            batch_id="crawl_order",
        )
        right = build_job_posting_graph_batch(
            [second, first],
            batch_id="crawl_order",
        )

        self.assertEqual(left.input_hash, right.input_hash)
        self.assertEqual(left.batch_id, right.batch_id)
        self.assertEqual(
            [row.evidence_id for row in left.rows],
            [row.evidence_id for row in right.rows],
        )

    def test_duplicate_input_is_one_evidence_with_an_occurrence_count(self):
        batch = build_job_posting_graph_batch(
            [posting(), posting()],
            batch_id="crawl_duplicates",
        )

        self.assertEqual(batch.record_count, 2)
        self.assertEqual(batch.evidence_count, 1)
        self.assertEqual(batch.rows[0].occurrence_count, 2)
        self.assertEqual(len(batch.rows[0].crawler_payloads_json), 2)

    def test_content_change_creates_new_evidence_without_changing_entities(self):
        old_batch = build_job_posting_graph_batch(
            [posting()],
            batch_id="crawl_old",
        )
        new_batch = build_job_posting_graph_batch(
            [posting(description="Build reliable Python and Go services.")],
            batch_id="crawl_new",
        )

        old_row = old_batch.rows[0]
        new_row = new_batch.rows[0]
        self.assertNotEqual(old_row.evidence_id, new_row.evidence_id)
        self.assertEqual(old_row.job_id, new_row.job_id)
        self.assertEqual(old_row.company_id, new_row.company_id)
        self.assertEqual(
            old_row.evidence_properties["posting_key"],
            new_row.evidence_properties["posting_key"],
        )

    def test_same_title_and_company_from_two_sources_remain_independent_evidence(self):
        batch = build_job_posting_graph_batch(
            [
                posting(),
                posting(
                    jd_id="ARBEITNOW-abc123",
                    source="Arbeitnow",
                    url="https://arbeitnow.example/jobs/abc123",
                ),
            ],
            batch_id="crawl_sources",
        )

        self.assertEqual(batch.evidence_count, 2)
        self.assertEqual(batch.job_count, 1)
        self.assertEqual(batch.company_count, 1)
        self.assertEqual(batch.source_count, 2)

    def test_missing_source_does_not_create_an_unknown_source(self):
        batch = build_job_posting_graph_batch(
            [posting(source=None)],
            batch_id="crawl_missing_source",
        )

        self.assertEqual(batch.source_count, 0)
        self.assertIsNone(batch.rows[0].source_row())

    def test_service_writes_one_batch_without_schema_ddl(self):
        repository = RecordingRepository()
        service = KnowledgeGraphIngestionService(repository)

        result = service.ingest(
            [posting()],
            batch_id="crawl_20260727",
            observed_at=datetime(2026, 7, 27, tzinfo=timezone.utc),
            crawler_version="c682aba",
        )

        self.assertEqual(len(repository.batches), 1)
        self.assertEqual(result.batch_id, "crawl_20260727")
        self.assertEqual(repository.batches[0].crawler_version, "c682aba")

    def test_empty_batch_is_rejected_before_database_work(self):
        repository = RecordingRepository()
        service = KnowledgeGraphIngestionService(repository)

        with self.assertRaisesRegex(ValueError, "at least one"):
            service.ingest([], batch_id="crawl_empty")

        self.assertEqual(repository.batches, [])

    def test_publish_date_is_normalized_to_utc_before_hashing(self):
        utc_batch = build_job_posting_graph_batch(
            [posting(publish_date="2026-01-01T00:00:00Z")],
            batch_id="crawl_utc",
        )
        offset_batch = build_job_posting_graph_batch(
            [posting(publish_date="2026-01-01T08:00:00+08:00")],
            batch_id="crawl_offset",
        )
        mixed_batch = build_job_posting_graph_batch(
            [
                posting(publish_date="2026-01-01T00:00:00Z"),
                posting(publish_date="2026-01-01T08:00:00+08:00"),
            ],
            batch_id="crawl_mixed_offsets",
        )

        self.assertEqual(
            utc_batch.rows[0].evidence_id,
            offset_batch.rows[0].evidence_id,
        )
        self.assertEqual(mixed_batch.evidence_count, 1)
        self.assertEqual(mixed_batch.rows[0].occurrence_count, 2)
        self.assertEqual(len(mixed_batch.rows[0].crawler_payloads_json), 2)
        payload = json.loads(offset_batch.rows[0].evidence_properties["payload_json"])
        self.assertEqual(payload["publish_date"], "2026-01-01T00:00:00Z")
        self.assertEqual(
            offset_batch.rows[0].evidence_properties["publish_date_utc"],
            datetime(2026, 1, 1, tzinfo=timezone.utc),
        )
        self.assertNotIn(
            "publish_date_local",
            offset_batch.rows[0].evidence_properties,
        )
        crawler_payload = json.loads(
            offset_batch.rows[0].crawler_payloads_json[0]
        )
        self.assertEqual(
            crawler_payload["publish_date"],
            "2026-01-01T08:00:00+08:00",
        )

    def test_naive_publish_date_is_preserved_and_not_treated_as_utc(self):
        naive_batch = build_job_posting_graph_batch(
            [posting(publish_date="2026-01-01T08:00:00")],
            batch_id="crawl_naive",
        )
        utc_batch = build_job_posting_graph_batch(
            [posting(publish_date="2026-01-01T08:00:00Z")],
            batch_id="crawl_aware",
        )

        row = naive_batch.rows[0]
        payload = json.loads(row.evidence_properties["payload_json"])
        crawler_payload = json.loads(row.crawler_payloads_json[0])
        self.assertEqual(payload["publish_date"], "2026-01-01T08:00:00")
        self.assertEqual(crawler_payload["publish_date"], "2026-01-01T08:00:00")
        self.assertEqual(
            row.evidence_properties["publish_date_local"],
            datetime(2026, 1, 1, 8),
        )
        self.assertNotIn("publish_date_utc", row.evidence_properties)
        self.assertNotEqual(row.evidence_id, utc_batch.rows[0].evidence_id)

    def test_blank_jd_id_uses_url_then_payload_as_identity_fallback(self):
        same_url_old = build_job_posting_graph_batch(
            [posting(jd_id="", description="Old", url="https://example.test/fallback")],
            batch_id="crawl_blank_id_old",
        )
        same_url_new = build_job_posting_graph_batch(
            [posting(jd_id="", description="New", url="https://example.test/fallback")],
            batch_id="crawl_blank_id_new",
        )
        no_url_old = build_job_posting_graph_batch(
            [posting(jd_id="", description="Old", url="")],
            batch_id="crawl_blank_id_no_url_old",
        )
        no_url_new = build_job_posting_graph_batch(
            [posting(jd_id="", description="New", url="")],
            batch_id="crawl_blank_id_no_url_new",
        )

        self.assertEqual(
            same_url_old.rows[0].evidence_properties["posting_key"],
            same_url_new.rows[0].evidence_properties["posting_key"],
        )
        self.assertNotEqual(
            no_url_old.rows[0].evidence_properties["posting_key"],
            no_url_new.rows[0].evidence_properties["posting_key"],
        )

    def test_batch_id_is_required_and_must_not_be_blank(self):
        with self.assertRaisesRegex(ValueError, "must not be blank"):
            build_job_posting_graph_batch([posting()], batch_id="  ")

    def test_observed_at_requires_an_explicit_timezone(self):
        with self.assertRaisesRegex(ValueError, "include a timezone"):
            build_job_posting_graph_batch(
                [posting()],
                batch_id="crawl_naive_observation",
                observed_at=datetime(2026, 7, 27),
            )


if __name__ == "__main__":
    unittest.main()
