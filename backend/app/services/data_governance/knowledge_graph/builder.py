import hashlib
import re
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any

from app.services.data_governance.data_cleaning.processor import SKILL_ALIASES


SKILL_CATEGORY_RULES: dict[str, set[str]] = {
    "programming_language": {
        "c",
        "c++",
        "go",
        "java",
        "javascript",
        "python",
        "rust",
        "scala",
        "sql",
        "typescript",
    },
    "framework": {
        "django",
        "fastapi",
        "flask",
        "pytorch",
        "react",
        "spring",
        "spring boot",
        "tensorflow",
        "vue",
    },
    "tool": {
        "cuda",
        "docker",
        "flink",
        "git",
        "hadoop",
        "kubernetes",
        "linux",
        "prometheus",
        "spark",
        "triton",
        "vllm",
    },
    "foundation": {
        "algorithm",
        "algorithms",
        "computer network",
        "data structure",
        "deep learning",
        "http",
        "machine learning",
        "operating system",
        "statistics",
    },
    "domain": {
        "agent",
        "edge computing",
        "iot",
        "knowledge graph",
        "llm",
        "rag",
        "tool use",
    },
    "soft_skill": {
        "communication",
        "leadership",
        "teamwork",
        "沟通",
        "协作",
        "团队合作",
    },
}

PREREQUISITE_RULES = (
    ("Python", "FastAPI"),
    ("Python", "PyTorch"),
    ("Python", "TensorFlow"),
    ("Python", "vLLM"),
    ("Machine Learning", "Deep Learning"),
    ("Deep Learning", "LLM"),
    ("LLM", "RAG"),
    ("LLM", "Agent"),
    ("Docker", "Kubernetes"),
    ("Linux", "Kubernetes"),
    ("SQL", "Spark"),
    ("SQL", "Flink"),
    ("Hadoop", "Spark"),
)


class KnowledgeGraphBuilder:
    """Build JobKnowledgeGraph v2 handoff documents from governed JD records."""

    def __init__(self, now: Any | None = None) -> None:
        self._now = now or (lambda: datetime.now(timezone.utc).isoformat())
        self._alias_lookup = self._build_alias_lookup()

    def build_collection(
        self,
        records: list[dict[str, Any]],
        dataset_id: str,
        source_task_id: str,
    ) -> dict[str, Any]:
        graphs = self.build_graphs(records)
        return {
            "source_task_id": source_task_id,
            "dataset_id": dataset_id,
            "schema_version": "2.0",
            "generated_at": self._now(),
            "graph_count": len(graphs),
            "graphs": graphs,
        }

    def build_graphs(self, records: list[dict[str, Any]]) -> list[dict[str, Any]]:
        usable_records = [
            record
            for record in records
            if record.get("cleaning_status") == "valid"
            and record.get("is_latest_version", True)
        ]
        if not usable_records:
            usable_records = [
                record
                for record in records
                if record.get("cleaning_status") not in {"invalid_format", "expired"}
            ]

        grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for record in usable_records:
            role_name = self._role_name(record)
            grouped[role_name].append(record)

        graphs = [
            self._build_graph(role_name, role_records)
            for role_name, role_records in sorted(grouped.items())
        ]
        return graphs

    def _build_graph(
        self,
        role_name: str,
        records: list[dict[str, Any]],
    ) -> dict[str, Any]:
        role_slug = self._slug(role_name, "role")
        role_id = f"role_{role_slug}"
        evidence_by_record = self._build_evidences(records)
        skills = self._build_skills(records)
        skill_by_name = {skill["name"]: skill for skill in skills}
        responsibilities = self._build_responsibilities(records, evidence_by_record)
        requirements = self._build_requirements(records, role_id, skill_by_name, evidence_by_record)
        responsibility_skills = self._build_responsibility_skills(
            records,
            responsibilities,
            skill_by_name,
        )
        created_date = self._date_only(self._now())
        return {
            "schema_version": "2.0",
            "graph_id": f"{role_slug}_v1",
            "version_meta": {
                "content_version": 1,
                "based_on": None,
                "status": "draft",
                "created_at": created_date,
                "effective_from": None,
                "change_summary": [],
            },
            "role": {
                "id": role_id,
                "type": "role",
                "name": role_name,
                "definition": self._role_definition(role_name, records),
                "experience_years_min": self._min_number(records, "experience_min_years"),
                "experience_years_max": self._max_number(records, "experience_max_years"),
                "education_min": self._education_min(records),
                "industries": self._unique_values(records, "industry"),
            },
            "responsibilities": responsibilities,
            "skills": skills,
            "requirements": requirements,
            "prerequisites": self._build_prerequisites(skill_by_name),
            "responsibility_skills": responsibility_skills,
            "related_roles": [],
            "evidences": list(evidence_by_record.values()),
            "emerging_metrics": None,
        }

    def _build_evidences(self, records: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
        evidences: dict[str, dict[str, Any]] = {}
        for index, record in enumerate(records, start=1):
            evidence_id = f"ev_{index:06d}"
            source_ref = (
                str(record.get("source_url") or "").strip()
                or str(record.get("job_id") or "").strip()
                or str(record.get("record_id") or record.get("id") or "").strip()
            )
            if not source_ref:
                source_ref = f"jd_{index:06d}"
            evidences[str(record.get("id"))] = {
                "id": evidence_id,
                "source_type": "jd",
                "source_ref": source_ref,
                "company": str(record.get("company_name") or "").strip() or None,
                "observed_at": self._date_only(
                    record.get("published_at")
                    or record.get("crawled_at")
                    or record.get("created_at")
                    or self._now()
                ),
                "stance": "support",
                "excerpt": self._evidence_excerpt(record),
                "confidence": self._confidence(record),
            }
        return evidences

    def _build_responsibilities(
        self,
        records: list[dict[str, Any]],
        evidence_by_record: dict[str, dict[str, Any]],
    ) -> list[dict[str, Any]]:
        evidence_ids_by_text: dict[str, set[str]] = defaultdict(set)
        display_by_text: dict[str, str] = {}
        for record in records:
            evidence = evidence_by_record.get(str(record.get("id")))
            for responsibility in self._list_value(record.get("responsibilities")):
                key = self._normalize_key(responsibility)
                if not key:
                    continue
                display_by_text.setdefault(key, self._trim(responsibility, 60))
                if evidence:
                    evidence_ids_by_text[key].add(evidence["id"])

        responsibilities = []
        used_ids: set[str] = set()
        for key, name in sorted(display_by_text.items()):
            responsibility_id = self._unique_id("resp", name, used_ids)
            responsibilities.append(
                {
                    "id": responsibility_id,
                    "type": "responsibility",
                    "name": name,
                    "description": self._trim(name, 200),
                    "evidence_ids": sorted(evidence_ids_by_text[key]),
                }
            )
        return responsibilities

    def _build_skills(self, records: list[dict[str, Any]]) -> list[dict[str, Any]]:
        names = sorted(
            {
                self._canonical_skill(skill)
                for record in records
                for skill in self._list_value(record.get("skills"))
                if self._canonical_skill(skill)
            }
        )
        used_ids: set[str] = set()
        skills = []
        for name in names:
            skills.append(
                {
                    "id": self._unique_id("skill", name, used_ids),
                    "type": "skill",
                    "name": name,
                    "aliases": self._skill_aliases(name),
                    "category": self._skill_category(name),
                }
            )
        return skills

    def _build_requirements(
        self,
        records: list[dict[str, Any]],
        role_id: str,
        skill_by_name: dict[str, dict[str, Any]],
        evidence_by_record: dict[str, dict[str, Any]],
    ) -> list[dict[str, Any]]:
        total = max(len(records), 1)
        skill_records: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for record in records:
            for skill in self._list_value(record.get("skills")):
                canonical = self._canonical_skill(skill)
                if canonical in skill_by_name:
                    skill_records[canonical].append(record)

        requirements = []
        used_ids: set[str] = set()
        role_short = role_id.removeprefix("role_")
        for skill_name, items in sorted(skill_records.items()):
            skill = skill_by_name[skill_name]
            evidence_ids = sorted(
                {
                    evidence_by_record[str(record.get("id"))]["id"]
                    for record in items
                    if str(record.get("id")) in evidence_by_record
                }
            )
            requirement_type = self._requirement_type(skill_name, items)
            level = self._required_level(skill_name, items)
            frequency = len({record.get("id") for record in items}) / total
            base_weight = 0.35 if requirement_type == "optional" else 0.55
            weight = min(1.0, base_weight + 0.35 * frequency + 0.1 * (level / 4))
            requirements.append(
                {
                    "id": self._unique_id("req", f"{role_short}_{skill_name}", used_ids),
                    "role_id": role_id,
                    "skill_id": skill["id"],
                    "required_level": level,
                    "requirement_type": requirement_type,
                    "weight": round(weight, 4),
                    "evidence_ids": evidence_ids,
                }
            )
        return requirements

    def _build_responsibility_skills(
        self,
        records: list[dict[str, Any]],
        responsibilities: list[dict[str, Any]],
        skill_by_name: dict[str, dict[str, Any]],
    ) -> list[dict[str, Any]]:
        responsibility_by_name = {item["name"]: item for item in responsibilities}
        edges: list[dict[str, Any]] = []
        used_pairs: set[tuple[str, str]] = set()
        used_ids: set[str] = set()
        for record in records:
            record_skills = [
                self._canonical_skill(skill)
                for skill in self._list_value(record.get("skills"))
                if self._canonical_skill(skill) in skill_by_name
            ]
            for responsibility in self._list_value(record.get("responsibilities")):
                responsibility_name = self._trim(responsibility, 60)
                responsibility_node = responsibility_by_name.get(responsibility_name)
                if not responsibility_node:
                    continue
                matched_skills = [
                    skill
                    for skill in record_skills
                    if self._contains_skill(responsibility, skill)
                ]
                if not matched_skills:
                    matched_skills = record_skills[:3]
                for skill_name in matched_skills:
                    pair = (responsibility_node["id"], skill_by_name[skill_name]["id"])
                    if pair in used_pairs:
                        continue
                    used_pairs.add(pair)
                    edges.append(
                        {
                            "id": self._unique_id(
                                "rs",
                                f"{responsibility_node['id']}_{skill_by_name[skill_name]['id']}",
                                used_ids,
                            ),
                            "responsibility_id": responsibility_node["id"],
                            "skill_id": skill_by_name[skill_name]["id"],
                        }
                    )
        return edges

    def _build_prerequisites(self, skill_by_name: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
        prerequisites = []
        used_ids: set[str] = set()
        lower_to_name = {name.lower(): name for name in skill_by_name}
        for from_name, to_name in PREREQUISITE_RULES:
            real_from = lower_to_name.get(from_name.lower())
            real_to = lower_to_name.get(to_name.lower())
            if not real_from or not real_to:
                continue
            from_id = skill_by_name[real_from]["id"]
            to_id = skill_by_name[real_to]["id"]
            if from_id == to_id:
                continue
            prerequisites.append(
                {
                    "id": self._unique_id("pre", f"{from_id}_{to_id}", used_ids),
                    "from_skill_id": from_id,
                    "to_skill_id": to_id,
                    "evidence_ids": [],
                }
            )
        return prerequisites

    def _role_name(self, record: dict[str, Any]) -> str:
        return (
            str(record.get("normalized_title") or "").strip()
            or str(record.get("job_title") or "").strip()
            or "未命名岗位"
        )

    def _role_definition(self, role_name: str, records: list[dict[str, Any]]) -> str:
        responsibilities = [
            item
            for record in records
            for item in self._list_value(record.get("responsibilities"))
        ]
        if responsibilities:
            return self._trim(f"负责{role_name}相关工作，包括{'; '.join(responsibilities[:3])}。", 200)
        return f"负责{role_name}相关业务、技术实现和岗位职责交付。"

    def _education_min(self, records: list[dict[str, Any]]) -> str | None:
        rank = {
            "none": 0,
            "associate": 1,
            "bachelor": 2,
            "master": 3,
            "phd": 4,
        }
        values = []
        for record in records:
            value = self._education_value(
                record.get("normalized_education")
                or record.get("education")
                or ""
            )
            if value:
                values.append(value)
        if not values:
            return None
        return max(values, key=lambda value: rank[value])

    def _education_value(self, value: Any) -> str | None:
        text = str(value or "").strip().lower()
        if not text:
            return None
        if any(token in text for token in ("博士", "phd", "doctor")):
            return "phd"
        if any(token in text for token in ("硕士", "研究生", "master")):
            return "master"
        if any(token in text for token in ("本科", "学士", "bachelor")):
            return "bachelor"
        if any(token in text for token in ("大专", "专科", "associate", "college")):
            return "associate"
        if any(token in text for token in ("不限", "none", "no requirement")):
            return "none"
        return None

    def _required_level(self, skill_name: str, records: list[dict[str, Any]]) -> int:
        text = self._records_text(records)
        skill_pattern = re.escape(skill_name.lower())
        if re.search(rf"(专家|精通|架构|优化|expert|architect|optimi[sz]e).{{0,40}}{skill_pattern}", text):
            return 4
        if re.search(rf"(熟练|深入|proficient|advanced).{{0,40}}{skill_pattern}", text):
            return 3
        if re.search(rf"(熟悉|掌握|independent|independently|experience).{{0,40}}{skill_pattern}", text):
            return 2
        return 2

    def _requirement_type(self, skill_name: str, records: list[dict[str, Any]]) -> str:
        text = self._records_text(records)
        skill_pattern = re.escape(skill_name.lower())
        optional_pattern = rf"(加分|优先|preferred|plus|nice to have).{{0,50}}{skill_pattern}|{skill_pattern}.{{0,50}}(加分|优先|preferred|plus|nice to have)"
        return "optional" if re.search(optional_pattern, text) else "required"

    def _evidence_excerpt(self, record: dict[str, Any]) -> str:
        parts = (
            self._list_value(record.get("requirements"))
            + self._list_value(record.get("responsibilities"))
        )
        text = "；".join(parts) or str(record.get("raw_text") or "")
        text = re.sub(r"\s+", " ", text).strip()
        return self._trim(text or "该 JD 记录提供岗位、职责、要求与技能相关证据。", 200)

    def _confidence(self, record: dict[str, Any]) -> float:
        quality_score = record.get("quality_score")
        if isinstance(quality_score, (int, float)):
            return round(min(1.0, max(0.0, float(quality_score))), 4)
        if record.get("cleaning_status") == "valid":
            return 0.8
        return 0.5

    def _canonical_skill(self, skill: Any) -> str:
        value = str(skill or "").strip()
        if not value:
            return ""
        return SKILL_ALIASES.get(value.lower(), value)

    def _skill_aliases(self, canonical: str) -> list[str]:
        aliases = sorted(
            alias
            for alias, target in self._alias_lookup.items()
            if target == canonical and alias.lower() != canonical.lower()
        )
        return aliases[:12]

    def _skill_category(self, skill: str) -> str:
        lowered = skill.lower()
        for category, values in SKILL_CATEGORY_RULES.items():
            if lowered in values:
                return category
        if any(token in lowered for token in ("能力", "协作", "沟通", "表达")):
            return "soft_skill"
        if any(token in lowered for token in ("模型", "算法", "learning", "graph")):
            return "domain"
        return "tool"

    def _build_alias_lookup(self) -> dict[str, str]:
        aliases = dict(SKILL_ALIASES)
        for alias, canonical in SKILL_ALIASES.items():
            aliases.setdefault(canonical, canonical)
        return aliases

    def _contains_skill(self, text: str, skill: str) -> bool:
        lowered = text.lower()
        aliases = [skill] + self._skill_aliases(skill)
        return any(alias.lower() in lowered for alias in aliases if alias)

    def _records_text(self, records: list[dict[str, Any]]) -> str:
        return "\n".join(
            str(record.get("raw_text") or "")
            + "\n"
            + "\n".join(self._list_value(record.get("requirements")))
            for record in records
        ).lower()

    def _unique_values(self, records: list[dict[str, Any]], field: str) -> list[str]:
        values = sorted(
            {
                str(record.get(field) or "").strip()
                for record in records
                if str(record.get(field) or "").strip()
            }
        )
        return values

    def _min_number(self, records: list[dict[str, Any]], field: str) -> int | None:
        values = [
            int(value)
            for record in records
            for value in [record.get(field)]
            if isinstance(value, int | float)
        ]
        return min(values) if values else None

    def _max_number(self, records: list[dict[str, Any]], field: str) -> int | None:
        values = [
            int(value)
            for record in records
            for value in [record.get(field)]
            if isinstance(value, int | float)
        ]
        return max(values) if values else None

    def _list_value(self, value: Any) -> list[str]:
        if value is None:
            return []
        if isinstance(value, list):
            return [str(item).strip() for item in value if str(item).strip()]
        return [
            item.strip()
            for item in re.split(r"[;\n|、]+", str(value))
            if item.strip()
        ]

    def _unique_id(self, prefix: str, name: str, used_ids: set[str]) -> str:
        base = f"{prefix}_{self._slug(name, prefix)}"
        candidate = base
        index = 2
        while candidate in used_ids:
            candidate = f"{base}_{index}"
            index += 1
        used_ids.add(candidate)
        return candidate

    def _slug(self, value: str, prefix: str) -> str:
        lowered = str(value or "").lower()
        slug = re.sub(r"[^a-z0-9]+", "_", lowered).strip("_")
        if slug:
            return slug[:72].strip("_") or f"{prefix}_{self._short_hash(value)}"
        return f"{prefix}_{self._short_hash(value)}"

    def _short_hash(self, value: str) -> str:
        return hashlib.sha1(str(value).encode("utf-8")).hexdigest()[:10]

    def _normalize_key(self, value: str) -> str:
        return re.sub(r"\s+", " ", str(value or "").strip().lower())

    def _trim(self, value: str, limit: int) -> str:
        value = re.sub(r"\s+", " ", str(value or "")).strip()
        if len(value) <= limit:
            return value
        return value[: limit - 1].rstrip() + "…"

    def _date_only(self, value: Any) -> str:
        text = str(value or "").strip()
        match = re.search(r"\d{4}-\d{2}-\d{2}", text)
        if match:
            return match.group(0)
        return datetime.now(timezone.utc).date().isoformat()
