import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("collect_licenses", ROOT / "tools" / "collect_licenses.py")
cl = importlib.util.module_from_spec(spec)
sys.modules["collect_licenses"] = cl
spec.loader.exec_module(cl)


def test_refuses_source_license_folder():
    with pytest.raises(SystemExit):
        cl._prepare_target(ROOT)  # ROOT/licenses 는 저장소 소스


def test_refuses_outside_build_or_dist(tmp_path):
    with pytest.raises(SystemExit):
        cl._prepare_target(tmp_path)


def test_refuses_existing_folder_without_marker_and_keeps_files():
    dest = ROOT / "build" / "_pytest_licenses"
    keep = dest / "licenses" / "user_file.txt"
    keep.parent.mkdir(parents=True, exist_ok=True)
    keep.write_text("x", encoding="utf-8")
    try:
        with pytest.raises(SystemExit):
            cl._prepare_target(dest)
        assert keep.is_file()
        (dest / "licenses" / cl.MARKER).write_text("m", encoding="utf-8")
        target = cl._prepare_target(dest)
        assert not keep.exists() and (target / cl.MARKER).is_file()
    finally:
        import shutil
        shutil.rmtree(dest, ignore_errors=True)


def test_license_label_not_truncated():
    class Meta(dict):
        def get(self, k, d=None):
            return super().get(k, d)

        def get_all(self, k):
            return []
    long_id = "LicenseRef-" + "x" * 90
    assert cl.license_label(Meta({"License-Expression": long_id})) == long_id
    assert "긴 본문" in cl.license_label(Meta({"License": "line1\nline2"}))


def test_pyz_toplevel_filters_stdlib_and_app(tmp_path):
    toc = tmp_path / "PYZ-00.toc"
    app = sorted(cl.APP_MODULES)[0]
    toc.write_text(f"[('os', 'a', 'PYMODULE'), ('{app}.x', 'b', 'PYMODULE'), ('somepkg.sub', 'c', 'PYMODULE'), ('_priv', 'd', 'PYMODULE')]", encoding="utf-8")
    assert cl.pyz_toplevel(toc) == {"somepkg"}


def test_third_party_status_matches_folders():
    folders = {p.name for p in (ROOT / "licenses" / "third_party").iterdir() if p.is_dir()}
    assert folders == set(cl.THIRD_PARTY)
