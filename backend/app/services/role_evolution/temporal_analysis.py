from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from difflib import SequenceMatcher
import hashlib
import re
from typing import Any, Iterable
import unicodedata


WINDOW_DAYS = 90
ALGORITHM_VERSION = "jd-temporal-evolution-v7"
MIN_TITLE_SCORE = 0.42
MIN_ROLE_SCORE = 0.45


def _text(value: Any) -> str:
    return str(value or "").strip()


def _strings(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    result: list[str] = []
    for item in value:
        if isinstance(item, dict):
            text = _text(item.get("name") or item.get("title") or item.get("value"))
        else:
            text = _text(item)
        if text and text not in result:
            result.append(text)
    return result


def _normalized(value: str) -> str:
    value = unicodedata.normalize("NFKC", value).casefold()
    return "".join(character for character in value if character.isalnum())


def _date(value: Any) -> date | None:
    text = _text(value)
    if not text:
        return None
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


def _bounded_float(value: Any, default: float = 1.0) -> float:
    try:
        return max(0.0, min(float(value), 1.0))
    except (TypeError, ValueError):
        return default


def _record_id(record: dict[str, Any]) -> str:
    value = _text(record.get("record_id") or record.get("content_hash"))
    if value:
        return value
    source = f"{record.get('source_url')}|{record.get('job_title')}|{record.get('company_name')}"
    return hashlib.sha256(source.encode("utf-8")).hexdigest()[:20]


def _skill_id(name: str) -> str:
    normalized = re.sub(r"[^a-z0-9]+", "_", unicodedata.normalize("NFKC", name).casefold()).strip("_")
    if not normalized:
        normalized = hashlib.sha256(name.encode("utf-8")).hexdigest()[:12]
    return f"skill_{normalized}"


def _evidence_id(record_id: str) -> str:
    return f"ev_{hashlib.sha256(record_id.encode('utf-8')).hexdigest()[:16]}"


def _role_score(record: dict[str, Any], role_name: str, role_skills: set[str]) -> float:
    title = _text(record.get("normalized_title") or record.get("job_title"))
    role_key = _normalized(role_name)
    title_key = _normalized(title)
    if not role_key or not title_key:
        return 0.0
    title_score = SequenceMatcher(None, role_key, title_key).ratio()
    if role_key in title_key or title_key in role_key:
        title_score = max(title_score, 0.86)
    if title_score < MIN_TITLE_SCORE:
        return 0.0
    record_skills = {_normalized(item) for item in _strings(record.get("skills"))}
    skill_score = len(record_skills & role_skills) / max(len(role_skills), 1)
    return round(0.75 * title_score + 0.25 * skill_score, 4)


def _contribution(record: dict[str, Any], assignment_score: float) -> float:
    freshness = _bounded_float(record.get("freshness_weight"), 0.5)
    source_weight = record.get("source_independence_weight")
    independence = _bounded_float(source_weight if source_weight is not None else record.get("independence_weight"), 1.0)
    quality = _bounded_float(record.get("quality_score"), 0.75)
    return freshness * independence * quality * assignment_score


def skill_frequency(window: dict[str, Any], skill_id: str) -> float | None:
    if not window["skills"] or window["effective_jd_count"] <= 0:
        return None
    return window["skills"].get(skill_id, {}).get("frequency", 0.0)


def sample_assessment(previous: dict[str, Any], current: dict[str, Any]) -> dict[str, Any]:
    reasons = []
    for label, window in (("上一窗口", previous), ("当前窗口", current)):
        if not window["raw_jd_count"]:
            reasons.append(f"{label}无有效 JD")
        elif not window["skills"] or window["effective_jd_count"] <= 0:
            reasons.append(f"{label}缺少可用于计算的技能观测")
        else:
            gaps = []
            if window["observable_jd_count"] < 10:
                gaps.append("含技能的有效 JD 少于 10 条")
            if window["observable_company_count"] < 3:
                gaps.append("独立企业少于 3 家")
            if window["observable_source_count"] < 2:
                gaps.append("来源少于 2 个")
            if gaps:
                reasons.append(label + "、".join(gaps))
    baseline = previous["raw_jd_count"]
    ratio = current["raw_jd_count"] / baseline if baseline else None
    if current["raw_jd_count"] and ratio is not None and ratio < 0.4:
        reasons.append("当前窗口样本量不足上一窗口的 40%")
    sufficient = not reasons
    level = "low"
    if sufficient:
        level = "high" if current["observable_jd_count"] >= 25 and current["observable_company_count"] >= 5 else "medium"
    return {
        "sufficient": sufficient,
        "level": level,
        "message": "；".join(reasons) + "。暂无法判断技能变化。" if reasons else "两个季度的样本覆盖达到技能变化判断门槛。",
        "current_to_previous_ratio": round(ratio, 4) if ratio is not None else None,
    }


class TemporalEvolutionAnalyzer:
    """Compute auditable role evolution signals from governed JD history."""

    def __init__(
        self,
        records: Iterable[dict[str, Any]],
        *,
        analysis_date: date | None = None,
    ) -> None:
        self.records = list(records)
        self.analysis_date = analysis_date or date.today()

    def _match_records(
        self,
        role_name: str,
        requirements: Iterable[dict[str, Any]],
        *,
        records_are_assigned: bool = False,
    ) -> tuple[list[dict[str, Any]], int, int, int]:
        requirement_items = list(requirements)
        role_skills = {
            _normalized(_text(item.get("name")))
            for item in requirement_items
            if _text(item.get("name"))
        }
        matched: list[dict[str, Any]] = []
        quarantined = 0
        quarantined_future = 0
        observation_date_fallback_count = 0
        for record in self.records:
            if record.get("cleaning_status") not in {None, "valid"}:
                continue
            if record.get("is_latest_version") is False:
                continue
            published = _date(record.get("published_at"))
            observed = published or _date(record.get("crawled_at"))
            if observed is None:
                quarantined += 1
                continue
            if observed > self.analysis_date:
                quarantined_future += 1
                continue
            score = 1.0 if records_are_assigned else _role_score(record, role_name, role_skills)
            if not records_are_assigned and score < MIN_ROLE_SCORE:
                continue
            if published is None:
                observation_date_fallback_count += 1
            matched.append(
                {
                    "record": record,
                    "observed": observed,
                    "date_precision": self._date_precision(record),
                    "assignment_score": score,
                    "contribution": _contribution(record, score),
                }
            )

        return matched, quarantined, quarantined_future, observation_date_fallback_count

    def analyze(
        self,
        role_name: str,
        requirements: Iterable[dict[str, Any]],
        *,
        records_are_assigned: bool = False,
    ) -> dict[str, Any]:
        matched, quarantined, quarantined_future, observation_date_fallback_count = self._match_records(
            role_name, requirements, records_are_assigned=records_are_assigned
        )
        if not matched:
            return self._empty(
                role_name,
                quarantined,
                quarantined_future,
                observation_date_fallback_count,
            )

        anchor = self.analysis_date
        observed_dates = [item["observed"] for item in matched]
        # Include the distance to the analysis anchor. A role with one old JD has
        # a zero internal span, but it still needs an annual (not 12-week) view.
        observed_span_days = (anchor - min(observed_dates)).days
        current_quarter = (anchor.month - 1) // 3
        current_quarter_number = anchor.year * 4 + current_quarter
        quarter_ranges: list[tuple[date, date, str]] = []
        for quarter_number in range(current_quarter_number - 3, current_quarter_number + 1):
            year, quarter_index = divmod(quarter_number, 4)
            start = date(year, quarter_index * 3 + 1, 1)
            if quarter_index == 3:
                natural_end = date(year, 12, 31)
            else:
                natural_end = date(year, (quarter_index + 1) * 3 + 1, 1) - timedelta(days=1)
            end = min(natural_end, anchor)
            quarter_ranges.append((start, end, f"{year} Q{quarter_index + 1}"))
        quarterly: list[dict[str, Any]] = []
        for start, end, label in quarter_ranges:
            items = [
                item
                for item in matched
                if item["date_precision"] != "year" and start <= item["observed"] <= end
            ]
            stats = self._window_stats(items, start, end)
            stats["label"] = label
            quarterly.append(stats)

        monthly: list[dict[str, Any]] = []
        anchor_month_number = anchor.year * 12 + anchor.month - 1
        for month_number in range(anchor_month_number - 11, anchor_month_number + 1):
            year, month_index = divmod(month_number, 12)
            start = date(year, month_index + 1, 1)
            next_month = date(year + 1, 1, 1) if month_index == 11 else date(year, month_index + 2, 1)
            end = min(next_month - timedelta(days=1), anchor)
            stats = self._window_stats(
                [
                    item
                    for item in matched
                    if item["date_precision"] != "year" and start <= item["observed"] <= end
                ],
                start,
                end,
            )
            stats["label"] = f"{year}-{month_index + 1:02d}"
            monthly.append(stats)

        weekly: list[dict[str, Any]] = []
        current_week_start = anchor - timedelta(days=anchor.weekday())
        for offset in range(11, -1, -1):
            start = current_week_start - timedelta(weeks=offset)
            end = min(start + timedelta(days=6), anchor)
            stats = self._window_stats(
                [
                    item
                    for item in matched
                    if item["date_precision"] != "year" and start <= item["observed"] <= end
                ],
                start,
                end,
            )
            iso_year, iso_week, _ = start.isocalendar()
            stats["label"] = f"{iso_year} W{iso_week:02d}"
            weekly.append(stats)

        yearly: list[dict[str, Any]] = []
        items_by_year = defaultdict(list)
        for item in matched:
            items_by_year[item["observed"].year].append(item)
        for year in range(min(items_by_year), anchor.year + 1):
            start, end = date(year, 1, 1), min(date(year, 12, 31), anchor)
            items = items_by_year.get(year, [])
            stats = self._window_stats(items, start, end)
            stats["label"] = str(year)
            yearly.append(stats)
        if observed_span_days <= 84:
            adaptive_granularity, adaptive = "week", weekly
        elif observed_span_days <= 730:
            adaptive_granularity, adaptive = "month", monthly
        else:
            adaptive_granularity, adaptive = "year", yearly
        # 变化事件继续使用相邻自然季度，避免切换图表粒度改变审核结论；
        # adaptive 只负责前端可视化密度。
        current_stats = quarterly[-1]
        previous_stats = quarterly[-2]
        assessment = sample_assessment(previous_stats, current_stats)
        changes = self._changes(previous_stats, current_stats) if assessment["sufficient"] else []
        growth_rate = None
        if previous_stats["effective_jd_count"] > 0:
            growth_rate = round(
                (current_stats["effective_jd_count"] - previous_stats["effective_jd_count"])
                / previous_stats["effective_jd_count"],
                4,
            )
        return {
            "available": bool(matched),
            "current_window_available": current_stats["raw_jd_count"] > 0,
            "algorithm_version": ALGORITHM_VERSION,
            "source": "postgresql:core.normalized_jds",
            "role_name": role_name,
            "window_days": WINDOW_DAYS,
            "anchor_date": anchor.isoformat(),
            "matched_record_count": len(matched),
            "quarantined_missing_date_count": quarantined,
            "quarantined_future_date_count": quarantined_future,
            "observation_date_fallback_count": observation_date_fallback_count,
            "previous": previous_stats,
            "current": current_stats,
            "adaptive_granularity": adaptive_granularity,
            "adaptive": adaptive,
            "weekly": weekly,
            "monthly": monthly,
            "quarterly": quarterly,
            "yearly": yearly,
            "growth_rate": growth_rate,
            "sample_assessment": assessment,
            "changes": changes,
            "metric_note": (
                f"统计的是标准岗位在所有企业和来源中的整体需求，而非单个招聘链接；当前按{ {'week': '周', 'month': '月', 'year': '年'}[adaptive_granularity] }自适应展示。"
                "技能趋势使用‘提及该技能的有效 JD 加权数 / 当期全部有效 JD 加权数’计算百分比；没有样本的时间段保留为空值，不按零需求解释。"
                "未来发布日期会被隔离。"
                "系统使用时效、来源独立性、"
                "数据质量和岗位归属置信度计算有效样本。单条 JD 不直接触发岗位版本变化。"
                "仅有年份的历史样本只进入年度统计，不会伪装成某月或某季度数据。"
                "发布日期缺失时使用采集日期作为首次观察时间，并单独计数，不将其表述为真实发布时间。"
            ),
        }

    @staticmethod
    def _date_precision(record: dict[str, Any]) -> str:
        raw_payload = record.get("raw_payload")
        if isinstance(raw_payload, dict):
            precision = _text(raw_payload.get("historical_date_precision")).lower()
            if precision in {"year", "year_only"}:
                return "year"
            if precision:
                return precision
        confidence = _text(record.get("date_confidence")).lower()
        return "year" if confidence in {"year", "year_only"} else "day"

    def _empty(
        self,
        role_name: str,
        quarantined: int,
        quarantined_future: int,
        observation_date_fallback_count: int = 0,
    ) -> dict[str, Any]:
        empty = self._window_stats([], None, None)
        return {
            "available": False,
            "current_window_available": False,
            "algorithm_version": ALGORITHM_VERSION,
            "source": "postgresql:core.normalized_jds",
            "role_name": role_name,
            "window_days": WINDOW_DAYS,
            "anchor_date": None,
            "matched_record_count": 0,
            "quarantined_missing_date_count": quarantined,
            "quarantined_future_date_count": quarantined_future,
            "observation_date_fallback_count": observation_date_fallback_count,
            "previous": empty,
            "current": empty,
            "adaptive_granularity": "week",
            "adaptive": [],
            "weekly": [],
            "monthly": [],
            "quarterly": [],
            "yearly": [],
            "growth_rate": None,
            "sample_assessment": sample_assessment(empty, empty),
            "changes": [],
            "metric_note": "治理 JD 中没有足够的同岗位有效日期样本，不生成岗位演化结论。",
        }

    def quarter_history(self, previous_period: str | None, current_period: str | None) -> dict[str, Any]:
        """Select chronological comparison quarters from one role's approved assignments."""
        matched, _, _, fallback_count = self._match_records("", [], records_are_assigned=True)
        anchor = self.analysis_date
        def number(value: date) -> int:
            return value.year * 4 + (value.month - 1) // 3

        calendar_number = number(anchor)
        by_quarter = defaultdict(list)
        by_year = defaultdict(list)
        year_only = defaultdict(int)
        for item in matched:
            day = item["observed"]
            by_year[day.year].append(item)
            if item["date_precision"] == "year":
                year_only[day.year] += 1
            else:
                by_quarter[number(day)].append(item)

        # Include the baseline preceding the first observation, intervening gaps, and today's quarter.
        first = min(min(by_quarter, default=calendar_number) - 1, calendar_number - 1)
        quarters = []
        for index in range(first, calendar_number + 1):
            year, quarter = divmod(index, 4)
            start = date(year, quarter * 3 + 1, 1)
            end = date(year, 12, 31) if quarter == 3 else date(year, quarter * 3 + 4, 1) - timedelta(days=1)
            stats = self._window_stats(by_quarter[index], start, min(end, anchor), distinct_skill_ids=True)
            observation_only = sum(_date(item["record"].get("published_at")) is None for item in by_quarter[index])
            quarters.append(dict(stats, id=f"{year:04d}-Q{quarter + 1}", label=f"{year} Q{quarter + 1}",
                                 observation_only_count=observation_only, year_only_excluded_count=year_only[year]))
        by_id = {q["id"]: q for q in quarters}
        for period in (previous_period, current_period):
            if period is not None and period not in by_id:
                raise ValueError("所选季度超出该岗位可选的历史范围")
        observed = [q for q in quarters if q["observable_jd_count"]]
        recommended_comparison = False
        if previous_period is None and current_period is None:
            # Choose by recency and sample quality, independent of measured skill changes.
            for index in range(len(observed) - 1, 0, -1):
                current = observed[index]
                if current["observable_jd_count"] < 20:
                    continue
                for previous in reversed(observed[:index]):
                    if len(previous["skills"].keys() | current["skills"].keys()) >= 5 and sample_assessment(previous, current)["sufficient"]:
                        previous_period, current_period = previous["id"], current["id"]
                        recommended_comparison = True
                        break
                if recommended_comparison:
                    break
        if current_period is None:
            candidates = [q for q in observed if previous_period is None or q["id"] > previous_period]
            current_period = (candidates[-1] if candidates else quarters[-1])["id"]
        if previous_period is None:
            earlier = [q for q in observed if q["id"] < current_period]
            if not earlier:
                earlier = [q for q in quarters if q["id"] < current_period]
            previous_period = earlier[-1]["id"] if earlier else None
        if previous_period is not None and previous_period >= current_period:
            raise ValueError("对照季度须早于分析季度")

        current = by_id[current_period]
        previous = by_id[previous_period] if previous_period else dict(self._window_stats([], None, None), id=None, label="无较早季度")
        assessment = sample_assessment(previous, current)
        changes = self._changes(previous, current, metric="frequency") if assessment["sufficient"] else []
        years = []
        for year in range(min(by_year, default=anchor.year), anchor.year + 1):
            stats = self._window_stats(by_year.get(year, []), date(year, 1, 1), min(date(year, 12, 31), anchor), distinct_skill_ids=True)
            years.append(dict(stats, label=str(year)))
        annual_periods = [
            {"year": year, "jd_count": len(items), "year_only_jd_count": year_only[year]}
            for year, items in sorted(by_year.items())
        ]
        return {
            "quarters": quarters, "years": years, "previous": previous, "current": current, "sample_assessment": assessment,
            "recommended_comparison": recommended_comparison,
            "changes": changes, "calendar_period": quarters[-1]["id"], "annual_periods": annual_periods,
            "year_only_jd_count": sum(year_only.values()), "observation_date_fallback_count": fallback_count,
            "matched_record_count": len(matched),
        }

    def _window_stats(
        self,
        items: list[dict[str, Any]],
        start: date | None,
        end: date | None,
        *,
        distinct_skill_ids: bool = False,
    ) -> dict[str, Any]:
        total = sum(float(item["contribution"]) for item in items)
        skill_rows: dict[str, dict[str, Any]] = defaultdict(
            lambda: {
                "name": "",
                "weighted_count": 0.0,
                "required_weighted_count": 0.0,
                "companies": set(),
                "sources": set(),
                "evidence_ids": [],
            }
        )
        observable_count = 0
        observable_companies: set[str] = set()
        observable_sources: set[str] = set()
        for item in items:
            record = item["record"]
            contribution = float(item["contribution"])
            if contribution <= 0:
                continue
            company = _text(record.get("company_name"))
            source = _text(record.get("source_name") or record.get("source_domain"))
            seen: set[str] = set()
            requirement_text = " ".join(_strings(record.get("requirements"))).casefold()
            for name in _strings(record.get("skills")):
                key = unicodedata.normalize("NFKC", name).casefold().strip() if distinct_skill_ids else _normalized(name)
                if not key or key in seen:
                    continue
                seen.add(key)
                row = skill_rows[key]
                row["name"] = name
                row["weighted_count"] += contribution
                if name.casefold() in requirement_text:
                    row["required_weighted_count"] += contribution
                if company:
                    row["companies"].add(company)
                if source:
                    row["sources"].add(source)
                evidence_id = _evidence_id(_record_id(record))
                row["evidence_ids"].append(evidence_id)
                row.setdefault("evidence_record_ids", {})[evidence_id] = _record_id(record)

            if seen:
                observable_count += 1
                if company:
                    observable_companies.add(company)
                if source:
                    observable_sources.add(source)

        company_total = len({_text(item["record"].get("company_name")) for item in items if _text(item["record"].get("company_name"))})
        records_with_skills = sum(
            1 for item in items if _strings(item["record"].get("skills"))
        )
        skills: dict[str, dict[str, Any]] = {}
        for key, row in skill_rows.items():
            frequency = row["weighted_count"] / total if total else 0.0
            company_coverage = len(row["companies"]) / max(company_total, 1)
            required_ratio = row["required_weighted_count"] / max(row["weighted_count"], 1e-9)
            source_diversity = min(len(row["sources"]) / 3, 1.0)
            weight = 0.45 * frequency + 0.25 * company_coverage + 0.2 * required_ratio + 0.1 * source_diversity
            skill_id = _skill_id(row["name"])
            if distinct_skill_ids:
                # Plain identifiers stay readable; punctuation and non-Latin characters are significant.
                skill_id = f"skill_{key}" if re.fullmatch(r"[a-z0-9]+", key) else f"skill_x_{hashlib.sha256(key.encode()).hexdigest()[:16]}"

            skills[skill_id] = {
                "skill_id": skill_id,
                "name": row["name"],
                "weight": round(min(weight, 1.0), 4),
                "frequency": round(frequency, 4),
                "company_count": len(row["companies"]),
                "source_count": len(row["sources"]),
                "evidence_count": len(set(row["evidence_ids"])),
                "evidence_ids": list(dict.fromkeys(row["evidence_ids"]))[:12],
                "evidence_record_ids": row["evidence_record_ids"],
            }
        return {
            "start": start.isoformat() if start else None,
            "end": end.isoformat() if end else None,
            "raw_jd_count": len(items),
            "effective_jd_count": round(total, 3),
            "company_count": company_total,
            "source_count": len({_text(item["record"].get("source_name") or item["record"].get("source_domain")) for item in items if _text(item["record"].get("source_name") or item["record"].get("source_domain"))}),
            "observable_jd_count": observable_count,
            "observable_company_count": len(observable_companies),
            "observable_source_count": len(observable_sources),
            "records_with_skills": records_with_skills,
            "skill_coverage_rate": round(records_with_skills / len(items), 4) if items else 0.0,
            "skills": skills,
        }

    def _changes(self, previous: dict[str, Any], current: dict[str, Any], *, metric: str = "weight") -> list[dict[str, Any]]:
        before = previous["skills"]
        after = current["skills"]
        changes: list[dict[str, Any]] = []
        for skill_id in sorted(set(before) | set(after)):
            old = before.get(skill_id)
            new = after.get(skill_id)
            old_weight = float((old or {}).get(metric, 0.0))
            new_weight = float((new or {}).get(metric, 0.0))
            delta = new_weight - old_weight
            if old is None and new and new_weight >= 0.15 and new["company_count"] >= 2:
                kind, label = "add", "新增能力"
            elif new is None and old and old_weight >= 0.15 and old["company_count"] >= 2:
                kind, label = "remove", "本期未检出"
            elif delta >= 0.08 and (metric == "weight" or (old and new)):
                kind, label = "enhance", "重要性增强"
            elif delta <= -0.08 and (metric == "weight" or (old and new)):
                kind, label = "decrease", "重要性减弱"
            else:
                continue
            evidence = new or old or {}
            evidence_count = int(evidence.get("evidence_count", 0))
            company_count = int(evidence.get("company_count", 0))
            if evidence_count < 2 or company_count < 2:
                continue
            confidence = min(0.95, 0.45 + 0.08 * evidence_count + 0.06 * company_count)
            name = _text(evidence.get("name") or skill_id)
            changes.append(
                {
                    "skill_id": skill_id,
                    "skill": name,
                    "change_kind": kind,
                    "change_label": label,
                    "weight_before": round(old_weight, 4),
                    "weight_after": round(new_weight, 4),
                    "evidence_count": evidence_count,
                    "evidence_ids": list(evidence.get("evidence_ids", [])),
                    "evidence_record_ids": dict(evidence.get("evidence_record_ids", {})),
                    "company_count": company_count,
                    "confidence": round(confidence, 4),
                }
            )
        ranked = sorted(
            changes,
            key=lambda item: abs(item["weight_after"] - item["weight_before"]),
            reverse=True,
        )
        return ranked[:30] if metric == "weight" else ranked

    def evidences(self, evidence_ids: set[str], *, include_raw: bool = False, skill_name: str | None = None) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = []
        for record in self.records:
            evidence_id = _evidence_id(_record_id(record))
            if evidence_id not in evidence_ids:
                continue
            responsibilities = _strings(record.get("responsibilities"))
            requirements = _strings(record.get("requirements"))
            excerpt = "；".join((responsibilities + requirements)[:2])[:200]
            mention = None
            if skill_name:
                mentions = record.get("quarter_skill_mentions", [])
                mention = next((m for m in mentions if m["skill"].casefold() == skill_name.casefold()), None)
                if mention:
                    excerpt = str(mention["quote"])[:350]
                    originals = record.get(mention["field"])
                    index = mention["index"]
                    original = originals[index] if isinstance(originals, list) and 0 <= index < len(originals) else originals
                    if isinstance(original, dict):
                        original = original.get("text") or original.get("name") or original.get("value")
                    if isinstance(original, str):
                        offset = original.casefold().find(excerpt.casefold())
                        if offset >= 0:
                            excerpt = original[max(0, offset - 80):offset + len(excerpt) + 170]
            result.append(
                {
                    "id": evidence_id,
                    "title": _text(record.get("job_title") or record.get("normalized_title") or "招聘岗位证据"),
                    "source": _text(record.get("source_name") or record.get("source_domain") or "来源未披露"),
                    "company": _text(record.get("company_name") or "企业未披露"),
                    "date": _text(record.get("published_at") or record.get("crawled_at"))[:10],
                    "excerpt": excerpt or _text(record.get("raw_text"))[:200],
                    "stance": "support",
                    "confidence": round(_bounded_float(record.get("quality_score"), 0.75), 4),
                    "source_url": record.get("source_url"),
                    "date_status": "valid" if _date(record.get("published_at")) else "missing",
                    **({"mention_field": mention["field"], "mention_index": mention["index"]} if mention else {}),
                    **({"raw_text": _text(record.get("raw_text"))} if include_raw else {}),
                }
            )
        return result
