from __future__ import annotations

from orchestrator.log_tail import tail_lines


def test_missing_file_returns_empty(tmp_path):
    assert tail_lines(tmp_path / "nope.log", 10) == ""


def test_empty_file_returns_empty(tmp_path):
    p = tmp_path / "empty.log"
    p.write_text("")
    assert tail_lines(p, 10) == ""


def test_n_zero_returns_empty(tmp_path):
    p = tmp_path / "x.log"
    p.write_text("one\ntwo\n")
    assert tail_lines(p, 0) == ""


def test_basic_tail(tmp_path):
    p = tmp_path / "x.log"
    p.write_text("one\ntwo\nthree\nfour\nfive\n")
    assert tail_lines(p, 2) == "four\nfive\n"


def test_file_shorter_than_n(tmp_path):
    p = tmp_path / "x.log"
    p.write_text("one\ntwo\n")
    assert tail_lines(p, 10) == "one\ntwo\n"


def test_no_trailing_newline_preserved(tmp_path):
    p = tmp_path / "x.log"
    p.write_text("a\nb\nc")
    assert tail_lines(p, 2) == "b\nc"


def test_large_file_chunked_reads(tmp_path):
    p = tmp_path / "big.log"
    lines = [f"line{i}\n" for i in range(5000)]
    p.write_text("".join(lines))
    out = tail_lines(p, 3)
    assert out == "line4997\nline4998\nline4999\n"


def test_unicode_safe(tmp_path):
    p = tmp_path / "u.log"
    p.write_text("alpha\nβέτα\nγάμμα\n")
    assert tail_lines(p, 2) == "βέτα\nγάμμα\n"


def test_negative_n_returns_empty(tmp_path):
    p = tmp_path / "x.log"
    p.write_text("a\nb\n")
    assert tail_lines(p, -5) == ""
