"""Lossless local persistence for schema-v2 knowledge-graph documents."""

from __future__ import annotations

import json
from pathlib import Path
from threading import RLock
from typing import Iterable

from pydantic import ValidationError

from app.schemas.data_governance.knowledge_graph import (
    JobKnowledgeGraph,
    KnowledgeGraphValidationError,
)


class FileKnowledgeGraphRepository:
    """Store each immutable graph version as one exact v2.0 JSON document."""

    def __init__(self, root: Path) -> None:
        self._root = root.resolve()
        self._lock = RLock()

    @property
    def root(self) -> Path:
        return self._root

    def _path(self, graph_id: str) -> Path:
        return self._root / f"{graph_id}.json"

    @staticmethod
    def _validate(payload: object) -> JobKnowledgeGraph:
        graph = JobKnowledgeGraph.model_validate(payload)
        graph.validate_semantics().raise_for_errors()
        return graph

    def get(self, graph_id: str) -> JobKnowledgeGraph | None:
        path = self._path(graph_id)
        if not path.is_file():
            return None
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            return self._validate(payload)
        except (
            OSError,
            UnicodeError,
            json.JSONDecodeError,
            ValidationError,
            KnowledgeGraphValidationError,
        ) as error:
            raise ValueError(
                f"知识图谱 {graph_id} 的本地内容未通过 v2.0 校验"
            ) from error

    def all_versions(self) -> tuple[JobKnowledgeGraph, ...]:
        if not self._root.is_dir():
            return ()
        graphs: list[JobKnowledgeGraph] = []
        for path in sorted(self._root.glob("*.json")):
            graph = self.get(path.stem)
            if graph is not None:
                graphs.append(graph)
        return tuple(graphs)

    def latest(self) -> tuple[JobKnowledgeGraph, ...]:
        latest_by_role: dict[str, JobKnowledgeGraph] = {}
        for graph in self.all_versions():
            current = latest_by_role.get(graph.role.id)
            if (
                current is None
                or graph.version_meta.content_version
                > current.version_meta.content_version
            ):
                latest_by_role[graph.role.id] = graph
        return tuple(
            sorted(
                latest_by_role.values(),
                key=lambda graph: (graph.role.name, graph.role.id),
            )
        )

    def latest_by_role_name(
        self,
        role_name: str,
    ) -> JobKnowledgeGraph | None:
        matches = [
            graph for graph in self.latest() if graph.role.name == role_name
        ]
        if not matches:
            return None
        if len(matches) > 1:
            raise ValueError(f"岗位名称 {role_name!r} 对应多个 role.id")
        return matches[0]

    def versions_for_role(self, role_id: str) -> tuple[JobKnowledgeGraph, ...]:
        """Return every immutable version for one stable canonical role ID."""

        return tuple(sorted(
            (
                graph
                for graph in self.all_versions()
                if graph.role.id == role_id
            ),
            key=lambda graph: graph.version_meta.content_version,
            reverse=True,
        ))

    def _source_bindings(self) -> dict[str, str]:
        path = self._root / ".sync" / "source-role-bindings.json"
        if not path.exists():
            return {}
        bindings = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(bindings, dict) or not all(
            isinstance(key, str) and isinstance(value, str)
            for key, value in bindings.items()
        ):
            raise ValueError("图谱来源岗位绑定文件无效")
        return bindings

    def latest_for_source_role(
        self, source_role_id: str | None, role_name: str,
    ) -> JobKnowledgeGraph | None:
        bindings: dict[str, str] = {}
        if source_role_id:
            bindings = self._source_bindings()
            graph_role_id = bindings.get(source_role_id, source_role_id)
            if source_role_id not in bindings and graph_role_id in bindings.values():
                raise ValueError("图谱岗位已绑定其他标准岗位，需要人工审核")
            versions = self.versions_for_role(graph_role_id)
            if versions:
                return versions[0]
            if source_role_id in bindings:
                raise ValueError("来源岗位绑定的图谱版本不存在，请恢复图谱备份")
        # Bootstrap legacy graphs once, then persist the ID association. Future
        # canonical renames resolve through IDs and keep immutable graph history.
        legacy = self.latest_by_role_name(role_name)
        if source_role_id and legacy and legacy.role.id in bindings.values():
            raise ValueError("同名图谱已绑定其他标准岗位，需要人工审核")
        return legacy

    def bind_source_role(self, source_role_id: str, graph_role_id: str) -> None:
        with self._lock:
            bindings = self._source_bindings()
            if bindings.get(source_role_id) == graph_role_id:
                return
            if source_role_id in bindings or graph_role_id in bindings.values():
                raise ValueError("来源岗位与图谱岗位绑定冲突，需要人工审核")
            bindings[source_role_id] = graph_role_id
            path = self._root / ".sync" / "source-role-bindings.json"
            path.parent.mkdir(parents=True, exist_ok=True)
            temporary = path.with_suffix(".tmp")
            temporary.write_text(
                json.dumps(bindings, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            temporary.replace(path)

    def save(self, graph: JobKnowledgeGraph) -> Path:
        validated = self._validate(graph.model_dump(mode="json"))
        path = self._path(validated.graph_id)
        payload = (
            json.dumps(
                validated.model_dump(mode="json"),
                ensure_ascii=False,
                indent=2,
            )
            + "\n"
        )
        with self._lock:
            self._root.mkdir(parents=True, exist_ok=True)
            if path.exists():
                existing = path.read_text(encoding="utf-8")
                if existing != payload:
                    raise FileExistsError(
                        f"图谱版本 {validated.graph_id} 已存在且内容不同"
                    )
                return path
            temporary = path.with_name(f".{path.name}.tmp")
            temporary.write_text(payload, encoding="utf-8")
            temporary.replace(path)
        return path

    def replace_draft(self, graph: JobKnowledgeGraph) -> Path:
        validated = self._validate(graph.model_dump(mode="json"))
        path = self._path(validated.graph_id)
        existing = self.get(validated.graph_id)
        if existing is None:
            raise FileNotFoundError(f"知识图谱 {validated.graph_id} 不存在")
        if existing.version_meta.status != "draft":
            raise PermissionError("已发布图谱不可直接修改，请先创建新草稿版本")
        payload = (
            json.dumps(
                validated.model_dump(mode="json"),
                ensure_ascii=False,
                indent=2,
            )
            + "\n"
        )
        with self._lock:
            temporary = path.with_name(f".{path.name}.tmp")
            temporary.write_text(payload, encoding="utf-8")
            temporary.replace(path)
        return path

    def delete_draft(self, graph_id: str) -> None:
        graph = self.get(graph_id)
        if graph is None:
            raise FileNotFoundError(f"知识图谱 {graph_id} 不存在")
        if graph.version_meta.status != "draft":
            raise PermissionError("已发布图谱不可删除")
        with self._lock:
            self._path(graph_id).unlink()

    def save_many(
        self,
        graphs: Iterable[JobKnowledgeGraph],
    ) -> tuple[Path, ...]:
        return tuple(self.save(graph) for graph in graphs)


__all__ = ["FileKnowledgeGraphRepository"]
