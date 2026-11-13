from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.repositories.data_governance.file_knowledge_graph import (
    FileKnowledgeGraphRepository,
)
from app.schemas.data_governance.knowledge_graph import JobKnowledgeGraph
from app.schemas.data_governance.knowledge_graph_mutation import (
    KnowledgeGraphNodeUpdate,
)
from app.services.data_governance.knowledge_graph_mutation import (
    KnowledgeGraphMutationConflictError,
    KnowledgeGraphMutationService,
)


BACKEND_ROOT = Path(__file__).resolve().parents[1]


def _service(tmp_path: Path) -> tuple[
    KnowledgeGraphMutationService,
    FileKnowledgeGraphRepository,
    JobKnowledgeGraph,
]:
    payload = json.loads(
        (BACKEND_ROOT / "examples" / "backend_engineer_v1.json").read_text(
            encoding="utf-8"
        )
    )
    graph = JobKnowledgeGraph.model_validate(payload)
    graph.validate_semantics().raise_for_errors()
    repository = FileKnowledgeGraphRepository(tmp_path / "graphs")
    repository.save(graph)
    return KnowledgeGraphMutationService(repository), repository, graph


def test_edit_skill_appends_valid_draft_and_preserves_stable_id(
    tmp_path: Path,
) -> None:
    service, repository, original = _service(tmp_path)

    result = service.update_node(
        original.graph_id,
        "skill_python",
        KnowledgeGraphNodeUpdate(name="Python 工程化"),
    )

    assert result.graph_id == "backend_engineer_v2"
    assert result.graph.version_meta.based_on == original.graph_id
    assert result.graph.version_meta.status == "draft"
    assert result.graph.version_meta.change_summary[0].change_type == "renamed"
    assert result.graph.version_meta.change_summary[0].target_skill_id == "skill_python"
    renamed = next(item for item in result.graph.skills if item.id == "skill_python")
    assert renamed.name == "Python 工程化"
    assert repository.get(original.graph_id) == original
    result.graph.validate_semantics().raise_for_errors()


def test_edit_skill_rejects_a_normalized_duplicate_name(tmp_path: Path) -> None:
    service, repository, original = _service(tmp_path)
    existing = next(item for item in original.skills if item.id != "skill_python")

    with pytest.raises(
        KnowledgeGraphMutationConflictError,
        match="技能名称.*重复",
    ):
        service.update_node(
            original.graph_id,
            "skill_python",
            KnowledgeGraphNodeUpdate(name=f"  {existing.name}  "),
        )

    assert repository.latest() == (original,)


def test_delete_skill_cascades_its_relations_without_breaking_v2(
    tmp_path: Path,
) -> None:
    service, _, original = _service(tmp_path)

    result = service.delete_node(original.graph_id, "skill_python")

    assert all(item.id != "skill_python" for item in result.graph.skills)
    assert all(item.skill_id != "skill_python" for item in result.graph.requirements)
    assert all(
        "skill_python" not in (item.from_skill_id, item.to_skill_id)
        for item in result.graph.prerequisites
    )
    assert all(
        item.skill_id != "skill_python"
        for item in result.graph.responsibility_skills
    )
    assert result.affected_relation_count > 0
    result.graph.validate_semantics().raise_for_errors()


def test_delete_role_is_rejected_until_catalog_retirement_is_supported(
    tmp_path: Path,
) -> None:
    service, repository, original = _service(tmp_path)

    with pytest.raises(
        KnowledgeGraphMutationConflictError,
        match="岗位节点不可直接删除",
    ):
        service.delete_node(original.graph_id, original.role.id)

    assert repository.latest() == (original,)
    assert repository.get(original.graph_id) == original


def test_historical_version_cannot_be_mutated(tmp_path: Path) -> None:
    service, _, original = _service(tmp_path)
    service.update_node(
        original.graph_id,
        "skill_python",
        KnowledgeGraphNodeUpdate(name="Python 工程化"),
    )

    with pytest.raises(KnowledgeGraphMutationConflictError):
        service.delete_node(original.graph_id, "skill_python")


def test_rollback_restores_history_as_another_new_draft(tmp_path: Path) -> None:
    service, repository, original = _service(tmp_path)
    edited = service.update_node(
        original.graph_id,
        "skill_python",
        KnowledgeGraphNodeUpdate(name="Python 工程化"),
    )

    rolled_back = service.rollback(edited.graph_id, original.graph_id)

    assert rolled_back.graph_id == "backend_engineer_v3"
    assert rolled_back.graph.version_meta.based_on == edited.graph_id
    assert rolled_back.graph.version_meta.status == "draft"
    restored = next(
        item for item in rolled_back.graph.skills if item.id == "skill_python"
    )
    assert restored.name == "Python"
    assert [item.graph_id for item in service.versions(rolled_back.graph_id)] == [
        "backend_engineer_v3",
        "backend_engineer_v2",
        "backend_engineer_v1",
    ]
    assert repository.get(edited.graph_id) == edited.graph
    rolled_back.graph.validate_semantics().raise_for_errors()
