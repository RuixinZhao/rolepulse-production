import re
from typing import Any

from app.services.data_governance.duplicate_detection.config import (
    DEFAULT_DUPLICATE_CONFIG,
    DuplicateDetectionConfig,
)


class SentenceReuseAnalyzer:
    def __init__(self, config: DuplicateDetectionConfig | None = None) -> None:
        self.config = config or DEFAULT_DUPLICATE_CONFIG

    def reuse_evidence(
        self,
        left: dict[str, Any],
        right: dict[str, Any],
    ) -> dict[str, float]:
        responsibility = self._section_ratio(
            left.get("responsibilities") or [],
            right.get("responsibilities") or [],
        )
        requirement = self._section_ratio(
            left.get("requirements") or [],
            right.get("requirements") or [],
        )
        full_text = self._section_ratio(
            [left.get("normalized_text") or left.get("raw_text") or ""],
            [right.get("normalized_text") or right.get("raw_text") or ""],
        )
        rare_overlap = max(responsibility, requirement, full_text)
        values = {
            "responsibility_copy_ratio": responsibility,
            "requirement_copy_ratio": requirement,
            "rare_sentence_overlap": rare_overlap,
        }
        weighted = self._weighted_average(
            [
                (responsibility, 0.55 if responsibility > 0 else 0),
                (requirement, 0.30 if requirement > 0 else 0),
                (rare_overlap, 0.15 if rare_overlap > 0 else 0),
            ]
        )
        if weighted == 0:
            weighted = full_text
        values["weighted_copy_ratio"] = weighted
        return values

    def _section_ratio(self, left_parts: list[Any], right_parts: list[Any]) -> float:
        left_sentences = self._part_sentences(left_parts)
        right_sentences = self._part_sentences(right_parts)
        if not left_sentences or not right_sentences:
            return 0
        matched_weight = 0.0
        total_weight = 0.0
        for sentence in left_sentences:
            weight = self._rare_weight(sentence) * len(sentence)
            total_weight += weight
            if any(self._sentence_match(sentence, candidate) for candidate in right_sentences):
                matched_weight += weight
        return matched_weight / total_weight if total_weight else 0

    def _part_sentences(self, parts: list[Any]) -> list[str]:
        sentences: list[str] = []
        for part in parts:
            extracted = self._sentences(str(part))
            if extracted:
                sentences.extend(extracted)
                continue
            compact = re.sub(r"\s+", "", str(part or ""))
            if len(compact) >= self.config.min_sentence_length:
                sentences.append(compact)
        return sentences

    def _sentence_match(self, left: str, right: str) -> bool:
        if min(len(left), len(right)) < self.config.min_sentence_length:
            return False
        length_ratio = min(len(left), len(right)) / max(len(left), len(right))
        if length_ratio < 0.55:
            return False
        return self._jaccard(self._tokens(left), self._tokens(right)) >= self.config.sentence_jaccard_threshold

    def _sentences(self, text: str) -> list[str]:
        values = []
        for item in re.split(r"[。！？!?；;\n]+", str(text or "")):
            compact = re.sub(r"\s+", "", item)
            if len(compact) >= self.config.min_sentence_length:
                values.append(compact)
        return values

    def _tokens(self, text: str) -> set[str]:
        tokens: set[str] = set()
        for part in re.findall(r"[a-z0-9+#.]+|[\u4e00-\u9fa5]+", str(text or "").lower()):
            if re.fullmatch(r"[\u4e00-\u9fa5]+", part) and len(part) > 2:
                tokens.update(part[index : index + 2] for index in range(len(part) - 1))
            else:
                tokens.add(part)
        return tokens

    def _jaccard(self, left: set[str], right: set[str]) -> float:
        if not left or not right:
            return 0
        return len(left & right) / len(left | right)

    def _rare_weight(self, sentence: str) -> float:
        generic_terms = ("沟通", "团队", "本科", "责任心", "良好", "优先")
        penalty = sum(1 for term in generic_terms if term in sentence)
        return max(0.5, 1.0 - 0.12 * penalty)

    def _weighted_average(self, values: list[tuple[float, float]]) -> float:
        total = sum(weight for _, weight in values)
        if total <= 0:
            return 0
        return sum(value * weight for value, weight in values) / total
