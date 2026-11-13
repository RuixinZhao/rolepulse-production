"""Reject incomplete or altered release assets before executing bundled SQL."""

import importlib.util
from pathlib import Path

import pytest


@pytest.fixture
def importer():
    script = Path(__file__).resolve().parents[2] / "scripts/import_jobresearchhub_increment.py"
    spec = importlib.util.spec_from_file_location("jobresearchhub_import", script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_incomplete_asset_is_rejected_before_docker(importer, tmp_path, monkeypatch):
    package = tmp_path / "incomplete.zip"
    package.write_bytes(b"incomplete download")
    monkeypatch.setattr("sys.argv", ["import", str(package)])
    monkeypatch.setattr(importer.subprocess, "run", lambda *a, **k: pytest.fail("Docker was called"))
    with pytest.raises(ValueError, match="size mismatch"):
        importer.main()
    assert list(tmp_path.iterdir()) == [package]


def test_modified_asset_is_rejected_before_docker(importer, tmp_path, monkeypatch):
    package = tmp_path / "modified.zip"
    package.write_bytes(b"altered SQL payload")
    monkeypatch.setattr(importer, "PACKAGE_BYTES", package.stat().st_size)
    monkeypatch.setattr("sys.argv", ["import", str(package)])
    monkeypatch.setattr(importer.subprocess, "run", lambda *a, **k: pytest.fail("Docker was called"))
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        importer.main()
    assert list(tmp_path.iterdir()) == [package]
