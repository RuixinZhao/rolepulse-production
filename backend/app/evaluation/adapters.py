from __future__ import annotations

from collections import OrderedDict
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
import hashlib
import json
import mimetypes
from pathlib import Path
import time
from typing import Any


FORBIDDEN_PAYLOAD_KEYS = frozenset(
    {"gold", "reference_rule", "scenario", "generation_scenario"}
)


class EvaluationAdapterError(RuntimeError):
    """Base error raised while collecting system predictions."""


class UnsafePayloadError(EvaluationAdapterError):
    """Raised before a request when a payload contains benchmark-only data."""


class MissingIdMappingError(EvaluationAdapterError):
    """Raised before matching when a dataset ID has no system ID mapping."""


class HttpResponseError(EvaluationAdapterError):
    """Raised when the RolePulse HTTP API returns an unsuccessful response."""

    def __init__(self, method: str, url: str, status_code: int, detail: str) -> None:
        super().__init__(f"{method} {url} returned HTTP {status_code}: {detail}")
        self.method = method
        self.url = url
        self.status_code = status_code
        self.detail = detail


def assert_safe_http_payload(payload: Any, *, path: str = "payload") -> None:
    """Recursively reject fields that would leak benchmark labels to the API."""

    if isinstance(payload, Mapping):
        for key, value in payload.items():
            normalized = str(key).strip().lower()
            child_path = f"{path}.{key}"
            if normalized in FORBIDDEN_PAYLOAD_KEYS:
                raise UnsafePayloadError(
                    f"Benchmark-only field {key!r} is forbidden in HTTP payloads "
                    f"({child_path})"
                )
            assert_safe_http_payload(value, path=child_path)
    elif isinstance(payload, (list, tuple, set, frozenset)):
        for index, value in enumerate(payload):
            assert_safe_http_payload(value, path=f"{path}[{index}]")


@dataclass(frozen=True)
class HttpAdapterConfig:
    base_url: str
    timeout_seconds: float = 30.0
    parse_timeout_seconds: float = 600.0
    poll_interval_seconds: float = 1.0
    checkpoint_path: Path | None = None

    def __post_init__(self) -> None:
        base_url = self.base_url.strip().rstrip("/")
        if not base_url:
            raise ValueError("base_url must not be empty")
        if self.timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        if self.parse_timeout_seconds <= 0:
            raise ValueError("parse_timeout_seconds must be positive")
        if self.poll_interval_seconds < 0:
            raise ValueError("poll_interval_seconds must not be negative")
        object.__setattr__(self, "base_url", base_url)
        if self.checkpoint_path is not None:
            object.__setattr__(
                self,
                "checkpoint_path",
                Path(self.checkpoint_path).expanduser().resolve(),
            )


class _PredictionCheckpoint:
    """A small unique-key JSONL store that supports safe retry/upsert."""

    def __init__(self, path: Path, key: str, *, resume: bool) -> None:
        self.path = path
        self.key = key
        self.records: OrderedDict[str, dict[str, Any]] = OrderedDict()
        if resume and path.is_file():
            self._load()
        elif not resume and path.exists() and not path.is_file():
            raise EvaluationAdapterError(f"Prediction output is not a file: {path}")

    def _load(self) -> None:
        try:
            with self.path.open("r", encoding="utf-8") as stream:
                for line_number, line in enumerate(stream, start=1):
                    if not line.strip():
                        continue
                    value = json.loads(line)
                    if not isinstance(value, dict):
                        raise EvaluationAdapterError(
                            f"Checkpoint record must be an object: "
                            f"{self.path}:{line_number}"
                        )
                    identifier = str(value.get(self.key) or "")
                    if not identifier:
                        raise EvaluationAdapterError(
                            f"Checkpoint record is missing {self.key}: "
                            f"{self.path}:{line_number}"
                        )
                    # Older interrupted runs may contain duplicates. Keeping only the
                    # latest entry makes the rewritten file acceptable to the scorer.
                    self.records[identifier] = value
        except (OSError, UnicodeError, json.JSONDecodeError) as error:
            raise EvaluationAdapterError(
                f"Cannot load checkpoint {self.path}: {error}"
            ) from error

    def get(self, identifier: str) -> dict[str, Any] | None:
        return self.records.get(identifier)

    def upsert(self, record: Mapping[str, Any]) -> None:
        identifier = str(record.get(self.key) or "")
        if not identifier:
            raise EvaluationAdapterError(
                f"Prediction record is missing checkpoint key {self.key}"
            )
        self.records[identifier] = dict(record)
        self.flush()

    def flush(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_name(f".{self.path.name}.tmp")
        try:
            with temporary.open("w", encoding="utf-8", newline="\n") as stream:
                for record in self.records.values():
                    stream.write(
                        json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n"
                    )
            temporary.replace(self.path)
        except OSError as error:
            raise EvaluationAdapterError(
                f"Cannot write checkpoint {self.path}: {error}"
            ) from error
        finally:
            if temporary.exists():
                temporary.unlink(missing_ok=True)


def _prediction_succeeded(record: Mapping[str, Any] | None) -> bool:
    prediction = record.get("prediction") if record else None
    return bool(
        record
        and not record.get("error")
        and isinstance(prediction, dict)
        and prediction
    )


def _resume_prediction_succeeded(record: Mapping[str, Any] | None) -> bool:
    return bool(
        _prediction_succeeded(record)
        and record
        and record.get("confirmed") is True
        and record.get("system_resume_id")
        and record.get("stage") == "confirmed"
    )


def _error_value(error: Exception) -> dict[str, str]:
    return {"type": type(error).__name__, "message": str(error)}


def _write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp")
    try:
        temporary.write_text(
            json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        temporary.replace(path)
    except OSError as error:
        raise EvaluationAdapterError(f"Cannot write JSON file {path}: {error}") from error
    finally:
        if temporary.exists():
            temporary.unlink(missing_ok=True)


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _manifest_records(
    manifest: str | Path | Iterable[Mapping[str, Any]] | Mapping[str, Any],
) -> list[dict[str, Any]]:
    if isinstance(manifest, (str, Path)):
        path = Path(manifest).expanduser().resolve()
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as error:
            raise EvaluationAdapterError(
                f"Cannot load resume file manifest {path}: {error}"
            ) from error
    else:
        value = manifest

    if isinstance(value, Mapping):
        if isinstance(value.get("files"), list):
            value = value["files"]
        elif all(isinstance(item, Mapping) for item in value.values()):
            value = [
                {"resume_id": key, **dict(item)}
                for key, item in value.items()
            ]
        else:
            raise EvaluationAdapterError(
                "Resume file manifest object must contain a 'files' array or an ID map"
            )
    if isinstance(value, (str, bytes)) or not isinstance(value, Iterable):
        raise EvaluationAdapterError("Resume file manifest must be an array of objects")

    records: list[dict[str, Any]] = []
    for index, item in enumerate(value):
        if not isinstance(item, Mapping):
            raise EvaluationAdapterError(
                f"Resume file manifest item {index} must be an object"
            )
        records.append(dict(item))
    return records


def _read_json_object(path: Path, label: str) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise EvaluationAdapterError(f"Cannot load {label} {path}: {error}") from error
    if not isinstance(value, dict):
        raise EvaluationAdapterError(f"{label} must contain a JSON object: {path}")
    return value


def _validate_materialization_contract(
    manifest_path: Path,
    *,
    dataset_id: str | None,
    dataset_sha256: str | None,
    split: str | None,
) -> None:
    expected = {
        "dataset_id": dataset_id,
        "dataset_sha256": dataset_sha256,
        "split": split,
    }
    expected = {key: value for key, value in expected.items() if value is not None}
    if not expected:
        return

    metadata_path = manifest_path.parent / "materialization_run.json"
    if not metadata_path.is_file():
        raise EvaluationAdapterError(
            "Resume file manifest is missing its materialization contract: "
            f"{metadata_path}"
        )
    metadata = _read_json_object(metadata_path, "materialization contract")
    mismatches = [
        key for key, value in expected.items() if metadata.get(key) != value
    ]
    if mismatches:
        details = ", ".join(
            f"{key}={metadata.get(key)!r} (expected {expected[key]!r})"
            for key in mismatches
        )
        raise EvaluationAdapterError(
            "Resume materialization contract does not match this evaluation run "
            f"({metadata_path}): {details}"
        )


def _resolve_manifest_document_path(
    path_value: Any,
    *,
    manifest_directory: Path | None,
    resume_id: str,
) -> Path:
    raw_path = Path(str(path_value)).expanduser()
    if manifest_directory is not None and not raw_path.is_absolute():
        raw_path = manifest_directory / raw_path
    path = raw_path.resolve()
    if manifest_directory is not None:
        try:
            path.relative_to(manifest_directory)
        except ValueError as error:
            raise EvaluationAdapterError(
                "Materialized resume path escapes the manifest directory for "
                f"{resume_id}: {path}"
            ) from error
    return path


class RolePulseHttpAdapter:
    """Collect blind benchmark predictions through the public RolePulse API."""

    def __init__(
        self,
        config: HttpAdapterConfig,
        *,
        client: Any | None = None,
        sleep: Callable[[float], None] | None = None,
        monotonic: Callable[[], float] | None = None,
    ) -> None:
        self.config = config
        self._client = client
        self._owns_client = False
        self._sleep = sleep or time.sleep
        self._monotonic = monotonic or time.monotonic

    @property
    def api_base_url(self) -> str:
        if self.config.base_url.endswith("/api/v1"):
            return self.config.base_url
        return f"{self.config.base_url}/api/v1"

    def _url(self, path: str) -> str:
        return f"{self.api_base_url}/{path.lstrip('/')}"

    def _get_client(self) -> Any:
        if self._client is None:
            # Deliberately lazy: validation/scoring can run without the HTTP extra.
            try:
                import httpx  # type: ignore
            except ImportError as error:
                raise EvaluationAdapterError(
                    "HTTP collection requires the optional 'httpx' dependency"
                ) from error
            self._client = httpx.Client(
                timeout=self.config.timeout_seconds,
                follow_redirects=True,
            )
            self._owns_client = True
        return self._client

    def close(self) -> None:
        if self._owns_client and self._client is not None:
            self._client.close()
        self._client = None
        self._owns_client = False

    def __enter__(self) -> "RolePulseHttpAdapter":
        self._get_client()
        return self

    def __exit__(self, *_: Any) -> None:
        self.close()

    def _raw_request(self, method: str, path: str, **kwargs: Any) -> Any:
        for field in ("json", "data", "params"):
            if field in kwargs:
                assert_safe_http_payload(kwargs[field], path=field)
        try:
            return self._get_client().request(method, self._url(path), **kwargs)
        except EvaluationAdapterError:
            raise
        except Exception as error:
            raise EvaluationAdapterError(
                f"{method.upper()} {self._url(path)} failed: {error}"
            ) from error

    @staticmethod
    def _response_json(response: Any) -> Any:
        try:
            return response.json()
        except Exception as error:
            text = str(getattr(response, "text", ""))[:500]
            raise EvaluationAdapterError(
                f"HTTP response is not valid JSON: {text or error}"
            ) from error

    def _successful_json(self, method: str, path: str, **kwargs: Any) -> Any:
        response = self._raw_request(method, path, **kwargs)
        payload = self._response_json(response)
        status_code = int(getattr(response, "status_code", 0))
        if status_code < 200 or status_code >= 300:
            detail = payload
            if isinstance(payload, Mapping):
                detail = payload.get("message") or payload.get("detail") or payload
            raise HttpResponseError(
                method.upper(), self._url(path), status_code, str(detail)[:500]
            )
        if isinstance(payload, Mapping) and "data" in payload:
            return payload["data"]
        return payload

    def register_or_login(
        self,
        *,
        account: str,
        password: str,
        display_name: str = "评测用户",
        consent: bool = True,
        login_type: str = "personal",
        remember_me: bool = False,
    ) -> dict[str, Any]:
        register_payload = {
            "account": account,
            "password": password,
            "display_name": display_name,
            "consent": consent,
        }
        response = self._raw_request(
            "POST", "/auth/register", json=register_payload
        )
        if int(getattr(response, "status_code", 0)) == 409:
            result = self._successful_json(
                "POST",
                "/auth/login",
                json={
                    "account": account,
                    "password": password,
                    "login_type": login_type,
                    "remember_me": remember_me,
                },
            )
        else:
            payload = self._response_json(response)
            status_code = int(getattr(response, "status_code", 0))
            if status_code < 200 or status_code >= 300:
                detail = payload
                if isinstance(payload, Mapping):
                    detail = payload.get("message") or payload.get("detail") or payload
                raise HttpResponseError(
                    "POST",
                    self._url("/auth/register"),
                    status_code,
                    str(detail)[:500],
                )
            result = payload.get("data", payload) if isinstance(payload, Mapping) else payload
        if not isinstance(result, Mapping):
            raise EvaluationAdapterError("Authentication response data must be an object")
        return dict(result)

    def _output_path(self, output_path: str | Path | None, filename: str) -> Path:
        if output_path is not None:
            return Path(output_path).expanduser().resolve()
        if self.config.checkpoint_path is None:
            raise EvaluationAdapterError(
                f"output_path is required when checkpoint_path is not configured ({filename})"
            )
        checkpoint = self.config.checkpoint_path
        if checkpoint.suffix:
            return checkpoint
        return checkpoint / filename

    def collect_jd(
        self,
        records: Iterable[Mapping[str, Any]],
        output_path: str | Path | None = None,
        *,
        resume: bool = True,
    ) -> dict[str, str]:
        destination = self._output_path(output_path, "jd_predictions.jsonl")
        checkpoint = _PredictionCheckpoint(destination, "jd_id", resume=resume)
        items = [dict(item) for item in records]
        for item in items:
            assert_safe_http_payload(item, path="jd_record")

        job_id_map: dict[str, str] = {}
        for item in items:
            jd_id = str(item.get("jd_id") or "")
            if not jd_id:
                raise EvaluationAdapterError("JD input is missing jd_id")
            existing = checkpoint.get(jd_id)
            if _prediction_succeeded(existing):
                system_job_id = str((existing or {}).get("system_job_id") or "")
                if system_job_id:
                    job_id_map[jd_id] = system_job_id
                continue

            raw_text = str(item.get("raw_text") or "").strip()
            if not raw_text:
                raise EvaluationAdapterError(f"JD input has empty raw_text: {jd_id}")
            started = self._monotonic()
            try:
                prediction = self._successful_json(
                    "POST", "/enterprise/jd/analyze", json={"text": raw_text}
                )
                if not isinstance(prediction, Mapping):
                    raise EvaluationAdapterError(
                        f"JD prediction data must be an object: {jd_id}"
                    )
                prediction_value = dict(prediction)
                system_job_id = str(
                    prediction_value.get("job_id")
                    or prediction_value.get("role_id")
                    or ""
                )
                result: dict[str, Any] = {
                    "jd_id": jd_id,
                    "prediction": prediction_value,
                    "latency_ms": round((self._monotonic() - started) * 1000, 3),
                }
                if system_job_id:
                    result["system_job_id"] = system_job_id
                    job_id_map[jd_id] = system_job_id
                checkpoint.upsert(result)
            except UnsafePayloadError:
                raise
            except Exception as error:
                checkpoint.upsert(
                    {
                        "jd_id": jd_id,
                        "error": _error_value(error),
                        "latency_ms": round(
                            (self._monotonic() - started) * 1000, 3
                        ),
                    }
                )
        if not destination.exists():
            checkpoint.flush()
        return job_id_map

    def _poll_parse(self, system_resume_id: str) -> dict[str, Any]:
        deadline = self._monotonic() + self.config.parse_timeout_seconds
        while True:
            value = self._successful_json(
                "GET", f"/resumes/{system_resume_id}/parse-status"
            )
            if not isinstance(value, Mapping):
                raise EvaluationAdapterError(
                    f"Parse status data must be an object: {system_resume_id}"
                )
            status = str(value.get("status") or "").strip().lower()
            if status in {"success", "succeeded", "completed", "complete"}:
                return dict(value)
            if status in {"failed", "error", "cancelled", "canceled"}:
                detail = value.get("error") or value.get("message") or status
                raise EvaluationAdapterError(
                    f"Resume parsing failed for {system_resume_id}: {detail}"
                )
            if self._monotonic() >= deadline:
                raise EvaluationAdapterError(
                    f"Resume parsing timed out after "
                    f"{self.config.parse_timeout_seconds:g}s: {system_resume_id}"
                )
            self._sleep(self.config.poll_interval_seconds)

    def collect_resumes(
        self,
        records: Iterable[Mapping[str, Any]],
        files_manifest: str
        | Path
        | Iterable[Mapping[str, Any]]
        | Mapping[str, Any],
        output_path: str | Path | None = None,
        *,
        resume: bool = True,
        id_map_path: str | Path | None = None,
        expected_dataset_id: str | None = None,
        expected_dataset_sha256: str | None = None,
        expected_split: str | None = None,
    ) -> dict[str, str]:
        destination = self._output_path(output_path, "resume_predictions.jsonl")
        map_destination = (
            Path(id_map_path).expanduser().resolve()
            if id_map_path is not None
            else destination.parent / "resume_id_map.json"
        )
        checkpoint = _PredictionCheckpoint(destination, "resume_id", resume=resume)
        items = [dict(item) for item in records]
        for item in items:
            assert_safe_http_payload(item, path="resume_record")

        manifest_path = (
            Path(files_manifest).expanduser().resolve()
            if isinstance(files_manifest, (str, Path))
            else None
        )
        manifest_directory = manifest_path.parent if manifest_path is not None else None
        if manifest_path is not None:
            _validate_materialization_contract(
                manifest_path,
                dataset_id=expected_dataset_id,
                dataset_sha256=expected_dataset_sha256,
                split=expected_split,
            )
        file_records = _manifest_records(files_manifest)
        files_by_id: dict[str, dict[str, Any]] = {}
        for file_record in file_records:
            resume_id = str(file_record.get("resume_id") or "")
            if not resume_id:
                raise EvaluationAdapterError(
                    "Resume file manifest item is missing resume_id"
                )
            if resume_id in files_by_id:
                raise EvaluationAdapterError(
                    f"Duplicate resume_id in file manifest: {resume_id}"
                )
            expected_sha256 = str(file_record.get("sha256") or "").strip().lower()
            if len(expected_sha256) != 64 or any(
                character not in "0123456789abcdef"
                for character in expected_sha256
            ):
                raise EvaluationAdapterError(
                    f"Resume file manifest requires a valid SHA-256 for {resume_id}"
                )
            expected_size = file_record.get("size_bytes")
            if (
                not isinstance(expected_size, int)
                or isinstance(expected_size, bool)
                or expected_size <= 0
            ):
                raise EvaluationAdapterError(
                    f"Resume file manifest requires a positive size_bytes for {resume_id}"
                )
            files_by_id[resume_id] = file_record

        missing_files: list[str] = []
        resolved_paths: dict[str, Path] = {}
        for item in items:
            resume_id = str(item.get("resume_id") or "")
            if not resume_id:
                raise EvaluationAdapterError("Resume input is missing resume_id")
            existing = checkpoint.get(resume_id)
            # Once upload succeeded, the server-side resume ID is enough to resume
            # parsing/profile/confirmation. Do not require a disposable local source
            # document to remain present after that checkpoint.
            if str((existing or {}).get("system_resume_id") or ""):
                continue
            file_record = files_by_id.get(resume_id)
            path_value = file_record.get("path") if file_record else None
            if not path_value:
                missing_files.append(resume_id)
                continue
            path = _resolve_manifest_document_path(
                path_value,
                manifest_directory=manifest_directory,
                resume_id=resume_id,
            )
            if not path.is_file():
                missing_files.append(f"{resume_id} ({path})")
                continue
            if path.suffix.lower() not in {".pdf", ".doc", ".docx"}:
                raise EvaluationAdapterError(
                    f"Unsupported materialized resume type for {resume_id}: {path.suffix}"
                )
            expected_sha256 = str(file_record["sha256"]).strip().lower()
            actual_sha256 = _sha256_file(path)
            if actual_sha256 != expected_sha256:
                raise EvaluationAdapterError(
                    f"Materialized resume SHA-256 mismatch for {resume_id}: "
                    f"expected {expected_sha256}, got {actual_sha256}"
                )
            expected_size = file_record.get("size_bytes")
            if path.stat().st_size != expected_size:
                raise EvaluationAdapterError(
                    f"Materialized resume size mismatch for {resume_id}: "
                    f"expected {expected_size}, got {path.stat().st_size}"
                )
            resolved_paths[resume_id] = path
        if missing_files:
            raise EvaluationAdapterError(
                "Resume documents are missing before HTTP collection: "
                + ", ".join(missing_files[:10])
            )

        resume_id_map: dict[str, str] = {}
        for item in items:
            resume_id = str(item["resume_id"])
            existing = checkpoint.get(resume_id)
            if _resume_prediction_succeeded(existing):
                resume_id_map[resume_id] = str(existing["system_resume_id"])
                continue

            state: dict[str, Any] = dict(existing or {"resume_id": resume_id})
            state.pop("error", None)
            started = self._monotonic()
            try:
                system_resume_id = str(state.get("system_resume_id") or "")
                if not system_resume_id:
                    document_path = resolved_paths[resume_id]
                    content_type = (
                        mimetypes.guess_type(document_path.name)[0]
                        or "application/octet-stream"
                    )
                    with document_path.open("rb") as stream:
                        upload = self._successful_json(
                            "POST",
                            "/resumes",
                            data={"storage_policy": "private"},
                            files={
                                "file": (
                                    document_path.name,
                                    stream,
                                    content_type,
                                )
                            },
                        )
                    if not isinstance(upload, Mapping):
                        raise EvaluationAdapterError(
                            f"Resume upload data must be an object: {resume_id}"
                        )
                    system_resume_id = str(upload.get("resume_id") or "")
                    if not system_resume_id:
                        raise EvaluationAdapterError(
                            f"Resume upload response has no resume_id: {resume_id}"
                        )
                    state.update(
                        {
                            "resume_id": resume_id,
                            "system_resume_id": system_resume_id,
                            "stage": "uploaded",
                        }
                    )
                    checkpoint.upsert(state)

                if not (
                    isinstance(state.get("prediction"), dict)
                    and state.get("prediction")
                ):
                    self._successful_json(
                        "POST", f"/resumes/{system_resume_id}/parse"
                    )
                    state["stage"] = "parsing"
                    checkpoint.upsert(state)
                    state["parse_status"] = self._poll_parse(system_resume_id)
                    profile = self._successful_json(
                        "GET", f"/resumes/{system_resume_id}/profile"
                    )
                    if not isinstance(profile, Mapping):
                        raise EvaluationAdapterError(
                            f"Resume profile data must be an object: {resume_id}"
                        )
                    # Persist the untouched prediction before confirmation. A crash or
                    # confirmation failure must never lose the system's blind output.
                    state.update(
                        {
                            "prediction": dict(profile),
                            "stage": "profile_captured",
                            "latency_ms": round(
                                (self._monotonic() - started) * 1000, 3
                            ),
                        }
                    )
                    checkpoint.upsert(state)

                confirmation = self._successful_json(
                    "POST",
                    f"/resumes/{system_resume_id}/confirm",
                    json={"confirmed": True},
                )
                state.update(
                    {
                        "confirmed": True,
                        "stage": "confirmed",
                        "latency_ms": round(
                            (self._monotonic() - started) * 1000, 3
                        ),
                    }
                )
                if isinstance(confirmation, Mapping):
                    state["confirmation"] = dict(confirmation)
                checkpoint.upsert(state)
                resume_id_map[resume_id] = system_resume_id
                _write_json(map_destination, resume_id_map)
            except UnsafePayloadError:
                raise
            except Exception as error:
                state.update(
                    {
                        "resume_id": resume_id,
                        "error": _error_value(error),
                        "latency_ms": round(
                            (self._monotonic() - started) * 1000, 3
                        ),
                    }
                )
                checkpoint.upsert(state)
        if not destination.exists():
            checkpoint.flush()
        _write_json(map_destination, resume_id_map)
        return resume_id_map

    @staticmethod
    def _system_job_mapping(
        pair: Mapping[str, Any], raw_mapping: Any
    ) -> tuple[str, str | None]:
        if isinstance(raw_mapping, Mapping):
            job_id = str(
                raw_mapping.get("system_job_id") or raw_mapping.get("job_id") or ""
            )
            version_id = str(
                raw_mapping.get("system_job_version_id")
                or raw_mapping.get("job_version_id")
                or ""
            )
            return job_id, version_id or None
        return str(raw_mapping or ""), None

    @staticmethod
    def _system_resume_mapping(raw_mapping: Any) -> str:
        if isinstance(raw_mapping, Mapping):
            return str(
                raw_mapping.get("system_resume_id")
                or raw_mapping.get("resume_id")
                or ""
            )
        return str(raw_mapping or "")

    def collect_matches(
        self,
        pair_manifest: Iterable[Mapping[str, Any]],
        job_id_map: Mapping[str, Any],
        resume_id_map: Mapping[str, Any],
        output_path: str | Path | None = None,
        *,
        resume: bool = True,
    ) -> None:
        destination = self._output_path(output_path, "matching_predictions.jsonl")
        pairs = [dict(item) for item in pair_manifest]

        resolved: list[tuple[dict[str, Any], str, str | None, str]] = []
        missing: list[str] = []
        seen_case_ids: set[str] = set()
        for pair in pairs:
            # Reject callers that accidentally pass matching_gold records instead of
            # BenchmarkDataset.public_pair_manifest().
            assert_safe_http_payload(pair, path="pair_manifest")
            case_id = str(pair.get("case_id") or "")
            dataset_job_id = str(pair.get("job_id") or "")
            dataset_resume_id = str(pair.get("resume_id") or "")
            if not case_id or not dataset_job_id or not dataset_resume_id:
                raise EvaluationAdapterError(
                    "Each matching pair requires case_id, job_id, and resume_id"
                )
            if case_id in seen_case_ids:
                raise EvaluationAdapterError(
                    f"Duplicate case_id in pair manifest: {case_id}"
                )
            seen_case_ids.add(case_id)
            system_job_id, system_version_id = self._system_job_mapping(
                pair, job_id_map.get(dataset_job_id)
            )
            system_resume_id = self._system_resume_mapping(
                resume_id_map.get(dataset_resume_id)
            )
            if not system_job_id:
                missing.append(f"job:{dataset_job_id}")
            if not system_resume_id:
                missing.append(f"resume:{dataset_resume_id}")
            resolved.append(
                (pair, system_job_id, system_version_id, system_resume_id)
            )
        if missing:
            unique = list(dict.fromkeys(missing))
            raise MissingIdMappingError(
                "Missing system ID mapping(s); no match requests were sent: "
                + ", ".join(unique[:20])
            )

        checkpoint = _PredictionCheckpoint(destination, "case_id", resume=resume)
        for pair, system_job_id, system_version_id, system_resume_id in resolved:
            case_id = str(pair["case_id"])
            if _prediction_succeeded(checkpoint.get(case_id)):
                continue
            request_payload: dict[str, Any] = {
                "resume_id": system_resume_id,
                "job_id": system_job_id,
            }
            if system_version_id:
                request_payload["job_version_id"] = system_version_id
            started = self._monotonic()
            try:
                prediction = self._successful_json(
                    "POST", "/matches", json=request_payload
                )
                if not isinstance(prediction, Mapping):
                    raise EvaluationAdapterError(
                        f"Matching prediction data must be an object: {case_id}"
                    )
                checkpoint.upsert(
                    {
                        "case_id": case_id,
                        "job_id": pair["job_id"],
                        "resume_id": pair["resume_id"],
                        "system_job_id": system_job_id,
                        "system_resume_id": system_resume_id,
                        "prediction": dict(prediction),
                        "latency_ms": round(
                            (self._monotonic() - started) * 1000, 3
                        ),
                    }
                )
            except UnsafePayloadError:
                raise
            except Exception as error:
                checkpoint.upsert(
                    {
                        "case_id": case_id,
                        "job_id": pair["job_id"],
                        "resume_id": pair["resume_id"],
                        "system_job_id": system_job_id,
                        "system_resume_id": system_resume_id,
                        "error": _error_value(error),
                        "latency_ms": round(
                            (self._monotonic() - started) * 1000, 3
                        ),
                    }
                )
        if not destination.exists():
            checkpoint.flush()


__all__ = [
    "EvaluationAdapterError",
    "FORBIDDEN_PAYLOAD_KEYS",
    "HttpAdapterConfig",
    "HttpResponseError",
    "MissingIdMappingError",
    "RolePulseHttpAdapter",
    "UnsafePayloadError",
    "assert_safe_http_payload",
]
