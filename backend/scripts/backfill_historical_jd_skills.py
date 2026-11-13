#!/usr/bin/env python3
"""Re-extract skills for governed historical JDs using the current dictionary."""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter
from pathlib import Path

from sqlalchemy import create_engine, text


BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.services.data_governance.data_cleaning.processor import JdCleaningProcessor


DEFAULT_DATASET_ID = "dataset_china_online_jobs_history_2016_2022_v1"
EXTRACTION_VERSION = "skill-dictionary-v3"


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


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset-id", default=DEFAULT_DATASET_ID)
    parser.add_argument("--database-url", default=database_url_from_env())
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    if not args.database_url:
        raise SystemExit("GOVERNANCE_STORAGE_DATABASE_URL or --database-url is required")

    engine = create_engine(args.database_url, pool_pre_ping=True)
    processor = JdCleaningProcessor(lambda _: "unused", lambda: "unused")
    with engine.connect() as connection:
        rows = list(
            connection.execute(
                text(
                    "SELECT record_id, job_title, raw_text, skills FROM core.normalized_jds "
                    "WHERE dataset_id=:dataset_id AND cleaning_status='valid'"
                ),
                {"dataset_id": args.dataset_id},
            ).mappings()
        )

    updates = []
    skill_counts: Counter[str] = Counter()
    before_empty = 0
    after_empty = 0
    changed = 0
    for row in rows:
        before = sorted(str(item) for item in (row["skills"] or []))
        before_empty += not before
        extracted = processor.extract_skills(f"{row['job_title'] or ''}\n{row['raw_text'] or ''}")
        after_empty += not extracted
        skill_counts.update(extracted)
        changed += before != extracted
        updates.append(
            {
                "record_id": row["record_id"],
                "skills": json.dumps(extracted, ensure_ascii=False),
                "version": EXTRACTION_VERSION,
                "count": len(extracted),
            }
        )

    if args.apply:
        with engine.begin() as connection:
            connection.execute(
                text(
                    "UPDATE core.normalized_jds SET skills=CAST(:skills AS jsonb), "
                    "raw_payload=jsonb_set(jsonb_set(raw_payload, '{skill_extraction_version}', "
                    "to_jsonb(CAST(:version AS text)), true), '{skill_extraction_count}', "
                    "to_jsonb(CAST(:count AS integer)), true), updated_at=now() "
                    "WHERE record_id=:record_id"
                ),
                updates,
            )

    print(
        json.dumps(
            {
                "dataset_id": args.dataset_id,
                "records": len(rows),
                "changed": changed,
                "empty_before": before_empty,
                "empty_after": after_empty,
                "coverage_before": round(1 - before_empty / max(len(rows), 1), 4),
                "coverage_after": round(1 - after_empty / max(len(rows), 1), 4),
                "average_skills_after": round(sum(skill_counts.values()) / max(len(rows), 1), 2),
                "top_skills": skill_counts.most_common(20),
                "applied": args.apply,
                "extraction_version": EXTRACTION_VERSION,
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
