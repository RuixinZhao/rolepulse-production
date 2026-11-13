"""Populate the existing Data mount from the shared snapshot, retaining local files."""
import argparse
from pathlib import Path, PurePosixPath
import os
import shutil
from tempfile import NamedTemporaryFile
from zipfile import ZipFile, is_zipfile


def restore(archive: Path, root: Path) -> tuple[int, int]:
    if not is_zipfile(archive):
        raise ValueError("Data.zip is missing or is a Git LFS pointer. Run git lfs install && git lfs pull.")
    root = root.resolve()
    root.mkdir(parents=True, exist_ok=True)
    added = existing = 0
    with ZipFile(archive) as bundle:
        entries = []
        for info in bundle.infolist():
            relative = PurePosixPath(info.filename.replace("\\", "/"))
            if relative.is_absolute() or ".." in relative.parts or relative.parts[:1] != ("Data",):
                raise ValueError(f"Invalid Data archive path: {info.filename}")
            if info.is_dir() or info.filename.endswith("\\"):
                continue
            target = root.joinpath(*relative.parts[1:])
            if target.resolve() != target or target == root:
                raise ValueError(f"Symbolic links or invalid targets are unsupported: {info.filename}")
            entries.append((info, target))
        for info, target in entries:
            if target.exists():
                if not target.is_file():
                    raise ValueError(f"Archive target is not a file: {target}")
                existing += 1
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with NamedTemporaryFile(dir=target.parent, prefix=".snapshot-", delete=False) as temp:
                staged = Path(temp.name)
                try:
                    with bundle.open(info) as source:
                        shutil.copyfileobj(source, temp, 1024 * 1024)
                except BaseException:
                    staged.unlink(missing_ok=True)
                    raise
            try:
                staged.chmod(0o644)
                try:
                    os.link(staged, target)
                    added += 1
                except FileExistsError:
                    existing += 1
            finally:
                staged.unlink(missing_ok=True)
    return added, existing


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("archive", type=Path)
    parser.add_argument("data_dir", type=Path)
    args = parser.parse_args()
    added, existing = restore(args.archive, args.data_dir)
    print(f"Data snapshot ready: added {added} files; retained {existing} existing files.")
