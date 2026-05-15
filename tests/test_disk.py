from __future__ import annotations

import os

from orchestrator.disk import format_size, workspace_size


def test_format_size_bytes():
    assert format_size(0) == "0 B"
    assert format_size(512) == "512 B"


def test_format_size_kb():
    assert format_size(1024) == "1.0 KB"
    assert format_size(2048) == "2.0 KB"


def test_format_size_mb():
    assert format_size(5 * 1024 * 1024) == "5.0 MB"


def test_format_size_gb():
    assert format_size(3 * 1024**3) == "3.0 GB"


def test_format_size_negative():
    assert format_size(-1) == "?"


def test_workspace_size_empty(tmp_path):
    assert workspace_size(tmp_path) == 0


def test_workspace_size_with_files(tmp_path):
    (tmp_path / "a.txt").write_bytes(b"x" * 100)
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "b.txt").write_bytes(b"y" * 250)
    assert workspace_size(tmp_path) == 350


def test_workspace_size_skips_symlink_files(tmp_path):
    target = tmp_path / "big.bin"
    target.write_bytes(b"z" * 1000)
    link = tmp_path / "alias.bin"
    os.symlink(target, link)
    # Should count only `big.bin` once.
    assert workspace_size(tmp_path) == 1000


def test_workspace_size_does_not_descend_symlinked_dir(tmp_path):
    real = tmp_path / "real"
    real.mkdir()
    (real / "file.bin").write_bytes(b"a" * 500)
    sibling = tmp_path / "site"
    sibling.mkdir()
    os.symlink(real, sibling / "link_to_real")
    # The 500 bytes are in `real/`; the symlinked dir under `site/` should not double-count.
    assert workspace_size(tmp_path) == 500


def test_workspace_size_nonexistent_path(tmp_path):
    assert workspace_size(tmp_path / "does-not-exist") == 0
