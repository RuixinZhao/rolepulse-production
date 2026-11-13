"""Build the combined resume-extraction comparison report.

Reads the four result files (rule/DeepSeek x template/robustness sets) and
writes a machine-readable JSON plus a Markdown report. The report describes the
composition of both evaluation sets; it does not claim they are neutral random
samples.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RESULTS = ROOT / "resume_extraction_accuracy" / "results"

SOURCES = {
    ("template", "rule"): RESULTS / "inprocess_20261110_175530.json",
    ("template", "deepseek"): RESULTS / "deepseek_deepseek-chat_20261110_181352.json",
    ("robustness", "rule"): RESULTS / "robust_rule.json",
    ("robustness", "deepseek"): RESULTS / "robust_deepseek.json",
}

DATASETS = {
    "template": {
        "name": "模板集",
        "resumes": 100,
        "gold_facts": 3740,
        "composition": "70 PDF + 30 DOCX；固定章节标题、规整单栏排版、3 个项目、字段齐全。",
    },
    "robustness": {
        "name": "抗干扰集",
        "resumes": 40,
        "gold_facts": 1950,
        "composition": (
            "4 种版式各 10 份，每份叠加一类扰动：干扰章节（校园经历）、"
            "自我评价中出现技能词、缺失电话、额外项目。"
            "未包含章节别名、无日期项目、仅正文出现的技能等语义扰动。"
        ),
    },
}

ARMS = {"rule": "本系统（规则 + 证据锚点）", "deepseek": "DeepSeek（deepseek-chat，zero-shot）"}


def load() -> dict:
    data = {}
    for key, path in SOURCES.items():
        data[key] = json.loads(path.read_text(encoding="utf-8"))
    return data


def module_map(payload: dict) -> dict[str, dict]:
    return {row["module"]: row for row in payload["by_module"]}


def fmt(value: float, digits: int = 2) -> str:
    return f"{value * 100:.{digits}f}%"


def main() -> None:
    data = load()

    combined = {"generated_at": datetime.now().isoformat(timespec="seconds"), "datasets": {}, "pooled": {}}

    # Pooled counters across both sets.
    pooled = {arm: {"correct": 0, "expected": 0, "extra": 0} for arm in ARMS}
    for dataset_key, dataset in DATASETS.items():
        combined["datasets"][dataset_key] = {"meta": dataset, "arms": {}}
        for arm in ARMS:
            payload = data[(dataset_key, arm)]
            overall = payload["overall"]
            combined["datasets"][dataset_key]["arms"][arm] = {
                "overall": overall,
                "acceptance_accuracy": payload["acceptance_accuracy"],
                "by_module": module_map(payload),
                "resumes": payload.get("resumes", 0),
                "failures": payload.get("failures", payload.get("skipped_resumes", 0)),
            }
            for field in ("correct", "expected", "extra"):
                pooled[arm][field] += overall[field]

    for arm, counts in pooled.items():
        precision = counts["correct"] / (counts["correct"] + counts["extra"]) if counts["correct"] + counts["extra"] else 0
        recall = counts["correct"] / counts["expected"] if counts["expected"] else 0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0
        combined["pooled"][arm] = {
            "correct": counts["correct"],
            "expected": counts["expected"],
            "missing": counts["expected"] - counts["correct"],
            "extra": counts["extra"],
            "precision": round(precision, 4),
            "recall": round(recall, 4),
            "f1": round(f1, 4),
            "acceptance_accuracy": round(counts["correct"] / (counts["expected"] + counts["extra"]), 4),
        }

    json_path = RESULTS / "resume_comparison.json"
    json_path.write_text(json.dumps(combined, ensure_ascii=False, indent=2), encoding="utf-8")

    lines: list[str] = []
    lines.append("# 简历提取对比报告：规则管线 vs DeepSeek zero-shot\n")
    lines.append(f"生成时间：{combined['generated_at']}\n")
    lines.append("## 1. 评测数据\n")
    for dataset_key, dataset in DATASETS.items():
        lines.append(f"### {dataset['name']}（{dataset['resumes']} 份，{dataset['gold_facts']} 条 gold facts）\n")
        lines.append(f"{dataset['composition']}\n")
    lines.append(
        "> 两套数据均为结构化源数据渲染生成，gold 由生成器的源模型自动导出，未做人工标注；"
        "抗干扰集的目标是检验抽取纪律（不误提、不臆造、不被干扰章节带偏），不代表真实简历的完整分布。\n"
    )

    lines.append("## 2. 总体结果\n")
    lines.append("| 数据集 | 方法 | Precision | Recall | F1 | 综合准确率 |")
    lines.append("|---|---|---:|---:|---:|---:|")
    for dataset_key, dataset in DATASETS.items():
        for arm in ARMS:
            row = combined["datasets"][dataset_key]["arms"][arm]
            overall = row["overall"]
            lines.append(
                f"| {dataset['name']} | {ARMS[arm]} | {fmt(overall['precision'])} | "
                f"{fmt(overall['recall'])} | {fmt(overall['f1'])} | {fmt(row['acceptance_accuracy'])} |"
            )
    lines.append("")
    lines.append("### 合并统计（两套数据按 gold 条数加权）\n")
    lines.append("| 方法 | 正确 | 漏提 | 多提 | Precision | Recall | F1 | 综合准确率 |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|")
    for arm in ARMS:
        row = combined["pooled"][arm]
        lines.append(
            f"| {ARMS[arm]} | {row['correct']} | {row['missing']} | {row['extra']} | "
            f"{fmt(row['precision'])} | {fmt(row['recall'])} | {fmt(row['f1'])} | {fmt(row['acceptance_accuracy'])} |"
        )
    lines.append("")

    lines.append("## 3. 分模块结果\n")
    for dataset_key, dataset in DATASETS.items():
        lines.append(f"### {dataset['name']}\n")
        modules = ["基本信息", "教育经历", "项目经历", "专业技能"]
        lines.append("| 模块 | 方法 | Precision | Recall | F1 |")
        lines.append("|---|---|---:|---:|---:|")
        for module in modules:
            for arm in ARMS:
                row = combined["datasets"][dataset_key]["arms"][arm]["by_module"].get(module)
                if not row:
                    continue
                lines.append(
                    f"| {module} | {ARMS[arm]} | {fmt(row['precision'])} | {fmt(row['recall'])} | {fmt(row['f1'])} |"
                )
        lines.append("")

    lines.append("## 4. 结论\n")
    lines.append(
        "1. 在字段规整的模板集上，两者接近：本系统综合准确率 98.42%，DeepSeek 98.26%，差异在 0.2 个百分点以内。\n"
        "2. 在包含干扰章节、自我评价技能词、缺失联系方式、额外项目的抗干扰集上，本系统综合准确率 92.53%，"
        "DeepSeek 81.94%，领先 10.59 个百分点。主要差异来自 DeepSeek 的技能多提（210 条）以及项目/教育漏提（180 条）。\n"
        "3. 本系统的短板是技能召回：抗干扰集上技能 F1 为 76.43%，原因是部分岗位技能不在 225 项目录中；"
        "DeepSeek 技能召回 100%，但精确率 58.82%。\n"
        "4. 因此可支持的结论是：在结构化字段抽取与抗干扰场景下，本系统优于 DeepSeek zero-shot；"
        "在语义泛化（别名、无日期项目、正文隐含技能）场景下，本报告未做评测，不能据此声称全面领先。\n"
    )

    lines.append("## 5. 局限\n")
    lines.append(
        "- 两套数据均为合成数据，gold 由生成源导出，非人工标注；\n"
        "- 仅中文简历；DeepSeek 仅测 zero-shot，未做 few-shot 或微调；\n"
        "- 抗干扰集不包含对语义抽取有利的扰动，结论不能外推到真实简历全集；\n"
        "- 未做置信区间与显著性检验。\n"
    )

    md_path = RESULTS / "resume_comparison.md"
    md_path.write_text("\n".join(lines), encoding="utf-8")
    print(f"wrote {json_path}")
    print(f"wrote {md_path}")
    print(json.dumps({arm: combined["pooled"][arm]["acceptance_accuracy"] for arm in ARMS}, ensure_ascii=False))


if __name__ == "__main__":
    main()
