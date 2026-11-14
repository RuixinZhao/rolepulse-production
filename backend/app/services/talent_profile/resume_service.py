from pathlib import Path
from uuid import uuid4

from fastapi import UploadFile

from app.domain.talent_profile.resume import Resume
from app.integrations.storage.local_storage import (
    EmptyFileError,
    FileTooLargeError,
    LocalResumeStorage,
)
from app.repositories.talent_profile.resume_repository import ResumeRepository
from app.services.talent_profile.document_parser import (
    DocumentSecurityError,
    inspect_docx_archive,
    RESUME_EXTENSIONS,
    RESUME_IMAGE_FORMATS,
    read_resume_text,
    validate_resume_image,
)


class ResumeUploadError(Exception):
    def __init__(
        self,
        message: str,
        code: int,
        http_status: int,
        details: dict | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.http_status = http_status
        self.details = details


class ResumeService:
    _allowed_extensions = RESUME_EXTENSIONS
    _allowed_storage_policies = {"private", "talent_pool"}

    def __init__(
        self, repository: ResumeRepository, storage: LocalResumeStorage
    ) -> None:
        self._repository = repository
        self._storage = storage

    async def upload(
        self,
        file: UploadFile,
        owner_id: str,
        storage_policy: str = "private",
    ) -> Resume:
        if storage_policy not in self._allowed_storage_policies:
            await file.close()
            raise ResumeUploadError(
                "Unsupported resume storage policy",
                code=400106,
                http_status=400,
                details={"supported_policies": sorted(self._allowed_storage_policies)},
            )

        original_filename = Path(file.filename or "").name
        extension = Path(original_filename).suffix.lower()
        if not original_filename or extension not in self._allowed_extensions:
            await file.close()
            raise ResumeUploadError(
                "Unsupported resume file type",
                code=400102,
                http_status=400,
                details={"supported_types": [ext[1:] for ext in self._allowed_extensions]},
            )

        if file.size == 0:
            await file.close()
            raise ResumeUploadError(
                "Resume file is empty", code=400103, http_status=400
            )
        if file.size is not None and file.size > self._storage.max_size_bytes:
            await file.close()
            raise ResumeUploadError(
                "Resume file exceeds the configured size limit",
                code=413101,
                http_status=413,
                details={"max_size_bytes": self._storage.max_size_bytes},
            )

        header = await file.read(8)
        await file.seek(0)
        valid_signature = {
            ".pdf": header.startswith(b"%PDF"),
            ".doc": header.startswith(bytes.fromhex("D0CF11E0")),
            ".docx": header.startswith(b"PK"),
        }.get(extension, True)  # Text and image content are validated in full after the bounded save.
        if not valid_signature:
            await file.close()
            raise ResumeUploadError(
                "Resume content does not match its extension",
                code=400104,
                http_status=400,
                details={"extension": extension.removeprefix(".")},
            )

        resume_id = f"resume_{uuid4().hex}"
        try:
            stored_path, size, digest = await self._storage.save(resume_id, extension, file)
        except EmptyFileError as error:
            raise ResumeUploadError(
                "Resume file is empty", code=400103, http_status=400
            ) from error
        except FileTooLargeError as error:
            raise ResumeUploadError(
                "Resume file exceeds the configured size limit",
                code=413101,
                http_status=413,
                details={"max_size_bytes": error.max_size_bytes},
            ) from error

        scan_details: dict = {"check": "signature_and_size", "extension": extension[1:]}
        try:
            if extension == ".docx":
                scan_details = inspect_docx_archive(stored_path)
            elif extension in RESUME_IMAGE_FORMATS:
                validate_resume_image(stored_path)
                scan_details["check"] = "image_format_and_dimensions"
            elif extension == ".txt":
                read_resume_text(stored_path)
                scan_details["check"] = "text_encoding"
        except DocumentSecurityError as error:
            self._storage.delete(stored_path)
            raise ResumeUploadError(
                str(error), code=400105, http_status=400,
                details={"security_check": "docx_archive_limits" if extension == ".docx" else "file_content"},
            ) from error

        resume = Resume(
            id=resume_id,
            owner_id=owner_id,
            original_filename=original_filename,
            stored_path=str(stored_path),
            content_type=file.content_type,
            size_bytes=size,
            sha256=digest,
            security_scan_status="basic_checks_passed",
            security_scan_details=scan_details,
            status="uploaded",
            storage_policy=storage_policy,
            talent_pool_visible=storage_policy == "talent_pool",
            original_file_retained=True,
        )
        try:
            return self._repository.add(resume)
        except Exception:
            self._storage.delete(stored_path)
            raise
