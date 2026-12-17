#!/usr/bin/env python3
"""문제 풀 다루기: 무엇이 이미 나왔는지 보기, 겹치는 문제 찾기, 풀에서 뽑아 세트 만들기.

    xcram pool <과목 폴더>                       # 토픽별로 이미 낸 문제와 각도, 세트 목록, 다음 회차·id
    xcram similar <과목 폴더> [id ...]           # 서로 비슷한 문제, 시험 단서와 비슷한 문제 찾기
    xcram draw <과목 폴더> --count 20 [--seed 7] # 검증된 문제에서 토픽 가중치대로 뽑아 sets/<이름>.json 을 만든다

세트는 문제집 구성 하나다. 기본 세트는 workbook.json, 나머지는 sets/<이름>.json.
`xcram build <과목 폴더> --set <이름>` 으로 build/<이름>/ 에 뽑는다.
"""

from __future__ import annotations

import argparse
import json
import random
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from validate import Course, load_course, set_names, set_path  # noqa: E402
from verify import verification_states  # noqa: E402

ORIGIN_KO = {"variant": "변형", "reconstructed": "복원", "new": "신규", "fusion": "융합"}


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
    opts = ap.parse_args(argv)
    course = _open(opts.course)
    states = verification_states(course)
    sets = _sets(course)
    by_topic = defaultdict(list)
    for qid in sorted(course.questions):
        by_topic[course.questions[qid]["topic"]].append(qid)
    rounds = sorted({q.get("round", 1) for q in course.questions.values()})
    next_id = f"q-{max(int(q[2:]) for q in course.questions) + 1:04d}"

    if opts.json:
        print(json.dumps({
            "next_round": max(rounds) + 1,
            "next_id": next_id,
            "sets": {k: len(v) for k, v in sets.items()},
            "topics": [
                {
                    "id": t["id"], "title": t.get("title", t["id"]), "grade": t.get("grade"), "weight": t.get("weight"),
                    "asked_as": t.get("asked_as", []),
                    "questions": [
                        {
                            "id": qid, "round": course.questions[qid].get("round", 1), "type": course.questions[qid]["type"],
                            "origin": course.questions[qid]["origin"]["kind"], "angle": course.questions[qid].get("angle"),
                            "variant_of": course.questions[qid].get("variant_of"), "verdict": states[qid]["verdict"],
                            "excerpt": _excerpt(course.questions[qid], 80),
                        }
                        for qid in by_topic.get(t["id"], [])
                    ],
                }
                for t in _topics(course)
            ],
        }, ensure_ascii=False, indent=2))
        return 0

    verified = sum(1 for s in states.values() if s["verdict"] == "verified")
    print(f"문제 {len(course.questions)}개 (검증 통과 {verified}개) · 회차 {', '.join(map(str, rounds))}")
    print("세트  " + " · ".join(f"{name} {len(ids)}문제" for name, ids in sets.items()))
    print(f"다음 회차 {max(rounds) + 1} · 다음 문제 id {next_id}\n")
    for t in _topics(course):
        ids = by_topic.get(t["id"], [])
        head = f"{t.get('grade') or '-'} {t.get('weight', 0):.3f}  {t['id']}"
        if not ids:
            print(f"{head}  — 아직 문제 없음")
            continue
        types = Counter(course.questions[q]["type"] for q in ids)
        print(f"{head}  문제 {len(ids)}개 · " + " ".join(f"{k}×{v}" for k, v in types.most_common()))
        for qid in ids:
            q = course.questions[qid]
            mark = {"verified": " ", "flagged": "✗", "pending": "?"}[states[qid]["verdict"]]
            angle = q.get("angle") or f"(각도 미기록) {_excerpt(q)}"
            variant = f" ← {q['variant_of']}의 수치 변형" if "variant_of" in q else ""
            print(f"   {mark} {qid} [{q.get('round', 1)}회] {q['type']:<5} {ORIGIN_KO[q['origin']['kind']]}  {angle}{variant}")
    print("\n? = 검증 대기, ✗ = 검증 탈락. 새 회차는 여기 없는 각도와 유형으로 낸다.")
    return 0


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


def _question_text(q: dict) -> str:
    return q["stem"] + " " + " ".join(q.get("choices", []))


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
    evidence = {}
    for item in (course.evidence or {}).get("items", []):
        prose, code = _split(item["text"])
        evidence[item["id"]] = (_grams(prose), _grams(code))

    rows = []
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
            if both_code and prose >= opts.threshold and code < 0.6:
                # 발문 문장은 판에 박은 꼴이고("다음 코드를 실행한 뒤 …") 실린 코드가 다르다
                rows.append((code * 0.5, f"{a} ↔ {b}", prose, code, "발문은 비슷하지만 코드가 다르다 (괜찮다)"))
            elif prose >= opts.threshold:
                note = "수치 변형으로 표시됨 (같은 세트에 넣지 않는다)" if related else (
                    "사실상 같은 문제" if prose >= 0.75 else "비슷함. 묻는 것이 다른지 확인"
                )
                rows.append((prose, f"{a} ↔ {b}", prose, code, note))
            elif code >= 0.8 and both_code:
                rows.append((code * 0.5, f"{a} ↔ {b}", prose, code, "같은 코드를 싣고 다른 것을 묻는다 (괜찮다)"))
        for eid, (ep, ec) in evidence.items():
            prose = _jaccard(feats[a][0], ep)
            if prose >= opts.threshold:
                note = "시험 단서와 거의 같다. 변형이 충분한지 확인" if prose >= 0.75 else "시험 단서와 비슷함"
                rows.append((prose, f"{a} ↔ {eid}", prose, _jaccard(feats[a][1], ec), note))

    if not rows:
        print(f"비슷한 쌍이 없다 (기준 {opts.threshold}).")
        return 0
    for _, pair, prose, code, note in sorted(rows, reverse=True):
        print(f"{pair:<28} 글 {prose:.2f} · 코드 {code:.2f}  {note}")
    print("\n글·코드의 유사도는 글자 3개 묶음이 겹치는 비율이다 (0~1). 참고용이므로 표시된 쌍은 직접 읽고 판단한다.")
    return 0


# ── draw ────────────────────────────────────────────────────


def cmd_draw(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="xcram draw", description="풀에서 뽑아 세트 만들기")
    ap.add_argument("course", type=Path)
    ap.add_argument("--count", type=int, required=True, help="뽑을 문제 수")
    ap.add_argument("--seed", type=int, help="같은 시드면 같은 조합이 나온다 (없으면 임의로 정해 알려준다)")
    ap.add_argument("--name", help="세트 이름 (기본 draw-<시드>)")
    ap.add_argument("--avoid", nargs="*", default=[], metavar="세트", help="이 세트들에 든 문제는 되도록 피한다 (workbook, 2, draw-7 …)")
    ap.add_argument("--include-unverified", action="store_true", help="검증을 통과하지 않은 문제도 뽑는다")
    ap.add_argument("--title", help="세트 제목 (기본은 workbook.json의 제목)")
    opts = ap.parse_args(argv)
    course = _open(opts.course)
    if not course.workbook:
        sys.exit("오류  workbook.json이 없다. 첫 문제집을 만든 뒤에 뽑는다.")
    states = verification_states(course)
    sets = _sets(course)
    unknown = [s for s in opts.avoid if s not in sets]
    if unknown:
        sys.exit(f"오류  없는 세트: {', '.join(unknown)} (있는 세트: {', '.join(sets)})")
    avoided = {q for s in opts.avoid for q in sets[s]}

    usable = [qid for qid in sorted(course.questions) if opts.include_unverified or states[qid]["verdict"] == "verified"]
    if not usable:
        sys.exit("뽑을 수 있는 문제가 없다 (검증을 통과한 문제가 없다. --include-unverified 를 쓰거나 먼저 검증한다).")
    seed = opts.seed if opts.seed is not None else random.SystemRandom().randrange(1, 10000)
    rng = random.Random(seed)
    name = opts.name or f"draw-{seed}"
    if not re.fullmatch(r"[\w가-힣.-]+", name) or name == "workbook":
        sys.exit("오류  세트 이름에는 글자, 숫자, -, _, . 만 쓴다 ('workbook'은 쓸 수 없다)")

    # 원래 문제와 그 수치 변형은 한 묶음으로 보고, 한 세트에 하나만 넣는다.
    groups = defaultdict(list)
    for qid in usable:
        groups[course.questions[qid].get("variant_of") or qid].append(qid)
    by_topic = defaultdict(list)
    for members in groups.values():
        by_topic[course.questions[members[0]]["topic"]].append(members)

    topics = [t for t in _topics(course) if by_topic.get(t["id"])]
    count = min(opts.count, sum(len(by_topic[t["id"]]) for t in topics))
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
    section_of = {}
    for sec in course.workbook["sections"]:
        for qid in sec["questions"]:
            if qid in course.questions:
                section_of.setdefault(course.questions[qid]["topic"], sec["title"])
    topic_title = {t["id"]: t.get("title", t["id"]) for t in topics}
    order = [sec["title"] for sec in course.workbook["sections"]]
    sections = defaultdict(list)
    for qid in sorted(picked):
        topic = course.questions[qid]["topic"]
        sections[section_of.get(topic) or topic_title[topic]].append(qid)
    titles = [t for t in order if t in sections] + [t for t in sections if t not in order]

    lang = course.workbook.get("lang", "ko")
    wb = {
        "title": opts.title or course.workbook["title"],
        "subtitle": (f"Drawn from the pool · {len(picked)} problems · seed {seed}" if lang == "en"
                     else f"문제 풀에서 뽑은 {len(picked)}문제 · 시드 {seed}"),
        "lang": lang,
        "style": course.workbook.get("style", "workbook"),
        "sections": [{"title": t, "questions": sections[t]} for t in titles],
    }
    if course.workbook.get("font"):
        wb["font"] = course.workbook["font"]
    if course.workbook.get("csat"):  # 회차(session)와 안내(note)는 세트마다 다르므로 물려받지 않는다
        head = {k: v for k, v in course.workbook["csat"].items() if k in ("area", "subject")}
        if head:
            wb["csat"] = head
    out = set_path(course.path, name)
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(wb, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    points = sum(course.questions[q]["points"] for q in picked)
    types = Counter(course.questions[q]["type"] for q in picked)
    print(f"세트 '{name}': {len(picked)}문제, {points:g}점 · " + " ".join(f"{k}×{v}" for k, v in types.most_common()) + f" · 시드 {seed}")
    if count < opts.count:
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
