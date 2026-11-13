"""Strict KG-v2 role retrieval for the emerging-role radar."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
from typing import Iterable

from app.schemas.data_governance.knowledge_graph import JobKnowledgeGraph
from app.services.emerging_role_radar.candidate_catalog import CatalogRole


def tokens(value: str) -> set[str]:
    normalized = re.sub(r"\s+", "", value.casefold())
    latin = set(re.findall(r"[a-z0-9+#.]+", normalized))
    chinese = re.findall(r"[\u4e00-\u9fff]", normalized)
    return latin | {
        "".join(chinese[index : index + 2])
        for index in range(len(chinese) - 1)
    }


def similarity(left: str, right: str) -> float:
    left_tokens, right_tokens = tokens(left), tokens(right)
    if not left_tokens or not right_tokens:
        return 0.0
    return len(left_tokens & right_tokens) / len(left_tokens | right_tokens)


def normalized_name(value: str) -> str:
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", value.casefold())


@dataclass(frozen=True, slots=True)
class RoleDocument:
    graph: JobKnowledgeGraph
    source_ref: str

    @property
    def responsibility_text(self) -> str:
        return " ".join(
            value
            for item in self.graph.responsibilities
            for value in (item.name, item.description)
        )

    @property
    def capability_text(self) -> str:
        return " ".join(
            value
            for item in self.graph.skills
            for value in (item.name, *item.aliases)
        )

    def profile(self) -> dict:
        """Return the canonical three-dimensional RAG document."""

        requirements = {item.skill_id: item for item in self.graph.requirements}
        return {
            "document_id": self.graph.graph_id,
            "role_id": self.graph.role.id,
            "role_name": self.graph.role.name,
            "role_name_text": self.graph.role.name,
            "definition": self.graph.role.definition,
            "responsibilities": [
                {
                    "id": item.id,
                    "name": item.name,
                    "description": item.description,
                    "evidence_ids": list(item.evidence_ids),
                }
                for item in self.graph.responsibilities
            ],
            "capabilities": [
                {
                    "id": item.id,
                    "name": item.name,
                    "aliases": list(item.aliases),
                    "category": item.category,
                    "required_level": (
                        requirements[item.id].required_level
                        if item.id in requirements
                        else None
                    ),
                    "requirement_type": (
                        requirements[item.id].requirement_type
                        if item.id in requirements
                        else None
                    ),
                    "weight": (
                        requirements[item.id].weight
                        if item.id in requirements
                        else None
                    ),
                }
                for item in self.graph.skills
            ],
            "evidence_refs": [
                {
                    "id": item.id,
                    "source_ref": item.source_ref,
                    "company": item.company,
                    "observed_at": item.observed_at,
                }
                for item in self.graph.evidences
            ],
            "source_ref": self.source_ref,
        }


class RoleKnowledgeBase:
    def __init__(self, documents: Iterable[RoleDocument]) -> None:
        latest: dict[str, RoleDocument] = {}
        for document in documents:
            current = latest.get(document.graph.role.id)
            if current is None or (
                document.graph.version_meta.content_version
                > current.graph.version_meta.content_version
            ):
                latest[document.graph.role.id] = document
        self._documents = tuple(latest.values())

    @property
    def documents(self) -> tuple[RoleDocument, ...]:
        return self._documents

    @classmethod
    def merge(cls, *knowledge_bases: "RoleKnowledgeBase") -> "RoleKnowledgeBase":
        return cls(
            document
            for knowledge_base in knowledge_bases
            for document in knowledge_base._documents
        )

    @classmethod
    def from_catalog_roles(
        cls,
        roles: Iterable[CatalogRole],
    ) -> "RoleKnowledgeBase":
        """Build strict schema-v2 RAG documents from governed historical JDs."""

        documents: list[RoleDocument] = []
        for role in roles:
            suffix = hashlib.sha256(role.name.encode("utf-8")).hexdigest()[:12]
            evidence_ids = {
                str(record.get("record_id")): f"ev_{index:06d}"
                for index, record in enumerate(role.records, 1)
                if record.get("record_id")
            }
            if not evidence_ids:
                continue
            all_evidence_ids = list(evidence_ids.values())
            responsibilities = role.responsibilities
            skills = role.skills
            if not responsibilities or not skills:
                continue
            graph_role_name = f"historical_{suffix}"
            role_id = f"role_{graph_role_name}"
            skill_items = []
            requirement_items = []
            for index, name in enumerate(skills, 1):
                skill_id = f"skill_{suffix}_{index}"
                skill_items.append(
                    {
                        "id": skill_id,
                        "type": "skill",
                        "name": name,
                        "aliases": [],
                        "category": "domain",
                    }
                )
                requirement_items.append(
                    {
                        "id": f"req_{graph_role_name}_{suffix}_{index}",
                        "role_id": role_id,
                        "skill_id": skill_id,
                        "required_level": 2,
                        "requirement_type": "required",
                        "weight": round(1 / len(skills), 4),
                        "evidence_ids": all_evidence_ids,
                    }
                )
            responsibility_items = [
                {
                    "id": f"resp_{suffix}_{index}",
                    "type": "responsibility",
                    "name": value[:120],
                    "description": value,
                    "evidence_ids": all_evidence_ids,
                }
                for index, value in enumerate(responsibilities, 1)
            ]
            responsibility_skills = [
                {
                    "id": (
                        f"rs_{suffix}_{index}_"
                        f"{suffix}_{((index - 1) % len(skill_items)) + 1}"
                    ),
                    "responsibility_id": item["id"],
                    "skill_id": skill_items[(index - 1) % len(skill_items)]["id"],
                }
                for index, item in enumerate(responsibility_items, 1)
            ]
            evidence_items = []
            for record in role.records:
                record_id = str(record.get("record_id") or "")
                evidence_id = evidence_ids.get(record_id)
                if evidence_id is None:
                    continue
                source_ref = str(record.get("source_url") or "").strip()
                if not source_ref or "..." in source_ref:
                    source_ref = f"governed-jd://{record_id}"
                excerpt_parts = [
                    *[str(value) for value in record.get("responsibilities") or []],
                    *[str(value) for value in record.get("requirements") or []],
                ]
                evidence_items.append(
                    {
                        "id": evidence_id,
                        "source_type": "jd",
                        "source_ref": source_ref,
                        "company": record.get("company_name"),
                        "observed_at": str(record.get("published_at"))[:10],
                        "stance": "support",
                        "excerpt": "；".join(excerpt_parts)[:200] or role.name,
                        "confidence": float(record.get("quality_score") or 0.8),
                    }
                )
            graph = JobKnowledgeGraph.model_validate(
                {
                    "schema_version": "2.0",
                    "graph_id": f"{graph_role_name}_v1",
                    "version_meta": {
                        "content_version": 1,
                        "based_on": None,
                        "status": "published",
                        "created_at": role.first_observed_at.isoformat(),
                        "effective_from": role.first_observed_at.isoformat(),
                        "change_summary": [],
                    },
                    "role": {
                        "id": role_id,
                        "type": "role",
                        "name": role.name,
                        "definition": responsibilities[0],
                        "experience_years_min": None,
                        "experience_years_max": None,
                        "education_min": None,
                        "industries": [],
                    },
                    "responsibilities": responsibility_items,
                    "skills": skill_items,
                    "requirements": requirement_items,
                    "prerequisites": [],
                    "responsibility_skills": responsibility_skills,
                    "related_roles": [],
                    "evidences": evidence_items,
                    "emerging_metrics": None,
                }
            )
            report = graph.validate_semantics()
            if report.errors:
                raise ValueError(
                    f"historical RAG graph {graph.graph_id} is invalid: "
                    + "; ".join(issue.message for issue in report.errors)
                )
            documents.append(
                RoleDocument(
                    graph=graph,
                    source_ref=f"governed-catalog://{role.id}",
                )
            )
        return cls(documents)

    @classmethod
    def from_paths(
        cls,
        *roots: Path,
        allowed_source_refs: set[str] | None = None,
    ) -> "RoleKnowledgeBase":
        documents: list[RoleDocument] = []
        for root in roots:
            if not root.is_dir():
                continue
            for path in sorted(root.glob("*.json")):
                try:
                    graph = JobKnowledgeGraph.model_validate_json(
                        path.read_text(encoding="utf-8")
                    )
                    graph.validate_semantics().raise_for_errors()
                except (OSError, UnicodeError, ValueError, json.JSONDecodeError):
                    continue
                if allowed_source_refs is not None and not any(
                    evidence.source_ref in allowed_source_refs
                    for evidence in graph.evidences
                ):
                    continue
                documents.append(
                    RoleDocument(graph=graph, source_ref=f"kg://{graph.graph_id}")
                )
        return cls(documents)

    def retrieve(
        self,
        *,
        role_name: str,
        skills: Iterable[str],
        responsibilities: Iterable[str],
        top_k: int = 8,
    ) -> list[dict]:
        capability_query = " ".join(skills)
        responsibility_query = " ".join(responsibilities)
        ranked: list[dict] = []
        for document in self._documents:
            name_score = similarity(role_name, document.graph.role.name)
            responsibility_score = similarity(
                responsibility_query,
                document.responsibility_text,
            )
            capability_score = similarity(
                capability_query,
                document.capability_text,
            )
            # This score only generates a high-recall shortlist.  It is not the
            # final role similarity; Spark scores the three dimensions later.
            score = (
                0.2 * name_score
                + 0.4 * responsibility_score
                + 0.4 * capability_score
            )
            ranked.append(
                {
                    "document": document,
                    "score": round(score, 4),
                    "name_score": round(name_score, 4),
                    "responsibility_score": round(responsibility_score, 4),
                    "capability_score": round(capability_score, 4),
                }
            )
        ranked.sort(key=lambda item: item["score"], reverse=True)
        return ranked[: max(1, top_k)]


__all__ = ["RoleKnowledgeBase", "normalized_name", "similarity"]
