import json
from pathlib import Path
import threading
import time

from app.services.data_governance.data_collection import parallel_normalization
from app.services.data_governance.data_collection.service import LlmUpdateService


def _write_raw(path: Path, source: str, count: int) -> None:
    blocks: list[str] = []
    for index in range(1, count + 1):
        metadata = {
            "job_id": f"{source}-{index}",
            "source_name": source,
            "source_domain": f"{source}.example.com",
            "detail_url": f"https://{source}.example.com/jobs/{index}",
        }
        blocks.extend(
            [
                f"===== JD {index} START =====\n",
                "metadata_and_list_item_raw:\n",
                json.dumps(metadata),
                "\n\ndetail_jd_text_raw:\n",
                f"{source} JD {index}\n",
                f"===== JD {index} END =====\n\n",
            ]
        )
    path.write_text("".join(blocks), encoding="utf-8")


def test_jd_normalization_uses_one_global_five_worker_pool_and_source_checkpoints(
    tmp_path: Path, monkeypatch
) -> None:
    inputs = {source: tmp_path / f"{source}_raw.txt" for source in ("alpha", "beta")}
    outputs = {source: tmp_path / f"{source}_normalized.json" for source in inputs}
    failed = {source: tmp_path / f"{source}_failed.jsonl" for source in inputs}
    for source, path in inputs.items():
        _write_raw(path, source, 6)

    lock = threading.Lock()
    active = 0
    max_active = 0

    def fake_normalize(item, _args, _password):
        nonlocal active, max_active
        with lock:
            active += 1
            max_active = max(max_active, active)
        time.sleep(0.02)
        with lock:
            active -= 1
        return {"job_id": item.metadata["job_id"]}

    monkeypatch.setattr(parallel_normalization, "read_spark_api_password", lambda: "key:secret")
    monkeypatch.setattr(parallel_normalization, "normalize_one", fake_normalize)

    counts = parallel_normalization.normalize_source_files(
        inputs=inputs,
        outputs=outputs,
        failed_outputs=failed,
        payload={"llm_concurrency": 5, "normalize_delay": 0},
    )

    assert counts == {"alpha": 6, "beta": 6}
    assert 1 < max_active <= 5
    for output in outputs.values():
        assert json.loads(output.read_text(encoding="utf-8"))["record_count"] == 6
        checkpoint = output.with_suffix(".partial.jsonl")
        assert len(checkpoint.read_text(encoding="utf-8").splitlines()) == 6


def test_jd_sources_crawl_in_parallel_but_each_source_has_one_process(
    tmp_path: Path, monkeypatch
) -> None:
    service = LlmUpdateService()
    sources = ["ncss", "baidu", "tencent"]
    active = 0
    max_active = 0
    starts: list[str] = []
    lock = threading.Lock()

    monkeypatch.setattr(
        service,
        "_build_crawl_command",
        lambda source, _payload, _output: [source],
    )

    def fake_run(_task_id: str, _stage: str, command: list[str]) -> None:
        nonlocal active, max_active
        with lock:
            starts.append(command[0])
            active += 1
            max_active = max(max_active, active)
        time.sleep(0.03)
        with lock:
            active -= 1

    monkeypatch.setattr(service, "_run_command", fake_run)
    monkeypatch.setattr(service, "_log", lambda *_args: None)
    monkeypatch.setattr(service, "_set_task", lambda *_args: None)

    completed, errors = service._crawl_sources_parallel(
        task_id="task",
        payload={"keywords": ["AI"]},
        sources=sources,
        per_source_limit=10,
        raw_outputs={source: tmp_path / f"{source}.txt" for source in sources},
    )

    assert completed == sources
    assert errors == {}
    assert sorted(starts) == sorted(sources)
    assert max_active == len(sources)
