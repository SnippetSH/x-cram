#!/usr/bin/env python3
"""글을 기계적으로 견주는 부품. 판단은 하지 않고 수치와 후보만 낸다.

    깨진 글 판별      garbled()          뽑힌 글에 깨진 글자·한 글자짜리 줄이 많은 쪽 (수식·글꼴이 깨진 쪽)
    증분 슬라이드      overlay_groups()   앞 쪽의 글이 다음 쪽에 그대로 들어 있는 쪽 묶음 (애니메이션으로 쪼개진 슬라이드)
    글 유사도          similarity()       글자 묶음 유사도, 수·이름을 가리고 다시 견준 유사도, 낱말 겹침
    재출제 후보        find_repeats()     다른 시험의 문항끼리 견줘 같은 문제·변형 후보를 찾는다
    소문항 나누기      split_parts()      문항 원문을 공통 발문과 소문항들로
    비슷한 이름        close()            없는 id·파일 이름에 가장 가까운 후보
"""

from __future__ import annotations

import difflib
import re
import unicodedata

# ── 깨진 글 ─────────────────────────────────────────────────

GARBLED_BAD_RATIO = 0.04  # 깨진 글자가 글자의 이만큼을 넘으면
GARBLED_BAD_MIN = 4
GARBLED_SINGLE_RATIO = 0.35  # 한 글자짜리 줄이 줄의 이만큼을 넘으면
GARBLED_SINGLE_MIN = 8

_CID = re.compile(r"\(cid:\d+\)")


def _is_bad(ch: str) -> bool:
    code = ord(ch)
    if ch == "\ufffd" or 0xE000 <= code <= 0xF8FF or code >= 0xF0000:
        return True  # 대체 문자, 사용자 정의 영역(글꼴에만 있는 기호)
    return code < 32 and ch not in "\n\t\r"


def garble_stats(text: str) -> dict:
    """뽑힌 글이 얼마나 깨졌는지: 깨진 글자 수와 비율, 한 글자짜리 줄 수와 비율."""
    cids = len(_CID.findall(text))
    body = _CID.sub("", text)
    # 줄머리의 사용자 정의 글자는 글머리 기호(Wingdings)다: 깨진 글자로 세지 않는다
    body = "\n".join(ln[1:] if ln[:1] and 0xE000 <= ord(ln[0]) <= 0xF8FF else ln for ln in (x.lstrip() for x in body.splitlines()))
    chars = [ch for ch in body if not ch.isspace()]
    bad = sum(1 for ch in chars if _is_bad(ch)) + cids
    lines = [ln.strip() for ln in body.splitlines() if ln.strip()]
    single = sum(1 for ln in lines if len(ln) == 1)
    return {"chars": len(chars) + cids, "bad": bad, "bad_ratio": bad / max(len(chars) + cids, 1),
            "lines": len(lines), "single": single, "single_ratio": single / max(len(lines), 1)}


UNREADABLE_RATIO = 0.6  # 깨진 글자가 이만큼을 넘으면 글 층이 쓸모없다 (글꼴에 글자 정보가 없는 옛 PDF)


def unreadable(text: str) -> bool:
    """글 층이 있지만 거의 다 깨진 기호라 읽을 수 없는 쪽. 스캔처럼 이미지로 옮긴다."""
    st = garble_stats(text)
    return st["chars"] >= 20 and st["bad_ratio"] >= UNREADABLE_RATIO


def broken_transcription(text: str) -> str:
    """옮겨 적은 글에 뽑기에서 깨진 흔적이 남았으면 그 조각, 아니면 ''.
    (위첨자·꺾쇠가 '?'로 바뀐 'r(t)=?t,t?,t??', 대체 문자, 제어 문자)"""
    m = re.search(r"[\ufffd\x00-\x08\x0b\x0c\x0e-\x1f]|\?\?|\?(?=[\w,)\]⟩}])|(?<=[,(⟨=])\?", text)
    if not m:
        return ""
    return text[max(0, m.start() - 12): m.end() + 12].replace("\n", " ")


def garbled(text: str) -> str:
    """깨진 쪽이면 이유를 한 마디로, 아니면 ''. 글자 수가 많아도 수식·글꼴이 깨졌으면 이미지를 봐야 한다."""
    st = garble_stats(text)
    if st["bad"] >= GARBLED_BAD_MIN and st["bad_ratio"] >= GARBLED_BAD_RATIO:
        return f"깨진 글자 {st['bad']}자"
    if st["single"] >= GARBLED_SINGLE_MIN and st["single_ratio"] >= GARBLED_SINGLE_RATIO:
        return f"한 글자짜리 줄 {st['single']}개"
    return ""


# ── 증분 슬라이드 ───────────────────────────────────────────

OVERLAY_MIN_CHARS = 30  # 이보다 글이 적은 쪽은 묶지 않는다 (그림뿐인 쪽은 글로 견줄 수 없다)


def _lines(text: str) -> list[str]:
    return [" ".join(ln.split()) for ln in text.splitlines() if ln.strip()]


def _is_subsequence(small: list[str], big: list[str]) -> bool:
    it = iter(big)
    return all(any(line == other for other in it) for line in small)


def overlay_groups(texts: dict[int, str], info: dict[int, dict] | None = None) -> dict[int, int]:
    """{묶인 쪽: 그 묶음의 마지막(완성된) 쪽}. 이어진 두 쪽에서 앞 쪽의 줄이 뒤 쪽에 차례대로 모두 들어 있고
    그림 수가 줄지 않으면 같은 슬라이드의 앞 단계로 본다. 쪽 번호가 찍힌 자료는 번호가 같아야 줄이 모두 겹친다."""
    info = info or {}
    merged: dict[int, int] = {}
    pages = sorted(texts)
    for a, b in zip(pages, pages[1:]):
        if b != a + 1:
            continue
        la, lb = _lines(texts[a]), _lines(texts[b])
        if sum(len(x) for x in la) < OVERLAY_MIN_CHARS or len(la) > len(lb):
            continue
        ia, ib = info.get(a, {}), info.get(b, {})
        if ia.get("images", 0) > ib.get("images", 0) or ia.get("drawings", 0) > ib.get("drawings", 0):
            continue
        if la == lb and ia.get("images", 0) == ib.get("images", 0) and ia.get("drawings", 0) == ib.get("drawings", 0):
            continue  # 글도 그림 수도 같다: 무엇이 다른지 글로는 알 수 없으니 둘 다 남긴다
        if _is_subsequence(la, lb):
            merged[a] = b
    # 사슬(1→2→3)은 마지막 쪽으로 모은다
    for page in sorted(merged, reverse=True):
        while merged[page] in merged:
            merged[page] = merged[merged[page]]
    return merged


# ── 글 유사도 ───────────────────────────────────────────────

# 낱말 겹침을 볼 때 빼는 말: 어느 문항·답변에나 나오는 말
STOPWORDS = frozenset("""
the a an of to in on at for and or is are was were be been by with as that this these those it its from which what
when where how why not no yes do does did can could will would should may might must have has had if then than
each all any some one two three following given below above explain describe write show find compute calculate
determine answer question problem points point pts true false value values use using used
다음 대해 대한 설명 서술 하시오 쓰시오 구하시오 답하시오 보이시오 무엇 어떤 어느 경우 때문 이다 있다 없다 한다 된다 하는 되는
이를 그리고 또는 또한 따라 위해 통해 대하여 관하여 각각 모두 아래 위의 문제 문항 보기 정답 풀이 해설 강의 자료 내용
예시 예제 구하기 계산하기 쓰기 채우기 고르기 관련 이유 차이 종류 방법 나옴 나왔음 있었음 했음 것임 주고 주어졌을 정도 부분
으로 에서 에게 이란 이라는
""".split())

PARTICLES = ("으로", "에서", "에게", "이란", "이라는", "란", "은", "는", "이", "가", "을", "를", "의", "에", "와", "과", "도", "로", "만")

_WORD = re.compile(r"0x[0-9a-f_]+|[a-z][a-z0-9_]*|\d+(?:\.\d+)?|[가-힣]+")  # bit-band는 bit, band로 나뉜다 (bit band와 같게)


def words(text: str, stop: bool = True) -> list[str]:
    """글의 낱말 (소문자). 영어·숫자는 그대로, 한글은 끝의 조사를 뗀다. 두 글자 미만과 흔한 말은 뺀다."""
    found = []
    for w in _WORD.findall(unicodedata.normalize("NFKC", text).lower()):
        if "\uac00" <= w[-1] <= "\ud7a3":
            for p in PARTICLES:
                if w.endswith(p) and len(w) - len(p) >= 2:
                    w = w[: -len(p)]
                    break
        w = w.replace("_", "") if w.startswith("0x") else w
        if len(w) < 2 or (stop and w in STOPWORDS):
            continue
        found.append(w)
    return found


_NUM = re.compile(r"0x[0-9a-f_]+|0b[01_]+|\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:[._]\d+)*")  # 1,000은 한 수, (3,2,1)은 세 수
_NAMED = re.compile(r"\b([a-z]{1,3})\d+\b")  # r0, r12, x1, q3: 번호만 다른 이름
_SINGLE = re.compile(r"(?<![a-z0-9])[a-z](?![a-z0-9])")  # 한 글자 이름 (x, y, n)
_PART_MARK = re.compile(r"(?m)^\s*\(?(?:[a-z]|\d{1,2}|[ㄱ-ㅎ]|[가나다라마바사아자차카타파하])\s*[.):]\s*")
# 배점: (3점), [5 pts], (10 points), (16 points = 5 + 5 + 3 + 3), (30 points, 3 points each)
_POINTS = re.compile(r"[\[(（]\s*(\d+(?:\.\d+)?)\s*(?:점|pts?\.?|points?|marks?)(?![a-z])([^\])）\n]{0,40})[\])）]", re.I)


def norm(text: str, mask: bool = False) -> str:
    """견주기 좋게: 전각을 풀고 소문자로, 소문항 표시·배점·문장 부호·공백을 뺀다. mask면 수와 이름을 가린다."""
    text = unicodedata.normalize("NFKC", text).lower()
    text = _POINTS.sub(" ", text)
    text = _PART_MARK.sub(" ", text)
    if mask:
        text = _NAMED.sub(lambda m: m.group(1) + "0", text)
        text = _NUM.sub("0", text)
        text = _SINGLE.sub("v", text)
    return re.sub(r"[^0-9a-z가-힣]+", "", text)


def numbers(text: str) -> frozenset[str]:
    """글에 나온 수들 (소문항 표시와 배점은 뺀다). 두 문항이 수만 다른지 볼 때 쓴다."""
    text = _PART_MARK.sub(" ", _POINTS.sub(" ", unicodedata.normalize("NFKC", text).lower()))
    return frozenset(re.sub(r"[,_]", "", m).rstrip(".") for m in _NUM.findall(text))


def grams(text: str, n: int = 3) -> set[str]:
    return {text[i : i + n] for i in range(max(len(text) - n + 1, 0))}


def jaccard(a: set, b: set) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


def similarity(a: str, b: str) -> dict:
    """두 글의 유사도. raw: 글자 묶음(3글자) 유사도 / masked: 수와 이름을 가리고 다시 / overlap: 짧은 쪽 낱말이 긴 쪽에 든 비율."""
    wa, wb = set(words(a)), set(words(b))
    short = min(len(wa), len(wb))
    return {"raw": jaccard(grams(norm(a)), grams(norm(b))),
            "masked": jaccard(grams(norm(a, mask=True)), grams(norm(b, mask=True))),
            "overlap": len(wa & wb) / short if short else 0.0, "shared": sorted(wa & wb), "short": short}


# ── 소문항 ──────────────────────────────────────────────────

_PART_LINE = re.compile(r"^\s*\(?([A-Za-z]|\d{1,2}|[ㄱ-ㅎ]|[가나다라마바사아자차카타파하])\s*[.):]")
_FIRST_MARKS = {"1", "a", "ㄱ", "가", "i"}  # 소문항 목록이 시작하는 표시


def part_marks(lines: list[str]) -> list[tuple[int, str]]:
    """소문항 표시가 있는 줄: [(줄 번호, 표시) …]. 첫 줄의 문항 번호 머리('5. (50 pts) …')는 뺀다:
    첫 글줄의 표시 다음에 오는 표시가 목록의 처음(1, a, ㄱ …)이면 첫 줄의 것은 소문항이 아니라 문항 번호다."""
    marks = [(i, m.group(1)) for i, line in enumerate(lines) if (m := _PART_LINE.match(line))]
    first = next((i for i, line in enumerate(lines) if line.strip()), None)
    if len(marks) >= 2 and marks[0][0] == first and marks[1][1].lower() in _FIRST_MARKS:
        marks = marks[1:]
    return marks


def split_parts(text: str) -> tuple[str, list[tuple[str, str]]]:
    """문항 원문 → (공통 발문, [(소문항 표시, 그 소문항의 글) …]). 소문항은 줄머리의 표시(a. / (2) / ㄴ.)로 나눈다.
    표시가 하나뿐이면 소문항으로 보지 않는다 (본문의 '1.' 같은 것). 첫 줄의 문항 번호 머리는 공통 발문에 든다 (part_marks)."""
    lines = text.splitlines()
    marks = part_marks(lines)
    if len(marks) < 2:
        return text.strip(), []
    parts = []
    for k, (i, label) in enumerate(marks):
        end = marks[k + 1][0] if k + 1 < len(marks) else len(lines)
        parts.append((label, "\n".join(lines[i:end]).strip()))
    return "\n".join(lines[: marks[0][0]]).strip(), parts


def part_points(text: str) -> float | None:
    """글에 적힌 배점: '(3점)', '[5 pts]', '(10 points)'."""
    m = _POINTS.search(text)
    return float(m.group(1)) if m else None


def points_breakdown(text: str) -> tuple[float | None, list[float], float | None]:
    """문항 머리의 배점 표시를 (총점, 소문항별 배점들, 소문항 하나의 배점)으로 푼다.
    '(16 points = 5 + 5 + 3 + 3)' → (16, [5, 5, 3, 3], None) / '(30 points, 3 points each)' → (30, [], 3)."""
    m = _POINTS.search(text)
    if not m:
        return None, [], None
    rest = m.group(2) or ""
    split = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", rest.split("=", 1)[1])] if "=" in rest else []
    each = re.search(r"(\d+(?:\.\d+)?)\s*(?:점|pts?\.?|points?|marks?)?\s*(?:each|씩)|각\s*(\d+(?:\.\d+)?)", rest, flags=re.I)
    return float(m.group(1)), split, float(each.group(1) or each.group(2)) if each else None


def points_of_parts(text: str, total: float | None = None) -> dict[str, tuple[float, bool]]:
    """소문항 표시(소문자) → (배점, 어림인가). 소문항에 적힌 배점, 머리의 나눈 배점('= 5 + 5'), '각 3점' 순으로 찾고,
    없으면 문항 배점을 소문항 수로 나눈다(어림)."""
    stem, parts = split_parts(text)
    head_total, split, each = points_breakdown(stem or text)
    total = total if total is not None else head_total
    found = {}
    for i, (label, body) in enumerate(parts):
        own = part_points(body)
        if own is not None:
            found[label.lower()] = (own, False)
        elif len(split) == len(parts):
            found[label.lower()] = (split[i], False)
        elif each is not None:
            found[label.lower()] = (each, False)
        elif total is not None:
            found[label.lower()] = (float(total) / len(parts), True)
    return found


# ── 재출제·변형 후보 ────────────────────────────────────────

SAME = 0.75  # 글자 묶음 유사도가 이 이상이면 거의 같은 문제
REPEAT_THRESHOLD = 0.5
RECALLED_OVERLAP = 0.5  # 후기(기억으로 옮긴 글)는 낱말 겹침으로만 견준다: 짧은 쪽 낱말의 절반 이상, 둘 이상
MIN_UNIT_CHARS = 25
MIN_RECALLED_CHARS = 8


def _exam_key(source: dict) -> tuple:
    exam = source.get("exam") or {}
    return (exam.get("year"), str(exam.get("semester") or ""), exam.get("name") or "") if exam else ("?", source.get("id"))


def find_repeats(evidence: dict | None, threshold: float = REPEAT_THRESHOLD) -> list[dict]:
    """다른 시험의 문항(소문항)끼리 견줘 같은 문제·변형 후보 쌍을 낸다. 같은 시험의 시험지와 후기는 견주지 않는다.
    쌍마다 {a, b, part_a, part_b, raw, masked, overlap, kind, shared}. kind: same 거의 같음 / variant 수·이름만 다름 /
    similar 비슷함 / recalled 후기와 낱말이 겹침. 같은 개념을 묻는지는 읽는 쪽이 정한다."""
    if not evidence:
        return []
    sources = {s["id"]: s for s in evidence.get("sources", [])}
    units = []  # (문항 id, 소문항, 시험, 원문인가, 글)
    for item in evidence.get("items", []):
        exam = _exam_key(sources.get(item["source"], {"id": item["source"]}))
        full = item.get("fidelity") == "full"
        text = "\n".join([item.get("text", ""), *item.get("choices", [])])
        stem, parts = split_parts(text)
        least = MIN_UNIT_CHARS if full else MIN_RECALLED_CHARS
        if len(norm(text)) >= least:
            units.append((item["id"], "", exam, full, text))
        for label, body in parts:
            if len(norm(body)) >= least:
                units.append((item["id"], label, exam, full, body))
    cached = [(norm(u[4]), norm(u[4], mask=True)) for u in units]
    gr = [(grams(r), grams(m)) for r, m in cached]
    ws = [set(words(u[4])) for u in units]
    nums = [numbers(u[4]) for u in units]
    pairs = []
    for i, a in enumerate(units):
        for j in range(i + 1, len(units)):
            b = units[j]
            if a[2] == b[2] or a[0] == b[0]:
                continue
            both_full = a[3] and b[3]
            short = min(len(ws[i]), len(ws[j]))
            overlap = len(ws[i] & ws[j]) / short if short else 0.0
            if both_full:
                raw, masked = jaccard(gr[i][0], gr[j][0]), jaccard(gr[i][1], gr[j][1])
                if max(raw, masked) < threshold:
                    continue
                # 수와 이름을 가리면 같아지는데 적힌 수가 다르면 변형, 수까지 같으면 같은 문제
                kind = ("same" if nums[i] == nums[j] else "variant") if masked >= SAME else "same" if raw >= SAME else "similar"
            else:
                # 기억으로 옮긴 글은 짧고 표현이 달라 글자 묶음으로는 안 잡힌다
                if len(ws[i] & ws[j]) < 2 or overlap < RECALLED_OVERLAP:
                    continue
                raw, masked, kind = jaccard(gr[i][0], gr[j][0]), jaccard(gr[i][1], gr[j][1]), "recalled"
            pairs.append({"a": a[0], "part_a": a[1], "b": b[0], "part_b": b[1], "raw": round(raw, 2), "masked": round(masked, 2),
                          "overlap": round(overlap, 2), "kind": kind, "shared": sorted(ws[i] & ws[j])[:12]})
    # 문항 전체끼리 잡힌 쌍이 있으면 그것 하나만 남긴다 (그 문항들의 소문항 쌍은 같은 말이다).
    # 없으면 소문항 쌍들을 남기되, 한 소문항에는 가장 잘 맞는 상대 하나만 둔다.
    for p in pairs:
        p["_score"] = max(p["raw"], p["masked"]) if p["kind"] != "recalled" else p["overlap"]
    whole = {(p["a"], p["b"]) for p in pairs if not p["part_a"] and not p["part_b"]}
    kept: dict[tuple, dict] = {}
    for p in sorted(pairs, key=lambda p: -p["_score"]):
        key = (p["a"], p["b"])
        if key in whole:
            if not p["part_a"] and not p["part_b"]:
                kept[key] = p
            continue
        ka, kb = (*key, "a", p["part_a"]), (*key, "b", p["part_b"])
        if ka in kept or kb in kept:
            continue
        kept[ka] = kept[kb] = p
    best = {id(p): p for p in kept.values()}
    order = {"same": 0, "variant": 1, "similar": 2, "recalled": 3}
    return sorted(({k: v for k, v in p.items() if not k.startswith("_")} | {"score": round(p["_score"], 2)} for p in best.values()),
                  key=lambda p: (order[p["kind"]], -p["score"], p["a"], p["b"]))


def cluster(pairs: list[dict]) -> list[list[str]]:
    """쌍으로 이어진 문항들을 묶음으로 (문항 id 기준)."""
    parent: dict[str, str] = {}

    def find(x: str) -> str:
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for p in pairs:
        parent[find(p["a"])] = find(p["b"])
    groups: dict[str, list[str]] = {}
    for x in parent:
        groups.setdefault(find(x), []).append(x)
    return sorted((sorted(g) for g in groups.values()), key=lambda g: (-len(g), g))


# ── 비슷한 이름 ─────────────────────────────────────────────


def close(name: str, candidates, n: int = 3) -> list[str]:
    """없는 이름에 가장 가까운 후보들 (대소문자 무시). 다시 찾아보지 않고 바로 고쳐 부를 수 있게."""
    pool = list(dict.fromkeys(str(c) for c in candidates))
    lower = {c.lower(): c for c in pool}
    hits = [lower[x] for x in difflib.get_close_matches(name.lower(), list(lower), n=n, cutoff=0.5)]
    for c in pool:  # 일부만 적은 경우 (p21 → Lecture_4#p21)
        if name.lower() in c.lower() and c not in hits and len(hits) < n:
            hits.append(c)
    return hits[:n]


def hint(name: str, candidates, n: int = 3) -> str:
    near = close(name, candidates, n)
    return f" 비슷한 것: {', '.join(near)}" if near else ""
