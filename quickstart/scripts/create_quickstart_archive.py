"""Create a source quickstart ZIP with Docker files and data snapshots."""

from __future__ import annotations

from pathlib import Path
import zipfile


ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / "docker-packages" / "rolepulse-docker-quickstart-20260903.zip"

INCLUDE_ROOTS = [
    "AGENTS.md",
    "README.md",
    "系统部署说明.md",
    "QUICKSTART_DOCKER.md",
    "docker-compose.yml",
    ".dockerignore",
    ".env.example",
    "backend",
    "frontend",
    "Storage/migrations",
    "Storage/snapshot",
    "Storage/README.md",
    "Storage/DATABASE_DESIGN.md",
    "docs",
    "scripts",
    "quickstart",
]

EXCLUDE_PARTS = {
    ".git",
    ".venv",
    "node_modules",
    "dist",
    "__pycache__",
    ".pytest_cache",
    "test-results",
    "backups",
    "runtime",
    "logs",
    ".mypy_cache",
    ".ruff_cache",
    "htmlcov",
    ".pnpm-store",
    ".npm",
}
EXCLUDE_SUFFIXES = {".pyc", ".pyo", ".log", ".sqlite", ".db", ".tsbuildinfo"}
EXCLUDE_NAMES = {".env", ".DS_Store"}


def excluded(path: Path) -> bool:
    rel_parts = path.relative_to(ROOT).parts
    return (
        any(part in EXCLUDE_PARTS for part in rel_parts)
        or path.name in EXCLUDE_NAMES
        or path.suffix in EXCLUDE_SUFFIXES
        or path == OUTPUT
    )


def collect_files() -> list[Path]:
    files: list[Path] = []
    for item in INCLUDE_ROOTS:
        path = ROOT / item
        if not path.exists() or excluded(path):
            continue
        if path.is_file():
            files.append(path)
            continue
        for child in path.rglob("*"):
            if child.is_file() and not excluded(child):
                files.append(child)
    return sorted(set(files))


def main() -> None:
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    if OUTPUT.exists():
        OUTPUT.unlink()

    files = collect_files()
    required = {
        ROOT / "quickstart" / "docker-compose.quickstart.yml",
        ROOT / "quickstart" / ".env.quickstart",
        ROOT / "quickstart" / "data" / "postgres-jobgraph-kg.dump",
        ROOT / "Storage" / "snapshot" / "Data.zip",
        ROOT / "Storage" / "snapshot" / "database.dump",
        ROOT / "backend" / "Dockerfile",
        ROOT / "frontend" / "Dockerfile",
    }
    missing = sorted(str(path.relative_to(ROOT)) for path in required if path not in files)
    if missing:
        raise SystemExit(f"Archive is missing required files: {', '.join(missing)}")

    with zipfile.ZipFile(OUTPUT, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for file in files:
            arcname = Path("rolepulse-docker-quickstart") / file.relative_to(ROOT)
            archive.write(file, arcname.as_posix())

    print(OUTPUT)
    print(f"files={len(files)}")
    print(f"size_mb={OUTPUT.stat().st_size / 1024 / 1024:.2f}")


if __name__ == "__main__":
    main()
