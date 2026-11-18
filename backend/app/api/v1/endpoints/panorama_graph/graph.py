import re
from typing import Any, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from pydantic import BaseModel, ValidationError
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user
from app.api.v1.placeholders import not_implemented
from app.core.config import settings
from app.db.session import get_db
from app.domain.auth.models import AuthUser
from app.repositories.data_governance.file_knowledge_graph import (
    FileKnowledgeGraphRepository,
)
from app.repositories.data_governance.local_knowledge_graph_index import (
    LocalKnowledgeGraphIndex,
)
from app.schemas.data_governance.knowledge_graph import (
    GRAPH_ID_PATTERN,
    JobKnowledgeGraph,
    KnowledgeGraphValidationError,
)
from app.schemas.data_governance.knowledge_graph_sync import (
    KnowledgeGraphCatalog,
    KnowledgeGraphList,
    KnowledgeGraphSyncTask,
)
from app.services.auth import ORGANIZATION_ROLES, ROLE_ADMIN
from app.services.data_governance.knowledge_graph_sync import (
    KnowledgeGraphSyncManager,
    graph_summary,
)
from app.services.data_governance.job_catalog_publisher import (
    JobCatalogPublishError,
    JobCatalogPublication,
    publish_graph_to_job_catalog,
)
from app.schemas.data_governance.knowledge_graph_projection import (
    KnowledgeGraphProjection,
    KnowledgeGraphSearchResult,
)
from app.schemas.data_governance.knowledge_graph_mutation import (
    KnowledgeGraphMutationResult,
    KnowledgeGraphNodeUpdate,
    KnowledgeGraphRollbackRequest,
    KnowledgeGraphRollbackResult,
)
from app.services.data_governance.knowledge_graph_mutation import (
    KnowledgeGraphMutationConflictError,
    KnowledgeGraphMutationNotFoundError,
    KnowledgeGraphMutationService,
)
from app.services.data_governance.graph_governance import GraphGovernanceService

router = APIRouter()
sync_manager = KnowledgeGraphSyncManager(settings)
graph_index = LocalKnowledgeGraphIndex(settings.knowledge_graph_index_path)
mutation_service = KnowledgeGraphMutationService(sync_manager.repository)


class KnowledgeGraphPublishResponse(BaseModel):
    graph: JobKnowledgeGraph
    catalog: dict[str, int | str]
    warnings: list[str] = []


def _refresh_local_graph_index() -> tuple[JobKnowledgeGraph, ...]:
    """Keep the SQLite read model synchronized with immutable v2.0 files."""

    try:
        graphs = sync_manager.repository.latest()
        graph_index.refresh(graphs)
        return graphs
    except (OSError, ValueError) as error:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"本地知识图谱索引更新失败：{error}",
        ) from error


def _refresh_graph_projections(
    graph: JobKnowledgeGraph,
    warnings: list[str],
) -> None:
    """Refresh SQLite and best-effort mirror a new immutable version to Neo4j."""

    _refresh_local_graph_index()
    try:
        sync_manager.mirror_graph(graph)
    except Exception:
        warnings.append("Neo4j 镜像同步失败，请检查图谱存储服务。")


def require_graph_sync_role(current_user: AuthUser) -> None:
    """Allow organization accounts to start full graph synchronization."""

    if current_user.role not in ORGANIZATION_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="个人用户不能同步全部岗位图谱",
        )


def require_graph_admin_role(current_user: AuthUser) -> None:
    if current_user.role != ROLE_ADMIN:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="只有专家管理员可以修改岗位知识图谱",
        )


def _repository() -> FileKnowledgeGraphRepository:
    return FileKnowledgeGraphRepository(settings.knowledge_graph_store_path)


def _get_local_graph_for_edit(graph_id: str) -> JobKnowledgeGraph:
    if not GRAPH_ID_PATTERN.fullmatch(graph_id):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"知识图谱 {graph_id} 不存在",
        )
    try:
        graph = _repository().get(graph_id)
    except ValueError as error:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(error),
        ) from error
    if graph is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"知识图谱 {graph_id} 不存在",
        )
    return graph


def _ensure_draft(graph: JobKnowledgeGraph) -> None:
    if graph.version_meta.status != "draft":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="已发布图谱不可直接修改，请先创建新草稿版本",
        )


def _slug(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", value.strip().lower())
    slug = re.sub(r"_+", "_", slug).strip("_")
    return slug or "custom"


def _unique_skill_id(graph: JobKnowledgeGraph, name: str) -> str:
    used = {skill.id for skill in graph.skills}
    base = f"skill_{_slug(name)}"
    candidate = base
    index = 2
    while candidate in used:
        candidate = f"{base}_{index}"
        index += 1
    return candidate


def require_graph_mutation_role(current_user: AuthUser) -> None:
    """Restrict versioned node changes to administrators."""

    require_graph_admin_role(current_user)


@router.get(
    "/knowledge-graphs",
    response_model=KnowledgeGraphCatalog,
)
def list_knowledge_graphs() -> KnowledgeGraphCatalog:
    """List the latest exact v2.0 version of every standard role graph."""

    try:
        graphs = _refresh_local_graph_index()
    except ValueError as error:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(error),
        ) from error
    # Keep empty schema-v2 versions for audit/history, but exclude roles that
    # have no evidence-backed professional skill requirement from the visual
    # graph catalog.
    visible_graphs = [
        graph for graph in graphs if graph.skills and graph.requirements
    ]
    items = [graph_summary(graph) for graph in visible_graphs]
    version_total = max(
        len(graphs),
        sum(1 for _ in sync_manager.repository.root.glob("*.json")),
    )
    return KnowledgeGraphCatalog(
        items=items,
        total=len(items),
        version_total=version_total,
        role_total=len(graphs),
        visible_total=len(items),
    )


@router.get("/knowledge-graphs/sync-tasks")
def list_knowledge_graph_sync_tasks(
    current_user: AuthUser = Depends(get_current_user),
) -> dict[str, list[KnowledgeGraphSyncTask]]:
    require_graph_sync_role(current_user)
    return {"items": sync_manager.recent_tasks()}


@router.post(
    "/knowledge-graphs/sync-tasks",
    response_model=KnowledgeGraphSyncTask,
    status_code=status.HTTP_202_ACCEPTED,
)
def create_knowledge_graph_sync_task(
    background_tasks: BackgroundTasks,
    current_user: AuthUser = Depends(get_current_user),
) -> KnowledgeGraphSyncTask:
    """Start a manual model sync using PostgreSQL or an explicit file source."""

    require_graph_admin_role(current_user)
    from app.integrations.spark_factory import build_spark_client
    from app.integrations.spark import SparkConfigurationError
    try:
        if build_spark_client(settings) is None:
            raise SparkConfigurationError("尚未配置模型认证信息")
    except SparkConfigurationError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    if sync_manager.source == "file" and not settings.governed_jds_path.is_file():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"治理数据文件不存在：{settings.governed_jds_path}",
        )
    try:
        task = sync_manager.create_task()
    except RuntimeError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error),
        ) from error
    background_tasks.add_task(sync_manager.run_task, task.task_id)
    return task


@router.get(
    "/knowledge-graphs/sync-tasks/{task_id}",
    response_model=KnowledgeGraphSyncTask,
)
def get_knowledge_graph_sync_task(
    task_id: str,
    current_user: AuthUser = Depends(get_current_user),
) -> KnowledgeGraphSyncTask:
    require_graph_sync_role(current_user)
    task = sync_manager.get_task(task_id)
    if task is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"知识图谱同步任务 {task_id} 不存在",
        )
    return task


@router.get(
    "/knowledge-graphs/{graph_id}",
    response_model=JobKnowledgeGraph,
)
def get_knowledge_graph(graph_id: str) -> JobKnowledgeGraph:
    """Return the exact v2.0 document persisted on a graph-version root."""

    if not GRAPH_ID_PATTERN.fullmatch(graph_id):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"知识图谱 {graph_id} 不存在",
        )
    try:
        local_graph = FileKnowledgeGraphRepository(
            settings.knowledge_graph_store_path
        ).get(graph_id)
    except ValueError as error:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(error),
        ) from error
    if local_graph is not None:
        return local_graph

    from app.db.neo4j import create_neo4j_driver
    from app.repositories.data_governance.neo4j_knowledge_graph import (
        Neo4jKnowledgeGraphRepository,
    )

    driver = create_neo4j_driver(settings)
    try:
        payload_json = Neo4jKnowledgeGraphRepository(
            driver,
            settings.neo4j_database,
        ).get_payload_json(graph_id)
    finally:
        driver.close()

    if payload_json is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"知识图谱 {graph_id} 不存在",
        )
    try:
        graph = JobKnowledgeGraph.model_validate_json(payload_json)
        graph.validate_semantics().raise_for_errors()
    except (ValidationError, KnowledgeGraphValidationError) as error:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"知识图谱 {graph_id} 的存储内容未通过 v2.0 校验",
        ) from error
    return graph


@router.patch(
    "/knowledge-graphs/{graph_id}/role",
    response_model=JobKnowledgeGraph,
)
def update_knowledge_graph_role(
    graph_id: str,
    payload: dict[str, Any],
    current_user: AuthUser = Depends(get_current_user),
) -> JobKnowledgeGraph:
    require_graph_admin_role(current_user)
    return _governance_call(lambda: GraphGovernanceService(_repository()).update_role(graph_id, payload))


def add_knowledge_graph_skill(
    graph_id: str,
    payload: dict[str, Any],
    current_user: AuthUser = Depends(get_current_user),
) -> JobKnowledgeGraph:
    require_graph_admin_role(current_user)
    graph = _get_local_graph_for_edit(graph_id)
    _ensure_draft(graph)
    name = str(payload.get("name") or "").strip()
    if not name:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="技能名称不能为空",
        )
    graph_payload = graph.model_dump(mode="json")
    if any(str(skill.get("name") or "").strip() == name for skill in graph_payload["skills"]):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"技能 {name} 已存在",
        )
    graph_payload["skills"].append(
        {
            "id": _unique_skill_id(graph, name),
            "type": "skill",
            "name": name,
            "aliases": payload.get("aliases") or [],
            "category": payload.get("category") or "domain",
        }
    )
    updated = JobKnowledgeGraph.model_validate(graph_payload)
    updated.validate_semantics().raise_for_errors()
    _repository().replace_draft(updated)
    return updated


def delete_knowledge_graph_skill(
    graph_id: str,
    skill_id: str,
    current_user: AuthUser = Depends(get_current_user),
) -> JobKnowledgeGraph:
    require_graph_admin_role(current_user)
    graph = _get_local_graph_for_edit(graph_id)
    _ensure_draft(graph)
    graph_payload = graph.model_dump(mode="json")
    if not any(skill["id"] == skill_id for skill in graph_payload["skills"]):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"技能 {skill_id} 不存在",
        )
    referenced = [
        *[item["id"] for item in graph_payload["requirements"] if item["skill_id"] == skill_id],
        *[item["id"] for item in graph_payload["prerequisites"] if item["from_skill_id"] == skill_id or item["to_skill_id"] == skill_id],
        *[item["id"] for item in graph_payload["responsibility_skills"] if item["skill_id"] == skill_id],
    ]
    if referenced:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"技能 {skill_id} 仍被关系引用，不能直接删除",
        )
    graph_payload["skills"] = [
        skill for skill in graph_payload["skills"] if skill["id"] != skill_id
    ]
    updated = JobKnowledgeGraph.model_validate(graph_payload)
    updated.validate_semantics().raise_for_errors()
    _repository().replace_draft(updated)
    return updated


def _governance_call(operation: Any) -> Any:
    try:
        return operation()
    except KnowledgeGraphMutationNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except (KnowledgeGraphMutationConflictError, FileExistsError, PermissionError) as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except ValidationError as error:
        errors = error.errors(include_url=False, include_context=False, include_input=False)
        raise HTTPException(status_code=422, detail=errors) from error
    except KnowledgeGraphValidationError as error:
        details = [{"loc": [issue.path], "msg": f"{issue.code}: {issue.message}"} for issue in error.report.errors]
        raise HTTPException(status_code=422, detail=details) from error


@router.post("/knowledge-graphs/{graph_id}/drafts", response_model=JobKnowledgeGraph)
def create_graph_draft(graph_id: str, current_user: AuthUser = Depends(get_current_user)) -> JobKnowledgeGraph:
    require_graph_admin_role(current_user)
    return _governance_call(lambda: GraphGovernanceService(_repository()).create_draft(graph_id))


@router.delete("/knowledge-graphs/{graph_id}", status_code=204)
def remove_graph_draft(graph_id: str, current_user: AuthUser = Depends(get_current_user)) -> None:
    require_graph_admin_role(current_user)
    _governance_call(lambda: GraphGovernanceService(_repository()).delete_draft(graph_id))


@router.post("/knowledge-graphs/{graph_id}/collections/{collection}", response_model=JobKnowledgeGraph, status_code=201)
def create_graph_item(graph_id: str, collection: str, payload: dict[str, Any], current_user: AuthUser = Depends(get_current_user)) -> JobKnowledgeGraph:
    require_graph_admin_role(current_user)
    return _governance_call(lambda: GraphGovernanceService(_repository()).write_item(graph_id, collection, payload))


@router.patch("/knowledge-graphs/{graph_id}/collections/{collection}/{item_id}", response_model=JobKnowledgeGraph)
def edit_graph_item(graph_id: str, collection: str, item_id: str, payload: dict[str, Any], current_user: AuthUser = Depends(get_current_user)) -> JobKnowledgeGraph:
    require_graph_admin_role(current_user)
    return _governance_call(lambda: GraphGovernanceService(_repository()).write_item(graph_id, collection, payload, item_id))


@router.delete("/knowledge-graphs/{graph_id}/collections/{collection}/{item_id}", response_model=JobKnowledgeGraph)
def remove_graph_item(graph_id: str, collection: str, item_id: str, current_user: AuthUser = Depends(get_current_user)) -> JobKnowledgeGraph:
    require_graph_admin_role(current_user)
    return _governance_call(lambda: GraphGovernanceService(_repository()).delete_item(graph_id, collection, item_id))


@router.post(
    "/knowledge-graphs/{graph_id}/publish",
    response_model=KnowledgeGraphPublishResponse,
)
def publish_knowledge_graph(
    graph_id: str,
    current_user: AuthUser = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> KnowledgeGraphPublishResponse:
    require_graph_admin_role(current_user)
    repository = _repository()
    with repository.write_lock():
        graph = _get_local_graph_for_edit(graph_id)
        _ensure_draft(graph)
        _governance_call(lambda: GraphGovernanceService(_repository())._latest(graph_id, draft=True))
        graph_payload = graph.model_dump(mode="json")
        graph_payload["version_meta"] = {
            **graph_payload["version_meta"],
            "status": "published",
        }
        updated = JobKnowledgeGraph.model_validate(graph_payload)
        updated.validate_semantics().raise_for_errors()
        try:
            publication: JobCatalogPublication = publish_graph_to_job_catalog(session, updated)
        except JobCatalogPublishError as error:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error)) from error
        # Publish the retry-safe database projection first. If the atomic file
        # replacement fails, the source document remains a draft and this endpoint
        # can be retried; the catalogue publisher is intentionally idempotent.
        repository.replace_draft(updated, published_by=getattr(current_user, "id", None))
    warnings: list[str] = []
    try:
        _refresh_graph_projections(updated, warnings)
    except Exception:
        warnings.append("发布已保存，但图谱索引刷新失败；请刷新页面重试。")
    return KnowledgeGraphPublishResponse(graph=updated, catalog=publication.to_dict(), warnings=warnings)


@router.get(
    "/knowledge-graphs/{graph_id}/versions",
    response_model=KnowledgeGraphList,
)
def list_knowledge_graph_versions(
    graph_id: str,
    current_user: AuthUser = Depends(get_current_user),
) -> KnowledgeGraphList:
    """List every preserved immutable version for one canonical role."""

    require_graph_mutation_role(current_user)
    if not GRAPH_ID_PATTERN.fullmatch(graph_id):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"知识图谱 {graph_id} 不存在",
        )
    try:
        graphs = mutation_service.versions(graph_id)
    except KnowledgeGraphMutationNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(error),
        ) from error
    items = [graph_summary(graph) for graph in graphs]
    return KnowledgeGraphList(items=items, total=len(items))


@router.post(
    "/knowledge-graphs/{graph_id}/rollback",
    response_model=KnowledgeGraphRollbackResult,
)
def rollback_knowledge_graph(
    graph_id: str,
    payload: KnowledgeGraphRollbackRequest,
    current_user: AuthUser = Depends(get_current_user),
) -> KnowledgeGraphRollbackResult:
    """Restore historical content by appending another auditable draft."""

    require_graph_mutation_role(current_user)
    if not GRAPH_ID_PATTERN.fullmatch(graph_id):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"知识图谱 {graph_id} 不存在",
        )
    try:
        result = mutation_service.rollback(graph_id, payload.target_graph_id)
        _refresh_graph_projections(result.graph, result.warnings)
        return result
    except KnowledgeGraphMutationNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(error),
        ) from error
    except KnowledgeGraphMutationConflictError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error),
        ) from error
    except (ValidationError, KnowledgeGraphValidationError) as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="回退后的图谱未通过 KNOWLEDGE_GRAPH_SCHEMA.md v2.0 校验",
        ) from error


@router.patch(
    "/knowledge-graphs/{graph_id}/nodes/{node_id}",
    response_model=KnowledgeGraphMutationResult,
)
def update_knowledge_graph_node(
    graph_id: str,
    node_id: str,
    payload: KnowledgeGraphNodeUpdate,
    current_user: AuthUser = Depends(get_current_user),
) -> KnowledgeGraphMutationResult:
    """Edit a canonical node by appending a strictly validated draft version."""

    require_graph_mutation_role(current_user)
    if not GRAPH_ID_PATTERN.fullmatch(graph_id):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"知识图谱 {graph_id} 不存在",
        )
    try:
        result = mutation_service.update_node(graph_id, node_id, payload)
        _refresh_graph_projections(result.graph, result.warnings)
        return result
    except KnowledgeGraphMutationNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(error),
        ) from error
    except KnowledgeGraphMutationConflictError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error),
        ) from error
    except (ValidationError, KnowledgeGraphValidationError) as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="修改后的图谱未通过 KNOWLEDGE_GRAPH_SCHEMA.md v2.0 校验",
        ) from error


@router.delete(
    "/knowledge-graphs/{graph_id}/nodes/{node_id}",
    response_model=KnowledgeGraphMutationResult,
)
def delete_knowledge_graph_node(
    graph_id: str,
    node_id: str,
    current_user: AuthUser = Depends(get_current_user),
) -> KnowledgeGraphMutationResult:
    """Delete a node from the latest view by appending a draft version."""

    require_graph_mutation_role(current_user)
    if not GRAPH_ID_PATTERN.fullmatch(graph_id):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"知识图谱 {graph_id} 不存在",
        )
    try:
        result = mutation_service.delete_node(graph_id, node_id)
        _refresh_graph_projections(result.graph, result.warnings)
        return result
    except KnowledgeGraphMutationNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(error),
        ) from error
    except KnowledgeGraphMutationConflictError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error),
        ) from error
    except (ValidationError, KnowledgeGraphValidationError) as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="删除后的图谱未通过 KNOWLEDGE_GRAPH_SCHEMA.md v2.0 校验",
        ) from error


@router.get("/panorama", response_model=KnowledgeGraphProjection)
def get_panorama(
    scope: Literal["featured", "all"] = "featured",
) -> KnowledgeGraphProjection:
    """Return a featured or complete visual projection from local SQLite."""

    _refresh_local_graph_index()
    return graph_index.all_visual() if scope == "all" else graph_index.featured()


@router.get("/weights/roles/{role_id}/skills/{skill_id}/market")
def get_published_skill_market(
    role_id: str, skill_id: str, session: Session = Depends(get_db),
    current_user: AuthUser = Depends(get_current_user),
) -> dict:
    from app.services.data_governance.skill_weights import published_for_role
    from app.services.role_evolution.evolution_service import RoleEvolutionService, RoleEvolutionServiceError

    try:
        graph = published_for_role(_repository(), role_id)
    except LookupError as error:
        raise HTTPException(status_code=404, detail="未找到已发布的岗位") from error
    skill = next((s for s in graph.skills if s.id == skill_id), None)
    if skill is None or not any(r.skill_id == skill_id for r in graph.requirements):
        raise HTTPException(status_code=404, detail="该岗位的已发布要求中没有此技能")
    try:
        return RoleEvolutionService(session).published_skill_market(role_id, skill_id, skill.name, skill.aliases)
    except RoleEvolutionServiceError as error:
        raise HTTPException(status_code=error.http_status, detail=error.message) from error


@router.get("/skill-timeline")
def get_skill_timeline(node_id: str, current_user: AuthUser = Depends(get_current_user)) -> dict:
    """Return graph-version and source-evidence dates for a unified skill."""
    _refresh_local_graph_index()
    sources = graph_index.skill_sources(node_id)
    if sources is None:
        raise HTTPException(status_code=404, detail="技能节点不存在")
    from app.services.data_governance.graph_skill_timeline import build_skill_timeline
    versions = sync_manager.repository.all_versions()
    if current_user.role != ROLE_ADMIN:
        versions = tuple(g for g in versions if g.version_meta.status == "published")
    return build_skill_timeline(node_id, sources, versions)


@router.get("/subgraph")
async def get_subgraph() -> None:
    not_implemented("graph", "subgraph")


@router.get("/neighbors/{node_id}")
async def get_neighbors(node_id: str) -> None:
    not_implemented("graph", "neighbors")


@router.get("/search", response_model=KnowledgeGraphSearchResult)
def search_graph(
    q: str = "",
    node_id: str | None = None,
    depth: int = 2,
) -> KnowledgeGraphSearchResult:
    """Search roles, responsibilities and skills; optionally return two hops."""

    if depth < 0 or depth > 2:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="图谱搜索深度只允许 0、1 或 2",
        )
    _refresh_local_graph_index()
    matches = graph_index.search(q)
    projection = graph_index.two_hop(node_id, depth) if node_id else None
    if node_id and projection is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"知识图谱节点 {node_id} 不存在",
        )
    return KnowledgeGraphSearchResult(
        query=q,
        depth=depth,
        matches=matches,
        graph=projection,
    )


@router.get("/path")
async def get_path() -> None:
    not_implemented("graph", "path")


@router.get("/nodes/{node_id}")
async def get_node(node_id: str) -> None:
    not_implemented("graph", "nodes.detail")


@router.get("/relations/{relation_id}/evidences")
async def get_relation_evidences(relation_id: str) -> None:
    not_implemented("graph", "relations.evidences")
