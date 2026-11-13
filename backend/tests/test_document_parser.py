from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

import pytest

from app.services.talent_profile import document_parser
from app.services.talent_profile.document_parser import (
    DocumentSecurityError,
    extract_document,
    inspect_docx_archive,
)


def _write_archive(path: Path, text: str, extra_name: str | None = None) -> None:
    with ZipFile(path, "w", compression=ZIP_DEFLATED) as archive:
        archive.writestr("word/document.xml", text)
        if extra_name:
            archive.writestr(extra_name, "unsafe")


def test_docx_archive_limits_and_text_extraction() -> None:
    path = Path(__file__).parent / "fixtures/resumes/synthetic_01.docx"

    report = inspect_docx_archive(path)
    extracted = extract_document(path)

    assert report["check"] == "docx_archive_limits"
    assert "Python" in extracted.text
    assert extracted.method in {"docx-python-docx", "docx-xml-fallback"}


def test_docx_rejects_path_traversal(tmp_path: Path) -> None:
    path = tmp_path / "unsafe.docx"
    _write_archive(path, "candidate", "../payload.bin")

    with pytest.raises(DocumentSecurityError, match="unsafe archive path"):
        inspect_docx_archive(path)


def test_docx_rejects_excessive_uncompressed_size(tmp_path: Path) -> None:
    path = tmp_path / "oversized.docx"
    _write_archive(path, "x" * 256)

    with pytest.raises(DocumentSecurityError, match="decompressed size"):
        inspect_docx_archive(path, max_total_bytes=64, max_compression_ratio=1000)


def test_docx_uses_embedded_image_ocr_when_native_text_is_empty(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "image-only.docx"
    _write_archive(
        path,
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        "<w:body><w:p /></w:body></w:document>",
    )
    monkeypatch.setattr(document_parser, "_ocr_docx_images", lambda _: "岗位截图 OCR 文本")

    extracted = extract_document(path)

    assert extracted.text == "岗位截图 OCR 文本"
    assert extracted.method == "docx-embedded-image-rapidocr"
