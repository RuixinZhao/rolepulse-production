"""Mirror quickstart PostgreSQL graph rows into Neo4j.

The quickstart package stores the authoritative graph snapshot in PostgreSQL.
Neo4j is populated from `core.graph_nodes` and `core.graph_edges` after the
database and backend are healthy. The script is idempotent and can be rerun.
"""

from __future__ import annotations

import json
import os
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Iterable, TypeVar

import psycopg2
import psycopg2.extras
from neo4j import GraphDatabase


def clean(value: Any) -> Any:
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    return value


T = TypeVar("T")


def chunks(items: list[T], size: int = 500) -> Iterable[list[T]]:
    for index in range(0, len(items), size):
        yield items[index : index + size]


def main() -> None:
    database_url = os.environ["GOVERNANCE_STORAGE_DATABASE_URL"]
    neo4j_uri = os.environ.get("NEO4J_URI", "bolt://neo4j:7687")
    neo4j_user = os.environ.get("NEO4J_USER", "neo4j")
    neo4j_password = os.environ["NEO4J_PASSWORD"]
    neo4j_database = os.environ.get("NEO4J_DATABASE", "neo4j")

    with psycopg2.connect(database_url) as connection:
        with connection.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cursor:
            cursor.execute(
                """
                SELECT graph_id, node_id, node_type, name, status, confidence,
                       importance, properties, created_at
                FROM core.graph_nodes
                ORDER BY graph_id, node_id
                """
            )
            nodes = [dict(row) for row in cursor.fetchall()]
            cursor.execute(
                """
                SELECT graph_id, edge_id, source_node_id, target_node_id,
                       edge_type, confidence, importance, evidence_ids,
                       properties, created_at
                FROM core.graph_edges
                ORDER BY graph_id, edge_id
                """
            )
            edges = [dict(row) for row in cursor.fetchall()]

    node_rows = [
        {
            "key": f"{row['graph_id']}|{row['node_id']}",
            "graph_id": str(row["graph_id"]),
            "node_id": str(row["node_id"]),
            "node_type": str(row["node_type"]),
            "name": str(row["name"]),
            "status": row.get("status"),
            "confidence": clean(row.get("confidence")),
            "importance": clean(row.get("importance")),
            "properties_json": clean(row.get("properties") or {}),
            "created_at": clean(row.get("created_at")),
        }
        for row in nodes
    ]
    edge_rows = [
        {
            "key": f"{row['graph_id']}|{row['edge_id']}",
            "graph_id": str(row["graph_id"]),
            "edge_id": str(row["edge_id"]),
            "source_key": f"{row['graph_id']}|{row['source_node_id']}",
            "target_key": f"{row['graph_id']}|{row['target_node_id']}",
            "edge_type": str(row["edge_type"]),
            "confidence": clean(row.get("confidence")),
            "importance": clean(row.get("importance")),
            "evidence_ids": list(row.get("evidence_ids") or []),
            "properties_json": clean(row.get("properties") or {}),
            "created_at": clean(row.get("created_at")),
        }
        for row in edges
    ]

    driver = GraphDatabase.driver(neo4j_uri, auth=(neo4j_user, neo4j_password))
    with driver.session(database=neo4j_database) as session:
        session.run(
            "CREATE CONSTRAINT jobgraph_node_key IF NOT EXISTS "
            "FOR (n:JobGraphNode) REQUIRE n.key IS UNIQUE"
        ).consume()
        for batch in chunks(node_rows):
            session.run(
                """
                UNWIND $rows AS row
                MERGE (n:JobGraphNode {key: row.key})
                SET n.graph_id = row.graph_id,
                    n.node_id = row.node_id,
                    n.node_type = row.node_type,
                    n.name = row.name,
                    n.status = row.status,
                    n.confidence = row.confidence,
                    n.importance = row.importance,
                    n.properties_json = row.properties_json,
                    n.created_at = row.created_at
                """,
                rows=batch,
            ).consume()
        for batch in chunks(edge_rows):
            session.run(
                """
                UNWIND $rows AS row
                MATCH (source:JobGraphNode {key: row.source_key})
                MATCH (target:JobGraphNode {key: row.target_key})
                MERGE (source)-[rel:JobGraphEdge {key: row.key}]->(target)
                SET rel.graph_id = row.graph_id,
                    rel.edge_id = row.edge_id,
                    rel.edge_type = row.edge_type,
                    rel.confidence = row.confidence,
                    rel.importance = row.importance,
                    rel.evidence_ids = row.evidence_ids,
                    rel.properties_json = row.properties_json,
                    rel.created_at = row.created_at
                """,
                rows=batch,
            ).consume()
        neo4j_nodes = session.run(
            "MATCH (n:JobGraphNode) RETURN count(n) AS count"
        ).single()["count"]
        neo4j_edges = session.run(
            "MATCH ()-[r:JobGraphEdge]->() RETURN count(r) AS count"
        ).single()["count"]
    driver.close()

    print(f"postgres_nodes={len(node_rows)}")
    print(f"postgres_edges={len(edge_rows)}")
    print(f"neo4j_nodes={neo4j_nodes}")
    print(f"neo4j_edges={neo4j_edges}")


if __name__ == "__main__":
    main()
