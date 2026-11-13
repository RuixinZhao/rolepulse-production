from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any


AGENCY_KEYWORDS = {
    "人力资源",
    "猎头",
    "外包",
    "劳务",
    "招聘代理",
    "人才服务",
    "咨询服务",
}


@dataclass(frozen=True)
class SourceDuplicateResult:
    duplicate_type: str
    score: float
    reason: str


class SourceIndependenceAnalyzer:
    """第三层来源独立性检测：跨平台转载、代理降权、模板聚类、复制链。"""

    def prepare_record(self, record: dict[str, Any]) -> None:
        company = str(record.get("company_name") or record.get("normalized_company_name") or "")
        record["is_recruitment_agency"] = self.is_recruitment_agency(company)
        record["source_independence_weight"] = 0.55 if record["is_recruitment_agency"] else 1.0
        record["source_cluster_key"] = self.source_cluster_key(record)

    def cross_platform_result(
        self, left: dict[str, Any], right: dict[str, Any], text_similarity: float
    ) -> SourceDuplicateResult | None:
        if not self.same_source_cluster(left, right):
            return None
        if self.same_domain(left, right):
            return None
        if text_similarity < 0.82:
            return None
        return SourceDuplicateResult(
            "near_duplicate",
            max(0.88, text_similarity),
            "cross_source_repost: same company, title and city across different source domains",
        )

    def template_cluster_result(
        self, left: dict[str, Any], right: dict[str, Any]
    ) -> SourceDuplicateResult | None:
        left_signature = str(left.get("template_signature") or "")
        right_signature = str(right.get("template_signature") or "")
        if not left_signature or left_signature != right_signature:
            return None
        return SourceDuplicateResult(
            "near_duplicate",
            0.86,
            f"same template JD signature clustered: {left_signature}",
        )

    def copy_chain_reason(self, left: dict[str, Any], right: dict[str, Any]) -> str:
        parts = [
            f"{left.get('source_domain') or left.get('source_name') or 'unknown'}",
            f"{right.get('source_domain') or right.get('source_name') or 'unknown'}",
        ]
        direction = self.probable_direction(left, right)
        if direction == "left_to_right":
            return " -> ".join(parts)
        if direction == "right_to_left":
            return " -> ".join(reversed(parts))
        return " <-> ".join(parts)

    def probable_direction(self, left: dict[str, Any], right: dict[str, Any]) -> str:
        left_time = self._observed_at(left)
        right_time = self._observed_at(right)
        if not left_time or not right_time:
            return "undetermined"
        if left_time < right_time:
            return "left_to_right"
        if right_time < left_time:
            return "right_to_left"
        return "undetermined"

    def same_source_cluster(self, left: dict[str, Any], right: dict[str, Any]) -> bool:
        left_key = str(left.get("source_cluster_key") or "")
        right_key = str(right.get("source_cluster_key") or "")
        return bool(left_key and left_key == right_key)

    def same_domain(self, left: dict[str, Any], right: dict[str, Any]) -> bool:
        left_domain = str(left.get("source_domain") or "")
        right_domain = str(right.get("source_domain") or "")
        return bool(left_domain and left_domain == right_domain)

    def is_recruitment_agency(self, company_name: str) -> bool:
        return any(keyword in company_name for keyword in AGENCY_KEYWORDS)

    def source_cluster_key(self, record: dict[str, Any]) -> str:
        company = str(
            record.get("company_group")
            or record.get("normalized_company_name")
            or record.get("company_name")
            or ""
        )
        title = str(record.get("normalized_title") or "")
        city = str(record.get("normalized_city") or record.get("city") or "")
        if not company or not title:
            return ""
        return "|".join(part for part in (company, title, city) if part)

    def _observed_at(self, record: dict[str, Any]) -> datetime | None:
        value = (
            record.get("observed_at")
            or record.get("published_at")
            or record.get("crawled_at")
            or record.get("created_at")
        )
        if isinstance(value, datetime):
            parsed = value
        else:
            if not value:
                return None
            try:
                parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
            except ValueError:
                return None
        if parsed.tzinfo is None:
            return parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
