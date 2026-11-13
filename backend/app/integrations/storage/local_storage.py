from hashlib import sha256
from pathlib import Path

from fastapi import UploadFile


class FileTooLargeError(ValueError):
    def __init__(self, max_size_bytes: int) -> None:
        super().__init__(f"File exceeds {max_size_bytes} bytes")
        self.max_size_bytes = max_size_bytes


class EmptyFileError(ValueError):
    pass


class LocalResumeStorage:
    _chunk_size = 1024 * 1024

    def __init__(self, root: Path, max_size_bytes: int) -> None:
        self._root = root
        self._max_size_bytes = max_size_bytes

    @property
    def max_size_bytes(self) -> int:
        return self._max_size_bytes

    async def save(
        self, resume_id: str, extension: str, file: UploadFile
    ) -> tuple[Path, int, str]:
        resume_dir = self._root / resume_id
        stored_path = resume_dir / f"original{extension}"
        resume_dir.mkdir(parents=True, exist_ok=False)
        size = 0
        digest = sha256()

        try:
            with stored_path.open("xb") as destination:
                while chunk := await file.read(self._chunk_size):
                    size += len(chunk)
                    if size > self._max_size_bytes:
                        raise FileTooLargeError(self._max_size_bytes)
                    destination.write(chunk)
                    digest.update(chunk)
            if size == 0:
                raise EmptyFileError
        except Exception:
            stored_path.unlink(missing_ok=True)
            resume_dir.rmdir()
            raise
        finally:
            await file.close()

        return stored_path, size, digest.hexdigest()

    def delete(self, stored_path: Path) -> None:
        stored_path.unlink(missing_ok=True)
        try:
            stored_path.parent.rmdir()
        except OSError:
            pass
