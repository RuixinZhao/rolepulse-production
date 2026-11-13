from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
from typing import Any, Iterable, Mapping, Sequence

from app.evaluation.dataset import ALLOWED_SPLITS, BenchmarkDataset, DatasetValidationError
from app.evaluation.report import write_evaluation_outputs
from app.evaluation.runner import EvaluationConfig, TRACK_FILES, score_prediction_directory


EXIT_SUCCESS = 0
EXIT_RUNTIME_ERROR = 1
EXIT_INVALID_INPUT = 2
EXIT_GATE_FAILURE = 3
DEFAULT_HIGH_THRESHOLD = 75.0
DEFAULT_LOW_THRESHOLD = 55.0
DEFAULT_SEED = 20260826
HTTP_RUN_CONTRACT_FILENAME = "http_run_contract.json"
_HTTP_RUN_CONTRACT_FIELDS = (
    "schema_version",
    "runner",
    "dataset_id",
    "dataset_sha256",
    "split",
    "base_url",
    "tracks",
    "input_artifacts",
)


class CliInputError(ValueError):
    """Raised when CLI arguments violate evaluation safety rules."""


def _print_json(value: Any, *, stream: Any | None = None) -> None:
    print(
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True),
        file=stream or sys.stdout,
    )


def _is_within(path: Path, directory: Path) -> bool:
    try:
        path.relative_to(directory)
    except ValueError:
        return False
    return True


def _prepare_output_directory(
    output_directory: str | Path,
    dataset_directory: Path,
    *,
    frozen: bool,
) -> Path:
    output_root = Path(output_directory).expanduser().resolve()
    if _is_within(output_root, dataset_directory):
        raise CliInputError(
            "Output directory must not be the dataset directory or one of its descendants"
        )
    if frozen and output_root.exists() and any(output_root.iterdir()):
        raise CliInputError(
            "Frozen evaluation requires a new or empty output directory"
        )
    output_root.mkdir(parents=True, exist_ok=True)
    return output_root


def _require_frozen_for_blind(split: str, frozen: bool) -> None:
    if split == "blind_test" and not frozen:
        raise CliInputError("blind_test can only run with --frozen")


def _enforce_frozen_thresholds(
    frozen: bool,
    high_threshold: float,
    low_threshold: float,
) -> None:
    if frozen and (
        high_threshold != DEFAULT_HIGH_THRESHOLD
        or low_threshold != DEFAULT_LOW_THRESHOLD
    ):
        raise CliInputError(
            "Frozen evaluation uses fixed thresholds: high=75 and low=55"
        )
    if not 0 <= low_threshold < high_threshold <= 100:
        raise CliInputError(
            "Matching thresholds must satisfy 0 <= low < high <= 100"
        )


def _selected_tracks(values: Iterable[str]) -> list[str]:
    selected: list[str] = []
    for value in values:
        parts = [part.strip().lower() for part in value.split(",") if part.strip()]
        for part in parts:
            if part == "all":
                for track in TRACK_FILES:
                    if track not in selected:
                        selected.append(track)
            elif part in TRACK_FILES:
                if part not in selected:
                    selected.append(part)
            else:
                raise CliInputError(f"Unsupported evaluation track: {part}")
    if not selected:
        raise CliInputError("At least one evaluation track is required")
    return selected


def _git_metadata() -> dict[str, Any]:
    repository = Path(__file__).resolve().parents[3]

    def command(*arguments: str) -> str | None:
        try:
            completed = subprocess.run(
                ["git", *arguments],
                cwd=repository,
                check=True,
                capture_output=True,
                text=True,
                timeout=10,
            )
        except (OSError, subprocess.SubprocessError):
            return None
        return completed.stdout.strip() or None

    return {
        "commit": command("rev-parse", "HEAD"),
        "dirty": bool(command("status", "--porcelain")),
    }


def _run_metadata(
    dataset: BenchmarkDataset,
    *,
    command: str,
    split: str | None = None,
    tracks: Sequence[str] = (),
    frozen: bool = False,
    high_threshold: float | None = None,
    low_threshold: float | None = None,
    bootstrap_iterations: int | None = None,
    seed: int | None = None,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    value: dict[str, Any] = {
        "command": command,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "dataset_id": dataset.dataset_id,
        "dataset_sha256": dataset.dataset_sha256,
        "dataset_directory": str(dataset.root),
        "split": split,
        "tracks": list(tracks),
        "frozen": frozen,
        "thresholds": {
            "high": high_threshold,
            "low": low_threshold,
        }
        if high_threshold is not None and low_threshold is not None
        else None,
        "bootstrap_iterations": bootstrap_iterations,
        "seed": seed,
        "python": platform.python_version(),
        "platform": platform.platform(),
        "git": _git_metadata(),
    }
    if extra:
        value.update(extra)
    return value


def _load_dataset(arguments: argparse.Namespace) -> BenchmarkDataset:
    return BenchmarkDataset.load(arguments.dataset_dir, verify_hashes=True)


def _load_id_map(path: str | Path, label: str) -> dict[str, Any]:
    source = Path(path).expanduser().resolve()
    if not source.is_file():
        raise CliInputError(f"{label} file does not exist: {source}")
    try:
        value = json.loads(source.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise CliInputError(f"Cannot read {label} file {source}: {error}") from error
    if isinstance(value, dict) and isinstance(value.get("mapping"), dict):
        value = value["mapping"]
    if not isinstance(value, dict):
        raise CliInputError(f"{label} must contain a JSON object")
    result: dict[str, Any] = {}
    for key, item in value.items():
        identifier = str(key).strip()
        if not identifier:
            continue
        if isinstance(item, str) and item.strip():
            result[identifier] = item.strip()
        elif isinstance(item, dict) and item:
            result[identifier] = dict(item)
    if not result:
        raise CliInputError(f"{label} contains no usable mappings")
    return result


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _canonical_json_sha256(value: Any) -> str:
    payload = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _artifact_descriptor(path: str | Path, label: str) -> dict[str, Any]:
    source = Path(path).expanduser().resolve()
    if not source.is_file():
        raise CliInputError(f"{label} file does not exist: {source}")
    return {
        "source": str(source),
        "sha256": _sha256_file(source),
    }


def _id_map_input(
    path: str | Path,
    label: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    mapping = _load_id_map(path, label)
    descriptor = _artifact_descriptor(path, label)
    descriptor.update(
        {
            "content_sha256": _canonical_json_sha256(mapping),
            "entry_count": len(mapping),
        }
    )
    return mapping, descriptor


def _http_input_artifacts(
    arguments: argparse.Namespace,
    tracks: Sequence[str],
) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    artifacts: dict[str, Any] = {
        "resume_files_manifest": None,
        "materialization_run": None,
        "job_id_map": None,
        "resume_id_map": None,
    }
    maps: dict[str, dict[str, Any]] = {}

    if "resume" in tracks:
        if arguments.resume_files_manifest is None:
            raise CliInputError(
                "The resume track requires --resume-files-manifest; run "
                "materialize-resumes first"
            )
        artifacts["resume_files_manifest"] = _artifact_descriptor(
            arguments.resume_files_manifest,
            "resume files manifest",
        )
        materialization_run = (
            Path(arguments.resume_files_manifest).expanduser().resolve().parent
            / "materialization_run.json"
        )
        if materialization_run.is_file():
            artifacts["materialization_run"] = _artifact_descriptor(
                materialization_run,
                "materialization run metadata",
            )

    if "matching" in tracks:
        if arguments.job_id_map is None:
            raise CliInputError(
                "The matching track requires --job-id-map because benchmark JOB-* "
                "IDs are not system database IDs"
            )
        maps["job_id_map"], artifacts["job_id_map"] = _id_map_input(
            arguments.job_id_map,
            "job ID map",
        )
        if arguments.resume_id_map is not None:
            maps["resume_id_map"], artifacts["resume_id_map"] = _id_map_input(
                arguments.resume_id_map,
                "resume ID map",
            )

    return artifacts, maps


def _normalized_base_url(value: Any) -> str:
    base_url = str(value or "").strip().rstrip("/")
    if not base_url:
        raise CliInputError("--base-url must not be empty")
    return base_url


def _http_run_contract(
    dataset: BenchmarkDataset,
    arguments: argparse.Namespace,
    tracks: Sequence[str],
    input_artifacts: Mapping[str, Any],
) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "runner": "rolepulse-http",
        "dataset_id": dataset.dataset_id,
        "dataset_sha256": dataset.dataset_sha256,
        "split": arguments.split,
        "base_url": _normalized_base_url(arguments.base_url),
        "tracks": sorted(tracks),
        "input_artifacts": dict(input_artifacts),
    }


def _read_json_object(path: Path, label: str) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise RuntimeError(f"Cannot read {label} {path}: {error}") from error
    if not isinstance(value, dict):
        raise RuntimeError(f"{label} must contain a JSON object: {path}")
    return value


def _write_json_object(path: Path, value: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp")
    try:
        temporary.write_text(
            json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        temporary.replace(path)
    except OSError as error:
        raise RuntimeError(f"Cannot write run contract {path}: {error}") from error
    finally:
        if temporary.exists():
            temporary.unlink(missing_ok=True)


def _validate_http_run_contract(
    existing: Mapping[str, Any],
    expected: Mapping[str, Any],
    *,
    source: Path,
) -> None:
    mismatches = [
        field
        for field in _HTTP_RUN_CONTRACT_FIELDS
        if existing.get(field) != expected.get(field)
    ]
    if mismatches:
        details = ", ".join(
            f"{field}={existing.get(field)!r} (expected {expected.get(field)!r})"
            for field in mismatches
        )
        raise RuntimeError(
            "Cannot resume HTTP predictions produced with a different run "
            f"configuration ({source}): {details}"
        )


def _prepare_http_run_contract(
    prediction_root: Path,
    expected: dict[str, Any],
    *,
    resume: bool,
) -> tuple[Path, dict[str, Any]]:
    contract_path = prediction_root / HTTP_RUN_CONTRACT_FILENAME
    prediction_paths = [
        prediction_root / filename for filename, _ in TRACK_FILES.values()
    ]
    has_predictions = any(path.is_file() for path in prediction_paths)

    if has_predictions and not resume:
        raise RuntimeError(
            "HTTP prediction files already exist; use --resume or choose a new "
            f"output directory: {prediction_root}"
        )
    if resume and has_predictions and not contract_path.is_file():
        raise RuntimeError(
            "Cannot safely resume HTTP predictions without their run contract; "
            f"choose a new output directory: {contract_path}"
        )
    if resume and contract_path.is_file():
        existing = _read_json_object(contract_path, "HTTP run contract")
        _validate_http_run_contract(existing, expected, source=contract_path)
        return contract_path, existing

    _write_json_object(contract_path, expected)
    return contract_path, dict(expected)


def _mapping_contract(
    mapping: Mapping[str, Any],
    *,
    sources: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    return {
        "content_sha256": _canonical_json_sha256(dict(mapping)),
        "entry_count": len(mapping),
        "sources": [dict(source) for source in sources],
    }


def _mapping_source_descriptor(
    path: Path,
    mapping: Mapping[str, Any],
) -> dict[str, Any]:
    descriptor = _artifact_descriptor(path, "generated resume ID map")
    descriptor.update(
        {
            "content_sha256": _canonical_json_sha256(dict(mapping)),
            "entry_count": len(mapping),
        }
    )
    return descriptor


def _http_collection_error_records(
    prediction_root: Path,
    tracks: Sequence[str],
) -> list[dict[str, Any]]:
    errors: list[dict[str, Any]] = []
    for track in tracks:
        filename, key = TRACK_FILES[track]
        path = prediction_root / filename
        if not path.is_file():
            continue
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeError) as error:
            errors.append(
                {
                    "sample_id": f"{track}:checkpoint",
                    "task": f"{track}_http_collection",
                    "error_type": "checkpoint_read_failure",
                    "gold": None,
                    "prediction": {
                        "type": type(error).__name__,
                        "message": str(error),
                    },
                    "severity": "high",
                }
            )
            continue
        for line_number, line in enumerate(lines, start=1):
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                # The scorer will report malformed prediction JSONL as a hard
                # runtime error; avoid hiding it behind a synthetic record here.
                continue
            if not isinstance(record, dict) or not record.get("error"):
                continue
            errors.append(
                {
                    "sample_id": str(record.get(key) or f"line:{line_number}"),
                    "task": f"{track}_http_collection",
                    "error_type": "http_collection_failure",
                    "gold": None,
                    "prediction": record.get("error"),
                    "stage": record.get("stage"),
                    "severity": "high",
                }
            )
    return errors


def _validate_dataset(arguments: argparse.Namespace) -> int:
    dataset = _load_dataset(arguments)
    _print_json({"status": "valid", **dataset.summary()})
    return EXIT_SUCCESS


def _materialize_resumes(arguments: argparse.Namespace) -> int:
    dataset = _load_dataset(arguments)
    _require_frozen_for_blind(arguments.split, arguments.frozen)
    output_root = _prepare_output_directory(
        arguments.output_dir, dataset.root, frozen=arguments.frozen
    )
    records = (
        list(dataset.resume_inputs)
        if arguments.split == "all"
        else dataset.records("resume_inputs", arguments.split)
    )
    from app.evaluation.documents import materialize_resume_documents

    materialized = materialize_resume_documents(
        records,
        output_root,
        mode=arguments.mode,
    )
    metadata = _run_metadata(
        dataset,
        command="materialize-resumes",
        split=arguments.split,
        frozen=arguments.frozen,
        extra={
            "mode": arguments.mode,
            "record_count": len(records),
            "materialized_count": len(materialized),
        },
    )
    manifest_path = output_root / "materialization_run.json"
    manifest_path.write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    _print_json(
        {
            "status": "materialized",
            "dataset_id": dataset.dataset_id,
            "split": arguments.split,
            "record_count": len(records),
            "materialized_count": len(materialized),
            "output_directory": str(output_root),
            "files_manifest": str(output_root / "resume_files.json"),
        }
    )
    return EXIT_SUCCESS


def _score(arguments: argparse.Namespace) -> int:
    dataset = _load_dataset(arguments)
    tracks = _selected_tracks(arguments.track or ["all"])
    _require_frozen_for_blind(arguments.split, arguments.frozen)
    _enforce_frozen_thresholds(
        arguments.frozen, arguments.high_threshold, arguments.low_threshold
    )
    if arguments.bootstrap_iterations <= 0:
        raise CliInputError("--bootstrap-iterations must be greater than zero")
    output_root = _prepare_output_directory(
        arguments.output_dir,
        dataset.root,
        frozen=arguments.frozen and not arguments.resume,
    )
    prediction_root = Path(arguments.predictions_dir).expanduser().resolve()
    if not prediction_root.is_dir():
        raise CliInputError(f"Prediction directory does not exist: {prediction_root}")

    config = EvaluationConfig(
        split=arguments.split,
        high_threshold=arguments.high_threshold,
        low_threshold=arguments.low_threshold,
        bootstrap_iterations=arguments.bootstrap_iterations,
        seed=arguments.seed,
    )
    result = score_prediction_directory(
        dataset,
        prediction_root,
        tracks=tracks,
        config=config,
    )
    metadata = _run_metadata(
        dataset,
        command="score",
        split=arguments.split,
        tracks=tracks,
        frozen=arguments.frozen,
        high_threshold=arguments.high_threshold,
        low_threshold=arguments.low_threshold,
        bootstrap_iterations=arguments.bootstrap_iterations,
        seed=arguments.seed,
        extra={"predictions_directory": str(prediction_root)},
    )
    paths = write_evaluation_outputs(result, output_root, metadata=metadata)
    _print_json(
        {
            "status": result["status"],
            "evaluation_id": result["evaluation_id"],
            "dataset_id": result["dataset_id"],
            "split": result["split"],
            "tracks": result["tracks"],
            "gates": result["gates"],
            "output_directory": str(output_root),
            "outputs": paths,
        }
    )
    return EXIT_SUCCESS if result["status"] == "passed" else EXIT_GATE_FAILURE


def _collect_http_predictions(
    adapter: Any,
    dataset: BenchmarkDataset,
    arguments: argparse.Namespace,
    tracks: Sequence[str],
    prediction_root: Path,
    *,
    input_maps: Mapping[str, Mapping[str, Any]],
    input_artifacts: Mapping[str, Any],
    run_contract: dict[str, Any],
    contract_path: Path,
) -> dict[str, Any]:
    external_resume_map = dict(input_maps.get("resume_id_map") or {})
    needs_authentication = "resume" in tracks or "matching" in tracks
    if needs_authentication:
        account = os.getenv(arguments.account_env, "").strip()
        password = os.getenv(arguments.password_env, "")
        if not account or not password:
            raise CliInputError(
                f"Authenticated tracks require {arguments.account_env} and "
                f"{arguments.password_env} environment variables"
            )
        adapter.register_or_login(
            account=account,
            password=password,
            display_name=arguments.display_name,
        )

    if "jd" in tracks:
        adapter.collect_jd(
            dataset.records("jd_inputs", arguments.split),
            prediction_root / TRACK_FILES["jd"][0],
            resume=arguments.resume,
        )

    collected_resume_map: dict[str, Any] = {}
    if "resume" in tracks:
        if arguments.resume_files_manifest is None:
            raise CliInputError(
                "The resume track requires --resume-files-manifest; run "
                "materialize-resumes first"
            )
        collected_resume_map = adapter.collect_resumes(
            dataset.records("resume_inputs", arguments.split),
            arguments.resume_files_manifest,
            prediction_root / TRACK_FILES["resume"][0],
            resume=arguments.resume,
            expected_dataset_id=dataset.dataset_id,
            expected_dataset_sha256=dataset.dataset_sha256,
            expected_split=arguments.split,
        )

    resolved_id_maps: dict[str, Any] = {}
    if "matching" in tracks:
        job_id_map = dict(input_maps.get("job_id_map") or {})
        resume_id_map = dict(collected_resume_map)
        overlap = sorted(set(resume_id_map) & set(external_resume_map))
        if overlap:
            raise CliInputError(
                "The resume ID map collected in this run overlaps with "
                "--resume-id-map; remove one source for: "
                + ", ".join(overlap[:20])
            )
        resume_id_map.update(external_resume_map)
        if not resume_id_map:
            raise CliInputError(
                "The matching track requires --resume-id-map unless resumes are "
                "collected in the same run"
            )
        job_source = input_artifacts.get("job_id_map")
        resolved_id_maps["job_id_map"] = _mapping_contract(
            job_id_map,
            sources=[job_source] if isinstance(job_source, Mapping) else [],
        )
        resume_sources: list[Mapping[str, Any]] = []
        generated_map_path = prediction_root / "resume_id_map.json"
        if collected_resume_map and generated_map_path.is_file():
            resume_sources.append(
                _mapping_source_descriptor(generated_map_path, collected_resume_map)
            )
        external_source = input_artifacts.get("resume_id_map")
        if isinstance(external_source, Mapping):
            resume_sources.append(external_source)
        resolved_id_maps["resume_id_map"] = _mapping_contract(
            resume_id_map,
            sources=resume_sources,
        )
        matching_prediction_path = prediction_root / TRACK_FILES["matching"][0]
        if arguments.resume and matching_prediction_path.is_file():
            previous = run_contract.get("resolved_id_maps")
            if not isinstance(previous, Mapping):
                raise RuntimeError(
                    "Cannot safely resume matching HTTP predictions without "
                    f"resolved ID-map hashes in {contract_path}"
                )
            if dict(previous) != resolved_id_maps:
                raise RuntimeError(
                    "Cannot resume HTTP matching predictions with different "
                    f"resolved ID maps ({contract_path})"
                )
        else:
            run_contract["resolved_id_maps"] = resolved_id_maps
            _write_json_object(contract_path, run_contract)

        adapter.collect_matches(
            dataset.public_pair_manifest(arguments.split),
            job_id_map,
            resume_id_map,
            matching_prediction_path,
            resume=arguments.resume,
        )
    elif collected_resume_map:
        generated_map_path = prediction_root / "resume_id_map.json"
        sources = (
            [_mapping_source_descriptor(generated_map_path, collected_resume_map)]
            if generated_map_path.is_file()
            else []
        )
        resolved_id_maps["resume_id_map"] = _mapping_contract(
            collected_resume_map,
            sources=sources,
        )
        run_contract["resolved_id_maps"] = resolved_id_maps
        _write_json_object(contract_path, run_contract)

    return resolved_id_maps


def _run(arguments: argparse.Namespace) -> int:
    dataset = _load_dataset(arguments)
    tracks = _selected_tracks(arguments.track or ["all"])
    _require_frozen_for_blind(arguments.split, arguments.frozen)
    _enforce_frozen_thresholds(
        arguments.frozen, arguments.high_threshold, arguments.low_threshold
    )
    if arguments.bootstrap_iterations <= 0:
        raise CliInputError("--bootstrap-iterations must be greater than zero")
    if arguments.timeout_seconds <= 0 or arguments.parse_timeout_seconds <= 0:
        raise CliInputError("HTTP timeouts must be greater than zero")
    if arguments.poll_interval_seconds <= 0:
        raise CliInputError("--poll-interval-seconds must be greater than zero")

    input_artifacts, input_maps = _http_input_artifacts(arguments, tracks)
    if "resume" in tracks and "matching" in tracks and input_maps.get("resume_id_map"):
        selected_resume_ids = {
            str(item.get("resume_id") or "")
            for item in dataset.records("resume_inputs", arguments.split)
        }
        overlap = sorted(
            selected_resume_ids & set(input_maps.get("resume_id_map") or {})
        )
        if overlap:
            raise CliInputError(
                "The resume ID map collected in this run overlaps with "
                "--resume-id-map; remove one source for: "
                + ", ".join(overlap[:20])
            )

    output_root = _prepare_output_directory(
        arguments.output_dir,
        dataset.root,
        frozen=arguments.frozen and not arguments.resume,
    )
    prediction_root = output_root / "predictions"
    prediction_root.mkdir(parents=True, exist_ok=True)

    expected_contract = _http_run_contract(
        dataset,
        arguments,
        tracks,
        input_artifacts,
    )
    contract_path, run_contract = _prepare_http_run_contract(
        prediction_root,
        expected_contract,
        resume=arguments.resume,
    )

    from app.evaluation.adapters import (
        EvaluationAdapterError,
        HttpAdapterConfig,
        RolePulseHttpAdapter,
    )

    fatal_collection_error: Exception | None = None
    resolved_id_maps: dict[str, Any] = {}
    try:
        with RolePulseHttpAdapter(
            HttpAdapterConfig(
                base_url=arguments.base_url,
                timeout_seconds=arguments.timeout_seconds,
                parse_timeout_seconds=arguments.parse_timeout_seconds,
                poll_interval_seconds=arguments.poll_interval_seconds,
                checkpoint_path=output_root / "adapter_checkpoint.json",
            )
        ) as adapter:
            resolved_id_maps = _collect_http_predictions(
                adapter,
                dataset,
                arguments,
                tracks,
                prediction_root,
                input_maps=input_maps,
                input_artifacts=input_artifacts,
                run_contract=run_contract,
                contract_path=contract_path,
            )
    except EvaluationAdapterError as error:
        # Per-record transport/API errors are checkpointed by the adapter. Fatal
        # collection errors (authentication, manifest integrity, mapping preflight)
        # are retained here so scoring can still produce an auditable report bundle.
        fatal_collection_error = error

    collection_errors = _http_collection_error_records(prediction_root, tracks)
    if fatal_collection_error is not None:
        collection_errors.append(
            {
                "sample_id": "http-run",
                "task": "http_collection",
                "error_type": "fatal_http_collection_failure",
                "gold": None,
                "prediction": {
                    "type": type(fatal_collection_error).__name__,
                    "message": str(fatal_collection_error),
                },
                "severity": "high",
            }
        )

    config = EvaluationConfig(
        split=arguments.split,
        high_threshold=arguments.high_threshold,
        low_threshold=arguments.low_threshold,
        bootstrap_iterations=arguments.bootstrap_iterations,
        seed=arguments.seed,
    )
    result = score_prediction_directory(
        dataset,
        prediction_root,
        tracks=tracks,
        config=config,
    )
    if collection_errors:
        result.setdefault("errors", []).extend(collection_errors)
        result["status"] = "error"
    collection_summary = {
        "status": "failed" if collection_errors else "succeeded",
        "error_count": len(collection_errors),
        "fatal_error": {
            "type": type(fatal_collection_error).__name__,
            "message": str(fatal_collection_error),
        }
        if fatal_collection_error is not None
        else None,
    }
    metadata = _run_metadata(
        dataset,
        command="run",
        split=arguments.split,
        tracks=tracks,
        frozen=arguments.frozen,
        high_threshold=arguments.high_threshold,
        low_threshold=arguments.low_threshold,
        bootstrap_iterations=arguments.bootstrap_iterations,
        seed=arguments.seed,
        extra={
            "adapter": "rolepulse-http",
            "base_url": _normalized_base_url(arguments.base_url),
            "predictions_directory": str(prediction_root),
            "resumed": arguments.resume,
            "http_run_contract": str(contract_path),
            "input_artifacts": input_artifacts,
            "input_sha256": {
                key: (
                    value.get("content_sha256")
                    if isinstance(value, Mapping) and value.get("content_sha256")
                    else value.get("sha256")
                    if isinstance(value, Mapping)
                    else None
                )
                for key, value in input_artifacts.items()
            },
            "resolved_id_maps": resolved_id_maps,
            "http_collection": collection_summary,
            "resume_files_manifest": str(arguments.resume_files_manifest)
            if arguments.resume_files_manifest
            else None,
            "job_id_map": str(arguments.job_id_map) if arguments.job_id_map else None,
            "resume_id_map": str(arguments.resume_id_map)
            if arguments.resume_id_map
            else None,
        },
    )
    paths = write_evaluation_outputs(result, output_root, metadata=metadata)
    _print_json(
        {
            "status": result["status"],
            "evaluation_id": result["evaluation_id"],
            "dataset_id": result["dataset_id"],
            "split": result["split"],
            "tracks": result["tracks"],
            "gates": result["gates"],
            "output_directory": str(output_root),
            "predictions_directory": str(prediction_root),
            "outputs": paths,
            "http_collection": collection_summary,
        }
    )
    if collection_errors:
        return EXIT_RUNTIME_ERROR
    return EXIT_SUCCESS if result["status"] == "passed" else EXIT_GATE_FAILURE


def _run_matcher(arguments: argparse.Namespace) -> int:
    dataset = _load_dataset(arguments)
    _require_frozen_for_blind(arguments.split, arguments.frozen)
    _enforce_frozen_thresholds(
        arguments.frozen, arguments.high_threshold, arguments.low_threshold
    )
    if arguments.bootstrap_iterations <= 0:
        raise CliInputError("--bootstrap-iterations must be greater than zero")
    output_root = _prepare_output_directory(
        arguments.output_dir, dataset.root, frozen=arguments.frozen
    )
    prediction_root = output_root / "predictions"
    prediction_root.mkdir(parents=True, exist_ok=True)

    from app.evaluation.match_engine_runner import collect_match_engine_predictions

    matcher_metadata = collect_match_engine_predictions(
        dataset,
        prediction_root,
        split=arguments.split,
        transfer_mode=arguments.transfer_mode,
        evaluation_month=arguments.evaluation_month,
        resume=arguments.resume,
    )
    config = EvaluationConfig(
        split=arguments.split,
        high_threshold=arguments.high_threshold,
        low_threshold=arguments.low_threshold,
        bootstrap_iterations=arguments.bootstrap_iterations,
        seed=arguments.seed,
    )
    result = score_prediction_directory(
        dataset,
        prediction_root,
        tracks=["matching"],
        config=config,
    )
    metadata = _run_metadata(
        dataset,
        command="run-matcher",
        split=arguments.split,
        tracks=["matching"],
        frozen=arguments.frozen,
        high_threshold=arguments.high_threshold,
        low_threshold=arguments.low_threshold,
        bootstrap_iterations=arguments.bootstrap_iterations,
        seed=arguments.seed,
        extra={
            "predictions_directory": str(prediction_root),
            "matcher": matcher_metadata,
        },
    )
    paths = write_evaluation_outputs(result, output_root, metadata=metadata)
    _print_json(
        {
            "status": result["status"],
            "evaluation_id": result["evaluation_id"],
            "dataset_id": result["dataset_id"],
            "split": result["split"],
            "tracks": result["tracks"],
            "gates": result["gates"],
            "matcher": matcher_metadata,
            "output_directory": str(output_root),
            "predictions_directory": str(prediction_root),
            "outputs": paths,
        }
    )
    return EXIT_SUCCESS if result["status"] == "passed" else EXIT_GATE_FAILURE


def _add_dataset_argument(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--dataset-dir",
        type=Path,
        required=True,
        help="Directory containing manifest.json and the benchmark JSONL files",
    )


def _add_split_argument(
    parser: argparse.ArgumentParser,
    *,
    include_all: bool = False,
) -> None:
    choices = [*sorted(ALLOWED_SPLITS)]
    if include_all:
        choices.append("all")
    parser.add_argument("--split", choices=choices, default="dev")
    parser.add_argument(
        "--frozen",
        action="store_true",
        help="Use immutable thresholds and require a new or empty output directory",
    )


def _add_score_arguments(
    parser: argparse.ArgumentParser,
    *,
    include_predictions_directory: bool = True,
) -> None:
    _add_dataset_argument(parser)
    _add_split_argument(parser)
    if include_predictions_directory:
        parser.add_argument("--predictions-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument(
        "--track",
        action="append",
        default=None,
        metavar="TRACK",
        help="jd, resume, matching, all, or a comma-separated combination",
    )
    parser.add_argument("--high-threshold", type=float, default=DEFAULT_HIGH_THRESHOLD)
    parser.add_argument("--low-threshold", type=float, default=DEFAULT_LOW_THRESHOLD)
    parser.add_argument("--bootstrap-iterations", type=int, default=1000)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)


def _add_metric_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--high-threshold", type=float, default=DEFAULT_HIGH_THRESHOLD)
    parser.add_argument("--low-threshold", type=float, default=DEFAULT_LOW_THRESHOLD)
    parser.add_argument("--bootstrap-iterations", type=int, default=1000)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)


def _add_http_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--base-url",
        default=os.getenv("ROLEPULSE_API_BASE_URL", "http://127.0.0.1:5172/api/v1"),
    )
    parser.add_argument("--timeout-seconds", type=float, default=30.0)
    parser.add_argument("--parse-timeout-seconds", type=float, default=600.0)
    parser.add_argument("--poll-interval-seconds", type=float, default=1.0)
    parser.add_argument("--account-env", default="ROLEPULSE_EVAL_ACCOUNT")
    parser.add_argument("--password-env", default="ROLEPULSE_EVAL_PASSWORD")
    parser.add_argument("--display-name", default="RolePulse 评测用户")
    parser.add_argument("--resume", action="store_true", help="Resume adapter checkpoints")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app.evaluation.cli",
        description="Validate, materialize, run, and score the RolePulse benchmark.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    validate = subparsers.add_parser(
        "validate-dataset", help="Verify benchmark schema, counts, links, and SHA-256 hashes"
    )
    _add_dataset_argument(validate)
    validate.set_defaults(handler=_validate_dataset)

    materialize = subparsers.add_parser(
        "materialize-resumes", help="Render resume raw_text into uploadable synthetic documents"
    )
    _add_dataset_argument(materialize)
    _add_split_argument(materialize, include_all=True)
    materialize.add_argument("--output-dir", type=Path, required=True)
    materialize.add_argument(
        "--mode",
        choices=("fast", "faithful"),
        default="fast",
        help="Document materialization mode supported by app.evaluation.documents",
    )
    materialize.set_defaults(handler=_materialize_resumes)

    score = subparsers.add_parser(
        "score", help="Score an existing prediction directory and write an audit report bundle"
    )
    _add_score_arguments(score)
    score.set_defaults(handler=_score)

    run = subparsers.add_parser(
        "run", help="Collect predictions from the real API, then score and report them"
    )
    _add_score_arguments(run, include_predictions_directory=False)
    _add_http_arguments(run)
    run.add_argument(
        "--resume-files-manifest",
        type=Path,
        help="resume_files.json created by materialize-resumes",
    )
    run.add_argument(
        "--job-id-map",
        type=Path,
        help="JSON mapping from benchmark JOB-* IDs to system job/version IDs",
    )
    run.add_argument(
        "--resume-id-map",
        type=Path,
        help="JSON mapping from benchmark RES-* IDs to system resume IDs",
    )
    run.set_defaults(handler=_run)

    run_matcher = subparsers.add_parser(
        "run-matcher",
        help="Run the repository MatchEngine on Gold-structured inputs, then score it",
    )
    _add_dataset_argument(run_matcher)
    _add_split_argument(run_matcher)
    run_matcher.add_argument("--output-dir", type=Path, required=True)
    run_matcher.add_argument(
        "--transfer-mode",
        choices=("system", "none", "dev_calibrated"),
        default="system",
    )
    run_matcher.add_argument("--evaluation-month", default="2026-08")
    run_matcher.add_argument("--resume", action="store_true")
    _add_metric_arguments(run_matcher)
    run_matcher.set_defaults(handler=_run_matcher)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    try:
        arguments = _parser().parse_args(argv)
    except SystemExit as error:
        return int(error.code or 0)
    try:
        return int(arguments.handler(arguments))
    except (DatasetValidationError, CliInputError) as error:
        _print_json(
            {"status": "invalid", "message": str(error)},
            stream=sys.stderr,
        )
        return EXIT_INVALID_INPUT
    except (OSError, ImportError, RuntimeError) as error:
        _print_json(
            {"status": "error", "message": str(error)},
            stream=sys.stderr,
        )
        return EXIT_RUNTIME_ERROR
    except Exception as error:
        _print_json(
            {"status": "error", "message": str(error)},
            stream=sys.stderr,
        )
        return EXIT_RUNTIME_ERROR


if __name__ == "__main__":
    raise SystemExit(main())
