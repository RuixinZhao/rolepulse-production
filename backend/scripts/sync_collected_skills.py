"""Backfill governed JD skill observations into the operational skill catalogue."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.core.config import BACKEND_ROOT
from app.db.session import SessionLocal, engine
from app.domain.talent_profile import profile as profile_models  # noqa: F401
from app.domain.talent_profile.skill_governance import (
    SkillCandidate,
    SkillObservation,
    SkillSyncBatch,
)
from app.services.data_governance.skill_catalog_sync import (
    SkillCatalogSyncService,
    load_governed_records,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--input",
        type=Path,
        default=BACKEND_ROOT / "data" / "governed_jds.json",
    )
    parser.add_argument(
        "--promote-pending",
        action="store_true",
        help="Publish all previously collected pending skill candidates into skill_catalog.",
    )
    parser.add_argument("--task-id", default="historical_governed_jds_v1")
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Persist the backfill. Without this flag the command is a dry run.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if args.apply:
        SkillSyncBatch.__table__.create(engine, checkfirst=True)
        SkillCandidate.__table__.create(engine, checkfirst=True)
        SkillObservation.__table__.create(engine, checkfirst=True)
    records = load_governed_records(args.input)
    with SessionLocal() as session:
        service = SkillCatalogSyncService(session)
        if args.promote_pending:
            if not args.apply:
                raise ValueError("--promote-pending requires --apply")
            result = {"status": "success", **service.publish_pending_candidates()}
        else:
            result = service.sync_records(
                source_task_id=args.task_id,
                records=records,
                dry_run=not args.apply,
            )
    print(json.dumps({"input": str(args.input), **result}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
