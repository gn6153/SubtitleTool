from subtitle_tool.draft.cuts import cut_runs
from subtitle_tool.draft.document import DraftRow
from subtitle_tool.draft.pipeline import split_by_cuts


def _row(text="안녕하세요 오늘은 날씨가 정말 좋네요", start=10.0, end=14.0):
    return DraftRow(1, "00:00:10:00", "가", text, start_seconds=start, end_seconds=end, reason="음성과 다름")


def test_runs_group_by_cut_and_ignore_returning_reads():
    samples = [(10.0, "0010"), (10.5, "0010"), (11.0, "0020"), (11.5, "0010"), (12.0, "0020")]
    assert cut_runs(samples) == [("0010", 10.0, 10.5), ("0020", 11.0, 12.0)]


def test_row_splits_at_cut_change_with_own_time_and_cut():
    runs = [("0010", 10.04, 11.5), ("0020", 12.0, 13.9)]
    rows = split_by_cuts(_row(), runs, "24")
    assert [r.cut for r in rows] == ["0010", "0020"]
    assert "".join(r.text.replace(" ", "") for r in rows) == "안녕하세요오늘은날씨가정말좋네요"
    assert rows[0].end_seconds == rows[1].start_seconds == 11.75
    assert rows[1].time == "00:00:11:18"
    assert all(r.reason == "음성과 다름" for r in rows)


def test_single_cut_keeps_row():
    rows = split_by_cuts(_row(), [("0010", 10.04, 13.9)], "24")
    assert len(rows) == 1 and rows[0].cut == "0010"


def test_unsplittable_text_keeps_joined_cuts():
    rows = split_by_cuts(_row(text=""), [("0010", 10.0, 11.0), ("0020", 12.0, 13.0)], "24")
    assert len(rows) == 1 and rows[0].cut == "0010 / 0020"
