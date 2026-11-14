from __future__ import annotations

import os
import re
import shutil
import subprocess
import threading
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

from app.core.config import settings


class DocumentSecurityError(ValueError):
    pass


class DocumentExtractionError(ValueError):
    pass


@dataclass(frozen=True)
class SourceLine:
    """One visual line of the source document, kept next to its layout metadata."""

    text: str
    page_index: int | None = None
    bbox: tuple[float, float, float, float] | None = None
    confidence: float | None = None
    kind: str = "text"


@dataclass(frozen=True)
class ExtractedDocument:
    text: str
    method: str
    source_lines: tuple[SourceLine, ...] = ()


IMAGE_EXTENSIONS = {".bmp", ".jpeg", ".jpg", ".png", ".tif", ".tiff", ".webp"}
_LEGACY_DOC_CONVERSION_LOCK = threading.Lock()


def inspect_docx_archive(
    path: Path,
    *,
    max_entries: int | None = None,
    max_entry_bytes: int | None = None,
    max_total_bytes: int | None = None,
    max_compression_ratio: float | None = None,
) -> dict[str, int | float | str]:
    entry_limit = max_entries or settings.docx_max_entries
    entry_size_limit = max_entry_bytes or settings.docx_max_entry_bytes
    total_size_limit = max_total_bytes or settings.docx_max_uncompressed_bytes
    ratio_limit = max_compression_ratio or settings.docx_max_compression_ratio

    try:
        with ZipFile(path) as archive:
            entries = archive.infolist()
            if len(entries) > entry_limit:
                raise DocumentSecurityError("DOCX contains too many archive entries")

            total_size = 0
            highest_ratio = 0.0
            names: set[str] = set()
            for entry in entries:
                normalized = entry.filename.replace("\\", "/")
                archive_path = PurePosixPath(normalized)
                if archive_path.is_absolute() or ".." in archive_path.parts:
                    raise DocumentSecurityError("DOCX contains an unsafe archive path")
                if entry.flag_bits & 0x1:
                    raise DocumentSecurityError("Encrypted DOCX archives are not supported")
                if entry.file_size > entry_size_limit:
                    raise DocumentSecurityError("DOCX contains an oversized archive entry")
                total_size += entry.file_size
                if total_size > total_size_limit:
                    raise DocumentSecurityError("DOCX decompressed size exceeds the safety limit")
                ratio = (
                    float("inf")
                    if entry.file_size and entry.compress_size == 0
                    else entry.file_size / max(entry.compress_size, 1)
                )
                if ratio > ratio_limit:
                    raise DocumentSecurityError("DOCX compression ratio exceeds the safety limit")
                highest_ratio = max(highest_ratio, ratio)
                names.add(normalized)
            if "word/document.xml" not in names:
                raise DocumentSecurityError("DOCX is missing word/document.xml")
    except BadZipFile as error:
        raise DocumentSecurityError("DOCX archive is invalid") from error

    return {
        "check": "docx_archive_limits",
        "entry_count": len(entries),
        "uncompressed_bytes": total_size,
        "max_compression_ratio": round(highest_ratio, 2),
    }


def _result_texts(result: object) -> list[str]:
    texts = getattr(result, "txts", None)
    if texts is None and isinstance(result, tuple):
        legacy_result = result[0]
        texts = [item[1] for item in legacy_result] if legacy_result else []
    if not texts:
        return []
    return [str(item).strip() for item in texts if str(item).strip()]


def _result_sources(result: object, page_index: int | None) -> list[SourceLine]:
    """Keep OCR boxes and scores so the UI can anchor evidence to the page."""

    texts = getattr(result, "txts", None)
    if texts is None and isinstance(result, tuple):
        legacy_result = result[0] or []
        return [
            SourceLine(str(item[1]).strip(), page_index=page_index)
            for item in legacy_result
            if str(item[1]).strip()
        ]
    if not texts:
        return []

    scores = getattr(result, "scores", None)
    boxes = getattr(result, "boxes", None)
    lines: list[SourceLine] = []
    for index, raw_text in enumerate(texts):
        value = str(raw_text).strip()
        if not value:
            continue
        bbox: tuple[float, float, float, float] | None = None
        if boxes is not None:
            try:
                coords = list(boxes[index])
                if len(coords) == 4 and all(not hasattr(item, "__len__") for item in coords):
                    bbox = tuple(float(item) for item in coords)  # type: ignore[arg-type]
                elif coords:
                    xs = [float(point[0]) for point in coords]
                    ys = [float(point[1]) for point in coords]
                    bbox = (min(xs), min(ys), max(xs), max(ys))
            except (TypeError, ValueError, IndexError):
                bbox = None
        confidence: float | None = None
        if scores is not None:
            try:
                confidence = round(float(scores[index]), 4)
            except (TypeError, ValueError, IndexError):
                confidence = None
        lines.append(
            SourceLine(value, page_index=page_index, bbox=bbox, confidence=confidence)
        )
    return lines


def _ocr_image(path: Path, engine: object | None = None) -> str:
    try:
        from rapidocr import RapidOCR
    except ImportError as error:
        raise DocumentExtractionError("OCR dependencies are unavailable") from error

    ocr_engine = engine or RapidOCR()
    try:
        return "\n".join(_result_texts(ocr_engine(str(path))))  # type: ignore[operator]
    except Exception as error:
        raise DocumentExtractionError(f"OCR could not read image: {path.name}") from error


def _ocr_pdf(path: Path) -> list[SourceLine]:
    try:
        import fitz  # type: ignore
        import numpy as np
        from rapidocr import RapidOCR
    except ImportError as error:
        raise DocumentExtractionError("OCR dependencies are unavailable") from error

    engine = RapidOCR()
    sources: list[SourceLine] = []
    with fitz.open(path) as document:
        for page_number, page in enumerate(document):
            if page_number >= settings.ocr_max_pages:
                break
            scale = settings.ocr_dpi / 72
            pixmap = page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False)
            image = np.frombuffer(pixmap.samples, dtype=np.uint8).reshape(
                pixmap.height, pixmap.width, pixmap.n
            )
            sources.extend(_result_sources(engine(image), page_number))
    return sources


def _extract_pdf(path: Path) -> ExtractedDocument:
    native_text = ""
    pdf_opened = False
    sources: list[SourceLine] = []
    try:
        import fitz  # type: ignore

        with fitz.open(path) as document:
            pdf_opened = True
            page_lines: list[str] = []
            for page_number, page in enumerate(document):
                # PDF drawing order is frequently unrelated to visual order.  Rebuild
                # rows from positioned words so two-column resume sections (especially
                # education) stay on one logical line for downstream extraction.
                rows: list[list[tuple[float, float, str]]] = []
                row_top: list[float] = []
                for x0, top, x1, _bottom, word, *_rest in page.get_text("words", sort=True):
                    text = str(word).strip()
                    if not text:
                        continue
                    row_index = next((index for index, value in enumerate(row_top) if abs(value - top) <= 2.5), None)
                    if row_index is None:
                        row_top.append(top)
                        rows.append([(x0, x1, text)])
                    else:
                        rows[row_index].append((x0, x1, text))
                for row in rows:
                    ordered_row = sorted(row, key=lambda item: item[0])
                    fragments: list[str] = []
                    previous_right: float | None = None
                    for x0, x1, word in ordered_row:
                        # Some PDFs split a visual token (for example `2020.05`
                        # or `工学学士`) into adjacent drawing fragments.
                        separator = "" if previous_right is not None and x0 - previous_right <= 1 else " "
                        fragments.append(("" if not fragments else separator) + word)
                        previous_right = x1
                    line_text = "".join(fragments)
                    if line_text.strip():
                        page_lines.append(line_text)
                        sources.append(SourceLine(line_text, page_index=page_number))
            native_text = "\n".join(page_lines)
    except (ImportError, RuntimeError, ValueError):
        native_text = path.read_bytes().decode("utf-8", errors="ignore").removeprefix("%PDF-1.4")
        sources = [
            SourceLine(line) for line in native_text.splitlines() if line.strip()
        ]

    if len(re.sub(r"\s+", "", native_text)) >= settings.ocr_min_text_chars:
        return ExtractedDocument(native_text, "pdf-native-text", tuple(sources))
    if settings.enable_ocr and pdf_opened:
        ocr_sources = _ocr_pdf(path)
        ocr_text = "\n".join(line.text for line in ocr_sources if line.text.strip())
        if ocr_text.strip():
            return ExtractedDocument(ocr_text, "pdf-rapidocr", tuple(ocr_sources))
    return ExtractedDocument(native_text, "pdf-native-text-low-density", tuple(sources))


def _ocr_docx_images(path: Path) -> str:
    with ZipFile(path) as archive:
        media_names = [
            name
            for name in archive.namelist()
            if name.startswith("word/media/")
            and Path(name).suffix.lower() in IMAGE_EXTENSIONS
        ][: settings.ocr_max_pages]
        if not media_names:
            return ""
        media_payloads = [(name, archive.read(name)) for name in media_names]

    try:
        from rapidocr import RapidOCR
    except ImportError as error:
        raise DocumentExtractionError("OCR dependencies are unavailable") from error

    engine = RapidOCR()
    output: list[str] = []
    with TemporaryDirectory(prefix="jobgraph-docx-ocr-") as temp_dir:
        for index, (name, payload) in enumerate(media_payloads, start=1):
            image_path = Path(temp_dir) / f"image_{index}{Path(name).suffix.lower()}"
            image_path.write_bytes(payload)
            try:
                text = _ocr_image(image_path, engine)
            except DocumentExtractionError:
                continue
            if text.strip():
                output.append(text.strip())
    return "\n".join(output)


def _extract_docx(path: Path) -> ExtractedDocument:
    inspect_docx_archive(path)
    method = "docx-python-docx"
    sources: list[SourceLine] = []
    try:
        from docx import Document

        document = Document(path)
        lines = [paragraph.text for paragraph in document.paragraphs if paragraph.text.strip()]
        sources = [SourceLine(line) for line in lines]
        for table in document.tables:
            for row in table.rows:
                line = "\t".join(cell.text.strip() for cell in row.cells if cell.text.strip())
                if line:
                    lines.append(line)
                    sources.append(SourceLine(line, kind="table_row"))
        native_text = "\n".join(lines)
    except (ImportError, KeyError, OSError, ValueError):
        with ZipFile(path) as archive:
            xml = archive.read("word/document.xml").decode("utf-8", errors="ignore")
        text = re.sub(r"</w:p>", "\n", xml)
        native_text = re.sub(r"<[^>]+>", "", text)
        sources = [SourceLine(line) for line in native_text.splitlines() if line.strip()]
        method = "docx-xml-fallback"

    if (
        settings.enable_ocr
        and len(re.sub(r"\s+", "", native_text)) < settings.ocr_min_text_chars
    ):
        ocr_text = _ocr_docx_images(path)
        if ocr_text.strip():
            combined = "\n".join(part for part in (native_text.strip(), ocr_text.strip()) if part)
            ocr_sources = [SourceLine(line) for line in ocr_text.splitlines() if line.strip()]
            return ExtractedDocument(
                combined,
                "docx-embedded-image-rapidocr",
                tuple([*sources, *ocr_sources]),
            )
    return ExtractedDocument(native_text, method, tuple(sources))


def _find_libreoffice() -> str | None:
    if settings.libreoffice_executable:
        configured = Path(settings.libreoffice_executable)
        if configured.is_file():
            return str(configured)
    for name in ("soffice", "libreoffice"):
        executable = shutil.which(name)
        if executable:
            return executable
    if os.name == "nt":
        for candidate in (
            Path(os.environ.get("ProgramFiles", "")) / "LibreOffice/program/soffice.exe",
            Path(os.environ.get("ProgramFiles(x86)", "")) / "LibreOffice/program/soffice.exe",
        ):
            if candidate.is_file():
                return str(candidate)
    return None


def _extract_legacy_doc(path: Path) -> ExtractedDocument:
    executable = _find_libreoffice()
    if executable is None:
        raise DocumentExtractionError(
            "Legacy .doc parsing requires LibreOffice; configure BACKEND_LIBREOFFICE_EXECUTABLE"
        )
    # LibreOffice serializes access to its default user profile.  Supplying a
    # short-lived profile keeps simultaneous resume parses isolated and avoids
    # a stalled conversion when a desktop LibreOffice instance is open.
    # LibreOffice uses process-wide resources beyond the temporary user profile.
    # Serialising legacy conversions prevents concurrent parse tasks from starving
    # each other and exhausting the conversion timeout.
    with _LEGACY_DOC_CONVERSION_LOCK:
        with (
            TemporaryDirectory(prefix="jobgraph-doc-") as output_dir,
            TemporaryDirectory(prefix="jobgraph-lo-profile-") as profile_dir,
        ):
            profile_uri = Path(profile_dir).resolve().as_uri()
            try:
                completed = subprocess.run(
                    [
                        executable,
                        f"-env:UserInstallation={profile_uri}",
                        "--headless",
                        "--convert-to",
                        "docx",
                        "--outdir",
                        output_dir,
                        str(path.resolve()),
                    ],
                    capture_output=True,
                    check=False,
                    text=True,
                    timeout=settings.libreoffice_timeout_seconds,
                )
            except subprocess.TimeoutExpired as error:
                raise DocumentExtractionError("LibreOffice timed out while converting the DOC file") from error
            converted_files = list(Path(output_dir).glob("*.docx"))
            if completed.returncode != 0 or not converted_files:
                detail = (completed.stderr or completed.stdout).strip()[:300]
                raise DocumentExtractionError(f"LibreOffice could not convert the DOC file: {detail}")
            extracted = _extract_docx(converted_files[0])
            return ExtractedDocument(
                extracted.text, "doc-libreoffice", extracted.source_lines
            )


RESUME_IMAGE_FORMATS = {".jpg": "JPEG", ".jpeg": "JPEG", ".png": "PNG", ".webp": "WEBP"}
RESUME_EXTENSIONS = (".pdf", ".doc", ".docx", ".txt", *RESUME_IMAGE_FORMATS)


def read_resume_text(path: Path) -> str:
    raw = path.read_bytes()
    for encoding in ("utf-8-sig", "gb18030"):
        try:
            text = raw.decode(encoding)
        except UnicodeDecodeError:
            continue
        if text.strip() and not re.search(r"[\x00-\x08\x0b\x0e-\x1f\x7f]", text):
            return text
    raise DocumentSecurityError("TXT must contain readable UTF-8 or GB18030 text")


def validate_resume_image(path: Path) -> None:
    from PIL import Image

    try:
        with Image.open(path) as image:
            if image.format != RESUME_IMAGE_FORMATS[path.suffix.lower()] or image.width * image.height > 20_000_000:
                raise DocumentSecurityError("Invalid image format or image exceeds 20 megapixels")
            image.verify()
    except (Image.DecompressionBombError, OSError, SyntaxError) as error:
        raise DocumentSecurityError("Invalid resume image") from error


def extract_document(path: Path) -> ExtractedDocument:
    suffix = path.suffix.lower()
    if suffix in RESUME_IMAGE_FORMATS:
        return extract_image(path)
    if suffix == ".txt":
        text = read_resume_text(path)
        return ExtractedDocument(text, "plain-text", tuple(SourceLine(line) for line in text.splitlines() if line.strip()))
    if suffix == ".pdf":
        return _extract_pdf(path)
    if suffix == ".docx":
        return _extract_docx(path)
    if suffix == ".doc":
        return _extract_legacy_doc(path)
    raise DocumentExtractionError(f"Unsupported document extension: {suffix}")


def extract_image(path: Path) -> ExtractedDocument:
    suffix = path.suffix.lower()
    if suffix not in IMAGE_EXTENSIONS:
        raise DocumentExtractionError(f"Unsupported image extension: {suffix}")
    if not settings.enable_ocr:
        raise DocumentExtractionError("OCR is disabled by BACKEND_ENABLE_OCR")
    text = _ocr_image(path)
    if not text.strip():
        raise DocumentExtractionError("No readable text was found in the uploaded image")
    sources = tuple(SourceLine(line) for line in text.splitlines() if line.strip())
    return ExtractedDocument(text, "image-rapidocr", sources)
