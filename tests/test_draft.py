"""1차 대본의 시나리오 추출, 대조, 저장. 예시는 모두 가상이다."""
import openpyxl

from subtitle_tool.draft import cuts
from subtitle_tool.draft.align import align
from subtitle_tool.draft.document import DraftDocument, load_xlsx
from subtitle_tool.draft.pipeline import assemble, character_of
from subtitle_tool.draft.scenario import Line, parse_paragraphs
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
    # 단계명이 anm이 아닌 영상(레이아웃 등)과, OCR이 밑줄을 다른 글자로 읽은 경우도 컷 번호를 읽는다
    layout = cuts._FILENAME.search("180 0150」ay_defauIt_v001")
    assert cuts.choose(None, layout) == ("0150", "")
    assert cuts._FILENAME.search("1800150 lay") is None


def make_document():
    spoken = [Utterance(1.0, 2.0, "첫날이라 너무 긴장해서 일찍 일어났나 그럼 산책이나 할까"),
              Utterance(5.0, 5.5, "삐", 0.2)]
    return DraftDocument(assemble(parse_paragraphs(PARAGRAPHS), spoken, [(7.0, 8.0)], "24"))


def test_scenario_is_the_body_and_speech_gives_times():
    document = make_document()
    rows = document.rows
    # 시나리오 대사는 배역을 채우고, 시나리오에 없는 말과 소리는 비운다
    assert all(r.character == r.sources[0].speaker for r in rows if r.sources)
    assert not any(r.character for r in rows if not r.sources)
    assert rows[0].text.startswith("첫날이라 너무 긴장해서") and rows[0].time == "00:00:01:00"
    assert rows[0].heard.endswith("산책이나 할까")
    missing = [r for r in rows if r.reason == "영상에서 못 찾음"]
    assert [r.sources[0].speaker for r in missing] == ["기기", "코치", "친구"]
    assert all(r.time == "" for r in missing)  # 시각을 지어내지 않는다
    assert [r.reason for r in rows if r.time and not r.sources] == ["시나리오에 없음", "소리만 있음"]


def test_name_and_line_in_separate_centered_paragraphs():
    paragraphs = ["S# 1. 숲", "주인공", "멈춰-!!", "멀리서 폭발이 일어난다.", "친구(V.O)", "(놀란) 뭐지?",
                  "주인공", "친구!!"]
    scenario = parse_paragraphs(paragraphs, centered={2, 3, 5, 6, 7, 8})
    assert [(l.speaker, l.spoken) for l in scenario.lines] == [
        ("주인공", "멈춰-!!"), ("친구", "뭐지?"), ("주인공", "친구!!")]


def test_stage_directions_are_not_spoken():
    line = Line(1, "주인공", "(웃으며) 안녕~ [카메라가 두 사람을 비추는] 반가워!")
    assert line.spoken == "안녕~ 반가워!"


def test_broken_sentence_is_joined():
    scenario = parse_paragraphs(["S# 1. 숲"])
    spoken = [Utterance(1.0, 3.0, "사실 별건 아닌"), Utterance(3.1, 4.0, "것 같기는 해."),
              Utterance(4.2, 5.0, "그래?")]
    assert [r.text for r in assemble(scenario, spoken, [], "24").rows] == ["사실 별건 아닌 것 같기는 해.", "그래?"]


def test_character_name_without_directions():
    assert [character_of(s) for s in ("주인공(V.O)", "기기VO", "친구 (V.O)", "행인1,2", "VO", "OFF")] == [
        "주인공", "기기", "친구", "행인1/2", "", ""]


def test_new_name_right_after_a_line():
    paragraphs = ["S# 1. 숲", "주인공", "가자.", "친구", "그래.", "멈춘다.", "친구", "잠깐."]
    scenario = parse_paragraphs(paragraphs, centered={2, 3, 4, 5, 7, 8})
    assert [(l.speaker, l.text) for l in scenario.lines] == [("주인공", "가자."), ("친구", "그래."), ("친구", "잠깐.")]


def test_name_tab_line_without_leading_tab():
    paragraphs = ["S# 1. 숲", "주인공 \t\t(하품) 하암", "(둘러보며) 우리가 일등이다", "친구 \t뭐지?",
                  "주인공이 고개를 든다.\t그리고 걷는다."]
    scenario = parse_paragraphs(paragraphs, indented={3})
    assert [(l.speaker, l.spoken) for l in scenario.lines] == [("주인공", "하암 우리가 일등이다"), ("친구", "뭐지?")]


def test_save_and_reload(tmp_path):
    document = make_document()
    document.rows[0].cut = "0010 / 0020"
    document.update(document.rows[0].number, character="Hero")
    path = tmp_path / "draft.xlsx"
    document.save_xlsx(path)

    sheet = openpyxl.load_workbook(path).active
    assert [c.value for c in sheet[3]] == ["컷넘버", None, "인물", "대사"]
    assert sheet["A4"].value == "S# 1. 캠프 (실외/낮)" and sheet["A5"].value == "0010 / 0020"

    again = load_xlsx(path)
    assert [(r.time, r.text) for r in again.rows] == [(r.time, r.text) for r in document.rows]
    assert again.rows[0].cut == "0010 / 0020" and again.rows[0].sources[0].paragraph == 7
    assert again.rows[0].heard == document.rows[0].heard and not again.dirty


def test_trim_to_speech_cuts_silence_but_never_extends():
    from subtitle_tool.draft.speech import Utterance, trim_to_speech

    spoken = [Utterance(10.0, 14.0, "가나다라"), Utterance(20.0, 21.0, "소리"), Utterance(30.0, 30.3, "짧음")]
    regions = [(10.6, 12.0), (12.5, 13.2), (20.0, 21.5)]  # 첫 발화는 앞 0.6초·뒤 0.8초가 무음
    trimmed = trim_to_speech(spoken, regions)
    assert (round(trimmed[0].start, 2), round(trimmed[0].end, 2)) == (10.55, 13.28)
    assert (trimmed[1].start, trimmed[1].end) == (20.0, 21.0)  # 늘리지 않는다
    assert (trimmed[2].start, trimmed[2].end) == (30.0, 30.3)  # 겹치는 감지 구간이 없으면 그대로
