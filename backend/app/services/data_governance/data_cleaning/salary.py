import re
from dataclasses import dataclass


@dataclass(frozen=True)
class SalaryNormalization:
    salary_min: int | None
    salary_max: int | None
    period: str
    is_negotiable: bool
    label: str
    confidence: float


class SalaryNormalizer:
    """薪资区间标准化，金额统一为人民币元。"""

    def normalize(self, salary: str) -> SalaryNormalization:
        value = str(salary or "").strip()
        lowered = value.lower()
        if not value:
            return SalaryNormalization(None, None, "", False, "", 0)
        if any(keyword in value for keyword in ("面议", "薪资面谈")):
            return SalaryNormalization(None, None, "unknown", True, "面议", 0.85)

        period = self._period(lowered)
        normalized = self._normalize_number_text(value)

        range_match = re.search(
            r"(\d+(?:\.\d+)?)\s*([kK千万wW]?)\s*[-~至到]\s*(\d+(?:\.\d+)?)\s*([kK千万wW]?)",
            normalized,
        )
        if range_match:
            unit = range_match.group(4) or range_match.group(2) or self._infer_unit(normalized)
            low = self._to_yuan(float(range_match.group(1)), unit)
            high = self._to_yuan(float(range_match.group(3)), unit)
            return SalaryNormalization(low, high, period, False, f"{low}-{high}/{period}", 0.8)

        min_match = re.search(r"(\d+(?:\.\d+)?)\s*([kK千万wW]?)\s*(?:以上|\+)", normalized)
        if min_match:
            unit = min_match.group(2) or self._infer_unit(normalized)
            low = self._to_yuan(float(min_match.group(1)), unit)
            return SalaryNormalization(low, None, period, False, f"{low}+/{period}", 0.7)

        single_match = re.search(r"(\d+(?:\.\d+)?)\s*([kK千万wW])", normalized)
        if single_match:
            unit = single_match.group(2)
            amount = self._to_yuan(float(single_match.group(1)), unit)
            return SalaryNormalization(amount, amount, period, False, f"{amount}/{period}", 0.55)

        return SalaryNormalization(None, None, period, False, value, 0.25)

    def _normalize_number_text(self, value: str) -> str:
        return value.replace("－", "-").replace("—", "-").replace("～", "-")

    def _period(self, value: str) -> str:
        if any(keyword in value for keyword in ("年薪", "/年", "每年", "万年")):
            return "year"
        if any(keyword in value for keyword in ("日薪", "/天", "每天")):
            return "day"
        return "month"

    def _infer_unit(self, value: str) -> str:
        if "万" in value or "w" in value.lower():
            return "万"
        if "k" in value.lower() or "千" in value:
            return "K"
        return ""

    def _to_yuan(self, amount: float, unit: str) -> int:
        if unit in {"万", "w", "W"}:
            return int(amount * 10000)
        if unit in {"K", "k", "千"}:
            return int(amount * 1000)
        return int(amount)
