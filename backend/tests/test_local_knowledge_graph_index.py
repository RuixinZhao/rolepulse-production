from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path

from app.repositories.data_governance.local_knowledge_graph_index import (
    LocalKnowledgeGraphIndex,
)
from app.schemas.data_governance.knowledge_graph import JobKnowledgeGraph


BACKEND_ROOT = Path(__file__).resolve().parents[1]


def _graphs() -> tuple[JobKnowledgeGraph, JobKnowledgeGraph]:
    payload = json.loads(
        (BACKEND_ROOT / "examples" / "backend_engineer_v1.json").read_text(
            encoding="utf-8"
        )
    )
    backend = JobKnowledgeGraph.model_validate(payload)
    backend.validate_semantics().raise_for_errors()

    platform_payload = deepcopy(payload)
    platform_payload["graph_id"] = "platform_engineer_v1"
    platform_payload["role"]["id"] = "role_platform_engineer"
    platform_payload["role"]["name"] = "平台工程师"
    for requirement in platform_payload["requirements"]:
        requirement["role_id"] = "role_platform_engineer"
        skill_name = requirement["skill_id"].removeprefix("skill_")
        requirement["id"] = f"req_platform_engineer_{skill_name}"
    for relation in platform_payload["related_roles"]:
        relation["from_role_id"] = "role_platform_engineer"
        relation["to_role_id"] = "role_backend_engineer"
        relation["id"] = "rel_platform_engineer_backend_engineer"
    platform = JobKnowledgeGraph.model_validate(platform_payload)
    platform.validate_semantics().raise_for_errors()
    return backend, platform


def test_index_preserves_exact_v2_document_and_survives_reopen(tmp_path: Path) -> None:
    graphs = _graphs()
    path = tmp_path / "knowledge-graph-index.db"
    index = LocalKnowledgeGraphIndex(path)

    assert index.refresh(graphs) is True
    assert index.document_payload(graphs[0].graph_id) == graphs[0].model_dump(
        mode="json"
    )

    reopened = LocalKnowledgeGraphIndex(path)
    assert reopened.refresh(graphs) is False
    assert reopened.document_payload(graphs[1].graph_id) == graphs[1].model_dump(
        mode="json"
    )


def test_searches_all_three_entity_kinds_and_returns_two_hops(tmp_path: Path) -> None:
    index = LocalKnowledgeGraphIndex(tmp_path / "knowledge-graph-index.db")
    index.refresh(_graphs())

    assert index.search("后端")[0].kind == "role"
    assert index.search("设计与实现后端 API")[0].kind == "responsibility"
    python = index.search("Python")[0]
    assert python.kind == "skill"

    graph = index.two_hop(python.node_id, depth=2)
    assert graph is not None
    assert graph.focus_node_id == python.node_id
    assert graph.depth == 2
    assert {node.kind for node in graph.nodes} == {
        "role",
        "responsibility",
        "skill",
    }
    assert {node.label for node in graph.nodes} >= {
        "Python",
        "后端工程师",
        "平台工程师",
        "设计与实现后端 API",
        "FastAPI",
    }
    node_ids = {node.id for node in graph.nodes}
    assert all(
        edge.source in node_ids and edge.target in node_ids
        for edge in graph.edges
    )


def test_featured_panorama_uses_real_connected_role_and_skill_data(
    tmp_path: Path,
) -> None:
    index = LocalKnowledgeGraphIndex(tmp_path / "knowledge-graph-index.db")
    index.refresh(_graphs())

    graph = index.featured(role_limit=2)

    assert graph.focus_node_id is None
    assert graph.source_graph_count == 2
    assert {node.label for node in graph.nodes} >= {
        "后端工程师",
        "平台工程师",
        "Python",
        "FastAPI",
    }
    assert {node.kind for node in graph.nodes} == {"role", "skill"}
    assert all(edge.kind in {"requirement", "prerequisite", "related_role"} for edge in graph.edges)


def test_all_visual_returns_every_role_with_requirements_and_every_skill(
    tmp_path: Path,
) -> None:
    index = LocalKnowledgeGraphIndex(tmp_path / "knowledge-graph-index.db")
    index.refresh(_graphs())

    featured = index.featured(role_limit=1)
    graph = index.all_visual()

    assert len(graph.nodes) > len(featured.nodes)
    assert graph.source_graph_count == 2
    assert {node.kind for node in graph.nodes} == {"role", "skill"}
    assert {node.label for node in graph.nodes} >= {
        "后端工程师",
        "平台工程师",
        "Python",
        "FastAPI",
    }
    assert all(
        edge.kind in {"requirement", "prerequisite", "related_role"}
        for edge in graph.edges
    )
