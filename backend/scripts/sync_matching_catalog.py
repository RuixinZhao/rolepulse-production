"""Synchronize evidence-backed source data into the operational matching catalogue."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.core.config import settings
from app.db.session import SessionLocal
from app.repositories.data_governance.file_knowledge_graph import FileKnowledgeGraphRepository
from app.services.data_governance.matching_catalog_sync import sync_matching_catalog


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--sqlite-path",
        type=Path,
        default=ROOT / "data" / "jobgraph.db",
        help="Legacy SQLite business catalogue; resumes and users are never copied.",
    )
    parser.add_argument(
        "--graph-root",
        type=Path,
        default=settings.knowledge_graph_store_path,
        help="Directory containing canonical schema-v2 knowledge graph JSON documents.",
    )
    args = parser.parse_args()
    if not args.sqlite_path.is_file():
        parser.error(f"SQLite catalogue does not exist: {args.sqlite_path}")
    if not args.graph_root.is_dir():
        parser.error(f"Knowledge graph directory does not exist: {args.graph_root}")

    with SessionLocal() as session:
        summary = sync_matching_catalog(
            session,
            sqlite_path=args.sqlite_path,
            graph_repository=FileKnowledgeGraphRepository(args.graph_root),
        )
    print(json.dumps(summary.to_dict(), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
