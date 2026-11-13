"""Score both frozen prediction arms, with failures retained in denominators."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import csv
import hashlib
import json
from pathlib import Path
import random
import statistics
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.services.evaluation_ops.resume_extraction_evaluator import Fact, Metrics, profile_to_facts, score_facts

MODULES = ("基本信息", "教育经历", "项目经历", "专业技能")
FIELDS = {("基本信息", f) for f in ("姓名", "应聘岗位", "手机号", "邮箱", "性别")}
FIELDS |= {("教育经历", f) for f in ("学校", "专业", "学历", "开始时间", "结束时间")}
FIELDS |= {("项目经历", f) for f in ("项目名称", "项目角色", "开始时间", "结束时间", "技术栈", "项目描述")}
FIELDS.add(("专业技能", "技能名称"))


def facts_for(annotation, profile):
    rid = annotation["resume_id"]
    canonical = {s["surface"]: s["canonical_name"] for s in annotation["skill_normalization"]}

    def canonicalize(fact):
        return Fact(rid, fact.module, fact.record_id, fact.field,
            canonical.get(fact.value, fact.value) if fact.module == "专业技能" else fact.value)

    expected = []
    seen = set()
    for item in annotation["facts"]:
        fact = canonicalize(Fact(rid, item["module"], item["record_id"], item["field"], item["value"]))
        if (fact.module, fact.field) in FIELDS and fact.key not in seen:
            seen.add(fact.key)
            expected.append(fact)
    actual = [canonicalize(f) for f in profile_to_facts(rid, profile) if (f.module, f.field) in FIELDS]
    return expected, actual


def metrics_sum(rows):
    return Metrics(sum(r[0] for r in rows), sum(r[1] for r in rows), sum(r[2] for r in rows)).as_dict()


def bootstrap(rows, seed=20261112):
    """Resample whole resumes, never individual facts. Fixed 1000 replicates."""
    rng = random.Random(seed)
    estimates = []
    for _ in range(1000):
        columns = tuple(zip(*rng.choices(rows, k=len(rows))))
        tp, expected, fp = map(sum, columns)
        estimates.append(float(2 * tp / (tp + expected + fp)) if tp + expected + fp else 0.0)
    low, high = percentile(estimates, .025), percentile(estimates, .975)
    return {"lower": float(low), "upper": float(high), "replicates": 1000, "unit": "resume"}, estimates


def percentile(values, p):
    ordered = sorted(values)
    position = (len(ordered) - 1) * p
    index = int(position)
    return ordered[index] + (ordered[min(index + 1, len(ordered) - 1)] - ordered[index]) * (position - index)


def main():
    ap = argparse.ArgumentParser(__doc__)
    ap.add_argument("--dataset", type=Path, default=ROOT / "output/resume_benchmark_5000_v1")
    ap.add_argument("--experiment", type=Path, required=True)
    args = ap.parse_args()
    out = args.experiment
    manifest = [json.loads(s) for s in (args.dataset / "manifests/resumes.jsonl").read_text(encoding="utf8").splitlines()]
    annotations = {a["resume_id"]: a for a in map(json.loads, (args.dataset / "gold/annotations.jsonl").read_text(encoding="utf8").splitlines())}
    config = json.loads((out / "config.json").read_text(encoding="utf8"))
    if config["count"] != len(manifest):
        raise ValueError("Only full experiments can produce this final report")
    summaries = {}
    samples = {}
    csv_fields = ["resume_id", "module", "record_id", "field", "expected", "actual", "result"]
    for arm in ("pipeline", "deepseek_direct"):
        per_resume = []
        field_counts = defaultdict(list)
        usage, events = Counter(), Counter()
        with (out / (arm + "_errors.csv")).open("w", encoding="utf-8-sig", newline="") as handle, \
             (out / (arm + "_predictions.jsonl")).open("w", encoding="utf8") as prediction_handle:
            writer = csv.DictWriter(handle, fieldnames=csv_fields)
            writer.writeheader()
            for row in manifest:
                rid = row["resume_id"]
                path = out / arm / (rid + ".json")
                if not path.exists():
                    raise ValueError("Prediction missing: " + arm + "/" + rid)
                prediction = json.loads(path.read_text(encoding="utf8"))
                prediction_handle.write(json.dumps({"resume_id": rid, "profile": prediction["profile"]}, ensure_ascii=False) + "\n")
                expected, actual = facts_for(annotations[rid], prediction["profile"])
                metrics, details = score_facts(expected, actual)
                writer.writerows(d for d in details if d["result"] != "正确")
                modules = {}
                for module in MODULES:
                    m = score_facts([f for f in expected if f.module == module], [f for f in actual if f.module == module])[0]
                    modules[module] = (m.correct, m.expected, m.extra)
                for module, field in FIELDS:
                    m = score_facts([f for f in expected if (f.module, f.field) == (module, field)],
                        [f for f in actual if (f.module, f.field) == (module, field)])[0]
                    field_counts[module + "/" + field].append((m.correct, m.expected, m.extra))
                per_resume.append({"resume_id": rid, "overall": (metrics.correct, metrics.expected, metrics.extra),
                    "modules": modules, "f1": metrics.f1, "status": prediction["status"],
                    "seconds": prediction.get("seconds", 0), "split": row["split"],
                    "format": row["format"], "layout": row["layout"], "perturbation": row["perturbation"],
                    "layout_requested": prediction.get("layout_requested", False),
                    "layout_applied": prediction.get("layout_applied", False),
                    "api_calls": prediction.get("api_calls", 0), "text_sha256": prediction.get("text_sha256")})
                usage.update(prediction.get("usage", {}))
                events.update(prediction.get("api_events", []))
        samples[arm] = per_resume
        summary = {"count": len(per_resume), "success": sum(r["status"] == "success" for r in per_resume),
            "overall": metrics_sum([r["overall"] for r in per_resume]),
            "modules": {m: metrics_sum([r["modules"][m] for r in per_resume]) for m in MODULES},
            "macro_f1": statistics.mean(r["f1"] for r in per_resume),
            "fields": {k: metrics_sum(v) for k, v in field_counts.items()},
            "usage": dict(usage), "api_events": dict(events),
            "api_calls": sum(r["api_calls"] for r in per_resume),
            "layout_requested": sum(r["layout_requested"] for r in per_resume),
            "layout_applied": sum(r["layout_applied"] for r in per_resume),
            "mean_seconds": statistics.mean(r["seconds"] for r in per_resume),
            "median_seconds": statistics.median(r["seconds"] for r in per_resume)}
        summary["parse_success_rate"] = summary["success"] / len(per_resume)
        summary["groups"] = {}
        for dimension in ("split", "format", "layout", "perturbation"):
            summary["groups"][dimension] = {}
            for value in sorted({r[dimension] for r in per_resume}):
                group = [r for r in per_resume if r[dimension] == value]
                summary["groups"][dimension][value] = {"count": len(group),
                    "overall": metrics_sum([r["overall"] for r in group]),
                    "skills": metrics_sum([r["modules"]["专业技能"] for r in group]),
                    "macro_f1": statistics.mean(r["f1"] for r in group)}
        summaries[arm] = summary
    assert all(a["text_sha256"] == b["text_sha256"] for a, b in zip(samples["pipeline"], samples["deepseek_direct"]))
    paired = {}
    for split in ("all", "blind_test"):
        if split != "all" and not any(r["split"] == split for r in samples["pipeline"]):
            continue
        paired[split] = {}
        for metric in ("overall", "skills"):
            estimates = {}
            for arm in summaries:
                subset = [r for r in samples[arm] if split == "all" or r["split"] == split]
                rows = [r["overall"] if metric == "overall" else r["modules"]["专业技能"] for r in subset]
                ci, estimates[arm] = bootstrap(rows)
                target = summaries[arm] if split == "all" else summaries[arm]["groups"]["split"][split]
                target[metric + "_f1_ci95"] = ci
            delta = [a - b for a, b in zip(estimates["pipeline"], estimates["deepseek_direct"])]
            paired[split][metric + "_f1_difference_ci95"] = [percentile(delta, p) for p in (.025, .975)]
    payload = {"configuration": config, "arms": summaries, "paired_bootstrap": paired,
        "gold_sha256": hashlib.sha256((args.dataset / "gold/annotations.jsonl").read_bytes()).hexdigest(),
        "scope": "Frozen v1 exact normalized field match; ordinal record alignment; work experience and evidence binding not scored"}
    (out / "metrics.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf8")
    (out / "per_resume_metrics.json").write_text(json.dumps(samples, ensure_ascii=False), encoding="utf8")
    total = len(manifest)
    report = [f"# {total} 份合成简历提取对照实验", "", f"两组均完整运行全部 {total} 份原始文件；失败样本保留，未提取字段计为 FN。", "",
        "| 指标（全量） | 当前方案 | DeepSeek 直接提取 |", "|---|---:|---:|"]
    p, d = summaries["pipeline"], summaries["deepseek_direct"]
    for label, get in (
        ("总体字段 Precision", lambda a: a["overall"]["precision"]),
        ("总体字段 Recall", lambda a: a["overall"]["recall"]),
        ("总体字段 micro-F1", lambda a: a["overall"]["f1"]),
        ("技能 micro-F1", lambda a: a["modules"]["专业技能"]["f1"]),
        ("逐简历 macro-F1", lambda a: a["macro_f1"]),
        ("解析成功率", lambda a: a["parse_success_rate"])):
        report.append(f"| {label} | {get(p):.2%} | {get(d):.2%} |")
    report += ["", "| 模块 F1 | 当前方案 | DeepSeek 直接提取 |", "|---|---:|---:|"]
    for module in MODULES:
        report.append(f"| {module} | {p['modules'][module]['f1']:.2%} | {d['modules'][module]['f1']:.2%} |")
    report += ["", "| 集合 | 样本数 | 当前方案 总体／技能 F1 | DeepSeek 总体／技能 F1 |", "|---|---:|---:|---:|"]
    for split in ("dev", "validation", "blind_test"):
        if split not in p["groups"]["split"]:
            continue
        a, b = p["groups"]["split"][split], d["groups"]["split"][split]
        report.append(f"| {split} | {a['count']} | {a['overall']['f1']:.2%} / {a['skills']['f1']:.2%} | {b['overall']['f1']:.2%} / {b['skills']['f1']:.2%} |")
    report += ["", "## 置信区间", "", "整份简历 bootstrap 1000 次；同一次重采样用于两组，固定随机种子。", ""]
    for arm, label in (("pipeline", "当前方案"), ("deepseek_direct", "DeepSeek 直接提取")):
        a = summaries[arm]
        for metric, title in (("overall", "总体"), ("skills", "技能")):
            ci = a[metric + "_f1_ci95"]
            report.append(f"- {label}{title} F1 的 95% CI：{ci['lower']:.2%}–{ci['upper']:.2%}。")
    report += ["", "## 运行与评分范围", "",
        f"- 模型：{config['model']}，temperature=0，直接提取每份最多 3 次尝试、每次 120 秒；版式整理沿用生产配置 {config['layout_timeout']} 秒，失败回退。",
        f"- 技能目录：运行前冻结的本地只读快照，{config['catalog_count']} 项；不是当前远程生产数据库目录。",
        f"- 当前方案：{p['success']}/{total} 成功；版式调用条件命中 {p['layout_requested']} 份，守卫通过 {p['layout_applied']} 份。",
        f"- 直接提取：{d['success']}/{total} 成功；请求次数 {d['api_calls']}。",
        f"- 单份平均处理耗时（含相同文本提取时间）：当前方案 {p['mean_seconds']:.3f} 秒，直接提取 {d['mean_seconds']:.3f} 秒；并发运行，不能当作串行总耗时。",
        f"- Token 使用：当前方案 {json.dumps(p['usage'], ensure_ascii=False)}；直接提取 {json.dumps(d['usage'], ensure_ascii=False)}。",
        "- 评分采用固定字段集合；不存在字段的猜测也计 FP。项目描述逐字匹配；技能按随测试集冻结的别名表归一化。",
        "- 经历记录沿用 v1 评分器的顺序对齐，顺序变化会受罚；未实现与排序无关的一对一记录对齐。",
        "- 证据关联 F1 未测：现有测试集未冻结可供两组公平评价的技能—经历—证据三元组金标准。不能用锚点覆盖率代替。",
        "- 不评分工作经历、学位细分、熟练度；解析成功表示返回结构化画像，不表示字段全部正确。",
        f"- 本批为合成测试集，实际包含集合：{'、'.join(sorted(p['groups']['split']))}；全量指本次输入清单，不能视为纯盲测成绩。模板共享、目录与素材同源会影响外推，不能声称是真实简历准确率。",
        "- 报告期间不依据金标准修改规则、目录或提示词；推理阶段仅读原始文件、输入清单及技能目录，不读答案。",
        "- 每份两组的原始文本 SHA-256 一致。输入文件 SHA-256 均核对清单。密钥不写入实验产物。", "",
        "详细结果见 metrics.json；逐份 TP/FP/FN 见 per_resume_metrics.json；错提与漏提见各组 *_errors.csv；原始预测位于两组子目录。"]
    (out / "report.md").write_text("\n".join(report) + "\n", encoding="utf8")
    print(json.dumps({arm: {"success": a["success"], "overall": a["overall"], "skills": a["modules"]["专业技能"]} for arm, a in summaries.items()}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
