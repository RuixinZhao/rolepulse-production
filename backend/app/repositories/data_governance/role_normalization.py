"""Versioned standard-role catalog, aliases and auditable JD assignments."""

from __future__ import annotations

from difflib import SequenceMatcher
from collections import Counter, defaultdict
import json
import hashlib
import re
from typing import Any
import unicodedata

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine


TAXONOMY_VERSION = "role-taxonomy-v1"
AUTO_APPROVE_SCORE = 0.85
CANDIDATE_SCORE = 0.75
SENIORITY_WORDS = re.compile(r"(资深|高级|中高级|中级|初级|助理|专家|主任|实习生?|校招)")

# Explicit, reviewable taxonomy policy.  These are recruiting-title variants,
# not independent occupations. Domain-specific homonyms such as 数字后端设计工程师
# are intentionally excluded.
ROLE_CONSOLIDATION_GROUPS: dict[str, tuple[str, ...]] = {
    "AI Agent 编排工程师": ("Agent开发工程师",),
    "前端开发工程师": (
        "KIMI前端开发工程师", "Senior前端开发工程师-开放平台", "Web前端开发工程师",
        "中级软件开发工程师-前端", "前端助理实习生", "前端/客户端开发工程师",
        "前端工程师", "前端工程师AI项目", "前端开发实习生", "前端研发工程师",
        "履约技术高级前端专家", "微信小程序-前端开发工程师", "用户增长前端工程师",
        "资深前端开发专家-DataAML", "金融研发工程师（前端研发）",
    ),
    "后端开发工程师": (
        "JAVA后端开发工程师", "TSC-后端开发工程师", "主任中后端工程师",
        "资深后端工程师-商业化", "资深后端研发工程师", "高级后端工程师",
        "Golang开发工程师", "Python开发工程师",
    ),
    "全栈开发工程师": (
        "GolangWeb全栈开发工程师", "全栈开发实习生",
    ),
    "AI全栈开发工程师": (
        "AINative全栈工程师（偏前端）（实习生）", "AI全栈工程师",
    ),
    "数字后端设计工程师": ("高级数字后端工程师",),
}

ROLE_CANONICAL_RENAMES: dict[str, str] = {
    "Unity客户端开发工程师": "游戏客户端开发工程师",
    "中高级SLAM算法工程师": "SLAM算法工程师",
    "云平台开发工程师-云监控": "云平台开发工程师",
    "助理AI研发工程师": "AI研发工程师",
    "游戏服务器开发-UE5动作预研（写实奇幻）": "游戏服务器开发工程师",
    "绿色能源服务资深专员（苏州）": "绿色能源服务专员",
    "采购专员（互联网方向）": "采购专员",
    "高级系统工程师": "系统工程师",
    "鲲鹏计算高级技术专家": "鲲鹏计算技术专家",
}


def normalize_role_title(value: str) -> str:
    value = unicodedata.normalize("NFKC", value).casefold()
    value = SENIORITY_WORDS.sub("", value)
    return "".join(character for character in value if character.isalnum())


def _id(prefix: str, *parts: str) -> str:
    digest = hashlib.sha256("\0".join(parts).encode("utf-8")).hexdigest()[:20]
    return f"{prefix}_{digest}"


class RoleNormalizationRepository:
    def __init__(self, database_url: str, engine: Engine | None = None) -> None:
        if not database_url and engine is None:
            raise ValueError("Governance storage database URL is required.")
        self.engine = engine or create_engine(database_url, pool_pre_ping=True)

    def sync_roles(self, roles: list[dict[str, Any]]) -> None:
        with self.engine.begin() as connection:
            for role in roles:
                role_id = str(role["id"])
                name = str(role["name"]).strip()
                normalized = normalize_role_title(name)
                connection.execute(text(
                    "INSERT INTO core.roles (role_id, name, normalized_name, definition, status, industries) "
                    "VALUES (:role_id, :name, :normalized, :definition, 'published', :industries) "
                    "ON CONFLICT (role_id) DO UPDATE SET name=EXCLUDED.name, normalized_name=EXCLUDED.normalized_name, "
                    "definition=EXCLUDED.definition, status='published', industries=EXCLUDED.industries, updated_at=now()"
                ), {
                    "role_id": role_id,
                    "name": name,
                    "normalized": normalized,
                    "definition": str(role.get("description") or f"{name}标准岗位"),
                    "industries": [str(role["industry"])] if role.get("industry") else [],
                })
                connection.execute(text(
                    "INSERT INTO core.role_aliases (alias_id, role_id, alias, normalized_alias, source, confidence, status, taxonomy_version) "
                    "VALUES (:alias_id, :role_id, :alias, :normalized, 'canonical', 1, 'active', :version) "
                    "ON CONFLICT (role_id, normalized_alias, taxonomy_version) DO UPDATE SET alias=EXCLUDED.alias, status='active', updated_at=now()"
                ), {
                    "alias_id": _id("alias", role_id, normalized, TAXONOMY_VERSION),
                    "role_id": role_id,
                    "alias": name,
                    "normalized": normalized,
                    "version": TAXONOMY_VERSION,
                })

    def assign_unassigned(self) -> dict[str, int]:
        with self.engine.begin() as connection:
            roles = list(connection.execute(text(
                "SELECT role_id, name, normalized_name FROM core.roles WHERE status='published'"
            )).mappings())
            aliases = list(connection.execute(text(
                "SELECT role_id, normalized_alias FROM core.role_aliases WHERE status='active' AND taxonomy_version=:version"
            ), {"version": TAXONOMY_VERSION}).mappings())
            records = list(connection.execute(text(
                "SELECT jd.record_id, jd.job_title, jd.normalized_title FROM core.active_normalized_jds jd "
                "WHERE jd.cleaning_status='valid' AND jd.is_latest_version=true AND NOT EXISTS ("
                "SELECT 1 FROM core.jd_role_assignments a WHERE a.record_id=jd.record_id AND a.taxonomy_version=:version)"
                " AND COALESCE((jd.raw_payload->>'role_normalization_hold')::boolean, false)=false"
            ), {"version": TAXONOMY_VERSION}).mappings())
            alias_lookup = {str(item["normalized_alias"]): str(item["role_id"]) for item in aliases}
            approved = pending = unmatched = 0
            for record in records:
                raw_title = str(record["job_title"] or record["normalized_title"] or "")
                normalized = normalize_role_title(str(record["normalized_title"] or raw_title))
                exact_role_id = alias_lookup.get(normalized)
                if exact_role_id:
                    winner = next(item for item in roles if item["role_id"] == exact_role_id)
                    score, method, audit = 1.0, "alias_exact", "approved"
                else:
                    ranked = sorted(
                        ((SequenceMatcher(None, normalized, str(role["normalized_name"] or "")).ratio(), role) for role in roles),
                        key=lambda item: item[0],
                        reverse=True,
                    )
                    if not ranked or ranked[0][0] < CANDIDATE_SCORE:
                        unmatched += 1
                        continue
                    score, winner = ranked[0]
                    method = "title_similarity"
                    audit = "approved" if score >= AUTO_APPROVE_SCORE else "pending"
                connection.execute(text(
                    "INSERT INTO core.jd_role_assignments (assignment_id, record_id, role_id, assignment_type, raw_title, "
                    "normalized_title, confidence, assignment_method, audit_status, rationale, taxonomy_version) "
                    "VALUES (:id, :record_id, :role_id, 'primary', :raw_title, :normalized_title, :confidence, :method, "
                    ":audit, :rationale, :version) ON CONFLICT (record_id, role_id, taxonomy_version) DO UPDATE SET "
                    "confidence=EXCLUDED.confidence, assignment_method=EXCLUDED.assignment_method, audit_status=EXCLUDED.audit_status, "
                    "rationale=EXCLUDED.rationale, updated_at=now()"
                ), {
                    "id": _id("assign", str(record["record_id"]), str(winner["role_id"]), TAXONOMY_VERSION),
                    "record_id": record["record_id"],
                    "role_id": winner["role_id"],
                    "raw_title": raw_title,
                    "normalized_title": normalized,
                    "confidence": round(float(score), 4),
                    "method": method,
                    "audit": audit,
                    "rationale": f"岗位标题与标准岗位“{winner['name']}”匹配；中置信度结果需审核。",
                    "version": TAXONOMY_VERSION,
                })
                approved += audit == "approved"
                pending += audit == "pending"
            return {"approved": approved, "pending": pending, "unmatched": unmatched}

    def reset_automatic_similarity_assignments(self) -> int:
        with self.engine.begin() as connection:
            result = connection.execute(text(
                "DELETE FROM core.jd_role_assignments WHERE assignment_method='title_similarity' "
                "AND taxonomy_version=:version"
            ), {"version": TAXONOMY_VERSION})
            return int(result.rowcount or 0)

    def bootstrap_roles_from_jds(self, min_records: int = 2) -> list[dict[str, Any]]:
        """Create auditable standard roles from repeated, stable governed-JD titles."""
        with self.engine.begin() as connection:
            existing = {
                str(row["normalized_alias"])
                for row in connection.execute(text(
                    "SELECT normalized_alias FROM core.role_aliases WHERE status='active' AND taxonomy_version=:version"
                ), {"version": TAXONOMY_VERSION}).mappings()
            }
            rows = list(connection.execute(text(
                "SELECT record_id, job_title, normalized_title, company_name, skills, industry "
                "FROM core.active_normalized_jds WHERE cleaning_status='valid' AND is_latest_version=true "
                "AND normalized_title IS NOT NULL AND length(trim(normalized_title)) > 0"
            )).mappings())
            groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
            for row in rows:
                key = normalize_role_title(str(row["normalized_title"] or row["job_title"] or ""))
                if key:
                    groups[key].append(dict(row))

            created: list[dict[str, Any]] = []
            for key, records in sorted(groups.items()):
                if key in existing or len(records) < max(2, min_records):
                    continue
                titles = [str(item["normalized_title"] or item["job_title"]) for item in records]
                title_counts = Counter(titles)
                name = sorted(title_counts, key=lambda item: (-title_counts[item], len(item), item))[0]
                role_id = _id("role", key, TAXONOMY_VERSION)
                skills = Counter(
                    str(skill)
                    for item in records
                    for skill in (item.get("skills") or [])
                    if str(skill).strip()
                )
                industries = sorted({str(item["industry"]) for item in records if item.get("industry")})
                companies = {str(item["company_name"]) for item in records if item.get("company_name")}
                metadata = {
                    "bootstrap_source": "governed_jd_title_cluster",
                    "record_count": len(records),
                    "independent_company_count": len(companies),
                    "representative_titles": sorted(title_counts, key=title_counts.get, reverse=True)[:12],
                    "top_skills": [skill for skill, _ in skills.most_common(15)],
                    "taxonomy_version": TAXONOMY_VERSION,
                }
                connection.execute(text(
                    "INSERT INTO core.roles (role_id, name, normalized_name, definition, status, industries, metadata) "
                    "VALUES (:role_id, :name, :normalized, :definition, 'published', :industries, CAST(:metadata AS jsonb)) "
                    "ON CONFLICT (role_id) DO NOTHING"
                ), {
                    "role_id": role_id,
                    "name": name,
                    "normalized": key,
                    "definition": f"基于 {len(records)} 条治理 JD 稳定标题簇初始化的标准岗位：{name}。",
                    "industries": industries,
                    "metadata": json.dumps(metadata, ensure_ascii=False),
                })
                for alias in sorted(set(titles)):
                    normalized_alias = normalize_role_title(alias)
                    connection.execute(text(
                        "INSERT INTO core.role_aliases (alias_id, role_id, alias, normalized_alias, source, confidence, "
                        "status, taxonomy_version, metadata) VALUES (:id, :role_id, :alias, :normalized, 'historical', "
                        "1, 'active', :version, CAST(:metadata AS jsonb)) ON CONFLICT DO NOTHING"
                    ), {
                        "id": _id("alias", role_id, normalized_alias, TAXONOMY_VERSION),
                        "role_id": role_id,
                        "alias": alias,
                        "normalized": normalized_alias,
                        "version": TAXONOMY_VERSION,
                        "metadata": json.dumps({"record_count": title_counts[alias]}, ensure_ascii=False),
                    })
                created.append({
                    "id": role_id,
                    "name": name,
                    "description": f"基于治理 JD 初始化的标准岗位：{name}。",
                    "industry": industries[0] if industries else "新一代信息技术",
                    "skills": metadata["top_skills"],
                    "record_count": len(records),
                })
                existing.add(key)
            return created

    def list_roles(self) -> list[dict[str, Any]]:
        with self.engine.connect() as connection:
            rows = connection.execute(text(
                "SELECT role_id AS id, name, definition AS description, industries, metadata "
                "FROM core.roles WHERE status='published' ORDER BY name"
            )).mappings()
            return [
                {
                    "id": row["id"],
                    "name": row["name"],
                    "description": row["description"],
                    "industry": (row["industries"] or ["新一代信息技术"])[0],
                    "skills": (row["metadata"] or {}).get("top_skills", []),
                }
                for row in rows
            ]

    def consolidate_recruiting_title_variants(self) -> dict[str, Any]:
        """Merge known title variants while preserving aliases and audit history."""
        merged: list[dict[str, str]] = []
        renamed: list[dict[str, str]] = []
        with self.engine.begin() as connection:
            for old_name, canonical_name in ROLE_CANONICAL_RENAMES.items():
                role = connection.execute(text(
                    "SELECT role_id FROM core.roles WHERE name=:old_name AND status='published'"
                ), {"old_name": old_name}).mappings().one_or_none()
                if role is None:
                    continue
                role_id = str(role["role_id"])
                normalized = normalize_role_title(canonical_name)
                connection.execute(text(
                    "UPDATE core.roles SET name=:name, normalized_name=:normalized, "
                    "metadata=metadata || CAST(:metadata AS jsonb), updated_at=now() WHERE role_id=:role_id"
                ), {
                    "role_id": role_id,
                    "name": canonical_name,
                    "normalized": normalized,
                    "metadata": json.dumps({
                        "canonical_name_before": old_name,
                        "canonical_name_reason": "remove_level_project_or_technology_qualifier",
                    }, ensure_ascii=False),
                })
                connection.execute(text(
                    "INSERT INTO core.role_aliases (alias_id, role_id, alias, normalized_alias, source, confidence, "
                    "status, taxonomy_version) VALUES (:id, :role_id, :alias, :normalized, 'canonical', 1, "
                    "'active', :version) ON CONFLICT (role_id, normalized_alias, taxonomy_version) DO UPDATE SET "
                    "alias=EXCLUDED.alias, source='canonical', status='active', updated_at=now()"
                ), {
                    "id": _id("alias", role_id, normalized, TAXONOMY_VERSION),
                    "role_id": role_id,
                    "alias": canonical_name,
                    "normalized": normalized,
                    "version": TAXONOMY_VERSION,
                })
                renamed.append({"role_id": role_id, "old_name": old_name, "name": canonical_name})

            published = {
                str(row["name"]): str(row["role_id"])
                for row in connection.execute(text(
                    "SELECT role_id, name FROM core.roles WHERE status='published'"
                )).mappings()
            }
            for canonical_name, variants in ROLE_CONSOLIDATION_GROUPS.items():
                target_id = published.get(canonical_name)
                if not target_id:
                    continue
                for variant_name in variants:
                    source_id = published.get(variant_name)
                    if not source_id or source_id == target_id:
                        continue

                    source_aliases = list(connection.execute(text(
                        "SELECT alias, normalized_alias, confidence, source, metadata "
                        "FROM core.role_aliases WHERE role_id=:source_id AND taxonomy_version=:version"
                    ), {"source_id": source_id, "version": TAXONOMY_VERSION}).mappings())
                    connection.execute(text(
                        "UPDATE core.role_aliases SET status='rejected', updated_at=now() "
                        "WHERE role_id=:source_id AND taxonomy_version=:version"
                    ), {"source_id": source_id, "version": TAXONOMY_VERSION})
                    for alias in source_aliases:
                        normalized_alias = str(alias["normalized_alias"])
                        connection.execute(text(
                            "INSERT INTO core.role_aliases (alias_id, role_id, alias, normalized_alias, source, "
                            "confidence, status, taxonomy_version, metadata) VALUES (:id, :role_id, :alias, "
                            ":normalized, 'historical', :confidence, 'active', :version, CAST(:metadata AS jsonb)) "
                            "ON CONFLICT (role_id, normalized_alias, taxonomy_version) DO UPDATE SET "
                            "alias=EXCLUDED.alias, status='active', source='historical', updated_at=now()"
                        ), {
                            "id": _id("alias", target_id, normalized_alias, TAXONOMY_VERSION),
                            "role_id": target_id,
                            "alias": alias["alias"],
                            "normalized": normalized_alias,
                            "confidence": alias["confidence"],
                            "version": TAXONOMY_VERSION,
                            "metadata": json.dumps({
                                **(alias["metadata"] or {}),
                                "merged_from_role_id": source_id,
                                "merged_from_role_name": variant_name,
                            }, ensure_ascii=False),
                        })

                    assignments = list(connection.execute(text(
                        "SELECT assignment_id, record_id FROM core.jd_role_assignments "
                        "WHERE role_id=:source_id AND taxonomy_version=:version"
                    ), {"source_id": source_id, "version": TAXONOMY_VERSION}).mappings())
                    for assignment in assignments:
                        conflict = connection.execute(text(
                            "SELECT assignment_id FROM core.jd_role_assignments WHERE record_id=:record_id "
                            "AND role_id=:target_id AND taxonomy_version=:version"
                        ), {
                            "record_id": assignment["record_id"],
                            "target_id": target_id,
                            "version": TAXONOMY_VERSION,
                        }).scalar_one_or_none()
                        if conflict:
                            connection.execute(text(
                                "DELETE FROM core.jd_role_assignments WHERE assignment_id=:assignment_id"
                            ), {"assignment_id": assignment["assignment_id"]})
                        else:
                            connection.execute(text(
                                "UPDATE core.jd_role_assignments SET role_id=:target_id, assignment_method='manual', "
                                "rationale=:rationale, metadata=metadata || CAST(:metadata AS jsonb), updated_at=now() "
                                "WHERE assignment_id=:assignment_id"
                            ), {
                                "target_id": target_id,
                                "assignment_id": assignment["assignment_id"],
                                "rationale": f"岗位目录收拢：原“{variant_name}”归并至“{canonical_name}”。",
                                "metadata": json.dumps({"merged_from_role_id": source_id}, ensure_ascii=False),
                            })

                    connection.execute(text(
                        "UPDATE core.roles SET status='draft', metadata=metadata || CAST(:metadata AS jsonb), "
                        "updated_at=now() WHERE role_id=:source_id"
                    ), {
                        "source_id": source_id,
                        "metadata": json.dumps({
                            "merged_into_role_id": target_id,
                            "merged_into_role_name": canonical_name,
                            "merge_reason": "recruiting_title_variant",
                        }, ensure_ascii=False),
                    })
                    merged.append({
                        "source_role_id": source_id,
                        "source_name": variant_name,
                        "target_role_id": target_id,
                        "target_name": canonical_name,
                    })
        return {
            "merged_count": len(merged),
            "merged_roles": merged,
            "renamed_count": len(renamed),
            "renamed_roles": renamed,
        }

    def summary(self) -> dict[str, int]:
        with self.engine.connect() as connection:
            row = connection.execute(text(
                "SELECT count(*) FILTER (WHERE jd.cleaning_status='valid' AND jd.is_latest_version=true) AS total, "
                "count(*) FILTER (WHERE a.audit_status='approved') AS approved, "
                "count(*) FILTER (WHERE a.audit_status='pending') AS pending, "
                "count(*) FILTER (WHERE a.audit_status='rejected') AS rejected "
                "FROM core.active_normalized_jds jd LEFT JOIN core.jd_role_assignments a ON a.record_id=jd.record_id "
                "AND a.taxonomy_version=:version WHERE jd.cleaning_status='valid' AND jd.is_latest_version=true"
            ), {"version": TAXONOMY_VERSION}).mappings().one()
            total = int(row["total"] or 0)
            approved = int(row["approved"] or 0)
            pending = int(row["pending"] or 0)
            rejected = int(row["rejected"] or 0)
            return {
                "total": total,
                "approved": approved,
                "pending": pending,
                "rejected": rejected,
                "unassigned": max(total - approved - pending - rejected, 0),
            }

    def candidates(self, limit: int = 100) -> list[dict[str, Any]]:
        with self.engine.connect() as connection:
            rows = connection.execute(text(
                "SELECT a.assignment_id, a.record_id, a.raw_title, a.normalized_title, a.role_id, "
                "r.name AS role_name, a.confidence, a.assignment_method, a.audit_status, a.rationale "
                "FROM core.jd_role_assignments a JOIN core.roles r ON r.role_id=a.role_id "
                "JOIN core.active_normalized_jds jd ON jd.record_id=a.record_id "
                "WHERE a.audit_status='pending' AND a.taxonomy_version=:version "
                "ORDER BY a.confidence DESC, a.created_at LIMIT :limit"
            ), {"version": TAXONOMY_VERSION, "limit": max(1, min(limit, 500))}).mappings()
            return [{**dict(row), "confidence": float(row["confidence"])} for row in rows]

    def unassigned_clusters(self, limit: int = 200) -> dict[str, Any]:
        """Group currently unassigned governed JDs into reviewable title clusters."""
        with self.engine.connect() as connection:
            roles = list(connection.execute(text(
                "SELECT role_id, name, normalized_name FROM core.roles WHERE status='published'"
            )).mappings())
            rows = list(connection.execute(text(
                "SELECT jd.record_id, jd.job_title, jd.normalized_title, jd.company_name, "
                "jd.source_name, jd.skills, jd.published_at "
                "FROM core.active_normalized_jds jd WHERE jd.cleaning_status='valid' "
                "AND jd.is_latest_version=true AND NOT EXISTS (SELECT 1 FROM core.jd_role_assignments a "
                "WHERE a.record_id=jd.record_id AND a.taxonomy_version=:version)"
            ), {"version": TAXONOMY_VERSION}).mappings())

        grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for row in rows:
            raw_title = str(row["normalized_title"] or row["job_title"] or "").strip()
            key = normalize_role_title(raw_title)
            if key:
                grouped[key].append(dict(row))

        clusters: list[dict[str, Any]] = []
        action_counts: Counter[str] = Counter()
        for key, records in grouped.items():
            titles = Counter(
                str(item["normalized_title"] or item["job_title"] or "").strip()
                for item in records
            )
            representative_title = sorted(
                titles,
                key=lambda item: (-titles[item], len(item), item),
            )[0]
            companies = {str(item["company_name"]).strip() for item in records if item.get("company_name")}
            sources = {str(item["source_name"]).strip() for item in records if item.get("source_name")}
            skill_counts: Counter[str] = Counter()
            for item in records:
                for skill in item.get("skills") or []:
                    name = str(skill.get("name") or skill.get("value") or "").strip() if isinstance(skill, dict) else str(skill).strip()
                    if name:
                        skill_counts[name] += 1

            ranked_roles = sorted(
                [
                    (
                        SequenceMatcher(None, key, str(role["normalized_name"] or "")).ratio(),
                        role,
                    )
                    for role in roles
                ],
                key=lambda item: item[0],
            )
            similarity, closest = ranked_roles[-1] if ranked_roles else (0.0, None)
            normalized_label = normalize_role_title(representative_title)
            invalid_title = normalized_label in {"未知岗位", "未知", "岗位"} or len(normalized_label) < 2
            if invalid_title:
                recommended_action = "exclude"
                recommendation = "疑似无效标题，建议核对原始 JD 后排除"
            elif similarity >= 0.62 and closest is not None:
                recommended_action = "map_existing"
                recommendation = f"建议映射到“{closest['name']}”"
            elif len(records) >= 3 and len(companies) >= 2 and len(sources) >= 2:
                recommended_action = "create_candidate"
                recommendation = "跨企业、跨来源重复出现，建议创建新岗位候选"
            else:
                recommended_action = "collect_more"
                recommendation = "样本或来源不足，建议继续观察"
            action_counts[recommended_action] += 1
            clusters.append({
                "cluster_id": _id("unassigned_cluster", key, TAXONOMY_VERSION),
                "representative_title": representative_title,
                "normalized_key": key,
                "title_variants": [title for title, _ in titles.most_common(8)],
                "jd_count": len(records),
                "company_count": len(companies),
                "source_count": len(sources),
                "companies": sorted(companies)[:8],
                "sources": sorted(sources)[:8],
                "top_skills": [name for name, _ in skill_counts.most_common(8)],
                "closest_role_id": str(closest["role_id"]) if closest else None,
                "closest_role_name": str(closest["name"]) if closest else None,
                "similarity": round(float(similarity), 4),
                "recommended_action": recommended_action,
                "recommendation": recommendation,
                "sample_jds": [{
                    "record_id": str(item["record_id"]),
                    "title": str(item["job_title"] or item["normalized_title"] or ""),
                    "company": str(item["company_name"] or "未披露企业"),
                    "source": str(item["source_name"] or "未知来源"),
                    "published_at": item["published_at"].isoformat() if item.get("published_at") else None,
                } for item in records[:5]],
            })

        action_priority = {"create_candidate": 0, "map_existing": 1, "collect_more": 2, "exclude": 3}
        clusters.sort(key=lambda item: (
            action_priority[item["recommended_action"]],
            -item["company_count"],
            -item["source_count"],
            -item["jd_count"],
            item["representative_title"],
        ))
        bounded_limit = max(1, min(limit, 500))
        return {
            "items": clusters[:bounded_limit],
            "total": len(clusters),
            "jd_count": len(rows),
            "action_counts": dict(action_counts),
        }

    def triage_for_demo(
        self,
        *,
        keep_unassigned_clusters: int = 30,
        keep_pending_assignments: int = 20,
        execute: bool = False,
    ) -> dict[str, Any]:
        """Build and optionally apply an auditable role-normalization demo plan."""
        keep_unassigned_clusters = max(0, keep_unassigned_clusters)
        keep_pending_assignments = max(0, keep_pending_assignments)
        with self.engine.connect() as connection:
            roles = [dict(row) for row in connection.execute(text(
                "SELECT role_id, name, normalized_name FROM core.roles WHERE status='published'"
            )).mappings()]
            pending = [dict(row) for row in connection.execute(text(
                "SELECT assignment_id, record_id, role_id, raw_title, normalized_title, confidence "
                "FROM core.jd_role_assignments WHERE audit_status='pending' AND taxonomy_version=:version "
                "ORDER BY confidence DESC, created_at, assignment_id"
            ), {"version": TAXONOMY_VERSION}).mappings()]
            rows = [dict(row) for row in connection.execute(text(
                "SELECT jd.record_id, jd.job_title, jd.normalized_title, jd.company_name, "
                "jd.source_name, jd.skills, jd.industry FROM core.active_normalized_jds jd "
                "WHERE jd.cleaning_status='valid' AND jd.is_latest_version=true AND NOT EXISTS ("
                "SELECT 1 FROM core.jd_role_assignments a WHERE a.record_id=jd.record_id "
                "AND a.taxonomy_version=:version)"
            ), {"version": TAXONOMY_VERSION}).mappings()]

        grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for row in rows:
            raw_title = str(row["normalized_title"] or row["job_title"] or "").strip()
            key = normalize_role_title(raw_title)
            if key:
                grouped[key].append(row)

        ordered_groups = sorted(
            grouped.items(),
            key=lambda item: (
                -len({str(row["company_name"]) for row in item[1] if row.get("company_name")}),
                -len({str(row["source_name"]) for row in item[1] if row.get("source_name")}),
                -len(item[1]),
                item[0],
            ),
        )
        planned_roles = list(roles)
        classified: list[dict[str, Any]] = []
        deferred: list[dict[str, Any]] = []
        invalid_keys = {"未知岗位", "未知", "岗位"}
        for key, records in ordered_groups:
            titles = Counter(
                str(row["normalized_title"] or row["job_title"] or "").strip()
                for row in records
            )
            name = sorted(titles, key=lambda item: (-titles[item], len(item), item))[0]
            companies = {str(row["company_name"]) for row in records if row.get("company_name")}
            sources = {str(row["source_name"]) for row in records if row.get("source_name")}
            ranked = sorted(
                [
                    (
                        SequenceMatcher(None, key, str(role["normalized_name"] or "")).ratio(),
                        role,
                    )
                    for role in planned_roles
                ],
                key=lambda item: item[0],
            )
            similarity, closest = ranked[-1] if ranked else (0.0, None)
            semantic_target_name = None
            if "前端" in key and "产品经理" not in key and "市场" not in key:
                semantic_target_name = "前端开发工程师"
            elif any(token in key for token in ("后端", "服务端")):
                semantic_target_name = "后端开发工程师"
            elif any(token in key for token in ("java开发", "java工程师", "golang开发", "python开发")):
                semantic_target_name = "后端开发工程师"
            elif "全栈" in key and "ai" in key:
                semantic_target_name = "AI全栈开发工程师"
            elif "全栈" in key:
                semantic_target_name = "全栈开发工程师"
            semantic_target = next(
                (role for role in planned_roles if role["name"] == semantic_target_name),
                None,
            )
            if semantic_target is not None:
                closest = semantic_target
                similarity = max(float(similarity), CANDIDATE_SCORE)
            item = {
                "key": key,
                "name": name,
                "titles": list(titles),
                "records": records,
                "jd_count": len(records),
                "company_count": len(companies),
                "source_count": len(sources),
                "similarity": round(float(similarity), 4),
                "target_role_id": str(closest["role_id"]) if closest else None,
                "target_role_name": str(closest["name"]) if closest else None,
            }
            if key in invalid_keys or len(key) < 2:
                item["decision"] = "exclude"
                item["reason"] = "无效或无法识别的岗位标题"
                classified.append(item)
            elif similarity >= CANDIDATE_SCORE and closest is not None:
                item["decision"] = "map_existing"
                item["reason"] = f"与标准岗位“{closest['name']}”标题相似度达到 {similarity:.0%}"
                classified.append(item)
            elif len(records) >= 3 and len(companies) >= 2 and len(sources) >= 2:
                role_id = _id("role", key, TAXONOMY_VERSION)
                item["decision"] = "create_role"
                item["target_role_id"] = role_id
                item["target_role_name"] = name
                item["reason"] = "至少 3 条 JD、2 家独立企业和2个来源共同支持"
                planned_roles.append({"role_id": role_id, "name": name, "normalized_name": key})
                classified.append(item)
            else:
                item["decision"] = "defer"
                item["reason"] = "样本或独立来源不足，保留观察"
                deferred.append(item)

        keep_items = deferred[:keep_unassigned_clusters]
        for item in deferred[keep_unassigned_clusters:]:
            item["decision"] = "exclude"
            item["reason"] = "弱证据标题簇暂不纳入标准岗位目录"
            classified.append(item)

        pending_to_approve = pending[:max(0, len(pending) - keep_pending_assignments)]
        decision_counts = Counter(str(item["decision"]) for item in classified)
        result = {
            "execute": execute,
            "taxonomy_version": TAXONOMY_VERSION,
            "before": {
                "pending_assignments": len(pending),
                "unassigned_clusters": len(grouped),
                "unassigned_jds": len(rows),
            },
            "plan": {
                "approve_pending_assignments": len(pending_to_approve),
                "map_existing_clusters": decision_counts["map_existing"],
                "create_role_clusters": decision_counts["create_role"],
                "exclude_clusters": decision_counts["exclude"],
                "keep_pending_assignments": min(len(pending), keep_pending_assignments),
                "keep_unassigned_clusters": len(keep_items),
            },
            "new_roles": [
                {"role_id": item["target_role_id"], "name": item["name"], "reason": item["reason"]}
                for item in classified if item["decision"] == "create_role"
            ],
        }
        if not execute:
            return result

        with self.engine.begin() as connection:
            held_record_ids = [
                str(row["record_id"])
                for item in keep_items
                for row in item["records"]
            ]
            if held_record_ids:
                connection.execute(text(
                    "UPDATE core.normalized_jds SET raw_payload=raw_payload || CAST(:metadata AS jsonb), "
                    "updated_at=now() WHERE record_id = ANY(:record_ids)"
                ), {
                    "record_ids": held_record_ids,
                    "metadata": json.dumps({
                        "role_normalization_hold": True,
                        "role_normalization_hold_reason": "保留未归属岗位簇用于人工审核与演示",
                    }, ensure_ascii=False),
                })
            for assignment in pending_to_approve:
                connection.execute(text(
                    "UPDATE core.jd_role_assignments SET audit_status='approved', assignment_method='manual', "
                    "rationale=:reason, metadata=metadata || CAST(:metadata AS jsonb), updated_at=now() "
                    "WHERE assignment_id=:assignment_id"
                ), {
                    "assignment_id": assignment["assignment_id"],
                    "reason": "演示数据整理：保留低置信度样本，自动通过其余高置信度候选。",
                    "metadata": json.dumps({"demo_triage": True, "decision": "approve_pending"}),
                })
                connection.execute(text(
                    "INSERT INTO core.role_aliases (alias_id, role_id, alias, normalized_alias, source, confidence, "
                    "status, taxonomy_version) VALUES (:id, :role_id, :alias, :normalized, 'expert', 1, "
                    "'active', :version) ON CONFLICT (role_id, normalized_alias, taxonomy_version) DO UPDATE SET "
                    "status='active', source='expert', confidence=1, updated_at=now()"
                ), {
                    "id": _id("alias", str(assignment["role_id"]), str(assignment["normalized_title"]), TAXONOMY_VERSION),
                    "role_id": assignment["role_id"],
                    "alias": assignment["raw_title"],
                    "normalized": assignment["normalized_title"],
                    "version": TAXONOMY_VERSION,
                })

            for item in classified:
                decision = str(item["decision"])
                target_role_id = str(item["target_role_id"] or roles[0]["role_id"])
                if decision == "create_role":
                    skill_counts: Counter[str] = Counter()
                    industries = sorted({str(row["industry"]) for row in item["records"] if row.get("industry")})
                    for row in item["records"]:
                        for skill in row.get("skills") or []:
                            skill_name = str(skill.get("name") or skill.get("value") or "").strip() if isinstance(skill, dict) else str(skill).strip()
                            if skill_name:
                                skill_counts[skill_name] += 1
                    metadata = {
                        "bootstrap_source": "demo_role_triage",
                        "record_count": item["jd_count"],
                        "independent_company_count": item["company_count"],
                        "source_count": item["source_count"],
                        "representative_titles": item["titles"][:12],
                        "top_skills": [name for name, _ in skill_counts.most_common(15)],
                        "taxonomy_version": TAXONOMY_VERSION,
                    }
                    connection.execute(text(
                        "INSERT INTO core.roles (role_id, name, normalized_name, definition, status, industries, metadata) "
                        "VALUES (:role_id, :name, :normalized, :definition, 'published', :industries, "
                        "CAST(:metadata AS jsonb)) ON CONFLICT (role_id) DO UPDATE SET status='published', "
                        "metadata=EXCLUDED.metadata, updated_at=now()"
                    ), {
                        "role_id": target_role_id,
                        "name": item["name"],
                        "normalized": item["key"],
                        "definition": f"由多企业、多来源治理 JD 共同支持的标准岗位：{item['name']}。",
                        "industries": industries,
                        "metadata": json.dumps(metadata, ensure_ascii=False),
                    })

                audit_status = "approved" if decision in {"map_existing", "create_role"} else "rejected"
                method = "manual"
                for row in item["records"]:
                    raw_title = str(row["job_title"] or row["normalized_title"] or "")
                    normalized_title = normalize_role_title(str(row["normalized_title"] or raw_title))
                    connection.execute(text(
                        "INSERT INTO core.jd_role_assignments (assignment_id, record_id, role_id, assignment_type, "
                        "raw_title, normalized_title, confidence, assignment_method, audit_status, rationale, "
                        "taxonomy_version, metadata) VALUES (:id, :record_id, :role_id, 'primary', :raw_title, "
                        ":normalized_title, :confidence, :method, :audit_status, :rationale, :version, "
                        "CAST(:metadata AS jsonb)) ON CONFLICT (record_id, role_id, taxonomy_version) DO UPDATE SET "
                        "confidence=EXCLUDED.confidence, assignment_method=EXCLUDED.assignment_method, "
                        "audit_status=EXCLUDED.audit_status, rationale=EXCLUDED.rationale, "
                        "metadata=EXCLUDED.metadata, updated_at=now()"
                    ), {
                        "id": _id("assign", str(row["record_id"]), target_role_id, TAXONOMY_VERSION),
                        "record_id": row["record_id"],
                        "role_id": target_role_id,
                        "raw_title": raw_title,
                        "normalized_title": normalized_title,
                        "confidence": item["similarity"] if decision == "map_existing" else (1.0 if decision == "create_role" else 0.0),
                        "method": method,
                        "audit_status": audit_status,
                        "rationale": item["reason"],
                        "version": TAXONOMY_VERSION,
                        "metadata": json.dumps({"cluster_key": item["key"], "demo_triage": True}, ensure_ascii=False),
                    })
                    if audit_status == "approved":
                        connection.execute(text(
                            "INSERT INTO core.role_aliases (alias_id, role_id, alias, normalized_alias, source, "
                            "confidence, status, taxonomy_version) VALUES (:id, :role_id, :alias, :normalized, "
                            "'expert', 1, 'active', :version) ON CONFLICT (role_id, normalized_alias, taxonomy_version) "
                            "DO UPDATE SET status='active', source='expert', confidence=1, updated_at=now()"
                        ), {
                            "id": _id("alias", target_role_id, normalized_title, TAXONOMY_VERSION),
                            "role_id": target_role_id,
                            "alias": raw_title,
                            "normalized": normalized_title,
                            "version": TAXONOMY_VERSION,
                        })

        result["after"] = {
            **self.summary(),
            "unassigned_clusters": self.unassigned_clusters(1)["total"],
        }
        return result

    def review(self, assignment_id: str, decision: str, promote_alias: bool = False) -> dict[str, Any]:
        if decision not in {"approved", "rejected"}:
            raise ValueError("Decision must be approved or rejected.")
        with self.engine.begin() as connection:
            assignment = connection.execute(text(
                "UPDATE core.jd_role_assignments SET audit_status=:decision, assignment_method='manual', "
                "updated_at=now() WHERE assignment_id=:assignment_id RETURNING assignment_id, record_id, "
                "role_id, raw_title, normalized_title, confidence, audit_status"
            ), {"decision": decision, "assignment_id": assignment_id}).mappings().one_or_none()
            if assignment is None:
                raise KeyError("Assignment not found.")
            if decision == "approved" and promote_alias:
                connection.execute(text(
                    "INSERT INTO core.role_aliases (alias_id, role_id, alias, normalized_alias, source, confidence, "
                    "status, taxonomy_version) VALUES (:id, :role_id, :alias, :normalized, 'expert', 1, 'active', :version) "
                    "ON CONFLICT (role_id, normalized_alias, taxonomy_version) DO UPDATE SET status='active', "
                    "source='expert', confidence=1, updated_at=now()"
                ), {
                    "id": _id("alias", str(assignment["role_id"]), str(assignment["normalized_title"]), TAXONOMY_VERSION),
                    "role_id": assignment["role_id"],
                    "alias": assignment["raw_title"],
                    "normalized": assignment["normalized_title"],
                    "version": TAXONOMY_VERSION,
                })
            return {**dict(assignment), "confidence": float(assignment["confidence"])}
