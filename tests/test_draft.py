"""1차 대본의 시나리오 추출, 대조, 저장. 예시는 모두 가상이다."""
import openpyxl

from subtitle_tool.core.script import read_rows
from subtitle_tool.draft import cuts
from subtitle_tool.draft.align import align
from subtitle_tool.draft.document import DraftDocument, load_xlsx
from subtitle_tool.draft.pipeline import assemble
from subtitle_tool.draft.scenario import parse_paragraphs
from subtitle_tool.draft.speech import Utterance, utterances

PARAGRAPHS = [
    "", "시험 시즌1", "Episode 1", "<시험 편>", "",
    "S# 1. 캠프 (실외/낮)",
    "\t주인공\t\t(기지개) 첫날이라 너무 긴장해서 \t\t\t일찍 일어났나?",
    "\t\t\t그럼 산책이나 할까.",
    "기기  <V.O 10포인트 획득> ",
    "멀리서 들리는 소리 <(코치)(OFF) 근육 키울 생각 있나?> 고개를 돌린다.",
    "",
    "\t친구\t\t(하품) 오늘은 그냥 쉬고 싶은데.",
]


def test_scenario_lines():
    scenario = parse_paragraphs(PARAGRAPHS)
    assert (scenario.season, scenario.episode, scenario.title) == ("시험 시즌1", "Episode 1", "시험 편")
    assert [(l.paragraph, l.speaker) for l in scenario.lines] == [(7, "주인공"), (9, "기기"), (10, "코치"), (12, "친구")]
    assert scenario.lines[0].spoken == "첫날이라 너무 긴장해서 일찍 일어났나? 그럼 산책이나 할까."
    assert scenario.lines[1].spoken == "10포인트 획득"
    assert scenario.lines[0].scene == "S# 1. 캠프 (실외/낮)"


def test_align_split_swap_and_extra():
    script = ["오늘은 날씨가 정말 좋다", "우리 캠프로 돌아가자", "배가 고파서 못 걷겠어"]
    spoken = ["오늘은 날씨가", "정말 좋다", "배가 고파서 못 걷겠어", "우리 캠프로 돌아가자", "전혀 다른 말이야 이건"]
    links = [l for l, _ in align(spoken, script)]
    assert links[0] == links[1] == [0]
    assert sorted(links[2] + links[3]) == [1, 2]
    assert links[4] == []


def test_utterances_break_on_pause():
    words = [(0.0, 0.4, "안녕", 1), (0.45, 0.9, " 반가워.", 1), (2.0, 2.4, " 가자", 1)]
    assert [(u.text, u.start) for u in utterances(words)] == [("안녕 반가워.", 0.0), ("가자", 2.0)]


def test_noise_is_cleaned():
    assert [u.text for u in utterances([(0.0, 1.0, " 크" + "으" * 30 + "ая", 0.3)])] == ["크으으으"]


def test_repeated_shouts_share_a_row():
    words = [(i * 0.8, i * 0.8 + 0.3, " 하나 더!" if not i else " 더!", 1) for i in range(3)]
    assert [u.text for u in utterances(words)] == ["하나 더! 더! 더!"]


def test_cut_choice():
    corner, name = cuts._TOP_LEFT.match("0010"), cuts._FILENAME.search("001 0010 anm default v001")
    assert cuts.choose(corner, name) == ("0010", "")
    assert cuts.choose(cuts._TOP_LEFT.match("7010"), name) == ("0010", "컷 번호 확인")
    assert cuts.choose(None, name) == ("0010", "")
    assert cuts.choose(cuts._TOP_LEFT.match("1710 Bank"), None) == ("1710 Bank", "")
    assert cuts.choose(None, None) == ("", "")


def make_document():
    spoken = [Utterance(1.0, 2.0, "첫날이라 너무 긴장해서 일찍 일어났나 그럼 산책이나 할까"),
              Utterance(5.0, 5.5, "삐", 0.2)]
    return DraftDocument(assemble(parse_paragraphs(PARAGRAPHS), spoken, [(7.0, 8.0)], "24"))


def test_rows_leave_character_blank_and_never_invent_times():
    document = make_document()
    assert [r.character for r in document.rows] == ["", "", ""]
    assert [r.reason for r in document.rows] == ["", "영상에만 있음, 불확실한 발성", "소리만 있음"]
    assert document.rows[0].time == "00:00:01:00" and document.rows[2].text == ""
    assert [s.speaker for s in document.unused] == ["기기", "코치", "친구"]


def test_save_and_reload(tmp_path):
    document = make_document()
    document.rows[0].cut = "0010 / 0020"
    document.update(document.rows[0].number, character="Hero")
    path = tmp_path / "draft.xlsx"
    document.save_xlsx(path)

    sheet = openpyxl.load_workbook(path).active
    assert [c.value for c in sheet[3]] == ["컷넘버", None, "인물", "대사"]
    assert sheet["A4"].value == "S# 1. 캠프 (실외/낮)" and sheet["A5"].value == "0010 / 0020"
    assert [(r.character, r.text[:3]) for r in read_rows(path)] == [("Hero", "첫날이"), ("", "삐")]

    again = load_xlsx(path)
    assert len(again.rows) == 3 and len(again.unused) == 3 and not again.dirty
    assert again.rows[0].cut == "0010 / 0020" and again.rows[0].sources[0].paragraph == 7
    assert again.rows[2].reason == "소리만 있음"
