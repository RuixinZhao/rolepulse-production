"""SQLite index for fast local panorama and two-hop graph queries.

The immutable schema-v2 JSON files remain the source of truth.  This index
stores an exact validated JSON payload for every latest role graph and derives
searchable nodes/edges without changing the canonical document shape.
"""

from __future__ import annotations

from collections import defaultdict
from hashlib import sha256
import json
from math import log2
from pathlib import Path
import sqlite3
from threading import RLock
import unicodedata
from urllib.parse import quote

from app.schemas.data_governance.knowledge_graph import JobKnowledgeGraph
from app.schemas.data_governance.knowledge_graph_projection import (
    KnowledgeGraphProjection,
    KnowledgeGraphProjectionEdge,
    KnowledgeGraphProjectionNode,
    KnowledgeGraphSearchMatch,
)


def _normalized(value: str) -> str:
    return " ".join(
        unicodedata.normalize("NFKC", value).strip().lower().split()
    )


def _view_id(kind: str, *parts: str) -> str:
    return f"{kind}:" + ":".join(quote(part, safe="") for part in parts)


class LocalKnowledgeGraphIndex:
    """Persist and query a lossless local SQLite projection of v2.0 graphs."""

    def __init__(self, path: Path) -> None:
        self._path = path.resolve()
        self._lock = RLock()

    @property
    def path(self) -> Path:
        return self._path

    def _connect(self) -> sqlite3.Connection:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self._path, timeout=15)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("PRAGMA synchronous=NORMAL")
        connection.execute("PRAGMA foreign_keys=ON")
        self._ensure_schema(connection)
        return connection

    @staticmethod
    def _ensure_schema(connection: sqlite3.Connection) -> None:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS graph_index_metadata (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS graph_documents (
                graph_id TEXT PRIMARY KEY,
                role_id TEXT NOT NULL,
                role_name TEXT NOT NULL,
                content_version INTEGER NOT NULL,
                status TEXT NOT NULL,
                created_at TEXT NOT NULL,
                payload_json TEXT NOT NULL,
                payload_sha256 TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS ix_graph_documents_role
                ON graph_documents(role_id, content_version);
            CREATE TABLE IF NOT EXISTS graph_nodes (
                node_id TEXT PRIMARY KEY,
                kind TEXT NOT NULL,
                label TEXT NOT NULL,
                normalized_label TEXT NOT NULL,
                search_text TEXT NOT NULL,
                external INTEGER NOT NULL DEFAULT 0,
                properties_json TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS ix_graph_nodes_kind_label
                ON graph_nodes(kind, normalized_label);
            CREATE TABLE IF NOT EXISTS graph_node_sources (
                node_id TEXT NOT NULL REFERENCES graph_nodes(node_id)
                    ON DELETE CASCADE,
                graph_id TEXT NOT NULL REFERENCES graph_documents(graph_id)
                    ON DELETE CASCADE,
                source_id TEXT NOT NULL,
                PRIMARY KEY (node_id, graph_id, source_id)
            );
            CREATE INDEX IF NOT EXISTS ix_graph_node_sources_graph
                ON graph_node_sources(graph_id, node_id);
            CREATE TABLE IF NOT EXISTS graph_edges (
                edge_id TEXT PRIMARY KEY,
                kind TEXT NOT NULL,
                source_id TEXT NOT NULL REFERENCES graph_nodes(node_id)
                    ON DELETE CASCADE,
                target_id TEXT NOT NULL REFERENCES graph_nodes(node_id)
                    ON DELETE CASCADE,
                graph_id TEXT NOT NULL REFERENCES graph_documents(graph_id)
                    ON DELETE CASCADE,
                evidence_ids_json TEXT NOT NULL,
                properties_json TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS ix_graph_edges_source
                ON graph_edges(source_id, kind);
            CREATE INDEX IF NOT EXISTS ix_graph_edges_target
                ON graph_edges(target_id, kind);
            CREATE INDEX IF NOT EXISTS ix_graph_edges_graph
                ON graph_edges(graph_id, kind);
            """
        )

    @staticmethod
    def _signature(graphs: tuple[JobKnowledgeGraph, ...]) -> str:
        # Drafts may be edited in place, so IDs alone cannot detect changes.
        digest = sha256()
        for graph in sorted(graphs, key=lambda item: item.graph_id):
            digest.update(graph.model_dump_json().encode("utf-8"))
            digest.update(b"\n")
        return digest.hexdigest()

    def refresh(self, graphs: tuple[JobKnowledgeGraph, ...]) -> bool:
        """Atomically rebuild the index when the immutable version set changes."""

        signature = self._signature(graphs)
        with self._lock, self._connect() as connection:
            current = connection.execute(
                "SELECT value FROM graph_index_metadata WHERE key='source_signature'"
            ).fetchone()
            if current is not None and current["value"] == signature:
                return False

            nodes: dict[str, dict[str, object]] = {}
            sources: set[tuple[str, str, str]] = set()
            edges: list[tuple[str, str, str, str, str, str, str]] = []
            role_node_by_source = {
                graph.role.id: _view_id("role", graph.graph_id)
                for graph in graphs
            }

            def add_node(
                node_id: str,
                kind: str,
                label: str,
                graph_id: str,
                source_id: str,
                properties: dict[str, object],
                *,
                external: bool = False,
                search_parts: tuple[str, ...] = (),
            ) -> None:
                existing = nodes.get(node_id)
                aliases = list(properties.get("aliases", []))
                if existing is None:
                    nodes[node_id] = {
                        "kind": kind,
                        "label": label,
                        "external": external,
                        "properties": dict(properties),
                        "search_parts": {label, *search_parts, *aliases},
                    }
                else:
                    existing["external"] = bool(existing["external"]) and external
                    existing_parts = existing["search_parts"]
                    if isinstance(existing_parts, set):
                        existing_parts.update((label, *search_parts, *aliases))
                    existing_properties = existing["properties"]
                    if isinstance(existing_properties, dict) and aliases:
                        merged = list(existing_properties.get("aliases", []))
                        for alias in aliases:
                            if alias not in merged:
                                merged.append(alias)
                        existing_properties["aliases"] = merged
                sources.add((node_id, graph_id, source_id))

            def add_edge(
                edge_id: str,
                kind: str,
                source_id: str,
                target_id: str,
                graph_id: str,
                evidence_ids: list[str],
                properties: dict[str, object],
            ) -> None:
                edges.append((
                    edge_id,
                    kind,
                    source_id,
                    target_id,
                    graph_id,
                    json.dumps(evidence_ids, ensure_ascii=False),
                    json.dumps(properties, ensure_ascii=False, sort_keys=True),
                ))

            for graph in graphs:
                role_id = _view_id("role", graph.graph_id)
                add_node(
                    role_id,
                    "role",
                    graph.role.name,
                    graph.graph_id,
                    graph.role.id,
                    {
                        "definition": graph.role.definition,
                        "industries": graph.role.industries,
                        "status": graph.version_meta.status,
                    },
                    search_parts=(graph.role.definition, *graph.role.industries),
                )

            for graph in graphs:
                role_id = _view_id("role", graph.graph_id)
                skill_ids = {
                    skill.id: _view_id("skill", _normalized(skill.name))
                    for skill in graph.skills
                }
                responsibility_ids = {
                    item.id: _view_id("responsibility", graph.graph_id, item.id)
                    for item in graph.responsibilities
                }

                for skill in graph.skills:
                    add_node(
                        skill_ids[skill.id],
                        "skill",
                        skill.name,
                        graph.graph_id,
                        skill.id,
                        {
                            "aliases": skill.aliases,
                            "category": skill.category,
                        },
                        search_parts=tuple(skill.aliases),
                    )
                for responsibility in graph.responsibilities:
                    node_id = responsibility_ids[responsibility.id]
                    add_node(
                        node_id,
                        "responsibility",
                        responsibility.name,
                        graph.graph_id,
                        responsibility.id,
                        {
                            "description": responsibility.description,
                            "evidence_ids": responsibility.evidence_ids,
                        },
                        search_parts=(responsibility.description,),
                    )
                    add_edge(
                        _view_id("role-responsibility", graph.graph_id, responsibility.id),
                        "role_responsibility",
                        role_id,
                        node_id,
                        graph.graph_id,
                        responsibility.evidence_ids,
                        {},
                    )
                for requirement in graph.requirements:
                    target_id = skill_ids.get(requirement.skill_id)
                    if target_id is None:
                        continue
                    add_edge(
                        _view_id("requirement", graph.graph_id, requirement.id),
                        "requirement",
                        role_id,
                        target_id,
                        graph.graph_id,
                        requirement.evidence_ids,
                        {
                            "required_level": requirement.required_level,
                            "requirement_type": requirement.requirement_type,
                            "weight": requirement.weight,
                        },
                    )
                for prerequisite in graph.prerequisites:
                    source_id = skill_ids.get(prerequisite.from_skill_id)
                    target_id = skill_ids.get(prerequisite.to_skill_id)
                    if source_id is None or target_id is None:
                        continue
                    add_edge(
                        _view_id("prerequisite", graph.graph_id, prerequisite.id),
                        "prerequisite",
                        source_id,
                        target_id,
                        graph.graph_id,
                        prerequisite.evidence_ids,
                        {},
                    )
                for relation in graph.responsibility_skills:
                    source_id = responsibility_ids.get(relation.responsibility_id)
                    target_id = skill_ids.get(relation.skill_id)
                    if source_id is None or target_id is None:
                        continue
                    add_edge(
                        _view_id("responsibility-skill", graph.graph_id, relation.id),
                        "responsibility_skill",
                        source_id,
                        target_id,
                        graph.graph_id,
                        [],
                        {},
                    )
                for relation in graph.related_roles:
                    target_id = role_node_by_source.get(relation.to_role_id)
                    if target_id is None:
                        target_id = _view_id("external-role", relation.to_role_id)
                        add_node(
                            target_id,
                            "role",
                            relation.to_role_id,
                            graph.graph_id,
                            relation.to_role_id,
                            {"relation_note": relation.note},
                            external=True,
                        )
                    add_edge(
                        _view_id("related-role", graph.graph_id, relation.id),
                        "related_role",
                        role_id,
                        target_id,
                        graph.graph_id,
                        relation.evidence_ids,
                        {
                            "relation_type": relation.relation_type,
                            "similarity": relation.similarity,
                            "note": relation.note,
                        },
                    )

            connection.execute("BEGIN IMMEDIATE")
            connection.execute("DELETE FROM graph_edges")
            connection.execute("DELETE FROM graph_node_sources")
            connection.execute("DELETE FROM graph_nodes")
            connection.execute("DELETE FROM graph_documents")
            for graph in graphs:
                payload = json.dumps(
                    graph.model_dump(mode="json"),
                    ensure_ascii=False,
                    separators=(",", ":"),
                    sort_keys=True,
                )
                connection.execute(
                    """
                    INSERT INTO graph_documents VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        graph.graph_id,
                        graph.role.id,
                        graph.role.name,
                        graph.version_meta.content_version,
                        graph.version_meta.status,
                        graph.version_meta.created_at,
                        payload,
                        sha256(payload.encode("utf-8")).hexdigest(),
                    ),
                )
            for node_id, node in nodes.items():
                search_parts = node["search_parts"]
                searchable = " ".join(sorted(
                    _normalized(str(part))
                    for part in search_parts
                    if str(part).strip()
                )) if isinstance(search_parts, set) else ""
                connection.execute(
                    "INSERT INTO graph_nodes VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (
                        node_id,
                        node["kind"],
                        node["label"],
                        _normalized(str(node["label"])),
                        searchable,
                        int(bool(node["external"])),
                        json.dumps(
                            node["properties"],
                            ensure_ascii=False,
                            sort_keys=True,
                        ),
                    ),
                )
            connection.executemany(
                "INSERT INTO graph_node_sources VALUES (?, ?, ?)",
                sorted(sources),
            )
            connection.executemany(
                "INSERT INTO graph_edges VALUES (?, ?, ?, ?, ?, ?, ?)",
                edges,
            )
            connection.execute(
                """
                INSERT INTO graph_index_metadata(key, value)
                VALUES ('source_signature', ?)
                ON CONFLICT(key) DO UPDATE SET value=excluded.value
                """,
                (signature,),
            )
            connection.commit()
        return True

    @staticmethod
    def _node_sources(
        connection: sqlite3.Connection,
        node_ids: set[str],
    ) -> dict[str, tuple[list[str], list[str]]]:
        if not node_ids:
            return {}
        placeholders = ",".join("?" for _ in node_ids)
        rows = connection.execute(
            f"""
            SELECT node_id, graph_id, source_id
            FROM graph_node_sources
            WHERE node_id IN ({placeholders})
            ORDER BY graph_id, source_id
            """,
            tuple(sorted(node_ids)),
        ).fetchall()
        graph_ids: dict[str, list[str]] = defaultdict(list)
        source_ids: dict[str, list[str]] = defaultdict(list)
        for row in rows:
            if row["graph_id"] not in graph_ids[row["node_id"]]:
                graph_ids[row["node_id"]].append(row["graph_id"])
            if row["source_id"] not in source_ids[row["node_id"]]:
                source_ids[row["node_id"]].append(row["source_id"])
        return {
            node_id: (graph_ids[node_id], source_ids[node_id])
            for node_id in node_ids
        }

    def skill_sources(self, node_id: str) -> list[dict[str, str]] | None:
        """Return per-graph identities for a unified skill, never a cross-product."""
        with self._connect() as connection:
            node = connection.execute(
                "SELECT kind, label FROM graph_nodes WHERE node_id = ?", (node_id,)
            ).fetchone()
            if node is None or node["kind"] != "skill":
                return None
            rows = connection.execute(
                """SELECT source.graph_id, source.source_id, document.role_id, document.role_name
                   FROM graph_node_sources source
                   JOIN graph_documents document ON document.graph_id = source.graph_id
                   WHERE source.node_id = ? ORDER BY document.role_name, source.graph_id, source.source_id""",
                (node_id,),
            ).fetchall()
            return [{"graph_id": row["graph_id"], "skill_id": row["source_id"],
                     "role_id": row["role_id"], "role_name": row["role_name"]} for row in rows]

    def _projection(
        self,
        connection: sqlite3.Connection,
        node_ids: set[str],
        edge_rows: list[sqlite3.Row],
        *,
        focus_node_id: str | None,
        depth: int,
    ) -> KnowledgeGraphProjection:
        if not node_ids:
            return KnowledgeGraphProjection(
                nodes=[],
                edges=[],
                focus_node_id=focus_node_id,
                depth=depth,
                source_graph_count=0,
            )
        placeholders = ",".join("?" for _ in node_ids)
        node_rows = connection.execute(
            f"SELECT * FROM graph_nodes WHERE node_id IN ({placeholders})",
            tuple(sorted(node_ids)),
        ).fetchall()
        sources = self._node_sources(connection, node_ids)
        nodes = [
            KnowledgeGraphProjectionNode(
                id=row["node_id"],
                label=row["label"],
                kind=row["kind"],
                graph_ids=sources.get(row["node_id"], ([], []))[0],
                source_ids=sources.get(row["node_id"], ([], []))[1],
                external=bool(row["external"]),
                properties=json.loads(row["properties_json"]),
            )
            for row in node_rows
        ]
        kind_order = {"role": 0, "responsibility": 1, "skill": 2}
        nodes.sort(key=lambda node: (
            0 if node.id == focus_node_id else 1,
            kind_order[node.kind],
            node.label,
        ))
        edges = [
            KnowledgeGraphProjectionEdge(
                id=row["edge_id"],
                source=row["source_id"],
                target=row["target_id"],
                kind=row["kind"],
                graph_ids=[row["graph_id"]],
                evidence_ids=json.loads(row["evidence_ids_json"]),
                properties=json.loads(row["properties_json"]),
            )
            for row in edge_rows
            if row["source_id"] in node_ids and row["target_id"] in node_ids
        ]
        graph_ids = {graph_id for node in nodes for graph_id in node.graph_ids}
        return KnowledgeGraphProjection(
            nodes=nodes,
            edges=edges,
            focus_node_id=focus_node_id,
            depth=depth,
            source_graph_count=len(graph_ids),
        )

    def featured(self, role_limit: int = 7) -> KnowledgeGraphProjection:
        """Return a compact, highly connected real-data panorama."""

        with self._connect() as connection:
            requirement_rows = connection.execute(
                "SELECT * FROM graph_edges WHERE kind='requirement'"
            ).fetchall()
            if not requirement_rows:
                return self._projection(
                    connection, set(), [], focus_node_id=None, depth=0
                )
            role_skills: dict[str, set[str]] = defaultdict(set)
            skill_roles: dict[str, set[str]] = defaultdict(set)
            for edge in requirement_rows:
                role_skills[edge["source_id"]].add(edge["target_id"])
                skill_roles[edge["target_id"]].add(edge["source_id"])

            candidates = set(role_skills)
            selected_roles: list[str] = []
            while candidates and len(selected_roles) < role_limit:
                selected_skill_ids = {
                    skill_id
                    for role_id in selected_roles
                    for skill_id in role_skills[role_id]
                }

                def role_score(role_id: str) -> tuple[float, int, str]:
                    skills = role_skills[role_id]
                    shared_strength = sum(
                        log2(len(skill_roles[skill_id]) + 1)
                        for skill_id in skills
                    )
                    connection_strength = len(skills & selected_skill_ids)
                    return (
                        connection_strength * 12 + shared_strength,
                        len(skills),
                        role_id,
                    )

                chosen = max(candidates, key=role_score)
                selected_roles.append(chosen)
                candidates.remove(chosen)

            selected_role_set = set(selected_roles)
            skill_degree = {
                skill_id: len(roles & selected_role_set)
                for skill_id, roles in skill_roles.items()
            }
            shared_skills = [
                skill_id
                for skill_id, degree in sorted(
                    skill_degree.items(),
                    key=lambda item: (-item[1], item[0]),
                )
                if degree >= 2
            ]
            selected_skills = set(shared_skills[:18])
            by_role: dict[str, list[tuple[float, str]]] = defaultdict(list)
            for edge in requirement_rows:
                if edge["source_id"] not in selected_role_set:
                    continue
                properties = json.loads(edge["properties_json"])
                by_role[edge["source_id"]].append((
                    float(properties.get("weight", 0)),
                    edge["target_id"],
                ))
            for role_id in selected_roles:
                unique_added = 0
                for _, skill_id in sorted(by_role[role_id], reverse=True):
                    if skill_id in selected_skills:
                        continue
                    selected_skills.add(skill_id)
                    unique_added += 1
                    if unique_added == 2:
                        break

            node_ids = selected_role_set | selected_skills
            all_edges = connection.execute("SELECT * FROM graph_edges").fetchall()
            edge_rows = [
                edge for edge in all_edges
                if edge["source_id"] in node_ids
                and edge["target_id"] in node_ids
                and edge["kind"] in {
                    "requirement", "prerequisite", "related_role"
                }
            ]
            return self._projection(
                connection,
                node_ids,
                edge_rows,
                focus_node_id=None,
                depth=0,
            )

    def all_visual(self) -> KnowledgeGraphProjection:
        """Return every evidence-backed role and professional skill for 3D view.

        Responsibilities remain searchable and available in canonical v2.0
        documents, but are intentionally excluded from the visual projection.
        No replacement edge is inferred.
        """

        with self._connect() as connection:
            requirement_rows = connection.execute(
                "SELECT * FROM graph_edges WHERE kind='requirement'"
            ).fetchall()
            node_ids = {
                node_id
                for edge in requirement_rows
                for node_id in (edge["source_id"], edge["target_id"])
            }
            if not node_ids:
                return self._projection(
                    connection, set(), [], focus_node_id=None, depth=0
                )
            visual_edge_kinds = {
                "requirement",
                "prerequisite",
                "related_role",
            }
            edge_rows = [
                edge
                for edge in connection.execute(
                    "SELECT * FROM graph_edges"
                ).fetchall()
                if edge["kind"] in visual_edge_kinds
                and edge["source_id"] in node_ids
                and edge["target_id"] in node_ids
            ]
            return self._projection(
                connection,
                node_ids,
                edge_rows,
                focus_node_id=None,
                depth=0,
            )

    def search(self, query: str, limit: int = 24) -> list[KnowledgeGraphSearchMatch]:
        normalized_query = _normalized(query)
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM graph_nodes WHERE external=0"
            ).fetchall()
            filtered = []
            for row in rows:
                label = row["normalized_label"]
                searchable = row["search_text"]
                if normalized_query and normalized_query not in searchable:
                    continue
                rank = (
                    0 if label == normalized_query else
                    1 if normalized_query and label.startswith(normalized_query) else
                    2 if normalized_query and normalized_query in label else
                    3
                )
                filtered.append((rank, row))
            kind_order = {"role": 0, "responsibility": 1, "skill": 2}
            filtered.sort(key=lambda item: (
                item[0], kind_order[item[1]["kind"]], item[1]["label"]
            ))
            chosen = [row for _, row in filtered[:limit]]
            sources: dict[str, dict[str, list[str]]] = defaultdict(dict)
            if chosen:
                ids = [row["node_id"] for row in chosen]
                for row in connection.execute(
                    f"SELECT node_id, graph_id, source_id FROM graph_node_sources WHERE node_id IN ({','.join('?' for _ in ids)}) ORDER BY graph_id, source_id", ids
                ):
                    sources[row["node_id"]].setdefault(row["graph_id"], []).append(row["source_id"])
            role_counts = {
                row["node_id"]: row["role_count"]
                for row in connection.execute(
                    """
                    SELECT target_id AS node_id, COUNT(DISTINCT source_id) AS role_count
                    FROM graph_edges WHERE kind='requirement' GROUP BY target_id
                    """
                ).fetchall()
            }
            matches = []
            for row in chosen:
                bindings = sources[row["node_id"]]
                if row["kind"] == "skill":
                    meta = f"技能 · 关联 {role_counts.get(row['node_id'], 0)} 个岗位"
                elif row["kind"] == "responsibility":
                    meta = "职责 · 来自 1 个岗位"
                else:
                    meta = "岗位 · 完整 v2.0 图谱"
                matches.append(KnowledgeGraphSearchMatch(
                    node_id=row["node_id"],
                    label=row["label"],
                    kind=row["kind"],
                    graph_ids=list(bindings),
                    source_ids=list(dict.fromkeys(s for group in bindings.values() for s in group)),
                    source_ids_by_graph=bindings,
                    meta=meta,
                ))
            return matches

    def two_hop(self, node_id: str, depth: int = 2) -> KnowledgeGraphProjection | None:
        depth = min(max(depth, 0), 2)
        with self._connect() as connection:
            exists = connection.execute(
                "SELECT 1 FROM graph_nodes WHERE node_id=?",
                (node_id,),
            ).fetchone()
            if exists is None:
                return None
            all_edges = connection.execute("SELECT * FROM graph_edges").fetchall()
            adjacency: dict[str, set[str]] = defaultdict(set)
            for edge in all_edges:
                adjacency[edge["source_id"]].add(edge["target_id"])
                adjacency[edge["target_id"]].add(edge["source_id"])
            node_ids = {node_id}
            frontier = {node_id}
            for _ in range(depth):
                next_frontier = {
                    neighbor
                    for current in frontier
                    for neighbor in adjacency[current]
                    if neighbor not in node_ids
                }
                node_ids.update(next_frontier)
                frontier = next_frontier
                if not frontier:
                    break
            edge_rows = [
                edge for edge in all_edges
                if edge["source_id"] in node_ids
                and edge["target_id"] in node_ids
            ]
            return self._projection(
                connection,
                node_ids,
                edge_rows,
                focus_node_id=node_id,
                depth=depth,
            )

    def document_payload(self, graph_id: str) -> dict[str, object] | None:
        """Expose the exact indexed document for integrity tests and recovery."""

        with self._connect() as connection:
            row = connection.execute(
                "SELECT payload_json FROM graph_documents WHERE graph_id=?",
                (graph_id,),
            ).fetchone()
            return json.loads(row["payload_json"]) if row is not None else None


__all__ = ["LocalKnowledgeGraphIndex"]
