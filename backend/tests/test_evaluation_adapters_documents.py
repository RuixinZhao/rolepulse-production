from __future__ import annotations

import importlib.util
import hashlib
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from app.evaluation.adapters import (
    EvaluationAdapterError,
    HttpAdapterConfig,
    MissingIdMappingError,
    RolePulseHttpAdapter,
    UnsafePayloadError,
    assert_safe_http_payload,
)
from app.evaluation.documents import (
    MissingDocumentDependencyError,
    materialize_resume_documents,
)


class FakeResponse:
    def __init__(self, status_code: int, payload: object) -> None:
        self.status_code = status_code
        self.payload = payload
        self.text = json.dumps(payload, ensure_ascii=False)

    def json(self) -> object:
        return self.payload


class FakeClient:
    def __init__(self, responses: list[object]) -> None:
        self.responses = list(responses)
        self.calls: list[tuple[str, str, dict]] = []

    def request(self, method: str, url: str, **kwargs: object) -> FakeResponse:
        self.calls.append((method, url, dict(kwargs)))
        if not self.responses:
            raise AssertionError(f"Unexpected HTTP request: {method} {url}")
        response = self.responses.pop(0)
        if callable(response):
            response = response(method, url, kwargs)
        if not isinstance(response, FakeResponse):
            raise AssertionError(f"Invalid fake response: {response!r}")
        return response


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def manifest_entry(resume_id: str, path: Path) -> dict:
    return {
        "resume_id": resume_id,
        "path": str(path),
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "size_bytes": path.stat().st_size,
    }


class EvaluationAdapterTests(unittest.TestCase):
    def test_forbidden_fields_are_rejected_recursively(self) -> None:
        for key in ("gold", "reference_rule", "scenario", "generation_scenario"):
            with self.subTest(key=key), self.assertRaises(UnsafePayloadError):
                assert_safe_http_payload({"outer": [{"nested": {key: "secret"}}]})
        assert_safe_http_payload({"case_id": "CASE-1", "metadata": {"safe": True}})

    def test_module_import_does_not_require_httpx(self) -> None:
        import app.evaluation.adapters as adapters

        module_name = "_evaluation_adapters_without_httpx"
        spec = importlib.util.spec_from_file_location(module_name, adapters.__file__)
        self.assertIsNotNone(spec)
        self.assertIsNotNone(spec.loader if spec else None)
        module = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
        with patch.dict(sys.modules, {module_name: module, "httpx": None}):
            spec.loader.exec_module(module)  # type: ignore[union-attr]
        self.assertTrue(hasattr(module, "RolePulseHttpAdapter"))

    def test_register_conflict_falls_back_to_login_on_same_client(self) -> None:
        client = FakeClient(
            [
                FakeResponse(409, {"message": "already registered"}),
                FakeResponse(200, {"data": {"user": {"id": "user-1"}}}),
            ]
        )
        adapter = RolePulseHttpAdapter(
            HttpAdapterConfig("http://localhost:5172"), client=client
        )
        result = adapter.register_or_login(
            account="benchmark@example.com", password="RolePulse2026!"
        )
        self.assertEqual(result["user"]["id"], "user-1")
        self.assertEqual(
            [call[1].rsplit("/", 2)[-2:] for call in client.calls],
            [["auth", "register"], ["auth", "login"]],
        )

    def test_jd_checkpoint_skips_success_and_replaces_failed_record(self) -> None:
        with TemporaryDirectory() as temporary:
            output = Path(temporary) / "jd_predictions.jsonl"
            output.write_text(
                json.dumps(
                    {
                        "jd_id": "JOB-1",
                        "prediction": {"normalized_title": "已完成岗位"},
                    },
                    ensure_ascii=False,
                )
                + "\n"
                + json.dumps(
                    {"jd_id": "JOB-2", "error": {"message": "retry"}},
                    ensure_ascii=False,
                )
                + "\n"
                + json.dumps(
                    {"jd_id": "JOB-3", "prediction": {}},
                    ensure_ascii=False,
                )
                + "\n",
                encoding="utf-8",
            )
            client = FakeClient(
                [
                    FakeResponse(
                        200,
                        {"data": {"normalized_title": "重试成功岗位"}},
                    ),
                    FakeResponse(
                        200,
                        {"data": {"normalized_title": "空预测重试成功"}},
                    ),
                ]
            )
            adapter = RolePulseHttpAdapter(
                HttpAdapterConfig("http://localhost:5172"),
                client=client,
                monotonic=lambda: 1.0,
            )
            adapter.collect_jd(
                [
                    {"jd_id": "JOB-1", "raw_text": "岗位描述一，长度足够测试"},
                    {"jd_id": "JOB-2", "raw_text": "岗位描述二，长度足够测试"},
                    {"jd_id": "JOB-3", "raw_text": "岗位描述三，长度足够测试"},
                ],
                output,
            )
            rows = read_jsonl(output)
            self.assertEqual(len(rows), 3)
            self.assertEqual(len(client.calls), 2)
            self.assertEqual(rows[1]["prediction"]["normalized_title"], "重试成功岗位")
            self.assertNotIn("error", rows[1])
            self.assertEqual(rows[2]["prediction"]["normalized_title"], "空预测重试成功")

    def test_resume_flow_persists_profile_before_confirming(self) -> None:
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            document = root / "RES-1.docx"
            document.write_bytes(b"PK\x03\x04synthetic-test-document")
            output = root / "resume_predictions.jsonl"

            def confirm_after_checkpoint(
                method: str, url: str, kwargs: object
            ) -> FakeResponse:
                rows = read_jsonl(output)
                self.assertEqual(rows[0]["stage"], "profile_captured")
                self.assertEqual(rows[0]["prediction"]["name"], "虚构候选人")
                self.assertNotIn("gold", json.dumps(kwargs, ensure_ascii=False))
                return FakeResponse(200, {"data": {"confirmed": True}})

            client = FakeClient(
                [
                    FakeResponse(201, {"data": {"resume_id": "resume-system-1"}}),
                    FakeResponse(202, {"data": {"status": "pending"}}),
                    FakeResponse(200, {"data": {"status": "success"}}),
                    FakeResponse(200, {"data": {"name": "虚构候选人"}}),
                    confirm_after_checkpoint,
                ]
            )
            adapter = RolePulseHttpAdapter(
                HttpAdapterConfig("http://localhost:5172", poll_interval_seconds=0),
                client=client,
                monotonic=lambda: 1.0,
                sleep=lambda _: None,
            )
            mapping = adapter.collect_resumes(
                [{"resume_id": "RES-1", "raw_text": "虚构简历"}],
                [manifest_entry("RES-1", document)],
                output,
            )
            self.assertEqual(mapping, {"RES-1": "resume-system-1"})
            rows = read_jsonl(output)
            self.assertEqual(len(rows), 1)
            self.assertTrue(rows[0]["confirmed"])
            self.assertEqual(rows[0]["stage"], "confirmed")
            self.assertEqual(
                [(method, url.split("/api/v1")[-1]) for method, url, _ in client.calls],
                [
                    ("POST", "/resumes"),
                    ("POST", "/resumes/resume-system-1/parse"),
                    ("GET", "/resumes/resume-system-1/parse-status"),
                    ("GET", "/resumes/resume-system-1/profile"),
                    ("POST", "/resumes/resume-system-1/confirm"),
                ],
            )
            saved_map = json.loads((root / "resume_id_map.json").read_text())
            self.assertEqual(saved_map, mapping)

    def test_resume_manifest_hash_mismatch_is_rejected_before_upload(self) -> None:
        client = FakeClient([])
        adapter = RolePulseHttpAdapter(
            HttpAdapterConfig("http://localhost:5172"), client=client
        )
        with TemporaryDirectory() as temporary:
            document = Path(temporary) / "RES-1.docx"
            document.write_bytes(b"PK\x03\x04synthetic-test-document")
            with self.assertRaisesRegex(
                EvaluationAdapterError,
                "SHA-256 mismatch",
            ):
                adapter.collect_resumes(
                    [{"resume_id": "RES-1", "raw_text": "虚构简历"}],
                    [{
                        "resume_id": "RES-1",
                        "path": str(document),
                        "sha256": "0" * 64,
                        "size_bytes": document.stat().st_size,
                    }],
                    Path(temporary) / "resume_predictions.jsonl",
                )
        self.assertEqual(client.calls, [])

    def test_resume_manifest_requires_hash_and_size(self) -> None:
        client = FakeClient([])
        adapter = RolePulseHttpAdapter(
            HttpAdapterConfig("http://localhost:5172"), client=client
        )
        with TemporaryDirectory() as temporary:
            document = Path(temporary) / "RES-1.docx"
            document.write_bytes(b"PK\x03\x04synthetic-test-document")
            with self.assertRaisesRegex(
                EvaluationAdapterError,
                "requires a valid SHA-256",
            ):
                adapter.collect_resumes(
                    [{"resume_id": "RES-1", "raw_text": "虚构简历"}],
                    [{"resume_id": "RES-1", "path": str(document)}],
                    Path(temporary) / "resume_predictions.jsonl",
                )
        self.assertEqual(client.calls, [])

    def test_path_manifest_enforces_materialization_contract_and_directory(self) -> None:
        client = FakeClient([])
        adapter = RolePulseHttpAdapter(
            HttpAdapterConfig("http://localhost:5172"), client=client
        )
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            materialized = root / "materialized"
            materialized.mkdir()
            external = root / "outside.docx"
            external.write_bytes(b"PK\x03\x04outside-test-document")
            manifest = materialized / "resume_files.json"
            manifest.write_text(
                json.dumps([manifest_entry("RES-1", external)]),
                encoding="utf-8",
            )
            (materialized / "materialization_run.json").write_text(
                json.dumps(
                    {
                        "dataset_id": "dataset-v1",
                        "dataset_sha256": "dataset-sha",
                        "split": "dev",
                    }
                ),
                encoding="utf-8",
            )
            with self.assertRaisesRegex(
                EvaluationAdapterError,
                "escapes the manifest directory",
            ):
                adapter.collect_resumes(
                    [{"resume_id": "RES-1", "raw_text": "虚构简历"}],
                    manifest,
                    materialized / "resume_predictions.jsonl",
                    expected_dataset_id="dataset-v1",
                    expected_dataset_sha256="dataset-sha",
                    expected_split="dev",
                )

            (materialized / "materialization_run.json").write_text(
                json.dumps(
                    {
                        "dataset_id": "different-dataset",
                        "dataset_sha256": "dataset-sha",
                        "split": "dev",
                    }
                ),
                encoding="utf-8",
            )
            with self.assertRaisesRegex(
                EvaluationAdapterError,
                "materialization contract does not match",
            ):
                adapter.collect_resumes(
                    [{"resume_id": "RES-1", "raw_text": "虚构简历"}],
                    manifest,
                    materialized / "resume_predictions.jsonl",
                    expected_dataset_id="dataset-v1",
                    expected_dataset_sha256="dataset-sha",
                    expected_split="dev",
                )
        self.assertEqual(client.calls, [])

    def test_successful_resume_checkpoint_does_not_require_source_document(self) -> None:
        client = FakeClient([])
        adapter = RolePulseHttpAdapter(
            HttpAdapterConfig("http://localhost:5172"), client=client
        )
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            output = root / "resume_predictions.jsonl"
            output.write_text(
                json.dumps(
                    {
                        "resume_id": "RES-1",
                        "system_resume_id": "resume-system-1",
                        "prediction": {"name": "已完成候选人"},
                        "confirmed": True,
                        "stage": "confirmed",
                    },
                    ensure_ascii=False,
                )
                + "\n",
                encoding="utf-8",
            )
            manifest = root / "resume_files.json"
            manifest.write_text(
                json.dumps(
                    [
                        {
                            "resume_id": "RES-1",
                            "path": str(root / "deleted.docx"),
                            "sha256": "0" * 64,
                            "size_bytes": 123,
                        }
                    ]
                ),
                encoding="utf-8",
            )
            (root / "materialization_run.json").write_text(
                json.dumps(
                    {
                        "dataset_id": "dataset-v1",
                        "dataset_sha256": "dataset-sha",
                        "split": "dev",
                    }
                ),
                encoding="utf-8",
            )

            mapping = adapter.collect_resumes(
                [{"resume_id": "RES-1", "raw_text": "虚构简历"}],
                manifest,
                output,
                expected_dataset_id="dataset-v1",
                expected_dataset_sha256="dataset-sha",
                expected_split="dev",
            )

        self.assertEqual(mapping, {"RES-1": "resume-system-1"})
        self.assertEqual(client.calls, [])

    def test_matching_requires_all_id_maps_before_first_request(self) -> None:
        client = FakeClient([])
        adapter = RolePulseHttpAdapter(
            HttpAdapterConfig("http://localhost:5172"), client=client
        )
        pairs = [
            {
                "case_id": "CASE-1",
                "job_id": "JOB-1",
                "job_version_id": "JOB-1-V1",
                "resume_id": "RES-1",
                "split": "blind_test",
            }
        ]
        with TemporaryDirectory() as temporary, self.assertRaises(
            MissingIdMappingError
        ):
            adapter.collect_matches(
                pairs,
                job_id_map={},
                resume_id_map={"RES-1": "resume-system-1"},
                output_path=Path(temporary) / "matching_predictions.jsonl",
            )
        self.assertEqual(client.calls, [])

    def test_matching_rejects_gold_manifest_before_request(self) -> None:
        client = FakeClient([])
        adapter = RolePulseHttpAdapter(
            HttpAdapterConfig("http://localhost:5172"), client=client
        )
        with TemporaryDirectory() as temporary, self.assertRaises(UnsafePayloadError):
            adapter.collect_matches(
                [
                    {
                        "case_id": "CASE-1",
                        "job_id": "JOB-1",
                        "resume_id": "RES-1",
                        "gold": {"label": "high"},
                    }
                ],
                {"JOB-1": "role-1"},
                {"RES-1": "resume-1"},
                Path(temporary) / "matching_predictions.jsonl",
            )
        self.assertEqual(client.calls, [])


class DocumentFastModeTests(unittest.TestCase):
    def test_fast_mode_writes_uploadable_docx_and_manifest(self) -> None:
        records = [
            {
                "resume_id": "RES-DOCX",
                "raw_text": "姓名：林测试\n技能：Python",
                "document_format": "searchable_pdf",
            },
            {
                "resume_id": "RES-TEXT",
                "raw_text": "Name: Alex Test\nSkill: SQL",
                "document_format": "plain_text",
            },
        ]
        with TemporaryDirectory() as temporary:
            output = materialize_resume_documents(records, temporary, mode="fast")
            self.assertEqual(len(output), 2)
            self.assertEqual(output[0]["materialized_format"], "fast_docx")
            self.assertEqual(
                output[1]["materialized_format"], "plain_text_wrapped_docx"
            )
            for item in output:
                path = Path(item["path"])
                self.assertEqual(path.suffix, ".docx")
                self.assertEqual(path.read_bytes()[:2], b"PK")
                self.assertEqual(len(item["sha256"]), 64)
            manifest = json.loads(
                (Path(temporary) / "resume_files.json").read_text(encoding="utf-8")
            )
            self.assertEqual(manifest, output)


class DocumentDependencyTests(unittest.TestCase):
    def test_faithful_pdf_dependency_error_is_clear(self) -> None:
        from app.evaluation import documents

        with TemporaryDirectory() as temporary, patch.object(
            documents,
            "_require_fitz",
            side_effect=MissingDocumentDependencyError(
                "PDF materialization requires PyMuPDF"
            ),
        ), self.assertRaisesRegex(MissingDocumentDependencyError, "PyMuPDF"):
            materialize_resume_documents(
                [
                    {
                        "resume_id": "RES-PDF",
                        "raw_text": "姓名：PDF测试",
                        "document_format": "searchable_pdf",
                    }
                ],
                temporary,
                mode="faithful",
            )


@unittest.skipUnless(
    importlib.util.find_spec("pymupdf") is not None
    or importlib.util.find_spec("fitz") is not None,
    "PyMuPDF is not installed in this test environment",
)
class DocumentFaithfulPdfTests(unittest.TestCase):
    def test_faithful_pdfs_have_expected_text_layers(self) -> None:
        try:
            import pymupdf as fitz  # type: ignore
        except ImportError:
            import fitz  # type: ignore

        records = [
            {
                "resume_id": "RES-SEARCHABLE",
                "raw_text": "姓名：可搜索测试\n技能：Python SQL",
                "document_format": "searchable_pdf",
            },
            {
                "resume_id": "RES-COLUMNS",
                "raw_text": "姓名：双栏测试\n技能：Java\n项目：自动化评测",
                "document_format": "two_column_pdf",
            },
            {
                "resume_id": "RES-SCANNED",
                "raw_text": "姓名：扫描测试\n技能：OCR",
                "document_format": "scanned_pdf",
            },
        ]
        with TemporaryDirectory() as temporary:
            output = materialize_resume_documents(records, temporary, mode="faithful")
            by_id = {item["resume_id"]: item for item in output}
            for item in output:
                self.assertEqual(Path(item["path"]).read_bytes()[:4], b"%PDF")
            for resume_id in ("RES-SEARCHABLE", "RES-COLUMNS"):
                with fitz.open(by_id[resume_id]["path"]) as document:
                    extracted = "".join(page.get_text() for page in document)
                self.assertGreater(len(extracted.strip()), 5)
                self.assertLess(Path(by_id[resume_id]["path"]).stat().st_size, 2_000_000)
            with fitz.open(by_id["RES-COLUMNS"]["path"]) as document:
                text_blocks = [
                    block
                    for page in document
                    for block in page.get_text("blocks")
                    if str(block[4]).strip()
                ]
            self.assertTrue(any(float(block[0]) < 250 for block in text_blocks))
            self.assertTrue(any(float(block[0]) > 250 for block in text_blocks))
            with fitz.open(by_id["RES-SCANNED"]["path"]) as document:
                extracted = "".join(page.get_text() for page in document)
                image_count = sum(len(page.get_images(full=True)) for page in document)
            self.assertEqual(extracted.strip(), "")
            self.assertGreater(image_count, 0)


if __name__ == "__main__":
    unittest.main()
