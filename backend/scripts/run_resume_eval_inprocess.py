"""In-process evaluation of the resume extraction pipeline.

Runs the same deterministic pipeline as the API (text extraction -> rule
profile -> evidence analysis -> skill directory) directly over a local folder
of resumes, then scores the resulting facts against the generated gold CSV.

Why in-process: the comparison experiment must use one text extractor and one
scoring function for every arm. Calling the HTTP API adds server startup,
polling and storage variance without measuring anything different.

Usage (from ``backend/``):

    BACKEND_DATABASE_URL="sqlite:///./storage/demo.db" \
    python scripts/run_resume_eval_inprocess.py \
        --resume-dir ../resume_extraction_accuracy/resumes \
        --gold ../resume_extraction_accuracy/gold/synthetic_gold.csv
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select

from app.db.session import SessionLocal
from app.domain.talent_profile.profile import SkillCatalog
from app.services.evaluation_ops.resume_extraction_evaluator import (
    SUPPORTED_MODULES,
    Fact,
    Metrics,
    profile_to_facts,
    score_by_module,
    score_facts,
)
from app.services.talent_profile.document_parser import extract_document
from app.services.talent_profile.evidence_analyzer import attach_evidence_analyses
from app.services.talent_profile.profile_service import (
    _apply_skill_directory,
    _assign_proficiency_levels,
    _build_profile,
)

RESUME_SUFFIXES = {".pdf", ".docx", ".doc"}


@dataclass
class ArmResult:
    resume_id: str
    facts: list[Fact]
    method: str


def read_gold(path: Path) -> list[Fact]:
    facts: list[Fact] = []
    with path.open(encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            resume_id = (row.get("简历编号") or "").strip()
            module = (row.get("模块") or "").strip()
            record = (row.get("记录编号") or "").strip()
            field = (row.get("字段") or "").strip()
            value = (row.get("人工标准答案") or "").strip()
            if resume_id and module and record and field and value:
                facts.append(Fact(resume_id, module, record, field, value))
    return facts


def load_catalog() -> list[SkillCatalog]:
    try:
        with SessionLocal() as session:
            return list(session.scalars(select(SkillCatalog)).all())
    except Exception as error:  # noqa: BLE001
        print(f"warning: skill catalog unavailable ({error}); continuing without it", file=sys.stderr)
        return []


def run_arm(resume_dir: Path, skills: list[SkillCatalog], limit: int) -> list[ArmResult]:
    paths = sorted(
        path for path in resume_dir.iterdir()
        if path.is_file() and path.suffix.lower() in RESUME_SUFFIXES
    )
    if limit:
        paths = paths[:limit]

    results: list[ArmResult] = []
    for path in paths:
        resume_id = path.stem
        try:
            extracted = extract_document(path)
            payload = _build_profile(extracted.text, skills)
            attach_evidence_analyses(payload)
            _assign_proficiency_levels(payload)
            _apply_skill_directory(payload)
            facts = profile_to_facts(resume_id, payload)
        except Exception as error:  # noqa: BLE001 - one bad file must not abort the run
            print(f"skip {path.name}: {error}", file=sys.stderr)
            continue
        results.append(ArmResult(resume_id, facts, extracted.method))
    return results


def restrict_to_gold(actual: list[Fact], expected: list[Fact]) -> list[Fact]:
    """Only score fields the gold annotates; other fields are 'not evaluated'."""

    allowed = {(fact.resume_id, fact.module, fact.field) for fact in expected}
    return [fact for fact in actual if (fact.resume_id, fact.module, fact.field) in allowed]


def metrics_row(module: str, metrics: Metrics) -> dict[str, object]:
    return {
        "module": module,
        "expected": metrics.expected,
        "correct": metrics.correct,
        "missing": metrics.missing,
        "extra": metrics.extra,
        "precision": round(metrics.precision, 4),
        "recall": round(metrics.recall, 4),
        "f1": round(metrics.f1, 4),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--resume-dir", default="../resume_extraction_accuracy/resumes")
    parser.add_argument("--gold", default="../resume_extraction_accuracy/gold/synthetic_gold.csv")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--output", default="")
    args = parser.parse_args(argv)

    resume_dir = Path(args.resume_dir)
    gold_path = Path(args.gold)
    if not resume_dir.is_dir() or not gold_path.is_file():
        print("resume dir or gold file not found", file=sys.stderr)
        return 2

    expected = read_gold(gold_path)
    skills = load_catalog()

    print(f"resumes: {len(list(resume_dir.iterdir()))} | gold facts: {len(expected)} | catalog: {len(skills)}")
    results = run_arm(resume_dir, skills, args.limit)
    processed = {result.resume_id for result in results}
    expected = [fact for fact in expected if fact.resume_id in processed]
    actual: list[Fact] = []
    for result in results:
        resume_expected = [fact for fact in expected if fact.resume_id == result.resume_id]
        actual.extend(restrict_to_gold(result.facts, resume_expected))

    overall, _ = score_facts(expected, actual)
    by_module = score_by_module(expected, actual)

    rows = [metrics_row(module, metrics) for module, metrics in by_module.items()]
    table: list[dict[str, object]] = [*rows, metrics_row("总体", overall)]

    print()
    print(f"{'模块':12} {'标注':>6} {'正确':>6} {'漏提':>6} {'多提':>6} {'Precision':>10} {'Recall':>8} {'F1':>8}")
    for row in table:
        print(
            f"{row['module']:12} {row['expected']:>6} {row['correct']:>6} {row['missing']:>6} "
            f"{row['extra']:>6} {row['precision']:>10.4f} {row['recall']:>8.4f} {row['f1']:>8.4f}"
        )

    # Acceptance metric documented in the dataset README.
    acceptance = overall.correct / (overall.expected + overall.extra) if (overall.expected + overall.extra) else 0.0
    print(f"\n综合提取准确率 = TP / (gold + FP) = {acceptance:.4f}")

    payload = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "resumes": len(results),
        "gold_facts": len(expected),
        "skipped_resumes": max(0, len({fact.resume_id for fact in read_gold(gold_path)}) - len({result.resume_id for result in results})),
        "overall": metrics_row("总体", overall),
        "acceptance_accuracy": round(acceptance, 4),
        "by_module": rows,
        "methods": sorted({result.method for result in results}),
    }
    output_path = Path(args.output) if args.output else (
        Path(__file__).resolve().parents[2]
        / "resume_extraction_accuracy"
        / "results"
        / f"inprocess_{datetime.now():%Y%m%d_%H%M%S}.json"
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"wrote {output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
