"""로컬의 실제 자료 검증. data/가 없으면 건너뛴다."""
from pathlib import Path

import pytest

from subtitle_tool.core.cues import ERROR, PRESETS, build_cues
from subtitle_tool.core.script import read_rows
from subtitle_tool.core.srt import to_srt

SCRIPTS = sorted((Path(__file__).parents[1] / "data" / "for_test").rglob("*.xlsx"))


@pytest.mark.skipif(not SCRIPTS, reason="로컬 테스트 자료 없음")
@pytest.mark.parametrize("path", SCRIPTS, ids=lambda p: f"script{SCRIPTS.index(p)}")
def test_every_row_reaches_srt(path):
    rows = read_rows(path)
    limits = PRESETS["en" if path.stem.endswith("ENG") else "ko"]
    cues = build_cues(rows, limits)
    errors = [(c.rows, i.message) for c in cues for i in c.issues if i.level == ERROR]
    assert not errors
    assert {r.number for r in rows} == {n for c in cues for n in c.rows}
    assert to_srt(cues)
