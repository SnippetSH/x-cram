#!/usr/bin/env python3
"""문제 풀 다루기: 무엇이 이미 나왔는지 보기, 겹치는 문제 찾기, 풀에서 뽑아 세트 만들기.

    xcram pool <과목 폴더>                       # 토픽별로 이미 낸 문제와 각도, 세트 목록, 다음 회차·id
    xcram similar <과목 폴더> [id ...]           # 서로 비슷한 문제, 시험 단서와 비슷한 문제 찾기
    xcram draw <과목 폴더> --count 20 [--seed 7] # 검증된 문제에서 토픽 가중치대로 뽑아 sets/draw<N>.json 을 만든다
    xcram draw <과목 폴더> --lectures "lec0[5-8]*"  # 범위 안의 문제만 (--count 없으면 범위 안 전부)
    xcram draw <과목 폴더> --origin past         # 기출만 (made: 만든 문제만)

세트는 문제집 구성 하나다. 기본 세트는 workbook.json, 나머지는 sets/<이름>.json.
`xcram build <과목 폴더> --set <이름>` 으로 output/ 에 뽑는다 (작업 파일은 build/<이름>/).
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import random
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from textkit import split_parts  # noqa: E402
from validate import Course, load_course, set_names, set_path  # noqa: E402
from verify import verification_states  # noqa: E402

ORIGIN_KO = {"variant": "변형", "reconstructed": "복원", "new": "신규", "fusion": "융합", "past": "기출"}


def _round(q: dict) -> int | None:
    """문제를 만든 회차. 기출은 회차가 없다 (None)."""
    return None if q["origin"]["kind"] == "past" else q.get("round", 1)


def _load(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def _open(course_arg: Path) -> Course:
    course = load_course(course_arg.resolve())
    if course.errors:
        for e in course.errors:
            print(f"오류  {e}")
        sys.exit(1)
    if not course.questions:
        sys.exit("아직 문제가 없다.")
    return course


def _sets(course: Course) -> dict[str, list[str]]:
    """세트 이름 → 문제 id 목록. 기본 세트의 이름은 'workbook'."""
    out = {}
    for name in [None, *set_names(course.path)]:
        wb = _load(set_path(course.path, name), None)
        if isinstance(wb, dict):
            out[name or "workbook"] = [q for sec in wb.get("sections", []) for q in sec.get("questions", [])]
    return out


def _topics(course: Course) -> list[dict]:
    """토픽 지도의 토픽들 (가중치 순). 지도가 없으면 문제에 적힌 토픽으로 대신한다."""
    topics = _load(course.path / "work" / "topic_map.json", {}).get("topics", [])
    known = {t["id"] for t in topics}
    extra = sorted({q["topic"] for q in course.questions.values()} - known)
    topics = sorted(topics, key=lambda t: -t.get("weight", 0)) + [{"id": t, "title": t} for t in extra]
    if not any("weight" in t for t in topics):
        for t in topics:
            t["weight"] = 1 / len(topics)
    return topics


def _scope(course: Course, name: str | None):
    """(쓰는 범위, 범위 밖 문제 id, 범위 밖 토픽 id). 범위가 없으면 (None, 빈 집합, 빈 집합).
    문제는 근거 쪽이 모두 범위 안이어야 안이다. 토픽은 강의 쪽이 적혀 있는데 하나도 범위 안이 아니면 밖이다."""
    from scope import hidden_ids, load_scope

    scope = load_scope(course.path, name)
    if scope is None:
        return None, set(), set()
    from index import labels_by_stem, open_db

    con = open_db(course.path)
    try:
        hidden = hidden_ids(con.execute("SELECT id, kind, file, page, label FROM docs").fetchall(),
                            con.execute("SELECT src, rel, dst, part FROM links").fetchall(), scope)
    finally:
        con.close()
    labels = labels_by_stem(course.path)
    out_topics = set()
    for t in _topics(course):
        spots = [(str(lec.get("file", "")), pg) for lec in t.get("lectures") or [] for pg in lec.get("pages") or []]
        if spots and not any(scope.has(f, pg, labels[Path(f).stem].label(pg) if Path(f).stem in labels else None) for f, pg in spots):
            out_topics.add(t["id"])
    return scope, hidden & set(course.questions), out_topics


def _plain(text: str) -> str:
    """마크업을 걷어낸 글. 코드 블록은 뺀다."""
    text = re.sub(r"```.*?```", " ", text, flags=re.S)
    return re.sub(r"[`*_$\\\[\]#]+", "", text)


def _excerpt(q: dict, n: int = 46) -> str:
    s = " ".join(_plain(q["stem"]).split())
    return s[:n] + ("…" if len(s) > n else "")


# ── pool ────────────────────────────────────────────────────


def cmd_pool(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="xcram pool", description="문제 풀 현황")
    ap.add_argument("course", type=Path)
    ap.add_argument("--json", action="store_true", help="기계가 읽을 수 있는 꼴로 출력")
    ap.add_argument("--scope", help="이 시험 범위로 본다 (기본: xcram scope로 정해 둔 범위). all이면 범위 없이 전부")
    opts = ap.parse_args(argv)
    course = _open(opts.course)
    scope, q_out, t_out = _scope(course, opts.scope)
    states = verification_states(course)
    sets = _sets(course)
    by_topic = defaultdict(list)
    for qid in sorted(course.questions):
        by_topic[course.questions[qid]["topic"]].append(qid)
    rounds = sorted({r for q in course.questions.values() if (r := _round(q)) is not None})
    next_round = max(rounds, default=0) + 1
    next_id = f"q-{max(int(q[2:]) for q in course.questions) + 1:04d}"
    n_past = sum(1 for q in course.questions.values() if _round(q) is None)
    # 튜터(x-tutor)가 쌓은 약점 기록. 새 회차에서 그 토픽과 각도에 자리를 더 준다
    weak, stray = _weak_by_topic(course)

    if opts.json:
        print(json.dumps({
            "next_round": next_round,
            "next_id": next_id,
            **({"scope": {"name": scope.name, "files": scope.describe(), "questions_outside": sorted(q_out), "topics_outside": sorted(t_out)}}
               if scope else {}),
            "sets": {k: len(v) for k, v in sets.items()},
            "topics": [
                {
                    "id": t["id"], "title": t.get("title", t["id"]), "grade": t.get("grade"), "weight": t.get("weight"),
                    "asked_as": t.get("asked_as", []),
                    **({"in_scope": t["id"] not in t_out} if scope else {}),
                    "weak_points": [{k: w.get(k) for k in ("id", "what", "seen", "last", "cards", "found_by") if w.get(k) is not None}
                                    for w in weak.get(t["id"], [])],
                    "questions": [
                        {
                            "id": qid, "round": _round(course.questions[qid]), "type": course.questions[qid]["type"],
                            "origin": course.questions[qid]["origin"]["kind"], "angle": course.questions[qid].get("angle"),
                            "difficulty": course.questions[qid].get("difficulty"),
                            "variant_of": course.questions[qid].get("variant_of"), "verdict": states[qid]["verdict"],
                            "past": course.questions[qid]["origin"].get("label"),
                            "excerpt": _excerpt(course.questions[qid], 80),
                            **({"in_scope": qid not in q_out} if scope else {}),
                        }
                        for qid in by_topic.get(t["id"], [])
                    ],
                }
                for t in _topics(course)
            ],
            "weak_points_without_topic": [{k: w.get(k) for k in ("id", "topic", "what", "seen", "last", "cards") if w.get(k) is not None} for w in stray],
        }, ensure_ascii=False, indent=2))
        return 0

    verified = sum(1 for s in states.values() if s["verdict"] == "verified")
    print(f"문제 {len(course.questions)}개 (검증 통과 {verified}개) · 회차 {', '.join(map(str, rounds)) or '없음'}"
          + (f" · 기출 {n_past}개" if n_past else ""))
    print("세트  " + " · ".join(f"{name} {len(ids)}문제" for name, ids in sets.items()))
    print(f"다음 회차 {next_round} · 다음 문제 id {next_id}")
    if scope:
        print(f"지금 보는 범위: {scope.name} ({scope.describe()}) · 범위 밖 토픽 {len(t_out)}개, 문제 {len(q_out)}개에 [범위 밖] 표시 · "
              "새 회차는 범위 안의 토픽으로 낸다 · 전부 보려면 --scope all")
    print()
    for t in _topics(course):
        ids = by_topic.get(t["id"], [])
        head = f"{t.get('grade') or '-'} {t.get('weight', 0):.3f}  {t['id']}" + ("  [범위 밖]" if t["id"] in t_out else "")
        if not ids:
            print(f"{head}  — 아직 문제 없음")
        else:
            types = Counter(course.questions[q]["type"] for q in ids)
            print(f"{head}  문제 {len(ids)}개 · " + " ".join(f"{k}×{v}" for k, v in types.most_common()))
        for w in weak.get(t["id"], []):
            how = f"  (강의 쪽 {w['found_by']}로 찾은 토픽. 기록에는 '{w.get('topic')}')" if w.get("found_by") else ""
            print(f"   ! 약점 {w.get('id', '')} ({w.get('seen', 1)}회): {w.get('what', '')}{how}")
        for qid in ids:
            q = course.questions[qid]
            mark = {"verified": " ", "flagged": "×", "pending": "?"}[states[qid]["verdict"]]
            angle = q.get("angle") or f"(각도 미기록) {_excerpt(q)}"
            variant = f" ← {q['variant_of']}의 수치 변형" if "variant_of" in q else ""
            when = f"[{q['origin']['label']}]" if _round(q) is None else f"[{_round(q)}회]"
            level = f"난{q['difficulty']}" if "difficulty" in q else "   " if q["origin"]["kind"] == "past" else "난-"
            print(f"   {mark} {qid} {when} {q['type']:<5} {level} {ORIGIN_KO[q['origin']['kind']]}  {angle}{variant}"
                  + ("  [범위 밖]" if qid in q_out else ""))
    for w in stray:
        where = f", 강의 쪽 {', '.join(w['cards'])}" if w.get("cards") else ""
        print(f"! 약점 {w.get('id', '')} (토픽 '{w.get('topic')}'가 지도에 없다{where}, {w.get('seen', 1)}회): {w.get('what', '')}")
    print("\n? = 검증 대기, × = 검증 탈락(기출은 검토 필요), 난N = 난이도(1~5). 새 회차는 여기 없는 각도와 유형으로 낸다."
          + (" ! = 학생이 틀린 것(약점). 그 토픽과 각도에 자리를 더 준다." if weak else ""))
    return 0


def _weak_by_topic(course: Course) -> tuple[dict[str, list[dict]], list[dict]]:
    """튜터(x-tutor)가 쌓은 약점 기록을 토픽별로 묶는다. (토픽 id → 약점들, 토픽을 찾지 못한 약점들)
    약점에 적힌 토픽 이름이 지도에 없으면(튜터를 쓸 때는 토픽 지도가 없었을 수 있다) 같이 적힌 강의 쪽(cards)을 다루는 토픽을 찾는다.
    여러 토픽이 걸리면 가중치가 가장 높은 것 하나에 붙인다 (약점 하나에 자리 하나)."""
    topics = _topics(course)
    ids = {t["id"] for t in topics}
    by_page = defaultdict(list)  # (파일 이름, PDF 쪽) → 토픽들
    for t in topics:
        for lec in t.get("lectures") or []:
            for page in lec.get("pages") or []:
                by_page[(Path(str(lec.get("file", ""))).stem, page)].append(t)
    weak, stray = defaultdict(list), []
    for w in _load(course.path / "work" / "weak_points.json", {}).get("items", []):
        if w.get("resolved"):
            continue  # 고쳐진 약점에는 자리를 더 주지 않는다
        if w.get("topic") in ids:
            weak[w["topic"]].append(w)
            continue
        found = None  # (토픽, 그 토픽을 찾게 해 준 카드 id)
        for cid in w.get("cards") or []:
            m = re.fullmatch(r"(.+?)#p(\d+)(#\d+)?", str(cid))
            for t in by_page.get((m.group(1), int(m.group(2))), []) if m else []:
                if found is None or (t.get("weight") or 0) > (found[0].get("weight") or 0):
                    found = (t, cid)
        if found:
            weak[found[0]["id"]].append({**w, "found_by": found[1]})
        else:
            stray.append(w)
    return weak, stray


# ── similar ─────────────────────────────────────────────────


def _split(text: str) -> tuple[str, str]:
    """(글, 코드)로 나눈다. 같은 코드를 싣고 다른 것을 묻는 문제를 구별하기 위해서다."""
    code = " ".join(re.findall(r"```.*?```", text, flags=re.S))
    return _plain(text), re.sub(r"```\w*", "", code)


def _grams(text: str, n: int = 3) -> set[str]:
    s = re.sub(r"\s+", " ", text.lower()).strip()
    return {s[i : i + n] for i in range(max(len(s) - n + 1, 0))}


def _jaccard(a: set, b: set) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


# ── 수식의 꼴 ──
# 수학 문제는 글이 짧고 핵심이 식이라 글자 유사도로는 "곡선만 조금 바꾼 같은 문제"를 놓친다.
# 식을 낱말(이름, 수, 연산자)로 끊어 견주고, 수를 가린 꼴로도 견준다 (계수만 바꾼 것을 잡는다).

_SUPERSCRIPT = str.maketrans({"⁰": "^0", "¹": "^1", "²": "^2", "³": "^3", "⁴": "^4", "⁵": "^5", "⁶": "^6", "⁷": "^7", "⁸": "^8", "⁹": "^9",
                              "⟨": "(", "⟩": ")", "〈": "(", "〉": ")", "⟪": "(", "⟫": ")", "−": "-", "·": "*", "×": "*"})
_MATH_TOKEN = re.compile(r"[a-z]+|\d+(?:\.\d+)?|[\^*/+\-=(),]")
_MATH_WORDS = {"sqrt", "sin", "cos", "tan", "ln", "log", "exp", "frac", "pi", "integral", "sum", "lim", "dif", "partial", "nabla"}


def _math_tokens(text: str, typst: bool) -> list[str]:
    """식 부분을 낱말로. Typst 글은 $…$ 안만, 시험지 글은 전부 (수식이 글과 섞여 뽑힌다)."""
    if typst:
        text = " ".join(re.findall(r"\$([^$]*)\$", text))
    else:
        text = re.sub(r"(?m)^\s*\(?[a-z0-9]{1,2}[.)]\s*", " ", text)  # 소문항 표시 (a) 1.
    text = text.translate(_SUPERSCRIPT).lower().replace("<", "(").replace(">", ")")
    tokens = _MATH_TOKEN.findall(text)
    ops = set("^*/+-=(),")

    def keep(i: int, t: str) -> bool:
        if t[0].isdigit() or t in ops or t in _MATH_WORDS:
            return True
        if len(t) > 1:
            return False  # 영어 낱말(find, the, of)은 식이 아니다
        # 한 글자 이름은 식 안에 있을 때만 (관사 a, 'C at the point'의 C는 뺀다)
        near = [tokens[j] for j in (i - 1, i + 1) if 0 <= j < len(tokens)]
        return any(n in ops or n[0].isdigit() for n in near)

    return [t for i, t in enumerate(tokens) if keep(i, t)]


def _math_grams(tokens: list[str], mask: bool = False, n: int = 3) -> set[tuple]:
    if mask:
        tokens = ["N" if t[0].isdigit() else t for t in tokens]
    return {tuple(tokens[i:i + n]) for i in range(max(len(tokens) - n + 1, 0))}


MATH_SAME = 0.6  # 수를 가린 식의 꼴이 이만큼 들어 있고 (짧은 쪽의 식 조각 가운데 긴 쪽에도 있는 비율)
MATH_RAW = 0.6  # 수를 가리지 않은 식의 두 낱말 묶음도 이만큼 들어 있고
MATH_ASK = 0.75  # 묻는 말(curvature, 접평면, 극값 …)도 이만큼 같아야 "계수만 바꾼 같은 문제" 후보로 본다
MATH_PROSE = 0.15

_ASK_STOP = set("""find evaluate compute determine calculate show prove explain write give given using use with from that this
these those there their then than when where which what each every following function functions value values point points
curve curves number numbers following answer exact form your into onto about between such only also must does have
다음 구하시오 구하라 구하여라 함수 점에서 값을 값은 있다 이다 하자 대하여 대한 위의 주어진 다음의""".split())


def _ask_words(text: str) -> set[str]:
    """식을 뺀 글에서 무엇을 묻는지 드러내는 낱말 (curvature, osculating, 접평면, 극값)."""
    text = re.sub(r"\$[^$]*\$", " ", text).lower()
    words = re.findall(r"[a-z]{4,}|[가-힣]{2,}", text)
    return {w for w in words if w not in _ASK_STOP}


def _asks_same(mine: str, other: str) -> float:
    """내 문제의 묻는 말이 다른 글에 든 비율 (낱말 앞부분이 같으면 같다: point/points, 곡률/곡률을)."""
    words = _ask_words(mine)
    if not words:
        return 0.0
    other = re.sub(r"\$[^$]*\$", " ", other).lower()
    return sum(1 for w in words if w[: max(4, len(w) - 2)] in other) / len(words)


def _same_math(a_tokens: list[str], b_tokens: list[str], a_text: str, b_text: str) -> float | None:
    """식의 꼴이 같고(수를 가려도, 가리지 않아도) 묻는 말도 같으면 꼴 점수, 아니면 None."""
    if min(len(a_tokens), len(b_tokens)) < MATH_MIN_TOKENS:
        return None
    form = _contained(_math_grams(a_tokens, mask=True), _math_grams(b_tokens, mask=True))
    raw = _contained(_math_grams(a_tokens, n=2), _math_grams(b_tokens, n=2))
    if form >= MATH_SAME and raw >= MATH_RAW and _asks_same(a_text, b_text) >= MATH_ASK:
        return form
    return None


def _contained(a: set, b: set) -> float:
    """짧은 쪽이 긴 쪽에 든 비율. 시험 문항은 소문항·조건이 더 붙어 있어 Jaccard로는 작게 나온다."""
    small, big = (a, b) if len(a) <= len(b) else (b, a)
    return len(small & big) / len(small) if small else 0.0
MATH_MIN_TOKENS = 8  # 식이 이보다 짧으면 식으로 견주지 않는다


def _item_parts(item: dict) -> list[str]:
    """시험 문항을 견줄 단위로: 문항 전체, 그리고 소문항이 있으면 '공통 발문 + 소문항' 하나씩.
    문항 하나에 소문항이 여럿이면 한 소문항만 닮은 문제가 전체와는 덜 닮아 보이기 때문이다."""
    text = item["text"] + " " + " ".join(item.get("choices", []))
    head, parts = split_parts(item["text"])
    return [text] + [head + "\n" + body for _, body in parts]


def _question_text(q: dict) -> str:
    return q["stem"] + " " + " ".join(q.get("choices", []))


# 언어가 다르면 글자 묶음이 겹치지 않아 같은 문제도 유사도가 0에 가깝다.
# 그런 쌍은 언어와 상관없는 단서(수치, 코드, 출처 쪽)로 후보만 추리고, 같은 문제인지는 에이전트가 읽고 정한다.

SIGNAL = 0.5  # 수치가 이만큼 겹치면 단서로 본다
SAME_CODE = 0.8


def _lang(text: str) -> str | None:
    """글의 언어. 수식과 코드를 빼고 한글이 20% 이상이면 ko (용어만 영어인 한국어 발문이 많다). 글자가 없으면 None."""
    text = re.sub(r"```.*?```|`[^`]*`|\$[^$]*\$", " ", text, flags=re.S)
    hangul, latin = len(re.findall(r"[가-힣]", text)), len(re.findall(r"[A-Za-z]", text))
    if not hangul + latin:
        return None
    return "ko" if hangul / (hangul + latin) >= 0.2 else "en"


def _differ(a: str | None, b: str | None) -> bool:
    return a is not None and b is not None and a != b


def _numbers(text: str) -> set[float]:
    """글에 나온 수 (코드 블록 제외). R0, C_1처럼 이름에 붙은 숫자는 뺀다."""
    text = re.sub(r"```.*?```", " ", text, flags=re.S)
    found = re.findall(r"(?<![\w.])(0[xX][0-9a-fA-F]+|\d+(?:\.\d+)?)", text)
    return {float(int(n, 16)) if n[:2] in ("0x", "0X") else float(n) for n in found}


def _param_values(value) -> set[float]:
    """params에 든 수. 키 이름은 문제마다 다를 수 있어 값만 본다."""
    if isinstance(value, dict):
        return set().union(*map(_param_values, value.values()))
    if isinstance(value, list):
        return set().union(*map(_param_values, value))
    if isinstance(value, str):
        return _numbers(value)
    return {float(value)} if isinstance(value, (int, float)) and not isinstance(value, bool) else set()


def _pages(q: dict) -> set[tuple[str, int]]:
    return {(s["file"], s["page"]) for s in q["sources"]}


def _signals(numbers: float, code: float, params: float = 0.0, pages: set = frozenset()) -> tuple[float, list[str]]:
    """언어와 상관없는 단서를 (정렬용 점수, 보여줄 말)로 모은다."""
    score, notes = 0.0, []
    if code >= SAME_CODE:
        score += 2 * code
        notes.append("코드가 같다 → 같은 것을 묻는지 확인")
    if params >= SIGNAL:
        score += 2 * params
        notes.append(f"params 값 {params:.2f}")
    if numbers >= SIGNAL:
        score += numbers
        notes.append(f"발문의 수 {numbers:.2f}")
    if pages:
        score += 0.5
        notes.append("같은 출처 쪽 " + ", ".join(f"{f} p.{p}" for f, p in sorted(pages)))
    return score, notes


def _card(qid: str, q: dict, lang: str | None) -> str:
    angle = q.get("angle") or "(각도 미기록)"
    return f"      {qid} [{q.get('round', 1)}회 {lang} {q['type']}] {angle} | {_excerpt(q, 110)}"


def cmd_similar(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="xcram similar", description="비슷한 문제 찾기")
    ap.add_argument("course", type=Path)
    ap.add_argument("ids", nargs="*", help="이 문제들만 다른 것과 비교한다 (없으면 전부)")
    ap.add_argument("--threshold", type=float, default=0.5, help="이 값 이상인 쌍만 보인다 (기본 0.5)")
    opts = ap.parse_args(argv)
    course = _open(opts.course)
    unknown = [i for i in opts.ids if i not in course.questions]
    if unknown:
        sys.exit(f"오류  없는 문제 id: {', '.join(unknown)}")
    targets = opts.ids or sorted(course.questions)

    feats = {}
    for qid, q in course.questions.items():
        prose, code = _split(_question_text(q))
        feats[qid] = (_grams(prose), _grams(code))
    langs = {qid: _lang(q["stem"]) for qid, q in course.questions.items()}
    math = {qid: _math_tokens(_question_text(q), typst=True) for qid, q in course.questions.items()}
    evidence = {}
    item_parts = {}
    items = {item["id"]: item for item in (course.evidence or {}).get("items", [])}
    for eid, item in items.items():
        prose, code = _split(item["text"])
        evidence[eid] = (_grams(prose), _grams(code))
        item_parts[eid] = [(_grams(_split(t)[0]), _math_tokens(t, typst=False)) for t in _item_parts(item)]
    item_langs = {eid: _lang(item["text"]) for eid, item in items.items()}

    rows = []
    cross, cross_bare = [], []  # 언어가 다른 같은 토픽의 쌍: 겹치는 단서가 있는 것, 없는 것
    cross_items, unseen_items = [], set()  # 언어가 다른 시험 단서: 문제의 바탕이 된 것, 그 밖의 것
    seen = set()
    for a in targets:
        for b in sorted(course.questions):
            if a == b or (b, a) in seen:
                continue
            seen.add((a, b))
            prose = _jaccard(feats[a][0], feats[b][0])
            code = _jaccard(feats[a][1], feats[b][1])
            qa, qb = course.questions[a], course.questions[b]
            related = qa.get("variant_of") == b or qb.get("variant_of") == a or (
                "variant_of" in qa and qa.get("variant_of") == qb.get("variant_of")
            )
            both_code = bool(feats[a][1]) and bool(feats[b][1])
            differ = _differ(langs[a], langs[b])
            if differ and prose < opts.threshold and qa["topic"] == qb["topic"]:
                score, notes = _signals(
                    _jaccard(_numbers(_question_text(qa)), _numbers(_question_text(qb))), code,
                    _jaccard(_param_values(qa.get("params", {})), _param_values(qb.get("params", {}))),
                    _pages(qa) & _pages(qb),
                )
                if related:
                    notes.append("수치 변형으로 표시됨")
                if notes:
                    cross.append((score, a, b, notes))
                else:
                    cross_bare.append(f"{a} ↔ {b}")
            elif both_code and prose >= opts.threshold and code < 0.6:
                # 발문 문장은 판에 박은 꼴이고("다음 코드를 실행한 뒤 …") 실린 코드가 다르다
                rows.append((code * 0.5, f"{a} ↔ {b}", prose, code, "발문은 비슷하지만 코드가 다르다 (괜찮다)"))
            elif prose < opts.threshold and prose >= MATH_PROSE and (
                    form := _same_math(math[a], math[b], _question_text(qa), _question_text(qb))):
                note = "수치 변형으로 표시됨 (같은 세트에 넣지 않는다)" if related else \
                    f"식의 꼴이 같다 (수를 가리면 {form:.2f}). 계수·수치만 바꾼 같은 문제인지 확인"
                rows.append((form, f"{a} ↔ {b}", prose, code, note))
            elif prose >= opts.threshold:
                note = "수치 변형으로 표시됨 (같은 세트에 넣지 않는다)" if related else (
                    "사실상 같은 문제" if prose >= 0.75 else "비슷함. 묻는 것이 다른지 확인"
                )
                rows.append((prose, f"{a} ↔ {b}", prose, code, note))
            elif code >= SAME_CODE and differ:
                rows.append((code, f"{a} ↔ {b}", prose, code, "언어가 다르고 코드가 같다. 같은 것을 묻는지 확인"))
            elif code >= SAME_CODE and both_code:
                rows.append((code * 0.5, f"{a} ↔ {b}", prose, code, "같은 코드를 싣고 다른 것을 묻는다 (괜찮다)"))
        for eid, (ep, ec) in evidence.items():
            # 문항 전체와, 소문항 하나씩과 견주어 가장 닮은 것
            prose, form, part = _jaccard(feats[a][0], ep), 0.0, 0
            parts = _item_parts(items[eid])
            for k, (pg, toks) in enumerate(item_parts[eid]):
                p_prose = _jaccard(feats[a][0], pg)
                p_form = _same_math(math[a], toks, _question_text(course.questions[a]), parts[k]) or 0.0
                if (p_form, p_prose) > (form, prose):
                    prose, form, part = max(prose, p_prose), p_form, k
            where = "" if part == 0 else f" (소문항 {part})"
            if prose >= opts.threshold:
                note = "시험 단서와 거의 같다. 변형이 충분한지 확인" if prose >= 0.75 else "시험 단서와 비슷함"
                rows.append((prose, f"{a} ↔ {eid}{where}", prose, _jaccard(feats[a][1], ec), note))
            elif form and prose >= MATH_PROSE:
                rows.append((form, f"{a} ↔ {eid}{where}", prose, 0.0,
                             f"식의 꼴이 같다 (수를 가리면 {form:.2f}). 계수·수치만 바꾼 같은 문제인지 확인"))
            elif _differ(langs[a], item_langs[eid]):
                qa, item = course.questions[a], items[eid]
                if eid not in qa["origin"].get("modeled_on", []):
                    unseen_items.add(eid)
                    continue
                item_text = item["text"] + " " + " ".join(item.get("choices", []))
                score, notes = _signals(_jaccard(_numbers(_question_text(qa)), _numbers(item_text)), _jaccard(feats[a][1], ec))
                cross_items.append((score, a, eid, notes))

    if rows:
        for _, pair, prose, code, note in sorted(rows, reverse=True):
            print(f"{pair:<28} 글 {prose:.2f} · 코드 {code:.2f}  {note}")
        print("\n글·코드의 유사도는 글자 3개 묶음이 겹치는 비율이다 (0~1). 참고용이므로 표시된 쌍은 직접 읽고 판단한다.")
    else:
        print(f"글이 비슷한 쌍이 없다 (기준 {opts.threshold}).")

    if cross or cross_bare:
        print("\n── 언어가 달라 글로 비교하지 못한 문제 (같은 토픽) ──")
        print("같은 것을 묻는지 직접 읽고 판단한다. 단서가 많이 겹치는 쌍이 위에 있다.")
        for _, a, b, notes in sorted(cross, key=lambda r: (-r[0], r[1], r[2])):
            print(f"\n{a} ↔ {b}  {' · '.join(notes)}")
            print(_card(a, course.questions[a], langs[a]))
            print(_card(b, course.questions[b], langs[b]))
        if cross_bare:
            print(f"\n겹치는 단서가 없는 쌍 {len(cross_bare)}개 (xcram pool의 각도로 훑어본다): {', '.join(cross_bare)}")
    if cross_items:
        print("\n── 언어가 달라 글로 비교하지 못한 시험 단서 (문제의 modeled_on) ──")
        print("번역만 한 문제가 아닌지, 조건·수치·방향이 충분히 바뀌었는지 직접 읽고 판단한다.")
        for _, a, eid, notes in sorted(cross_items, key=lambda r: (-r[0], r[1], r[2])):
            print(f"\n{a} ↔ {eid}" + (f"  {' · '.join(notes)}" if notes else ""))
            print(_card(a, course.questions[a], langs[a]))
            text = " ".join(_plain(items[eid]["text"]).split())
            print(f"      {eid} [{item_langs[eid]}] {text[:160]}{'…' if len(text) > 160 else ''}")
    unseen_items -= {eid for _, _, eid, _ in cross_items}
    if unseen_items:
        print(f"\n어느 문제의 modeled_on에도 없는 시험 단서 {len(unseen_items)}개는 언어가 다른 문제와 비교하지 못했다: {', '.join(sorted(unseen_items))}")
    return 0


# ── draw ────────────────────────────────────────────────────


def _range_filter(course: Course, opts) -> tuple[list[str], list[str], list[str]]:
    """--lectures / --topics / --rounds 로 고른 범위 안의 문제 id, 범위 설명, 걸쳐 있어 뺀 문제 id.

    강의자료는 근거 쪽(sources)이 **모두** 고른 파일 안에 있어야 범위 안이다.
    범위 밖 자료도 근거로 쓴 문제는 범위 밖 지식을 요구하므로 뺀다.
    """
    qs = course.questions
    labels: list[str] = []
    ids = sorted(qs)
    partial: list[str] = []
    en = course.workbook.get("lang") == "en"

    if opts.lectures:
        known = {src["file"] for q in qs.values() for src in q["sources"]}
        lec_dir = course.path / "input" / "lectures"
        if lec_dir.is_dir():
            known |= {f.name for f in lec_dir.iterdir() if f.is_file()}
        known = sorted(known, key=str.lower)
        pats = [p.lower() for p in opts.lectures]
        hit = lambda f: any(fnmatch.fnmatchcase(f.lower(), p) for p in pats)  # noqa: E731
        empty = [p for p, low in zip(opts.lectures, pats) if not any(fnmatch.fnmatchcase(f.lower(), low) for f in known)]
        if empty:
            sys.exit(f"오류  맞는 강의자료가 없다: {', '.join(empty)}\n  있는 강의자료: {', '.join(known)}")
        matched = [f for f in known if hit(f)]
        inside = []
        for qid in ids:
            files = {src["file"] for src in qs[qid]["sources"]}
            if not files:  # 강의 근거가 없는 기출은 어느 강의 범위에도 넣지 않는다
                continue
            if all(hit(f) for f in files):
                inside.append(qid)
            elif any(hit(f) for f in files):
                partial.append(qid)
        ids = inside
        stems = [Path(f).stem for f in matched]
        labels.append(", ".join(stems) if len(stems) <= 3 else f"{stems[0]}–{stems[-1]}")

    if opts.topics:
        topics = {t["id"]: t.get("title", t["id"]) for t in _topics(course)}
        unknown = [t for t in opts.topics if t not in topics]
        if unknown:
            sys.exit(f"오류  없는 토픽: {', '.join(unknown)}\n  있는 토픽: " + ", ".join(f"{k} ({v})" for k, v in topics.items()))
        ids = [qid for qid in ids if qs[qid]["topic"] in opts.topics]
        labels.append(", ".join(topics[t] for t in opts.topics))

    if opts.rounds:
        have = sorted({r for q in qs.values() if (r := _round(q)) is not None})
        unknown = [r for r in opts.rounds if r not in have]
        if unknown:
            sys.exit(f"오류  없는 회차: {', '.join(map(str, unknown))} (있는 회차: {', '.join(map(str, have))})")
        ids = [qid for qid in ids if _round(qs[qid]) in opts.rounds]
        rs = sorted(opts.rounds)
        labels.append(("Round " + ", ".join(map(str, rs))) if en else ("·".join(map(str, rs)) + "회"))

    # 강의자료에 걸쳐 빠진 문제 중 토픽·회차로는 범위 안이던 것만 알린다
    partial = [qid for qid in partial
               if (not opts.topics or qs[qid]["topic"] in opts.topics)
               and (not opts.rounds or _round(qs[qid]) in opts.rounds)]

    if opts.origin:
        want_past = opts.origin == "past"
        ids = [qid for qid in ids if (_round(qs[qid]) is None) == want_past]
        labels.append(("Past exams" if want_past else "Practice") if en else ("기출" if want_past else "예상 문제"))
    return ids, labels, partial


def cmd_draw(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="xcram draw", description="풀에서 뽑아 세트 만들기")
    ap.add_argument("course", type=Path)
    ap.add_argument("--count", type=int, help="뽑을 문제 수 (없으면 고른 범위 안의 문제 전부. 수치 변형은 묶음마다 하나)")
    ap.add_argument("--seed", type=int, help="같은 시드면 같은 조합이 나온다 (없으면 임의로 정해 알려준다)")
    ap.add_argument("--name", help="세트 이름 (기본 draw1, draw2 … 차례 번호). 범위를 줬으면 범위를 알 수 있는 이름을 붙인다 (week5-8)")
    ap.add_argument("--avoid", nargs="*", default=[], metavar="세트", help="이 세트들에 든 문제는 되도록 피한다 (workbook, 2, draw1 …)")
    ap.add_argument("--include-unverified", action="store_true", help="검증을 통과하지 않은 문제도 뽑는다")
    ap.add_argument("--title", help="세트 제목 (기본은 workbook.json의 제목)")
    rng_args = ap.add_argument_group("범위", "여러 개를 주면 모두 만족하는 문제만 (같은 옵션 안에서는 하나라도 맞으면)")
    rng_args.add_argument("--lectures", nargs="+", metavar="파일", help="강의자료 파일 이름이나 glob (lec05.pdf, 'lec0[5-8]*'). 근거 쪽이 모두 이 안에 있는 문제만")
    rng_args.add_argument("--topics", nargs="+", metavar="토픽", help="토픽 id (xcram pool 에 나온 것)")
    rng_args.add_argument("--rounds", nargs="+", type=int, metavar="회차", help="만든 회차 (기출은 회차가 없어 빠진다)")
    rng_args.add_argument("--origin", choices=("past", "made"), help="past: 기출만 / made: 만든 문제만 (없으면 둘 다)")
    rng_args.add_argument("--scope", help="시험 범위 (xcram scope로 정한 이름). 주지 않으면 지금 쓰는 범위를 따른다. all이면 범위 없이 전부")
    opts = ap.parse_args(argv)
    if opts.count is not None and opts.count < 1:
        sys.exit("오류  --count 는 1 이상")
    course = _open(opts.course)
    if not course.workbook:
        # 기출만 옮긴 과목: 기본 세트 대신 기출 세트의 제목·언어·스타일을 바탕으로 쓴다
        names = sorted(set_names(course.path), key=lambda n: (n != "past-all", not n.startswith("past-"), n))
        base = next((wb for n in names if isinstance(wb := _load(set_path(course.path, n), None), dict) and wb.get("sections")), None)
        if base is None:
            sys.exit("오류  문제집 구성(workbook.json이나 sets/)이 없다. 첫 문제집을 만든 뒤에 뽑는다.")
        course.workbook = base
    states = verification_states(course)
    sets = _sets(course)
    unknown = [s for s in opts.avoid if s not in sets]
    if unknown:
        sys.exit(f"오류  없는 세트: {', '.join(unknown)} (있는 세트: {', '.join(sets)})")
    avoided = {q for s in opts.avoid for q in sets[s]}

    in_range, range_labels, partial = _range_filter(course, opts)
    scope, q_out, _t_out = _scope(course, opts.scope)
    if scope:
        dropped = [qid for qid in in_range if qid in q_out]
        in_range = [qid for qid in in_range if qid not in q_out]
        range_labels.append(scope.name)
        print(f"시험 범위 {scope.name} ({scope.describe()}): 범위 밖 문제 {len(dropped)}개를 뺐다 (전부에서 뽑으려면 --scope all)")
    usable = [qid for qid in in_range if opts.include_unverified or states[qid]["verdict"] == "verified"]
    if not usable:
        if range_labels and not in_range:
            sys.exit(f"고른 범위({' · '.join(range_labels)})에 든 문제가 없다.")
        sys.exit("뽑을 수 있는 문제가 없다 (검증을 통과한 문제가 없다. --include-unverified 를 쓰거나 먼저 검증한다).")
    seed = opts.seed if opts.seed is not None else random.SystemRandom().randrange(1, 10000)
    rng = random.Random(seed)
    used = [int(m.group(1)) for n in set_names(course.path) if (m := re.fullmatch(r"draw(\d+)", n))]
    name = opts.name or f"draw{max(used, default=0) + 1}"
    if not re.fullmatch(r"[\w가-힣.-]+", name) or name == "workbook" or name.isdigit():
        sys.exit("오류  세트 이름에는 글자, 숫자, -, _, . 만 쓴다 ('workbook'과 숫자만인 이름은 회차 몫이라 쓸 수 없다)")

    # 원래 문제와 그 수치 변형은 한 묶음으로 보고, 한 세트에 하나만 넣는다.
    groups = defaultdict(list)
    for qid in usable:
        groups[course.questions[qid].get("variant_of") or qid].append(qid)
    by_topic = defaultdict(list)
    for members in groups.values():
        by_topic[course.questions[members[0]]["topic"]].append(members)

    topics = [t for t in _topics(course) if by_topic.get(t["id"])]
    available = sum(len(by_topic[t["id"]]) for t in topics)
    count = available if opts.count is None else min(opts.count, available)
    # 토픽 가중치에 비례해 자리를 나누고, 문제가 모자란 토픽의 몫은 남는 토픽에 넘긴다.
    quota = {t["id"]: 0 for t in topics}
    while sum(quota.values()) < count:
        open_topics = [t for t in topics if quota[t["id"]] < len(by_topic[t["id"]])]
        total = sum(t.get("weight", 0) for t in open_topics) or len(open_topics)
        best = max(open_topics, key=lambda t: ((t.get("weight", 0) or 1 / len(open_topics)) / total) * count - quota[t["id"]])
        quota[best["id"]] += 1

    picked = []
    for t in topics:
        pool = by_topic[t["id"]][:]
        rng.shuffle(pool)
        pool.sort(key=lambda members: all(m in avoided for m in members))  # 피할 세트에 안 든 묶음을 먼저
        for members in pool[: quota[t["id"]]]:
            fresh = [m for m in members if m not in avoided] or members
            picked.append(rng.choice(fresh))

    # 섹션: 기본 문제집에서 그 토픽이 놓였던 섹션을 따른다. 없으면 토픽 제목.
    # 기출 세트의 섹션은 시험 이름이라 토픽 묶음이 아니므로 만든 문제가 놓인 섹션만 본다.
    section_of = {}
    order = []
    for sec in course.workbook["sections"]:
        for qid in sec["questions"]:
            if qid in course.questions and _round(course.questions[qid]) is not None:
                section_of.setdefault(course.questions[qid]["topic"], sec["title"])
                if sec["title"] not in order:
                    order.append(sec["title"])
    topic_title = {t["id"]: t.get("title", t["id"]) for t in topics}
    sections = defaultdict(list)
    for qid in sorted(picked):
        topic = course.questions[qid]["topic"]
        sections[section_of.get(topic) or topic_title[topic]].append(qid)
    titles = [t for t in order if t in sections] + [t for t in sections if t not in order]

    lang = course.workbook.get("lang", "ko")
    subtitle = (f"Drawn from the pool · {len(picked)} problems · seed {seed}" if lang == "en"
                else f"문제 풀에서 뽑은 {len(picked)}문제 · 시드 {seed}")
    if range_labels:
        subtitle = " · ".join(range_labels) + " · " + subtitle
    wb = {
        "title": opts.title or course.workbook["title"],
        "subtitle": subtitle,
        "lang": lang,
        "style": course.workbook.get("style", "workbook"),
        "sections": [{"title": t, "questions": sections[t]} for t in titles],
    }
    if any(_round(course.questions[q]) is None for q in picked):
        wb["show_origin"] = True  # 기출이 섞이면 출처를 찍는다
    if course.workbook.get("font"):
        wb["font"] = course.workbook["font"]
    if course.workbook.get("csat"):  # 회차(session)와 안내(note)는 세트마다 다르므로 물려받지 않는다
        head = {k: v for k, v in course.workbook["csat"].items() if k in ("area", "subject")}
        if head:
            wb["csat"] = head
    out = set_path(course.path, name)
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(wb, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    points = sum(course.questions[q].get("points", 0) for q in picked)
    types = Counter(course.questions[q]["type"] for q in picked)
    print(f"세트 '{name}': {len(picked)}문제, {points:g}점 · " + " ".join(f"{k}×{v}" for k, v in types.most_common()) + f" · 시드 {seed}")
    if range_labels:
        print(f"  범위: {' · '.join(range_labels)} → 범위 안 문제 {len(in_range)}개, 뽑을 수 있는 묶음 {available}개")
        if partial:
            print(f"  범위 밖 강의자료도 근거로 써서 뺀 문제 {len(partial)}개: {', '.join(partial)}")
        unverified = len(in_range) - len(usable)
        if unverified:
            print(f"  검증을 통과하지 않아 뺀 문제 {unverified}개 (--include-unverified 로 넣을 수 있다)")
    if opts.count is not None and count < opts.count:
        print(f"  뽑을 수 있는 문제가 {count}개뿐이라 {opts.count}개를 채우지 못했다.")
    for t in titles:
        print(f"  {t}: {', '.join(sections[t])}")
    if opts.avoid:
        overlap = [q for q in picked if q in avoided]
        print(f"  피하려던 세트({', '.join(opts.avoid)})와 겹친 문제 {len(overlap)}개" + (f": {', '.join(sorted(overlap))}" if overlap else ""))
    for other, ids in sets.items():
        if other != name:
            same = len(set(ids) & set(picked))
            print(f"  세트 {other}와 같은 문제 {same}개 / {len(picked)}")
    print(f"\n{out.relative_to(course.path).as_posix()} 를 썼다. 뽑으려면: xcram build <과목 폴더> --set {name}")
    return 0


COMMANDS = {"pool": cmd_pool, "similar": cmd_similar, "draw": cmd_draw}
