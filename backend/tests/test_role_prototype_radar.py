from __future__ import annotations

import asyncio
from datetime import date
import json
from pathlib import Path

from app.core.config import Settings
from app.services.emerging_role_radar import prototype_radar
from app.services.emerging_role_radar.prototype_radar import (
    RolePrototypeRadar,
    _localize_candidate_display,
    _validate_extraction,
    _verified_recurring_work_candidates,
    load_evidence_documents,
    trend_keyword_suggestions,
)


def _document(source_id: str, text: str, *, url_suffix: str) -> dict:
    return {
        "source_document_id": source_id,
        "source_name": "技术社区",
        "source_domain": "forum.example.com",
        "source_url": f"https://forum.example.com/{url_suffix}",
        "job_title": f"讨论 {url_suffix}",
        "published_at": "2026-08-01",
        "crawled_at": "2026-08-02T00:00:00+00:00",
        "raw_text": text,
        "normalized_hash": source_id,
        "metadata": {"query": "机器人数据闭环"},
    }


def _model_payload() -> dict:
    return {
        "candidates": [
            {
                "suggested_name": "机器人数据闭环协调员",
                "name_kind": "model_suggested",
                "responsibilities": [
                    {
                        "text": "协调机器人数据采集、质检和训练回流",
                        "evidence": [
                            {
                                "source_document_id": "src_1",
                                "quote": "专人协调机器人数据采集、质检和训练回流",
                            },
                            {
                                "source_document_id": "src_2",
                                "quote": "负责打通真机数据、仿真数据与评测反馈",
                            },
                        ],
                    }
                ],
                "capabilities": [
                    {
                        "text": "机器人数据质量和闭环评测",
                        "evidence": [
                            {
                                "source_document_id": "src_1",
                                "quote": "机器人数据质量评估",
                            },
                            {
                                "source_document_id": "src_2",
                                "quote": "仿真数据与评测反馈",
                            },
                        ],
                    }
                ],
                "scenarios": [],
            }
        ]
    }


class ExtractingSpark:
    async def generate_json(self, **_: object) -> dict:
        return _model_payload()


class SubstantiveAgent:
    async def analyze(self, candidate: dict, **_: object) -> dict:
        return {
            "schema_version": "emerging-role-agent.v3",
            "candidate_id": candidate["id"],
            "comparison": {
                "baseline_role": {"name": "智能数据工程师"},
                "classification": {"status": "substantive_change"},
            },
        }


class ExistingRoleAgent:
    async def analyze(self, candidate: dict, **_: object) -> dict:
        return {
            "schema_version": "emerging-role-agent.v3",
            "candidate_id": candidate["id"],
            "comparison": {
                "baseline_role": {"name": "智能数据工程师"},
                "classification": {"status": "rename_only"},
            },
        }


def _write_task(root: Path) -> None:
    processed = root / "external_evidence_test" / "processed"
    processed.mkdir(parents=True)
    documents = [
        _document(
            "src_1",
            "有人建议由专人协调机器人数据采集、质检和训练回流，并进行机器人数据质量评估。",
            url_suffix="one",
        ),
        _document(
            "src_2",
            "团队需要一个角色负责打通真机数据、仿真数据与评测反馈，形成数据闭环。",
            url_suffix="two",
        ),
    ]
    (processed / "source_documents.jsonl").write_text(
        "\n".join(json.dumps(item, ensure_ascii=False) for item in documents),
        encoding="utf-8",
    )


def test_unverifiable_quote_is_rejected() -> None:
    documents = [
        _document("src_1", "原文只提到数据采集。", url_suffix="one"),
        _document("src_2", "原文只提到数据评测。", url_suffix="two"),
    ]
    payload = _model_payload()

    candidates, rejected = _validate_extraction(payload, documents)

    assert candidates == []
    assert rejected[0]["reason"] == "少于 2 条独立原文证据"


def test_collection_removes_duplicate_and_search_shell(tmp_path: Path) -> None:
    processed = tmp_path / "external_evidence_test" / "processed"
    processed.mkdir(parents=True)
    good = _document(
        "src_1",
        "这里讨论一种新的团队工作分工和数据治理职责，需要长期协调数据质量、评测和反馈闭环。",
        url_suffix="one",
    )
    duplicate = {**good, "source_document_id": "src_2"}
    noise = _document("src_3", "请完成人机验证", url_suffix="search")
    (processed / "source_documents.jsonl").write_text(
        "\n".join(json.dumps(item, ensure_ascii=False) for item in [good, duplicate, noise]),
        encoding="utf-8",
    )

    task_id, documents, audit = load_evidence_documents(tmp_path, "external_evidence_test")

    assert task_id == "external_evidence_test"
    assert [item["source_document_id"] for item in documents] == ["src_1"]
    assert audit == {"raw": 3, "accepted": 1, "duplicates": 1, "noise": 1}


def test_latest_scan_combines_recent_evidence_tasks(tmp_path: Path) -> None:
    for index in range(2):
        processed = tmp_path / f"external_evidence_task_{index}" / "processed"
        processed.mkdir(parents=True)
        document = _document(
            f"src_{index}",
            f"团队分工信号 {index}：由专人负责新的工作流治理、质量检查、效果评测和持续反馈职责。",
            url_suffix=f"task-{index}",
        )
        (processed / "source_documents.jsonl").write_text(
            json.dumps(document, ensure_ascii=False),
            encoding="utf-8",
        )

    _, documents, audit = load_evidence_documents(tmp_path)

    assert {item["source_document_id"] for item in documents} == {"src_0", "src_1"}
    assert audit["raw"] == 2
    assert audit["accepted"] == 2


def test_verified_templates_recover_cross_source_agent_work() -> None:
    documents = [
        _document(
            "src_1",
            (
                "We call the people who take on this responsibility Agent Activators. "
                "An Agent Activator owns or materially shapes a recurring workflow. "
                "They coordinate the people, systems, requirements, and controls."
            ),
            url_suffix="activator",
        ),
        _document(
            "src_2",
            (
                "Agent product owner: Translates strategy into a prioritized agent portfolio "
                "and roadmap, and balances demand against capacity."
            ),
            url_suffix="owner",
        ),
    ]

    candidates = _verified_recurring_work_candidates(documents)
    verified, rejected = _validate_extraction({"candidates": candidates}, documents)

    assert [item["suggested_name"] for item in verified] == ["Agent Activator"]
    assert rejected == []


def test_display_summary_is_chinese_but_quotes_stay_verbatim() -> None:
    candidate = {
        "suggested_name": "Agent Evaluation Lead",
        "name_kind": "model_suggested",
        "responsibilities": [
            {
                "text": "Build continuous evaluation and monitoring for agents",
                "evidence": [{"source_document_id": "src_1", "quote": "Original English quote"}],
            }
        ],
        "capabilities": [],
        "scenarios": [],
    }

    localized = _localize_candidate_display(candidate)

    assert localized["suggested_name"] == "智能体评测与治理负责人"
    assert localized["responsibilities"][0]["text"].startswith("建设并持续运行")
    assert localized["responsibilities"][0]["evidence"][0]["quote"] == "Original English quote"


def test_only_substantive_rag_change_enters_prototype_pool(tmp_path: Path, monkeypatch) -> None:
    _write_task(tmp_path)
    output_path = tmp_path / "role-prototypes.json"
    settings = Settings(
        external_evidence_data_dir=tmp_path,
        role_prototype_output_path=output_path,
    )
    monkeypatch.setattr(prototype_radar, "build_spark_client", lambda _: ExtractingSpark())
    monkeypatch.setattr(prototype_radar, "build_agent", lambda _: SubstantiveAgent())

    report = asyncio.run(RolePrototypeRadar(settings).discover("external_evidence_test"))

    assert report["audit"]["accepted_prototype_count"] == 1
    assert report["items"][0]["name_kind"] == "model_suggested"
    assert report["items"][0]["review_status"] == "pending"
    assert output_path.is_file()


def test_rename_only_is_filtered_from_prototype_pool(tmp_path: Path, monkeypatch) -> None:
    _write_task(tmp_path)
    settings = Settings(
        external_evidence_data_dir=tmp_path,
        role_prototype_output_path=tmp_path / "role-prototypes.json",
    )
    monkeypatch.setattr(prototype_radar, "build_spark_client", lambda _: ExtractingSpark())
    monkeypatch.setattr(prototype_radar, "build_agent", lambda _: ExistingRoleAgent())

    report = asyncio.run(RolePrototypeRadar(settings).discover("external_evidence_test"))

    assert report["items"] == []
    assert report["audit"]["rejected"][0]["reason"] == "RAG 判定仅名称变化"


def test_keyword_suggestions_are_grounded_and_remove_generic_skills(tmp_path: Path) -> None:
    governed_path = tmp_path / "governed_jds.json"
    governed_path.write_text(
        json.dumps(
            {
                "records": [
                    {
                        "record_id": "jd_1",
                        "published_at": date.today().isoformat(),
                        "cleaning_status": "valid",
                        "is_latest_version": True,
                        "raw_text": "使用 Python 和 OpenClaw 建设智能体流程。",
                        "responsibilities": [],
                        "requirements": [],
                        "skills": ["Python", "OpenClaw", "未在原文出现的技能"],
                    },
                    {
                        "record_id": "jd_2",
                        "published_at": date.today().isoformat(),
                        "cleaning_status": "valid",
                        "is_latest_version": True,
                        "raw_text": "负责 OpenClaw 工作流治理。",
                        "responsibilities": [],
                        "requirements": [],
                        "skills": ["OpenClaw"],
                    },
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    result = trend_keyword_suggestions(Settings(governed_jds_path=governed_path))

    assert [item["keyword"] for item in result["items"]] == ["OpenClaw"]
    assert result["items"][0]["search_query"] == '"OpenClaw" 团队分工 岗位职责'
    assert result["items"][0]["recent_180d_count"] == 2
    assert result["items"][0]["evidence_ids"] == ["jd_1", "jd_2"]


def test_two_threads_from_the_same_repository_are_not_independent() -> None:
    docs = [
        _document("src_1", "专人协调机器人数据采集、质检和训练回流，开展机器人数据质量评估", url_suffix="1"),
        _document("src_2", "负责打通真机数据、仿真数据与评测反馈", url_suffix="2"),
    ]
    for doc, suffix in zip(docs, ["issues/1", "pull/2"]):
        doc["source_url"] = f"https://github.com/org/repo/{suffix}"
    candidates, rejected = _validate_extraction(_model_payload(), docs)
    assert not candidates and "同一项目" in rejected[0]["reason"]
    docs[1]["source_url"] = "https://github.com/other/another/issues/2"
    valid, _ = _validate_extraction(_model_payload(), docs)
    assert len(valid) == 1


def test_large_batch_keeps_minority_project_in_prompt(tmp_path: Path) -> None:
    folder = tmp_path / "external_evidence_many" / "processed"
    folder.mkdir(parents=True)
    docs = [
        _document(f"doc_{i}", f"团队负责自动评测、治理和持续监控工作流，需要长时间协调质量问题 {i}", url_suffix=str(i))
        for i in range(80)
    ]
    for i, doc in enumerate(docs):
        org = "small" if i == 79 else "busy"
        doc["source_url"] = f"https://github.com/{org}/repo/issues/{i}"
    (folder / "source_documents.jsonl").write_text("\n".join(map(json.dumps, docs)))
    _, sampled, audit = load_evidence_documents(tmp_path)
    assert len(sampled) == 64 and docs[-1] in sampled
    assert audit["eligible"] == 80 and audit["not_sampled"] == 16


def test_missing_baseline_is_an_observation_not_an_admitted_prototype(tmp_path: Path, monkeypatch) -> None:
    class BaselineGap:
        async def analyze(self, *args, **kwargs):
            return {"comparison": {"classification": {"status": "no_similar_role"}}}

    _write_task(tmp_path)
    settings = Settings(external_evidence_data_dir=tmp_path, role_prototype_output_path=tmp_path / "out.json")
    monkeypatch.setattr(prototype_radar, "build_spark_client", lambda _: ExtractingSpark())
    monkeypatch.setattr(prototype_radar, "build_agent", lambda _: BaselineGap())
    report = asyncio.run(RolePrototypeRadar(settings).discover("external_evidence_test"))
    assert not report["items"] and report["audit"]["accepted_prototype_count"] == 0
    observation, = report["observations"]
    assert observation["stage"] == "baseline_gap"
    assert len(observation["sources"]) == observation["origin_count"] == 2
