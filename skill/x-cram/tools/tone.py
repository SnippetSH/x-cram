"""한국어 발문의 말투: 지시는 '~시오', 상황 설명은 '~이다'.

- tone_issues(q): 한 문제의 발문 안에서 지시문이 '~시오'와 평서형('~쓴다')·'~라'로 섞이거나,
  높임 단계('~습니다', '~세요')가 섞이는 곳. 빌드가 검증이 모두 끝난 문제집에서 알린다 (references/authoring.md).
- tone_key(text): 문장 끝 서술어의 어미를 걷어낸 글. 내용 해시가 이것으로 발문·보기를 보므로
  끝말만 고쳐 말투를 맞춰도("쓴다" → "쓰시오") 검증 기록이 남는다 (validate.content_hash).
"""

from __future__ import annotations

import re

# 지시로 쓰이는 동사의 평서형. "X를 비교한다"처럼 상황 설명에도 흔한 말은 넣지 않는다
INSTR = (r"(쓴다|적는다|그린다|구한다|보인다|답한다|밝힌다|설명한다|계산한다|채운다|고른다|찾는다|나타낸다|서술한다"
         r"|제시한다|증명한다|작성한다|설계한다|완성한다|유도한다|판별한다|기술한다)")


def sentences(text: str) -> list[str]:
    text = re.sub(r"```.*?```", " ", text, flags=re.S)
    text = re.sub(r"\$[^$]*\$|`[^`]*`|#table\(.*?\)\s*$", " X ", text, flags=re.S | re.M)
    text = re.sub(r"\(\d+\s*pts?\)|\[\d+점\]", " ", text)
    return [s.strip() for s in re.split(r"(?<=[.?!])\s+|\n+", text) if re.search(r"[가-힣]", s)]


def kind(s: str) -> str | None:
    s = s.rstrip(" .?!)*")
    if re.search(r"(시오|십시오)$", s):
        return "명령(시오)"
    if re.search(r"(하라|하여라|해라|보라|쓰라|그려라|구하라)$", s):
        return "명령(라)"
    if re.search(r"(습니다|ㅂ니다|니다|세요|까요)$", s):
        return "합쇼·해요"
    if re.search(INSTR + r"$", s):
        return "평서 지시"
    if re.search(r"다$", s):
        return "평서"
    return None


def tone_issues(q: dict) -> list[str]:
    """발문의 말투가 섞인 곳. 보기는 지시가 아니라 진술이므로 높임 단계만 본다. 기출은 문장을 고치지 않으므로 보지 않는다."""
    if q.get("origin", {}).get("kind") == "past":
        return []
    stem = [(kind(s), s) for s in sentences(q.get("stem", ""))]
    choices = [(kind(s), s) for c in q.get("choices", []) for s in sentences(c)]
    ks = {k for k, _ in stem if k}
    bad = []
    if "평서 지시" in ks and ks & {"명령(시오)", "명령(라)"}:
        bad += [f"평서 지시 …{s[-25:]}" for k, s in stem if k == "평서 지시"]
    if "명령(시오)" in ks and "명령(라)" in ks:
        bad += [f"~라 …{s[-25:]}" for k, s in stem if k == "명령(라)"]
    every = ks | {k for k, _ in choices if k}
    if "합쇼·해요" in every and every - {"합쇼·해요"}:
        bad += [f"높임 …{s[-25:]}" for k, s in stem + choices if k == "합쇼·해요"]
    return bad


# ── 해시용: 문장 끝 서술어의 어미 걷어내기 ─────────────────────────────

_BASE, _JONG = 0xAC00, 28
_N, _B = 4, 17  # 받침 ㄴ, ㅂ
# '~어라'처럼 줄어든 꼴은 어간을 되살린다 (지시에 쓰는 낱말만)
_CONTRACTED = {"써": "쓰", "그려": "그리", "채워": "채우", "골라": "고르", "보여": "보이", "밝혀": "밝히", "찾아": "찾", "적어": "적"}
# 문장이 끝나는 자리: 마침표·물음표·느낌표, 또는 줄 끝 (닫는 괄호·굵게 표시는 넘는다)
_END = re.compile(r"([가-힣]+)(?=[.?!][.?!)*\]]*(?:\s|$)|[)*]*[ \t]*(?:\n|$))")


def _jong(ch: str) -> int:
    code = ord(ch) - _BASE
    return code % _JONG if 0 <= code < 11172 else -1


def _drop_jong(ch: str) -> str:
    return chr(ord(ch) - _jong(ch))


def _stem(w: str) -> str:
    for suf in ("하여라", "해라"):
        if w.endswith(suf) and len(w) > len(suf):
            return w[: -len(suf)] + "하"
    for suf in ("십시오", "시오", "세요", "라"):
        if w.endswith(suf) and len(w) > len(suf):
            base = w[: -len(suf)]
            if suf == "라" and base in _CONTRACTED:
                return _CONTRACTED[base]
            if base.endswith("으") and len(base) > 1:
                base = base[:-1]
            return base
    if w.endswith("습니다") and len(w) > 3:
        return w[:-3]
    if w.endswith("니다") and len(w) > 2 and _jong(w[-3]) == _B:
        return w[:-3] + _drop_jong(w[-3])
    if w.endswith("는다") and len(w) > 2:
        return w[:-2]
    if w.endswith("다") and len(w) > 1:
        if _jong(w[-2]) == _N:
            return w[:-2] + _drop_jong(w[-2])
        return w[:-1]
    return w


def tone_key(text: str) -> str:
    """'값을 쓴다.', '값을 쓰시오.', '값을 쓰라.'가 같아지게 문장 끝 서술어를 어간으로 바꾼 글. 어간·시제·부정은 남는다."""
    return _END.sub(lambda m: _stem(m.group(1)), text)
