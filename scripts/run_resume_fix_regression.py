"""Offline development-set regression; never calls an LLM or alters old runs."""
from __future__ import annotations
import argparse
from collections import Counter
import csv
import hashlib
import json
import os
from pathlib import Path
import random
import statistics
import sys
import time
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
os.environ["BACKEND_DATABASE_URL"] = "sqlite:///:memory:"
from app.services.talent_profile.document_parser import extract_document
from app.services.talent_profile.profile_service import _build_profile, _assign_proficiency_levels, _apply_skill_directory
from app.services.talent_profile.evidence_analyzer import attach_evidence_analyses
from app.services.talent_profile.resume_blocks import build_blocks, annotate_payload
from app.services.evaluation_ops.resume_extraction_evaluator import score_facts
from report_resume_comparison_5000 import facts_for, metrics_sum, MODULES


def main():
    ap = argparse.ArgumentParser(__doc__)
    ap.add_argument("--count", type=int, default=100)
    ap.add_argument("--seed", type=int, default=20261112)
    ap.add_argument("--baseline", type=Path, default=ROOT / "output/resume_comparison_5000_20261112")
    ap.add_argument("--output", type=Path, required=True)
    args = ap.parse_args()
    dataset = ROOT / "output/resume_benchmark_5000_v1"
    manifest = [json.loads(s) for s in (dataset / "manifests/resumes.jsonl").read_text(encoding="utf8").splitlines()]
    rows = sorted(random.Random(args.seed).sample([r for r in manifest if r["split"] == "dev"], args.count), key=lambda r: r["resume_id"])
    out = args.output
    out.mkdir(parents=True, exist_ok=False)
    (out / "predictions").mkdir()
    (out / "sample_manifest.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf8")
    skills = [SimpleNamespace(**r) for r in json.loads((args.baseline / "catalog_snapshot.json").read_text(encoding="utf8"))]
    # Inference before loading gold; unchanged read-only frozen catalog.
    predictions = {}
    for index, row in enumerate(rows, 1):
        started = time.monotonic()
        path = dataset / row["file"]
        if hashlib.sha256(path.read_bytes()).hexdigest() != row["sha256"]:
            raise ValueError("Input hash mismatch")
        doc = extract_document(path)
        profile = _build_profile(doc.text, skills)
        attach_evidence_analyses(profile)
        _assign_proficiency_levels(profile)
        _apply_skill_directory(profile)
        annotate_payload(profile, build_blocks(doc))
        prediction = {"resume_id": row["resume_id"], "status": "success", "profile": profile,
            "seconds": time.monotonic() - started, "api_calls": 0,
            "text_sha256": hashlib.sha256(doc.text.encode()).hexdigest()}
        predictions[row["resume_id"]] = prediction
        (out / "predictions" / (row["resume_id"] + ".json")).write_text(json.dumps(prediction, ensure_ascii=False, indent=2), encoding="utf8")
        if index % 25 == 0:
            print(f"parsed={index}/{len(rows)}", flush=True)
    annotations = {a["resume_id"]: a for a in map(json.loads, (dataset / "gold/annotations.jsonl").read_text(encoding="utf8").splitlines())}
    summaries = {}
    records = {}
    errors = []
    for arm in ("before", "after_rules", "deepseek_saved"):
        per_resume = []
        for row in rows:
            rid = row["resume_id"]
            prediction = predictions[rid] if arm == "after_rules" else json.loads((args.baseline / ("pipeline" if arm == "before" else "deepseek_direct") / (rid + ".json")).read_text(encoding="utf8"))
            assert prediction["text_sha256"] == predictions[rid]["text_sha256"]
            expected, actual = facts_for(annotations[rid], prediction["profile"])
            metrics, details = score_facts(expected, actual)
            if arm == "after_rules":
                errors.extend(d for d in details if d["result"] != "正确")
            modules = {}
            for module in MODULES:
                m = score_facts([f for f in expected if f.module == module], [f for f in actual if f.module == module])[0]
                modules[module] = (m.correct, m.expected, m.extra)
            per_resume.append({"resume_id": rid, "status": prediction["status"], "overall": (metrics.correct, metrics.expected, metrics.extra), "modules": modules, "f1": metrics.f1})
        records[arm] = per_resume
        summaries[arm] = {"count": len(rows), "success": sum(r["status"] == "success" for r in per_resume),
            "overall": metrics_sum([r["overall"] for r in per_resume]),
            "modules": {m: metrics_sum([r["modules"][m] for r in per_resume]) for m in MODULES},
            "macro_f1": statistics.mean(r["f1"] for r in per_resume)}
    paired_ids = {r["resume_id"] for r in records["deepseek_saved"] if r["status"] == "success"}
    paired = {arm: {"count": len(paired_ids),
        "overall": metrics_sum([r["overall"] for r in data if r["resume_id"] in paired_ids]),
        "skills": metrics_sum([r["modules"]["专业技能"] for r in data if r["resume_id"] in paired_ids])}
        for arm, data in records.items()}
    payload = {"sample_seed": args.seed, "split": "dev", "scope": "100-sample development regression; after arm rules only; saved baseline includes optional layout model; no fresh API calls",
        "arms": summaries, "paired_success_only": paired, "per_resume": records,
        "source_sha256": hashlib.sha256((ROOT / "backend/app/services/talent_profile/profile_service.py").read_bytes()).hexdigest()}
    (out / "metrics.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf8")
    with (out / "remaining_errors.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["resume_id", "module", "record_id", "field", "expected", "actual", "result"])
        writer.writeheader()
        writer.writerows(errors)
    report = ["# 简历提取修复：100 份开发集回归", "", "固定随机种子 20261112，从开发集抽取相同 100 份。修复后仅运行规则，不调用 LLM；修复前与 DeepSeek 采用上一轮保存结果。不是独立盲测，不代表全量结果。", "",
        "| 指标 | 修复前 | 修复后（纯规则） | DeepSeek 历史结果 |", "|---|---:|---:|---:|"]
    for label, value in [("总体 Precision", lambda a:a["overall"]["precision"]), ("总体 Recall", lambda a:a["overall"]["recall"]), ("总体 micro-F1", lambda a:a["overall"]["f1"]), ("技能 micro-F1", lambda a:a["modules"]["专业技能"]["f1"]), ("逐简历 macro-F1", lambda a:a["macro_f1"]), ("解析成功率", lambda a:a["success"]/a["count"])]:
        report.append("| " + label + " | " + " | ".join(f"{value(a):.2%}" for a in summaries.values()) + " |")
    report += ["", "| 模块 F1 | 修复前 | 修复后 | DeepSeek 历史结果 |", "|---|---:|---:|---:|"]
    for module in MODULES:
        report.append("| " + module + " | " + " | ".join(f"{a['modules'][module]['f1']:.2%}" for a in summaries.values()) + " |")
    report += ["", f"DeepSeek 历史成功样本配对子集共 {len(paired_ids)} 份：", "",
        "| 配对指标 | 修复前 | 修复后 | DeepSeek |", "|---|---:|---:|---:|"]
    for field in ("overall", "skills"):
        report.append("| " + ("总体 F1" if field == "overall" else "技能 F1") + " | " + " | ".join(f"{a[field]['f1']:.2%}" for a in paired.values()) + " |")
    report += ["", "评分口径与上一轮一致：固定字段精确匹配、经历按顺序对齐、缺失字段猜测计 FP。技能使用冻结别名归一化。未评分证据关联 F1。输入哈希及三组原文哈希一致。样本清单、逐份预测与剩余错误 CSV 均保留。"]
    (out / "report.md").write_text("\n".join(report)+"\n", encoding="utf8")
    print(json.dumps({"arms": summaries, "paired": paired}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
