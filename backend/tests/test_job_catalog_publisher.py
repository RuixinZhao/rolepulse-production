from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest
from sqlalchemy.exc import IntegrityError

from app.domain.matching_diagnosis.models import CapabilityModel, Job, JobVersion
from app.schemas.data_governance.knowledge_graph import JobKnowledgeGraph
from app.services.data_governance.job_catalog_publisher import (
    JobCatalogPublishError,
    publish_graph_to_job_catalog,
)


BACKEND_ROOT = Path(__file__).resolve().parents[1]


def _published_graph() -> JobKnowledgeGraph:
    payload = json.loads(
        (BACKEND_ROOT / "examples" / "backend_engineer_v1.json").read_text(
            encoding="utf-8"
        )
    )
    payload["version_meta"]["status"] = "published"
    return JobKnowledgeGraph.model_validate(payload)


def test_existing_job_cannot_be_renamed_to_another_job_name() -> None:
    graph = _published_graph()
    session = Mock()
    session.get.return_value = SimpleNamespace(
        id=graph.role.id,
        name="后端开发工程师",
    )
    session.scalar.return_value = SimpleNamespace(
        id="role_existing_name_owner",
        name=graph.role.name,
    )

    with (
        patch(
            "app.services.data_governance.job_catalog_publisher._publish_skills"
        ) as publish_skills,
        pytest.raises(JobCatalogPublishError, match="已绑定到不同岗位 ID"),
    ):
        publish_graph_to_job_catalog(session, graph)

    publish_skills.assert_not_called()
    session.commit.assert_not_called()


def test_database_integrity_error_is_rolled_back_and_exposed_as_conflict() -> None:
    graph = _published_graph()
    job = SimpleNamespace(
        id=graph.role.id,
        name=graph.role.name,
        industry="互联网",
        description="",
        source_type="knowledge_graph",
        active=True,
    )
    version = SimpleNamespace(
        id=graph.graph_id,
        job_id=graph.role.id,
        version="v1",
        requirements=[],
        responsibilities=[],
    )
    model = SimpleNamespace(
        id=f"capability_{graph.role.id}",
        role_id=graph.role.id,
        payload={},
        status="published",
    )
    session = Mock()
    session.get.side_effect = lambda entity, _: {
        Job: job,
        JobVersion: version,
        CapabilityModel: model,
    }[entity]
    session.scalar.return_value = job
    session.commit.side_effect = IntegrityError(
        "INSERT INTO talent_jobs",
        {},
        RuntimeError("unique constraint"),
    )
    catalog_skills = {
        skill.id: SimpleNamespace(id=skill.id) for skill in graph.skills
    }

    with (
        patch(
            "app.services.data_governance.job_catalog_publisher._publish_skills",
            return_value=catalog_skills,
        ),
        pytest.raises(JobCatalogPublishError, match="唯一性冲突"),
    ):
        publish_graph_to_job_catalog(session, graph)

    session.rollback.assert_called_once_with()
