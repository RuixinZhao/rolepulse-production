"""Deterministic scoring for the resume extraction acceptance test."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import re
from typing import Any, Iterable


SUPPORTED_MODULES = {"基本信息", "教育经历", "项目经历", "专业技能"}
FIELD_ALIASES = {
    "姓名": ("基本信息", "name"),
    "应聘岗位": ("基本信息", "title"),
    "手机号": ("基本信息", "phone"),
    "邮箱": ("基本信息", "email"),
    "性别": ("基本信息", "gender"),
    "学校": ("教育经历", "school"),
    "专业": ("教育经历", "major"),
    "学历": ("教育经历", "degree_level"),
    "学位": ("教育经历", "degree_label"),
    "开始时间": ("记录", "start_date"),
    "结束时间": ("记录", "end_date"),
    "项目名称": ("项目经历", "name"),
    "项目角色": ("项目经历", "role"),
    "项目描述": ("项目经历", "description"),
    "技术栈": ("项目经历", "technologies"),
    "技能名称": ("专业技能", "name"),
}


@dataclass(frozen=True)
class Fact:
    resume_id: str
    module: str
    record_id: str
    field: str
    value: str

    @property
    def key(self) -> tuple[str, str, str, str, str]:
        return (self.resume_id, self.module, self.record_id, self.field, normalize_value(self.value))


@dataclass(frozen=True)
class Metrics:
    correct: int
    expected: int
    extra: int

    @property
    def missing(self) -> int:
        return self.expected - self.correct

    @property
    def precision(self) -> float:
        total = self.correct + self.extra
        return self.correct / total if total else 0.0

    @property
    def recall(self) -> float:
        return self.correct / self.expected if self.expected else 0.0

    @property
    def f1(self) -> float:
        total = self.precision + self.recall
        return 2 * self.precision * self.recall / total if total else 0.0

    @property
    def acceptance_accuracy(self) -> float:
        """The simple project definition: correct / (expected + unsupported extras)."""
        denominator = self.expected + self.extra
        return self.correct / denominator if denominator else 0.0

    def as_dict(self) -> dict[str, Any]:
        return {
            "correct": self.correct,
            "expected": self.expected,
            "missing": self.missing,
            "extra": self.extra,
            "precision": round(self.precision, 6),
            "recall": round(self.recall, 6),
            "f1": round(self.f1, 6),
            "accuracy": round(self.acceptance_accuracy, 6),
        }


def normalize_value(value: object) -> str:
    """Apply only formatting normalisation; no fuzzy matching is used."""
    text = str(value or "").strip()
    if not text or text in {"无", "未提取", "None", "null", "待确认", "时间待确认"}:
        return ""
    text = text.replace("＋", "+").replace("－", "-").replace("／", "/")
    text = re.sub(r"\s+", "", text).lower()
    phone = re.sub(r"[^0-9]", "", text.removeprefix("+86"))
    if re.fullmatch(r"1[3-9]\d{9}", phone):
        return phone
    date = re.fullmatch(r"(19|20)(\d{2})[./年-]?(\d{1,2})(?:月)?", text)
    if date:
        return f"{date.group(1)}{date.group(2)}-{int(date.group(3)):02d}"
    named_date = re.fullmatch(r"([a-z]{3,9})[-/]((?:(?:19|20)\d{2}|\d{2}))", text)
    if named_date:
        month = {name: index for index, name in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1)}.get(named_date.group(1)[:3])
        if month:
            year = named_date.group(2)
            year = f"20{year}" if len(year) == 2 else year
            return f"{year}-{month:02d}"
    if text in {"present", "现在", "至今"}:
        return "至今"
    return text


def _append_fact(facts: list[Fact], resume_id: str, module: str, record_id: str, field: str, value: object) -> None:
    if normalize_value(value):
        facts.append(Fact(resume_id, module, record_id, field, str(value)))


def profile_to_facts(resume_id: str, profile: dict[str, Any]) -> list[Fact]:
    """Flatten only fields currently supported by the rule parser into test items."""
    facts: list[Fact] = []
    basic = profile.get("basic_info") or {}
    for label, key in (("姓名", "name"), ("应聘岗位", "title"), ("手机号", "phone"), ("邮箱", "email"), ("性别", "gender")):
        _append_fact(facts, resume_id, "基本信息", "基本信息", label, basic.get(key))

    for index, education in enumerate(profile.get("education") or [], start=1):
        for label, key in (("学校", "school"), ("专业", "major"), ("学历", "degree_level"), ("学位", "degree_label"), ("开始时间", "start_date"), ("结束时间", "end_date")):
            _append_fact(facts, resume_id, "教育经历", f"教育{index}", label, education.get(key))

    for index, project in enumerate(profile.get("projects") or [], start=1):
        record_id = f"项目{index}"
        for label, key in (("项目名称", "name"), ("项目角色", "role"), ("开始时间", "start_date"), ("结束时间", "end_date"), ("项目描述", "description")):
            _append_fact(facts, resume_id, "项目经历", record_id, label, project.get(key))
        for technology in project.get("technologies") or []:
            _append_fact(facts, resume_id, "项目经历", record_id, "技术栈", technology)

    for skill in profile.get("skills") or []:
        _append_fact(facts, resume_id, "专业技能", "技能", "技能名称", skill.get("name"))
    return facts


def score_facts(expected: Iterable[Fact], actual: Iterable[Fact]) -> tuple[Metrics, list[dict[str, str]]]:
    """Score exact normalised facts; a wrong value becomes one missing and one extra."""
    expected_list = list(expected)
    actual_list = list(actual)
    expected_counter = Counter(fact.key for fact in expected_list)
    actual_counter = Counter(fact.key for fact in actual_list)
    correct_counter = expected_counter & actual_counter
    correct = sum(correct_counter.values())
    extra_counter = actual_counter - expected_counter
    missing_counter = expected_counter - actual_counter

    details: list[dict[str, str]] = []
    for fact in expected_list:
        key = fact.key
        if correct_counter[key]:
            correct_counter[key] -= 1
            result = "正确"
        else:
            result = "漏提"
        details.append({"resume_id": fact.resume_id, "module": fact.module, "record_id": fact.record_id, "field": fact.field, "expected": fact.value, "actual": fact.value if result == "正确" else "", "result": result})
    for key, count in extra_counter.items():
        for _ in range(count):
            resume_id, module, record_id, field, normalized_value = key
            original = next((fact.value for fact in actual_list if fact.key == key), normalized_value)
            details.append({"resume_id": resume_id, "module": module, "record_id": record_id, "field": field, "expected": "", "actual": original, "result": "多提"})
    return Metrics(correct=correct, expected=len(expected_list), extra=sum(extra_counter.values())), details


def score_by_module(expected: Iterable[Fact], actual: Iterable[Fact]) -> dict[str, Metrics]:
    expected_list = list(expected)
    actual_list = list(actual)
    return {
        module: score_facts(
            (fact for fact in expected_list if fact.module == module),
            (fact for fact in actual_list if fact.module == module),
        )[0]
        for module in SUPPORTED_MODULES
        if any(fact.module == module for fact in expected_list)
    }
