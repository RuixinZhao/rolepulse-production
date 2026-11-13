from __future__ import annotations

from dataclasses import dataclass
import re
import unicodedata
from typing import Any, Iterable


_SPACE = re.compile(r"\s+")
_KEY_PUNCTUATION = re.compile(r"[^0-9a-z\u4e00-\u9fff+#./_-]+", re.I)
_ASCII_OR_CJK = re.compile(r"[a-z0-9+#./_-]+|[\u4e00-\u9fff]+", re.I)


def normalize_text(value: object) -> str:
    text = unicodedata.normalize("NFKC", str(value or ""))
    return _SPACE.sub(" ", text).strip().casefold()


def normalize_key(value: object) -> str:
    return _KEY_PUNCTUATION.sub("", normalize_text(value))


def normalize_title(value: object) -> str:
    # Gold already contains normalized titles.  The evaluator may normalize
    # Unicode, case and whitespace, but must not erase seniority, direction or
    # bracketed qualifiers and thereby turn a wrong title into a correct one.
    return normalize_text(value)


LEVEL_TO_NUMBER = {
    "foundation": 1,
    "beginner": 1,
    "entry": 1,
    "了解": 1,
    "入门": 1,
    "初级": 1,
    "intermediate": 2,
    "mid": 2,
    "独立应用": 2,
    "中级": 2,
    "advanced": 3,
    "熟练": 3,
    "高级": 3,
    "expert": 4,
    "精通": 4,
    "专家": 4,
}
NUMBER_TO_LEVEL = {1: "foundation", 2: "intermediate", 3: "advanced", 4: "expert"}


def level_number(value: object) -> int | None:
    # bool is an int subclass in Python.  Treating True as level 1 silently
    # rewards malformed predictions, so reject it before numeric handling.
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value in NUMBER_TO_LEVEL else None
    if isinstance(value, float):
        if not value.is_integer():
            return None
        number = int(value)
        return number if number in NUMBER_TO_LEVEL else None
    normalized = normalize_text(value)
    if normalized.isdigit() and int(normalized) in NUMBER_TO_LEVEL:
        return int(normalized)
    return LEVEL_TO_NUMBER.get(normalized)


def level_name(value: object) -> str | None:
    number = level_number(value)
    return NUMBER_TO_LEVEL.get(number) if number else None


@dataclass(frozen=True)
class ResolvedSkill:
    key: str
    skill_id: str | None
    canonical_name: str
    known: bool


class SkillResolver:
    def __init__(self, catalog: Iterable[dict[str, Any]]) -> None:
        self._by_id: dict[str, ResolvedSkill] = {}
        self._by_term: dict[str, ResolvedSkill] = {}
        for item in catalog:
            skill_id = str(item.get("skill_id") or item.get("id") or "").strip()
            name = str(item.get("canonical_name") or item.get("name") or "").strip()
            if not skill_id or not name:
                continue
            resolved = ResolvedSkill(
                key=skill_id,
                skill_id=skill_id,
                canonical_name=name,
                known=True,
            )
            self._by_id[skill_id] = resolved
            for term in [name, *(item.get("aliases") or [])]:
                key = normalize_key(term)
                if key:
                    self._by_term.setdefault(key, resolved)

    def resolve(self, value: object, *, fallback_name: object = None) -> ResolvedSkill:
        if isinstance(value, dict):
            identifier = value.get("skill_id") or value.get("id")
            name = (
                value.get("skill_name")
                or value.get("name")
                or value.get("surface_name")
                or fallback_name
            )
            if identifier and str(identifier) in self._by_id:
                return self._by_id[str(identifier)]
            return self.resolve(name or identifier)
        identifier = str(value or "").strip()
        if identifier in self._by_id:
            return self._by_id[identifier]
        key = normalize_key(fallback_name or identifier)
        if key in self._by_term:
            return self._by_term[key]
        return ResolvedSkill(
            key=f"unknown:{key or '<empty>'}",
            skill_id=None,
            canonical_name=str(fallback_name or identifier),
            known=False,
        )


def responsibility_tokens(value: object) -> list[str]:
    normalized = normalize_text(value)
    tokens: list[str] = []
    for match in _ASCII_OR_CJK.finditer(normalized):
        term = match.group(0)
        if re.fullmatch(r"[\u4e00-\u9fff]+", term):
            if len(term) == 1:
                tokens.append(term)
            else:
                tokens.extend(term[index : index + 2] for index in range(len(term) - 1))
        else:
            tokens.append(term)
    return tokens


def token_overlap(gold: object, prediction: object) -> tuple[float, float]:
    gold_tokens = responsibility_tokens(gold)
    prediction_tokens = responsibility_tokens(prediction)
    if not gold_tokens and not prediction_tokens:
        return 1.0, 1.0
    if not gold_tokens or not prediction_tokens:
        return 0.0, 0.0
    gold_counts: dict[str, int] = {}
    prediction_counts: dict[str, int] = {}
    for token in gold_tokens:
        gold_counts[token] = gold_counts.get(token, 0) + 1
    for token in prediction_tokens:
        prediction_counts[token] = prediction_counts.get(token, 0) + 1
    overlap = sum(
        min(count, prediction_counts.get(token, 0))
        for token, count in gold_counts.items()
    )
    precision = overlap / len(prediction_tokens)
    recall = overlap / len(gold_tokens)
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    keyword_coverage = len(set(gold_tokens) & set(prediction_tokens)) / len(set(gold_tokens))
    return f1, keyword_coverage
