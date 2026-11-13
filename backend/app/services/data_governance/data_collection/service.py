import json
import logging
import os
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4


logger = logging.getLogger(__name__)

from app.core.config import settings
from app.db.session import SessionLocal
from app.repositories.data_governance.governance_storage import (
    GovernanceStorageRepository,
)
from app.services.data_governance.service import data_governance_service
from app.services.data_governance.data_collection.normalizers.normalize_ncss_jobs_with_spark import (
    read_spark_api_password,
)
from app.services.data_governance.data_collection.parallel_normalization import (
    MAX_LLM_CONCURRENCY,
    normalize_source_files,
)
from app.services.data_governance.governed_jd_projection import (
    NORMALIZED_JD_DB_FIELDS,
    to_normalized_jd_db_record,
)
from app.services.data_governance.skill_catalog_sync import (
    SkillCatalogSyncService,
    load_governed_records,
)

from app.services.data_governance.storage_receipt import record_storage_outcome, verify_storage


DEFAULT_USER_AGENT = (
    "JobGraphKGResearchBot/0.1 "
    "(educational research; contact: configure-before-production)"
)

OCR_CAPABLE_SOURCES = {"huawei", "zte", "lenovo", "sf", "catl", "byd"}
OCR_SOURCE_URL_BY_KEY = {
    "huawei": "https://career.huawei.com/cn/social-recruitment-job-list?keyWord=",
    "zte": "https://app.mokahr.com/social-recruitment/zte/47588",
    "lenovo": "https://talent.lenovo.com.cn/position?projectType=1",
    "sf": "https://crs-pub.sf-express.com/recruitcenter/?role=3",
    "catl": "https://talent.catl.com/social-recruitment/catlhr/98098",
    "byd": "https://job.byd.com/portal/mobile/social-position-list",
}

SOURCE_METADATA_BY_KEY: dict[str, dict[str, str]] = {
    "ncss": {
        "source_name": "国家大学生就业服务平台",
        "source_domain": "job.ncss.cn",
        "source_mode": "static",
        "source_layer": "platform",
    },
    "alibaba": {
        "source_name": "阿里巴巴集团",
        "source_domain": "talent-holding.alibaba.com",
        "source_mode": "static",
        "source_layer": "leading_company",
    },
    "baidu": {
        "source_name": "百度",
        "source_domain": "talent.baidu.com",
        "source_mode": "static",
        "source_layer": "leading_company",
    },
    "bytedance": {
        "source_name": "字节跳动",
        "source_domain": "jobs.bytedance.com",
        "source_mode": "static",
        "source_layer": "leading_company",
    },
    "dji": {
        "source_name": "大疆创新",
        "source_domain": "we.dji.com",
        "source_mode": "static",
        "source_layer": "leading_company",
    },
    "oppo": {
        "source_name": "OPPO",
        "source_domain": "career.oppo.com",
        "source_mode": "static",
        "source_layer": "leading_company",
    },
    "bilibili": {
        "source_name": "哔哩哔哩",
        "source_domain": "jobs.bilibili.com",
        "source_mode": "static",
        "source_layer": "leading_company",
    },
    "vivo": {
        "source_name": "vivo",
        "source_domain": "hr.vivo.com",
        "source_mode": "static",
        "source_layer": "leading_company",
    },
    "didi": {
        "source_name": "滴滴",
        "source_domain": "talent.didiglobal.com",
        "source_mode": "static",
        "source_layer": "leading_company",
    },
    "ctrip": {
        "source_name": "携程集团",
        "source_domain": "job.ctrip.com",
        "source_mode": "static",
        "source_layer": "leading_company",
    },
    "huawei": {
        "source_name": "华为",
        "source_domain": "career.huawei.com",
        "source_mode": "static",
        "source_layer": "leading_company",
    },
    "jingdong": {
        "source_name": "京东",
        "source_domain": "zhaopin.jd.com",
        "source_mode": "static",
        "source_layer": "leading_company",
    },
    "kuaishou": {
        "source_name": "快手",
        "source_domain": "zhaopin.kuaishou.cn",
        "source_mode": "static",
        "source_layer": "leading_company",
    },
    "meituan": {
        "source_name": "美团",
        "source_domain": "zhaopin.meituan.com",
        "source_mode": "static",
        "source_layer": "leading_company",
    },
    "netease": {
        "source_name": "网易",
        "source_domain": "hr.163.com",
        "source_mode": "static",
        "source_layer": "leading_company",
    },
    "tencent": {
        "source_name": "腾讯",
        "source_domain": "careers.tencent.com",
        "source_mode": "static",
        "source_layer": "leading_company",
    },
    "xiaomi": {
        "source_name": "小米",
        "source_domain": "hr.xiaomi.com",
        "source_mode": "static",
        "source_layer": "leading_company",
    },
    "deepseek": {
        "source_name": "DeepSeek",
        "source_domain": "talent.deepseek.com",
        "source_mode": "static",
        "source_layer": "leading_company",
    },
    "unitree": {
        "source_name": "宇树科技",
        "source_domain": "www.unitree.com",
        "source_mode": "static",
        "source_layer": "leading_company",
    },
    "catl": {
        "source_name": "宁德时代",
        "source_domain": "talent.catl.com",
        "source_mode": "static",
        "source_layer": "leading_company",
    },
    "byd": {
        "source_name": "比亚迪",
        "source_domain": "job.byd.com",
        "source_mode": "static",
        "source_layer": "leading_company",
    },
    "sf": {
        "source_name": "顺丰",
        "source_domain": "hr.sf-express.com",
        "source_mode": "static",
        "source_layer": "leading_company",
    },
    "lenovo": {
        "source_name": "联想",
        "source_domain": "talent.lenovo.com.cn",
        "source_mode": "static",
        "source_layer": "leading_company",
    },
    "zte": {
        "source_name": "中兴通讯",
        "source_domain": "app.mokahr.com",
        "source_mode": "static",
        "source_layer": "leading_company",
    },
    "moonshot": {
        "source_name": "月之暗面",
        "source_domain": "app.mokahr.com",
        "source_mode": "static",
        "source_layer": "leading_company",
    },
    "iflytek": {
        "source_name": "科大讯飞",
        "source_domain": "iflytek.zhiye.com",
        "source_mode": "static",
        "source_layer": "leading_company",
    },
    "inspur": {
        "source_name": "浪潮",
        "source_domain": "inspur.hcmcloud.cn",
        "source_mode": "static",
        "source_layer": "leading_company",
    },
    "mihoyo": {
        "source_name": "米哈游",
        "source_domain": "jobs.mihoyo.com",
        "source_mode": "static",
        "source_layer": "leading_company",
    },
    "cambricon": {
        "source_name": "寒武纪",
        "source_domain": "app.mokahr.com",
        "source_mode": "static",
        "source_layer": "leading_company",
    },
    "sensetime": {
        "source_name": "商汤科技",
        "source_domain": "hr.sensetime.com",
        "source_mode": "static",
        "source_layer": "leading_company",
    },
    "hikvision": {
        "source_name": "海康威视",
        "source_domain": "talent.hikvision.com",
        "source_mode": "static",
        "source_layer": "leading_company",
    },
    "minimax": {"source_name": "MiniMax", "source_domain": "vrfi1sk8a0.jobs.feishu.cn", "source_mode": "static", "source_layer": "leading_company"},
    "zhipu": {"source_name": "智谱AI", "source_domain": "zhipu-ai.jobs.feishu.cn", "source_mode": "static", "source_layer": "leading_company"},
    "hypergryph": {"source_name": "鹰角网络", "source_domain": "jobs.hypergryph.com", "source_mode": "static", "source_layer": "leading_company"},
    "pwrd": {"source_name": "完美世界", "source_domain": "app.mokahr.com", "source_mode": "static", "source_layer": "leading_company"},
    "lilith": {"source_name": "莉莉丝游戏", "source_domain": "lilithgames.jobs.feishu.cn", "source_mode": "static", "source_layer": "leading_company"},
    "shengqu": {"source_name": "盛趣游戏", "source_domain": "app.mokahr.com", "source_mode": "static", "source_layer": "leading_company"},
    "papegames": {"source_name": "叠纸游戏", "source_domain": "career.papegames.com", "source_mode": "static", "source_layer": "leading_company"},
    "yostar": {"source_name": "悠星网络", "source_domain": "app.mokahr.com", "source_mode": "static", "source_layer": "leading_company"},
    "kurogame": {"source_name": "库洛游戏", "source_domain": "kurogame.jobs.feishu.cn", "source_mode": "static", "source_layer": "leading_company"},
    "xiaohongshu": {"source_name": "小红书", "source_domain": "job.xiaohongshu.com", "source_mode": "static", "source_layer": "leading_company"},
    "antgroup": {"source_name": "蚂蚁集团", "source_domain": "talent.antgroup.com", "source_mode": "static", "source_layer": "leading_company"},
    "honor": {"source_name": "荣耀", "source_domain": "career.honor.com", "source_mode": "static", "source_layer": "leading_company"},
    "h3c": {"source_name": "新华三", "source_domain": "career.h3c.com", "source_mode": "static", "source_layer": "leading_company"},
    "smic": {"source_name": "中芯国际", "source_domain": "smics.zhiye.com", "source_mode": "static", "source_layer": "leading_company"},
    "gbits": {"source_name": "吉比特", "source_domain": "hr.g-bits.com", "source_mode": "static", "source_layer": "leading_company"},
    "chinatelecom": {"source_name": "中国电信", "source_domain": "job.chinatelecom.com.cn", "source_mode": "static", "source_layer": "leading_company"},
    "chinamobile": {"source_name": "中国移动", "source_domain": "job.10086.cn", "source_mode": "static", "source_layer": "leading_company"},
    "icbc": {"source_name": "中国工商银行", "source_domain": "job.icbc.com.cn", "source_mode": "static", "source_layer": "leading_company"},
    "bankcomm": {"source_name": "交通银行", "source_domain": "job.bankcomm.com", "source_mode": "static", "source_layer": "leading_company"},
    "ccb": {"source_name": "中国建设银行", "source_domain": "job2.ccb.com", "source_mode": "static", "source_layer": "leading_company"},
    "amap": {"source_name": "高德地图", "source_domain": "talent.amap.com", "source_mode": "static", "source_layer": "leading_company"},
    "haier": {"source_name": "海尔", "source_domain": "maker.haier.net", "source_mode": "static", "source_layer": "leading_company"},
}


@dataclass(frozen=True)
class SourceCrawler:
    script: Path
    runner: str = "python"


class LlmUpdateService:
    def __init__(self) -> None:
        self.tasks: dict[str, dict[str, Any]] = {}
        self._lock = threading.Lock()
        self.service_root = Path(__file__).resolve().parent
        self.repo_root = Path(__file__).resolve().parents[5]
        self.data_dir = self.repo_root / "Data"
        self.source_crawlers = self._build_source_crawlers()
        self.normalize_script = (
            self.service_root / "normalizers" / "normalize_ncss_jobs_with_spark.py"
        )

    def create_task(self, payload: dict[str, Any]) -> dict[str, Any]:
        # Keep provider endpoint, model and credential from the same server config.
        # Browser defaults must not redirect a server credential to another host.
        payload = dict(payload)
        if settings.llm_provider == "deepseek":
            payload.update(model=settings.resume_llm_model, base_url=settings.resume_llm_base_url)
            payload["max_tokens"] = min(int(payload.get("max_tokens", 6000)), 8192)
        else:
            payload.update(model=settings.spark_model, base_url=settings.spark_api_base_url)
        task_id = self._new_id("llm_update")
        now = self._now()
        task_dir = self._prepare_task_workspace(task_id)

        sources = self._requested_sources(payload)
        per_source_limit = int(payload.get("per_source_limit") or payload.get("crawl_limit") or 10)
        raw_outputs = {
            source: self._resolve_task_output_path(
                payload.get("raw_output_path") if len(sources) == 1 else None,
                task_dir=task_dir,
                default_relative=Path("raw") / f"{source}_raw_jobs.txt",
            )
            for source in sources
        }
        normalized_outputs = {
            source: self._resolve_task_output_path(
                None,
                task_dir=task_dir,
                default_relative=Path("normalized") / f"{source}_normalized_jds.json",
            )
            for source in sources
        }
        normalization_failed_outputs = {
            source: self._resolve_task_output_path(
                None,
                task_dir=task_dir,
                default_relative=Path("failed") / f"{source}_normalization_failed_jds.jsonl",
            )
            for source in sources
        }
        retry_normalized_outputs = {
            source: self._resolve_task_output_path(
                None,
                task_dir=task_dir,
                default_relative=Path("retry") / f"{source}_retry_normalized_jds.json",
            )
            for source in sources
        }
        retry_failed_outputs = {
            source: self._resolve_task_output_path(
                None,
                task_dir=task_dir,
                default_relative=Path("failed") / f"{source}_retry_failed_jds.jsonl",
            )
            for source in sources
        }
        merged_normalized_output = self._resolve_task_output_path(
            payload.get("normalized_output_path"),
            task_dir=task_dir,
            default_relative=Path("normalized") / "normalized_jds.json",
        )
        raw_display_path = raw_outputs[sources[0]] if len(sources) == 1 else task_dir / "raw"
        task = {
            "task_id": task_id,
            "id": task_id,
            "type": "llm_update",
            "status": "pending",
            "stage": "queued",
            "progress": 0,
            "message": "LLM update task queued.",
            "request": {
                **payload,
                "sources": sources,
                "per_source_limit": per_source_limit,
                "task_dir": self._display_path(task_dir),
                "raw_output_path": self._display_path(raw_display_path),
                "raw_output_paths": [self._display_path(path) for path in raw_outputs.values()],
                "normalized_output_path": self._display_path(merged_normalized_output),
                "normalized_output_paths": [
                    self._display_path(path) for path in normalized_outputs.values()
                ],
                "normalization_failed_paths": [
                    self._display_path(path) for path in normalization_failed_outputs.values()
                ],
                "retry_normalized_output_paths": [
                    self._display_path(path) for path in retry_normalized_outputs.values()
                ],
                "retry_failed_paths": [
                    self._display_path(path) for path in retry_failed_outputs.values()
                ],
            },
            "result": {},
            "logs": [],
            "error": None,
            "created_at": now,
            "updated_at": now,
        }
        with self._lock:
            self.tasks[task_id] = task

        thread = threading.Thread(
            target=self._run_task,
            args=(
                task_id,
                payload,
                task_dir,
                sources,
                per_source_limit,
                raw_outputs,
                normalized_outputs,
                normalization_failed_outputs,
                retry_normalized_outputs,
                retry_failed_outputs,
                merged_normalized_output,
            ),
            daemon=True,
        )
        thread.start()
        return self.get_task(task_id)

    def get_task(self, task_id: str) -> dict[str, Any]:
        with self._lock:
            if task_id not in self.tasks:
                raise KeyError(f"LLM update task {task_id} does not exist.")
            task = self.tasks[task_id]
            return {
                **task,
                "logs": list(task["logs"]),
                "request": dict(task["request"]),
                "result": dict(task["result"]),
            }

    def _run_task(
        self,
        task_id: str,
        payload: dict[str, Any],
        task_dir: Path,
        sources: list[str],
        per_source_limit: int,
        raw_outputs: dict[str, Path],
        normalized_outputs: dict[str, Path],
        normalization_failed_outputs: dict[str, Path],
        retry_normalized_outputs: dict[str, Path],
        retry_failed_outputs: dict[str, Path],
        merged_normalized_output: Path,
    ) -> None:
        try:
            self._ensure_ready(payload, sources)

            crawl_sources: list[str] = []
            source_errors: dict[str, str] = {}

            self._set_task(
                task_id,
                "running",
                "crawling",
                8,
                f"Crawling {len(sources)} JD sources in parallel; each source remains serial.",
            )
            crawl_sources, source_errors = self._crawl_sources_parallel(
                task_id=task_id,
                payload=payload,
                sources=sources,
                per_source_limit=per_source_limit,
                raw_outputs=raw_outputs,
            )

            if not crawl_sources:
                raise RuntimeError(
                    "No selected JD sources produced raw records. "
                    + "; ".join(f"{source}: {error}" for source, error in source_errors.items())
                )

            self._set_task(
                task_id,
                "running",
                "normalizing",
                42,
                f"Collection barrier reached; normalizing all JD records with global concurrency {MAX_LLM_CONCURRENCY}.",
            )
            normalization_counts = normalize_source_files(
                inputs={source: raw_outputs[source] for source in crawl_sources},
                outputs={source: normalized_outputs[source] for source in crawl_sources},
                failed_outputs={
                    source: normalization_failed_outputs[source] for source in crawl_sources
                },
                payload={**payload, "llm_concurrency": MAX_LLM_CONCURRENCY},
                progress_callback=lambda completed, total, source, succeeded: self._normalization_progress(
                    task_id, completed, total, source, succeeded, 42, 72
                ),
            )
            normalized_sources = [
                source for source in crawl_sources if normalization_counts.get(source, 0) > 0
            ]
            for source in crawl_sources:
                if source not in normalized_sources:
                    source_errors[source] = "JD normalization produced no usable records."

            retry_sources: list[str] = []
            normalization_failed_counts: dict[str, int] = {}
            retry_inputs: dict[str, Path] = {}
            for source in crawl_sources:
                failed_count = self._count_jsonl_records(normalization_failed_outputs[source])
                if failed_count <= 0:
                    continue
                normalization_failed_counts[source] = failed_count
                retry_inputs[source] = normalization_failed_outputs[source]

            if retry_inputs:
                self._set_task(
                    task_id,
                    "running",
                    "retrying_normalization",
                    72,
                    f"Retrying {sum(normalization_failed_counts.values())} failed JD items with global concurrency {MAX_LLM_CONCURRENCY}.",
                )
                retry_payload = self._payload_for_retry(payload, 0)
                retry_payload["normalize_limit"] = 0
                retry_counts = normalize_source_files(
                    inputs=retry_inputs,
                    outputs={source: retry_normalized_outputs[source] for source in retry_inputs},
                    failed_outputs={source: retry_failed_outputs[source] for source in retry_inputs},
                    payload={**retry_payload, "llm_concurrency": MAX_LLM_CONCURRENCY},
                    input_format="failed_jsonl",
                    progress_callback=lambda completed, total, source, succeeded: self._normalization_progress(
                        task_id, completed, total, source, succeeded, 72, 77
                    ),
                )
                retry_sources = [
                    source for source, count in retry_counts.items() if count > 0
                ]
                for source in retry_sources:
                    source_errors.pop(source, None)

            if not normalized_sources and not retry_sources:
                raise RuntimeError(
                    "No selected JD sources produced normalized records after retry. "
                    + "; ".join(f"{source}: {error}" for source, error in source_errors.items())
                )
            successful_sources = [
                source for source in sources if source in normalized_sources or source in retry_sources
            ]

            self._set_task(
                task_id,
                "running",
                "merging",
                78,
                "Merging normalized JD records from all selected sources.",
            )
            merge_result = self._merge_normalized_outputs(
                sources=normalized_sources,
                normalized_outputs=normalized_outputs,
                retry_sources=retry_sources,
                retry_normalized_outputs=retry_normalized_outputs,
                merged_output=merged_normalized_output,
                model=str(payload.get("model") or os.getenv("SPARK_MODEL", "xsparkx2")),
            )

            self._set_task(
                task_id,
                "running",
                "governing",
                82,
                "Running data cleaning, duplicate detection and freshness scoring.",
            )
            governance_result = data_governance_service.govern_normalized_file(
                normalized_path=merged_normalized_output,
                task_dir=task_dir,
                source_task_id=task_id,
            )
            governed_records_output = self._write_governed_records_output(
                task_dir=task_dir,
                source_counts=merge_result["source_counts"],
                source_count=len(successful_sources),
                per_source_limit=per_source_limit,
            )

            result_payload = {
                "raw_output_path": self._display_path(raw_outputs[sources[0]] if len(sources) == 1 else task_dir / "raw"),
                "raw_output_paths": [self._display_path(raw_outputs[source]) for source in sources],
                "normalized_output_path": self._display_path(merged_normalized_output),
                "normalized_output_paths": [
                    self._display_path(normalized_outputs[source]) for source in sources
                ],
                "normalization_failed_paths": [
                    self._display_path(normalization_failed_outputs[source]) for source in sources
                ],
                "retry_normalized_output_paths": [
                    self._display_path(retry_normalized_outputs[source]) for source in retry_sources
                ],
                "retry_failed_paths": [
                    self._display_path(retry_failed_outputs[source]) for source in sources
                ],
                "normalization_failed_count": sum(
                    self._count_jsonl_records(normalization_failed_outputs[source])
                    for source in sources
                ),
                "retry_record_count": merge_result["retry_record_count"],
                "retry_failed_count": sum(
                    self._count_jsonl_records(retry_failed_outputs[source])
                    for source in sources
                ),
                "normalization_failed_counts": normalization_failed_counts,
                "retry_failed_counts": {
                    source: count
                    for source in sources
                    if (count := self._count_jsonl_records(retry_failed_outputs[source])) > 0
                },
                "source_counts": merge_result["source_counts"],
                "source_count": len(successful_sources),
                "requested_source_count": len(sources),
                "source_errors": source_errors,
                "per_source_limit": per_source_limit,
                "target_record_count": len(successful_sources) * per_source_limit,
                "llm_concurrency": MAX_LLM_CONCURRENCY,
                "governed_records_output_path": self._display_path(governed_records_output),
                "task_dir": self._display_path(task_dir),
                "persist_to_db": bool(payload.get("persist_to_db", True)),
                "persisted_count": 0,
                **governance_result,
            }
            self._set_result(task_id, result_payload)
            if bool(payload.get("persist_to_db", True)):
                self._set_task(
                    task_id,
                    "running",
                    "persisting",
                    96,
                    "Persisting governed JD records into PostgreSQL.",
                )
            try:
                storage_result = self._persist_task_result(
                    task_id,
                    payload,
                    governed_records_output,
                    task_dir / "governed" / "_internal_governed_records.json",
                )
            except Exception:
                record_storage_outcome(task_dir, result_payload, {"status": "failed"})
                self._set_result(task_id, result_payload)
                raise
            if storage_result:
                result_payload["storage_result"] = storage_result
                result_payload["persisted_count"] = int(
                    storage_result.get("normalized_jd_count") or 0
                )
            record_storage_outcome(task_dir, result_payload, storage_result)
            self._set_result(task_id, result_payload)
            if bool(payload.get("sync_skill_catalog", True)):
                self._set_task(
                    task_id,
                    "running",
                    "syncing_skill_catalog",
                    99,
                    "Synchronizing governed skill observations to the business skill catalogue.",
                )
                try:
                    with SessionLocal() as session:
                        skill_sync = SkillCatalogSyncService(session).sync_records(
                            source_task_id=task_id,
                            records=load_governed_records(governed_records_output),
                        )
                except Exception as exc:  # Preserve the completed collection artifacts.
                    skill_sync = {"status": "failed", "error": str(exc)}
                    self._log(task_id, "warning", f"Skill catalogue synchronization failed: {exc}")
                result_payload["skill_sync"] = skill_sync
                self._set_result(task_id, result_payload)
            self._set_task(task_id, "success", "completed", 100, "LLM data update completed.")
        except Exception as exc:
            self._set_task(task_id, "failed", "failed", 100, "LLM data update failed.")
            with self._lock:
                self.tasks[task_id]["error"] = str(exc)
            self._log(task_id, "error", str(exc))

    def _ensure_ready(self, payload: dict[str, Any], sources: list[str]) -> None:
        missing_scripts = [
            f"{source}: {self.source_crawlers[source].script}"
            for source in sources
            if not self.source_crawlers[source].script.exists()
        ]
        if missing_scripts:
            raise FileNotFoundError(
                "JD crawler script not found for selected sources: "
                + "; ".join(missing_scripts)
            )
        if not self.normalize_script.exists():
            raise FileNotFoundError(f"Normalizer script not found: {self.normalize_script}")
        has_source = (
            self._clean_list(payload.get("keywords"))
            or self._clean_list(payload.get("detail_urls"))
            or self._clean_list(payload.get("discover_from"))
            or str(payload.get("detail_urls_file") or "").strip()
        )
        if not has_source:
            raise ValueError("Provide at least one keyword, detail URL, detail URL file, or discover-from URL.")
        if not read_spark_api_password():
            raise ValueError("Missing SPARK_API_PASSWORD in backend environment.")

    def _crawl_sources_parallel(
        self,
        *,
        task_id: str,
        payload: dict[str, Any],
        sources: list[str],
        per_source_limit: int,
        raw_outputs: dict[str, Path],
    ) -> tuple[list[str], dict[str, str]]:
        """Run one serial crawler per source, while sources execute in parallel."""

        completed_sources: set[str] = set()
        source_errors: dict[str, str] = {}
        with ThreadPoolExecutor(
            max_workers=max(1, len(sources)), thread_name_prefix="jd-crawler"
        ) as executor:
            futures = {}
            for source in sources:
                source_payload = self._payload_for_source(payload, source, per_source_limit)
                command = self._build_crawl_command(source, source_payload, raw_outputs[source])
                futures[
                    executor.submit(self._run_command, task_id, f"crawl:{source}", command)
                ] = source

            for completed, future in enumerate(as_completed(futures), start=1):
                source = futures[future]
                try:
                    future.result()
                    completed_sources.add(source)
                    self._log(
                        task_id,
                        "info",
                        f"[{completed}/{len(sources)}] {source} collection completed; raw data checkpoint is ready.",
                    )
                except Exception as exc:  # noqa: BLE001 - isolate source crawler failures.
                    source_errors[source] = str(exc)
                    self._log(task_id, "warning", f"Skipped {source}: {exc}")
                progress = 8 + int(32 * completed / max(len(sources), 1))
                self._set_task(
                    task_id,
                    "running",
                    "crawling",
                    progress,
                    f"Completed {completed}/{len(sources)} JD source crawlers.",
                )

        return [source for source in sources if source in completed_sources], source_errors

    def _normalization_progress(
        self,
        task_id: str,
        completed: int,
        total: int,
        source: str,
        succeeded: bool,
        progress_start: int,
        progress_end: int,
    ) -> None:
        progress = progress_start + int(
            (progress_end - progress_start) * completed / max(total, 1)
        )
        self._set_task(
            task_id,
            "running",
            "normalizing",
            progress,
            f"Normalized {completed}/{total} JD records; latest source {source} "
            f"{'succeeded' if succeeded else 'entered retry queue'}.",
        )

    def _build_crawl_command(
        self,
        source: str,
        payload: dict[str, Any],
        raw_output: Path,
    ) -> list[str]:
        crawler = self.source_crawlers[source]
        if crawler.runner == "node":
            command = [str(os.getenv("NODE_BINARY") or "node"), str(crawler.script)]
        else:
            command = [sys.executable, "-u", str(crawler.script)]
        for keyword in self._clean_list(payload.get("keywords")):
            command += ["--keyword", keyword]
        for detail_url in self._clean_list(payload.get("detail_urls")):
            command += ["--detail-url", detail_url]
        for discover_url in self._clean_list(payload.get("discover_from")):
            command += ["--discover-from", discover_url]
        detail_urls_file = str(payload.get("detail_urls_file") or "").strip()
        if detail_urls_file:
            command += ["--detail-urls-file", detail_urls_file]
        command += [
            "--pages",
            str(payload.get("pages", 1)),
            "--page-size",
            str(payload.get("page_size", 10)),
            "--limit",
            str(payload.get("crawl_limit", 30)),
            "--delay",
            str(payload.get("crawl_delay", 3.0)),
            "--jitter",
            str(payload.get("crawl_jitter", 1.5)),
            "--output",
            str(raw_output),
            "--user-agent",
            str(payload.get("user_agent") or DEFAULT_USER_AGENT),
        ]
        if payload.get("strict_robots"):
            command.append("--strict-robots")
        allow_ocr = source in OCR_CAPABLE_SOURCES
        if allow_ocr and payload.get("enable_ocr"):
            command.append("--enable-ocr")
            for image_path in self._clean_list(payload.get("ocr_images")):
                command += ["--ocr-image", image_path]
            ocr_image_dir = str(payload.get("ocr_image_dir") or "").strip()
            if ocr_image_dir:
                command += ["--ocr-image-dir", ocr_image_dir]
            ocr_screenshot_url = str(payload.get("ocr_screenshot_url") or "").strip()
            if ocr_screenshot_url:
                command += ["--ocr-screenshot-url", ocr_screenshot_url]
        return command

    def _build_normalize_command(
        self,
        payload: dict[str, Any],
        raw_output: Path,
        normalized_output: Path,
        failed_output: Path | None = None,
        input_format: str = "raw_blocks",
    ) -> list[str]:
        command = [
            sys.executable,
            "-u",
            str(self.normalize_script),
            "--input",
            str(raw_output),
            "--output",
            str(normalized_output),
            "--input-format",
            input_format,
            "--model",
            str(payload.get("model") or os.getenv("SPARK_MODEL", "xsparkx2")),
            "--base-url",
            str(payload.get("base_url") or os.getenv("SPARK_API_BASE_URL", "https://maas-api.cn-huabei-1.xf-yun.com/v2")),
            "--limit",
            str(payload.get("normalize_limit", 5)),
            "--delay",
            str(payload.get("normalize_delay", 0.5)),
            "--timeout",
            str(payload.get("timeout", 90)),
            "--max-retries",
            str(payload.get("max_retries", 2)),
            "--max-tokens",
            str(payload.get("max_tokens", 6000)),
        ]
        if failed_output is not None:
            command += ["--failed-output", str(failed_output)]
        return command

    def _run_command(self, task_id: str, stage: str, command: list[str]) -> None:
        self._log(task_id, "info", f"{stage} command: {self._format_command(command)}")
        env = os.environ.copy()
        env["PYTHONUNBUFFERED"] = "1"
        process = subprocess.Popen(
            command,
            cwd=self.repo_root,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
        )

        threads = [
            threading.Thread(
                target=self._stream_pipe,
                args=(task_id, process.stdout, "info"),
                daemon=True,
            ),
            threading.Thread(
                target=self._stream_pipe,
                args=(task_id, process.stderr, "warning"),
                daemon=True,
            ),
        ]
        for thread in threads:
            thread.start()
        return_code = process.wait()
        for thread in threads:
            thread.join(timeout=1)

        if return_code == 2 and stage.startswith("crawl:"):
            try:
                output_index = command.index("--output") + 1
                output_text = Path(command[output_index]).read_text(encoding="utf-8")
            except (ValueError, IndexError, OSError):
                output_text = ""
            if not ('"record_type"' in output_text and '"crawl_issue"' in output_text):
                logger.info("task=%s %s completed with no keyword matches", task_id, stage)
                return
        if return_code != 0:
            raise RuntimeError(f"{stage} script failed with exit code {return_code}.")

    def _stream_pipe(self, task_id: str, pipe: Any, level: str) -> None:
        if pipe is None:
            return
        try:
            for line in pipe:
                message = line.strip()
                if message:
                    if message.startswith("[crawler-debug]"):
                        logger.info("task=%s %s", task_id, message.removeprefix("[crawler-debug]").strip())
                        continue
                    self._log(task_id, level, message[-4000:])
        finally:
            pipe.close()

    def _build_source_crawlers(self) -> dict[str, SourceCrawler]:
        enterprise_root = self.service_root / "crawlers" / "JD"
        candidates: dict[str, list[Path]] = {
            "ncss": [
                enterprise_root / "ncss" / "crawl_ncss_jobs.mjs",
                enterprise_root / "ncss" / "crawl_ncss_jobs.py",
            ],
            "bytedance": [
                enterprise_root / "bytedance" / "crawl_bytedance_jobs.mjs",
                enterprise_root / "bytedance" / "crawl_bytedance_jobs.py",
            ],
            "dji": [enterprise_root / "dji" / "crawl_dji_jobs.mjs"],
            "oppo": [enterprise_root / "oppo" / "crawl_oppo_jobs.mjs"],
            "bilibili": [
                enterprise_root / "bilibili" / "crawl_bilibili_jobs.mjs"
            ],
            "vivo": [enterprise_root / "vivo" / "crawl_vivo_jobs.mjs"],
            "didi": [enterprise_root / "didi" / "crawl_didi_jobs.mjs"],
            "ctrip": [enterprise_root / "ctrip" / "crawl_ctrip_jobs.mjs"],
            "tencent": [
                enterprise_root / "tencent" / "crawl_tencent_jobs.mjs",
                enterprise_root / "tencent" / "crawl_tencent_jobs.py",
            ],
            "jingdong": [
                enterprise_root / "jingdong" / "crawl_jingdong_jobs.py",
                enterprise_root / "jingdong" / "crawl_jd_jobs.py",
                enterprise_root / "jingdong" / "crawl_jingdong_jobs.mjs",
            ],
            "baidu": [
                enterprise_root / "baidu" / "crawl_baidu_jobs.py",
                enterprise_root / "baidu" / "crawl_baidu_jobs.mjs",
            ],
            "meituan": [
                enterprise_root / "meituan" / "crawl_meituan_jobs.py",
                enterprise_root / "meituan" / "crawl_meituan_jobs.mjs",
            ],
            "xiaomi": [
                enterprise_root / "xiaomi" / "crawl_xiaomi_jobs.mjs",
                enterprise_root / "xiaomi" / "crawl_xiaomi_jobs.py",
            ],
            "alibaba": [
                enterprise_root / "alibaba" / "crawl_alibaba_jobs.mjs",
                enterprise_root / "alibaba" / "crawl_alibaba_jobs.py",
            ],
            "netease": [
                enterprise_root / "netease" / "crawl_netease_jobs.py",
                enterprise_root / "netease" / "crawl_netease_jobs.mjs",
            ],
            "kuaishou": [
                enterprise_root / "kuaishou" / "crawl_kuaishou_jobs.mjs",
                enterprise_root / "kuaishou" / "crawl_kuaishou_jobs.py",
            ],
            "huawei": [
                enterprise_root / "huawei" / "crawl_huawei_jobs.py",
            ],
            "deepseek": [enterprise_root / "deepseek" / "crawl_deepseek_jobs.mjs"],
            "unitree": [enterprise_root / "unitree" / "crawl_unitree_jobs.mjs"],
            "catl": [
                enterprise_root / "catl" / "crawl_catl_jobs.mjs",
                enterprise_root / "catl" / "crawl_catl_jobs.py",
            ],
            "byd": [
                enterprise_root / "byd" / "crawl_byd_jobs.mjs",
            ],
            "sf": [
                enterprise_root / "sf" / "crawl_sf_jobs.mjs",
                enterprise_root / "sf" / "crawl_sf_jobs.py",
            ],
            "lenovo": [
                enterprise_root / "lenovo" / "crawl_lenovo_jobs.mjs",
                enterprise_root / "lenovo" / "crawl_lenovo_jobs.py",
            ],
            "zte": [
                enterprise_root / "zte" / "crawl_zte_jobs.mjs",
                enterprise_root / "zte" / "crawl_zte_jobs.py",
            ],
            "moonshot": [enterprise_root / "moonshot" / "crawl_moonshot_jobs.mjs"],
            "iflytek": [enterprise_root / "iflytek" / "crawl_iflytek_jobs.mjs"],
            "inspur": [enterprise_root / "inspur" / "crawl_inspur_jobs.mjs"],
            "mihoyo": [enterprise_root / "mihoyo" / "crawl_mihoyo_jobs.mjs"],
            "cambricon": [enterprise_root / "cambricon" / "crawl_cambricon_jobs.mjs"],
            "sensetime": [enterprise_root / "sensetime" / "crawl_sensetime_jobs.mjs"],
            "hikvision": [enterprise_root / "hikvision" / "crawl_hikvision_jobs.mjs"],
            "minimax": [enterprise_root / "minimax" / "crawl_minimax_jobs.mjs"],
            "zhipu": [enterprise_root / "zhipu" / "crawl_zhipu_jobs.mjs"],
            "hypergryph": [enterprise_root / "hypergryph" / "crawl_hypergryph_jobs.mjs"],
            "pwrd": [enterprise_root / "pwrd" / "crawl_pwrd_jobs.mjs"],
            "lilith": [enterprise_root / "lilith" / "crawl_lilith_jobs.mjs"],
            "shengqu": [enterprise_root / "shengqu" / "crawl_shengqu_jobs.mjs"],
            "papegames": [enterprise_root / "papegames" / "crawl_papegames_jobs.mjs"],
            "yostar": [enterprise_root / "yostar" / "crawl_yostar_jobs.mjs"],
            "kurogame": [enterprise_root / "kurogame" / "crawl_kurogame_jobs.mjs"],
            "xiaohongshu": [enterprise_root / "xiaohongshu" / "crawl_xiaohongshu_jobs.mjs"],
            "antgroup": [enterprise_root / "antgroup" / "crawl_antgroup_jobs.mjs"],
            "honor": [enterprise_root / "honor" / "crawl_honor_jobs.mjs"],
            "h3c": [enterprise_root / "h3c" / "crawl_h3c_jobs.mjs"],
            "smic": [enterprise_root / "smic" / "crawl_smic_jobs.mjs"],
            "gbits": [enterprise_root / "gbits" / "crawl_gbits_jobs.mjs"],
            "chinatelecom": [enterprise_root / "chinatelecom" / "crawl_chinatelecom_jobs.mjs"],
            "chinamobile": [enterprise_root / "chinamobile" / "crawl_chinamobile_jobs.mjs"],
            "icbc": [enterprise_root / "icbc" / "crawl_icbc_jobs.mjs"],
            "bankcomm": [enterprise_root / "bankcomm" / "crawl_bankcomm_jobs.mjs"],
            "ccb": [enterprise_root / "ccb" / "crawl_ccb_jobs.mjs"],
            "amap": [enterprise_root / "amap" / "crawl_amap_jobs.mjs"],
            "haier": [enterprise_root / "haier" / "crawl_haier_jobs.mjs"],
        }
        crawlers: dict[str, SourceCrawler] = {}
        for source, paths in candidates.items():
            script = next((path for path in paths if path.exists()), paths[0])
            runner = "node" if script.suffix == ".mjs" else "python"
            crawlers[source] = SourceCrawler(script=script, runner=runner)
        return crawlers

    def _requested_sources(self, payload: dict[str, Any]) -> list[str]:
        requested = [source.lower() for source in self._clean_list(payload.get("sources"))]
        single_source = str(payload.get("source") or "").strip().lower()
        if not requested and single_source:
            requested = [single_source]
        if not requested:
            requested = ["ncss"]

        invalid = sorted({source for source in requested if source not in self.source_crawlers})
        if invalid:
            raise ValueError(f"Unsupported JD sources: {', '.join(invalid)}")

        deduped: list[str] = []
        for source in requested:
            if source not in deduped:
                deduped.append(source)
        return deduped

    def _payload_for_source(
        self,
        payload: dict[str, Any],
        source: str,
        per_source_limit: int,
    ) -> dict[str, Any]:
        source_payload = dict(payload)
        source_payload["source"] = source
        source_payload["crawl_limit"] = per_source_limit
        source_payload["normalize_limit"] = per_source_limit
        if source in OCR_CAPABLE_SOURCES and source_payload.get("enable_ocr"):
            source_payload["ocr_screenshot_url"] = OCR_SOURCE_URL_BY_KEY[source]
        else:
            source_payload["enable_ocr"] = False
            source_payload["ocr_images"] = []
            source_payload["ocr_image_dir"] = None
            source_payload["ocr_screenshot_url"] = None
        return source_payload

    def _payload_for_retry(self, payload: dict[str, Any], failed_count: int) -> dict[str, Any]:
        retry_payload = dict(payload)
        retry_payload["normalize_limit"] = failed_count
        retry_payload["normalize_delay"] = max(float(payload.get("normalize_delay", 0.5)), 1.0)
        retry_payload["timeout"] = max(int(payload.get("timeout", 90)), 120)
        retry_payload["max_retries"] = max(int(payload.get("max_retries", 2)), 4)
        return retry_payload

    def _merge_normalized_outputs(
        self,
        sources: list[str],
        normalized_outputs: dict[str, Path],
        retry_sources: list[str],
        retry_normalized_outputs: dict[str, Path],
        merged_output: Path,
        model: str,
    ) -> dict[str, Any]:
        records: list[dict[str, Any]] = []
        issues: list[Any] = []
        source_counts: dict[str, int] = {}
        retry_record_count = 0

        for source in sources:
            payload = self._read_json(normalized_outputs[source])
            source_records = [
                item for item in payload.get("records", []) if isinstance(item, dict)
            ]
            source_counts[source] = len(source_records)
            for record in source_records:
                self._apply_source_metadata(record, source)
                records.append(record)

            for issue in payload.get("issues", []):
                if isinstance(issue, dict):
                    issues.append({"source": source, **issue})
                else:
                    issues.append({"source": source, "message": str(issue)})

        for source in retry_sources:
            payload = self._read_json(retry_normalized_outputs[source])
            source_records = [
                item for item in payload.get("records", []) if isinstance(item, dict)
            ]
            retry_record_count += len(source_records)
            source_counts[source] = source_counts.get(source, 0) + len(source_records)
            for record in source_records:
                self._apply_source_metadata(record, source)
                record.setdefault("normalization_retry", True)
                records.append(record)

            for issue in payload.get("issues", []):
                if isinstance(issue, dict):
                    issues.append({"source": source, "retry": True, **issue})
                else:
                    issues.append({"source": source, "retry": True, "message": str(issue)})

        merged_payload = {
            "source": "multi_jd",
            "normalizer": "spark_x2",
            "model": model,
            "normalized_at": self._now(),
            "record_count": len(records),
            "retry_record_count": retry_record_count,
            "source_counts": source_counts,
            "records": records,
            "issues": issues,
        }
        merged_output.write_text(
            json.dumps(merged_payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        if not records:
            raise RuntimeError(f"No normalized JD records found after merging {len(sources)} sources.")
        return {
            "source_counts": source_counts,
            "record_count": len(records),
            "retry_record_count": retry_record_count,
        }

    def _apply_source_metadata(self, record: dict[str, Any], source: str) -> None:
        metadata = SOURCE_METADATA_BY_KEY.get(source)
        previous_source_name = record.get("source_name")
        previous_source_domain = record.get("source_domain")
        record["collection_source"] = source
        if not metadata:
            record["source_name"] = record.get("source_name") or source
            return

        source_name_changed = (
            bool(previous_source_name)
            and previous_source_name != metadata["source_name"]
        )
        source_domain_changed = (
            bool(previous_source_domain)
            and previous_source_domain != metadata["source_domain"]
        )
        if source_name_changed or source_domain_changed:
            model_payload = record.setdefault("raw_payload", {})
            if isinstance(model_payload, dict):
                model_payload.setdefault(
                    "model_source_metadata",
                    {
                        "source_name": previous_source_name,
                        "source_domain": previous_source_domain,
                    },
                )

        record["source_name"] = metadata["source_name"]
        record["source_domain"] = metadata["source_domain"]
        record["source_mode"] = metadata["source_mode"]
        record["source_layer"] = metadata["source_layer"]

    def _normalized_record_count(self, path: Path) -> int:
        if not path.exists():
            return 0
        try:
            payload = self._read_json(path)
        except Exception:  # noqa: BLE001 - status helper should not fail the task.
            return 0
        records = payload.get("records", [])
        return len(records) if isinstance(records, list) else 0

    def _count_jsonl_records(self, path: Path) -> int:
        if not path.exists():
            return 0
        try:
            return sum(1 for line in path.read_text(encoding="utf-8").splitlines() if line.strip())
        except OSError:
            return 0

    def _read_json(self, path: Path) -> dict[str, Any]:
        with path.open("r", encoding="utf-8") as file:
            payload = json.load(file)
        if not isinstance(payload, dict):
            raise ValueError(f"Expected JSON object in {path}.")
        return payload

    def _write_governed_records_output(
        self,
        task_dir: Path,
        source_counts: dict[str, int],
        source_count: int,
        per_source_limit: int,
    ) -> Path:
        internal_output = task_dir / "governed" / "_internal_governed_records.json"
        internal_payload = self._read_json(internal_output)
        records = internal_payload.get("records", [])
        if not isinstance(records, list):
            records = []
        db_records = [
            to_normalized_jd_db_record(record)
            for record in records
            if isinstance(record, dict)
        ]

        records_output = task_dir / "governed" / "governed_jd_records.json"
        records_output.write_text(
            json.dumps(
                {
                    "source": "multi_jd",
                    "target_table": "core.normalized_jds",
                    "generated_at": self._now(),
                    "record_count": len(db_records),
                    "source_count": source_count,
                    "per_source_limit": per_source_limit,
                    "target_record_count": source_count * per_source_limit,
                    "source_counts": source_counts,
                    "fields": NORMALIZED_JD_DB_FIELDS,
                    "records": db_records,
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        return records_output

    def _persist_task_result(
        self,
        task_id: str,
        payload: dict[str, Any],
        governed_records_output: Path,
        internal_governed_output: Path,
    ) -> dict[str, Any] | None:
        if bool(payload.get("persist_to_db", True)):
            return self._persist_governance_storage(
                task_id,
                governed_records_output,
                internal_governed_output,
            )
        self._log(
            task_id,
            "info",
            "PostgreSQL persistence skipped; governed JD files remain in Data.",
        )
        return {
            "enabled": False,
            "status": "skipped",
            "reason": "persist_to_db=false",
        }

    def _persist_governance_storage(
        self,
        task_id: str,
        governed_records_output: Path,
        internal_governed_output: Path,
    ) -> dict[str, Any] | None:
        if not settings.governance_storage_enabled:
            return None
        if not settings.governance_storage_database_url:
            message = "GOVERNANCE_STORAGE_ENABLED=true but GOVERNANCE_STORAGE_DATABASE_URL is empty."
            if settings.governance_storage_strict:
                raise RuntimeError(message)
            self._log(task_id, "warning", message)
            return {"enabled": True, "status": "skipped", "reason": message}

        try:
            governed_payload = self._read_json(governed_records_output)
            internal_payload = self._read_json(internal_governed_output)
            with self._lock:
                task = dict(self.tasks[task_id])
            repository = GovernanceStorageRepository(
                settings.governance_storage_database_url
            )
            result = repository.replace_task_snapshot(
                task=task,
                governed_payload=governed_payload,
                internal_payload=internal_payload,
            )
            self._log(
                task_id,
                "info",
                "Governance storage snapshot persisted to PostgreSQL.",
            )
            receipt = verify_storage(
                repository, task_id, result["dataset_id"], governed_payload.get("records"),
            )
            return {"status": "success", **result, "receipt": receipt}
        except Exception as exc:
            message = f"Governance storage persistence failed: {exc}"
            if settings.governance_storage_strict:
                raise RuntimeError(message) from exc
            self._log(task_id, "warning", message)
            return {"enabled": True, "status": "failed", "error": str(exc)}

    def _prepare_task_workspace(self, task_id: str) -> Path:
        task_dir = (self.data_dir / task_id).resolve()
        self._ensure_under(task_dir, self.data_dir.resolve(), "Task directory must stay under Data.")
        for subdir in ("raw", "normalized", "cleaned", "governed", "graph", "reports"):
            (task_dir / subdir).mkdir(parents=True, exist_ok=True)
        return task_dir

    def _resolve_task_output_path(
        self,
        value: str | None,
        task_dir: Path,
        default_relative: Path,
    ) -> Path:
        candidate = (value or str(default_relative)).strip()
        if not candidate:
            candidate = str(default_relative)
        path = Path(candidate)
        if path.is_absolute():
            resolved = path.resolve()
        else:
            parts = path.parts
            if parts and parts[0].lower() == "data":
                path = Path(*parts[1:]) if len(parts) > 1 else default_relative
                if path.parts and path.parts[0] == task_dir.name:
                    path = Path(*path.parts[1:]) if len(path.parts) > 1 else default_relative
            resolved = (task_dir / path).resolve()
        self._ensure_under(resolved, task_dir, "Output path must stay under the task directory.")
        resolved.parent.mkdir(parents=True, exist_ok=True)
        return resolved

    def _ensure_under(self, path: Path, root: Path, message: str) -> None:
        if path != root and root not in path.parents:
            raise ValueError(message)

    def _display_path(self, path: Path) -> str:
        try:
            return str(path.relative_to(self.repo_root))
        except ValueError:
            return str(path)

    def _clean_list(self, value: Any) -> list[str]:
        if not isinstance(value, list):
            return []
        return [str(item).strip() for item in value if str(item).strip()]

    def _format_command(self, command: list[str]) -> str:
        return " ".join(f'"{part}"' if " " in part else part for part in command)

    def _set_task(self, task_id: str, status: str, stage: str, progress: int, message: str) -> None:
        with self._lock:
            task = self.tasks[task_id]
            task.update(
                {
                    "status": status,
                    "stage": stage,
                    "progress": progress,
                    "message": message,
                    "updated_at": self._now(),
                }
            )
        self._log(task_id, "info", message)

    def _set_result(self, task_id: str, result: dict[str, Any]) -> None:
        with self._lock:
            self.tasks[task_id]["result"] = result
            self.tasks[task_id]["updated_at"] = self._now()

    def _log(self, task_id: str, level: str, message: str) -> None:
        entry = {
            "id": self._new_id("log"),
            "level": level,
            "message": message,
            "created_at": self._now(),
        }
        with self._lock:
            self.tasks[task_id]["logs"].append(entry)

    def _new_id(self, prefix: str) -> str:
        return f"{prefix}_{uuid4().hex[:12]}"

    def _now(self) -> str:
        return datetime.now(timezone.utc).isoformat()


llm_update_service = LlmUpdateService()
