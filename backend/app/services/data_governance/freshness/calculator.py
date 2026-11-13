from datetime import datetime, timezone
from typing import Any

from app.services.data_governance.freshness.config import (
    DEFAULT_FRESHNESS_CONFIG,
    FreshnessBucket,
    FreshnessConfig,
)
from app.services.data_governance.freshness.models import FreshnessResult
from app.services.data_governance.freshness.source_classifier import (
    FreshnessSourceClassifier,
)
from app.services.data_governance.freshness.time_resolver import FreshnessTimeResolver


class FreshnessCalculator:
    def __init__(self, config: FreshnessConfig | None = None) -> None:
        self.config = config or DEFAULT_FRESHNESS_CONFIG
        self.source_classifier = FreshnessSourceClassifier(self.config)
        self.time_resolver = FreshnessTimeResolver()

    def process(
        self,
        record: dict[str, Any],
        analysis_time: datetime | None = None,
    ) -> FreshnessResult:
        effective_analysis_time = self._normalize_analysis_time(analysis_time)
        classification = self.source_classifier.classify(record)
        time_info = self.time_resolver.resolve(record)
        warnings = [*classification.warnings, *time_info.warnings]

        if time_info.reference_time is None:
            return FreshnessResult(
                reference_time=None,
                reference_time_source="missing",
                age_days=None,
                source_category=classification.source_category,
                freshness_weight=self.config.unknown_time_weight,
                freshness_status="unknown",
                matched_windows=[],
                rule_version=self.config.rule_version,
                warnings=warnings,
            )

        age_days = (
            effective_analysis_time.date() - time_info.reference_time.date()
        ).days
        if age_days < -self.config.future_tolerance_days:
            return FreshnessResult(
                reference_time=time_info.reference_time,
                reference_time_source=time_info.reference_time_source,
                age_days=age_days,
                source_category=classification.source_category,
                freshness_weight=0.0,
                freshness_status="invalid_time",
                matched_windows=[],
                rule_version=self.config.rule_version,
                warnings=[*warnings, "reference_time_in_future"],
            )

        age_days = max(age_days, 0)
        if classification.source_category == "jd":
            weight, status = self._from_buckets(age_days, self.config.jd_buckets)
        elif classification.source_category == "technical_evidence":
            weight, status = self._from_buckets(
                age_days,
                self.config.technical_evidence_buckets,
            )
        elif classification.source_category == "standard_policy":
            weight, status = self._standard_policy(record, effective_analysis_time)
        else:
            weight = self.config.unknown_time_weight
            status = "unknown"

        return FreshnessResult(
            reference_time=time_info.reference_time,
            reference_time_source=time_info.reference_time_source,
            age_days=age_days,
            source_category=classification.source_category,
            freshness_weight=weight,
            freshness_status=status,
            matched_windows=self.matched_windows(age_days),
            rule_version=self.config.rule_version,
            warnings=warnings,
        )

    def matched_windows(self, age_days: int | None) -> list[str]:
        if age_days is None:
            return []
        windows = []
        if age_days <= 30:
            windows.append("30d")
        if age_days <= 90:
            windows.append("90d")
        if age_days <= 180:
            windows.append("180d")
        if age_days <= 365:
            windows.append("365d")
        return windows

    def in_custom_range(
        self,
        reference_time: datetime | None,
        start_time: datetime | None,
        end_time: datetime | None,
    ) -> bool:
        if reference_time is None:
            return False
        if start_time and reference_time < self._normalize_analysis_time(start_time):
            return False
        if end_time and reference_time >= self._normalize_analysis_time(end_time):
            return False
        return True

    def _from_buckets(
        self,
        age_days: int,
        buckets: list[FreshnessBucket],
    ) -> tuple[float, str]:
        for max_days, weight, status in buckets:
            if max_days is None or age_days <= max_days:
                return weight, status
        return self.config.unknown_time_weight, "unknown"

    def _standard_policy(
        self,
        record: dict[str, Any],
        analysis_time: datetime,
    ) -> tuple[float, str]:
        effective_from = self.time_resolver.parse_datetime(record.get("effective_from"))
        effective_to = self.time_resolver.parse_datetime(record.get("effective_to"))
        if effective_from and analysis_time < effective_from:
            return 0.0, "future_effective"
        if effective_to and analysis_time >= effective_to:
            status = self._document_status(record)
            return (0.10, "inactive") if status == "inactive" else (0.30, "superseded")

        status = self._document_status(record)
        if status == "unknown" and (effective_from or effective_to):
            return 1.0, "active"
        if status == "active":
            return 1.0, "active"
        if status == "superseded":
            return 0.30, "superseded"
        if status == "inactive":
            return 0.10, "inactive"
        if status == "draft":
            return 0.30, "draft"
        return self.config.unknown_time_weight, "unknown"

    def _document_status(self, record: dict[str, Any]) -> str:
        value = str(
            record.get("document_status")
            or record.get("status")
            or record.get("policy_status")
            or ""
        ).strip().lower()
        if value in {"active", "effective", "published"}:
            return "active"
        if value in {"superseded", "replaced"}:
            return "superseded"
        if value in {"abolished", "inactive", "deprecated"}:
            return "inactive"
        if value == "draft":
            return "draft"
        return "unknown"

    def _normalize_analysis_time(self, value: datetime | None) -> datetime:
        if value is None:
            return datetime.now(timezone.utc)
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)
