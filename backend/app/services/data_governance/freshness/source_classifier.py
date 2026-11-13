from typing import Any

from app.services.data_governance.freshness.config import (
    DEFAULT_FRESHNESS_CONFIG,
    FreshnessConfig,
)
from app.services.data_governance.freshness.models import SourceClassification


JD_VALUES = {
    "jd",
    "job",
    "job_posting",
    "recruitment",
    "company_jd",
    "manual_upload",
}

TECHNICAL_VALUES = {
    "technical_evidence",
    "evidence",
    "tech_article",
    "technical_article",
    "technical_report",
    "github",
    "stackoverflow",
    "infoq",
    "blog",
    "report",
}

STANDARD_VALUES = {
    "authoritative_standard",
    "internal_policy",
    "standard",
    "policy",
    "schema",
    "business_rule",
    "official_standard",
}

TECHNICAL_PLATFORMS = {"github", "stackoverflow", "infoq"}
STANDARD_KEYWORDS = ("职业标准", "国家职业分类", "职业技能标准", "项目规范", "schema")


class FreshnessSourceClassifier:
    def __init__(self, config: FreshnessConfig | None = None) -> None:
        self.config = config or DEFAULT_FRESHNESS_CONFIG

    def classify(self, record: dict[str, Any]) -> SourceClassification:
        warnings: list[str] = []
        direct_values = [
            record.get("source_type"),
            record.get("document_type"),
            record.get("knowledge_type"),
            record.get("source_kind"),
            record.get("source_object_type"),
        ]
        for value in direct_values:
            category = self._category_from_value(value)
            if category:
                return SourceClassification(category, warnings)

        platform = str(
            record.get("source_platform")
            or record.get("source_name")
            or record.get("source_domain")
            or ""
        ).lower()
        if any(name in platform for name in TECHNICAL_PLATFORMS):
            return SourceClassification("technical_evidence", warnings)

        text = " ".join(
            str(record.get(field) or "")
            for field in ("source_name", "title", "job_title", "domain", "raw_text")
        )
        if any(keyword in text for keyword in STANDARD_KEYWORDS):
            return SourceClassification("standard_policy", warnings)

        warnings.append("source_category_inferred")
        return SourceClassification(self.config.default_source_category, warnings)

    def _category_from_value(self, value: Any) -> str | None:
        normalized = str(value or "").strip().lower()
        if not normalized:
            return None
        if normalized in JD_VALUES:
            return "jd"
        if normalized in TECHNICAL_VALUES:
            return "technical_evidence"
        if normalized in STANDARD_VALUES:
            return "standard_policy"
        return None
