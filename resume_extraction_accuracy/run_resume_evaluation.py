"""Batch-run authenticated resume parsing and calculate the acceptance accuracy."""

from __future__ import annotations

import argparse
import csv
import json
from datetime import datetime
from pathlib import Path
import time
from typing import Any

import httpx
from openpyxl import load_workbook

from app.services.evaluation_ops.resume_extraction_evaluator import Fact, profile_to_facts, score_by_module, score_facts


def unwrap(response: httpx.Response) -> dict[str, Any]:
    response.raise_for_status()
    body = response.json()
    if body.get("code") != 0:
        raise RuntimeError(body.get("message", "API request failed"))
    return body["data"]


def read_gold(path: Path) -> list[Fact]:
    workbook = load_workbook(path, read_only=True, data_only=True)
    if "标准答案" not in workbook.sheetnames:
        raise ValueError("标注文件必须包含“标准答案”工作表")
    sheet = workbook["标准答案"]
    headers = [str(cell.value or "").strip() for cell in next(sheet.iter_rows(min_row=1, max_row=1))]
    required = ["简历编号", "模块", "记录编号", "字段", "人工标准答案"]
    if any(column not in headers for column in required):
        raise ValueError(f"标准答案缺少列：{', '.join(required)}")
    positions = {header: index for index, header in enumerate(headers)}
    facts: list[Fact] = []
    for row in sheet.iter_rows(min_row=2, values_only=True):
        resume_id = str(row[positions["简历编号"]] or "").strip()
        module = str(row[positions["模块"]] or "").strip()
        record_id = str(row[positions["记录编号"]] or "").strip()
        field = str(row[positions["字段"]] or "").strip()
        value = str(row[positions["人工标准答案"]] or "").strip()
        if resume_id and module and record_id and field and value:
            facts.append(Fact(resume_id, module, record_id, field, value))
    if not facts:
        raise ValueError("标准答案中没有可评分的测试项")
    return facts


def login(client: httpx.Client, base_url: str, account: str, password: str) -> None:
    payload = {"account": account, "password": password, "login_type": "personal", "remember_me": False}
    unwrap(client.post(f"{base_url}/auth/login", json=payload))


def parse_one(
    client: httpx.Client,
    base_url: str,
    resume_path: Path,
    timeout_seconds: int,
    keep_resume: bool,
) -> dict[str, Any]:
    with resume_path.open("rb") as handle:
        uploaded = unwrap(client.post(f"{base_url}/resumes", files={"file": (resume_path.name, handle, "application/octet-stream")}, data={"storage_policy": "private"}))
    resume_id = uploaded["resume_id"]
    try:
        unwrap(client.post(f"{base_url}/resumes/{resume_id}/parse"))
        deadline = time.monotonic() + timeout_seconds
        while time.monotonic() < deadline:
            status = unwrap(client.get(f"{base_url}/resumes/{resume_id}/parse-status"))
            if status["status"] == "success":
                return unwrap(client.get(f"{base_url}/resumes/{resume_id}/profile"))
            if status["status"] in {"failed", "cancelled"}:
                raise RuntimeError(status.get("error") or status.get("message") or "解析失败")
            time.sleep(0.5)
        raise TimeoutError(f"{resume_path.name} 解析超过 {timeout_seconds} 秒")
    finally:
        if not keep_resume:
            response = client.delete(f"{base_url}/resumes/{resume_id}")
            if response.status_code not in {200, 404}:
                response.raise_for_status()


def write_run(output_dir: Path, repeat_index: int, profiles: dict[str, dict[str, Any]], gold: list[Fact]) -> dict[str, Any]:
    run_dir = output_dir / f"run_{repeat_index:02d}"
    raw_dir = run_dir / "raw_profiles"
    raw_dir.mkdir(parents=True, exist_ok=True)
    actual: list[Fact] = []
    for resume_id, profile in profiles.items():
        (raw_dir / f"{resume_id}.json").write_text(json.dumps(profile, ensure_ascii=False, indent=2), encoding="utf-8")
        actual.extend(profile_to_facts(resume_id, profile))
    metrics, details = score_facts(gold, actual)
    by_module = score_by_module(gold, actual)
    with (run_dir / "准确率明细.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["resume_id", "module", "record_id", "field", "expected", "actual", "result"])
        writer.writeheader()
        writer.writerows(details)
    summary = {"run": repeat_index, "overall": metrics.as_dict(), "modules": {module: value.as_dict() for module, value in by_module.items()}}
    (run_dir / "汇总结果.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="重复执行简历提取准确率测试")
    parser.add_argument("--resume-dir", type=Path, required=True)
    parser.add_argument("--gold", type=Path, required=True)
    parser.add_argument("--base-url", default="http://localhost:5172/api/v1")
    parser.add_argument("--account", required=True, help="已有测试账号，不会写入报告")
    parser.add_argument("--password", required=True, help="已有测试账号密码，不会写入报告")
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--timeout-seconds", type=int, default=120)
    parser.add_argument("--output-dir", type=Path, default=Path("evaluation/resume_extraction/results"))
    parser.add_argument("--keep-resumes", action="store_true", help="保留本次创建的测试简历和画像；默认测试后删除")
    args = parser.parse_args()
    if args.repeat < 1:
        raise ValueError("--repeat 必须大于等于1")
    gold = read_gold(args.gold)
    documents = {path.stem: path for path in sorted(args.resume_dir.iterdir()) if path.suffix.lower() in {".pdf", ".doc", ".docx"}}
    expected_ids = {fact.resume_id for fact in gold}
    missing_documents = sorted(expected_ids - documents.keys())
    if missing_documents:
        raise ValueError(f"测试简历目录缺少文件：{', '.join(missing_documents)}")
    batch_dir = args.output_dir / datetime.now().strftime("%Y%m%d_%H%M%S")
    batch_dir.mkdir(parents=True, exist_ok=False)
    summaries = []
    with httpx.Client(timeout=30.0, follow_redirects=True) as client:
        login(client, args.base_url.rstrip("/"), args.account, args.password)
        for repeat_index in range(1, args.repeat + 1):
            profiles = {
                resume_id: parse_one(
                    client,
                    args.base_url.rstrip("/"),
                    documents[resume_id],
                    args.timeout_seconds,
                    args.keep_resumes,
                )
                for resume_id in sorted(expected_ids)
            }
            summaries.append(write_run(batch_dir, repeat_index, profiles, gold))
    accuracies = [summary["overall"]["accuracy"] for summary in summaries]
    report = ["# 简历提取准确率测试报告", "", f"- 测试简历：{len(expected_ids)} 份", f"- 重复次数：{args.repeat}", f"- 人工标注项：{len(gold)}", "", "| 批次 | 准确率 | Precision | Recall | F1 |", "|---|---:|---:|---:|---:|"]
    for summary in summaries:
        overall = summary["overall"]
        report.append(f"| {summary['run']} | {overall['accuracy']:.2%} | {overall['precision']:.2%} | {overall['recall']:.2%} | {overall['f1']:.2%} |")
    report.extend(["", f"平均准确率：{sum(accuracies) / len(accuracies):.2%}", "", "准确率公式：正确提取项数 ÷（人工标注总项数＋系统多提错误项数）。"])
    (batch_dir / "测试报告.md").write_text("\n".join(report), encoding="utf-8")
    print(f"测试完成：{batch_dir}")


if __name__ == "__main__":
    main()
