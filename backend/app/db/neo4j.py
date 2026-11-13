"""Neo4j driver creation with fail-fast configuration and connectivity checks."""

from __future__ import annotations

from neo4j import Driver, GraphDatabase

from app.core.config import Settings, settings


class Neo4jConfigurationError(RuntimeError):
    """Raised when required Neo4j connection settings are missing."""


def create_neo4j_driver(configuration: Settings = settings) -> Driver:
    if not configuration.neo4j_uri.strip():
        raise Neo4jConfigurationError("NEO4J_URI must not be blank")
    if not configuration.neo4j_user.strip():
        raise Neo4jConfigurationError("NEO4J_USER must not be blank")
    if not configuration.neo4j_password:
        raise Neo4jConfigurationError("NEO4J_PASSWORD must be configured")
    if not configuration.neo4j_database.strip():
        raise Neo4jConfigurationError("NEO4J_DATABASE must not be blank")

    driver = GraphDatabase.driver(
        configuration.neo4j_uri,
        auth=(configuration.neo4j_user, configuration.neo4j_password),
    )
    try:
        driver.verify_connectivity()
    except Exception:
        driver.close()
        raise
    return driver
