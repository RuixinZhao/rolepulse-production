"""Background synchronization from governed JDs through a selected model."""

from __future__ import annotations

from copy import deepcopy
import asyncio
from datetime import datetime, timezone
import json
from pathlib import Path
from threading import RLock
from typing import Any, Callable
from uuid import uuid4

from app.core.config import Settings
from app.integrations.spark import SparkClient, SparkWebSocketClient
from app.repositories.data_governance.file_knowledge_graph import (
    FileKnowledgeGraphRepository,
)
from app.repositories.data_governance.knowledge_graph_source import (
    KnowledgeGraphSourceRepository,
)
from app.repositories.data_governance.local_knowledge_graph_index import (
    LocalKnowledgeGraphIndex,
)
from app.schemas.data_governance.knowledge_graph import JobKnowledgeGraph
from app.schemas.data_governance.knowledge_graph_sync import (
    KnowledgeGraphSyncTask,
)
from app.services.data_governance.spark_knowledge_graph import (
    JsonGeneratingClient,
    RoleCandidate,
    build_evidence_catalog,
    finalize_role_graph,
    graph_content_is_unchanged,
    select_role_candidates,
    synthesize_role_draft,
)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def graph_summary(graph: JobKnowledgeGraph) -> dict[str, Any]:
    return {
        "graph_id": graph.graph_id,
        "role_id": graph.role.id,
        "role_name": graph.role.name,
        "status": graph.version_meta.status,
        "content_version": graph.version_meta.content_version,
        "created_at": graph.version_meta.created_at,
        "responsibility_count": len(graph.responsibilities),
        "skill_count": len(graph.skills),
        "evidence_count": len(graph.evidences),
    }


class KnowledgeGraphSyncManager:
    def __init__(
        self,
        settings: Settings,
        *,
        repository: FileKnowledgeGraphRepository | None = None,
        client_factory: Callable[[], JsonGeneratingClient] | None = None,
    ) -> None:
        self._settings = settings
        self._repository = repository or FileKnowledgeGraphRepository(
            settings.knowledge_graph_store_path
        )
        self._client_factory = client_factory or self._default_client
        self._tasks: dict[str, dict[str, Any]] = {}
        self._lock = RLock()

    @property
    def repository(self) -> FileKnowledgeGraphRepository:
        return self._repository

    @property
    def source(self) -> str:
        source = self._settings.knowledge_graph_sync_source
        if source not in {"auto", "postgresql", "file"}:
            raise ValueError("KNOWLEDGE_GRAPH_SYNC_SOURCE 必须为 auto、postgresql 或 file")
        if source == "auto":
            return "postgresql" if (
                self._settings.database_url.startswith(("postgresql", "postgres"))
                or self._settings.governance_storage_enabled
            ) else "file"
        return source

    def _default_client(self) -> JsonGeneratingClient:
        transport = self._settings.spark_transport.strip().lower()
        if transport not in {"auto", "http", "websocket"}:
            raise ValueError(
                "SPARK_TRANSPORT 只能是 auto、http 或 websocket"
            )
        if transport in {"auto", "http"} and (
            self._settings.spark_api_password.strip()
        ):
            return SparkClient(
                api_password=self._settings.spark_api_password,
                base_url=self._settings.spark_api_base_url,
                model=self._settings.spark_model,
                timeout_seconds=self._settings.spark_timeout_seconds,
                max_tokens=self._settings.spark_max_tokens,
                max_retries=self._settings.spark_max_retries,
            )
        if transport == "http":
            return SparkClient(
                api_password=self._settings.spark_api_password,
                base_url=self._settings.spark_api_base_url,
                model=self._settings.spark_model,
            )
        return SparkWebSocketClient(
            app_id=self._settings.spark_app_id,
            api_key=self._settings.spark_api_key,
            api_secret=self._settings.spark_api_secret,
            ws_url=self._settings.spark_ws_url,
            domain=self._settings.spark_ws_domain,
            timeout_seconds=self._settings.spark_timeout_seconds,
            max_tokens=self._settings.spark_max_tokens,
            max_retries=self._settings.spark_max_retries,
        )

    def create_task(self) -> KnowledgeGraphSyncTask:
        with self._lock:
            for task in self._tasks.values():
                if task["status"] in {"queued", "running"}:
                    raise RuntimeError("已有知识图谱同步任务正在运行")
            task_id = f"kg_sync_{uuid4().hex[:12]}"
            task = {
                "task_id": task_id,
                "status": "queued",
                "source": self.source,
                "progress": 0,
                "message": "同步任务已创建",
                "current_role": None,
                "input_record_count": 0,
                "candidate_role_count": 0,
                "generated_count": 0,
                "unchanged_count": 0,
                "excluded_record_count": 0,
                "graph_ids": [],
                "role_errors": {},
                "created_at": _now(),
                "finished_at": None,
            }
            self._tasks[task_id] = task
            self._persist_task(task_id)
            return KnowledgeGraphSyncTask.model_validate(deepcopy(task))

    def _persist_task(self, task_id: str) -> None:
        path = self._repository.root / ".sync" / "tasks" / f"{task_id}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".tmp")
        temporary.write_text(
            json.dumps(self._tasks[task_id], ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        temporary.replace(path)

    def get_task(self, task_id: str) -> KnowledgeGraphSyncTask | None:
        with self._lock:
            task = self._tasks.get(task_id)
            if task is None:
                # Never use a caller-supplied path as a task file name.
                if not task_id.startswith("kg_sync_") or not task_id.removeprefix("kg_sync_").isalnum():
                    return None
                path = self._repository.root / ".sync" / "tasks" / f"{task_id}.json"
                if not path.is_file():
                    return None
                task = KnowledgeGraphSyncTask.model_validate_json(path.read_text(encoding="utf-8"))
                if task.status in {"queued", "running"}:
                    task = task.model_copy(update={
                        "status": "failed", "finished_at": _now(),
                        "message": "同步进程已重启；已保存的图谱版本保留，请重新创建任务",
                    })
                return task
            return KnowledgeGraphSyncTask.model_validate(deepcopy(task))

    def _update(self, task_id: str, **values: Any) -> None:
        with self._lock:
            self._tasks[task_id].update(values)
            self._persist_task(task_id)

    def _load_source(self) -> dict[str, Any]:
        if self.source == "postgresql":
            repository = None
            try:
                repository = KnowledgeGraphSourceRepository(
                    self._settings.governance_storage_database_url
                )
                return repository.load()
            except Exception as error:
                # A failed database read must not silently substitute stale files
                # or disclose database credentials through a driver exception.
                raise RuntimeError("读取 PostgreSQL 治理数据失败，请检查连接与数据库迁移") from error
            finally:
                if repository is not None:
                    repository.close()
        path = self._settings.governed_jds_path
        if not path.is_file():
            raise FileNotFoundError(f"治理数据文件不存在：{path}")
        value = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(value, dict):
            raise ValueError("governed_jds.json 顶层必须是对象")
        return value

    def mirror_graph(self, graph: JobKnowledgeGraph) -> None:
        """Mirror one validated immutable graph version into Neo4j."""

        if not self._settings.knowledge_graph_sync_neo4j:
            return
        from app.db.neo4j import create_neo4j_driver
        from app.repositories.data_governance.neo4j_knowledge_graph import (
            Neo4jKnowledgeGraphRepository,
        )
        from app.services.data_governance.knowledge_graph_import import (
            KnowledgeGraphImportService,
        )

        driver = create_neo4j_driver(self._settings)
        try:
            repository = Neo4jKnowledgeGraphRepository(
                driver,
                self._settings.neo4j_database,
            )
            repository.ensure_schema()
            KnowledgeGraphImportService(repository).import_graph(graph)
        finally:
            driver.close()

    async def run_task(self, task_id: str) -> None:
        client = None
        self._update(
            task_id,
            status="running",
            progress=3,
            message=f"正在读取{'PostgreSQL' if self.source == 'postgresql' else '文件'}治理 JD 数据",
        )
        try:
            payload = await asyncio.to_thread(self._load_source)
            candidates, excluded = select_role_candidates(payload)
            self._update(
                task_id,
                input_record_count=len(payload.get("records", [])),
                candidate_role_count=len(candidates),
                excluded_record_count=len(excluded),
                progress=8,
                message=f"发现 {len(candidates)} 个标准岗位",
            )
            if not candidates:
                raise ValueError("没有治理记录通过岗位图谱同步门禁")
            client = self._client_factory()
            role_errors: dict[str, str] = {}
            graph_ids: list[str] = []
            generated_count = 0
            unchanged_count = 0
            completed_count = 0
            semaphore = asyncio.Semaphore(self._settings.knowledge_graph_sync_concurrency)

            async def process(candidate: RoleCandidate) -> None:
                nonlocal generated_count, unchanged_count, completed_count
                self._update(
                    task_id,
                    current_role=candidate.title,
                    message=f"星火正在总结岗位：{candidate.title}",
                )
                try:
                    previous = self._repository.latest_for_source_role(
                        candidate.role_id, candidate.title
                    )
                    catalog = build_evidence_catalog(candidate)
                    draft = await synthesize_role_draft(
                        client,
                        candidate,
                        catalog,
                    )
                    synthesized = finalize_role_graph(
                        candidate=candidate,
                        catalog=catalog,
                        draft=draft,
                        previous=previous,
                    )
                    if (
                        previous is not None
                        and graph_content_is_unchanged(
                            previous,
                            synthesized.graph,
                        )
                    ):
                        unchanged_count += 1
                        graph_ids.append(previous.graph_id)
                        saved_graph = previous
                    else:
                        self._repository.save(synthesized.graph)
                        generated_count += 1
                        graph_ids.append(synthesized.graph.graph_id)
                        saved_graph = synthesized.graph
                    if candidate.role_id:
                        self._repository.bind_source_role(candidate.role_id, saved_graph.role.id)
                    # Retrying unchanged versions also repairs a failed mirror.
                    await asyncio.to_thread(self.mirror_graph, saved_graph)
                except Exception as error:
                    role_errors[candidate.title] = str(error)
                completed_count += 1
                self._update(
                    task_id,
                    progress=8 + int(completed_count / len(candidates) * 86),
                    generated_count=generated_count,
                    unchanged_count=unchanged_count,
                    graph_ids=graph_ids,
                    role_errors=role_errors,
                )

            async def bounded_process(candidate: RoleCandidate) -> None:
                async with semaphore:
                    await process(candidate)

            await asyncio.gather(*(bounded_process(candidate) for candidate in candidates))

            # A completed task is immediately queryable without waiting for the
            # next panorama request to rebuild its SQLite projection.
            await asyncio.to_thread(
                LocalKnowledgeGraphIndex(self._settings.knowledge_graph_index_path).refresh,
                self._repository.latest(),
            )
            failed_count = len(role_errors)
            if failed_count == len(candidates):
                final_status = "failed"
                message = "所有岗位图谱均生成失败"
            elif failed_count:
                final_status = "partial"
                message = (
                    f"同步完成：生成 {generated_count} 个，"
                    f"未变化 {unchanged_count} 个，失败 {failed_count} 个"
                )
            else:
                final_status = "succeeded"
                message = (
                    f"同步完成：生成 {generated_count} 个，"
                    f"未变化 {unchanged_count} 个"
                )
            self._update(
                task_id,
                status=final_status,
                progress=100,
                message=message,
                current_role=None,
                finished_at=_now(),
            )
        except Exception as error:
            self._update(
                task_id,
                status="failed",
                progress=100,
                message=str(error),
                current_role=None,
                finished_at=_now(),
            )
        finally:
            if isinstance(client, SparkClient):
                await client.aclose()


__all__ = ["KnowledgeGraphSyncManager", "graph_summary"]
