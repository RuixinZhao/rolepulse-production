"""Resume extraction anchor report.

Runs the deterministic extraction pipeline over a directory of resumes and
reports the two metrics that matter for evidence review:

* ``anchor_coverage`` — share of extracted items that point at a source block
* ``unclassified_ratio`` — share of source lines nobody claimed

It needs no gold labels, so it can run on every commit as a regression gate.

Usage (from ``backend/``):

    BACKEND_DATABASE_URL="sqlite:///./storage/demo.db" \
    python scripts/resume_anchor_report.py --resume-dir tests/fixtures/resumes
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

# Allow ``python scripts/resume_anchor_report.py`` from the backend directory.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select

from app.db.session import SessionLocal
from app.domain.talent_profile.profile import SkillCatalog
from app.services.talent_profile.document_parser import extract_document
from app.services.talent_profile.profile_service import _build_profile
from app.services.talent_profile.resume_blocks import (
    annotate_payload,
    build_blocks,
    build_diagnostics,
    review_summary,
)

SUPPORTED_SUFFIXES = {".pdf", ".docx", ".doc"}


@dataclass
class FileReport:
    file: str
    method: str
    blocks: int
    items: int
    anchored: int
    anchor_coverage: float
    unclassified: int
    unclassified_ratio: float
    diagnostics: list[str]


def _skills() -> list[SkillCatalog]:
    try:
        with SessionLocal() as session:
            return list(session.scalars(select(SkillCatalog)).all())
    except Exception:  # noqa: BLE001 - the report still works without a catalog
        return []


def analyse(path: Path, skills: list[SkillCatalog]) -> FileReport:
    extracted = extract_document(path)
    blocks = build_blocks(extracted)
    payload = _build_profile(extracted.text, skills)
    summary = annotate_payload(payload, blocks)
    diagnostics = build_diagnostics(
        payload, blocks, method=extracted.method, unclassified=summary["unclassified_blocks"]
    )
    review = review_summary(
        payload, block_count=len(blocks), unclassified=summary["unclassified_blocks"]
    )
    items = review["items"]
    return FileReport(
        file=path.name,
        method=extracted.method,
        blocks=len(blocks),
        items=items,
        anchored=review["anchored"],
        anchor_coverage=round(review["anchored"] / items, 4) if items else 1.0,
        unclassified=summary["unclassified"],
        unclassified_ratio=round(summary["unclassified"] / len(blocks), 4) if blocks else 0.0,
        diagnostics=sorted({item["code"] for item in diagnostics}),
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--resume-dir", default="tests/fixtures/resumes")
    parser.add_argument("--limit", type=int, default=0, help="0 means every supported file")
    parser.add_argument("--json", dest="json_path", default="")
    args = parser.parse_args(argv)

    directory = Path(args.resume_dir)
    if not directory.is_dir():
        print(f"resume directory not found: {directory}", file=sys.stderr)
        return 2

    paths = sorted(
        path
        for path in directory.iterdir()
        if path.is_file() and path.suffix.lower() in SUPPORTED_SUFFIXES
    )
    if args.limit:
        paths = paths[: args.limit]
    if not paths:
        print(f"no supported resumes under {directory}", file=sys.stderr)
        return 2

    skills = _skills()
    reports: list[FileReport] = []
    for path in paths:
        try:
            reports.append(analyse(path, skills))
        except Exception as error:  # noqa: BLE001 - one bad file must not stop the report
            print(f"skip {path.name}: {error}", file=sys.stderr)

    if not reports:
        print("no resume could be analysed", file=sys.stderr)
        return 1

    total_items = sum(report.items for report in reports)
    total_anchored = sum(report.anchored for report in reports)
    total_blocks = sum(report.blocks for report in reports)
    total_unclassified = sum(report.unclassified for report in reports)

    print(f"{'file':32} {'method':34} {'blocks':>6} {'items':>6} {'cov':>6} {'uncls':>6}")
    for report in reports:
        print(
            f"{report.file:32} {report.method:34} {report.blocks:6d} "
            f"{report.items:6d} {report.anchor_coverage:6.1%} {report.unclassified_ratio:6.1%}"
        )
    print("-" * 100)
    print(
        f"files={len(reports)} blocks={total_blocks} items={total_items} "
        f"anchor_coverage={(total_anchored / total_items if total_items else 1):.1%} "
        f"unclassified_ratio={(total_unclassified / total_blocks if total_blocks else 0):.1%}"
    )

    if args.json_path:
        Path(args.json_path).write_text(
            json.dumps(
                {
                    "files": [asdict(report) for report in reports],
                    "summary": {
                        "files": len(reports),
                        "blocks": total_blocks,
                        "items": total_items,
                        "anchor_coverage": round(total_anchored / total_items, 4)
                        if total_items
                        else 1.0,
                        "unclassified_ratio": round(total_unclassified / total_blocks, 4)
                        if total_blocks
                        else 0.0,
                    },
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        print(f"wrote {args.json_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
