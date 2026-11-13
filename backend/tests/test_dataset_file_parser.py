from pathlib import Path

import fitz

from app.services.data_governance import parsers
from app.services.data_governance.parsers import DatasetFileParser
from app.services.talent_profile.document_parser import ExtractedDocument


def test_pdf_uses_native_text_before_ocr(tmp_path: Path) -> None:
    pdf_path = tmp_path / "jd.pdf"
    document = fitz.open()
    page = document.new_page()
    page.insert_text(
        (72, 72),
        "Frontend Developer Vue TypeScript component architecture testing " * 3,
    )
    document.save(pdf_path)
    document.close()

    records = DatasetFileParser().parse("pdf", pdf_path.read_bytes())

    assert records[0]["source_name"] == "upload:pdf"
    assert records[0]["extraction_method"] == "pdf-native-text"
    assert records[0]["ocr_used"] is False
    assert "Frontend Developer" in records[0]["raw_text"]


def test_docx_upload_extracts_paragraphs_and_tables() -> None:
    path = Path(__file__).parent / "fixtures/resumes/synthetic_01.docx"

    records = DatasetFileParser().parse("docx", path.read_bytes())

    assert records[0]["source_name"] == "upload:docx"
    assert records[0]["extraction_method"] == "docx-python-docx"
    assert records[0]["ocr_used"] is False
    assert "Python" in records[0]["raw_text"]


def test_image_upload_uses_ocr_result(monkeypatch) -> None:
    monkeypatch.setattr(
        parsers,
        "extract_image",
        lambda path: ExtractedDocument("前端开发 Vue TypeScript", "image-rapidocr"),
    )

    records = DatasetFileParser().parse("png", b"fake-image")

    assert records == [
        {
            "raw_text": "前端开发 Vue TypeScript",
            "source_name": "upload:image",
            "job_id": "image_1",
            "extraction_method": "image-rapidocr",
            "ocr_used": True,
        }
    ]
