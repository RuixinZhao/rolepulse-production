from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
import unittest

from app.domain.job_knowledge_graph import KnowledgeGraphConflictError
from app.repositories.data_governance.neo4j_knowledge_graph import (
    SCHEMA_QUERIES,
    Neo4jKnowledgeGraphRepository,
)
from app.services.data_governance.knowledge_graph_import import (
    prepare_knowledge_graph,
)


def graph_document() -> dict:
    return {
        "schema_version": "2.0",
        "graph_id": "backend_engineer_v1",
        "version_meta": {
            "content_version": 1,
            "based_on": None,
            "status": "published",
            "created_at": "2026-07-24",
            "effective_from": "2026-07-24",
            "change_summary": [],
        },
        "role": {
            "id": "role_backend_engineer",
            "type": "role",
            "name": "后端工程师",
            "definition": "负责服务端应用与 API 的设计、开发和维护。",
            "experience_years_min": 1,
            "experience_years_max": 3,
            "education_min": "bachelor",
            "industries": ["互联网"],
        },
        "responsibilities": [
            {
                "id": "resp_api_development",
                "type": "responsibility",
                "name": "设计与实现后端 API",
                "description": "负责接口设计、开发、联调和文档维护。",
                "evidence_ids": ["ev_000001"],
            }
        ],
        "skills": [
            {
                "id": "skill_python",
                "type": "skill",
                "name": "Python",
                "aliases": ["Python3"],
                "category": "programming_language",
            },
            {
                "id": "skill_fastapi",
                "type": "skill",
                "name": "FastAPI",
                "aliases": [],
                "category": "framework",
            },
        ],
        "requirements": [
            {
                "id": "req_backend_engineer_python",
                "role_id": "role_backend_engineer",
                "skill_id": "skill_python",
                "required_level": 3,
                "requirement_type": "required",
                "weight": 1.0,
                "evidence_ids": ["ev_000001"],
            }
        ],
        "prerequisites": [
            {
                "id": "pre_python_fastapi",
                "from_skill_id": "skill_python",
                "to_skill_id": "skill_fastapi",
                "evidence_ids": [],
            }
        ],
        "responsibility_skills": [
            {
                "id": "rs_api_development_python",
                "responsibility_id": "resp_api_development",
                "skill_id": "skill_python",
            }
        ],
        "related_roles": [
            {
                "id": "rel_backend_engineer_platform_engineer",
                "from_role_id": "role_backend_engineer",
                "to_role_id": "role_platform_engineer",
                "relation_type": "similar_to",
                "similarity": 0.72,
                "note": "技能栈高度重叠。",
                "evidence_ids": [],
            }
        ],
        "evidences": [
            {
                "id": "ev_000001",
                "source_type": "jd",
                "source_ref": "jd_2026_001873",
                "company": "某云服务企业",
                "observed_at": "2026-06-30",
                "stance": "support",
                "excerpt": "熟练掌握 Python，具备后端接口开发经验。",
                "confidence": 0.9,
            }
        ],
        "emerging_metrics": None,
    }


class FakeResult:
    def __init__(self, record=None) -> None:
        self.record = record
        self.consumed = False

    def single(self):
        return self.record

    def consume(self):
        self.consumed = True
        return None


class FakeTransaction:
    def __init__(
        self,
        *,
        existing_hash: str | None = None,
        imported_at: datetime | None = None,
        base_exists: bool = True,
        stored_payload: str | None = None,
    ) -> None:
        self.existing_hash = existing_hash
        self.imported_at = imported_at
        self.base_exists = base_exists
        self.stored_payload = stored_payload
        self.calls = []

    def run(self, query, **parameters):
        self.calls.append((query, parameters))
        if "RETURN graph.content_hash AS content_hash" in query:
            return FakeResult(
                {
                    "content_hash": (
                        self.existing_hash
                        if self.existing_hash is not None
                        else parameters["properties"]["content_hash"]
                    ),
                    "imported_at": self.imported_at or parameters["imported_at"],
                }
            )
        if "RETURN previous.graph_id AS based_on" in query:
            return FakeResult(
                {"based_on": parameters["based_on"]}
                if self.base_exists
                else None
            )
        if "RETURN graph.payload_json AS payload_json" in query:
            return FakeResult(
                {"payload_json": self.stored_payload}
                if self.stored_payload is not None
                else None
            )
        return FakeResult()


class FakeSession:
    def __init__(self, transaction: FakeTransaction) -> None:
        self.transaction = transaction
        self.execute_write_calls = 0
        self.execute_read_calls = 0

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return None

    def execute_write(self, callback, *args):
        self.execute_write_calls += 1
        return callback(self.transaction, *args)

    def execute_read(self, callback, *args):
        self.execute_read_calls += 1
        return callback(self.transaction, *args)


class FakeDriver:
    def __init__(
        self,
        *,
        existing_hash: str | None = None,
        imported_at: datetime | None = None,
        base_exists: bool = True,
        stored_payload: str | None = None,
    ) -> None:
        self.transaction = FakeTransaction(
            existing_hash=existing_hash,
            imported_at=imported_at,
            base_exists=base_exists,
            stored_payload=stored_payload,
        )
        self.session_instance = FakeSession(self.transaction)
        self.requested_database = None
        self.schema_calls = []

    def session(self, *, database):
        self.requested_database = database
        return self.session_instance

    def execute_query(self, query, **parameters):
        self.schema_calls.append((query, parameters))
        return None


class KnowledgeGraphPreparationTests(unittest.TestCase):
    def test_payload_is_canonical_lossless_and_snapshot_keys_are_versioned(self):
        document = graph_document()

        prepared = prepare_knowledge_graph(document)

        self.assertEqual(json.loads(prepared.payload_json), document)
        self.assertEqual(
            prepared.content_hash,
            hashlib.sha256(prepared.payload_json.encode("utf-8")).hexdigest(),
        )
        self.assertEqual(
            prepared.role["key"],
            "backend_engineer_v1:role_backend_engineer",
        )
        self.assertEqual(
            prepared.evidences[0]["key"],
            "backend_engineer_v1:ev_000001",
        )
        self.assertEqual(
            prepared.requirements[0]["skill_key"],
            "backend_engineer_v1:skill_python",
        )
        self.assertEqual(prepared.graph_properties["emerging_metrics_json"], "null")

        next_version = deepcopy(document)
        next_version["graph_id"] = "backend_engineer_v2"
        next_version["version_meta"]["content_version"] = 2
        next_version["version_meta"]["based_on"] = "backend_engineer_v1"
        next_version["version_meta"]["created_at"] = "2026-07-25"
        next_version["version_meta"]["effective_from"] = "2026-08-01"
        prepared_next = prepare_knowledge_graph(next_version)

        self.assertNotEqual(prepared.role["key"], prepared_next.role["key"])
        self.assertNotEqual(
            prepared.skills[0]["key"],
            prepared_next.skills[0]["key"],
        )

    def test_object_key_order_does_not_change_content_hash(self):
        document = graph_document()
        reordered = dict(reversed(list(document.items())))

        self.assertEqual(
            prepare_knowledge_graph(document).content_hash,
            prepare_knowledge_graph(reordered).content_hash,
        )


class Neo4jKnowledgeGraphRepositoryTests(unittest.TestCase):
    def test_schema_uses_version_keys_and_does_not_reuse_raw_evidence_label(self):
        driver = FakeDriver()
        repository = Neo4jKnowledgeGraphRepository(driver, "jobs")

        repository.ensure_schema()
        repository.ensure_schema()

        self.assertEqual(len(driver.schema_calls), len(SCHEMA_QUERIES) * 2)
        schema_text = "\n".join(query for query, _ in driver.schema_calls)
        self.assertIn("node:KGEvidence", schema_text)
        self.assertIn("node.key IS UNIQUE", schema_text)
        self.assertNotIn("node:Evidence", schema_text)
        self.assertTrue(
            all(
                parameters["database_"] == "jobs"
                for _, parameters in driver.schema_calls
            )
        )

    def test_complete_graph_is_projected_in_one_managed_transaction(self):
        prepared = prepare_knowledge_graph(graph_document())
        driver = FakeDriver()
        repository = Neo4jKnowledgeGraphRepository(driver, "jobs")

        result = repository.store_graph(prepared)

        self.assertEqual(driver.requested_database, "jobs")
        self.assertEqual(driver.session_instance.execute_write_calls, 1)
        self.assertEqual(result.graph_id, "backend_engineer_v1")
        self.assertEqual(result.role_count, 1)
        self.assertEqual(result.responsibility_count, 1)
        self.assertEqual(result.skill_count, 2)
        self.assertEqual(result.evidence_count, 1)
        query_text = "\n".join(query for query, _ in driver.transaction.calls)
        self.assertIn(":JobKnowledgeGraph", query_text)
        self.assertIn(":Role", query_text)
        self.assertIn(":Responsibility", query_text)
        self.assertIn(":Skill", query_text)
        self.assertIn(":KGEvidence", query_text)
        self.assertIn(
            "(role)-[:HAS_RESPONSIBILITY]->(responsibility)",
            query_text,
        )
        self.assertIn(":REQUIRES", query_text)
        self.assertIn(":PREREQUISITE_FOR", query_text)
        self.assertIn(":USES_SKILL", query_text)
        self.assertIn(":RELATED_ROLE", query_text)
        self.assertNotIn(":Evidence", query_text)

        root_parameters = driver.transaction.calls[0][1]
        self.assertEqual(
            root_parameters["properties"]["payload_json"],
            prepared.payload_json,
        )
        requirement_parameters = next(
            parameters
            for query, parameters in driver.transaction.calls
            if ":REQUIRES" in query
        )
        self.assertEqual(
            requirement_parameters["rows"][0]["evidence_ids"],
            ["ev_000001"],
        )
        responsibility_parameters = next(
            parameters
            for query, parameters in driver.transaction.calls
            if "(role)-[:HAS_RESPONSIBILITY]->(responsibility)" in query
        )
        self.assertEqual(
            responsibility_parameters["role_key"],
            "backend_engineer_v1:role_backend_engineer",
        )

    def test_all_document_values_are_parameters_not_cypher_fragments(self):
        document = graph_document()
        malicious = "x'}) MATCH (n) DETACH DELETE n //"
        document["related_roles"][0]["note"] = malicious
        prepared = prepare_knowledge_graph(document)
        driver = FakeDriver()

        Neo4jKnowledgeGraphRepository(driver).store_graph(prepared)

        query_text = "\n".join(query for query, _ in driver.transaction.calls)
        self.assertNotIn(malicious, query_text)
        self.assertIn(malicious, repr(driver.transaction.calls))

    def test_same_graph_id_with_different_content_stops_before_projection(self):
        prepared = prepare_knowledge_graph(graph_document())
        driver = FakeDriver(existing_hash="different-content-hash")

        with self.assertRaises(KnowledgeGraphConflictError):
            Neo4jKnowledgeGraphRepository(driver).store_graph(prepared)

        self.assertEqual(driver.session_instance.execute_write_calls, 1)
        self.assertEqual(len(driver.transaction.calls), 2)
        self.assertIn("RETURN graph.payload_json", driver.transaction.calls[1][0])

    def test_same_graph_id_and_hash_is_an_idempotent_retry(self):
        prepared = prepare_knowledge_graph(graph_document())
        first_import_time = datetime(2026, 7, 28, tzinfo=timezone.utc)
        driver = FakeDriver(
            existing_hash=prepared.content_hash,
            imported_at=first_import_time,
        )

        result = Neo4jKnowledgeGraphRepository(driver).store_graph(prepared)

        self.assertEqual(result.committed_at, first_import_time)
        self.assertGreater(len(driver.transaction.calls), 1)
        self.assertEqual(
            driver.transaction.calls[0][1]["properties"]["content_hash"],
            prepared.content_hash,
        )

    def test_based_on_relation_is_only_attempted_for_later_versions(self):
        first = prepare_knowledge_graph(graph_document())
        first_driver = FakeDriver()
        Neo4jKnowledgeGraphRepository(first_driver).store_graph(first)
        first_queries = "\n".join(query for query, _ in first_driver.transaction.calls)
        self.assertNotIn("MERGE (graph)-[:BASED_ON]", first_queries)

        document = graph_document()
        document["graph_id"] = "backend_engineer_v2"
        document["version_meta"]["content_version"] = 2
        document["version_meta"]["based_on"] = "backend_engineer_v1"
        document["version_meta"]["created_at"] = "2026-07-25"
        document["version_meta"]["effective_from"] = "2026-08-01"
        second = prepare_knowledge_graph(document)
        second_driver = FakeDriver()
        Neo4jKnowledgeGraphRepository(second_driver).store_graph(second)
        second_queries = "\n".join(
            query for query, _ in second_driver.transaction.calls
        )
        self.assertIn("MERGE (graph)-[:BASED_ON]", second_queries)

    def test_later_version_requires_its_based_on_graph_to_exist(self):
        document = graph_document()
        document["graph_id"] = "backend_engineer_v2"
        document["version_meta"]["content_version"] = 2
        document["version_meta"]["based_on"] = "backend_engineer_v1"
        document["version_meta"]["created_at"] = "2026-07-25"
        document["version_meta"]["effective_from"] = "2026-08-01"
        prepared = prepare_knowledge_graph(document)
        driver = FakeDriver(base_exists=False)

        with self.assertRaisesRegex(
            KnowledgeGraphConflictError,
            "must be imported before",
        ):
            Neo4jKnowledgeGraphRepository(driver).store_graph(prepared)

        self.assertIn(
            ":BASED_ON",
            "\n".join(query for query, _ in driver.transaction.calls),
        )

    def test_reads_the_exact_payload_json_from_the_graph_root(self):
        prepared = prepare_knowledge_graph(graph_document())
        driver = FakeDriver(stored_payload=prepared.payload_json)

        payload_json = Neo4jKnowledgeGraphRepository(
            driver,
            "jobs",
        ).get_payload_json(prepared.graph_id)

        self.assertEqual(payload_json, prepared.payload_json)
        self.assertEqual(driver.session_instance.execute_read_calls, 1)
        self.assertEqual(
            driver.transaction.calls[-1][1],
            {"graph_id": prepared.graph_id},
        )

    def test_returns_none_when_the_graph_root_does_not_exist(self):
        driver = FakeDriver()

        payload_json = Neo4jKnowledgeGraphRepository(driver).get_payload_json(
            "missing_role_v1"
        )

        self.assertIsNone(payload_json)


if __name__ == "__main__":
    unittest.main()


def test_publish_promotes_only_status_without_overwriting_version_content():
    document = graph_document()
    published = prepare_knowledge_graph(document)
    document['version_meta']['status'] = 'draft'
    draft_graph = prepare_knowledge_graph(document)
    transaction = FakeTransaction(existing_hash=draft_graph.content_hash, stored_payload=draft_graph.payload_json)
    Neo4jKnowledgeGraphRepository._store_graph_transaction(transaction, published, datetime.now(timezone.utc))
    assert any('SET graph += $properties' in query and 'MERGE' not in query for query, _ in transaction.calls)


def test_publish_cannot_change_role_content_or_demote_existing_version():
    import pytest
    document = graph_document()
    published = prepare_knowledge_graph(document)
    document['version_meta']['status'] = 'draft'
    draft_graph = prepare_knowledge_graph(document)
    document['version_meta']['status'] = 'published'
    document['role']['definition'] = 'Different role content'
    changed = prepare_knowledge_graph(document)
    transaction = FakeTransaction(existing_hash=draft_graph.content_hash, stored_payload=draft_graph.payload_json)
    with pytest.raises(KnowledgeGraphConflictError):
        Neo4jKnowledgeGraphRepository._store_graph_transaction(transaction, changed, datetime.now(timezone.utc))
    transaction = FakeTransaction(existing_hash=published.content_hash, stored_payload=published.payload_json)
    with pytest.raises(KnowledgeGraphConflictError):
        Neo4jKnowledgeGraphRepository._store_graph_transaction(transaction, draft_graph, datetime.now(timezone.utc))


def test_file_mirror_marks_missing_history_without_inventing_a_previous_graph():
    document = graph_document()
    document['graph_id'] = 'backend_engineer_v2'
    document['version_meta'].update(content_version=2, based_on='backend_engineer_v1')
    graph = prepare_knowledge_graph(document)
    driver = FakeDriver(base_exists=False)
    result = Neo4jKnowledgeGraphRepository(driver, allow_missing_history=True).store_graph(graph)
    assert result.graph_id == 'backend_engineer_v2'
    pending = [params for query, params in driver.transaction.calls if 'SET graph.history_link_pending' in query]
    assert pending[0]['pending'] is True
    assert any('WHERE next.based_on = $graph_id' in query for query, _ in driver.transaction.calls)
    assert json.loads(graph.payload_json)['version_meta']['based_on'] == 'backend_engineer_v1'
