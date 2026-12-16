"""공개 점검 도구(tools/check_public_files.py)가 약해지지 않았는지 합성 저장소로 확인한다."""
import hashlib
import importlib.util
import subprocess
from pathlib import Path

import pytest

TOOL = Path(__file__).resolve().parents[1] / "tools" / "check_public_files.py"


@pytest.fixture
def tool(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("check_public_files", TOOL)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    (tmp_path / "tools").mkdir()
    monkeypatch.setattr(module, "ROOT", tmp_path)
    return module


def findings(tool, name, data, markers=()):
    return list(tool.content_findings(name, data, markers))


def test_flags_non_demo_address_unc_and_user_path(tool):
    # 점검 도구가 이 파일 자체를 걸러내지 않도록 문자열을 조각으로 만든다
    assert findings(tool, "a.md", ("서버 10.20." + "30.40 에 접속").encode())
    assert findings(tool, "a.md", ("\\\\corp" + "-nas\\share\\x").encode())
    assert findings(tool, "a.md", ("C:\\Us" + "ers\\someone\\Desktop").encode())
    assert not findings(tool, "a.md", "예시 192.0.2.10 과 localhost".encode())


def test_flags_secrets_and_real_looking_email(tool):
    assert findings(tool, "a.py", b'password = "hunter2hunter2"')
    assert findings(tool, "a.md", ("문의: someone" + "@gmail.com").encode())
    assert not findings(tool, "a.md", "someone@users.noreply.github.com".encode())


def test_local_markers_block_filename_and_content(tool):
    markers = (tool.normalized("secret-title"),)
    assert findings(tool, "notes/secret-title.md", b"x", markers)
    assert findings(tool, "a.md", b"see Secret-Title here", markers)


def test_binary_blocked_until_hash_is_reviewed(tool, tmp_path):
    data = b"\0\1\2binary"
    assert findings(tool, "a.bin", data)
    (tmp_path / "tools" / "reviewed-binaries.txt").write_text(f"{hashlib.sha256(data).hexdigest()}  a.bin\n")
    assert not findings(tool, "a.bin", data)
    assert findings(tool, "a.bin", data + b"changed")


def test_reviewed_hash_also_clears_confirmed_text_false_positive(tool, tmp_path):
    data = ("서버 10.20." + "30.40").encode()
    assert findings(tool, "a.py", data)
    (tmp_path / "tools" / "reviewed-binaries.txt").write_text(f"{hashlib.sha256(data).hexdigest()}  a.py\n")
    assert not findings(tool, "a.py", data)
    assert findings(tool, "a.py", data + b" x")
