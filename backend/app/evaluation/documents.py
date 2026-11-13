from __future__ import annotations

from collections.abc import Iterable, Mapping
import hashlib
import json
import os
from pathlib import Path
import re
from typing import Any, Literal
import unicodedata
from xml.sax.saxutils import escape
import zipfile


MaterializationMode = Literal["fast", "faithful"]


class DocumentMaterializationError(RuntimeError):
    """Raised when a benchmark resume cannot be materialized safely."""


class MissingDocumentDependencyError(DocumentMaterializationError):
    """Raised when an optional document-generation dependency is unavailable."""


def _require_docx() -> tuple[Any, Any, Any]:
    try:
        from docx import Document
        from docx.oxml.ns import qn
        from docx.shared import Inches, Pt
    except ImportError as error:
        raise MissingDocumentDependencyError(
            "DOCX materialization requires the optional 'python-docx' package"
        ) from error
    return Document, qn, (Inches, Pt)


def _require_fitz() -> Any:
    try:
        import pymupdf as fitz  # type: ignore
    except ImportError as error:
        try:
            import fitz  # type: ignore
        except ImportError:
            raise MissingDocumentDependencyError(
                "PDF materialization requires the optional 'PyMuPDF' package"
            ) from error
    return fitz


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _write_json(path: Path, value: Any) -> None:
    temporary = path.with_name(f".{path.name}.tmp")
    try:
        temporary.write_text(
            json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        temporary.replace(path)
    except OSError as error:
        raise DocumentMaterializationError(
            f"Cannot write resume file manifest {path}: {error}"
        ) from error
    finally:
        if temporary.exists():
            temporary.unlink(missing_ok=True)


def _safe_resume_id(value: Any) -> str:
    resume_id = str(value or "").strip()
    if not resume_id:
        raise DocumentMaterializationError("Resume record is missing resume_id")
    if (
        Path(resume_id).name != resume_id
        or resume_id in {".", ".."}
        or not re.fullmatch(r"[A-Za-z0-9_.-]+", resume_id)
    ):
        raise DocumentMaterializationError(f"Unsafe resume_id: {resume_id!r}")
    return resume_id


def _write_docx(path: Path, text: str) -> None:
    try:
        Document, qn, units = _require_docx()
    except MissingDocumentDependencyError:
        _write_minimal_docx(path, text)
        return
    Inches, Pt = units
    document = Document()
    section = document.sections[0]
    section.top_margin = Inches(0.65)
    section.bottom_margin = Inches(0.65)
    section.left_margin = Inches(0.72)
    section.right_margin = Inches(0.72)

    normal = document.styles["Normal"]
    normal.font.name = "Arial"
    normal.font.size = Pt(10.5)
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")

    lines = text.splitlines() or [text]
    for line in lines:
        paragraph = document.add_paragraph()
        paragraph.paragraph_format.space_after = Pt(1.5)
        paragraph.paragraph_format.line_spacing = 1.08
        if line:
            run = paragraph.add_run(line)
            run.font.name = "Arial"
            run._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    try:
        document.save(str(path))
    except (OSError, ValueError) as error:
        raise DocumentMaterializationError(
            f"Cannot create DOCX resume {path.name}: {error}"
        ) from error


def _write_minimal_docx(path: Path, text: str) -> None:
    """Write a valid, uploadable DOCX with only the Python standard library."""

    paragraphs = []
    for line in text.splitlines() or [text]:
        preserved = ' xml:space="preserve"' if line[:1].isspace() or line[-1:].isspace() else ""
        paragraphs.append(
            "<w:p><w:pPr><w:spacing w:after=\"20\" w:line=\"259\" "
            "w:lineRule=\"auto\"/></w:pPr><w:r><w:rPr>"
            "<w:rFonts w:ascii=\"Arial\" w:hAnsi=\"Arial\" "
            "w:eastAsia=\"Microsoft YaHei\"/><w:sz w:val=\"21\"/>"
            f"</w:rPr><w:t{preserved}>{escape(line)}</w:t></w:r></w:p>"
        )
    document_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        "<w:body>"
        + "".join(paragraphs)
        + '<w:sectPr><w:pgSz w:w="12240" w:h="15840"/>'
        '<w:pgMar w:top="936" w:right="1037" w:bottom="936" w:left="1037" '
        'w:header="720" w:footer="720" w:gutter="0"/></w:sectPr>'
        "</w:body></w:document>"
    )
    members = {
        "[Content_Types].xml": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/word/document.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
            "</Types>"
        ),
        "_rels/.rels": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
            'Target="word/document.xml"/></Relationships>'
        ),
        "word/document.xml": document_xml,
    }
    try:
        with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for member, value in members.items():
                archive.writestr(member, value.encode("utf-8"))
    except OSError as error:
        raise DocumentMaterializationError(
            f"Cannot create fallback DOCX resume {path.name}: {error}"
        ) from error


def _find_cjk_font() -> Path:
    configured = os.environ.get("ROLEPULSE_EVALUATION_CJK_FONT")
    if configured:
        path = Path(configured).expanduser().resolve()
        if not path.is_file():
            raise MissingDocumentDependencyError(
                "ROLEPULSE_EVALUATION_CJK_FONT does not point to a readable font: "
                f"{path}"
            )
        return path

    candidates = (
        # macOS
        "/System/Library/Fonts/STHeiti Medium.ttc",
        "/System/Library/Fonts/STHeiti Light.ttc",
        "/System/Library/Fonts/Hiragino Sans GB.ttc",
        "/System/Library/Fonts/PingFang.ttc",
        "/System/Library/Fonts/Supplemental/Songti.ttc",
        # Common Linux images
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJKsc-Regular.otf",
        "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
        "/usr/share/fonts/truetype/arphic/uming.ttc",
        # Windows
        "C:/Windows/Fonts/msyh.ttc",
        "C:/Windows/Fonts/simhei.ttf",
        "C:/Windows/Fonts/simsun.ttc",
    )
    for candidate in candidates:
        path = Path(candidate)
        if path.is_file():
            return path.resolve()
    raise MissingDocumentDependencyError(
        "PDF materialization needs a CJK font. Install Noto Sans CJK or set "
        "ROLEPULSE_EVALUATION_CJK_FONT to a .ttf/.otf/.ttc file"
    )


def _character_width(character: str, font_size: float) -> float:
    if character == "\t":
        return font_size * 2.0
    if character.isspace():
        return font_size * 0.35
    if unicodedata.east_asian_width(character) in {"W", "F"}:
        return font_size
    return font_size * 0.56


def _wrap_text(text: str, max_width: float, font_size: float) -> list[str]:
    output: list[str] = []
    for raw_line in text.splitlines() or [text]:
        if not raw_line:
            output.append("")
            continue
        current: list[str] = []
        width = 0.0
        for character in raw_line.expandtabs(4):
            character_width = _character_width(character, font_size)
            if current and width + character_width > max_width:
                output.append("".join(current).rstrip())
                current = []
                width = 0.0
            current.append(character)
            width += character_width
        output.append("".join(current).rstrip())
    return output


def _new_pdf_page(document: Any, fitz: Any) -> Any:
    return document.new_page(width=595.0, height=842.0)


def _insert_lines(
    page: Any,
    lines: list[str],
    *,
    x: float,
    top: float,
    font_name: str,
    font_path: Path,
    font_size: float,
    line_height: float,
) -> None:
    try:
        page.insert_font(fontname=font_name, fontfile=str(font_path))
        for index, line in enumerate(lines):
            if not line:
                continue
            page.insert_text(
                (x, top + index * line_height),
                line,
                fontname=font_name,
                fontsize=font_size,
                color=(0.08, 0.08, 0.08),
                overlay=True,
            )
    except Exception as error:
        raise DocumentMaterializationError(
            f"PyMuPDF could not render text with CJK font {font_path.name}: {error}"
        ) from error


def _build_searchable_pdf_document(
    text: str,
    *,
    two_column: bool,
    fitz: Any,
    font_path: Path,
) -> Any:
    document = fitz.open()
    margin_x = 48.0
    margin_y = 52.0
    page_width = 595.0
    page_height = 842.0
    font_size = 10.2
    line_height = 15.0
    capacity = max(1, int((page_height - 2 * margin_y) // line_height))
    font_name = "EvalCJK"

    if two_column:
        gutter = 25.0
        column_width = (page_width - 2 * margin_x - gutter) / 2
        lines = _wrap_text(text, column_width, font_size)
        page_capacity = capacity * 2
        for offset in range(0, max(len(lines), 1), page_capacity):
            page = _new_pdf_page(document, fitz)
            chunk = lines[offset : offset + page_capacity]
            # Balance short resumes across both columns so the output genuinely
            # exercises a two-column parser instead of leaving the right side empty.
            left_count = min(capacity, (len(chunk) + 1) // 2)
            left = chunk[:left_count]
            right = chunk[left_count:]
            _insert_lines(
                page,
                left,
                x=margin_x,
                top=margin_y,
                font_name=font_name,
                font_path=font_path,
                font_size=font_size,
                line_height=line_height,
            )
            _insert_lines(
                page,
                right,
                x=margin_x + column_width + gutter,
                top=margin_y,
                font_name=font_name,
                font_path=font_path,
                font_size=font_size,
                line_height=line_height,
            )
            page.draw_line(
                (page_width / 2, margin_y - 12),
                (page_width / 2, page_height - margin_y + 4),
                color=(0.82, 0.82, 0.82),
                width=0.5,
            )
    else:
        content_width = page_width - 2 * margin_x
        lines = _wrap_text(text, content_width, font_size)
        for offset in range(0, max(len(lines), 1), capacity):
            page = _new_pdf_page(document, fitz)
            _insert_lines(
                page,
                lines[offset : offset + capacity],
                x=margin_x,
                top=margin_y,
                font_name=font_name,
                font_path=font_path,
                font_size=font_size,
                line_height=line_height,
            )
    return document


def _save_searchable_pdf(path: Path, text: str, *, two_column: bool) -> None:
    fitz = _require_fitz()
    font_path = _find_cjk_font()
    document = _build_searchable_pdf_document(
        text, two_column=two_column, fitz=fitz, font_path=font_path
    )
    try:
        subset_fonts = getattr(document, "subset_fonts", None)
        if callable(subset_fonts):
            # TTC/CJK fonts can otherwise be embedded in full, producing tens of
            # megabytes per synthetic resume. PyMuPDF subsets to used glyphs.
            subset_fonts()
        document.save(str(path), garbage=4, deflate=True)
    except Exception as error:
        raise DocumentMaterializationError(
            f"Cannot create searchable PDF resume {path.name}: {error}"
        ) from error
    finally:
        document.close()


def _save_scanned_pdf(path: Path, text: str) -> None:
    fitz = _require_fitz()
    font_path = _find_cjk_font()
    searchable = _build_searchable_pdf_document(
        text, two_column=False, fitz=fitz, font_path=font_path
    )
    scanned = fitz.open()
    try:
        for source_page in searchable:
            pixmap = source_page.get_pixmap(
                matrix=fitz.Matrix(1.8, 1.8),
                alpha=False,
                colorspace=fitz.csRGB,
            )
            target = scanned.new_page(
                width=source_page.rect.width,
                height=source_page.rect.height,
            )
            # Only a raster image is inserted. No source page or hidden text layer is
            # copied, so the resulting PDF genuinely exercises the OCR path.
            target.insert_image(target.rect, pixmap=pixmap)
        scanned.save(str(path), garbage=4, deflate=True)
    except Exception as error:
        raise DocumentMaterializationError(
            f"Cannot create scanned image PDF resume {path.name}: {error}"
        ) from error
    finally:
        scanned.close()
        searchable.close()


def _source_format(record: Mapping[str, Any]) -> str:
    value = str(record.get("document_format") or "").strip().lower()
    if value:
        return value
    suffix = Path(str(record.get("filename") or "")).suffix.lower()
    return {".pdf": "searchable_pdf", ".docx": "docx"}.get(suffix, "plain_text")


def materialize_resume_documents(
    records: Iterable[Mapping[str, Any]],
    output_dir: str | Path,
    *,
    mode: MaterializationMode = "fast",
) -> list[dict[str, Any]]:
    """Create uploadable resume files and ``resume_files.json``.

    ``fast`` creates a valid DOCX for every input. ``faithful`` preserves the
    benchmark's requested DOCX/searchable-PDF/two-column/scanned-PDF format.
    Plain-text cases are always wrapped in DOCX because the upload API rejects TXT.
    """

    if mode not in {"fast", "faithful"}:
        raise DocumentMaterializationError(
            f"Unsupported materialization mode {mode!r}; use 'fast' or 'faithful'"
        )
    destination = Path(output_dir).expanduser().resolve()
    destination.mkdir(parents=True, exist_ok=True)

    output: list[dict[str, Any]] = []
    seen: set[str] = set()
    for raw_record in records:
        if not isinstance(raw_record, Mapping):
            raise DocumentMaterializationError("Resume records must be objects")
        record = dict(raw_record)
        resume_id = _safe_resume_id(record.get("resume_id"))
        if resume_id in seen:
            raise DocumentMaterializationError(f"Duplicate resume_id: {resume_id}")
        seen.add(resume_id)
        text = str(record.get("raw_text") or "")
        if not text.strip():
            raise DocumentMaterializationError(
                f"Resume input has empty raw_text: {resume_id}"
            )
        source_format = _source_format(record)

        if mode == "fast":
            suffix = ".docx"
            materialized_format = (
                "plain_text_wrapped_docx"
                if source_format == "plain_text"
                else "fast_docx"
            )
            path = destination / f"{resume_id}{suffix}"
            _write_docx(path, text)
        elif source_format in {"docx", "mixed_language_docx"}:
            suffix = ".docx"
            materialized_format = "docx"
            path = destination / f"{resume_id}{suffix}"
            _write_docx(path, text)
        elif source_format == "plain_text":
            suffix = ".docx"
            materialized_format = "plain_text_wrapped_docx"
            path = destination / f"{resume_id}{suffix}"
            _write_docx(path, text)
        elif source_format == "searchable_pdf":
            suffix = ".pdf"
            materialized_format = "searchable_pdf"
            path = destination / f"{resume_id}{suffix}"
            _save_searchable_pdf(path, text, two_column=False)
        elif source_format == "two_column_pdf":
            suffix = ".pdf"
            materialized_format = "two_column_pdf"
            path = destination / f"{resume_id}{suffix}"
            _save_searchable_pdf(path, text, two_column=True)
        elif source_format == "scanned_pdf":
            suffix = ".pdf"
            materialized_format = "scanned_pdf"
            path = destination / f"{resume_id}{suffix}"
            _save_scanned_pdf(path, text)
        else:
            raise DocumentMaterializationError(
                f"Unsupported source document_format for {resume_id}: {source_format}"
            )

        if not path.is_file() or path.stat().st_size == 0:
            raise DocumentMaterializationError(
                f"Materialized resume file is empty or missing: {path}"
            )
        output.append(
            {
                "resume_id": resume_id,
                "source_format": source_format,
                "materialized_format": materialized_format,
                "format": materialized_format,
                "path": str(path.resolve()),
                "filename": path.name,
                "sha256": _sha256_file(path),
                "size_bytes": path.stat().st_size,
                "mode": mode,
            }
        )

    _write_json(destination / "resume_files.json", output)
    return output


__all__ = [
    "DocumentMaterializationError",
    "MaterializationMode",
    "MissingDocumentDependencyError",
    "materialize_resume_documents",
]
