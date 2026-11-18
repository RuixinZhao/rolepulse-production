from __future__ import annotations

from contextlib import nullcontext

import json
import sys
from types import ModuleType
from types import SimpleNamespace
from typing import Any
import unittest
from unittest.mock import Mock, patch

try:
    from fastapi import HTTPException
except ModuleNotFoundError:
    class HTTPException(Exception):
        def __init__(self, *, status_code: int, detail: Any) -> None:
            self.status_code = status_code
            self.detail = detail
            super().__init__(str(detail))

    class APIRouter:
        def get(self, *_, **__):
            def decorator(function):
                return function

            return decorator

        post = patch = delete = get

    class BackgroundTasks:
        def add_task(self, *_, **__):
            return None

    def Depends(dependency=None):
        return dependency

    fastapi_stub = ModuleType("fastapi")
    fastapi_stub.APIRouter = APIRouter
    fastapi_stub.BackgroundTasks = BackgroundTasks
    fastapi_stub.Depends = Depends
    fastapi_stub.HTTPException = HTTPException
    fastapi_stub.status = SimpleNamespace(
        HTTP_201_CREATED=201,
        HTTP_202_ACCEPTED=202,
        HTTP_400_BAD_REQUEST=400,
        HTTP_403_FORBIDDEN=403,
        HTTP_409_CONFLICT=409,
        HTTP_404_NOT_FOUND=404,
        HTTP_422_UNPROCESSABLE_ENTITY=422,
        HTTP_500_INTERNAL_SERVER_ERROR=500,
        HTTP_501_NOT_IMPLEMENTED=501,
        HTTP_503_SERVICE_UNAVAILABLE=503,
    )
    sys.modules["fastapi"] = fastapi_stub

from app.api.v1.endpoints.panorama_graph import graph as graph_endpoint
from app.api.v1.endpoints.panorama_graph.graph import (
    delete_knowledge_graph_node,
    get_knowledge_graph,
    get_panorama,
    list_knowledge_graph_versions,
    list_knowledge_graphs,
    publish_knowledge_graph,
    require_graph_mutation_role,
    rollback_knowledge_graph,
    sync_manager,
    update_knowledge_graph_node,
)
from app.core.config import settings
from app.schemas.data_governance.knowledge_graph import (
    JobKnowledgeGraph,
    KnowledgeGraphValidationError,
)
from app.schemas.data_governance.knowledge_graph_mutation import (
    KnowledgeGraphNodeUpdate,
    KnowledgeGraphRollbackRequest,
)
from app.services.data_governance.knowledge_graph_mutation import (
    KnowledgeGraphMutationConflictError,
    KnowledgeGraphMutationNotFoundError,
)
from app.services.data_governance.job_catalog_publisher import (
    JobCatalogPublication,
    JobCatalogPublishError,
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
        "responsibilities": [],
        "skills": [],
        "requirements": [],
        "prerequisites": [],
        "responsibility_skills": [],
        "related_roles": [],
        "evidences": [],
        "emerging_metrics": None,
    }


def graph_version(version: int) -> JobKnowledgeGraph:
    document = graph_document()
    document["graph_id"] = f"backend_engineer_v{version}"
    document["version_meta"] = {
        **document["version_meta"],
        "content_version": version,
        "based_on": (
            None if version == 1 else f"backend_engineer_v{version - 1}"
        ),
        "status": "published" if version == 1 else "draft",
        "effective_from": "2026-07-24" if version == 1 else None,
    }
    return JobKnowledgeGraph.model_validate(document)


def semantic_validation_error() -> KnowledgeGraphValidationError:
    return KnowledgeGraphValidationError(SimpleNamespace(errors=[object()]))


class FakeResult:
    def __init__(self, record) -> None:
        self.record = record

    def single(self):
        return self.record


class FakeTransaction:
    def __init__(self, payload_json: str | None) -> None:
        self.payload_json = payload_json
        self.calls = []

    def run(self, query, **parameters):
        self.calls.append((query, parameters))
        if self.payload_json is None:
            return FakeResult(None)
        return FakeResult({"payload_json": self.payload_json})


class FakeSession:
    def __init__(self, transaction: FakeTransaction) -> None:
        self.transaction = transaction
        self.execute_read_calls = 0

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return None

    def execute_read(self, callback, *args):
        self.execute_read_calls += 1
        return callback(self.transaction, *args)


class FakeDriver:
    def __init__(self, payload_json: str | None) -> None:
        self.transaction = FakeTransaction(payload_json)
        self.session_instance = FakeSession(self.transaction)
        self.requested_database = None
        self.close_calls = 0

    def session(self, *, database):
        self.requested_database = database
        return self.session_instance

    def close(self):
        self.close_calls += 1


class KnowledgeGraphEndpointTests(unittest.TestCase):
    def setUp(self) -> None:
        repository_patch = patch(
            "app.api.v1.endpoints.panorama_graph.graph.FileKnowledgeGraphRepository"
        )
        repository = repository_patch.start()
        repository.return_value.get.return_value = None
        self.addCleanup(repository_patch.stop)

    def _database_patch(
        self,
        payload_json: str | None,
    ) -> tuple[FakeDriver, Mock, Any]:
        driver = FakeDriver(payload_json)
        driver_factory = Mock(return_value=driver)
        fake_database_module = ModuleType("app.db.neo4j")
        fake_database_module.create_neo4j_driver = driver_factory
        module_patch = patch.dict(
            sys.modules,
            {"app.db.neo4j": fake_database_module},
        )
        return driver, driver_factory, module_patch

    def test_get_returns_the_exact_stored_v2_model_and_closes_driver(self):
        document = graph_document()
        payload_json = json.dumps(
            document,
            ensure_ascii=False,
            separators=(",", ":"),
            sort_keys=True,
        )
        driver, driver_factory, database_patch = self._database_patch(
            payload_json
        )

        with database_patch:
            result = get_knowledge_graph("backend_engineer_v1")

        self.assertIsInstance(result, JobKnowledgeGraph)
        self.assertEqual(result.model_dump(mode="json"), document)
        driver_factory.assert_called_once_with(settings)
        self.assertEqual(driver.requested_database, settings.neo4j_database)
        self.assertEqual(driver.session_instance.execute_read_calls, 1)
        self.assertEqual(
            driver.transaction.calls[0][1]["graph_id"],
            "backend_engineer_v1",
        )
        self.assertEqual(driver.close_calls, 1)

    def test_get_returns_404_for_a_missing_graph_and_closes_driver(self):
        driver, driver_factory, database_patch = self._database_patch(None)

        with database_patch:
            with self.assertRaises(HTTPException) as raised:
                get_knowledge_graph("missing_role_v1")

        self.assertEqual(raised.exception.status_code, 404)
        self.assertIn("missing_role_v1", raised.exception.detail)
        driver_factory.assert_called_once_with(settings)
        self.assertEqual(driver.close_calls, 1)

    def test_get_returns_500_for_corrupt_stored_payload_and_closes_driver(self):
        driver, driver_factory, database_patch = self._database_patch(
            '{"schema_version":"2.0"'
        )

        with database_patch:
            with self.assertRaises(HTTPException) as raised:
                get_knowledge_graph("backend_engineer_v1")

        self.assertEqual(raised.exception.status_code, 500)
        self.assertIn("未通过 v2.0 校验", raised.exception.detail)
        driver_factory.assert_called_once_with(settings)
        self.assertEqual(driver.close_calls, 1)

    def test_list_hides_roles_without_evidence_backed_skill_requirements(self):
        hidden = JobKnowledgeGraph.model_validate(graph_document())
        visible_payload = graph_document()
        visible_payload["graph_id"] = "python_engineer_v1"
        visible_payload["role"]["id"] = "role_python_engineer"
        visible_payload["role"]["name"] = "Python 工程师"
        visible_payload["skills"] = [
            {
                "id": "skill_python",
                "type": "skill",
                "name": "Python",
                "aliases": [],
                "category": "programming_language",
            }
        ]
        visible_payload["requirements"] = [
            {
                "id": "req_python_engineer_python",
                "role_id": "role_python_engineer",
                "skill_id": "skill_python",
                "required_level": 2,
                "requirement_type": "required",
                "weight": 0.9,
                "evidence_ids": [],
            }
        ]
        visible = JobKnowledgeGraph.model_validate(visible_payload)

        with patch.object(
            sync_manager.repository,
            "latest",
            return_value=[hidden, visible],
        ):
            result = list_knowledge_graphs()

        self.assertEqual(result.total, 1)
        self.assertGreaterEqual(result.version_total, result.role_total)
        self.assertEqual(result.role_total, 2)
        self.assertEqual(result.visible_total, 1)
        self.assertEqual(result.items[0].role_name, "Python 工程师")

    def test_list_versions_returns_every_service_version(self):
        versions = (graph_version(1), graph_version(2))
        admin = SimpleNamespace(role="ROLE_ADMIN")

        with (
            patch.object(
                graph_endpoint,
                "require_graph_mutation_role",
                wraps=require_graph_mutation_role,
            ) as admin_guard,
            patch.object(
                graph_endpoint.mutation_service,
                "versions",
                return_value=versions,
            ) as list_versions,
        ):
            result = list_knowledge_graph_versions(
                "backend_engineer_v2",
                admin,
            )

        admin_guard.assert_called_once_with(admin)
        list_versions.assert_called_once_with("backend_engineer_v2")
        self.assertEqual(result.total, 2)
        self.assertEqual(
            [item.graph_id for item in result.items],
            ["backend_engineer_v1", "backend_engineer_v2"],
        )
        self.assertEqual(
            [item.content_version for item in result.items],
            [1, 2],
        )

    def test_list_versions_maps_missing_graph_to_404(self):
        admin = SimpleNamespace(role="ROLE_ADMIN")
        with patch.object(
            graph_endpoint.mutation_service,
            "versions",
            side_effect=KnowledgeGraphMutationNotFoundError(
                "知识图谱 missing_role_v1 不存在"
            ),
        ) as list_versions:
            with self.assertRaises(HTTPException) as raised:
                list_knowledge_graph_versions("missing_role_v1", admin)

        list_versions.assert_called_once_with("missing_role_v1")
        self.assertEqual(raised.exception.status_code, 404)
        self.assertIn("missing_role_v1", raised.exception.detail)

    def test_non_admin_cannot_list_immutable_graph_versions(self):
        for role in ("ROLE_USER", "ROLE_HR", "ROLE_EXPERT"):
            with self.subTest(role=role):
                with (
                    patch.object(
                        graph_endpoint.mutation_service,
                        "versions",
                    ) as list_versions,
                    self.assertRaises(HTTPException) as raised,
                ):
                    list_knowledge_graph_versions(
                        "backend_engineer_v2",
                        SimpleNamespace(role=role),
                    )

                self.assertEqual(raised.exception.status_code, 403)
                list_versions.assert_not_called()

    def test_publish_updates_file_only_after_catalogue_commit_succeeds(self):
        draft = graph_version(2)
        admin = SimpleNamespace(role="ROLE_ADMIN")
        session = Mock()
        repository = Mock()
        repository.write_lock.return_value = nullcontext()
        publication = JobCatalogPublication(
            job_id=draft.role.id,
            job_version_id=draft.graph_id,
            capability_model_id=f"capability_{draft.role.id}",
            skill_count=0,
            required_skill_count=0,
            optional_skill_count=0,
        )
        events: list[str] = []

        with (
            patch.object(
                graph_endpoint,
                "_get_local_graph_for_edit",
                return_value=draft,
            ),
            patch.object(
                graph_endpoint,
                "_repository",
                return_value=repository,
            ),
            patch.object(
                graph_endpoint,
                "publish_graph_to_job_catalog",
                side_effect=lambda *_: events.append("catalog") or publication,
            ),
            patch.object(graph_endpoint, "GraphGovernanceService"),
            patch.object(graph_endpoint, "_refresh_graph_projections"),
        ):
            repository.replace_draft.side_effect = (
                lambda *_, **kwargs: events.append("file")
            )
            result = publish_knowledge_graph(draft.graph_id, admin, session)

        self.assertEqual(events, ["catalog", "file"])
        self.assertEqual(result.graph.version_meta.status, "published")

    def test_publish_keeps_file_draft_when_catalogue_rejects_graph(self):
        draft = graph_version(2)
        admin = SimpleNamespace(role="ROLE_ADMIN")
        repository = Mock()
        repository.write_lock.return_value = nullcontext()

        with (
            patch.object(
                graph_endpoint,
                "_get_local_graph_for_edit",
                return_value=draft,
            ),
            patch.object(
                graph_endpoint,
                "_repository",
                return_value=repository,
            ),
            patch.object(
                graph_endpoint,
                "publish_graph_to_job_catalog",
                side_effect=JobCatalogPublishError("岗位名称冲突"),
            ),
            patch.object(graph_endpoint, "GraphGovernanceService"),
            self.assertRaises(HTTPException) as raised,
        ):
            publish_knowledge_graph(draft.graph_id, admin, Mock())

        self.assertEqual(raised.exception.status_code, 409)
        repository.replace_draft.assert_not_called()

    def test_mutation_routes_call_admin_guard_service_refresh_and_mirror(self):
        admin = SimpleNamespace(role="ROLE_ADMIN")
        rollback_payload = KnowledgeGraphRollbackRequest(
            target_graph_id="backend_engineer_v1"
        )
        update_payload = KnowledgeGraphNodeUpdate(name="Python 3")
        route_cases = (
            (
                "rollback",
                "rollback",
                lambda: rollback_knowledge_graph(
                    "backend_engineer_v2",
                    rollback_payload,
                    admin,
                ),
                (
                    "backend_engineer_v2",
                    "backend_engineer_v1",
                ),
            ),
            (
                "update",
                "update_node",
                lambda: update_knowledge_graph_node(
                    "backend_engineer_v1",
                    "skill_python",
                    update_payload,
                    admin,
                ),
                (
                    "backend_engineer_v1",
                    "skill_python",
                    update_payload,
                ),
            ),
            (
                "delete",
                "delete_node",
                lambda: delete_knowledge_graph_node(
                    "backend_engineer_v1",
                    "skill_python",
                    admin,
                ),
                (
                    "backend_engineer_v1",
                    "skill_python",
                ),
            ),
        )

        for route_name, service_name, invoke, service_args in route_cases:
            with self.subTest(route=route_name):
                service_result = SimpleNamespace(
                    graph=graph_version(2),
                    warnings=[],
                )
                with (
                    patch.object(
                        graph_endpoint,
                        "require_graph_mutation_role",
                        wraps=require_graph_mutation_role,
                    ) as admin_guard,
                    patch.object(
                        graph_endpoint.mutation_service,
                        service_name,
                        return_value=service_result,
                    ) as mutate,
                    patch.object(
                        graph_endpoint,
                        "_refresh_local_graph_index",
                    ) as refresh,
                    patch.object(
                        graph_endpoint.sync_manager,
                        "mirror_graph",
                    ) as mirror,
                ):
                    result = invoke()

                self.assertIs(result, service_result)
                admin_guard.assert_called_once_with(admin)
                mutate.assert_called_once_with(*service_args)
                refresh.assert_called_once_with()
                mirror.assert_called_once_with(service_result.graph)

    def test_mutation_routes_map_service_errors_to_http_statuses(self):
        admin = SimpleNamespace(role="ROLE_ADMIN")
        rollback_payload = KnowledgeGraphRollbackRequest(
            target_graph_id="backend_engineer_v1"
        )
        update_payload = KnowledgeGraphNodeUpdate(name="Python 3")
        route_cases = (
            (
                "rollback",
                "rollback",
                lambda: rollback_knowledge_graph(
                    "backend_engineer_v2",
                    rollback_payload,
                    admin,
                ),
                "回退后的图谱",
            ),
            (
                "update",
                "update_node",
                lambda: update_knowledge_graph_node(
                    "backend_engineer_v1",
                    "skill_python",
                    update_payload,
                    admin,
                ),
                "修改后的图谱",
            ),
            (
                "delete",
                "delete_node",
                lambda: delete_knowledge_graph_node(
                    "backend_engineer_v1",
                    "skill_python",
                    admin,
                ),
                "删除后的图谱",
            ),
        )
        error_cases = (
            (
                "not_found",
                lambda: KnowledgeGraphMutationNotFoundError("图谱或节点不存在"),
                404,
                "图谱或节点不存在",
            ),
            (
                "conflict",
                lambda: KnowledgeGraphMutationConflictError("只能修改最新版本"),
                409,
                "只能修改最新版本",
            ),
            (
                "validation",
                semantic_validation_error,
                422,
                None,
            ),
        )

        for route_name, service_name, invoke, validation_detail in route_cases:
            for error_name, error_factory, status_code, detail in error_cases:
                with self.subTest(route=route_name, error=error_name):
                    with (
                        patch.object(
                            graph_endpoint,
                            "require_graph_mutation_role",
                            wraps=require_graph_mutation_role,
                        ) as admin_guard,
                        patch.object(
                            graph_endpoint.mutation_service,
                            service_name,
                            side_effect=error_factory(),
                        ) as mutate,
                        patch.object(
                            graph_endpoint,
                            "_refresh_local_graph_index",
                        ) as refresh,
                        patch.object(
                            graph_endpoint.sync_manager,
                            "mirror_graph",
                        ) as mirror,
                    ):
                        with self.assertRaises(HTTPException) as raised:
                            invoke()

                    admin_guard.assert_called_once_with(admin)
                    mutate.assert_called_once()
                    refresh.assert_not_called()
                    mirror.assert_not_called()
                    self.assertEqual(raised.exception.status_code, status_code)
                    self.assertIn(
                        validation_detail if status_code == 422 else detail,
                        raised.exception.detail,
                    )

    def test_hr_cannot_call_node_mutation_routes(self):
        hr = SimpleNamespace(role="ROLE_HR")
        update_payload = KnowledgeGraphNodeUpdate(name="Python 3")
        route_cases = (
            (
                "update",
                "update_node",
                lambda: update_knowledge_graph_node(
                    "backend_engineer_v1",
                    "skill_python",
                    update_payload,
                    hr,
                ),
            ),
            (
                "delete",
                "delete_node",
                lambda: delete_knowledge_graph_node(
                    "backend_engineer_v1",
                    "skill_python",
                    hr,
                ),
            ),
        )

        for route_name, service_name, invoke in route_cases:
            with self.subTest(route=route_name):
                with (
                    patch.object(
                        graph_endpoint,
                        "require_graph_mutation_role",
                        wraps=require_graph_mutation_role,
                    ) as admin_guard,
                    patch.object(
                        graph_endpoint.mutation_service,
                        service_name,
                    ) as mutate,
                ):
                    with self.assertRaises(HTTPException) as raised:
                        invoke()

                admin_guard.assert_called_once_with(hr)
                mutate.assert_not_called()
                self.assertEqual(raised.exception.status_code, 403)

    def test_skill_duplicate_and_role_delete_conflicts_are_exposed_as_409(self):
        admin = SimpleNamespace(role="ROLE_ADMIN")
        duplicate_update = KnowledgeGraphNodeUpdate(name="SQL")
        route_cases = (
            (
                "duplicate_skill_name",
                "update_node",
                lambda: update_knowledge_graph_node(
                    "backend_engineer_v1",
                    "skill_python",
                    duplicate_update,
                    admin,
                ),
                (
                    "backend_engineer_v1",
                    "skill_python",
                    duplicate_update,
                ),
                "技能名称“SQL”与已有技能“SQL”重复",
            ),
            (
                "delete_role",
                "delete_node",
                lambda: delete_knowledge_graph_node(
                    "backend_engineer_v1",
                    "role_backend_engineer",
                    admin,
                ),
                (
                    "backend_engineer_v1",
                    "role_backend_engineer",
                ),
                "岗位节点不可直接删除",
            ),
        )

        for route_name, service_name, invoke, service_args, detail in route_cases:
            with self.subTest(route=route_name):
                with (
                    patch.object(
                        graph_endpoint,
                        "require_graph_mutation_role",
                        wraps=require_graph_mutation_role,
                    ) as admin_guard,
                    patch.object(
                        graph_endpoint.mutation_service,
                        service_name,
                        side_effect=KnowledgeGraphMutationConflictError(detail),
                    ) as mutate,
                    patch.object(
                        graph_endpoint,
                        "_refresh_local_graph_index",
                    ) as refresh,
                    patch.object(
                        graph_endpoint.sync_manager,
                        "mirror_graph",
                    ) as mirror,
                ):
                    with self.assertRaises(HTTPException) as raised:
                        invoke()

                admin_guard.assert_called_once_with(admin)
                mutate.assert_called_once_with(*service_args)
                refresh.assert_not_called()
                mirror.assert_not_called()
                self.assertEqual(raised.exception.status_code, 409)
                self.assertIn(detail, raised.exception.detail)

    def test_panorama_all_scope_uses_complete_projection(self):
        all_projection = object()

        with (
            patch.object(
                graph_endpoint,
                "_refresh_local_graph_index",
            ) as refresh,
            patch.object(
                graph_endpoint.graph_index,
                "all_visual",
                return_value=all_projection,
            ) as all_visual,
            patch.object(
                graph_endpoint.graph_index,
                "featured",
            ) as featured,
        ):
            result = get_panorama(scope="all")

        self.assertIs(result, all_projection)
        refresh.assert_called_once_with()
        all_visual.assert_called_once_with()
        featured.assert_not_called()

    def test_panorama_defaults_to_featured_projection(self):
        featured_projection = object()

        with (
            patch.object(
                graph_endpoint,
                "_refresh_local_graph_index",
            ) as refresh,
            patch.object(
                graph_endpoint.graph_index,
                "all_visual",
            ) as all_visual,
            patch.object(
                graph_endpoint.graph_index,
                "featured",
                return_value=featured_projection,
            ) as featured,
        ):
            result = get_panorama()

        self.assertIs(result, featured_projection)
        refresh.assert_called_once_with()
        featured.assert_called_once_with()
        all_visual.assert_not_called()

    def test_graph_build_history_and_status_require_an_expert_admin(self):
        for role in ("ROLE_USER", "ROLE_HR"):
            user = SimpleNamespace(role=role)
            for endpoint, args in (
                (graph_endpoint.list_knowledge_graph_sync_tasks, {}),
                (graph_endpoint.create_knowledge_graph_sync_task, {"background_tasks": Mock()}),
                (graph_endpoint.get_knowledge_graph_sync_task, {"task_id": "kg_sync_test"}),
            ):
                with self.subTest(role=role, endpoint=endpoint.__name__):
                    with self.assertRaises(HTTPException) as raised:
                        endpoint(current_user=user, **args)
                    self.assertEqual(raised.exception.status_code, 403)
        with patch.object(sync_manager, "recent_tasks", return_value=[]):
            self.assertEqual(
                graph_endpoint.list_knowledge_graph_sync_tasks(SimpleNamespace(role="ROLE_ADMIN")),
                {"items": []},
            )

    def test_only_admin_can_mutate_graph_versions(self):
        require_graph_mutation_role(SimpleNamespace(role="ROLE_ADMIN"))

        for role in ("ROLE_USER", "ROLE_HR", "ROLE_EXPERT"):
            with self.subTest(role=role):
                with self.assertRaises(HTTPException) as raised:
                    require_graph_mutation_role(SimpleNamespace(role=role))
                self.assertEqual(raised.exception.status_code, 403)


if __name__ == "__main__":
    unittest.main()
