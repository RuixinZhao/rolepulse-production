"""Transactional Neo4j projection for schema-v2 job knowledge graphs."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from neo4j import Driver, ManagedTransaction

from app.domain.job_knowledge_graph import (
    KnowledgeGraphConflictError,
    KnowledgeGraphWriteResult,
    PreparedJobKnowledgeGraph,
)


SCHEMA_QUERIES = (
    """
    CREATE CONSTRAINT jobgraph_v2_graph_id_unique IF NOT EXISTS
    FOR (node:JobKnowledgeGraph) REQUIRE node.graph_id IS UNIQUE
    """,
    """
    CREATE CONSTRAINT jobgraph_v2_role_key_unique IF NOT EXISTS
    FOR (node:Role) REQUIRE node.key IS UNIQUE
    """,
    """
    CREATE CONSTRAINT jobgraph_v2_responsibility_key_unique IF NOT EXISTS
    FOR (node:Responsibility) REQUIRE node.key IS UNIQUE
    """,
    """
    CREATE CONSTRAINT jobgraph_v2_skill_key_unique IF NOT EXISTS
    FOR (node:Skill) REQUIRE node.key IS UNIQUE
    """,
    """
    CREATE CONSTRAINT jobgraph_v2_evidence_key_unique IF NOT EXISTS
    FOR (node:KGEvidence) REQUIRE node.key IS UNIQUE
    """,
    """
    CREATE CONSTRAINT jobgraph_v2_role_reference_id_unique IF NOT EXISTS
    FOR (node:RoleReference) REQUIRE node.id IS UNIQUE
    """,
    """
    CREATE INDEX jobgraph_v2_evidence_source_ref IF NOT EXISTS
    FOR (node:KGEvidence) ON (node.source_ref)
    """,
)


UPSERT_GRAPH_QUERY = """
MERGE (graph:JobKnowledgeGraph {graph_id: $graph_id})
ON CREATE SET
  graph += $properties,
  graph.imported_at = $imported_at
ON MATCH SET
  graph.imported_at = coalesce(graph.imported_at, $imported_at)
RETURN graph.content_hash AS content_hash, graph.imported_at AS imported_at
"""


UPSERT_ROLE_QUERY = """
MATCH (graph:JobKnowledgeGraph {graph_id: $graph_id})
MERGE (role:Role {key: $row.key})
SET role += $row
MERGE (graph)-[:HAS_ROLE]->(role)
"""


UPSERT_RESPONSIBILITIES_QUERY = """
UNWIND $rows AS row
MATCH (graph:JobKnowledgeGraph {graph_id: $graph_id})
MATCH (role:Role {key: $role_key})
MERGE (responsibility:Responsibility {key: row.key})
SET responsibility += row
MERGE (graph)-[:HAS_RESPONSIBILITY]->(responsibility)
MERGE (role)-[:HAS_RESPONSIBILITY]->(responsibility)
"""


UPSERT_SKILLS_QUERY = """
UNWIND $rows AS row
MATCH (graph:JobKnowledgeGraph {graph_id: $graph_id})
MERGE (skill:Skill {key: row.key})
SET skill += row
MERGE (graph)-[:HAS_SKILL]->(skill)
"""


UPSERT_EVIDENCES_QUERY = """
UNWIND $rows AS row
MATCH (graph:JobKnowledgeGraph {graph_id: $graph_id})
MERGE (evidence:KGEvidence {key: row.key})
SET evidence += row
MERGE (graph)-[:HAS_EVIDENCE]->(evidence)
"""


UPSERT_REQUIREMENTS_QUERY = """
UNWIND $rows AS row
MATCH (role:Role {key: row.role_key})
MATCH (skill:Skill {key: row.skill_key})
MERGE (role)-[relation:REQUIRES {key: row.key}]->(skill)
SET relation.graph_id = row.graph_id,
    relation.id = row.id,
    relation.role_id = row.role_id,
    relation.skill_id = row.skill_id,
    relation.required_level = row.required_level,
    relation.requirement_type = row.requirement_type,
    relation.weight = row.weight,
    relation.evidence_ids = row.evidence_ids
"""


UPSERT_PREREQUISITES_QUERY = """
UNWIND $rows AS row
MATCH (from_skill:Skill {key: row.from_skill_key})
MATCH (to_skill:Skill {key: row.to_skill_key})
MERGE (from_skill)-[relation:PREREQUISITE_FOR {key: row.key}]->(to_skill)
SET relation.graph_id = row.graph_id,
    relation.id = row.id,
    relation.from_skill_id = row.from_skill_id,
    relation.to_skill_id = row.to_skill_id,
    relation.evidence_ids = row.evidence_ids
"""


UPSERT_RESPONSIBILITY_SKILLS_QUERY = """
UNWIND $rows AS row
MATCH (responsibility:Responsibility {key: row.responsibility_key})
MATCH (skill:Skill {key: row.skill_key})
MERGE (responsibility)-[relation:USES_SKILL {key: row.key}]->(skill)
SET relation.graph_id = row.graph_id,
    relation.id = row.id,
    relation.responsibility_id = row.responsibility_id,
    relation.skill_id = row.skill_id
"""


UPSERT_RELATED_ROLES_QUERY = """
UNWIND $rows AS row
MATCH (role:Role {key: row.from_role_key})
MERGE (target:RoleReference {id: row.to_role_id})
SET target.type = 'role_reference'
MERGE (role)-[relation:RELATED_ROLE {key: row.key}]->(target)
SET relation.graph_id = row.graph_id,
    relation.id = row.id,
    relation.from_role_id = row.from_role_id,
    relation.to_role_id = row.to_role_id,
    relation.relation_type = row.relation_type,
    relation.similarity = row.similarity,
    relation.note = row.note,
    relation.evidence_ids = row.evidence_ids
"""


LINK_PREVIOUS_VERSION_QUERY = """
MATCH (graph:JobKnowledgeGraph {graph_id: $graph_id})
MATCH (previous:JobKnowledgeGraph {graph_id: $based_on})
MERGE (graph)-[:BASED_ON]->(previous)
RETURN previous.graph_id AS based_on
"""

GET_GRAPH_PAYLOAD_QUERY = """
MATCH (graph:JobKnowledgeGraph {graph_id: $graph_id})
RETURN graph.payload_json AS payload_json
"""


def _consume(
    transaction: ManagedTransaction,
    query: str,
    **parameters: Any,
) -> None:
    transaction.run(query, **parameters).consume()


def _as_datetime(value: Any) -> datetime:
    if hasattr(value, "to_native"):
        value = value.to_native()
    if isinstance(value, datetime):
        return value
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))


class Neo4jKnowledgeGraphRepository:
    """Store one immutable graph version in one retryable write transaction."""

    def __init__(self, driver: Driver, database: str = "neo4j", *, allow_missing_history: bool = False) -> None:
        if not database.strip():
            raise ValueError("Neo4j database must not be blank")
        self._driver = driver
        self._database = database
        self._allow_missing_history = allow_missing_history

    def ensure_schema(self) -> None:
        """Create the constraints and index required by the v2 projection."""

        for query in SCHEMA_QUERIES:
            self._driver.execute_query(query, database_=self._database)

    def store_graph(
        self,
        graph: PreparedJobKnowledgeGraph,
    ) -> KnowledgeGraphWriteResult:
        requested_import_time = datetime.now(timezone.utc)
        with self._driver.session(database=self._database) as session:
            stored_import_time = session.execute_write(
                self._store_graph_transaction,
                graph,
                requested_import_time,
                self._allow_missing_history,
            )

        return KnowledgeGraphWriteResult(
            graph_id=graph.graph_id,
            content_hash=graph.content_hash,
            content_version=graph.content_version,
            role_count=graph.role_count,
            responsibility_count=graph.responsibility_count,
            skill_count=graph.skill_count,
            evidence_count=graph.evidence_count,
            requirement_count=graph.requirement_count,
            prerequisite_count=graph.prerequisite_count,
            responsibility_skill_count=graph.responsibility_skill_count,
            related_role_count=graph.related_role_count,
            committed_at=_as_datetime(stored_import_time),
            warnings=graph.warnings,
        )

    def get_payload_json(self, graph_id: str) -> str | None:
        """Read the lossless v2.0 document stored on the graph root."""

        with self._driver.session(database=self._database) as session:
            return session.execute_read(self._get_payload_transaction, graph_id)

    @staticmethod
    def _get_payload_transaction(
        transaction: ManagedTransaction,
        graph_id: str,
    ) -> str | None:
        record = transaction.run(
            GET_GRAPH_PAYLOAD_QUERY,
            graph_id=graph_id,
        ).single()
        if record is None:
            return None
        payload_json = record["payload_json"]
        if not isinstance(payload_json, str) or not payload_json:
            raise RuntimeError(
                f"knowledge graph {graph_id!r} has no valid payload_json"
            )
        return payload_json

    @staticmethod
    def _store_graph_transaction(
        transaction: ManagedTransaction,
        graph: PreparedJobKnowledgeGraph,
        imported_at: datetime,
        allow_missing_history: bool = False,
    ) -> Any:
        root = transaction.run(
            UPSERT_GRAPH_QUERY,
            graph_id=graph.graph_id,
            properties=graph.graph_properties,
            imported_at=imported_at,
        ).single()
        if root is None:
            raise RuntimeError("Neo4j did not return the knowledge graph root")
        if root["content_hash"] != graph.content_hash:
            stored_json = Neo4jKnowledgeGraphRepository._get_payload_transaction(transaction, graph.graph_id)
            old = json.loads(stored_json) if stored_json else {}
            incoming = json.loads(graph.payload_json)
            promotable = old.get("version_meta", {}).get("status") == "draft" and incoming["version_meta"]["status"] == "published"
            if promotable:
                old["version_meta"]["status"] = "published"
            if not promotable or old != incoming:
                raise KnowledgeGraphConflictError(
                    f"graph_id {graph.graph_id!r} is already bound to different content"
                )
            # The root MERGE above holds the write lock. Only a status-only
            # draft -> published transition is allowed; all content stays immutable.
            _consume(transaction, """
                MATCH (graph:JobKnowledgeGraph {graph_id: $graph_id})
                SET graph += $properties
                """, graph_id=graph.graph_id, properties=graph.graph_properties)

        _consume(
            transaction,
            UPSERT_ROLE_QUERY,
            graph_id=graph.graph_id,
            row=graph.role,
        )
        _consume(
            transaction,
            UPSERT_RESPONSIBILITIES_QUERY,
            graph_id=graph.graph_id,
            role_key=graph.role["key"],
            rows=list(graph.responsibilities),
        )
        _consume(
            transaction,
            UPSERT_SKILLS_QUERY,
            graph_id=graph.graph_id,
            rows=list(graph.skills),
        )
        _consume(
            transaction,
            UPSERT_EVIDENCES_QUERY,
            graph_id=graph.graph_id,
            rows=list(graph.evidences),
        )
        _consume(
            transaction,
            UPSERT_REQUIREMENTS_QUERY,
            rows=list(graph.requirements),
        )
        _consume(
            transaction,
            UPSERT_PREREQUISITES_QUERY,
            rows=list(graph.prerequisites),
        )
        _consume(
            transaction,
            UPSERT_RESPONSIBILITY_SKILLS_QUERY,
            rows=list(graph.responsibility_skills),
        )
        _consume(
            transaction,
            UPSERT_RELATED_ROLES_QUERY,
            rows=list(graph.related_roles),
        )
        history_pending = False
        based_on = graph.graph_properties.get("based_on")
        if based_on is not None:
            previous = transaction.run(
                LINK_PREVIOUS_VERSION_QUERY,
                graph_id=graph.graph_id,
                based_on=based_on,
            ).single()
            history_pending = previous is None
            if history_pending and not allow_missing_history:
                raise KnowledgeGraphConflictError(
                    f"based_on graph {based_on!r} must be imported before "
                    f"{graph.graph_id!r}"
                )
        # File-backed projections may lack an old archive. Preserve the exact
        # based_on ID and mark the missing link; never invent a previous document.
        _consume(transaction, """
            MATCH (graph:JobKnowledgeGraph {graph_id: $graph_id})
            SET graph.history_link_pending = $pending
            """, graph_id=graph.graph_id, pending=history_pending)
        _consume(transaction, """
            MATCH (previous:JobKnowledgeGraph {graph_id: $graph_id})
            MATCH (next:JobKnowledgeGraph) WHERE next.based_on = $graph_id
            MERGE (next)-[:BASED_ON]->(previous)
            SET next.history_link_pending = false
            """, graph_id=graph.graph_id)
        return root["imported_at"]
