#!/usr/bin/env python3
"""문제 검증: 무엇이 남았는지 추적하고, 기계로 채점할 수 있는 것은 직접 채점한다.

    xcram verify status    <과목 폴더>              # 문제별 검증 상태
    xcram verify prepare   <과목 폴더> [id ...]     # 정답을 가린 풀이용 묶음 만들기
    xcram verify grade     <과목 폴더> [id ...]     # 가리고 푼 답을 정답과 대조
    xcram verify recompute <과목 폴더> [id ...]     # solution_check 스크립트 실행
    xcram verify record    <과목 폴더> <id> <방식> pass|fail [--note "..."]

검증 방식 (문제 유형에 따라 필요한 것이 정해진다):

  blind_solve     정답을 가린 채 다른 에이전트가 푼다. 답이 다르거나 문제에 흠이 있으면 탈락.
                  난이도 4 이상에서 흠 없이 답만 다르면 탈락시키지 않고 판정으로 돌린다. 푼 쪽이 매긴 체감 난이도를 함께 남긴다.
                  prepare → (에이전트가 work/verify/answers/<id>.json 작성) → grade
  source_support  정답·보기·해설의 내용이 sources에 적은 강의자료 쪽으로 뒷받침되는가. (에이전트 판정 → record)
  rubric          서술형의 모범답안이 채점 기준을 모두 채우고, 기준마다 근거가 있는가. (에이전트 판정 → record)
  recompute       계산 문제의 정답을 solution_check 스크립트로 다시 계산해 대조. (xcram verify recompute)
  execute         그 밖의 유형에서 solution_check 스크립트가 성공(종료 코드 0)하는가. (같은 명령 recompute가 처리)
  figure_check    렌더된 그림이 alt·문제 내용과 맞고 읽을 수 있는가. (에이전트 판정 → record)
  transcription   기출(past)을 옮긴 것이 시험지 원문과 같은가. (xcram past compare → 에이전트 판정 → record)

기출(origin.kind past)은 문제를 고칠 수 없으므로 조합이 다르다: transcription, 정답을 확정했으면 blind_solve,
서술형이면 rubric, 강의 근거(sources)가 있으면 source_support. grade는 기출을 자동으로 탈락시키지 않는다.
답이 다르거나 흠이 지적되면 판정으로 돌리고, 에이전트가 확인해 해설에 반영한 뒤 record한다.

필요한 방식이 모두 pass면 문제의 status가 verified, 하나라도 fail이면 flagged가 된다.
기록은 work/verify_ledger.json에 문제 내용의 해시와 함께 남는다. 내용이 바뀌면 그 문제의 기록은 무효가 된다.
발문·보기의 문장 끝 어미만 바꾼 것(말투 맞추기)은 바뀐 것으로 치지 않는다 (tone.py).
단 transcription(발문·보기·그림)과 blind_solve(유형·발문·보기·그림·정답·채점 기준)는 그 부분이 그대로면 남는다.
해설이나 sources만 고쳤으면 source_support 등 나머지만 다시 한다.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from typst_env import SKILL, WORKDIR, common_args, pick_font, require_typst, resolve_style, run, sync_templates, typst  # noqa: E402
from validate import HARD, Course, content_hash, difficulty_target, felt_difficulties, load_course  # noqa: E402
from validate import has_lectures as _has_lectures  # noqa: E402

METHODS = ("blind_solve", "source_support", "rubric", "recompute", "execute", "figure_check", "transcription")

DEFAULT_METHODS = {
    "mcq": ["blind_solve", "source_support"],
    "ox": ["blind_solve", "source_support"],
    "short": ["blind_solve", "source_support"],
    "calc": ["blind_solve", "source_support"],
    "essay": ["blind_solve", "rubric", "source_support"],
    "code": ["blind_solve", "source_support"],
}


# ── 상태 계산 ────────────────────────────────────────────────


def required_methods(q: dict, profile: dict | None = None) -> list[str]:
    """이 문제가 통과해야 하는 검증 방식. course_profile.json의 verification이 있으면 그것을 따른다."""
    if q["origin"]["kind"] == "past":
        methods = past_methods(q)
    else:
        override = (profile or {}).get("verification", {}).get(q["type"])
        methods = list(override) if override else list(DEFAULT_METHODS[q["type"]])
        if not q["sources"]:  # 강의 근거가 없는 예상 문제(기출 전용 과목, 강의 범위 밖): 대조할 강의 쪽이 없다
            methods = [m for m in methods if m != "source_support"]
    if "solution_check" in q:
        m = "recompute" if recomputes(q) else "execute"
        if m not in methods:
            methods.append(m)
    if q.get("figures") and "figure_check" not in methods:
        methods.append("figure_check")
    return methods


def recomputes(q: dict) -> bool:
    """확인 스크립트의 출력을 정답과 견주는가 (계산 문제, 수식 정답이 있는 문제). 아니면 성공 여부만 본다."""
    return q["type"] == "calc" or "math" in q.get("answer", {})


def past_methods(q: dict) -> list[str]:
    """기출: 옮긴 것이 원문과 같은지가 먼저다. 정답을 확정하지 못했으면(unknown) 가리고 풀어 대조할 정답이 없다."""
    methods = ["transcription"]
    if q["origin"].get("answer_from") != "unknown":
        methods.append("blind_solve")
    if q["type"] == "essay":
        methods.append("rubric")
    if q["sources"]:
        methods.append("source_support")
    return methods


def _load(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def _write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


# 문제의 일부에만 달린 검증. 그 부분이 그대로면 해설·출처만 고쳐도 기록이 남는다
# (예: 강의자료가 나중에 생겨 기출의 해설과 sources를 채울 때 원문 대조와 가리고 풀기를 다시 하지 않는다).
SCOPED = {
    "transcription": ("stem", "choices", "figures"),
    "blind_solve": ("type", "stem", "choices", "figures", "answer", "rubric"),
}


# 가리고 푸는 쪽이 보는 것. 이것이 그대로면 받아 둔 답은 그대로 쓸 수 있다
# (정답·채점 기준·해설만 고쳤으면 다시 풀지 않고 grade로 다시 채점한다)
SOLVE_FIELDS = ("type", "stem", "choices", "figures")


def solve_hash(course: Course, q: dict, raw: bool = False) -> str:
    return content_hash(course.path, {k: q[k] for k in SOLVE_FIELDS if k in q}, raw=raw)


def has_current_answer(course: Course, q: dict, h: str | None = None) -> bool:
    """지금 문제에 대해 가리고 푼 답이 있는가. 푸는 쪽이 보는 부분(발문·보기·그림)이 그대로면 정답을 고쳤어도 있는 것으로 친다."""
    answers = course.path / "work" / "verify" / "answers" / f"{q['id']}.json"
    if not answers.is_file():
        return False
    packet = _load(course.path / "work" / "verify" / "blind" / f"{q['id']}.json", {})
    if packet.get("solve_hash"):
        # 발문·보기의 끝말을 그대로 보던 때의 묶음도 알아본다 (말투만 맞춰도 받아 둔 답이 남게)
        return packet["solve_hash"] in (solve_hash(course, q), solve_hash(course, q, raw=True))
    # solve_hash가 없던 때의 묶음: 내용 전체가 같거나, 발문·보기가 같으면 쓴다
    if _same_content(course, q, packet.get("hash"), h or content_hash(course.path, q)):
        return True
    return packet.get("stem") == q["stem"] and packet.get("choices") == q.get("choices") and not q.get("figures")


def scope_hash(course: Course, q: dict, method: str, raw: bool = False) -> str | None:
    fields = SCOPED.get(method)
    if not fields:
        return None
    return content_hash(course.path, {k: q[k] for k in fields if k in q}, raw=raw)


def _carried(course: Course, q: dict, results: dict) -> dict:
    """내용이 바뀐 문제에서, 해당 부분이 그대로인 검증 기록만 남긴다."""
    return {m: r for m, r in results.items()
            if m in SCOPED and r.get("scope_hash") and r["scope_hash"] in (scope_hash(course, q, m), scope_hash(course, q, m, raw=True))}


def has_lectures(course: Course) -> bool:
    return _has_lectures(course.path)


def _has_cards(course: Course) -> bool:
    """x-tutor로 강의 카드를 써 둔 과목인가 (가리고 푸는 쪽이 색인으로 찾아 읽게 한다)."""
    return any((course.path / "work" / "index" / "cards" / "lectures").glob("*.json"))


def _same_content(course: Course, q: dict, stored: str | None, h: str) -> bool:
    """기록의 해시가 지금 내용과 같은가. 예전 방식으로 남긴 기록도 알아본다:
    발문·보기의 끝말을 그대로 보던 때(말투만 맞춰도 기록이 남게), difficulty를 해시에 넣던 때(난이도만 다시 적어도 기록이 남게)."""
    if not stored:
        return False
    return (stored == h or stored == content_hash(course.path, q, raw=True)
            or ("difficulty" in q and stored == content_hash(course.path, q, legacy=True)))


def ledger_path(course: Course) -> Path:
    return course.path / "work" / "verify_ledger.json"


def load_profile(course: Course) -> dict:
    return _load(course.path / "work" / "course_profile.json", {})


def verification_states(course: Course, hashes: dict[str, str] | None = None) -> dict[str, dict]:
    """문제 id → {verdict, required, passed, failed, missing}. 해시가 다른 기록은 없는 것으로 친다."""
    ledger = _load(ledger_path(course), {})
    profile = load_profile(course)
    out = {}
    for qid, q in course.questions.items():
        h = hashes[qid] if hashes else content_hash(course.path, q)
        entry = ledger.get(qid, {})
        results = entry.get("results", {}) if _same_content(course, q, entry.get("hash"), h) else _carried(course, q, entry.get("results", {}))
        required = required_methods(q, profile)
        passed = [m for m in required if results.get(m, {}).get("result") == "pass"]
        failed = [m for m in results if results[m].get("result") == "fail"]
        missing = [m for m in required if m not in results]
        verdict = "flagged" if failed else "verified" if not missing else "pending"
        out[qid] = {
            "verdict": verdict, "required": required, "passed": passed, "failed": failed, "missing": missing,
            "hash": h, "results": results,
        }
    return out


def _record(course: Course, qid: str, method: str, result: str, note: str = "", extra: dict | None = None) -> None:
    ledger = _load(ledger_path(course), {})
    h = content_hash(course.path, course.questions[qid])
    entry = ledger.get(qid, {})
    if not _same_content(course, course.questions[qid], entry.get("hash"), h):  # 내용이 바뀌었으면 예전 기록을 버린다 (바뀌지 않은 부분의 검증은 남긴다)
        entry = {"hash": h, "results": _carried(course, course.questions[qid], entry.get("results", {}))}
    entry["hash"] = h
    entry["results"][method] = {
        "result": result,
        "note": note,
        "at": datetime.now().astimezone().isoformat(timespec="seconds"),
        **(extra or {}),
    }
    sh = scope_hash(course, course.questions[qid], method)
    if sh:
        entry["results"][method]["scope_hash"] = sh
    ledger[qid] = entry
    _write(ledger_path(course), ledger)


def settle(course: Course, ids: list[str] | None = None) -> None:
    """검증 결과를 문제 JSON의 status / flag_reason에 반영한다."""
    states = verification_states(course)
    ledger = _load(ledger_path(course), {})
    for qid in ids or sorted(course.questions):
        st = states[qid]
        q = course.questions[qid]
        new_status = {"verified": "verified", "flagged": "flagged", "pending": "draft"}[st["verdict"]]
        reason = "; ".join(f"{m}: {st['results'][m].get('note') or '탈락'}" for m in st["failed"])
        changed = q["status"] != new_status or q.get("flag_reason", "") != reason
        if changed:
            q["status"] = new_status
            if reason:
                q["flag_reason"] = reason
            else:
                q.pop("flag_reason", None)
            _write(course.path / "questions" / f"{qid}.json", q)
        if qid in ledger and _same_content(course, q, ledger[qid].get("hash"), st["hash"]):
            ledger[qid]["hash"] = st["hash"]
            ledger[qid]["verdict"] = st["verdict"]
            # 예전 방식의 부분 해시도 지금 방식으로 고쳐 적는다 (뒤에 말투를 맞춘 다음 해설을 고쳐도 남게)
            for m, r in ledger[qid].get("results", {}).items():
                if r.get("scope_hash"):
                    r["scope_hash"] = scope_hash(course, q, m)
        packet_path = course.path / "work" / "verify" / "blind" / f"{qid}.json"
        packet = _load(packet_path, {})
        if packet.get("solve_hash") and packet["solve_hash"] == solve_hash(course, q, raw=True) != solve_hash(course, q):
            packet["solve_hash"] = solve_hash(course, q)
            _write(packet_path, packet)
    _write(ledger_path(course), ledger)


def _targets(course: Course, ids: list[str]) -> list[str]:
    unknown = [i for i in ids if i not in course.questions]
    if unknown:
        sys.exit(f"오류  없는 문제 id: {', '.join(unknown)}")
    return ids or sorted(course.questions)


# ── status ──────────────────────────────────────────────────


def cmd_status(course: Course, opts) -> int:
    states = verification_states(course)
    mark = {"verified": "통과", "flagged": "탈락", "pending": "대기"}
    counts = {"verified": 0, "flagged": 0, "pending": 0}
    for qid in sorted(course.questions):
        st = states[qid]
        counts[st["verdict"]] += 1
        line = f"{qid}  {course.questions[qid]['type']:<5}  {mark[st['verdict']]}"
        if st["missing"]:
            line += f"  남은 검증: {', '.join(st['missing'])}"
            if "blind_solve" in st["missing"] and has_current_answer(course, course.questions[qid], st["hash"]):
                line += " (푼 답 있음: grade만)"
        for m in st["failed"]:
            line += f"\n        {m} 탈락: {st['results'][m].get('note', '')}"
        print(line)
    print(f"\n통과 {counts['verified']} · 탈락 {counts['flagged']} · 대기 {counts['pending']}")
    difficulty_report(course)
    return 0


# ── prepare: 정답을 가린 묶음 ───────────────────────────────

MATH_FORMAT = {
    "expr": '수식 문자열. 예: "sqrt(2)/2", "3*x^2 - 2*x", "pi/4", "exp(2*x)", "log(x)"',
    "set": '해를 모두 담은 모임 문자열. 예: "{2, -3}" (순서 무관)',
    "tuple": '성분을 차례로. 예: "(1, -2, 3)"',
    "direction": '방향 벡터. 예: "(1, -2, 3)" (상수배는 같은 방향으로 친다)',
    "equation": '방정식 문자열. 예: "x + 2*y - z = 3"',
    "line": '직선. 예: "(1+4*t, 2+5*t, 3+6*t)" 또는 "(x-1)/4 = (y-2)/5 = (z-3)/6"',
}

# 가리고 푸는 쪽이 매기는 체감 난이도. references/authoring.md의 "난이도"와 같은 기준이다.
DIFFICULTY_SCALE = (
    "1 회상: 강의 한 곳의 정의·사실을 그대로 떠올리면 된다",
    "2 바로 적용: 개념·공식 하나를 강의 예제와 같은 꼴로 적용한다 (한두 단계)",
    "3 응용: 개념 하나를 강의 예제와 다른 상황에 적용하거나 세 단계 이상. 흔한 착각 하나를 피해야 맞는다",
    "4 종합: 강의의 서로 다른 곳에 있는 개념 둘 이상을 엮거나, 거꾸로 풀거나, 필요한 조건을 스스로 찾아야 한다",
    "5 심화: 4에 더해 경우 나누기, 설계, 반례·오류 찾기처럼 풀이 길을 스스로 세워야 한다",
    "발문이 식·표·상태표·상태 할당·중간 결과를 이미 주면 그 단계는 학생이 할 일이 아니다. 주어진 것에 대입하거나 따라가기만 하면 2다",
)

ANSWER_FORMAT = {
    "mcq": '보기 번호(1부터). 예: 3  /  복수 정답이면 [2, 4]',
    "ox": "JSON 불리언. 문장이 참이면 true, 거짓이면 false (따옴표 없이)",
    "short": "짧은 문자열",
    "calc": '숫자. 단위는 "unit"에 따로 적는다',
    "essay": "서술한 답 전체 (문자열)",
    "code": "서술한 답 또는 코드 전체 (문자열)",
}


def cmd_prepare(course: Course, opts) -> int:
    states = verification_states(course)
    blind_dir = course.path / "work" / "verify" / "blind"
    answers_dir = course.path / "work" / "verify" / "answers"
    blind_dir.mkdir(parents=True, exist_ok=True)
    answers_dir.mkdir(parents=True, exist_ok=True)

    def answered(qid: str) -> bool:
        """지금 문제에 대해 이미 푼 답이 있는가 (채점이나 판정만 남은 문제)."""
        return has_current_answer(course, course.questions[qid], states[qid]["hash"])

    if opts.ids:  # id를 지정하면 무조건 다시 낸다
        ids, waiting = _targets(course, opts.ids), []
    else:
        pending = [q for q in sorted(course.questions) if "blind_solve" in states[q]["missing"]]
        waiting = [q for q in pending if answered(q)]
        ids = [q for q in pending if q not in waiting]
    if waiting:
        print(f"이미 푼 답이 있어 그대로 둔 문제 {len(waiting)}개: {', '.join(waiting)}  (발문·보기·그림이 그대로다. xcram verify grade 로 다시 채점한다)")
    if not ids:
        print("새로 가리고 풀 문제가 없다.")
        return 0

    require_typst()
    style = resolve_style(course.workbook)
    font = pick_font(course.workbook, style, course.path)
    lang = course.workbook.get("lang", "ko")
    base = common_args(course.path, font, lang, style)
    templates = sync_templates(course.path)
    for qid in ids:
        q = course.questions[qid]
        packet = {
            "id": qid,
            "hash": states[qid]["hash"],
            "solve_hash": solve_hash(course, q),
            "type": q["type"],
            "points": q.get("points"),
            "stem": q["stem"],
            "image": f"work/verify/blind/{qid}.png",
            "answer_format": answer_format(q),
        }
        if "choices" in q:
            packet["choices"] = q["choices"]
        if not has_lectures(course):
            packet["no_lectures"] = True  # 강의자료 없는 과목: 일반 지식으로 풀고, 그것을 흠으로 치지 않는다
        stem_figs = [f["alt"] for f in q.get("figures", []) if f["where"] == "stem"]
        if stem_figs:
            packet["figures"] = stem_figs
        _write(blind_dir / f"{qid}.json", packet)
        (answers_dir / f"{qid}.json").unlink(missing_ok=True)
        r = typst(
            course.path, "compile", *base, "--input", f"qid={qid}", "--input", "part=question", "--ppi", "160",
            "--diagnostic-format", "short", str(templates / "single.typ"), str(blind_dir / f"{qid}.png"),
        )
        if r.returncode != 0:
            print(f"오류  {qid}: 문제 이미지를 만들지 못했다\n{r.stderr.strip()}")
            return 1

    print(f"가리고 풀 문제 {len(ids)}개: {', '.join(ids)}")
    print(f"  과목 폴더: {course.path}")
    print("  문제: work/verify/blind/<id>.json, <id>.png  (정답·해설·출처 없음)")
    print("  답을 쓸 곳: work/verify/answers/<id>.json")
    print('  답 형식: {"answer": ..., "unit": "", "confidence": 0.0~1.0, "difficulty": 1~5, "issues": [], "reasoning": "..."}')
    print("  difficulty: 강의를 한 번 공부한 학생이 이 문제를 풀 때의 난이도. 내가 쉽게 풀었는지가 아니라 풀이에 무엇이 필요했는지로 매긴다:")
    for line in DIFFICULTY_SCALE:
        print(f"    {line}")
    print("    계산량이나 글의 길이는 난이도가 아니다.")
    if has_lectures(course) and _has_cards(course):
        # 색인이 있으면 강의 카드로 찾아 읽는다. 문제·기출 해설(question)과 시험 문항(exam)은 색인에도 있으므로 종류를 막는다
        print(f"  참고할 자료: 색인에서 찾아 읽는다. 과목 폴더는 {course.path}")
        print('    찾기: xcram search <과목 폴더> "낱말들" --kind lecture solution summary')
        print("    읽기: xcram card <과목 폴더> <id …> --kind lecture solution summary")
        print("    원본 쪽(정확한 수식·그림이 필요할 때): xcram page <과목 폴더> <카드 id>, 또는 work/extracted/lectures/")
        print("    --kind는 빼거나 바꾸지 않는다: question(만든 문제와 해설)과 exam(기출)을 열면 정답이 보인다.")
        print("    work/index/의 카드 파일을 직접 열지 않는다.")
    elif has_lectures(course):
        print("  참고할 자료: work/extracted/lectures/ (강의자료), work/summary/ (요약, 있으면)")
        print("  issues에는 답에 영향을 주는 흠만 적는다: 정답이 둘 이상, 정답 없음, 조건 부족, 답이 갈리는 모호한 표현,")
        print("    그림과 글이 어긋남, 강의자료 밖 지식이 필요함. 답에 영향이 없는 의견은 reasoning에 적는다.")
    else:
        print("  이 과목에는 강의자료가 없다: 일반 지식으로 푼다. '강의자료 밖 지식이 필요함'은 흠이 아니다.")
        print("  issues에는 답에 영향을 주는 흠만 적는다: 정답이 둘 이상, 정답 없음, 조건 부족, 답이 갈리는 모호한 표현,")
        print("    그림과 글이 어긋남. 답에 영향이 없는 의견은 reasoning에 적는다.")
    print("    issues가 하나라도 있으면 답이 맞아도 그 문제는 탈락한다 (기출은 탈락시키지 않고 판정으로 돌린다).")
    print("  그림이 잘렸거나 겹쳐 보이면 이미지를 확대해서 확인한 뒤에만 흠으로 적는다 (축소된 화면에서는 잘려 보일 수 있다).")
    print("  푸는 에이전트는 questions/ 폴더와 이 대화의 문제 작성 과정을 보면 안 된다.")
    return 0


# ── grade: 가리고 푼 답 채점 ─────────────────────────────────


def answer_format(q: dict) -> str:
    """가리고 푸는 쪽에 알려 줄 답의 꼴. 수식 정답이 있으면 그 꼴을 알려 기계가 견줄 수 있게 한다."""
    key = q["answer"]
    if "math" not in key:
        return ANSWER_FORMAT[q["type"]]
    from mathcheck import guess_form

    form = key.get("form") or guess_form(key["math"])
    note = "SymPy 문법(곱셈 *, 거듭제곱 ^ 또는 **, sqrt, pi, exp, log)으로 쓰면 기계가 채점한다"
    if q["type"] == "calc":
        return f"{MATH_FORMAT[form]}. 정확한 값으로 (어림한 소수도 된다). {note}. 단위는 \"unit\"에 따로"
    return f"{MATH_FORMAT[form]}. {note}"


def _math_match(got, key: dict) -> tuple[bool | None, str]:
    from mathcheck import equivalent

    if got is None or (isinstance(got, str) and not got.strip()):
        return None, "답이 비었다"
    return equivalent(got, key["math"], key.get("form"))


def _norm(text) -> str:
    return re.sub(r"[\s$\"'`.,()\[\]{}_*\\]+", "", str(text)).lower()


def _as_set(value) -> set:
    return set(value) if isinstance(value, list) else {value}


def _num_close(got, want: float, tol: float) -> bool:
    try:
        got = float(got)
    except (TypeError, ValueError):
        return False
    # 허용 상대 오차, 또는 정답 표기의 마지막 자리 반올림 차이
    digits = len(str(want).split(".")[1]) if "." in str(want) else 0
    return abs(got - want) <= max(abs(want) * tol, 0.5 * 10 ** (-digits) + 1e-12)


def cmd_grade(course: Course, opts) -> int:
    answers_dir = course.path / "work" / "verify" / "answers"
    judge_dir = course.path / "work" / "verify" / "judge"
    states = verification_states(course)
    graded, need_judge, no_answer, past_judge, hard_judge = [], [], [], [], []
    for qid in _targets(course, opts.ids):
        if not opts.ids and "blind_solve" not in states[qid]["missing"]:
            continue
        ans = _load(answers_dir / f"{qid}.json", None)
        if ans is None:
            no_answer.append(qid)
            continue
        q = course.questions[qid]
        key = q["answer"]
        got = ans.get("answer")
        issues = [str(i) for i in ans.get("issues", []) if str(i).strip()]
        extra = {"solver_answer": got, "confidence": ans.get("confidence")}
        if isinstance(ans.get("difficulty"), (int, float)):
            extra["solver_difficulty"] = ans["difficulty"]

        match: bool | None
        how = ""
        if "math" in key and q["type"] in ("calc", "short"):
            if q["type"] == "calc" and "value" in key and _num_close(got, key["value"], key.get("tolerance", 0.01)):
                match = True
            else:
                match, how = _math_match(got, key)
                extra["mathcheck"] = how
        elif q["type"] == "mcq":
            match = _as_set(got) == _as_set(key["choice"])
        elif q["type"] == "ox":
            match = isinstance(got, bool) and got == key["ox"]
        elif q["type"] == "calc":
            match = _num_close(got, key["value"], key.get("tolerance", 0.01))
        elif q["type"] == "short":
            accepted = {_norm(key["text"])} | {_norm(a) for a in key.get("accept", [])}
            match = True if _norm(got) in accepted else None  # 표기가 다르면 사람이 본다
        else:
            match = None

        if q["origin"]["kind"] == "past" and (issues or match is not True):
            # 기출은 고칠 수 없다: 탈락시키지 않고 판정으로 돌린다
            _write(judge_dir / f"{qid}.json", {
                "id": qid, "type": q["type"], "stem": q["stem"], "key": key, "rubric": q.get("rubric"),
                "past": True, "answer_from": q["origin"]["answer_from"], "issues": issues,
                "solver_answer": got, "solver_reasoning": ans.get("reasoning", ""),
            })
            past_judge.append(qid)
        elif issues:
            _record(course, qid, "blind_solve", "fail", "푼 쪽이 문제의 흠을 지적: " + " / ".join(issues), extra)
            graded.append((qid, "탈락(흠 지적)"))
        elif match is True:
            _record(course, qid, "blind_solve", "pass", "가리고 푼 답이 정답과 같다", extra)
            graded.append((qid, "통과"))
        elif match is False and q.get("difficulty", 0) >= HARD:
            # 어려운 문제는 푼 쪽이 틀리는 일이 흔하다: 문제의 흠인지 푼 쪽의 실수인지 판정으로 돌린다
            _write(judge_dir / f"{qid}.json", {
                "id": qid, "type": q["type"], "difficulty": q["difficulty"], "stem": q["stem"], "key": key, "rubric": q.get("rubric"),
                "hard_mismatch": True, "solver_answer": got, "solver_reasoning": ans.get("reasoning", ""),
                **({"mathcheck": how} if how else {}),
            })
            hard_judge.append(qid)
        elif match is False:
            _record(course, qid, "blind_solve", "fail", f"가리고 푼 답 {got!r} ≠ 정답 {_key_text(q)}" + (f" ({how})" if how else ""), extra)
            graded.append((qid, "탈락(답 불일치)"))
        else:
            _write(judge_dir / f"{qid}.json", {
                "id": qid, "type": q["type"], "stem": q["stem"], "key": key, "rubric": q.get("rubric"),
                "solver_answer": got, "solver_reasoning": ans.get("reasoning", ""), **({"mathcheck": how} if how else {}),
            })
            need_judge.append(qid)

    settle(course, [g[0] for g in graded])
    for qid, verdict in graded:
        print(f"{qid}  {verdict}")
    if need_judge:
        print(f"\n판정 필요 {len(need_judge)}개: {', '.join(need_judge)}")
        print("  work/verify/judge/<id>.json 에 정답과 푼 답이 나란히 있다.")
        print("  뜻이 같은지(서술형은 채점 기준을 채웠는지) 보고 기록한다:")
        print("  xcram verify record <과목 폴더> <id> blind_solve pass|fail --note \"...\"")
    if past_judge:
        print(f"\n기출 판정 필요 {len(past_judge)}개: {', '.join(past_judge)}  (기출은 자동으로 탈락시키지 않는다)")
        print("  work/verify/judge/<id>.json 에 정답, 푼 답, 지적(issues)이 있다. references/past.md 5절대로:")
        print("  - 답이 같고 지적만 있으면: 지적이 맞으면 해설에 '출제 메모'로 적는다. 문제 문장은 고치지 않는다")
        print("  - 시험지 정답(given)과 다르면: 직접 확인한다. 시험지 정답이 맞으면 기각 사유를 남기고,")
        print("    의심되면 해설에 두 답과 근거를 함께 적는다")
        print("  - 추정 정답(inferred)과 다르면: 다시 풀어 본다. 그래도 갈리면 answer_from을 unknown으로 바꾸고 해설에 두 풀이를 적는다")
        print("  해설을 고쳤으면 내용이 바뀌었으므로 다시 prepare부터. 고칠 것이 없으면:")
        print("  xcram verify record <과목 폴더> <id> blind_solve pass --note \"...\"")
    if hard_judge:
        print(f"\n어려운 문제(난이도 {HARD} 이상)인데 답이 다르다 {len(hard_judge)}개: {', '.join(hard_judge)}  (자동으로 탈락시키지 않았다)")
        print("  work/verify/judge/<id>.json 의 solver_reasoning을 읽고 어디서 갈렸는지 찾는다 (references/verify.md 2절):")
        print("  - 문제 탓(조건 부족, 모호한 표현, 정답이 틀림, 강의자료 밖 지식): 고치거나 fail로 기록한다")
        print("  - 푼 쪽의 실수(계산 실수, 조건을 놓침)이고 문제에 흠이 없으면: 다른 에이전트에게 한 번 더 풀린다")
        print("    xcram verify prepare <과목 폴더> <id>  → 풀게 하고 → xcram verify grade <과목 폴더> <id>")
        print("    두 번째도 다르면 문제를 의심한다. 같으면 통과로 남는다")
    if no_answer:
        print(f"\n답이 아직 없는 문제 {len(no_answer)}개: {', '.join(no_answer)}")
    difficulty_report(course)
    return 0


def difficulty_report(course: Course) -> None:
    """적은 난이도, 가리고 푼 쪽의 체감 난이도, 목표 분포를 견준다. 예상 문제만 본다."""
    made = [q for _, q in sorted(course.questions.items()) if q["origin"]["kind"] != "past"]
    if not made:
        return
    felt = felt_difficulties(course.path, made)
    labeled = {q["id"]: q["difficulty"] for q in made if "difficulty" in q}
    if not labeled and not felt:
        return

    def dist(values) -> str:
        values = list(values)
        return " ".join(f"{k}:{sum(1 for v in values if round(v) == k)}" for k in range(1, 6))

    print("\n── 난이도 (예상 문제) ──")
    target = difficulty_target(course.path)
    level = target[0] if target else None
    if target:
        mix = target[1]
        print(f"목표 {level}: " + " ".join(f"{k}:{mix.get(k, 0):.0%}" for k in range(1, 6)))
    if labeled:
        print(f"적은 난이도 {len(labeled)}문제  {dist(labeled.values())}  평균 {sum(labeled.values()) / len(labeled):.1f}")
    if felt:
        print(f"푼 쪽 체감  {len(felt)}문제  {dist(felt.values())}  평균 {sum(felt.values()) / len(felt):.1f}  (분포는 이것으로 맞춘다)")
    easier = [(qid, labeled[qid], felt[qid]) for qid in sorted(felt) if qid in labeled and labeled[qid] - felt[qid] >= 2]
    if easier:
        print("적은 것보다 2 이상 쉽게 풀린 문제: " + ", ".join(f"{qid}({a}→{b:g})" for qid, a, b in easier))
        if level == "easy":
            print("  난이도를 낮춰 적거나(검증 기록은 남는다) 목표 분포가 모자라면 다시 쓴다")
        else:
            print("  다시 쓴다 (references/generate.md의 \"어렵게 만드는 법\", 다시 검증). 난이도 값만 낮추지 않는다")


def _key_text(q: dict) -> str:
    a = q["answer"]
    if q["type"] == "mcq":
        return str(a["choice"])
    if q["type"] == "ox":
        return "true" if a["ox"] else "false"
    if "math" in a:
        return a["math"]
    if q["type"] == "calc":
        return f"{a['value']} {a.get('unit', '')}".strip()
    return a.get("text") or a.get("model", "")


# ── recompute: 확인 스크립트 ────────────────────────────────


def cmd_recompute(course: Course, opts) -> int:
    done = []
    for qid in _targets(course, opts.ids):
        q = course.questions[qid]
        if "solution_check" not in q:
            continue
        method = "recompute" if recomputes(q) else "execute"
        script = course.path / q["solution_check"]
        env = {
            **os.environ,
            "XCRAM_PARAMS": json.dumps(q.get("params", {})),
            "XCRAM_ANSWER": json.dumps(q["answer"], ensure_ascii=False),
            "PYTHONPATH": str(SKILL / "tools") + os.pathsep + os.environ.get("PYTHONPATH", ""),
            "PYTHONUTF8": "1",
        }
        try:
            r = run([sys.executable, str(script)], cwd=course.path, env=env, timeout=120)
        except subprocess.TimeoutExpired:
            _record(course, qid, method, "fail", "확인 스크립트가 120초 안에 끝나지 않았다")
            done.append((qid, "탈락(시간 초과)"))
            continue
        if r.returncode != 0:
            tail = " | ".join(r.stderr.strip().splitlines()[-3:])
            _record(course, qid, method, "fail", f"확인 스크립트 실패: {tail}")
            done.append((qid, "탈락(스크립트 실패)"))
            continue
        if method == "execute":
            _record(course, qid, method, "pass", "확인 스크립트 성공")
            done.append((qid, "통과"))
            continue
        lines = [ln for ln in r.stdout.strip().splitlines() if ln.strip()]
        got = lines[-1].strip() if lines else ""
        key = q["answer"]
        if "math" in key and not (q["type"] == "calc" and "value" in key and _num_close(got, key["value"], key.get("tolerance", 0.01))):
            same, how = _math_match(got, key)
            if same:
                _record(course, qid, method, "pass", f"다시 계산한 식 {got} = 정답 {key['math']} ({how})", {"computed": got})
                done.append((qid, f"통과 ({got})"))
            else:
                _record(course, qid, method, "fail", f"다시 계산한 식 {got!r} ≠ 정답 {key['math']} ({how})", {"computed": got})
                done.append((qid, f"탈락 (계산 {got!r}, 정답 {key['math']}: {how})"))
            continue
        want = key["value"]
        if _num_close(got, want, key.get("tolerance", 0.01)):
            _record(course, qid, method, "pass", f"다시 계산한 값 {got} ≈ 정답 {want}", {"computed": got})
            done.append((qid, f"통과 ({got})"))
        else:
            _record(course, qid, method, "fail", f"다시 계산한 값 {got!r} ≠ 정답 {want}", {"computed": got})
            done.append((qid, f"탈락 (계산 {got!r}, 정답 {want})"))
    settle(course, [d[0] for d in done])
    for qid, verdict in done:
        print(f"{qid}  {verdict}")
    if not done:
        print("solution_check가 있는 문제가 없다.")
    return 0


# ── record: 에이전트 판정 기록 ───────────────────────────────


def cmd_record(course: Course, opts) -> int:
    if opts.id not in course.questions:
        sys.exit(f"오류  없는 문제 id: {opts.id}")
    if opts.result == "fail" and not opts.note:
        sys.exit("오류  fail에는 --note로 이유를 적는다 (문제의 flag_reason이 된다)")
    _record(course, opts.id, opts.method, opts.result, opts.note)
    settle(course, [opts.id])
    st = verification_states(course)[opts.id]
    left = f" · 남은 검증: {', '.join(st['missing'])}" if st["missing"] else ""
    print(f"{opts.id}  {opts.method} {opts.result} → {st['verdict']}{left}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="문제 검증", epilog=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("status", "prepare", "grade", "recompute"):
        p = sub.add_parser(name)
        p.add_argument("course", type=Path)
        p.add_argument("ids", nargs="*")
    p = sub.add_parser("record")
    p.add_argument("course", type=Path)
    p.add_argument("id")
    p.add_argument("method", choices=METHODS)
    p.add_argument("result", choices=("pass", "fail"))
    p.add_argument("--note", default="")
    opts = ap.parse_args()

    course = load_course(opts.course.resolve())
    if course.errors:
        for e in course.errors:
            print(f"오류  {e}")
        return 1
    settle(course)  # 내용이 바뀐 문제의 낡은 verified 표시를 먼저 걷어낸다
    return {"status": cmd_status, "prepare": cmd_prepare, "grade": cmd_grade, "recompute": cmd_recompute, "record": cmd_record}[opts.cmd](course, opts)


if __name__ == "__main__":
    sys.exit(main())
