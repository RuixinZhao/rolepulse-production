"""Shared snapshot startup retains local archives and rejects unsafe paths."""
import importlib.util
from pathlib import Path
from zipfile import ZipFile

import pytest


@pytest.fixture
def restore():
    script = Path(__file__).resolve().parents[2] / "quickstart/scripts/restore_data_archives.py"
    spec = importlib.util.spec_from_file_location("snapshot_restore", script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.restore


def test_archive_restore_retains_local_edits_and_handles_windows_paths(restore, tmp_path):
    archive = tmp_path / "Data.zip"
    with ZipFile(archive, "w") as bundle:
        bundle.writestr("Data\\old\\report.json", "snapshot")
        bundle.writestr("Data/new/report.json", "new")
    root = tmp_path / "Data"
    (root / "old").mkdir(parents=True)
    (root / "old/report.json").write_text("local edit")
    assert restore(archive, root) == (1, 1)
    assert (root / "old/report.json").read_text() == "local edit"
    assert (root / "new/report.json").read_text() == "new"
    assert restore(archive, root) == (0, 2)


def test_archive_rejects_escape_before_writing_files(restore, tmp_path):
    archive = tmp_path / "Data.zip"
    with ZipFile(archive, "w") as bundle:
        bundle.writestr("Data/good.json", "good")
        bundle.writestr("Data/../../escape.json", "escape")
    root = tmp_path / "Data"
    with pytest.raises(ValueError, match="Invalid Data archive path"):
        restore(archive, root)
    assert not (root / "good.json").exists()
    assert not (tmp_path / "escape.json").exists()


def test_lfs_pointer_gives_actionable_error(restore, tmp_path):
    archive = tmp_path / "Data.zip"
    archive.write_text("version https://git-lfs.github.com/spec/v1\n")
    with pytest.raises(ValueError, match="git lfs pull"):
        restore(archive, tmp_path / "Data")
