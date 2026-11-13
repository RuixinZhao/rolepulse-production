#!/usr/bin/env python3
"""Clean and import a capped historical-JD selection into PostgreSQL.

The source dataset exposes only a publication year. ``published_at`` therefore
uses January 1 as a sortable representative date, while ``date_confidence`` and
``raw_payload.historical_date_precision`` explicitly preserve year precision.
Granular evolution windows must exclude these rows; annual windows may use them.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine, text


BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.repositories.data_governance.governance_storage import GovernanceStorageRepository
from app.services.data_governance.data_cleaning.processor import JdCleaningProcessor


DATASET_ID = "dataset_china_online_jobs_history_2016_2022_v1"
SOURCE_URL = "https://data.mendeley.com/datasets/6jv5nc9yb7/1"
EXCLUDED_ROLES = {"采购专员", "项目经理"}
EXCLUDED_TITLE_PATTERNS = (re.compile(r"环境安全"), re.compile(r"生产安全"))
TECH_SKILLS: dict[str, tuple[str, ...]] = {
    "Java": (r"(?i)(?<![a-z])java(?![a-z])",),
    "C++": (r"(?i)(?<![a-z0-9])c\+\+(?![a-z0-9])",),
    "C#": (r"(?i)(?<![a-z0-9])c#(?![a-z0-9])",),
    "Go": (r"(?i)(?<![a-z])golang(?![a-z])", r"(?i)(?<![a-z])go语言"),
    "JavaScript": (r"(?i)(?<![a-z])javascript(?![a-z])", r"(?i)(?<![a-z])js(?![a-z])"),
    "TypeScript": (r"(?i)(?<![a-z])typescript(?![a-z])",),
    "Vue": (r"(?i)(?<![a-z])vue(?:\.js)?(?![a-z])",),
    "React": (r"(?i)(?<![a-z])react(?:\.js)?(?![a-z])",),
    "Spring": (r"(?i)(?<![a-z])spring(?:boot| cloud)?(?![a-z])",),
    "SQL": (r"(?i)(?<![a-z])sql(?![a-z])",),
    "MySQL": (r"(?i)(?<![a-z])mysql(?![a-z])",),
    "Redis": (r"(?i)(?<![a-z])redis(?![a-z])",),
    "Docker": (r"(?i)(?<![a-z])docker(?![a-z])",),
    "Linux": (r"(?i)(?<![a-z])linux(?![a-z])",),
    "Git": (r"(?i)(?<![a-z])git(?![a-z])",),
    "Jenkins": (r"(?i)(?<![a-z])jenkins(?![a-z])",),
    "CI/CD": (r"(?i)ci\s*/\s*cd",),
    "Android": (r"(?i)(?<![a-z])android(?![a-z])",),
    "iOS": (r"(?i)(?<![a-z])ios(?![a-z])",),
    "Unity": (r"(?i)(?<![a-z])unity(?:3d)?(?![a-z])",),
    "OpenCV": (r"(?i)(?<![a-z])opencv(?![a-z])",),
    "NLP": (r"(?i)(?<![a-z])nlp(?![a-z])", r"自然语言处理"),
}

NON_DATABASE_FIELDS = {"id", "job_id", "normalized_location"}


def database_url_from_env() -> str:
    value = os.getenv("GOVERNANCE_STORAGE_DATABASE_URL", "").strip()
    if value:
        return value
    env_path = BACKEND_ROOT / ".env"
    if not env_path.exists():
        return ""
    for line in env_path.read_text(encoding="utf-8").splitlines():
        if line.startswith("GOVERNANCE_STORAGE_DATABASE_URL="):
            return line.split("=", 1)[1].strip().strip("\"'")
    return ""


def stable_id(prefix: str, fingerprint: str) -> str:
    return f"{prefix}_{hashlib.sha256(fingerprint.encode('utf-8')).hexdigest()[:24]}"


def extra_skills(text_value: str) -> list[str]:
    return sorted(
        canonical
        for canonical, patterns in TECH_SKILLS.items()
        if any(re.search(pattern, text_value) for pattern in patterns)
    )


def load_selection(path: Path, per_role: int) -> list[dict[str, Any]]:
    counts: Counter[str] = Counter()
    selected: list[dict[str, Any]] = []
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            item = json.loads(line)
            role_name = str(item.get("role_name") or "").strip()
            title = str(item.get("job_title") or "").strip()
            if role_name in EXCLUDED_ROLES or any(pattern.search(title) for pattern in EXCLUDED_TITLE_PATTERNS):
                continue
            if counts[str(item["role_id"])] >= per_role:
                continue
            counts[str(item["role_id"])] += 1
            selected.append(item)
    return selected


def build_records(
    items: list[dict[str, Any]],
    per_role: int,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    now = datetime.now(timezone.utc).isoformat()
    processor = JdCleaningProcessor(new_id=lambda prefix: f"{prefix}_unused", now=lambda: now)
    records: list[dict[str, Any]] = []
    assignments: list[dict[str, Any]] = []
    for index, item in enumerate(items, start=1):
        fingerprint = str(item["fingerprint"])
        year = int(item["year"])
        salary_min = item.get("salary_min")
        salary_max = item.get("salary_max")
        salary = ""
        if salary_min is not None or salary_max is not None:
            salary = f"{salary_min or ''}-{salary_max or ''}元/月"
        raw = {
            "company_name": item.get("company_name") or "",
            "job_title": item.get("job_title") or "",
            "city": item.get("city") or "",
            "salary": salary,
            "experience": item.get("experience") or "",
            "job_description": item.get("job_description") or "",
            "published_at": f"{year}-01-01",
            "crawled_at": now,
            "source_name": "Mendeley Data / China online job postings",
            "source_url": SOURCE_URL,
        }
        record = processor.normalize_record(raw, DATASET_ID, index)
        record_id = stable_id("doc_hist", fingerprint)
        record["id"] = record_id
        record["record_id"] = record_id
        record["source_mode"] = "static"
        record["source_layer"] = "manual_upload"
        record["source_domain"] = "data.mendeley.com"
        record["normalized_source_url"] = SOURCE_URL
        record["source_job_key"] = fingerprint
        record["platform_job_id"] = fingerprint[:24]
        record["date_confidence"] = "year"
        record["salary_min"] = salary_min
        record["salary_max"] = salary_max
        record["salary_period"] = "month" if salary else None
        record["skills"] = sorted(set(record.get("skills") or []) | set(extra_skills(record["raw_text"])))
        record["quality_score"] = round(min(1.0, max(0.75, float(item.get("confidence") or 0.8))), 4)
        record["compliance_status"] = "public_research_dataset"
        record["cleaning_status"] = "valid"
        record["source_independence_weight"] = 1.0
        record["source_cluster_key"] = f"mendeley:{record.get('normalized_company_name') or 'unknown'}"
        record["is_latest_version"] = True
        record["raw_payload"] = {
            "provenance": "Mendeley Data DOI 10.17632/6jv5nc9yb7.1",
            "source_file": item.get("source_file"),
            "historical_date_precision": "year",
            "original_year": year,
            "representative_date_policy": "January 1 is storage-only; use annual aggregation",
            "jobtitle_confidence": item.get("confidence"),
            "matched_alias": item.get("matched_alias"),
            "selection_method": item.get("match_method"),
            "selection_cap_per_role": per_role,
            "headcount": item.get("headcount"),
        }
        processor.mark_invalid([record])
        processor.apply_cleaning_rules(record)
        if record["cleaning_status"] != "valid":
            continue
        for field in NON_DATABASE_FIELDS:
            record.pop(field, None)
        records.append(record)
        assignments.append(
            {
                "assignment_id": stable_id("assign_hist", fingerprint),
                "record_id": record_id,
                "role_id": item["role_id"],
                "raw_title": record["job_title"],
                "normalized_title": record["normalized_title"],
                "confidence": round(float(item.get("confidence") or 0.8), 4),
                "assignment_method": "alias_exact" if item.get("match_method") == "alias_exact" else "manual",
                "rationale": f"历史数据集岗位别名匹配：{item.get('matched_alias') or item.get('role_name')}",
                "metadata": {
                    "provenance": "historical_dataset_import",
                    "source_file": item.get("source_file"),
                    "role_name": item.get("role_name"),
                },
            }
        )
    return records, assignments


def persist(
    database_url: str,
    records: list[dict[str, Any]],
    assignments: list[dict[str, Any]],
    per_role: int,
) -> dict[str, int]:
    engine = create_engine(database_url, pool_pre_ping=True)
    repository = GovernanceStorageRepository(database_url, engine=engine)
    now = datetime.now(timezone.utc).isoformat()
    with engine.begin() as connection:
        existing_hashes = {
            row[0]: row[1]
            for row in connection.execute(
                text(
                    "SELECT normalized_hash, dataset_id FROM core.normalized_jds "
                    "WHERE normalized_hash IS NOT NULL"
                )
            )
        }
        existing_record_ids = {
            row[0]
            for row in connection.execute(text("SELECT record_id FROM core.normalized_jds"))
        }
        pairs = [
            (record, assignment)
            for record, assignment in zip(records, assignments, strict=True)
            if existing_hashes.get(record.get("normalized_hash")) in {None, DATASET_ID}
        ]
        records = [pair[0] for pair in pairs]
        assignments = [pair[1] for pair in pairs]
        new_record_count = sum(
            1
            for record in records
            if record["record_id"] not in existing_record_ids
        )
        connection.execute(
            text(
                "INSERT INTO core.datasets (dataset_id, name, source_type, source_mode, source_layer, "
                "file_name, file_type, record_count, status, metadata, created_at, updated_at) VALUES ("
                ":dataset_id, :name, 'research_dataset', 'static', 'manual_upload', :file_name, 'dta', "
                ":record_count, 'governed', CAST(:metadata AS jsonb), :now, :now) "
                "ON CONFLICT (dataset_id) DO UPDATE SET record_count=EXCLUDED.record_count, "
                "status='governed', metadata=EXCLUDED.metadata, updated_at=EXCLUDED.updated_at"
            ),
            {
                "dataset_id": DATASET_ID,
                "name": "中国在线招聘历史样本（2016—2022）",
                "file_name": "raw_sample_part1-10.dta",
                "record_count": len(records),
                "metadata": json.dumps(
                    {
                        "source_url": SOURCE_URL,
                        "doi": "10.17632/6jv5nc9yb7.1",
                        "date_precision": "year",
                        "selection_cap_per_role": per_role,
                        "selection_scope": "published local computer-related standard roles",
                    },
                    ensure_ascii=False,
                ),
                "now": now,
            },
        )
        repository._upsert_records(connection, records)
        assignment_sql = text(
            "INSERT INTO core.jd_role_assignments (assignment_id, record_id, role_id, assignment_type, "
            "raw_title, normalized_title, confidence, assignment_method, audit_status, rationale, "
            "taxonomy_version, metadata, created_at, updated_at) VALUES (:assignment_id, :record_id, "
            ":role_id, 'primary', :raw_title, :normalized_title, :confidence, :assignment_method, "
            "'approved', :rationale, 'role-taxonomy-v1', CAST(:metadata AS jsonb), :now, :now) "
            "ON CONFLICT (record_id, role_id, taxonomy_version) DO UPDATE SET confidence=EXCLUDED.confidence, "
            "assignment_method=EXCLUDED.assignment_method, audit_status='approved', rationale=EXCLUDED.rationale, "
            "metadata=EXCLUDED.metadata, updated_at=EXCLUDED.updated_at"
        )
        for assignment in assignments:
            connection.execute(
                assignment_sql,
                {**assignment, "metadata": json.dumps(assignment["metadata"], ensure_ascii=False), "now": now},
            )
    return {
        "new_records": new_record_count,
        "upserted_records": len(records),
        "assignments": len(assignments),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--per-role", type=int, default=10)
    parser.add_argument("--database-url", default=database_url_from_env())
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    items = load_selection(args.input, max(1, args.per_role))
    records, assignments = build_records(items, args.per_role)
    summary = {
        "selected": len(items),
        "clean_valid": len(records),
        "roles": len({item["role_id"] for item in items}),
        "max_per_role": args.per_role,
        "years": dict(sorted(Counter(int(item["year"]) for item in items).items())),
        "excluded_roles": sorted(EXCLUDED_ROLES),
    }
    if args.apply:
        if not args.database_url:
            raise SystemExit("GOVERNANCE_STORAGE_DATABASE_URL or --database-url is required")
        summary.update(persist(args.database_url, records, assignments, args.per_role))
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
