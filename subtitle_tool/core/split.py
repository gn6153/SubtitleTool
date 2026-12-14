"""긴 대사 분할과 줄바꿈. 괄호 안은 끊지 않고 문구를 바꾸지 않는다."""
import re

_SENTENCE_END = re.compile(r"[.!?…~]+[\"'”’]?$")
_CLAUSE_END = re.compile(r"[,;:]$")


def words(text: str) -> list[str]:
    """공백으로 나누되 괄호 묶음은 한 단어로 둔다."""
    result, depth = [], 0
    for token in text.split():
        if depth:
            result[-1] += f" {token}"
        else:
            result.append(token)
        depth = max(0, depth + token.count("(") - token.count(")"))
    return result


def _group(tokens: list[str], end: re.Pattern) -> list[str]:
    groups, current = [], []
    for token in tokens:
        current.append(token)
        if end.search(token):
            groups.append(" ".join(current))
            current = []
    if current:
        groups.append(" ".join(current))
    return groups


def _pack(units: list[str], limit: int) -> list[str]:
    packed: list[str] = []
    for unit in units:
        if packed and len(packed[-1]) + 1 + len(unit) <= limit:
            packed[-1] += f" {unit}"
        else:
            packed.append(unit)
    return packed


def split_text(text: str, limit: int) -> list[str]:
    """문장, 쉼표, 낱말 순으로 끊어 limit 이하의 조각으로 만든다."""
    if len(text) <= limit:
        return [text]
    units = []
    for sentence in _group(words(text), _SENTENCE_END):
        if len(sentence) <= limit:
            units.append(sentence)
            continue
        for clause in _group(words(sentence), _CLAUSE_END):
            units.extend([clause] if len(clause) <= limit else _pack(words(clause), limit))
    return _pack(units, limit)


def _keep_labels(tokens: list[str], width: int) -> list[str]:
    """'Phantom Claw 2:' 같은 배역명 중간에서는 줄을 바꾸지 않는다."""
    result: list[str] = []
    start = 0  # 지금 배역명이 시작할 수 있는 위치
    for token in tokens:
        result.append(token)
        if token == "/" or token.startswith("("):
            start = len(result)
        elif token.endswith(":"):
            label = " ".join(result[start:])
            if "/" not in result[start:] and len(label) <= width:
                result[start:] = [label]
            start = len(result)
        elif _SENTENCE_END.search(token):
            start = len(result)
    return result


def wrap(text: str, width: int, max_lines: int) -> str:
    """width를 넘으면 줄 길이가 고르게 되도록 나눈다. 나눌 수 없으면 그대로 둔다."""
    if len(text) <= width or max_lines < 2:
        return text
    tokens = _keep_labels(words(text), width)
    for target in range(max(1, len(text) // max_lines), len(text) + 1):
        lines = _pack(tokens, target)
        if len(lines) <= max_lines:
            return "\n".join(lines)
    return text
