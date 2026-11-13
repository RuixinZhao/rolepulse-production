"""Import the JobResearchHub increment into an existing RolePulse PostgreSQL."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory
from zipfile import ZipFile
import zlib

BATCH_FILES = (
    "raw/manual_raw_records.json", "normalized/normalized_jds.json",
    "governed/_internal_governed_records.json", "governed/governed_jd_records.json",
    "reports/governance_report.json", "reports/storage_receipt.json", "reports/import_batch.json",
)
SUMMARY_DIR = "Data/job-research-hub-ee359ec"
SQL = "database/apply.sql"
BUFFER = 1024 * 1024
PACKAGE_BYTES = 812995222
PACKAGE_SHA256 = "5f1c72cbdb268f0dd1de256e1cd2277137e99409a0d84047114cbbd21f92b711"


def verify_package(path):
    if path.stat().st_size != PACKAGE_BYTES:
        raise ValueError("Package size mismatch; download the complete ee359ec release asset.")
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while block := handle.read(BUFFER):
            digest.update(block)
    if digest.hexdigest() != PACKAGE_SHA256:
        raise ValueError("Package SHA-256 mismatch; download the verified ee359ec release asset.")
    print("Package SHA-256 verified.", flush=True)


def fingerprint(path):
    crc = 0
    with path.open("rb") as handle:
        while block := handle.read(BUFFER):
            crc = zlib.crc32(block, crc)
    return path.stat().st_size, crc


def archive_files(bundle):
    manifest = json.loads(bundle.read("package_manifest.json"))
    tasks = manifest["task_ids"]
    if (
        manifest["commit"] != "ee359ec" or len(tasks) != 134 or len(set(tasks)) != 134
        or not all(re.fullmatch(r"task_[0-9a-f]{12}", task) for task in tasks)
    ):
        raise ValueError("Invalid JobResearchHub package manifest.")
    data_files = [
        *(f"Data/{task}/{name}" for task in tasks for name in BATCH_FILES),
        f"{SUMMARY_DIR}/manifest.json", f"{SUMMARY_DIR}/verification.json",
    ]
    names = bundle.namelist()
    if len(names) != len(set(names)) or set(names) != {
        *data_files, SQL, "README.md", "DATA_NOTICE.md", "import_increment.py", "package_manifest.json",
    }:
        raise ValueError("ZIP entries do not match the package manifest.")
    return data_files


def safe_target(repo, relative):
    target = repo / relative
    if target.resolve() != target:
        raise ValueError(f"Symbolic links are unsupported for batch files: {relative}")
    return target


def stage(bundle, root, relative):
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    with bundle.open(relative) as source, path.open("wb") as target:
        shutil.copyfileobj(source, target, BUFFER)
    return path


def apply_database(sql, container, database):
    command = [
        "docker", "exec", "-i", container, "sh", "-c",
        'exec psql -X -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "${1:-$POSTGRES_DB}"',
        "psql", database or "",
    ]
    with sql.open("rb") as handle:
        subprocess.run(command, stdin=handle, check=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("package", type=Path)
    parser.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[1],
                        help="Target checkout (defaults to the checkout containing this script)")
    parser.add_argument("--verify-only", action="store_true",
                        help="Verify the release asset without extracting files or contacting Docker")
    parser.add_argument("--container", default="jobgraph-postgres")
    parser.add_argument("--database", help="Defaults to the container's configured PostgreSQL database")
    args = parser.parse_args()
    verify_package(args.package)
    with ZipFile(args.package) as bundle:
        archive_files(bundle)
    if args.verify_only:
        print("Verified ee359ec package: 59,162 JDs, 6,061 assignments, 134 batches, 940 archives.")
        return
    repo = args.repo.resolve()
    if not (repo / "docker-compose.yml").is_file():
        parser.error("--repo must point to the jobgraph-kg checkout.")
    with ZipFile(args.package) as bundle, TemporaryDirectory(prefix=".job-research-hub-", dir=repo) as tmp:
        missing = []
        for relative in archive_files(bundle):
            target = safe_target(repo, relative)
            if target.exists():
                info = bundle.getinfo(relative)
                if not target.is_file() or fingerprint(target) != (info.file_size, info.CRC):
                    raise FileExistsError(f"Existing archive differs and will be kept: {relative}")
                continue
            missing.append((relative, stage(bundle, Path(tmp), relative)))
        sql = stage(bundle, Path(tmp), SQL)
        apply_database(sql, args.container, args.database)
        for relative, source in missing:
            target = safe_target(repo, relative)
            target.parent.mkdir(parents=True, exist_ok=True)
            try:
                os.link(source, target)
            except FileExistsError:
                if fingerprint(target) != fingerprint(source):
                    raise
    print(f"Batch archives verified. Added {len(missing)} files.")


if __name__ == "__main__":
    main()
