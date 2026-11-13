import re
from dataclasses import dataclass


EDUCATION_ALIASES: tuple[tuple[str, str], ...] = (
    ("博士", "博士"),
    ("研究生", "硕士"),
    ("硕士", "硕士"),
    ("本科", "本科"),
    ("学士", "本科"),
    ("大专", "大专"),
    ("专科", "大专"),
    ("高中", "高中"),
    ("中专", "中专"),
    ("不限", "不限"),
)


@dataclass(frozen=True)
class RequirementNormalization:
    education: str
    experience_min_years: int | None
    experience_max_years: int | None
    experience_label: str
    confidence: float


class RequirementNormalizer:
    """学历、经验和工作年限标准化。"""

    def normalize(self, education: str, experience: str, text: str) -> RequirementNormalization:
        source = " ".join(part for part in (education, experience, text) if part)
        normalized_education = self._education(source)
        min_years, max_years, label = self._experience(source)
        confidence = 0.4
        if normalized_education:
            confidence += 0.25
        if label:
            confidence += 0.25
        return RequirementNormalization(
            education=normalized_education,
            experience_min_years=min_years,
            experience_max_years=max_years,
            experience_label=label,
            confidence=round(min(confidence, 0.9), 2),
        )

    def _education(self, value: str) -> str:
        for keyword, normalized in EDUCATION_ALIASES:
            if keyword in value:
                return normalized
        return ""

    def _experience(self, value: str) -> tuple[int | None, int | None, str]:
        if re.search(r"应届|校招|校园招聘", value):
            return 0, 0, "应届"
        if re.search(r"经验不限|不限经验|工作经验不限", value):
            return None, None, "不限"

        range_match = re.search(r"(\d+)\s*[-~至到]\s*(\d+)\s*年", value)
        if range_match:
            min_years = int(range_match.group(1))
            max_years = int(range_match.group(2))
            return min_years, max_years, f"{min_years}-{max_years}年"

        min_match = re.search(r"(\d+)\s*年\s*(?:以上|及以上|\+)", value)
        if min_match:
            years = int(min_match.group(1))
            return years, None, f"{years}年以上"

        exact_match = re.search(r"(\d+)\s*年", value)
        if exact_match:
            years = int(exact_match.group(1))
            return years, years, f"{years}年"

        return None, None, ""
