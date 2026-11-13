from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence


SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}


def _write_text(path: Path, value: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp")
    temporary.write_text(value, encoding="utf-8")
    temporary.replace(path)


def _write_json(path: Path, value: Any) -> None:
    _write_text(
        path,
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
    )


def _write_jsonl(path: Path, records: Iterable[Mapping[str, Any]]) -> None:
    lines = [json.dumps(record, ensure_ascii=False, sort_keys=True) for record in records]
    _write_text(path, "\n".join(lines) + ("\n" if lines else ""))


def _csv_value(value: Any) -> str | int | float | bool | None:
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def _write_csv(
    path: Path,
    rows: Sequence[Mapping[str, Any]],
    *,
    fieldnames: Sequence[str] | None = None,
) -> None:
    if fieldnames is None:
        discovered: list[str] = []
        seen: set[str] = set()
        for row in rows:
            for key in row:
                if key not in seen:
                    seen.add(key)
                    discovered.append(str(key))
        fieldnames = discovered

    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp")
    with temporary.open("w", encoding="utf-8-sig", newline="") as stream:
        if fieldnames:
            writer = csv.DictWriter(stream, fieldnames=list(fieldnames), extrasaction="ignore")
            writer.writeheader()
            for row in rows:
                writer.writerow({key: _csv_value(row.get(key)) for key in fieldnames})
    temporary.replace(path)


def _top_errors(errors: Iterable[Mapping[str, Any]], limit: int = 20) -> list[dict[str, Any]]:
    indexed = list(enumerate(errors))
    indexed.sort(
        key=lambda item: (
            SEVERITY_ORDER.get(str(item[1].get("severity") or "low"), 3),
            str(item[1].get("task") or ""),
            str(item[1].get("sample_id") or ""),
            item[0],
        )
    )
    return [dict(item) for _, item in indexed[:limit]]


def _confusion_rows(result: Mapping[str, Any]) -> list[dict[str, Any]]:
    matching = (result.get("metrics") or {}).get("matching") or {}
    matrix = matching.get("confusion_matrix") or {}
    if not isinstance(matrix, dict):
        return []
    columns: list[str] = []
    for values in matrix.values():
        if not isinstance(values, dict):
            continue
        for column in values:
            if column not in columns:
                columns.append(str(column))
    return [
        {
            "gold_label": gold_label,
            **{
                f"predicted_{column}": int((values or {}).get(column, 0))
                for column in columns
            },
        }
        for gold_label, values in matrix.items()
        if isinstance(values, dict)
    ]


def _primary_metrics(result: Mapping[str, Any]) -> dict[str, Any]:
    metrics = result.get("metrics") or {}
    primary: dict[str, Any] = {}
    jd = metrics.get("jd") or {}
    resume = metrics.get("resume") or {}
    matching = metrics.get("matching") or {}
    if jd:
        primary["jd_core_micro_f1"] = (jd.get("jd_core_micro") or {}).get("f1")
        primary["jd_core_macro_f1"] = jd.get("jd_core_macro_f1")
        primary["jd_required_skill_recall"] = jd.get("required_skill_recall")
        primary["capability_graph_node_f1"] = (
            jd.get("capability_graph_node_micro") or {}
        ).get("f1")
        primary["capability_graph_relation_f1"] = (
            jd.get("capability_graph_relation_micro") or {}
        ).get("f1")
        primary["capability_graph_required_skill_recall"] = jd.get(
            "capability_graph_required_skill_recall"
        )
        primary["jd_prediction_coverage"] = jd.get("prediction_coverage")
    if resume:
        primary["resume_skill_micro_f1"] = (
            resume.get("skill_entity_micro") or {}
        ).get("f1")
        primary["resume_skill_macro_f1"] = resume.get("skill_entity_macro_f1")
        primary["resume_evidence_localization_accuracy"] = resume.get(
            "evidence_localization_accuracy"
        )
        primary["resume_prediction_coverage"] = resume.get("prediction_coverage")
    if matching:
        primary["matching_accuracy"] = matching.get("accuracy")
        primary["matching_macro_f1"] = matching.get("macro_f1")
        primary["matching_hard_gate_miss_rate"] = matching.get(
            "hard_gate_case_miss_rate"
        )
        primary["matching_prediction_coverage"] = matching.get("prediction_coverage")
    return primary


def _summary(result: Mapping[str, Any], metadata: Mapping[str, Any] | None) -> dict[str, Any]:
    errors = result.get("errors") or []
    severity_counts: dict[str, int] = {}
    for error in errors:
        if isinstance(error, dict):
            severity = str(error.get("severity") or "unknown")
            severity_counts[severity] = severity_counts.get(severity, 0) + 1
    return {
        "evaluation_id": result.get("evaluation_id"),
        "dataset_id": result.get("dataset_id"),
        "dataset_sha256": result.get("dataset_sha256"),
        "split": result.get("split"),
        "tracks": result.get("tracks") or [],
        "status": result.get("status"),
        "primary_metrics": _primary_metrics(result),
        "gates": result.get("gates") or {},
        "error_count": len(errors),
        "error_severity_counts": severity_counts,
        "scored_at": result.get("scored_at"),
        "run_metadata": dict(metadata or {}),
    }


def _percentage(value: Any) -> str:
    try:
        return f"{float(value) * 100:.2f}%"
    except (TypeError, ValueError):
        return "—"


def _markdown_report(
    result: Mapping[str, Any],
    summary: Mapping[str, Any],
    metadata: Mapping[str, Any] | None,
) -> str:
    primary = summary.get("primary_metrics") or {}
    gates = summary.get("gates") or {}
    lines = [
        "# RolePulse 人岗匹配自动化评测报告",
        "",
        f"- 评测 ID：`{summary.get('evaluation_id') or 'unknown'}`",
        f"- 数据集：`{summary.get('dataset_id') or 'unknown'}`",
        f"- 数据集哈希：`{summary.get('dataset_sha256') or 'unknown'}`",
        f"- 切分：`{summary.get('split') or 'unknown'}`",
        f"- 轨道：{', '.join(summary.get('tracks') or []) or '无'}",
        f"- 状态：**{summary.get('status') or 'unknown'}**",
        "",
        "## 核心结果",
        "",
        "| 指标 | 结果 |",
        "|---|---:|",
    ]
    for key, value in primary.items():
        lines.append(f"| `{key}` | {_percentage(value)} |")
    if not primary:
        lines.append("| 暂无可报告指标 | — |")

    lines.extend(["", "## 验收门禁", "", "| 门禁 | 实际值 | 目标 | 结果 |", "|---|---:|---:|---|"])
    for name, gate in gates.items():
        if not isinstance(gate, dict):
            continue
        lines.append(
            f"| `{name}` | {_percentage(gate.get('actual'))} | "
            f"{_percentage(gate.get('target'))} | "
            f"{'通过' if gate.get('passed') else '未通过'} |"
        )
    if not gates:
        lines.append("| 未配置门禁 | — | — | — |")

    metrics = result.get("metrics") or {}
    lines.extend(["", "## 覆盖范围与限制", ""])
    for track in result.get("tracks") or []:
        track_metrics = metrics.get(track) or {}
        supported = track_metrics.get("supported_gold_fields") or []
        unsupported = track_metrics.get("unsupported_gold_fields") or []
        coverage = track_metrics.get("prediction_coverage")
        lines.append(f"### {track}")
        lines.append("")
        lines.append(f"- 预测覆盖率：{_percentage(coverage)}")
        if supported:
            lines.append(f"- 已支持 Gold 字段：{', '.join(map(str, supported))}")
        if unsupported:
            lines.append(f"- 尚未支持 Gold 字段：{', '.join(map(str, unsupported))}")
        lines.append("")

    lines.extend(
        [
            "## 错误摘要",
            "",
            f"共记录 {summary.get('error_count', 0)} 个字段级或样本级错误；"
            "优先级最高的 20 条见 `errors_top20.jsonl`。",
            "",
            "## 审计说明",
            "",
            "- 匹配正式标签只读取 `matching_gold.gold.label`；`reference_rule` 不作为系统成绩。",
            "- 本报告针对合成基准集，不能直接外推为真实招聘录用效果。",
            "- 数据集中的草案 Gold 在正式答辩前仍需双人独立复核与分歧仲裁。",
            "- 只有冻结盲测真实运行达到门禁后，才能声明对应指标达到 90%。",
        ]
    )
    if metadata:
        lines.extend(["", "## 运行信息", "", "```json"])
        lines.append(json.dumps(metadata, ensure_ascii=False, indent=2, sort_keys=True))
        lines.append("```")
    return "\n".join(lines) + "\n"


def write_evaluation_outputs(
    result: Mapping[str, Any],
    output_directory: str | Path,
    *,
    metadata: Mapping[str, Any] | None = None,
) -> dict[str, str]:
    """Write a complete, auditable evaluation bundle and return its paths."""

    output_root = Path(output_directory).expanduser().resolve()
    output_root.mkdir(parents=True, exist_ok=True)
    summary = _summary(result, metadata)
    top_errors = _top_errors(result.get("errors") or [])
    confusion_rows = _confusion_rows(result)
    stratified_rows = [
        dict(item)
        for item in result.get("stratified_metrics") or []
        if isinstance(item, dict)
    ]

    paths = {
        "metrics": output_root / "metrics.json",
        "summary": output_root / "summary.json",
        "confusion_matrix": output_root / "confusion_matrix.csv",
        "stratified_metrics": output_root / "stratified_metrics.csv",
        "errors_all": output_root / "errors_all.jsonl",
        "errors_top20": output_root / "errors_top20.jsonl",
        "report": output_root / "report.md",
    }
    _write_json(paths["metrics"], result.get("metrics") or {})
    _write_json(paths["summary"], summary)
    _write_csv(paths["confusion_matrix"], confusion_rows)
    _write_csv(paths["stratified_metrics"], stratified_rows)
    _write_jsonl(
        paths["errors_all"],
        [dict(item) for item in result.get("errors") or [] if isinstance(item, dict)],
    )
    _write_jsonl(paths["errors_top20"], top_errors)
    _write_text(paths["report"], _markdown_report(result, summary, metadata))

    detail_rows = result.get("detail_rows") or {}
    if isinstance(detail_rows, dict):
        for track, rows in detail_rows.items():
            if not isinstance(rows, list):
                continue
            normalized_rows = [dict(row) for row in rows if isinstance(row, dict)]
            csv_path = output_root / f"{track}_details.csv"
            jsonl_path = output_root / f"{track}_details.jsonl"
            _write_csv(csv_path, normalized_rows)
            _write_jsonl(jsonl_path, normalized_rows)
            paths[f"{track}_details_csv"] = csv_path
            paths[f"{track}_details_jsonl"] = jsonl_path

    if metadata is not None:
        manifest_path = output_root / "run_manifest.json"
        _write_json(manifest_path, dict(metadata))
        paths["run_manifest"] = manifest_path

    return {key: str(path) for key, path in paths.items()}
