from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any


@dataclass(frozen=True)
class TimeResolution:
    reference_time: datetime | None
    reference_time_source: str
    warnings: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class SourceClassification:
    source_category: str
    warnings: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class FreshnessResult:
    reference_time: datetime | None
    reference_time_source: str
    age_days: int | None
    source_category: str
    freshness_weight: float
    freshness_status: str
    matched_windows: list[str]
    rule_version: str
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["reference_time"] = (
            self.reference_time.isoformat() if self.reference_time else None
        )
        return payload
