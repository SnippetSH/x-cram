#!/usr/bin/env python3
"""기출 재조판: 시험지 원문 문항(work/exam_evidence.json)을 문제 풀로 옮기고, 옮긴 것을 원문과 대조한다.

    xcram past import  <과목 폴더> [--style workbook|csat|plain] [--source 출처 id ...] [--numbers 1-5 7 ...]
                                       # 아직 옮기지 않은 원문 문항 → questions/ 뼈대 + sets/past-<시험>.json
    xcram past status  <과목 폴더>       # 시험마다 옮긴 문항, 남은 칸(@@), 검증 상태
    xcram past crop    <과목 폴더> <id> --region 왼 위 오 아래 [--page N] [--name fig1]
                                       # 시험지 PDF에서 그 영역을 높은 해상도로 잘라 문제의 그림(kind crop)으로 단다
    xcram past compare <과목 폴더> [id ...]  # 시험지의 그 부분과 조판한 문제를 나란히 붙인 이미지

import 는 원문 문항(fidelity full)만 옮긴다. 기억으로 옮긴 단서(recalled)는 reconstructed 문제로 만든다.
뼈대의 발문·보기는 원문 그대로이되 Typst 특수 문자는 이스케이프한다. 에이전트가 채울 칸에는 @@ 표시가 있다
(남아 있으면 빌드되지 않는다). 다시 돌려도 이미 옮긴 문항은 건너뛴다. 세트 파일이 있으면 새 문제만 뒤에 붙인다.

언어: 기출의 발문·보기는 시험지의 언어 그대로다. 세트의 언어(라벨·틀)와 해설은 사용자 언어를 따른다
(workbook.json의 lang, 없으면 course_profile.json의 output_lang, 없으면 ko).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from typst_env import STYLES  # noqa: E402
from validate import PLACEHOLDER, Course, load_course, past_similarity, set_names, set_path  # noqa: E402

CIRCLED = "①②③④⑤⑥⑦⑧⑨⑩"


def _load(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def _write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _todo(what: str) -> str:
    return f"{PLACEHOLDER}채울 것: {what}"


def typst_escape(text: str) -> str:
    """원문 글을 Typst 마크업으로 해석되지 않게 한다: 특수 문자, 줄 앞의 제목·목록 표시, 주석."""
    text = re.sub(r"([\\#$*_\[\]<>@~`])", r"\\\1", text)
    text = text.replace("//", "\\/\\/")
    text = re.sub(r"(?m)^(\s*)(=+|[-+/])(?=\s)", lambda m: m.group(1) + "\\" + m.group(2), text)
    text = re.sub(r"(?m)^(\s*)(\d+)\.(?=\s)", r"\1\2\\.", text)
    # 줄바꿈 하나는 Typst에서 공백이다. 원문의 줄(소문항 등)을 살리려면 줄 끝에 \ (강제 줄바꿈)를 단다.
    # 빈 줄(문단 구분)은 그대로 둔다.
    text = re.sub(r"(?<=[^\n])[ \t]*\n(?=[^\n])", " \\\n", text)
    return text


def course_lang(course_path: Path) -> tuple[str, str]:
    """사용자 언어(라벨·틀·해설)와 그 근거."""
    wb = _load(course_path / "workbook.json", None)
    if isinstance(wb, dict) and wb.get("lang"):
        return wb["lang"], "workbook.json의 lang"
    profile = _load(course_path / "work" / "course_profile.json", {})
    if profile.get("output_lang"):
        return profile["output_lang"], "course_profile.json의 output_lang"
    return "ko", "기본값 (course_profile.json에 output_lang이 없다)"


def _raw_questions(course_path: Path) -> list[dict]:
    """스키마 검사를 통과하지 못한 것까지 포함한 모든 문제 파일."""
    out = []
    for p in sorted((course_path / "questions").glob("*.json")):
        q = _load(p, None)
        if isinstance(q, dict):
            out.append(q)
    return out


def _next_id(course_path: Path) -> int:
    nums = [int(p.stem[2:]) for p in (course_path / "questions").glob("q-*.json") if p.stem[2:].isdigit()]
    return max(nums, default=0) + 1


def _imported(course_path: Path) -> dict[str, str]:
    """이미 옮긴 원문 문항 id → 문제 id."""
    out = {}
    for q in _raw_questions(course_path):
        origin = q.get("origin", {})
        if origin.get("kind") == "past":
            for ref in origin.get("modeled_on", []):
                out[ref] = q.get("id", "?")
    return out


# ── 이름 붙이기 ─────────────────────────────────────────────


def exam_name(source: dict, lang: str) -> str:
    """시험 이름: '2022학년도 2학기 중간고사' / 'Midterm (2022 Fall)'. 정보가 없으면 출처 id."""
    exam = source.get("exam") or {}
    name, year, sem = exam.get("name"), exam.get("year"), exam.get("semester")
    if not name and not year:
        return source["id"]
    if lang == "en":
        when = " ".join(str(x) for x in (year, sem) if x)
        return f"{name or 'Exam'} ({when})" if when else (name or source["id"])
    parts = [f"{year}학년도" if year else None, f"{sem}학기" if sem else None, name]
    return " ".join(p for p in parts if p)


def short_label(source: dict, number: str, lang: str) -> str:
    """문제 옆에 찍는 짧은 출처: '2022-2 중간고사 6번' / '2022-2 Midterm Q6'."""
    exam = source.get("exam") or {}
    when = "-".join(str(x) for x in (exam.get("year"), exam.get("semester")) if x)
    name = exam.get("name") or source["id"]
    head = f"{when} {name}".strip()
    return f"{head} Q{number}" if lang == "en" else f"{head} {number}번"


def set_name_for(source_id: str) -> str:
    name = re.sub(r"^(paper|exam)-", "", source_id)
    name = re.sub(r"[^\w가-힣.-]+", "-", name).strip("-") or "exam"
    return f"past-{name}"


# ── 정답 옮기기 ─────────────────────────────────────────────


def _parse_choice(text: str, n: int) -> list[int] | None:
    picks = []
    for ch in text:
        if ch in CIRCLED:
            picks.append(CIRCLED.index(ch) + 1)
    if not picks:
        picks = [int(x) for x in re.findall(r"\b(10|[1-9])\b", text)]
    if not picks:
        letters = re.findall(r"\(?\b([A-Ja-j])\b\)?", text)
        picks = ["abcdefghij".index(x.lower()) + 1 for x in letters]
    picks = sorted(set(p for p in picks if p <= max(n, 1)))
    return picks or None


def _parse_ox(text: str) -> bool | None:
    t = text.strip().lower()
    if t in ("o", "○", "true", "t", "참", "맞다", "yes"):
        return True
    if t in ("x", "×", "false", "f", "거짓", "틀리다", "no"):
        return False
    return None


def _parse_number(text: str) -> float | None:
    m = re.search(r"-?\d+(?:\.\d+)?(?:[eE]-?\d+)?", text.replace(",", ""))
    return float(m.group()) if m else None


def skeleton(qid: str, item: dict, source: dict, topic: str | None, lang: str) -> tuple[dict, list[str]]:
    """원문 문항 하나 → 문제 JSON 뼈대와, 에이전트가 따로 챙길 것."""
    notes = []
    typ = item.get("type") or ("mcq" if item.get("choices") else "short")
    if "type" not in item:
        notes.append(f"유형이 단서에 없어 {typ}로 두었다. 맞는지 본다")
    ans = item.get("answer") or {"status": "none"}
    text = (ans.get("text") or "").strip() if ans["status"] != "none" else ""
    answer_from = {"given": "given", "inferred": "inferred"}.get(ans["status"], "unknown")
    if ans.get("disagrees_with_given"):
        notes.append("주어진 정답과 풀이가 달랐다. 해설에 두 답과 근거를 함께 적는다")

    q: dict = {
        "id": qid,
        "topic": topic or _todo("토픽 id (topic_map.json)"),
        "angle": _todo("이 문항이 토픽을 어떤 각도로 묻는지 한 줄"),
        "type": typ,
    }
    if "points" in item:
        q["points"] = item["points"]
    q["stem"] = typst_escape(item["text"])

    def fallback(what: str):
        notes.append(f"정답을 단서에서 읽지 못했다 ({what}). 정답과 해설을 직접 맞춘다")

    if typ == "mcq":
        choices = [typst_escape(c) for c in item.get("choices") or []]
        if len(choices) < 2:
            notes.append("보기가 단서에 따로 없다. 발문에서 보기를 떼어 choices로 옮긴다")
            choices = [_todo("보기"), _todo("보기")]
        q["choices"] = choices
        picks = _parse_choice(text, len(choices)) if text else None
        if picks is None:
            if text:
                fallback(text)
            picks = [1]
        q["answer"] = {"choice": picks[0] if len(picks) == 1 else picks}
    elif typ == "ox":
        v = _parse_ox(text) if text else None
        if v is None and text:
            fallback(text)
        q["answer"] = {"ox": bool(v)}
    elif typ == "calc":
        v = _parse_number(text) if text else None
        if v is None and text:
            fallback(text)
        q["answer"] = {"value": v if v is not None else 0}
        if text and v is not None and re.sub(r"[-\d.,eE\s]", "", text):
            notes.append(f"계산 답 '{text}'에서 수 {v:g}만 옮겼다. 단위는 answer.unit에 적는다")
    elif typ == "short":
        q["answer"] = {"text": typst_escape(text) if text else _todo("정답")}
    else:  # essay, code
        q["answer"] = {"model": typst_escape(text) if text else _todo("모범답안")}
        if typ == "essay":
            q["rubric"] = [{"points": item.get("points", 1), "criterion": _todo("채점 기준")}]
    if not text:
        notes.append("정답이 없다. 강의자료로 풀어 채우고 origin.answer_from을 inferred로 바꾼다 (끝내 못 정하면 unknown)")

    q["explanation"] = _todo("해설 (강의자료 근거를 sources에)")
    q["sources"] = []
    number = item.get("number")
    q["origin"] = {
        "kind": "past",
        "modeled_on": [item["id"]],
        "number": number,
        "label": short_label(source, number, lang),
        "answer_from": answer_from,
    }
    q["status"] = "draft"
    q["rev"] = 1
    given = [g for g in item.get("given", []) if g in ("figure", "table", "data")]
    if given:
        notes.append(f"주어진 자료({', '.join(given)})가 있다. 그림은 xcram past crop 으로, 표는 #table로 옮긴다")
    if "code" in item.get("given", []):
        notes.append("코드가 있다. 코드 부분은 이스케이프(\\)와 줄 끝의 \\를 풀고 코드 블록(```)으로 옮긴다. 들여쓰기는 쪽 이미지를 보고 되살린다")
    return q, notes


# ── import ──────────────────────────────────────────────────


def _topic_of(course_path: Path) -> dict[str, str]:
    """원문 문항 id → 토픽 id. topic_map.json의 evidence에서 찾는다 (가중치가 큰 토픽 먼저)."""
    topics = _load(course_path / "work" / "topic_map.json", {}).get("topics", [])
    out = {}
    for t in sorted(topics, key=lambda t: -t.get("weight", 0)):
        for ref in t.get("evidence", []):
            out.setdefault(ref, t["id"])
    return out


def _number_wanted_any(item: dict, specs: list[str] | None) -> bool:
    return not specs or ("number" in item and _number_wanted(str(item["number"]), specs))


def _number_wanted(number: str, specs: list[str]) -> bool:
    """시험지 번호가 --numbers 에 드는가. 그대로 같거나, 범위(1~5, 1-5) 안의 수로 시작하면 든다."""
    for spec in specs:
        if number == spec:
            return True
        m = re.fullmatch(r"(\d+)\s*[~-]\s*(\d+)", spec)
        lead = re.match(r"\d+", number)
        if m and lead and int(m.group(1)) <= int(lead.group()) <= int(m.group(2)):
            return True
    return False


def cmd_import(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="xcram past import", description="시험지 원문 문항을 문제 풀로 옮긴다")
    ap.add_argument("course", type=Path)
    ap.add_argument("--source", nargs="+", metavar="출처", help="이 출처(exam_evidence.json의 sources id)만 옮긴다")
    ap.add_argument("--numbers", nargs="+", metavar="번호",
                    help="이 번호의 문항만 옮긴다. 시험지 번호 그대로(6, 3-1) 또는 범위(1~5, 1-5: 그 사이 번호로 시작하는 문항 모두)")
    ap.add_argument("--style", choices=STYLES, help="기출 세트의 스타일. 없으면 workbook.json을 따르고, 그것도 없으면 plain")
    opts = ap.parse_args(argv)
    course_path = opts.course.resolve()
    course = load_course(course_path)
    if course.evidence is None:
        for e in course.errors:
            if "exam_evidence" in e:
                print(f"오류  {e}")
        sys.exit("work/exam_evidence.json이 없거나 읽을 수 없다. 시험지를 먼저 읽어 들인다 (references/ingest.md).")
    ev = course.evidence
    sources = {s["id"]: s for s in ev["sources"]}
    if opts.source:
        unknown = [s for s in opts.source if s not in sources]
        if unknown:
            sys.exit(f"오류  없는 출처: {', '.join(unknown)} (있는 출처: {', '.join(sources)})")
    wanted = opts.source or list(sources)

    done = _imported(course_path)
    topic_of = _topic_of(course_path)
    profile = _load(course_path / "work" / "course_profile.json", {})
    base_wb = _load(course_path / "workbook.json", None)
    next_num = _next_id(course_path)
    lang, lang_why = course_lang(course_path)
    style = opts.style or (base_wb or {}).get("style", "plain")
    report: list[tuple[str, str, list[str]]] = []
    made_sets: list[tuple[str, str, int]] = []
    skipped_recalled = 0
    skipped_outline: list[str] = []

    for sid in wanted:
        items = [x for x in ev["items"] if x["source"] == sid]
        skipped_recalled += sum(1 for x in items if x["fidelity"] == "recalled")
        skipped_outline += [x["id"] for x in items if x["fidelity"] == "outline" and _number_wanted_any(x, opts.numbers)]
        items = [x for x in items if x["fidelity"] == "full"]
        # 번호가 없는 문항은 시험지 안의 순서를 번호로 쓴다
        seq_of = {x["id"]: str(i) for i, x in enumerate(items, 1)}
        all_full = items
        if opts.numbers:
            items = [x for x in items if _number_wanted(x.get("number") or seq_of[x["id"]], opts.numbers)]
        if not items:
            continue
        source = sources[sid]
        new_ids = []
        for item in items:
            if item["id"] in done:
                continue
            seq = seq_of[item["id"]]
            item = dict(item)
            had_number = bool(item.get("number"))
            if not had_number:
                item["number"] = seq
            qid = f"q-{next_num:04d}"
            next_num += 1
            q, notes = skeleton(qid, item, source, topic_of.get(item["id"]), lang)
            if not had_number:
                notes.insert(0, f"시험지 번호가 단서에 없어 순서({seq})로 두었다")
            _write(course_path / "questions" / f"{qid}.json", q)
            done[item["id"]] = qid
            new_ids.append(qid)
            report.append((qid, item["id"], notes))

        # 시험 한 회분 = 세트 하나. 시험지 순서, 원래 번호.
        name = set_name_for(sid)
        path = set_path(course_path, name)
        ordered = [done[x["id"]] for x in all_full if x["id"] in done]  # 시험지 순서 (전에 옮긴 것 포함)
        wb = _load(path, None)
        if isinstance(wb, dict) and wb.get("sections"):
            have = {qq for sec in wb["sections"] for qq in sec["questions"]}
            add = [qq for qq in ordered if qq not in have]
            if add:
                # 나중에 옮긴 문항도 시험지 순서 자리에 끼운다
                pos = {qq: i for i, qq in enumerate(ordered)}
                last = wb["sections"][-1]["questions"] + add
                wb["sections"][-1]["questions"] = sorted(last, key=lambda qq: (pos.get(qq, len(pos)), last.index(qq)))
            if opts.style and wb.get("style") != opts.style:
                wb["style"] = opts.style
                add = add or ["(스타일만 바꿈)"]
        else:
            exam = exam_name(source, lang)
            course_name = profile.get("course")
            wb = {
                "title": f"{course_name} {exam}" if course_name else exam,
                "subtitle": "Past exam, retypeset" if lang == "en" else "기출 원문 재조판",
                "lang": lang,
                "style": style,
                "numbering": "original",
                "sections": [{"title": exam, "questions": ordered}],
            }
            if (base_wb or {}).get("font"):
                wb["font"] = base_wb["font"]
            add = ordered
        if add or not path.is_file():
            _write(path, wb)
        made_sets.append((name, sid, len([a for a in add if a.startswith("q-")])))

    # 시험이 둘 이상이면 모든 기출을 시험별 섹션으로 묶은 세트(past-all)도 만든다.
    # workbook.json(기본 세트)은 예상 문제집 1회의 자리이므로 기출로 채우지 않는다.
    secs = []
    for sid in sources:
        ids = [done[x["id"]] for x in ev["items"] if x["source"] == sid and x["id"] in done]
        if ids:
            secs.append({"title": exam_name(sources[sid], lang), "questions": ids})
    if len(secs) >= 2:
        path = set_path(course_path, "past-all")
        old = _load(path, None)
        wb = {
            "title": profile.get("course") or course_path.name,
            "subtitle": "Past exams" if lang == "en" else "기출 모음",
            "lang": lang,
            "style": opts.style or (old or {}).get("style") or style,
            "show_origin": True,
            "sections": secs,
        }
        if (base_wb or {}).get("font"):
            wb["font"] = base_wb["font"]
        if wb != old:
            _write(path, wb)
            made_sets.append(("past-all", "기출 전체", -1))

    if not report:
        print("새로 옮길 원문 문항이 없다.")
    else:
        print(f"원문 문항 {len(report)}개를 옮겼다.")
        for qid, ref, notes in report:
            print(f"  {qid} ← {ref}")
            for n in notes:
                print(f"      · {n}")
    print(f"세트 언어(라벨·틀·해설): {lang} ← {lang_why}. 기출의 발문·보기는 시험지 언어 그대로다.")
    print(f"세트 스타일: {style}" + ("" if opts.style else " (--style 로 정할 수 있다)"))
    for name, sid, n in made_sets:
        print(f"세트 sets/{name}.json ← {sid}" + (" (다시 묶음)" if n < 0 else f" (새 문제 {n}개)" if n else " (그대로)"))
    if skipped_recalled:
        print(f"기억으로 옮긴 단서 {skipped_recalled}개는 옮기지 않았다 (references/generate.md의 reconstructed).")
    if skipped_outline:
        print(f"요지만 등록한 문항 {len(skipped_outline)}개는 옮기지 않았다: {', '.join(skipped_outline[:10])}" + (" …" if len(skipped_outline) > 10 else ""))
        print("  기출로 옮기려면 쪽 이미지를 보고 원문을 exam_evidence.json의 text(와 choices)에 전사하고 fidelity를 full로 바꾼 뒤 다시 돌린다.")
    if report:
        print(f"\n다음: 각 문제의 {PLACEHOLDER} 칸을 채운다 (references/past.md 3절). 남은 칸은 xcram past status 로 본다.")
    return 0


# ── status ──────────────────────────────────────────────────


def cmd_status(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="xcram past status", description="기출 재조판 진행 상황")
    ap.add_argument("course", type=Path)
    opts = ap.parse_args(argv)
    course_path = opts.course.resolve()
    course = load_course(course_path)
    if course.evidence is None:
        sys.exit("work/exam_evidence.json이 없거나 읽을 수 없다.")
    from verify import verification_states

    done = _imported(course_path)
    states = verification_states(course) if not course.errors else {}
    items = {x["id"]: x for x in course.evidence["items"]}
    mark = {"verified": "통과", "flagged": "검토 필요", "pending": "검증 대기"}
    lec_dir = course_path / "input" / "lectures"
    has_lectures = lec_dir.is_dir() and any(p.is_file() and not p.name.startswith(".") for p in lec_dir.iterdir())
    no_source = []
    for src in course.evidence["sources"]:
        full = [x for x in course.evidence["items"] if x["source"] == src["id"] and x["fidelity"] == "full"]
        if not full:
            continue
        moved = [x for x in full if x["id"] in done]
        print(f"{src['id']}  원문 문항 {len(full)}개 · 옮김 {len(moved)}개  → sets/{set_name_for(src['id'])}.json")
        for x in full:
            qid = done.get(x["id"])
            if not qid:
                print(f"   {x['id']:<20} (아직 안 옮김)")
                continue
            q = course.questions.get(qid)
            if q is None:
                print(f"   {x['id']:<20} {qid}  스키마 오류")
                continue
            blanks = [k for k, v in [("topic", q["topic"]), ("stem", q["stem"]), ("explanation", q["explanation"]),
                                     ("answer", json.dumps(q["answer"], ensure_ascii=False)),
                                     ("choices", " ".join(q.get("choices", []))),
                                     ("rubric", json.dumps(q.get("rubric", []), ensure_ascii=False))] if PLACEHOLDER in v]
            line = f"   {x['id']:<20} {qid}  정답 {q['origin']['answer_from']:<8}"
            if has_lectures and not q["sources"] and not q["origin"].get("no_lecture_source"):
                no_source.append(qid)
                line += "  강의 근거 없음"
            if blanks:
                line += f"  채울 칸: {', '.join(blanks)}"
            else:
                line += f"  원문 유사도 {past_similarity(q, items[x['id']]):.2f}"
                if qid in states:
                    st = states[qid]
                    line += f"  {mark[st['verdict']]}"
                    if st["missing"]:
                        line += f" (남은 검증: {', '.join(st['missing'])})"
            print(line)
    if no_source:
        print(f"\n강의자료가 있는데 강의 근거(sources)가 없는 기출 {len(no_source)}개: {', '.join(no_source)}")
        print("  강의 쪽을 찾아 해설과 sources를 채운다. 범위 밖이면 origin.no_lecture_source를 true로 둔다 (references/past.md 7절).")
    if course.errors:
        print(f"\n검사 오류 {len(course.errors)}개 (xcram validate 로 본다). 검증 상태는 오류를 고친 뒤에 나온다.")
    return 0


# ── compare ─────────────────────────────────────────────────


IMAGE_EXT = (".jpg", ".jpeg", ".png", ".webp")


def render_region(course_path: Path, source: dict, page: int | None, region: list[float] | None, dpi: int = 300):
    """시험지 그 쪽(의 그 영역)을 PIL 이미지로. PDF는 원본에서 dpi로 다시 그린다 (추출한 쪽 이미지보다 선명하다).
    실패하면 (None, 이유)."""
    from PIL import Image

    if "file" not in source:
        return None, "출처에 file이 없다"
    src = course_path / source["file"]
    if not src.is_file():
        return None, f"시험지 파일이 없다: {source['file']}"
    if src.suffix.lower() in IMAGE_EXT:
        with Image.open(src) as img:
            img = img.convert("RGB")
            if region:
                w, h = img.size
                img = img.crop((round(region[0] * w), round(region[1] * h), round(region[2] * w), round(region[3] * h)))
            return img, ""
    if src.suffix.lower() != ".pdf":
        return None, f"PDF나 이미지가 아니다: {source['file']}"
    if page is None:
        return None, "쪽(page)을 모른다"
    import pymupdf

    # 추출할 때 바로 세운 쪽은 같은 각도로 돌려 그린다 (region은 바로 세운 쪽 이미지 pNNN.png 기준이다)
    turn = 0
    for group in ("exams", "solutions", "lectures"):
        index = _load(course_path / "work" / "extracted" / group / src.stem / "index.json", None)
        if isinstance(index, dict) and index.get("source") == Path(source["file"]).as_posix():
            turn = next((p.get("rotated", 0) for p in index.get("pages", []) if p.get("page") == page), 0)
            break
    with pymupdf.open(src) as doc:
        if not 1 <= page <= len(doc):
            return None, f"{source['file']}에 {page}쪽이 없다 ({len(doc)}쪽)"
        pg = doc[page - 1]
        if turn:
            pg.set_rotation((pg.rotation + turn) % 360)
        pix = pg.get_pixmap(dpi=dpi, alpha=False)
        img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
        if region:
            w, h = img.size
            img = img.crop((round(region[0] * w), round(region[1] * h), round(region[2] * w), round(region[3] * h)))
        return img, ""


def _set_of(course_path: Path, qid: str) -> str | None:
    """이 문제가 든 세트 (기출 세트 먼저). 없으면 None = workbook.json."""
    names = sorted(set_names(course_path), key=lambda n: not n.startswith("past-"))
    for name in names:
        wb = _load(set_path(course_path, name), {})
        if any(qid in sec.get("questions", []) for sec in wb.get("sections", [])):
            return name
    return None


def _side_by_side(original, typeset, out: Path, left_label: str, right_label: str) -> None:
    from PIL import Image, ImageDraw, ImageFont

    width = typeset.width
    scale = width / original.width
    original = original.resize((width, max(1, round(original.height * scale))), Image.LANCZOS)
    pad, head = 24, 34
    canvas = Image.new("RGB", (width * 2 + pad * 3, max(original.height, typeset.height) + head + pad), "white")
    canvas.paste(original.convert("RGB"), (pad, head))
    canvas.paste(typeset.convert("RGB"), (width + pad * 2, head))
    draw = ImageDraw.Draw(canvas)
    try:
        font = ImageFont.load_default(size=18)
    except TypeError:  # Pillow 10.1 이전
        font = ImageFont.load_default()
    draw.text((pad, 8), left_label, fill=(170, 0, 0), font=font)
    draw.text((width + pad * 2, 8), right_label, fill=(0, 70, 170), font=font)
    draw.line([(width + pad * 1.5, head), (width + pad * 1.5, canvas.height - pad)], fill=(200, 200, 200), width=2)
    canvas.save(out)


def cmd_compare(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="xcram past compare", description="시험지 원문과 조판한 문제를 나란히 놓은 이미지")
    ap.add_argument("course", type=Path)
    ap.add_argument("ids", nargs="*", help="문제 id (없으면 원문 대조가 남은 기출 전부)")
    opts = ap.parse_args(argv)
    course_path = opts.course.resolve()
    course = load_course(course_path)
    if course.errors:
        for e in course.errors:
            print(f"오류  {e}")
        return 1
    from PIL import Image

    from typst_env import common_args, pick_font, require_typst, resolve_style, sync_templates, typst
    from verify import verification_states

    past = {qid: q for qid, q in course.questions.items() if q["origin"]["kind"] == "past"}
    if opts.ids:
        unknown = [i for i in opts.ids if i not in past]
        if unknown:
            sys.exit(f"오류  기출 문제가 아니거나 없는 id: {', '.join(unknown)}")
        ids = opts.ids
    else:
        states = verification_states(course)
        ids = [qid for qid in sorted(past) if "transcription" in states[qid]["missing"]]
    if not ids:
        print("원문 대조가 남은 기출 문제가 없다.")
        return 0

    require_typst()
    templates = sync_templates(course_path)
    items = {x["id"]: x for x in course.evidence["items"]}
    sources = {s["id"]: s for s in course.evidence["sources"]}
    out_dir = course_path / "work" / "verify" / "compare"
    out_dir.mkdir(parents=True, exist_ok=True)
    made, problems = [], []
    for qid in ids:
        q = past[qid]
        item = items[q["origin"]["modeled_on"][0]]
        region = item.get("region")
        original, why = render_region(course_path, sources[item["source"]], item.get("page"), region, dpi=220)
        if original is None:
            problems.append(f"{qid}: {why}")
            continue
        where = f"p.{item.get('page', '-')}" + (" region" if region else " (whole page: no region)")
        set_name = _set_of(course_path, qid)
        wb = _load(set_path(course_path, set_name), {}) or course.workbook
        style = resolve_style(wb)
        font = pick_font(wb, style, course_path)
        base = common_args(course_path, font, wb.get("lang", "ko"), style, set_name)
        typeset_png = out_dir / f"{qid}-typeset.png"
        r = typst(
            course_path, "compile", *base, "--input", f"qid={qid}", "--input", "part=question", "--ppi", "220",
            "--diagnostic-format", "short", str(templates / "single.typ"), str(typeset_png),
        )
        if r.returncode != 0:
            problems.append(f"{qid}: 조판 실패 (xcram build 로 오류를 본다)\n{r.stderr.strip()}")
            continue
        with Image.open(typeset_png) as typeset:
            typeset.load()
            _side_by_side(original, typeset, out_dir / f"{qid}.png", f"ORIGINAL {item['id']}  {where}", f"TYPESET {qid}")
        typeset_png.unlink(missing_ok=True)
        made.append((qid, item["id"], past_similarity(q, item), bool(item.get("region"))))

    for qid, ref, ratio, has_region in made:
        print(f"{qid} ← {ref}  원문 유사도 {ratio:.2f}  work/verify/compare/{qid}.png" + ("" if has_region else "  (region 없음: 쪽 전체)"))
    for p in problems:
        print(f"오류  {p}")
    if made:
        print("\n왼쪽(시험지)과 오른쪽(조판)을 대조한다: 문장, 수치·기호·첨자, 보기 수와 순서, 코드 한 줄 한 줄, 그림·표.")
        print("이미지가 작아 보이면 확대해서 본다. 판정을 기록한다:")
        print("  xcram verify record <과목 폴더> <id> transcription pass|fail --note \"...\"")
    return 1 if problems else 0


# ── crop ────────────────────────────────────────────────────


def cmd_crop(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="xcram past crop", description="시험지에서 그림을 잘라 기출 문제에 단다")
    ap.add_argument("course", type=Path)
    ap.add_argument("id", help="기출 문제 id (q-XXXX)")
    ap.add_argument("--region", nargs=4, type=float, required=True, metavar=("왼", "위", "오", "아래"),
                    help="쪽 너비·높이에 대한 비율(0–1). 추출한 쪽 이미지(pNNN.png)를 보고 정한다")
    ap.add_argument("--page", type=int, help="시험지 쪽 (없으면 그 문항의 page)")
    ap.add_argument("--name", default="fig1", help="그림 id (기본 fig1). 같은 id가 있으면 파일만 바꾼다")
    ap.add_argument("--where", choices=("stem", "explanation"), default="stem")
    ap.add_argument("--width", type=float, help="단 너비 대비 비율 (0–1)")
    ap.add_argument("--dpi", type=int, default=300)
    opts = ap.parse_args(argv)
    course_path = opts.course.resolve()
    if not all(0 <= v <= 1 for v in opts.region) or opts.region[0] >= opts.region[2] or opts.region[1] >= opts.region[3]:
        sys.exit("오류  --region 은 0–1 비율로 왼 < 오, 위 < 아래")
    qpath = course_path / "questions" / f"{opts.id}.json"
    q = _load(qpath, None)
    if not isinstance(q, dict) or q.get("origin", {}).get("kind") != "past":
        sys.exit(f"오류  {opts.id}는 기출 문제가 아니거나 없다")
    ev = _load(course_path / "work" / "exam_evidence.json", {})
    item = next((x for x in ev.get("items", []) if x["id"] == q["origin"]["modeled_on"][0]), None)
    source = next((s for s in ev.get("sources", []) if item and s["id"] == item["source"]), None)
    if item is None or source is None:
        sys.exit("오류  exam_evidence.json에서 원문 문항이나 출처를 찾지 못했다")
    img, why = render_region(course_path, source, opts.page or item.get("page"), opts.region, dpi=opts.dpi)
    if img is None:
        sys.exit(f"오류  {why}")
    rel = f"assets/{opts.id}/{opts.name}.png"
    out = course_path / rel
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out)

    figs = q.setdefault("figures", [])
    fig = next((f for f in figs if f["id"] == opts.name), None)
    if fig is None:
        fig = {"id": opts.name, "kind": "crop", "file": rel, "where": opts.where, "alt": _todo("그림이 보여주는 것")}
        figs.append(fig)
        note = "그림을 더했다. alt를 채운다"
    else:
        fig.update({"kind": "crop", "file": rel})
        fig.pop("source", None)
        note = "그림 파일을 바꿨다"
    if opts.width:
        fig["width"] = opts.width
    _write(qpath, q)
    print(f"{opts.id}/{opts.name}: {rel} ({img.width}×{img.height}px, {opts.dpi}dpi) · {note}")
    print("  빌드 후 build/preview/ 에서 그림이 읽히는지 확인한다.")
    return 0


COMMANDS = {"import": cmd_import, "status": cmd_status, "crop": cmd_crop, "compare": cmd_compare}


def main(argv: list[str]) -> int:
    if not argv or argv[0] not in COMMANDS:
        print(__doc__)
        return 0 if not argv or argv[0] in ("-h", "--help") else 2
    return COMMANDS[argv[0]](argv[1:])


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
