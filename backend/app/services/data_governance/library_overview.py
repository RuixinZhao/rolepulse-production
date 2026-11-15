"""Read aggregate totals from the JD store and the versioned graph catalog."""

import logging
from collections.abc import Callable
from typing import Any

from sqlalchemy.exc import SQLAlchemyError

from app.core.config import settings
from app.repositories.data_governance.file_knowledge_graph import FileKnowledgeGraphRepository
from app.repositories.data_governance.governance_storage import GovernanceStorageRepository

logger = logging.getLogger(__name__)


def _read_overview(read: Callable[[GovernanceStorageRepository], dict[str, Any]]) -> dict[str, Any] | None:
    if not settings.governance_storage_database_url:
        return None
    try:
        repository = GovernanceStorageRepository(settings.governance_storage_database_url)
        try:
            return read(repository)
        finally:
            repository.engine.dispose()
    except (SQLAlchemyError, OSError, ImportError, ValueError):
        logger.warning("Governance database aggregates are unavailable")
        return None


def get_jd_overview() -> dict[str, Any] | None:
    return _read_overview(GovernanceStorageRepository.read_library_overview)


def get_active_evidence_overview() -> dict[str, Any] | None:
    return _read_overview(GovernanceStorageRepository.read_active_evidence_overview)


def _graph_overview() -> dict[str, int] | None:
    try:
        versions = FileKnowledgeGraphRepository(settings.knowledge_graph_store_path).all_versions()
    except (OSError, ValueError):
        logger.warning("Knowledge graph catalog aggregates are unavailable")
        return None
    published = sum(graph.version_meta.status == "published" for graph in versions)
    return {
        "role_count": len({graph.role.id for graph in versions}),
        "version_count": len(versions),
        "published": published,
        "draft": len(versions) - published,
    }


def get_library_overview() -> dict[str, Any]:
    return {"jd": get_jd_overview(), "graphs": _graph_overview()}
