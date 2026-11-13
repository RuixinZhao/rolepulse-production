"""Build the deterministic learning-blueprint coverage catalogue.

The catalogue is deliberately generated from the active matching catalogue, not
from a language model.  A record is labelled ``curated`` only when it has a
reviewed blueprint or a verified first-party resource; all other generated
records retain their ``parameterized`` or ``needs_review`` status.
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

from sqlalchemy import select

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.db.session import SessionLocal
from app.domain.career_path.models import LearningResource
from app.domain.matching_diagnosis.models import Job, JobVersion
from app.domain.talent_profile.profile import SkillCatalog


OUTPUT = ROOT / "data" / "seed" / "learning_blueprint_catalog.json"
CURATED = ROOT / "data" / "seed" / "learning_blueprints.json"


FAMILY_RULES = (
    ("cloud_native", ("云原生", "容器", "Kubernetes", "Docker", "CI/CD", "运维", "可观测", "服务网格", "基础设施")),
    ("data_engineering", ("数据", "SQL", "ETL", "仓库", "Flink", "Spark", "Kafka", "流处理")),
    ("machine_learning", ("机器学习", "深度学习", "PyTorch", "TensorFlow", "模型", "特征", "算法")),
    ("llm_application", ("大模型", "RAG", "Prompt", "Agent", "向量", "Transformer", "检索")),
    ("frontend", ("前端", "Vue", "React", "TypeScript", "JavaScript", "CSS", "HTML")),
    ("backend", ("软件工程", "后端", "Java", "Python", "Go", "Rust", "网络", "并发", "API")),
    ("security", ("安全", "加密", "隐私", "威胁", "审计", "攻防", "合规")),
    ("product_design", ("产品", "需求", "用户", "交互", "设计", "运营", "项目管理")),
)


def family_for(name: str, category: str) -> str:
    text = f"{name} {category}".casefold()
    for family, keywords in FAMILY_RULES:
        if any(keyword.casefold() in text for keyword in keywords):
            return family
    return "general_engineering"


def main() -> None:
    curated_ids = {item["skill_id"] for item in json.loads(CURATED.read_text(encoding="utf-8"))}
    with SessionLocal() as session:
        resources = list(session.scalars(select(LearningResource)))
        resource_by_skill = {item.skill_id: item for item in resources if item.url}
        jobs = list(session.scalars(select(Job).where(Job.active.is_(True))))
        versions = list(session.scalars(select(JobVersion)))
        frequency: Counter[str] = Counter()
        latest_versions: dict[str, JobVersion] = {}
        for version in versions:
            existing = latest_versions.get(version.job_id)
            if existing is None or version.published_at > existing.published_at:
                latest_versions[version.job_id] = version
            for requirement in version.requirements or []:
                if isinstance(requirement, dict) and requirement.get("skill_id"):
                    frequency[str(requirement["skill_id"])] += 1
        skills = list(session.scalars(select(SkillCatalog)))

    ranked_skills = sorted(skills, key=lambda item: (-frequency[item.id], item.name, item.id))[:500]
    skill_records = []
    for skill in ranked_skills:
        resource = resource_by_skill.get(skill.id)
        status = "curated" if skill.id in curated_ids else ("parameterized" if resource else "needs_review")
        skill_records.append({
            "skill_id": skill.id,
            "skill_name": skill.name,
            "capability_family": family_for(skill.name, skill.category),
            "template_key": "go_service" if skill.name in {"Go", "Golang"} else family_for(skill.name, skill.category),
            "category": skill.category,
            "review_status": status,
            "estimated_hours": skill.estimated_hours,
            "source": ({"title": resource.title, "provider": resource.provider, "url": resource.url} if resource else None),
        })

    profile_records = []
    for job in sorted(jobs, key=lambda item: (-len((latest_versions.get(item.id).requirements if latest_versions.get(item.id) else [])), item.name))[:200]:
        version = latest_versions.get(job.id)
        requirement_ids = [str(item["skill_id"]) for item in (version.requirements if version else []) if isinstance(item, dict) and item.get("skill_id")]
        families = Counter(record["capability_family"] for record in skill_records if record["skill_id"] in requirement_ids)
        profile_records.append({
            "job_id": job.id,
            "job_name": job.name,
            "industry": job.industry,
            "capability_focus": [name for name, _ in families.most_common(3)],
            "priority_skill_ids": requirement_ids[:8],
            "review_status": "parameterized",
        })
    OUTPUT.write_text(json.dumps({
        "schema_version": "1.0",
        "generated_by": "deterministic-catalog-builder",
        "coverage": {"skills": len(skill_records), "roles": len(profile_records)},
        "skills": skill_records,
        "role_profiles": profile_records,
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Generated {len(skill_records)} skill records and {len(profile_records)} role profiles: {OUTPUT}")


if __name__ == "__main__":
    main()
