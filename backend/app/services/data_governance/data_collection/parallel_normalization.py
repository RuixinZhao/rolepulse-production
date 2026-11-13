"""Globally bounded JD normalization with per-source incremental checkpoints."""

from __future__ import annotations

import argparse
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import os
from pathlib import Path
import threading
import time
from typing import Any

from app.services.data_governance.data_collection.normalizers.normalize_ncss_jobs_with_spark import (
    RawJD,
    build_failed_item,
    normalize_one,
    read_input_items,
    read_spark_api_password,
    serialize_error,
    write_failed_output,
    write_output,
)


MAX_LLM_CONCURRENCY = min(
    20, max(1, int(os.getenv("JD_LLM_CONCURRENCY", "20")))
)


def normalize_source_files(
    *,
    inputs: dict[str, Path],
    outputs: dict[str, Path],
    failed_outputs: dict[str, Path],
    payload: dict[str, Any],
    input_format: str = "raw_blocks",
    progress_callback: Callable[[int, int, str, bool], None] | None = None,
) -> dict[str, int]:
    """Normalize all source files through one global worker pool.

    Every completed item is appended to a source-specific JSONL checkpoint. The
    regular JSON output is rebuilt after the pool drains so downstream callers
    retain their existing contract.
    """

    api_password = read_spark_api_password()
    if not api_password:
        raise ValueError("Missing SPARK_API_PASSWORD in backend environment.")

    args = _normalizer_args(payload, input_format)
    jobs: list[tuple[str, RawJD]] = []
    limit = int(payload.get("normalize_limit") or 0)
    for source, path in inputs.items():
        items = read_input_items(path, input_format)
        if limit:
            items = items[:limit]
        jobs.extend((source, item) for item in items)

    records: dict[str, list[dict[str, Any]]] = {source: [] for source in inputs}
    issues: dict[str, list[dict[str, Any]]] = {source: [] for source in inputs}
    failed: dict[str, list[dict[str, Any]]] = {source: [] for source in inputs}
    checkpoints = {
        source: output.with_suffix(".partial.jsonl") for source, output in outputs.items()
    }
    for source in inputs:
        checkpoints[source].parent.mkdir(parents=True, exist_ok=True)
        checkpoints[source].write_text("", encoding="utf-8")
        write_output(outputs[source], args, [], [], failed_count=0)
        write_failed_output(failed_outputs[source], [])

    completed = 0
    concurrency = min(
        MAX_LLM_CONCURRENCY,
        max(1, int(payload.get("llm_concurrency") or MAX_LLM_CONCURRENCY)),
    )
    with ThreadPoolExecutor(max_workers=concurrency, thread_name_prefix="jd-llm") as executor:
        futures = {
            executor.submit(_normalize_with_delay, item, args, api_password, payload): (source, item)
            for source, item in jobs
        }
        for future in as_completed(futures):
            source, item = futures[future]
            succeeded = False
            try:
                record = future.result()
                records[source].append(record)
                _append_jsonl(checkpoints[source], record)
                succeeded = True
            except Exception as exc:  # noqa: BLE001 - isolate individual LLM failures.
                failed_item = build_failed_item(item, args, exc)
                failed[source].append(failed_item)
                _append_jsonl(failed_outputs[source], failed_item)
                issues[source].append(
                    {
                        "index": item.index,
                        "job_id": item.metadata.get("job_id"),
                        "source_url": item.metadata.get("detail_url"),
                        **serialize_error(exc),
                        "failed_queue_item": True,
                    }
                )
            completed += 1
            if progress_callback:
                progress_callback(completed, len(jobs), source, succeeded)

    for source in inputs:
        write_output(
            outputs[source],
            args,
            records[source],
            issues[source],
            failed_count=len(failed[source]),
        )
        write_failed_output(failed_outputs[source], failed[source])

    return {source: len(source_records) for source, source_records in records.items()}


def _normalizer_args(payload: dict[str, Any], input_format: str) -> argparse.Namespace:
    return argparse.Namespace(
        input_format=input_format,
        model=str(payload.get("model") or "xsparkx2"),
        base_url=str(payload.get("base_url") or "https://maas-api.cn-huabei-1.xf-yun.com/v2"),
        timeout=int(payload.get("timeout") or 90),
        max_retries=int(payload.get("max_retries") or 2),
        max_tokens=int(payload.get("max_tokens") or 6000),
        disable_raw_fallback=False,
    )


def _normalize_with_delay(
    item: RawJD,
    args: argparse.Namespace,
    api_password: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    delay = max(0.0, float(payload.get("normalize_delay") or 0))
    if delay:
        # Stagger workers without serializing the global queue.
        time.sleep(delay)
    return normalize_one(item, args, api_password)


_APPEND_LOCK = threading.Lock()


def _append_jsonl(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with _APPEND_LOCK, path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(payload, ensure_ascii=False) + "\n")
        handle.flush()
