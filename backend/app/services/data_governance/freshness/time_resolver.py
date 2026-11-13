from datetime import date, datetime, timezone
from typing import Any

from app.services.data_governance.freshness.models import TimeResolution


class FreshnessTimeResolver:
    """Resolve the reference time without mutating source time fields."""

    FIELD_PRIORITY = (
        ("published_at", ("published_at",)),
        ("observed_at", ("observed_at",)),
        ("collected_at", ("collected_at", "crawled_at")),
        ("created_at", ("created_at",)),
    )

    def resolve(self, record: dict[str, Any]) -> TimeResolution:
        warnings: list[str] = []
        for source_name, field_names in self.FIELD_PRIORITY:
            for field_name in field_names:
                raw_value = record.get(field_name)
                if raw_value in (None, ""):
                    continue
                parsed = self.parse_datetime(raw_value)
                if parsed is not None:
                    return TimeResolution(parsed, source_name, warnings)
                warnings.append(f"invalid_{source_name}")
                break
        warnings.append("missing_reference_time")
        return TimeResolution(None, "missing", warnings)

    def parse_datetime(self, value: Any) -> datetime | None:
        if isinstance(value, datetime):
            parsed = value
        elif isinstance(value, date):
            parsed = datetime(value.year, value.month, value.day)
        else:
            text = str(value or "").strip()
            if not text:
                return None
            if text.endswith("Z"):
                text = text[:-1] + "+00:00"
            parsed = self._parse_text(text)
            if parsed is None:
                return None

        if parsed.tzinfo is None:
            return parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)

    def _parse_text(self, value: str) -> datetime | None:
        try:
            return datetime.fromisoformat(value)
        except ValueError:
            pass
        for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%Y-%m", "%Y/%m"):
            try:
                return datetime.strptime(value, fmt)
            except ValueError:
                continue
        return None
