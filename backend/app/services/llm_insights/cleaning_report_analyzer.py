"""LLM-driven insight generation for data governance cleaning reports.

This module turns a numerical `cleaning_report` into a structured narrative
suitable for the Ingestion page. It prefers the configured Spark X2 endpoint
but falls back to a deterministic heuristic when the LLM is unavailable or
returns malformed JSON. The output schema is intentionally compact so the
frontend can render it without additional parsing.
"""

from __future__ import annotations

import json
import logging
import re
import time
from typing import Any

from app.core.config import Settings, settings as _settings_singleton
from app.integrations.spark import (
    SparkApiError,
    SparkClient,
    SparkConfigurationError,
)
from app.integrations.spark_factory import build_spark_client

logger = logging.getLogger(__name__)

INSIGHT_CACHE_TTL_SECONDS = 600  # 10 minutes


def _build_prompt(report: dict[str, Any]) -> tuple[str, str]:
    """Return (system_prompt, user_prompt) for the cleaning insight LLM call."""

    raw_count = int(report.get("raw_count") or 0)
    valid = int(report.get("valid_count") or 0)
    invalid_format = int(report.get("invalid_format_count") or 0)
    exact_dup = int(report.get("exact_duplicate_count") or 0)
    near_dup = int(report.get("near_duplicate_count") or 0)
    template = int(report.get("template_count") or 0)
    expired = int(report.get("expired_count") or 0)
    soft_noise = int(report.get("soft_noise_count") or 0)
    clusters = int(report.get("independent_evidence_cluster_count") or 0)
    retention = (valid / raw_count * 100) if raw_count else 0.0
    rejected = raw_count - valid

    buckets = [
        ("格式异常", invalid_format),
        ("完全重复", exact_dup),
        ("近重复", near_dup),
        ("模板 JD", template),
        ("过期 JD", expired),
        ("软性噪声", soft_noise),
    ]
    bucket_lines = [
        f"- {name}: {count} 条（占原始 {((count / raw_count * 100) if raw_count else 0):.2f}%）"
        for name, count in buckets
    ]

    source_stats = report.get("source_stats") or []
    source_lines = [
        f"- {item.get('source_name', '?')}: 原始 {item.get('raw_count', 0)} 条，有效率 "
        f"{((item.get('valid_rate') or 0) * 100):.1f}%"
        for item in source_stats[:8]
    ] or ["- 暂无来源统计"]

    user_prompt = (
        "下面是这次数据清洗任务的统计。请基于这些数字，从「大数据质量分析」视角给出结构化洞察。\n\n"
        f"## 总体概览\n"
        f"- 原始数据：{raw_count} 条\n"
        f"- 有效数据：{valid} 条\n"
        f"- 整体保留率：{retention:.2f}%\n"
        f"- 累计剔除：{rejected} 条\n"
        f"- 独立证据簇：{clusters} 个\n\n"
        f"## 剔除结构\n"
        + "\n".join(bucket_lines)
        + "\n\n## 来源质量\n"
        + "\n".join(source_lines)
        + "\n\n请输出严格符合以下 JSON Schema 的对象（不要包含 JSON 之外的内容）：\n"
        "{\n"
        '  "headline": "30 字以内的整体判断",\n'
        '  "summary": "80~150 字的整体质量评估",\n'
        '  "quality_score": 0~100 的整数（数据整体质量分），\n'
        '  "confidence": "low" | "medium" | "high",\n'
        '  "risk_signals": [\n'
        '    {"level": "critical" | "warning" | "info", "title": "...", "detail": "一句话说明（含具体数字）"}\n'
        "  ],\n"
        '  "observations": ["从大数据角度的客观观察，每条 1 句话，要带数字"],\n'
        '  "recommendations": ["针对清洗规则/后续流程的具体优化建议，每条 1 句话"]\n'
        "}\n\n"
        "要求：\n"
        "1. headline 要直奔结论（如「整体良好但模板 JD 偏多」「重复数据突出需扩源核查」）。\n"
        "2. quality_score 需根据保留率、剔除结构、来源多样性综合判定，不要一律打高分。\n"
        "3. risk_signals 至少 1 条、最多 4 条；优先级 critical > warning > info。\n"
        "4. observations / recommendations 各 3~5 条，必须包含具体数字。\n"
        "5. 若保留率 < 60% 或单一剔除类型超过 40%，必须给出 critical 级别的 risk_signal。\n"
    )

    system_prompt = (
        "你是一名资深的数据治理分析师，擅长从清洗统计中识别数据质量风险。"
        "回答时一律使用简体中文，数字与单位保持原始口径，不要编造未给出的字段。"
        "返回严格的 JSON 对象，不要包含解释、Markdown 或额外文字。"
    )

    return system_prompt, user_prompt


def _build_fallback_report(report: dict[str, Any]) -> dict[str, Any]:
    """Deterministic fallback when the LLM is unavailable."""

    raw = int(report.get("raw_count") or 0)
    valid = int(report.get("valid_count") or 0)
    retention = (valid / raw * 100) if raw else 0.0

    buckets = {
        "invalid_format": ("格式异常", int(report.get("invalid_format_count") or 0)),
        "exact_duplicate": ("完全重复", int(report.get("exact_duplicate_count") or 0)),
        "near_duplicate": ("近重复", int(report.get("near_duplicate_count") or 0)),
        "template": ("模板 JD", int(report.get("template_count") or 0)),
        "expired": ("过期 JD", int(report.get("expired_count") or 0)),
        "soft_noise": ("软性噪声", int(report.get("soft_noise_count") or 0)),
    }

    sorted_buckets = sorted(buckets.items(), key=lambda kv: kv[1][1], reverse=True)
    dominant_key, (dominant_label, dominant_count) = sorted_buckets[0]
    dominant_share = (dominant_count / raw * 100) if raw else 0.0

    quality_score = max(0, min(100, round(retention)))
    if dominant_share >= 40:
        quality_score = max(quality_score - 20, 30)
    if retention < 60:
        quality_score = min(quality_score, 55)

    risk_signals: list[dict[str, str]] = []
    if retention < 60:
        risk_signals.append({
            "level": "critical",
            "title": "整体保留率偏低",
            "detail": f"仅保留 {retention:.1f}%，建议复核清洗规则阈值。",
        })
    elif retention < 80:
        risk_signals.append({
            "level": "warning",
            "title": "保留率有提升空间",
            "detail": f"保留率 {retention:.1f}%，距优秀口径仍差一档。",
        })
    if dominant_count > 0 and dominant_share >= 40:
        risk_signals.append({
            "level": "critical" if dominant_share >= 60 else "warning",
            "title": f"{dominant_label}占比较高",
            "detail": f"{dominant_count} 条 / {dominant_share:.1f}%，是剔除主因。",
        })
    if not risk_signals:
        risk_signals.append({
            "level": "info",
            "title": "清洗结构健康",
            "detail": "各项剔除比例均在合理区间。",
        })

    observations: list[str] = []
    for _, (label, count) in sorted_buckets:
        if count <= 0:
            continue
        share = (count / raw * 100) if raw else 0.0
        observations.append(f"{label} {count} 条（{share:.1f}%），"
                            f"是数据治理的{'首要' if (label, count) == (dominant_label, dominant_count) else '重要'}关注点。")
        if len(observations) >= 4:
            break

    source_stats = report.get("source_stats") or []
    if source_stats:
        top = source_stats[0]
        observations.append(
            f"主来源 {top.get('source_name', '?')} 贡献 {top.get('raw_count', 0)} 条，"
            f"有效率 {(top.get('valid_rate', 0) or 0) * 100:.1f}%。"
        )

    recommendations = [
        f"针对「{dominant_label}」单独建立观测样本，确认是采集阶段还是规则阈值偏严造成。",
        "把有效率低于全量均值的来源列入「扩源核查」，优先补充更多渠道以降低单一来源依赖。",
        "对模板 JD 与近重复建立周期性比对任务，避免同一岗位反复占用存储与计算资源。",
    ]
    if retention < 80:
        recommendations.append("整体保留率仍有空间，可适当放宽软性噪声阈值或扩充有效证据口径。")

    if retention >= 85:
        headline = "整体质量良好，重点关注细分类目"
    elif retention >= 70:
        headline = "整体可用，但单一剔除类型偏高"
    else:
        headline = "整体保留率偏低，建议复核清洗策略"

    summary = (
        f"本次共清洗 {raw} 条数据，最终保留 {valid} 条（{retention:.1f}%），"
        f"剔除主因为「{dominant_label}」（{dominant_share:.1f}%）。"
    )

    return {
        "headline": headline,
        "summary": summary,
        "quality_score": quality_score,
        "confidence": "medium",
        "risk_signals": risk_signals[:4],
        "observations": observations[:5] or ["暂无可量化的清洗观察。"],
        "recommendations": recommendations[:5],
        "source": "heuristic",
    }


def _coerce_insight_payload(payload: Any) -> dict[str, Any] | None:
    """Validate / sanitize an LLM-produced JSON object against our schema."""

    if not isinstance(payload, dict):
        return None

    def _truncate(text: Any, limit: int) -> str:
        value = str(text or "").strip()
        if len(value) > limit:
            return value[: limit - 1] + "…"
        return value

    headline = _truncate(payload.get("headline") or payload.get("title"), 40)
    summary = _truncate(payload.get("summary") or payload.get("analysis"), 240)

    try:
        score = int(round(float(payload.get("quality_score") or 0)))
    except (TypeError, ValueError):
        score = 0
    score = max(0, min(100, score))

    confidence = str(payload.get("confidence") or "medium").lower()
    if confidence not in {"low", "medium", "high"}:
        confidence = "medium"

    risk_signals: list[dict[str, str]] = []
    for item in payload.get("risk_signals") or []:
        if not isinstance(item, dict):
            continue
        level = str(item.get("level") or "info").lower()
        if level not in {"critical", "warning", "info"}:
            level = "info"
        risk_signals.append({
            "level": level,
            "title": _truncate(item.get("title"), 30),
            "detail": _truncate(item.get("detail"), 200),
        })
        if len(risk_signals) >= 5:
            break

    def _take_strings(items: Any, limit: int) -> list[str]:
        if not isinstance(items, list):
            return []
        result: list[str] = []
        for item in items:
            text = _truncate(item, 220)
            if text:
                result.append(text)
            if len(result) >= limit:
                break
        return result

    observations = _take_strings(payload.get("observations"), 5)
    recommendations = _take_strings(payload.get("recommendations"), 5)

    if not headline and not summary and not observations:
        return None

    return {
        "headline": headline or "清洗报告已生成",
        "summary": summary or "未获取到摘要文本。",
        "quality_score": score,
        "confidence": confidence,
        "risk_signals": risk_signals,
        "observations": observations,
        "recommendations": recommendations,
        "source": "llm",
    }


class CleaningReportInsightService:
    """Build and cache LLM-driven cleaning-report narratives."""

    def __init__(self, *, settings: Settings | None = None, client: Any | None = None) -> None:
        self._settings = settings or _settings_singleton
        self._client = client
        self._cache: dict[str, tuple[float, dict[str, Any]]] = {}

    def _spark_client(self) -> Any | None:
        if self._client is not None:
            return self._client
        try:
            return build_spark_client(self._settings)
        except SparkConfigurationError as exc:
            logger.warning("Spark client unavailable: %s", exc)
            return None

    @staticmethod
    def _extract_json(text: str) -> dict[str, Any] | None:
        if not text:
            return None
        candidate = text.strip()
        if candidate.startswith("```"):
            stripped = re.sub(r"^```(?:json)?\s*", "", candidate)
            stripped = re.sub(r"\s*```$", "", stripped)
            candidate = stripped.strip()
        try:
            return json.loads(candidate)
        except json.JSONDecodeError:
            match = re.search(r"\{.*\}", candidate, flags=re.DOTALL)
            if match:
                try:
                    return json.loads(match.group(0))
                except json.JSONDecodeError:
                    return None
        return None

    async def generate(self, report: dict[str, Any], *, force_refresh: bool = False) -> dict[str, Any]:
        report_id = str(report.get("report_id") or report.get("id") or "unknown")
        now = time.time()
        cached = self._cache.get(report_id)
        if not force_refresh and cached and (now - cached[0]) < INSIGHT_CACHE_TTL_SECONDS:
            return cached[1]

        client = self._spark_client()
        if isinstance(client, SparkClient):
            system_prompt, user_prompt = _build_prompt(report)
            try:
                payload = await client.generate_json(
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                )
            except (SparkApiError, SparkConfigurationError) as exc:
                logger.warning("LLM insight call failed: %s", exc)
                payload = None

            insight = _coerce_insight_payload(payload) if payload else None
            if insight is None:
                insight = _build_fallback_report(report)
                insight["fallback_reason"] = "llm_unavailable_or_invalid"
        else:
            insight = _build_fallback_report(report)
            insight["fallback_reason"] = "spark_not_configured"

        insight["report_id"] = report_id
        insight["generated_at"] = now
        self._cache[report_id] = (now, insight)
        return insight


__all__ = ["CleaningReportInsightService"]