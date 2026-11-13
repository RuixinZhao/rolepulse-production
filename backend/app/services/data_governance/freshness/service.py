from datetime import datetime
from typing import Any

from app.services.data_governance.freshness.calculator import FreshnessCalculator
from app.services.data_governance.freshness.config import (
    DEFAULT_FRESHNESS_CONFIG,
    FreshnessConfig,
)
from app.services.data_governance.freshness.models import FreshnessResult


class FreshnessService:
    def __init__(self, config: FreshnessConfig | None = None) -> None:
        self.config = config or DEFAULT_FRESHNESS_CONFIG
        self.calculator = FreshnessCalculator(self.config)

    def process(
        self,
        record: dict[str, Any],
        analysis_time: datetime | None = None,
    ) -> FreshnessResult:
        return self.calculator.process(record, analysis_time=analysis_time)

    def apply_to_record(
        self,
        record: dict[str, Any],
        analysis_time: datetime | None = None,
    ) -> FreshnessResult:
        result = self.process(record, analysis_time=analysis_time)
        payload = result.to_dict()
        record["reference_time"] = payload["reference_time"]
        record["reference_time_source"] = result.reference_time_source
        record["source_category"] = result.source_category
        record["age_days"] = result.age_days
        record["freshness_weight"] = result.freshness_weight
        record["freshness_status"] = result.freshness_status
        record["matched_windows"] = result.matched_windows
        record["freshness_rule_version"] = result.rule_version
        record["freshness_warnings"] = result.warnings
        record["freshness_calculated_at"] = (
            self.calculator._normalize_analysis_time(analysis_time).isoformat()
        )
        record["freshness"] = {
            "reference_time": payload["reference_time"],
            "reference_time_source": result.reference_time_source,
            "source_category": result.source_category,
            "weight": result.freshness_weight,
            "status": result.freshness_status,
            "calculated_at": record["freshness_calculated_at"],
            "rule_version": result.rule_version,
            "warnings": result.warnings,
        }
        return result
