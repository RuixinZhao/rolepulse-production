"""Lossless local persistence for schema-v2 knowledge-graph documents."""

from __future__ import annotations

import json
import os
import re
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock, local
from typing import Iterable

from pydantic import ValidationError

from app.schemas.data_governance.knowledge_graph import (
    GRAPH_ID_PATTERN,
    JobKnowledgeGraph,
    KnowledgeGraphValidationError,
)


_PROCESS_LOCK = RLock()
_HELD_ROOTS = local()


@contextmanager
def _interprocess_lock(path: Path):
    with path.open("a+b") as handle:
        if os.name == "nt":
            import msvcrt
            if handle.seek(0, os.SEEK_END) == 0:
                handle.write(b"0")
                handle.flush()
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
            try:
                yield
            finally:
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(handle, fcntl.LOCK_UN)


class FileKnowledgeGraphRepository:
    """Store each immutable graph version as one exact v2.0 JSON document."""

    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    @contextmanager
    def write_lock(self):
        """Serialize version allocation, file replacement and catalogue publication."""
        with _PROCESS_LOCK:
            held = getattr(_HELD_ROOTS, "roots", set())
            if self.root in held:
                yield
                return
            self.root.mkdir(parents=True, exist_ok=True)
            with _interprocess_lock(self.root / ".evolution-publication.lock"):
                _HELD_ROOTS.roots = held | {self.root}
                try:
                    yield
                finally:
                    _HELD_ROOTS.roots = held

    def weight_intent_path(self, role_id: str) -> Path:
        if not re.fullmatch(r"role_[a-z0-9]+(?:_[a-z0-9]+)*", role_id):
            raise ValueError("无效岗位编号")
        return self.root / ".sync" / "weight-intents" / f"{role_id}.json"

    def _check_reservation(self, graph: JobKnowledgeGraph, request_key: str | None = None) -> None:
        path = self.weight_intent_path(graph.role.id)
        if path.exists():
            intent = json.loads(path.read_text(encoding="utf-8"))
            if not request_key or intent["request_key"] != request_key:
                raise FileExistsError("此岗位有待完成的权重发布，请先在权重中心重试发布")

    @staticmethod
    def write_json(path: Path, payload: dict) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(f".{path.name}.tmp")
        with temporary.open("w", encoding="utf-8") as stream:
            json.dump(payload, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        temporary.replace(path)

    def _receipt_path(self, graph_id: str) -> Path:
        return self.root / ".sync" / "publications" / f"{graph_id}.json"

    def publication_record(self, graph: JobKnowledgeGraph) -> dict:
        path = self._receipt_path(graph.graph_id)
        if graph.version_meta.status != "published" or not path.exists():
            return {}
        return json.loads(path.read_text(encoding="utf-8"))

    def _record_publication(self, graph: JobKnowledgeGraph, *, actor: str | None, reason: str | None = None, request_key: str | None = None) -> None:
        self.write_json(self._receipt_path(graph.graph_id), {
            "graph_id": graph.graph_id,
            "published_at": datetime.now(timezone.utc).isoformat(),
            "actor_id": actor, "reason": reason, "request_key": request_key,
        })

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

        if not re.fullmatch(r"role_[a-z0-9]+(?:_[a-z0-9]+)*", role_id):
            return ()
        versions = []
        slug = role_id.removeprefix("role_")
        for path in self.root.glob(f"{slug}_v*.json"):
            match = GRAPH_ID_PATTERN.fullmatch(path.stem)
            if match and match["role_name"] == slug:
                graph = self.get(path.stem)
                if graph:
                    versions.append(graph)
        return tuple(sorted(versions, key=lambda g: g.version_meta.content_version, reverse=True))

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
        with self.write_lock():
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

    def save(self, graph: JobKnowledgeGraph, *, publication: dict | None = None) -> Path:
        validated = self._validate(graph.model_dump(mode="json"))
        path = self._path(validated.graph_id)
        payload = validated.model_dump(mode="json")
        with self.write_lock():
            self._check_reservation(validated, (publication or {}).get("request_key"))
            if path.exists():
                if self.get(graph.graph_id) != validated:
                    raise FileExistsError(f"图谱版本 {validated.graph_id} 已存在且内容不同")
                return path
            if publication:
                self._record_publication(validated, **publication)
            self.write_json(path, payload)
        return path

    def replace_draft(self, graph: JobKnowledgeGraph, *, published_by: str | None = None) -> Path:
        validated = self._validate(graph.model_dump(mode="json"))
        path = self._path(validated.graph_id)
        with self.write_lock():
            self._check_reservation(validated)
            existing = self.get(validated.graph_id)
            if existing is None:
                raise FileNotFoundError(f"知识图谱 {validated.graph_id} 不存在")
            if existing.version_meta.status != "draft":
                raise PermissionError("已发布图谱不可直接修改，请先创建新草稿版本")
            if validated.version_meta.status == "published":
                self._record_publication(validated, actor=published_by)
            self.write_json(path, validated.model_dump(mode="json"))
        return path

    def delete_draft(self, graph_id: str) -> None:
        with self.write_lock():
            graph = self.get(graph_id)
            if graph is None:
                raise FileNotFoundError(f"知识图谱 {graph_id} 不存在")
            self._check_reservation(graph)
            if graph.version_meta.status != "draft":
                raise PermissionError("已发布图谱不可删除")
            self._path(graph_id).unlink()

    def save_many(
        self,
        graphs: Iterable[JobKnowledgeGraph],
    ) -> tuple[Path, ...]:
        return tuple(self.save(graph) for graph in graphs)


__all__ = ["FileKnowledgeGraphRepository"]
