"""Create the Neo4j schema required by knowledge-graph v2.0 imports."""

from __future__ import annotations

import json
import sys

from app.core.config import settings
from app.db.neo4j import create_neo4j_driver
from app.repositories.data_governance.neo4j_knowledge_graph import (
    Neo4jKnowledgeGraphRepository,
)


def main() -> int:
    driver = create_neo4j_driver(settings)
    try:
        repository = Neo4jKnowledgeGraphRepository(
            driver,
            settings.neo4j_database,
        )
        repository.ensure_schema()
    finally:
        driver.close()
    print(
        json.dumps(
            {
                "status": "ready",
                "database": settings.neo4j_database,
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(f"knowledge graph schema initialization failed: {error}", file=sys.stderr)
        raise SystemExit(1) from error
