"""03_ACCEPTANCE의 A 항목. 예시는 모두 가상이다."""
import openpyxl
import pytest

from subtitle_tool.core.cues import PRESETS, Limits, build_cues
from subtitle_tool.core.script import Row, read_rows
from subtitle_tool.core.speaker import cast_keys, compact_label, parse
from subtitle_tool.core.srt import save_srt, to_srt
from subtitle_tool.core.timecode import srt_time, to_seconds

EN = PRESETS["en"]


def texts(rows, limits=EN):
    return [c.text for c in build_cues(rows, limits)]


def render(character, text, cast):
    return " / ".join(p.render() for p in parse(character, text, cast_keys(cast)))


def test_frame_timecode_a05():
    assert srt_time(to_seconds("00:00:12:14", "24")) == "00:00:12,583"
    with pytest.raises(ValueError, match="프레임"):
        to_seconds("00:00:12:24", "24")


def test_other_time_formats():
    assert srt_time(to_seconds("00:00:01,500 ")) == "00:00:01,500"
    assert srt_time(to_seconds("00:10:00;00", "29.97DF")) == "00:09:59,999"
    with pytest.raises(ValueError):
        to_seconds("00:01:00;00", "29.97DF")


def test_character_prefix_and_direction_only():
    assert render("Hero", "(yawns)", ["Hero"]) == "Hero: (yawns)"
    assert render("Hero/\nCreature", "(breathing)", []) == "Hero/Creature: (breathing)"


def test_name_in_text_is_not_repeated_a13():
    assert render("Hero", "(V.O.) Hero: Hi.", ["Hero"]) == "(V.O.) Hero: Hi."
    assert render("", "Hero: Hi.", ["Hero"]) == "Hero: Hi."
    cues = build_cues([Row(5, "00:00:01:00", "", "Hi.")], EN)
    assert "배역 확인" in [i.message for i in cues[0].issues]


def test_colon_inside_sentence_is_not_a_name_a12():
    assert render("Device", "Battery level: low.", ["Device"]) == "Device: Battery level: low."


def test_group_suffix_and_spacing_still_match():
    assert render("Kid 1 & 2", "Kid 1: A? / Kid 2: B.", ["Kid 1 & 2"]) == "Kid 1: A? / Kid 2: B."
    assert render("주민A, B", "주민B: 안녕. / 주민A: 잘 가.", ["주민A, B"]) == "주민B: 안녕. / 주민A: 잘 가."


def test_slash_in_dialogue_is_kept_a15():
    assert render("Hero", "Only 1/2 left / maybe.", ["Hero"]) == "Hero: Only 1/2 left / maybe."


def test_split_by_speaker_drops_boundary_slash_a09():
    row = Row(5, "00:00:01:00", "Hero/Creature",
              "Hero: We should pack up before the rain starts. / Creature: (exhausted breathing)")
    result = texts([row], Limits(line_chars=32))
    assert result[-1] == "Creature: (exhausted breathing)"
    assert not any(t.endswith("/") for t in result)


def test_split_repeats_name_and_keeps_every_word_a10():
    sentence = "Warning! The energy is running low. Please go back to the camp right now."
    result = texts([Row(5, "00:00:01:00", "Device", sentence)], Limits(line_chars=20))
    assert len(result) > 1 and all(t.startswith("Device: ") for t in result)
    body = " ".join(t.removeprefix("Device: ").replace("\n", " ") for t in result)
    assert body == sentence


def test_same_time_rows_become_one_cue_in_order_a04():
    rows = [Row(5, "00:00:05:00", "Hero", "Pip!"), Row(6, "00:00:05:00", "Creature", "Pi!")]
    assert texts(rows) == ["Hero: Pip!\nCreature: Pi!"]


def test_unsorted_rows_are_ordered_and_do_not_overlap():
    rows = [Row(5, "00:00:02:00", "Pet", "Second line here."), Row(6, "00:00:01:00", "Hero", "First line here.")]
    first, second = build_cues(rows, EN)
    assert first.rows == [6] and first.end <= second.start


def test_missing_time_blocks_saving(tmp_path):
    cues = build_cues([Row(5, None, "Hero", "Hi.")], EN)
    with pytest.raises(ValueError):
        to_srt(cues)


def test_fast_line_warns_without_moving_next_a06():
    rows = [Row(5, "00:00:01:00", "Hero", "This sentence is far too long to read in one second."),
            Row(6, "00:00:02:00", "Pet", "Next.")]
    cues = build_cues(rows, EN)
    assert "읽기 속도 초과" in [i.message for i in cues[0].issues]
    assert srt_time(cues[1].start) == "00:00:02,000"


def test_read_mapped_columns_a02_and_save_without_overwrite(tmp_path):
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.append(["header"])
    sheet.append(["S#1. Camp"])
    sheet.append(["한글 대사", "Hello.", "Hero", "00:00:01:00 "])
    source = tmp_path / "script.xlsx"
    book.save(source)

    from subtitle_tool.core.script import Mapping
    rows = read_rows(source, Mapping(first_row=2, time="D", character="C", text="B"))
    assert [(r.number, r.text) for r in rows] == [(3, "Hello.")]

    target = tmp_path / "out.srt"
    save_srt(target, build_cues(rows, EN))
    assert target.read_bytes() == b"1\r\n00:00:01,000 --> 00:00:02,000\r\nHero: Hello.\r\n"
    with pytest.raises(FileExistsError):
        save_srt(target, build_cues(rows, EN))


def test_correction_needs_same_script_row_and_text_a14():
    from subtitle_tool.core import corrections

    rows = [Row(5, "00:00:01:00", "Creature", "Po."), Row(6, "00:00:02:00", "Creature", "Po.")]
    fixes = [{"script": "s1.xlsx", "row": 5, "before": "Po.", "after": "Pi."}]
    assert [r.text for r in corrections.apply(rows, fixes, "s1.xlsx")] == ["Pi.", "Po."]
    assert [r.text for r in corrections.apply(rows, fixes, "s2.xlsx")] == ["Po.", "Po."]


def test_label_is_not_broken_and_stacked_rows_stay_short():
    from subtitle_tool.core.split import wrap

    lines = wrap("Guard One / Guard Robot 2: (impact grunt)", 30, 2).split("\n")
    assert any("Guard Robot 2:" in line for line in lines)
    rows = [Row(5, "00:00:01:00", "Hero", "We should head back to the camp now."),
            Row(6, "00:00:01:00", "Creature", "Pi!")]
    assert texts(rows, Limits(line_chars=36)) == ["Hero: We should head back to the camp now.\nCreature: Pi!"]


def test_single_speaker_wraps_earlier_than_shared_cue():
    long = "I thought this road would take us to the camp before dark."  # 배역명 포함 54자 초과
    alone = texts([Row(5, "00:00:01:00", "Hero", long)], PRESETS["en"])
    assert alone[0].count("\n") == 1
    shared = texts([Row(5, "00:00:01:00", "Hero", long), Row(6, "00:00:01:00", "Creature", "Pi!")], PRESETS["en"])
    assert shared == [f"Hero: {long}\nCreature: Pi!"]


def test_three_or_more_sounds_share_a_line():
    def cue(*names):
        return texts([Row(n, "00:00:01:00", name, "(panting)") for n, name in enumerate(names, 5)], PRESETS["en"])

    assert cue("Hero", "Creature") == ["Hero: (panting)\nCreature: (panting)"]
    assert cue("Hero", "Creature", "Device") == ["Hero: (panting) / Creature: (panting) / Device: (panting)"]
    assert cue("Guard 1", "Guard 2", "Guard 3") == ["Guard 1/2/3: (panting)"]


def test_speakers_get_own_lines():
    cues = build_cues([Row(1, "00:00:01:00", "Hero / Pet", "Hero: Huh?\nPet: Tang?")], PRESETS["en"], "24")
    assert cues[0].text == "Hero: Huh?\nPet: Tang?"


def test_numbered_roles_are_grouped():
    assert compact_label("Male 1 / Male 2 / Male 3 / Female 1") == "Male 1/2/3 / Female 1"
    assert compact_label("주민A/주민B") == "주민A/B"
    assert compact_label("Hero / Pet") == "Hero / Pet"
    assert compact_label("Phantom Claw 2") == "Phantom Claw 2"
