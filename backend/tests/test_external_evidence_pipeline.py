from __future__ import annotations

import asyncio
from dataclasses import replace
import json
from pathlib import Path
from typing import Any

import httpx

import app.services.evidence_audit.external_evidence as external_evidence_module
from app.services.evidence_audit.external_evidence import ExternalEvidenceService


def _raw(source: str, index: int) -> dict[str, Any]:
    content = f"{source} evidence content {index}"
    return {
        "source_platform": source,
        "source_name": source.title(),
        "source_domain": f"{source}.example.com",
        "source_url": f"https://{source}.example.com/{index}",
        "title": f"Evidence {index}",
        "content": content,
        "published_at": "2026-08-01",
        "crawled_at": "2026-08-12T00:00:00+00:00",
        "content_hash": f"hash_{source}_{index}",
        "metadata": {},
    }


def test_round_robin_preserves_source_fairness() -> None:
    result = ExternalEvidenceService._round_robin(
        {
            "github": [_raw("github", index) for index in range(4)],
            "infoq": [_raw("infoq", index) for index in range(4)],
        },
        4,
    )
    assert [item["source_platform"] for item in result] == [
        "github",
        "infoq",
        "github",
        "infoq",
    ]


def test_global_normalizer_is_limited_to_five_and_routes_jsonl(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    service = ExternalEvidenceService()
    now = service._now()
    service.tasks["external_evidence_test"] = {
        "task_id": "external_evidence_test",
        "status": "running",
        "stage": "normalizing",
        "progress": 48,
        "message": "normalizing",
        "logs": [],
        "updated_at": now,
    }
    task_dir = tmp_path / "task"
    for name in ("normalized", "failed"):
        (task_dir / name).mkdir(parents=True)
    active = 0
    maximum = 0

    async def fake_normalize(raw: dict[str, Any], _client: Any) -> dict[str, Any]:
        nonlocal active, maximum
        active += 1
        maximum = max(maximum, active)
        await asyncio.sleep(0.01)
        active -= 1
        source = raw["source_platform"]
        index = raw["source_url"].rsplit("/", 1)[-1]
        return {
            "source_document": {
                "source_document_id": f"srcdoc_{source}_{index}",
                "source_platform": source,
            },
            "evidence_item": {
                "evidence_id": f"ev_{source}_{index}",
                "source_platform": source,
            },
        }

    monkeypatch.setattr(service, "_normalize_one", fake_normalize)
    records = [_raw("github" if index % 2 else "infoq", index) for index in range(20)]
    documents, evidences, failed = asyncio.run(
        service._normalize_all(
            "external_evidence_test",
            task_dir,
            records,
            {"use_llm_normalizer": False, "llm_concurrency": 5},
        )
    )

    assert maximum == 5
    assert len(documents) == 20
    assert len(evidences) == 20
    assert failed == {"github": 0, "infoq": 0}
    task = service.get_task("external_evidence_test")
    assert task["progress"] == 81
    assert task["message"].startswith("Normalized 20/20 Evidence records; latest source ")
    assert task["message"].endswith("succeeded (success 20, failed 0).")
    assert len(task["logs"]) == 20
    assert task["logs"][-1]["level"] == "info"
    for source in ("github", "infoq"):
        path = task_dir / "normalized" / f"{source}_normalized.jsonl"
        lines = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
        assert len(lines) == 10
        assert all(item["source"] == source for item in lines)


def test_normalization_progress_reports_failed_items(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    service = ExternalEvidenceService()
    task_id = "external_evidence_progress_failure"
    task_dir = tmp_path / "task"
    for name in ("normalized", "failed"):
        (task_dir / name).mkdir(parents=True)
    now = service._now()
    service.tasks[task_id] = {
        "task_id": task_id,
        "status": "running",
        "stage": "normalizing",
        "progress": 48,
        "message": "normalizing",
        "logs": [],
        "updated_at": now,
    }

    async def fake_normalize(raw: dict[str, Any], _client: Any) -> dict[str, Any]:
        if raw["source_platform"] == "juejin":
            raise TimeoutError("Spark request timed out")
        return {
            "source_document": {"source_document_id": "srcdoc_ok"},
            "evidence_item": {"evidence_id": "ev_ok"},
        }

    monkeypatch.setattr(service, "_normalize_one", fake_normalize)
    documents, evidences, failed = asyncio.run(
        service._normalize_all(
            task_id,
            task_dir,
            [_raw("github", 1), _raw("juejin", 2)],
            {"use_llm_normalizer": False, "llm_concurrency": 2},
        )
    )

    assert len(documents) == 1
    assert len(evidences) == 1
    assert failed == {"github": 0, "juejin": 1}
    task = service.get_task(task_id)
    assert task["progress"] == 81
    assert "success 1, failed 1" in task["message"]
    assert sorted(log["level"] for log in task["logs"]) == ["info", "warning"]
    warning = next(log for log in task["logs"] if log["level"] == "warning")
    assert "Spark request timed out" in warning["message"]


def test_normalization_keeps_external_platform_in_metadata() -> None:
    service = ExternalEvidenceService()
    result = asyncio.run(service._normalize_one(_raw("github", 1), None))
    assert result["evidence_item"]["source_type"] == "other"
    assert result["evidence_item"]["metadata"]["source_platform"] == "github"
    assert len(result["evidence_item"]["excerpt"]) <= 200


def test_infoq_uses_official_fallback_feed(monkeypatch: Any) -> None:
    service = ExternalEvidenceService()
    rss = """<?xml version="1.0"?><rss><channel><item>
    <title>AI Agent architecture</title>
    <link>https://www.infoq.com/news/agent</link>
    <description>AI Agent uses an auditable workflow.</description>
    <pubDate>Tue, 12 Aug 2026 00:00:00 GMT</pubDate>
    </item></channel></rss>"""

    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "www.infoq.cn":
            raise httpx.ConnectError("TLS unavailable", request=request)
        return httpx.Response(200, text=rss, request=request)

    transport = httpx.MockTransport(handler)

    async def collect() -> list[dict[str, Any]]:
        async with httpx.AsyncClient(transport=transport, follow_redirects=True) as client:
            return await service._collector("infoq")(
                client,
                {"infoq_keywords": ["AI"], "pages": 1},
                2,
            )

    records = asyncio.run(collect())
    assert len(records) == 1
    assert records[0]["source_domain"] == "www.infoq.com"


def test_pipeline_runs_duplicate_governance_and_degrades_database_recall(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    service = ExternalEvidenceService()
    service.data_dir = tmp_path
    task_id = "external_evidence_pipeline_governance"
    task_dir = tmp_path / task_id
    for name in ("raw", "normalized", "failed", "processed"):
        (task_dir / name).mkdir(parents=True)
    now = service._now()
    service.tasks[task_id] = {
        "task_id": task_id,
        "id": task_id,
        "status": "pending",
        "stage": "pending",
        "progress": 0,
        "message": "pending",
        "options": {},
        "result": {},
        "logs": [],
        "error": None,
        "created_at": now,
        "updated_at": now,
    }

    async def fake_collect(
        _task_id: str,
        _task_dir: Path,
        source: str,
        _payload: dict[str, Any],
    ) -> list[dict[str, Any]]:
        return [_raw(source, 1)]

    async def fake_normalize(
        _task_id: str,
        _task_dir: Path,
        records: list[dict[str, Any]],
        _payload: dict[str, Any],
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, int]]:
        documents = []
        evidences = []
        for index, raw in enumerate(records):
            document_id = f"srcdoc_pipeline_{index}"
            documents.append(
                {
                    "source_document_id": document_id,
                    "source_platform": raw["source_platform"],
                    "source_name": raw["source_name"],
                    "source_domain": raw["source_domain"],
                    "source_url": raw["source_url"],
                    "published_at": raw["published_at"],
                    "crawled_at": raw["crawled_at"],
                    "content_hash": raw["content_hash"],
                    "raw_text": raw["content"],
                    "metadata": {},
                }
            )
            evidences.append(
                {
                    "evidence_id": f"ev_pipeline_{index}",
                    "source_document_id": document_id,
                    "source_platform": raw["source_platform"],
                }
            )
        return documents, evidences, {source: 0 for source in {item["source_platform"] for item in records}}

    class FailingCandidateRepository:
        def __init__(self, _database_url: str) -> None:
            pass

        def list_candidates(self, _records: list[dict[str, Any]]) -> list[dict[str, Any]]:
            raise RuntimeError("candidate database unavailable")

    monkeypatch.setattr(service, "_collect_source", fake_collect)
    monkeypatch.setattr(service, "_normalize_all", fake_normalize)
    monkeypatch.setattr(
        external_evidence_module,
        "EvidenceDuplicateCandidateRepository",
        FailingCandidateRepository,
    )
    monkeypatch.setattr(
        external_evidence_module,
        "settings",
        replace(
            external_evidence_module.settings,
            evidence_storage_database_url="postgresql://example",
        ),
    )

    asyncio.run(
        service._run(
            task_id,
            task_dir,
            {"total_limit": 2, "persist_to_db": False, "llm_concurrency": 5},
            ["github", "infoq"],
        )
    )

    result = service.get_task(task_id)["result"]
    assert service.get_task(task_id)["status"] == "success"
    assert result["candidate_warning"] == "candidate database unavailable"
    assert (task_dir / "processed" / "evidence_duplicate_relations.jsonl").exists()
    assert (task_dir / "processed" / "evidence_independence_clusters.jsonl").exists()
    assert (task_dir / "processed" / "evidence_governance_summary.json").exists()
    assert (task_dir / "processed" / "evidence_freshness_results.jsonl").exists()
    assert (task_dir / "processed" / "evidence_freshness_summary.json").exists()
    assert result["freshness_rule_version"] == "freshness_v1"
    assert sum(result["freshness_status_counts"].values()) == 2
