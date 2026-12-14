"""전사한 발화와 시나리오 대사를 연결한다. 한쪽에만 있는 것은 그대로 남긴다."""
import re
from difflib import SequenceMatcher

THRESHOLD = 0.45  # 이보다 비슷하지 않으면 연결하지 않는다
CLOSE = 0.85      # '대체로 일치'


def normalize(text: str) -> str:
    return re.sub(r"[^가-힣a-z0-9]", "", text.casefold())


def similarity(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    matcher = SequenceMatcher(None, a, b, autojunk=False)
    if matcher.quick_ratio() < THRESHOLD:
        return 0.0
    return matcher.ratio()


def contained(part: str, whole: str) -> float:
    """part의 글자가 순서대로 whole에 들어 있는 비율. 두 글자 이상 이어진 것만 센다."""
    blocks = SequenceMatcher(None, part, whole, autojunk=False).get_matching_blocks()
    return sum(b.size for b in blocks if b.size >= 2) / len(part) if part else 0.0


def align(spoken: list[str], script: list[str]) -> list[tuple[list[int], float]]:
    """발화마다 (연결한 대사 번호 목록, 비슷한 정도)를 돌려준다.

    순서를 지키며 1:1, 여러 문장:한 발화, 한 문장:여러 발화를 허용하고,
    남은 것은 가까운 범위에서 순서가 바뀐 짝을 찾는다.
    """
    u = [normalize(t) for t in spoken]
    s = [normalize(t) for t in script]
    n, m = len(u), len(s)
    best = [[0.0] * (m + 1) for _ in range(n + 1)]
    step: list[list[tuple]] = [[None] * (m + 1) for _ in range(n + 1)]
    shapes = ((1, 1), (1, 2), (1, 3), (1, 4), (2, 1), (3, 1), (4, 1), (5, 1), (6, 1))
    for i in range(n + 1):
        for j in range(m + 1):
            if i and best[i - 1][j] >= best[i][j]:
                best[i][j], step[i][j] = best[i - 1][j], (1, 0, 0.0)
            if j and best[i][j - 1] > best[i][j]:
                best[i][j], step[i][j] = best[i][j - 1], (0, 1, 0.0)
            for a, b in shapes:
                if i < a or j < b:
                    continue
                left, right = "".join(u[i - a:i]), "".join(s[j - b:j])
                ratio = similarity(left, right)
                if ratio < THRESHOLD:
                    continue
                # 길이를 곱해 짧은 우연한 일치가 긴 일치를 밀어내지 않게 한다
                score = best[i - a][j - b] + (ratio - THRESHOLD) * min(len(left), len(right), 30)
                if score > best[i][j]:
                    best[i][j], step[i][j] = score, (a, b, ratio)

    result: list[tuple[list[int], float]] = [([], 0.0) for _ in range(n)]
    i, j = n, m
    while i or j:
        a, b, ratio = step[i][j] or (1 if i else 0, 0 if i else 1, 0.0)
        if a and b:
            for k in range(i - a, i):
                result[k] = (list(range(j - b, j)), ratio)
        i, j = i - a, j - b

    # 긴 대사의 남은 조각은 앞뒤에서 연결한 대사 안에 들어 있으면 같은 대사로 본다
    for order in (range(n), range(n - 1, -1, -1)):
        previous: list[int] = []
        for i in order:
            if result[i][0]:
                previous = result[i][0]
                continue
            if len(u[i]) >= 5:
                part, j = max(((contained(u[i], s[j]), j) for j in previous), default=(0.0, None))
                if part >= 0.7:
                    result[i] = ([j], THRESHOLD)

    used = {j for links, _ in result for j in links}
    for i, (links, _) in enumerate(result):
        if links or len(u[i]) < 4:  # 짧은 발성은 문맥 없이 옮겨 연결하지 않는다
            continue
        before = next((result[k][0][-1] for k in range(i - 1, -1, -1) if result[k][0]), 0)
        after = next((result[k][0][0] for k in range(i + 1, n) if result[k][0]), m - 1)
        near = [j for j in range(max(0, min(before, after) - 3), min(m, max(before, after) + 4))
                if j not in used]
        scored = max(((similarity(u[i], s[j]), j) for j in near), default=(0.0, None))
        if scored[0] >= 0.6:
            result[i] = ([scored[1]], scored[0])
            used.add(scored[1])
    # 장면 순서가 바뀐 영상: 남은 긴 발화와 남은 대사 중 아주 비슷한 것을 찾는다
    for i, (links, _) in enumerate(result):
        if links or len(u[i]) < 6:
            continue
        ratio, j = max(((similarity(u[i], s[j]), j) for j in range(m) if j not in used), default=(0.0, None))
        if ratio >= 0.7:
            result[i] = ([j], ratio)
            used.add(j)
    return result
