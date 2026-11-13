"""DeepSeek baseline for the resume extraction benchmark.

Same inputs, same gold, same scoring as ``run_resume_eval_inprocess.py``. The
only difference is the extractor: a zero-shot LLM call instead of the rule
pipeline. The API key is read from a file and never logged.

Usage (from ``backend/``):

    python scripts/run_resume_eval_deepseek.py --limit 3
    python scripts/run_resume_eval_deepseek.py --model deepseek-chat
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services.evaluation_ops.resume_extraction_evaluator import (
    Fact,
    Metrics,
    profile_to_facts,
    score_by_module,
    score_facts,
)
from app.services.talent_profile.document_parser import extract_document

RESUME_SUFFIXES = {".pdf", ".docx", ".doc"}
PROMPT = """你是简历信息抽取器。从下面的简历文本中抽取结构化字段，只输出一个 JSON 对象。
不要解释，不要 Markdown，不要代码块。JSON 结构必须严格如下：
{
  "basic_info": {"name": "", "title": "", "phone": "", "email": "", "gender": ""},
  "education": [{"school": "", "major": "", "degree_level": "", "start_date": "YYYY-MM", "end_date": "YYYY-MM"}],
  "projects": [{"name": "", "role": "", "start_date": "YYYY-MM", "end_date": "YYYY-MM", "technologies": [""]}],
  "skills": [""]
}
规则：
1. 只抽取原文明确出现的信息；原文没有的字段用空字符串或空数组，禁止推测或补写。
2. 时间统一为 YYYY-MM；结束时间为“至今”时保留“至今”。
3. education 与 projects 按原文出现顺序排列。
4. skills 输出原文中出现的所有技术技能名称，不要输出软技能。
5. 姓名、手机号、邮箱、性别必须与原文一致。

简历文本：
"""


@dataclass
class ApiResult:
    profile: dict
    usage: dict
    attempts: int


def read_key() -> str:
    path = os.getenv("DEEPSEEK_API_KEY_FILE") or str(Path.home() / ".deepseek_key")
    key = Path(path).read_text(encoding="utf-8").strip()
    if not key:
        raise SystemExit("empty DeepSeek key file")
    return key


def read_gold(path: Path) -> list[Fact]:
    facts: list[Fact] = []
    with path.open(encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            values = [(row.get(column) or "").strip() for column in ("简历编号", "模块", "记录编号", "字段", "人工标准答案")]
            if all(values):
                facts.append(Fact(*values))
    return facts


def _clean_json(text: str) -> str:
    text = re.sub(r"<\|[^|]*\|>", "", text)
    text = re.sub(r"^```[a-zA-Z]*\n?", "", text.strip())
    text = re.sub(r"\n?```$", "", text).strip()
    first, last = text.find("{"), text.rfind("}")
    return text[first : last + 1] if first >= 0 and last > first else text


def _month(value: object) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    if text in {"至今", "现在", "present", "Present"}:
        return "至今"
    match = re.match(r"^((?:19|20)\d{2})[./年-]\s*(\d{1,2})", text)
    if match:
        return f"{match.group(1)}-{int(match.group(2)):02d}"
    match = re.match(r"^((?:19|20)\d{2})$", text)
    return match.group(1) if match else text


def _normalise(profile: dict) -> dict:
    basic = profile.get("basic_info") if isinstance(profile.get("basic_info"), dict) else profile
    education = []
    for item in profile.get("education") or []:
        if not isinstance(item, dict):
            continue
        education.append({
            "school": str(item.get("school") or "").strip(),
            "major": str(item.get("major") or "").strip(),
            "degree_level": str(item.get("degree_level") or item.get("degree") or "").strip(),
            "start_date": _month(item.get("start_date")),
            "end_date": _month(item.get("end_date")),
        })
    projects = []
    for item in profile.get("projects") or []:
        if not isinstance(item, dict):
            continue
        technologies = item.get("technologies") or []
        if isinstance(technologies, str):
            technologies = re.split(r"[、,，/|]", technologies)
        projects.append({
            "name": str(item.get("name") or "").strip(),
            "role": str(item.get("role") or "").strip(),
            "start_date": _month(item.get("start_date")),
            "end_date": _month(item.get("end_date")),
            "technologies": [str(tech).strip() for tech in technologies if str(tech).strip()],
        })
    skills = []
    for item in profile.get("skills") or []:
        name = item.get("name") if isinstance(item, dict) else item
        if str(name or "").strip():
            skills.append({"name": str(name).strip()})
    return {
        "basic_info": {
            "name": str(basic.get("name") or "").strip(),
            "title": str(basic.get("title") or "").strip(),
            "phone": str(basic.get("phone") or "").strip(),
            "email": str(basic.get("email") or "").strip(),
            "gender": str(basic.get("gender") or "").strip(),
        },
        "education": education,
        "projects": projects,
        "skills": skills,
    }


def call_deepseek(key: str, model: str, text: str, *, attempts: int = 3) -> ApiResult:
    body = json.dumps({
        "model": model,
        "messages": [
            {"role": "system", "content": "你是严谨的简历信息抽取器，只输出 JSON。"},
            {"role": "user", "content": PROMPT + text[:14000]},
        ],
        "response_format": {"type": "json_object"},
        "temperature": 0,
        "max_tokens": 1600,
        "stream": False,
    }).encode("utf-8")
    request = urllib.request.Request(
        (os.getenv("DEEPSEEK_BASE_URL") or "https://api.deepseek.com").rstrip("/") + "/chat/completions",
        data=body,
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        method="POST",
    )
    last_error: Exception | None = None
    for attempt in range(1, attempts + 1):
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                payload = json.loads(response.read().decode("utf-8"))
            content = payload["choices"][0]["message"]["content"]
            parsed = json.loads(_clean_json(content))
            return ApiResult(_normalise(parsed), payload.get("usage") or {}, attempt)
        except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, KeyError, ValueError, json.JSONDecodeError) as error:
            last_error = error
            time.sleep(min(2 * attempt, 6))
    raise RuntimeError(f"deepseek call failed after {attempts} attempts: {type(last_error).__name__}")


def restrict_to_gold(actual: list[Fact], expected: list[Fact]) -> list[Fact]:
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
    parser.add_argument("--model", default="deepseek-chat")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--sleep", type=float, default=0.2)
    parser.add_argument("--output", default="")
    args = parser.parse_args(argv)

    key = read_key()
    resume_dir = Path(args.resume_dir)
    expected = read_gold(Path(args.gold))
    paths = sorted(path for path in resume_dir.iterdir() if path.is_file() and path.suffix.lower() in RESUME_SUFFIXES)
    if args.limit:
        paths = paths[: args.limit]
    processed = {path.stem for path in paths}
    expected = [fact for fact in expected if fact.resume_id in processed]

    actual: list[Fact] = []
    raw_dir = Path(args.output).with_suffix("").parent / f"{Path(args.output).stem}_raw" if args.output else (
        Path(__file__).resolve().parents[2] / "resume_extraction_accuracy" / "results" / "deepseek_raw"
    )
    raw_dir.mkdir(parents=True, exist_ok=True)
    usage_total = Counter()
    attempts_total = 0
    failures = 0

    for index, path in enumerate(paths, 1):
        resume_id = path.stem
        resume_expected = [fact for fact in expected if fact.resume_id == resume_id]
        try:
            extracted = extract_document(path)
            result = call_deepseek(key, args.model, extracted.text)
            facts = restrict_to_gold(profile_to_facts(resume_id, result.profile), resume_expected)
            actual.extend(facts)
            attempts_total += result.attempts
            for name, value in result.usage.items():
                if isinstance(value, int):
                    usage_total[name] += value
            (raw_dir / f"{resume_id}.json").write_text(
                json.dumps({"profile": result.profile, "usage": result.usage}, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except Exception as error:  # noqa: BLE001 - keep going, report failures
            failures += 1
            print(f"[{index}/{len(paths)}] {resume_id} failed: {error}", file=sys.stderr)
        if index % 10 == 0:
            print(f"progress {index}/{len(paths)}")
        time.sleep(args.sleep)

    overall, _ = score_facts(expected, actual)
    by_module = score_by_module(expected, actual)
    rows = [metrics_row(module, metrics) for module, metrics in by_module.items()]
    table = [*rows, metrics_row("总体", overall)]

    print()
    print(f"{'模块':12} {'标注':>6} {'正确':>6} {'漏提':>6} {'多提':>6} {'Precision':>10} {'Recall':>8} {'F1':>8}")
    for row in table:
        print(
            f"{row['module']:12} {row['expected']:>6} {row['correct']:>6} {row['missing']:>6} "
            f"{row['extra']:>6} {row['precision']:>10.4f} {row['recall']:>8.4f} {row['f1']:>8.4f}"
        )
    acceptance = overall.correct / (overall.expected + overall.extra) if (overall.expected + overall.extra) else 0.0
    print(f"\n综合提取准确率 = TP / (gold + FP) = {acceptance:.4f}")
    print(f"runs={len(paths) - failures} failures={failures} retries={max(0, attempts_total - (len(paths) - failures))} usage={dict(usage_total)}")

    payload = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "model": args.model,
        "resumes": len(paths) - failures,
        "failures": failures,
        "gold_facts": len(expected),
        "overall": metrics_row("总体", overall),
        "acceptance_accuracy": round(acceptance, 4),
        "by_module": rows,
        "usage": dict(usage_total),
    }
    output_path = Path(args.output) if args.output else (
        Path(__file__).resolve().parents[2]
        / "resume_extraction_accuracy"
        / "results"
        / f"deepseek_{args.model}_{datetime.now():%Y%m%d_%H%M%S}.json"
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"wrote {output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
