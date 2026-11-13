import csv
import io
import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from app.services.talent_profile.document_parser import (
    DocumentExtractionError,
    extract_document,
    extract_image,
)


TEXT_EXTENSIONS = {"csv", "json", "txt", "md"}
SPREADSHEET_EXTENSIONS = {"xls", "xlsx"}
DOCUMENT_EXTENSIONS = {"doc", "docx", "pdf"}
IMAGE_EXTENSIONS = {"bmp", "jpeg", "jpg", "png", "tif", "tiff", "webp"}
SUPPORTED_EXTENSIONS = (
    TEXT_EXTENSIONS | SPREADSHEET_EXTENSIONS | DOCUMENT_EXTENSIONS | IMAGE_EXTENSIONS
)


def get_extension(filename: str) -> str:
    if "." not in filename:
        return "txt"
    return filename.rsplit(".", 1)[1].lower()


class DatasetFileParser:
    def parse(self, extension: str, content: bytes) -> list[dict[str, Any]]:
        extension = extension.lower().lstrip(".")
        if extension in SPREADSHEET_EXTENSIONS:
            return self._parse_spreadsheet_records(extension, content)
        if extension in DOCUMENT_EXTENSIONS:
            return self._parse_document_records(extension, content)
        if extension in IMAGE_EXTENSIONS:
            return self._parse_image_records(extension, content)
        text = self._decode_text(content)
        return self._parse_text_records(extension, text)

    def _parse_text_records(self, extension: str, text: str) -> list[dict[str, Any]]:
        if extension == "csv":
            reader = csv.DictReader(io.StringIO(text))
            return [dict(row) for row in reader]
        if extension == "json":
            payload = json.loads(text)
            if isinstance(payload, list):
                return [item if isinstance(item, dict) else {"raw_text": str(item)} for item in payload]
            if isinstance(payload, dict):
                for key in ("items", "records", "data"):
                    if isinstance(payload.get(key), list):
                        return [
                            item if isinstance(item, dict) else {"raw_text": str(item)}
                            for item in payload[key]
                        ]
                return [payload]
            return [{"raw_text": str(payload)}]
        blocks = [block.strip() for block in re.split(r"\n\s*\n", text) if block.strip()]
        return [{"raw_text": block} for block in blocks]

    def _parse_spreadsheet_records(self, extension: str, content: bytes) -> list[dict[str, Any]]:
        if extension == "xlsx":
            return self._parse_xlsx_records(content)
        return self._parse_xls_records(content)

    def _parse_xlsx_records(self, content: bytes) -> list[dict[str, Any]]:
        try:
            from openpyxl import load_workbook
        except ImportError as exc:
            raise ValueError("Missing dependency openpyxl. Run backend dependency setup again.") from exc

        workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        try:
            sheets = (
                (
                    sheet.title,
                    ([cell for cell in row] for row in sheet.iter_rows(values_only=True)),
                )
                for sheet in workbook.worksheets
            )
            return self._records_from_workbook_rows(sheets)
        finally:
            workbook.close()

    def _parse_xls_records(self, content: bytes) -> list[dict[str, Any]]:
        try:
            import xlrd
        except ImportError as exc:
            raise ValueError("Missing dependency xlrd. Run backend dependency setup again.") from exc

        workbook = xlrd.open_workbook(file_contents=content)
        sheets = (
            (
                sheet.name,
                (
                    [sheet.cell_value(row_index, col_index) for col_index in range(sheet.ncols)]
                    for row_index in range(sheet.nrows)
                ),
            )
            for sheet in workbook.sheets()
        )
        return self._records_from_workbook_rows(sheets)

    def _records_from_workbook_rows(self, sheets: Any) -> list[dict[str, Any]]:
        records: list[dict[str, Any]] = []
        for sheet_name, rows in sheets:
            non_empty_rows = [
                [self._cell_to_text(cell) for cell in row]
                for row in rows
                if any(self._cell_to_text(cell) for cell in row)
            ]
            if not non_empty_rows:
                continue

            headers = [self._normalize_header(cell) for cell in non_empty_rows[0]]
            has_header = self._looks_like_header(headers)
            data_rows = non_empty_rows[1:] if has_header else non_empty_rows

            for row_index, row in enumerate(data_rows, start=2 if has_header else 1):
                if has_header:
                    record = {
                        headers[index]: value
                        for index, value in enumerate(row)
                        if index < len(headers) and headers[index] and value
                    }
                    raw_text = self._row_raw_text(record.values())
                else:
                    record = {}
                    raw_text = self._row_raw_text(row)
                if not raw_text:
                    continue
                record.setdefault("raw_text", raw_text)
                record.setdefault("source_name", f"upload:{sheet_name}")
                record.setdefault("job_id", f"{sheet_name}_{row_index}")
                records.append(record)
        return records

    def _parse_document_records(
        self, extension: str, content: bytes
    ) -> list[dict[str, Any]]:
        with TemporaryDirectory(prefix="jobgraph-dataset-document-") as temp_dir:
            path = Path(temp_dir) / f"upload.{extension}"
            path.write_bytes(content)
            try:
                extracted = extract_document(path)
            except DocumentExtractionError as exc:
                raise ValueError(str(exc)) from exc

        full_text = extracted.text.strip()
        if not full_text:
            raise ValueError(f"No readable text was found in the uploaded {extension.upper()} file.")
        return [
            {
                "raw_text": full_text,
                "source_name": f"upload:{extension}",
                "job_id": f"{extension}_1",
                "extraction_method": extracted.method,
                "ocr_used": "rapidocr" in extracted.method,
            }
        ]

    def _parse_image_records(self, extension: str, content: bytes) -> list[dict[str, Any]]:
        with TemporaryDirectory(prefix="jobgraph-dataset-image-") as temp_dir:
            path = Path(temp_dir) / f"upload.{extension}"
            path.write_bytes(content)
            try:
                extracted = extract_image(path)
            except DocumentExtractionError as exc:
                raise ValueError(str(exc)) from exc

        return [
            {
                "raw_text": extracted.text.strip(),
                "source_name": "upload:image",
                "job_id": "image_1",
                "extraction_method": extracted.method,
                "ocr_used": True,
            }
        ]

    def _normalize_header(self, value: str) -> str:
        aliases = {
            "岗位名称": "job_title",
            "职位名称": "job_title",
            "职位": "job_title",
            "岗位": "job_title",
            "公司": "company_name",
            "公司名称": "company_name",
            "企业名称": "company_name",
            "城市": "city",
            "地点": "city",
            "工作地点": "city",
            "薪资": "salary",
            "薪酬": "salary",
            "行业": "industry",
            "岗位职责": "responsibilities",
            "职位职责": "responsibilities",
            "职责": "responsibilities",
            "任职要求": "requirements",
            "岗位要求": "requirements",
            "要求": "requirements",
            "技能": "skills",
            "技能要求": "skills",
            "来源": "source_name",
            "来源平台": "source_name",
            "链接": "source_url",
            "url": "source_url",
            "source_url": "source_url",
            "发布时间": "published_at",
            "发布日期": "published_at",
            "jd": "raw_text",
            "jd_text": "raw_text",
            "岗位描述": "raw_text",
            "职位描述": "raw_text",
            "描述": "raw_text",
            "原始文本": "raw_text",
        }
        text = value.strip()
        return aliases.get(text, re.sub(r"\s+", "_", text.lower()))

    def _looks_like_header(self, headers: list[str]) -> bool:
        known_headers = {
            "job_title",
            "company_name",
            "city",
            "salary",
            "industry",
            "responsibilities",
            "requirements",
            "skills",
            "source_name",
            "source_url",
            "published_at",
            "raw_text",
        }
        return len(set(headers) & known_headers) >= 2

    def _row_raw_text(self, values: Any) -> str:
        return "\n".join(str(value).strip() for value in values if str(value).strip())

    def _cell_to_text(self, value: Any) -> str:
        if value is None:
            return ""
        if isinstance(value, float) and value.is_integer():
            return str(int(value))
        return str(value).strip()

    def _decode_text(self, content: bytes) -> str:
        for encoding in ("utf-8-sig", "utf-8", "gb18030"):
            try:
                return content.decode(encoding)
            except UnicodeDecodeError:
                continue
        return content.decode("utf-8", errors="replace")
