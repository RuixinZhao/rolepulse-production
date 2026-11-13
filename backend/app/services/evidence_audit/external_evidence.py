"""Two-stage external evidence pipeline with per-source files and global LLM concurrency."""

from __future__ import annotations

import asyncio
from collections import defaultdict, deque
from datetime import datetime, timezone
import hashlib
from html import unescape
import json
from pathlib import Path
import re
import threading
from typing import Any, Awaitable, Callable
from urllib.parse import urlparse
from uuid import uuid4
import xml.etree.ElementTree as ET

import httpx

from app.core.config import settings
from app.integrations.spark_factory import build_spark_client
from app.services.data_governance.data_collection.crawlers.Evidence.cnblogs.crawler import (
    collect as collect_cnblogs,
)
from app.services.data_governance.data_collection.crawlers.Evidence.github.crawler import (
    collect as collect_github,
)
from app.services.data_governance.data_collection.crawlers.Evidence.infoq.crawler import (
    collect as collect_infoq,
)
from app.services.data_governance.data_collection.crawlers.Evidence.juejin.crawler import (
    collect as collect_juejin,
)
from app.services.data_governance.data_collection.crawlers.Evidence.stackoverflow.crawler import (
    collect as collect_stackoverflow,
)
from app.repositories.data_governance.evidence_duplicate_candidates import (
    EvidenceDuplicateCandidateRepository,
)
from app.repositories.data_governance.evidence_storage import EvidenceStorageRepository
from app.services.data_governance.duplicate_detection import (
    EvidenceDuplicateGovernance,
)
from app.services.data_governance.freshness import EvidenceFreshnessGovernance


SUPPORTED_SOURCES = {"infoq", "github", "stackoverflow", "cnblogs", "juejin"}
SOURCE_NAMES = {
    "infoq": "InfoQ",
    "github": "GitHub",
    "stackoverflow": "Stack Overflow",
    "cnblogs": "博客园",
    "juejin": "掘金",
}
SOURCE_DOMAINS = {
    "infoq": "infoq.cn",
    "github": "github.com",
    "stackoverflow": "stackoverflow.com",
    "cnblogs": "cnblogs.com",
    "juejin": "juejin.cn",
}

SYSTEM_PROMPT = """你是技术趋势证据标准化助手。只能依据输入文本生成一条简短证据，不得补充原文没有的事实。
只返回 JSON 对象：excerpt（不超过200字）、stance（support或oppose）、confidence（0到1）。
excerpt 应保留可验证的技术事实；若原文不足以形成证据，应忠实摘要并降低 confidence。"""


class ExternalEvidenceService:
    def __init__(self) -> None:
        self.repo_root = Path(__file__).resolve().parents[4]
        self.data_dir = self.repo_root / "Data"
        self.tasks: dict[str, dict[str, Any]] = {}
        self._lock = threading.Lock()

    def create_task(self, payload: dict[str, Any]) -> dict[str, Any]:
        sources = self._validate_payload(payload)
        task_id = f"external_evidence_{uuid4().hex[:12]}"
        task_dir = self.data_dir / task_id
        for name in ("raw", "normalized", "failed", "processed"):
            (task_dir / name).mkdir(parents=True, exist_ok=True)
        now = self._now()
        task = {
            "task_id": task_id,
            "id": task_id,
            "type": "external_evidence",
            "status": "pending",
            "stage": "pending",
            "progress": 0,
            "message": "Evidence collection task created.",
            "options": {**payload, "sources": sources},
            "result": {
                "task_dir": self._display(task_dir),
                "raw_dir": self._display(task_dir / "raw"),
                "processed_dir": self._display(task_dir / "processed"),
            },
            "logs": [],
            "error": None,
            "created_at": now,
            "updated_at": now,
        }
        with self._lock:
            self.tasks[task_id] = task
        self._log(task_id, "info", f"Queued sources: {', '.join(sources)}")
        threading.Thread(
            target=self._run_thread,
            args=(task_id, task_dir, dict(payload), sources),
            daemon=True,
        ).start()
        return self.get_task(task_id)

    def get_task(self, task_id: str) -> dict[str, Any]:
        with self._lock:
            if task_id not in self.tasks:
                raise KeyError(f"External evidence task {task_id} does not exist.")
            return json.loads(json.dumps(self.tasks[task_id], ensure_ascii=False))

    def _run_thread(
        self, task_id: str, task_dir: Path, payload: dict[str, Any], sources: list[str]
    ) -> None:
        try:
            asyncio.run(self._run(task_id, task_dir, payload, sources))
        except Exception as exc:  # noqa: BLE001 - task errors must be observable.
            self._set_task(task_id, "failed", "failed", 100, "Evidence collection failed.")
            with self._lock:
                self.tasks[task_id]["error"] = str(exc)
            self._log(task_id, "error", str(exc))

    async def _run(
        self, task_id: str, task_dir: Path, payload: dict[str, Any], sources: list[str]
    ) -> None:
        self._set_task(task_id, "running", "collecting", 5, "Collecting evidence sources in parallel.")
        collected = await asyncio.gather(
            *(self._collect_source(task_id, task_dir, source, payload) for source in sources),
            return_exceptions=True,
        )
        source_errors: dict[str, str] = {}
        records_by_source: dict[str, list[dict[str, Any]]] = {}
        for source, result in zip(sources, collected, strict=True):
            if isinstance(result, Exception):
                source_errors[source] = str(result)
                records_by_source[source] = []
                self._log(task_id, "warning", f"[{source}] collection failed: {result}")
            else:
                records_by_source[source] = result
        records = self._round_robin(records_by_source, int(payload.get("total_limit") or 100))
        if not records:
            raise RuntimeError("No selected evidence source produced usable records.")

        self._set_task(
            task_id,
            "running",
            "normalizing",
            48,
            f"Collection barrier reached; normalizing {len(records)} records with global concurrency {self._concurrency(payload)}.",
        )
        source_documents, evidence_items, failed_counts = await self._normalize_all(
            task_id, task_dir, records, payload
        )
        if not evidence_items:
            raise RuntimeError("Evidence normalization produced no usable records.")

        processed_dir = task_dir / "processed"
        self._set_task(
            task_id,
            "running",
            "duplicate_governance",
            82,
            "Detecting Evidence duplicates, reused content and source independence.",
        )
        duplicate_governance = EvidenceDuplicateGovernance()
        duplicate_governance.enrich_for_candidate_retrieval(source_documents)
        database_candidates: list[dict[str, Any]] = []
        candidate_warning: str | None = None
        database_url = settings.evidence_storage_database_url
        if database_url:
            try:
                database_candidates = await asyncio.to_thread(
                    EvidenceDuplicateCandidateRepository(database_url).list_candidates,
                    source_documents,
                )
            except Exception as exc:  # noqa: BLE001 - DB recall must degrade to batch governance.
                candidate_warning = str(exc)
                self._log(
                    task_id,
                    "warning",
                    f"Evidence database candidate recall unavailable; batch governance continues: {exc}",
                )
        governance = await asyncio.to_thread(
            duplicate_governance.govern,
            source_documents,
            database_candidates,
        )
        governance["candidate_warning"] = candidate_warning

        self._set_task(
            task_id,
            "running",
            "freshness_governance",
            88,
            "Calculating technical Evidence freshness after duplicate governance.",
        )
        analysis_time = datetime.now(timezone.utc)
        freshness = await asyncio.to_thread(
            EvidenceFreshnessGovernance().apply,
            source_documents,
            evidence_items,
            analysis_time=analysis_time,
        )

        source_documents_path = processed_dir / "source_documents.jsonl"
        evidence_items_path = processed_dir / "evidence_items.jsonl"
        relations_path = processed_dir / "evidence_duplicate_relations.jsonl"
        clusters_path = processed_dir / "evidence_independence_clusters.jsonl"
        governance_summary_path = processed_dir / "evidence_governance_summary.json"
        freshness_results_path = processed_dir / "evidence_freshness_results.jsonl"
        freshness_summary_path = processed_dir / "evidence_freshness_summary.json"
        self._write_jsonl(source_documents_path, source_documents)
        self._write_jsonl(evidence_items_path, evidence_items)
        self._write_jsonl(relations_path, governance["relations"])
        self._write_jsonl(clusters_path, governance["clusters"])
        self._write_json(
            governance_summary_path,
            {key: value for key, value in governance.items() if key not in {"relations", "clusters", "document_statuses"}},
        )
        self._write_jsonl(freshness_results_path, freshness["results"])
        self._write_json(
            freshness_summary_path,
            {key: value for key, value in freshness.items() if key != "results"},
        )

        source_counts = dict(sorted(defaultdict(int, {
            source: sum(1 for item in evidence_items if item["source_platform"] == source)
            for source in sources
        }).items()))
        result = {
            "task_dir": self._display(task_dir),
            "raw_dir": self._display(task_dir / "raw"),
            "processed_dir": self._display(processed_dir),
            "source_documents_path": self._display(source_documents_path),
            "evidence_items_path": self._display(evidence_items_path),
            "duplicate_relations_path": self._display(relations_path),
            "independence_clusters_path": self._display(clusters_path),
            "governance_summary_path": self._display(governance_summary_path),
            "freshness_results_path": self._display(freshness_results_path),
            "freshness_summary_path": self._display(freshness_summary_path),
            "summary_path": self._display(task_dir / "summary.json"),
            "raw_records": len(records),
            "evidence_items": len(evidence_items),
            "source_counts": source_counts,
            "source_errors": source_errors,
            "failed_counts": failed_counts,
            "llm_concurrency": self._concurrency(payload),
            "duplicate_relation_count": governance["relation_count"],
            "duplicate_relation_counts": governance["relation_counts"],
            "duplicate_record_count": governance["duplicate_record_count"],
            "independence_cluster_count": governance["independence_cluster_count"],
            "database_candidate_count": governance["database_candidate_count"],
            "candidate_warning": candidate_warning,
            "freshness_rule_version": freshness["rule_version"],
            "freshness_analysis_time": freshness["analysis_time"],
            "freshness_status_counts": freshness["status_counts"],
            "freshness_expired_count": freshness["expired_count"],
            "freshness_unknown_count": freshness["unknown_count"],
            "freshness_invalid_time_count": freshness["invalid_time_count"],
            "persist_to_db": bool(payload.get("persist_to_db", True)),
            "persisted_count": 0,
        }
        with self._lock:
            self.tasks[task_id]["result"] = result

        if bool(payload.get("persist_to_db", True)):
            self._set_task(task_id, "running", "persisting", 92, "Persisting evidence into PostgreSQL.")
            if not database_url:
                raise RuntimeError("EVIDENCE_STORAGE_DATABASE_URL is required when persist_to_db=true.")
            persisted = await asyncio.to_thread(
                EvidenceStorageRepository(database_url).persist,
                task={**self.get_task(task_id), "status": "success", "stage": "completed", "progress": 100},
                source_documents=source_documents,
                evidence_items=evidence_items,
                governance=governance,
                freshness=freshness,
            )
            result["persisted_count"] = persisted["evidence_item_count"]
            result["storage_result"] = persisted

        summary = {
            "task_id": task_id,
            "created_at": self.get_task(task_id)["created_at"],
            "completed_at": self._now(),
            **result,
        }
        self._write_json(task_dir / "summary.json", summary)
        with self._lock:
            self.tasks[task_id]["result"] = result
        self._set_task(task_id, "success", "completed", 100, "Evidence collection completed.")
        self._log(task_id, "info", f"Completed {len(evidence_items)} evidence items.")

    async def _collect_source(
        self, task_id: str, task_dir: Path, source: str, payload: dict[str, Any]
    ) -> list[dict[str, Any]]:
        timeout = float(payload.get("timeout") or 30)
        limit = int(payload.get("limit_per_source") or 30)
        async with httpx.AsyncClient(
            timeout=timeout,
            follow_redirects=True,
            headers={"User-Agent": "JobGraphKGResearchBot/0.1 (educational research)"},
        ) as client:
            collector = self._collector(source)
            records = await collector(client, payload, limit)
        path = task_dir / "raw" / f"{source}_raw.jsonl"
        self._write_jsonl(path, records)
        self._log(task_id, "info", f"[{source}] collected {len(records)} raw records into {self._display(path)}")
        return records

    def _collector(
        self, source: str
    ) -> Callable[[httpx.AsyncClient, dict[str, Any], int], Awaitable[list[dict[str, Any]]]]:
        collector = {
            "infoq": collect_infoq,
            "github": collect_github,
            "stackoverflow": collect_stackoverflow,
            "cnblogs": collect_cnblogs,
            "juejin": collect_juejin,
        }[source]
        return lambda client, payload, limit: collector(self, client, payload, limit)

    async def _normalize_all(
        self, task_id: str, task_dir: Path, records: list[dict[str, Any]], payload: dict[str, Any]
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, int]]:
        use_llm = bool(payload.get("use_llm_normalizer", True))
        client = build_spark_client(settings) if use_llm else None
        if use_llm and client is None:
            raise RuntimeError("Spark credentials are required when use_llm_normalizer=true.")
        work: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue(maxsize=50)
        output: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue(maxsize=50)
        for record in records:
            await work.put(record)
        concurrency = self._concurrency(payload)
        for _ in range(concurrency):
            await work.put(None)

        async def worker() -> None:
            while True:
                raw = await work.get()
                if raw is None:
                    work.task_done()
                    return
                try:
                    item = await self._normalize_one(raw, client)
                    await output.put({"status": "success", "source": raw["source_platform"], **item})
                except Exception as exc:  # noqa: BLE001 - isolate failed queue items.
                    await output.put({"status": "failed", "source": raw["source_platform"], "raw": raw, "error": str(exc)})
                finally:
                    work.task_done()

        async def writer() -> None:
            handles: dict[tuple[str, str], Any] = {}
            completed = 0
            succeeded = 0
            failed = 0
            try:
                while True:
                    item = await output.get()
                    if item is None:
                        output.task_done()
                        return
                    category = "normalized" if item["status"] == "success" else "failed"
                    key = (category, item["source"])
                    if key not in handles:
                        suffix = "normalized" if category == "normalized" else "failed"
                        path = task_dir / category / f"{item['source']}_{suffix}.jsonl"
                        handles[key] = path.open("a", encoding="utf-8")
                    handles[key].write(json.dumps(item, ensure_ascii=False) + "\n")
                    handles[key].flush()
                    completed += 1
                    if item["status"] == "success":
                        succeeded += 1
                    else:
                        failed += 1
                    self._normalization_progress(
                        task_id=task_id,
                        completed=completed,
                        total=len(records),
                        source=str(item["source"]),
                        succeeded=item["status"] == "success",
                        succeeded_count=succeeded,
                        failed_count=failed,
                        error=str(item.get("error") or ""),
                    )
                    output.task_done()
            finally:
                for handle in handles.values():
                    handle.close()

        writer_task = asyncio.create_task(writer())
        workers = [asyncio.create_task(worker()) for _ in range(concurrency)]
        await work.join()
        await asyncio.gather(*workers)
        await output.put(None)
        await output.join()
        await writer_task

        documents: list[dict[str, Any]] = []
        evidences: list[dict[str, Any]] = []
        failed_counts: dict[str, int] = {}
        for source in sorted({item["source_platform"] for item in records}):
            path = task_dir / "normalized" / f"{source}_normalized.jsonl"
            for item in self._read_jsonl(path):
                documents.append(item["source_document"])
                evidences.append(item["evidence_item"])
            failed_counts[source] = len(self._read_jsonl(task_dir / "failed" / f"{source}_failed.jsonl"))
        return documents, evidences, failed_counts

    def _normalization_progress(
        self,
        *,
        task_id: str,
        completed: int,
        total: int,
        source: str,
        succeeded: bool,
        succeeded_count: int,
        failed_count: int,
        error: str = "",
    ) -> None:
        progress = 48 + int(33 * completed / max(total, 1))
        outcome = "succeeded" if succeeded else "failed"
        self._set_task(
            task_id,
            "running",
            "normalizing",
            progress,
            f"Normalized {completed}/{total} Evidence records; latest source {source} "
            f"{outcome} (success {succeeded_count}, failed {failed_count}).",
        )
        if succeeded:
            self._log(
                task_id,
                "info",
                f"[{completed}/{total}] [{source}] Evidence normalization completed "
                f"(success {succeeded_count}, failed {failed_count}).",
            )
        else:
            detail = f": {error}" if error else "."
            self._log(
                task_id,
                "warning",
                f"[{completed}/{total}] [{source}] Evidence normalization failed{detail} "
                f"(success {succeeded_count}, failed {failed_count}).",
            )

    async def _normalize_one(self, raw: dict[str, Any], client: Any | None) -> dict[str, Any]:
        content = str(raw.get("content") or "").strip()
        if client is None:
            normalized = {"excerpt": self._excerpt(content), "stance": "support", "confidence": 0.55}
            source = "rule"
        else:
            normalized = await client.generate_json(
                system_prompt=SYSTEM_PROMPT,
                user_prompt=json.dumps({"title": raw.get("title"), "source": raw.get("source_platform"), "content": content[:12000]}, ensure_ascii=False),
            )
            source = "spark"
        excerpt = self._excerpt(str(normalized.get("excerpt") or content))
        if not excerpt:
            raise ValueError("Normalized evidence excerpt is empty.")
        stance = str(normalized.get("stance") or "support")
        if stance not in {"support", "oppose"}:
            stance = "support"
        try:
            confidence = min(1.0, max(0.0, float(normalized.get("confidence", 0.5))))
        except (TypeError, ValueError):
            confidence = 0.5
        digest = hashlib.sha256(f"{raw['source_url']}\n{raw['content_hash']}".encode()).hexdigest()
        document_id = f"srcdoc_{digest[:24]}"
        observed_at = self._date(raw.get("published_at")) or self._date(raw.get("crawled_at")) or datetime.now(timezone.utc).date().isoformat()
        metadata = {**raw.get("metadata", {}), "source_platform": raw["source_platform"], "normalization_source": source, "content_hash": raw["content_hash"]}
        source_document = {
            "source_document_id": document_id,
            "source_platform": raw["source_platform"],
            "source_name": raw["source_name"],
            "source_domain": raw["source_domain"],
            "source_url": raw["source_url"],
            "title": raw.get("title", ""),
            "published_at": self._date(raw.get("published_at")),
            "crawled_at": raw["crawled_at"],
            "date_confidence": "high" if self._date(raw.get("published_at")) else "low",
            "content_hash": raw["content_hash"],
            "raw_text": content,
            "compliance_status": "public_api_collected",
            "metadata": metadata,
        }
        evidence_item = {
            "evidence_id": f"ev_{digest[:24]}",
            "source_document_id": document_id,
            "source_platform": raw["source_platform"],
            "source_type": "other",
            "source_ref": raw["source_url"],
            "source_name": raw["source_name"],
            "observed_at": observed_at,
            "excerpt": excerpt,
            "stance": stance,
            "confidence": confidence,
            "metadata": metadata,
        }
        return {"source_document": source_document, "evidence_item": evidence_item}

    def _rss_records(self, source: str, xml_text: str, keywords: list[str], limit: int) -> list[dict[str, Any]]:
        root = ET.fromstring(xml_text)
        values: list[dict[str, Any]] = []
        for item in root.findall(".//item") + root.findall(".//{http://www.w3.org/2005/Atom}entry"):
            title = self._xml_text(item, "title")
            link = self._xml_text(item, "link") or self._xml_attr(item, "link", "href")
            content = self._xml_text(item, "description") or self._xml_text(item, "summary") or self._xml_text(item, "content")
            content = f"{title}\n{self._strip_html(content)}".strip()
            if keywords and not any(keyword.casefold() in content.casefold() for keyword in keywords):
                continue
            published = self._xml_text(item, "pubDate") or self._xml_text(item, "published") or self._xml_text(item, "updated")
            values.append(self._raw(source, link, title, content, published, {"keywords": keywords}))
            if len(values) >= limit:
                break
        return self._dedupe(values)

    def _raw(self, source: str, url: Any, title: Any, content: Any, published_at: Any, metadata: dict[str, Any]) -> dict[str, Any]:
        clean_content = self._strip_html(str(content or ""))
        source_url = str(url or f"https://{SOURCE_DOMAINS[source]}")
        source_domain = urlparse(source_url).netloc or SOURCE_DOMAINS[source]
        return {
            "source_platform": source,
            "source_name": SOURCE_NAMES[source],
            "source_domain": source_domain,
            "source_url": source_url,
            "title": self._strip_html(str(title or "")),
            "content": clean_content,
            "published_at": published_at,
            "crawled_at": self._now(),
            "content_hash": hashlib.sha256(clean_content.encode()).hexdigest(),
            "metadata": metadata,
        }

    @staticmethod
    def _round_robin(values: dict[str, list[dict[str, Any]]], limit: int) -> list[dict[str, Any]]:
        queues = [deque(items) for _, items in sorted(values.items()) if items]
        output: list[dict[str, Any]] = []
        while queues and len(output) < limit:
            remaining = []
            for queue in queues:
                if queue and len(output) < limit:
                    output.append(queue.popleft())
                if queue:
                    remaining.append(queue)
            queues = remaining
        return output

    @staticmethod
    def _dedupe(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
        seen: set[str] = set()
        output = []
        for item in records:
            key = str(item.get("source_url") or item.get("content_hash"))
            if key in seen or not str(item.get("content") or "").strip():
                continue
            seen.add(key)
            output.append(item)
        return output

    def _queries(self, payload: dict[str, Any], name: str) -> list[str]:
        values = payload.get(name) or payload.get("keywords") or []
        return [str(item).strip() for item in values if str(item).strip()]

    async def _delay(self, payload: dict[str, Any]) -> None:
        delay = float(payload.get("delay") or 0)
        if delay > 0:
            await asyncio.sleep(delay)

    def _validate_payload(self, payload: dict[str, Any]) -> list[str]:
        sources = list(dict.fromkeys(str(item).strip().lower() for item in payload.get("sources", [])))
        unknown = sorted(set(sources) - SUPPORTED_SOURCES)
        if unknown:
            raise ValueError(f"Unsupported evidence sources: {', '.join(unknown)}")
        if not sources:
            raise ValueError("Select at least one evidence source.")
        if not self._queries(payload, "keywords") and not any(self._queries(payload, key) for key in ("infoq_keywords", "github_queries", "stackoverflow_queries", "cnblogs_keywords", "juejin_keywords")):
            raise ValueError("Provide at least one evidence keyword or query.")
        return sources

    def _concurrency(self, payload: dict[str, Any]) -> int:
        return min(20, max(1, int(payload.get("llm_concurrency") or settings.evidence_llm_concurrency)))

    def _set_task(self, task_id: str, status: str, stage: str, progress: int, message: str) -> None:
        with self._lock:
            task = self.tasks[task_id]
            task.update({"status": status, "stage": stage, "progress": progress, "message": message, "updated_at": self._now()})

    def _log(self, task_id: str, level: str, message: str) -> None:
        with self._lock:
            self.tasks[task_id]["logs"].append({"id": f"log_{uuid4().hex[:12]}", "level": level, "message": message, "created_at": self._now()})

    @staticmethod
    def _write_jsonl(path: Path, items: list[dict[str, Any]]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8") as handle:
            for item in items:
                handle.write(json.dumps(item, ensure_ascii=False) + "\n")

    @staticmethod
    def _read_jsonl(path: Path) -> list[dict[str, Any]]:
        if not path.exists():
            return []
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]

    @staticmethod
    def _write_json(path: Path, value: dict[str, Any]) -> None:
        temporary = path.with_suffix(path.suffix + ".tmp")
        temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
        temporary.replace(path)

    @staticmethod
    def _strip_html(value: str) -> str:
        return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", value))).strip()

    @staticmethod
    def _excerpt(value: str) -> str:
        return value.strip().replace("\x00", "")[:200]

    @staticmethod
    def _xml_text(item: ET.Element, name: str) -> str:
        node = item.find(name)
        if node is None:
            node = item.find(f"{{http://www.w3.org/2005/Atom}}{name}")
        return "" if node is None or node.text is None else node.text.strip()

    @staticmethod
    def _xml_attr(item: ET.Element, name: str, attribute: str) -> str:
        node = item.find(name)
        if node is None:
            node = item.find(f"{{http://www.w3.org/2005/Atom}}{name}")
        return "" if node is None else str(node.attrib.get(attribute) or "")

    @staticmethod
    def _unix_date(value: Any) -> str | None:
        try:
            return datetime.fromtimestamp(int(value), timezone.utc).isoformat()
        except (TypeError, ValueError, OSError):
            return None

    @staticmethod
    def _date(value: Any) -> str | None:
        if not value:
            return None
        text = str(value)
        match = re.search(r"\d{4}-\d{2}-\d{2}", text)
        if match:
            return match.group(0)
        try:
            from email.utils import parsedate_to_datetime
            return parsedate_to_datetime(text).date().isoformat()
        except (TypeError, ValueError, OverflowError):
            return None

    @staticmethod
    def _display(path: Path) -> str:
        try:
            return str(path.relative_to(Path(__file__).resolve().parents[4]))
        except ValueError:
            return str(path)

    @staticmethod
    def _now() -> str:
        return datetime.now(timezone.utc).isoformat()


external_evidence_service = ExternalEvidenceService()

__all__ = ["ExternalEvidenceService", "external_evidence_service"]
