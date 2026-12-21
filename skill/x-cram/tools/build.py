#!/usr/bin/env python3
"""문제 JSON → 문제집 PDF.

    xcram build <과목 폴더>                 # 한 번 빌드 (workbook.json의 style로)
    xcram build <과목 폴더> --style csat    # 이번만 다른 스타일로
    xcram build <과목 폴더> --all-styles    # 세 스타일 모두 따로 뽑기
    xcram build <과목 폴더> --set 2         # 다른 세트(sets/2.json)를 뽑는다
    xcram build <과목 폴더> --font default  # 이번만 묶인 기본 글꼴로 (fonts/ 폴더와 workbook.json의 font를 무시)
    xcram build <과목 폴더> --font "글꼴 이름"  # 이번만 그 글꼴로
    xcram build <과목 폴더> --summary       # 요약집만 (문제를 만들기 전에도 된다)
    xcram build <과목 폴더> --watch         # 빌드 후 문제편을 계속 지켜보며 갱신
    xcram build <과목 폴더> --force         # 캐시를 무시하고 모든 문제를 다시 검사

스타일: workbook(2단 문제집) / csat(모의고사 형식) / plain(1단 나열)

PDF는 모두 <과목 폴더>/output/ 에 모인다 (세트·스타일이 달라도 한 폴더).
build/ 에는 미리보기, 번호 대응표(manifest.json), 캐시 같은 작업 파일만 남는다 (세트는 build/<이름>/).

파일 이름: <과목>_<세트>_<스타일>_problems.pdf, ..._solutions.pdf, 요약집은 <과목>_summary.pdf
  과목   course_profile.json의 slug (영문 소문자·숫자·하이픈). 없으면 과목 폴더 이름이 영문이면 그것, 아니면 xcram
  세트   workbook.json → mock1 (기출만 들어 있으면 past-all), sets/2.json → mock2 (이름이 숫자인 세트는 회차),
         나머지는 세트 이름 그대로
         (past-2022-2-mid, past-all, draw1, week5-8)

순서:
  1. 스키마·참조 검사, 그림 생성·검사
  2. 내용이 바뀐 문제만 단독 컴파일 → 문법 오류를 문제 id와 필드로 짚고, 미리보기 PNG를 만든다
  3. 문제편·해설편·요약집 전체 컴파일
  4. 표시 번호 ↔ id ↔ 쪽수 대응표(build/manifest.json, 세트는 build/<이름>/manifest.json) 작성
  5. 단을 넘는 문제(다음 단으로 이었거나 코드 글자를 줄인 것)를 "넘침" 줄로 알린다
  6. 검증이 남은 문제와 탈락한 문제를 알린다. 검증이 모두 끝났으면 발문의 말투가 섞인 문제를 알린다 (tone.py)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from figure import print_report, process_course  # noqa: E402
from tone import tone_issues  # noqa: E402
from typst_env import STYLES, TEMPLATES, common_args, pick_font, require_typst, resolve_style, sync_templates, typst  # noqa: E402
from validate import content_hash, evidence_summary, load_course, markup_fields, summary_warnings  # noqa: E402
from verify import settle, verification_states  # noqa: E402

MODES = {"exam": "problems", "solutions": "solutions"}
LEGACY_PDFS = ("workbook.pdf", "solutions.pdf", "summary.pdf", "workbook-*.pdf", "solutions-*.pdf")
OUTPUT = "output"  # 과목 폴더 안에서 PDF를 모으는 곳
OUTPUTS_LOG = ".outputs.json"  # build/ 안: 빌드가 output/ 에 만든 파일 이름 (세트별). 이것만 지운다


def _slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def course_slug(course_path: Path) -> str:
    """파일 이름에 쓰는 과목 이름. course_profile.json의 slug, 없으면 영문 폴더 이름, 그것도 아니면 xcram."""
    profile = load_json(course_path / "work" / "course_profile.json", {})
    slug = _slugify(str(profile.get("slug") or ""))
    if slug:
        return slug
    if course_path.name.isascii():
        slug = _slugify(course_path.name)
    return slug or "xcram"


def set_label(course_path: Path, set_name: str | None) -> str:
    """파일 이름에 쓰는 세트 이름. 기본 세트와 이름이 숫자인 세트는 예상 문제 회차(mockN)다.
    예전 방식으로 기본 세트를 기출 모음으로 쓰는 과목(문제가 모두 기출)은 past-all."""
    if set_name:
        return f"mock{int(set_name)}" if set_name.isdigit() else set_name
    wb = load_json(course_path / "workbook.json", {})
    ids = [q for sec in wb.get("sections", []) for q in sec.get("questions", [])]
    kinds = {load_json(course_path / "questions" / f"{q}.json", {}).get("origin", {}).get("kind") for q in ids}
    return "past-all" if kinds == {"past"} else "mock1"


def pdf_name(course_path: Path, set_name: str | None, style: str, part: str) -> str:
    return f"{course_slug(course_path)}_{set_label(course_path, set_name)}_{style}_{part}.pdf"


def summary_name(course_path: Path) -> str:
    return f"{course_slug(course_path)}_summary.pdf"
PREVIEW_PPI = "160"


def failing_fields(course_path: Path, q: dict, base: list[str], templates: Path) -> list[tuple[str, str]]:
    """컴파일되지 않는 문제에서 어느 본문 필드가 틀렸는지 찾는다."""
    bad = []
    with tempfile.TemporaryDirectory() as tmp:
        for name, text in markup_fields(q):
            r = typst(
                course_path, "compile", *base, "--input", f"text={text}", "--diagnostic-format", "short",
                str(templates / "field.typ"), str(Path(tmp) / "field.pdf"),
            )
            if r.returncode != 0:
                msgs = [ln.split("error: ", 1)[1] for ln in r.stderr.splitlines() if "error: " in ln]
                bad.append((name, "; ".join(msgs) or r.stderr.strip()))
    return bad


def templates_hash() -> str:
    h = hashlib.sha256()
    for p in sorted(TEMPLATES.glob("*.typ")):
        h.update(p.name.encode())
        h.update(p.read_bytes())
    return h.hexdigest()[:16]


def load_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def output_dir(course_path: Path) -> Path:
    out = course_path / OUTPUT
    out.mkdir(parents=True, exist_ok=True)
    return out


def tidy_outputs(course_path: Path, set_key: str, made: list[str], keep_prefix: str) -> None:
    """output/ 정리. 빌드가 이 세트로 만든 적이 있는 파일 가운데 이름이 바뀐 것(과목·세트 이름이 바뀜)만 지운다.
    사용자가 output/ 에 직접 둔 파일은 기록에 없으므로 건드리지 않는다.
    같은 세트의 다른 스타일 PDF(--all-styles나 --style로 만든 것)는 둔다."""
    out = output_dir(course_path)
    log_path = course_path / "build" / OUTPUTS_LOG
    log = load_json(log_path, {})
    before = log.get(set_key, [])
    for name in before:
        if name not in made and not name.startswith(keep_prefix):
            (out / name).unlink(missing_ok=True)
    log[set_key] = sorted({n for n in before if n.startswith(keep_prefix) and (out / n).is_file()} | set(made))
    write_json(log_path, log)


def migrate_old_pdfs(course_path: Path, build_dir: Path, set_key: str) -> None:
    """예전 빌드가 build/(세트는 build/<이름>/)에 남긴 PDF를 output/ 으로 옮긴다. 같은 이름이 이미 있으면 지운다."""
    log_path = course_path / "build" / OUTPUTS_LOG
    log = load_json(log_path, {})
    moved = []
    for p in [p for pat in LEGACY_PDFS for p in build_dir.glob(pat)]:
        p.unlink(missing_ok=True)
    for p in build_dir.glob("*.pdf"):
        target = output_dir(course_path) / p.name
        if target.exists():
            p.unlink()
        else:
            p.replace(target)
        moved.append(p.name)
    if moved:
        summary = [n for n in moved if n.endswith("_summary.pdf")]
        log[set_key] = sorted(set(log.get(set_key, [])) | (set(moved) - set(summary)))
        if summary:
            log["summary"] = sorted(set(log.get("summary", [])) | set(summary))
        write_json(log_path, log)
        print(f"build/ 에 있던 PDF {len(moved)}개를 output/ 으로 옮겼다. 이제 PDF는 output/ 에만 만든다.")


def compile_books(course_path: Path, workbook: dict, lang: str, style: str, templates: Path, out_dir: Path, set_name: str | None,
                  font_override: str | None = None) -> str | None:
    """문제편과 해설편을 한 스타일로 컴파일한다. 실패하면 오류 메시지를 돌려준다."""
    font = pick_font(workbook, style, course_path, font_override)
    base = common_args(course_path, font, lang, style, set_name)
    for mode, part in MODES.items():
        out = out_dir / pdf_name(course_path, set_name, style, part)
        r = typst(course_path, "compile", *base, "--input", f"mode={mode}", str(templates / "workbook.typ"), str(out))
        if r.returncode != 0:
            return f"{out.name} 컴파일 실패 (스타일 {style})\n{r.stderr.strip()}"
        if r.stderr.strip():
            print(r.stderr.strip())
    return None


def compile_summary(course_path: Path, workbook: dict, base: list[str], templates: Path) -> tuple[bool, str | None]:
    """work/summary/*.typ 을 이름순으로 이어 붙여 요약집(<과목>_summary.pdf)을 만든다. (만들었는지, 오류)를 돌려준다."""
    topic_files = sorted(p.name for p in (course_path / "work" / "summary").glob("*.typ"))
    if not topic_files:
        return False, None
    profile = load_json(course_path / "work" / "course_profile.json", {})
    title = workbook.get("title") or profile.get("course") or course_path.name
    r = typst(
        course_path, "compile", *base, "--input", "topics=" + ",".join(topic_files), "--input", f"title={title}",
        "--diagnostic-format", "short", str(templates / "summary.typ"), str(output_dir(course_path) / summary_name(course_path)),
    )
    if r.returncode != 0:
        return False, f"{summary_name(course_path)} 컴파일 실패 (work/summary/)\n{r.stderr.strip()}"
    tidy_outputs(course_path, "summary", [summary_name(course_path)], summary_name(course_path))
    return True, None


def fit_report(fits: list[dict], number_of: dict[str, int]) -> list[str]:
    """문제편 조판이 남긴 넘침 알림(<fit>) → 알림 줄. 같은 문제의 알림은 한 줄로 묶는다.
      split  단 하나보다 긴 문제를 문단 경계에서 다음 단으로 이었다 (csat는 "(다음 단에 계속)"을 찍는다)
      block  나눌 수 없는 한 조각(문단 + 붙은 코드·표)이 그것만으로 단을 넘는다 → 실제로 넘친다
      code   코드의 가장 긴 줄이 단 폭을 넘어 글자를 줄였다. wrapped면 줄여도 넘쳐 줄을 접었다"""
    by_id: dict[str, list[str]] = {}
    serious = set()
    for f in fits:
        qid = f.get("id") or "?"
        notes = by_id.setdefault(qid, [])
        if f["kind"] == "split":
            cols = f" → {f['columns']}단에 이어 놓음" if f.get("columns") else " → 다음 단으로 이어짐"
            note = f"높이 {f['ratio']:.1f}단{cols}" if f.get("ratio") else f"단보다 길다{cols}"
        elif f["kind"] == "block":
            serious.add(qid)
            note = f"나눌 수 없는 한 덩어리가 단의 {f['ratio']:.1f}배라 넘친다"
        elif f["kind"] == "code":
            if f["wrapped"]:
                serious.add(qid)
                note = f"코드 한 줄 {f['chars']}자 (단에는 {f['fit']}자) → 글자를 줄이고도 넘쳐 줄을 접음"
            else:
                note = f"코드 한 줄 {f['chars']}자 → 글자를 {f['scale']:.2f}배로 줄임"
        else:
            continue
        if note not in notes:
            notes.append(note)
    if not by_id:
        return []
    lines = [f"  넘침 {len(by_id)}개: 단에 맞게 조판했다. 줄을 접었거나 넘친 문제는 고치기를 권한다 (references/authoring.md \"한 단에 맞추기\")"]
    for qid, notes in sorted(by_id.items(), key=lambda kv: number_of.get(kv[0], 0)):
        mark = "  ← 고치기" if qid in serious else ""
        num = number_of.get(qid)
        lines.append(f"    {qid}" + (f" ({num}번)" if num is not None else "") + ": " + " | ".join(notes) + mark)
    return lines


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="xcram build", description="문제 JSON → 문제집 PDF")
    ap.add_argument("course", type=Path, help="과목 폴더")
    ap.add_argument("--style", choices=STYLES, help="이번 빌드에만 쓸 스타일 (없으면 workbook.json의 style)")
    ap.add_argument("--all-styles", action="store_true", help="세 스타일을 모두 뽑는다 (파일 이름의 스타일 자리만 다르다)")
    ap.add_argument("--font", metavar="글꼴", help='이번 빌드에만 쓸 글꼴 이름(family). "default"면 fonts/ 폴더와 workbook.json의 font를 무시하고 묶인 기본 글꼴로')
    ap.add_argument("--set", dest="set_name", metavar="이름", help="workbook.json 대신 sets/<이름>.json을 빌드한다 (작업 파일은 build/<이름>/)")
    ap.add_argument("--summary", action="store_true", help="요약집(output/<과목>_summary.pdf)만 만든다")
    ap.add_argument("--force", action="store_true", help="캐시를 무시하고 모든 문제를 다시 검사")
    ap.add_argument("--watch", action="store_true", help="빌드 후 문제편을 지켜보며 저장할 때마다 갱신")
    opts = ap.parse_args(argv)

    require_typst()
    course_path = opts.course.resolve()
    if not course_path.is_dir():
        sys.exit(f"오류  과목 폴더가 없다: {course_path}")

    t0 = time.perf_counter()

    # 1. 검사 ────────────────────────────────────────────────
    course = load_course(course_path, opts.set_name)
    if not course.errors and course.questions:
        # 내용이 바뀐 문제에 남은 낡은 verified / flagged 표시를 먼저 걷어낸다 (status는 해시에 들어가지 않는다).
        settle(course)
        course = load_course(course_path, opts.set_name)
    for w in course.warnings + summary_warnings(course_path):
        print(f"주의  {w}")
    if course.errors:
        for e in course.errors:
            print(f"오류  {e}")
        print(f"\n검사 실패: 오류 {len(course.errors)}개. 빌드하지 않았다.")
        return 1
    if opts.summary:
        profile = load_json(course_path / "work" / "course_profile.json", {})
        lang = course.workbook.get("lang") or profile.get("output_lang", "ko")
        style = resolve_style(course.workbook, opts.style)
        font = pick_font(course.workbook, "workbook", course_path, opts.font)
        made, err = compile_summary(course_path, course.workbook, common_args(course_path, font, lang, style), sync_templates(course_path))
        if err:
            print(f"오류  {err}")
            return 1
        print(f"요약집  {output_dir(course_path) / summary_name(course_path)}" if made else "work/summary/ 에 .typ 파일이 없다.")
        return 0 if made else 1
    if not course.workbook:
        summary = evidence_summary(course)
        if summary:
            print(summary)
        from validate import set_names

        others = set_names(course_path)
        if others:
            print(f"기본 세트(workbook.json)가 없다. 다른 세트를 --set 으로 고른다: {', '.join(others)}")
        else:
            print("아직 workbook.json이 없다. 문제를 만든 뒤에 빌드한다.")
        return 1

    build_dir = course_path / "build" / opts.set_name if opts.set_name else course_path / "build"
    preview_dir = build_dir / "preview"
    preview_dir.mkdir(parents=True, exist_ok=True)
    style = resolve_style(course.workbook, opts.style)
    font = pick_font(course.workbook, style, course_path, opts.font)
    lang = course.workbook.get("lang", "ko")
    set_key = opts.set_name or "workbook"
    migrate_old_pdfs(course_path, build_dir, set_key)
    out_dir = output_dir(course_path)
    base = common_args(course_path, font, lang, style, opts.set_name)
    templates = sync_templates(course_path)

    # 1-1. 그림: 소스가 바뀐 것만 다시 만들고 규칙을 검사한다
    fig_report = process_course(course, force=opts.force, font=font, style=style)
    print_report(fig_report)
    if fig_report.errors:
        print(f"\n그림 오류 {len(fig_report.errors)}개. 문제집은 갱신하지 않았다.")
        return 1

    # 2. 바뀐 문제만 단독 컴파일 ──────────────────────────────
    state_path = build_dir / ".state.json"
    state = load_json(state_path, {})
    # 번호·글꼴·템플릿·스타일이 바뀌면 미리보기도 달라지므로 전부 다시 만든다.
    env = {"templates": templates_hash(), "font": font, "lang": lang, "style": style, "order": course.ordered_ids}
    stale_all = opts.force or state.get("env") != env
    old_hashes = {} if stale_all else state.get("questions", {})

    hashes = {qid: content_hash(course_path, q) for qid, q in course.questions.items()}
    # 미리보기 캐시는 끝말까지 본다 (검증 해시는 말투를 맞춘 것을 바뀐 것으로 치지 않지만 찍히는 글은 달라진다)
    shown = {qid: content_hash(course_path, q, raw=True) for qid, q in course.questions.items()}
    in_set = set(course.ordered_ids) if opts.set_name else set(hashes)  # 세트 빌드는 그 세트의 문제만 검사한다
    changed = [
        qid
        for qid in sorted(in_set)
        if old_hashes.get(qid) != shown[qid] or not (preview_dir / f"{qid}.png").is_file()
    ]

    def check(qid: str):
        r = typst(
            course_path, "compile", *base, "--input", f"qid={qid}", "--ppi", PREVIEW_PPI,
            "--diagnostic-format", "short", str(templates / "single.typ"), str(preview_dir / f"{qid}.png"),
        )
        return qid, r

    failed = {}
    with ThreadPoolExecutor(max_workers=os.cpu_count() or 4) as pool:
        for qid, r in pool.map(check, changed):
            if r.returncode != 0:
                failed[qid] = r.stderr.strip()
                (preview_dir / f"{qid}.png").unlink(missing_ok=True)

    for qid in set(state.get("questions", {})) - in_set:
        (preview_dir / f"{qid}.png").unlink(missing_ok=True)

    # 실패한 문제는 기록하지 않아 다음 빌드에서 다시 검사된다.
    write_json(state_path, {"env": env, "questions": {qid: shown[qid] for qid in in_set if qid not in failed}})

    if failed:
        for qid, msg in failed.items():
            print(f"\n오류  {qid}: Typst 컴파일 실패 (questions/{qid}.json)")
            fields = failing_fields(course_path, course.questions[qid], base, templates)
            for name, why in fields:
                print(f"      {name}: {why}")
            if not fields:  # 본문 마크업이 아닌 곳(그림 등)에서 난 오류
                for line in msg.splitlines():
                    print(f"      {line}")
        print(f"\n문제 {len(failed)}개가 컴파일되지 않는다. 문제집은 갱신하지 않았다.")
        return 1

    # 3. 전체 컴파일 ─────────────────────────────────────────
    err = compile_books(course_path, course.workbook, lang, style, templates, out_dir, opts.set_name, opts.font)
    if err:
        print(f"오류  {err}")
        return 1
    outputs = [pdf_name(course_path, opts.set_name, style, part) for part in MODES.values()]
    if opts.all_styles:
        for s in STYLES:
            if s == style:
                continue
            err = compile_books(course_path, course.workbook, lang, s, templates, out_dir, opts.set_name, opts.font)
            if err:
                print(f"오류  {err}")
                return 1
            outputs += [pdf_name(course_path, opts.set_name, s, part) for part in MODES.values()]
    # 과목·세트 이름이 바뀌기 전 이름으로 빌드가 남긴 PDF는 지운다 (같은 세트의 다른 스타일 PDF는 둔다).
    tidy_outputs(course_path, set_key, list(outputs), f"{course_slug(course_path)}_{set_label(course_path, opts.set_name)}_")

    # 요약집: work/summary/*.typ 이 있으면 이름순으로 이어 붙인다.
    if not opts.set_name:  # 요약집은 과목에 하나다. 기본 빌드에서만 만든다
        made, err = compile_summary(course_path, course.workbook, base, templates)
        if err:
            print(f"오류  {err}")
            return 1
        if made:
            outputs.append(summary_name(course_path))

    # 4. 번호 ↔ id ↔ 쪽수 ────────────────────────────────────
    def positions(mode: str, label: str = "q") -> list[dict]:
        r = typst(
            course_path, "eval", *base, "--input", f"mode={mode}", "--in", str(templates / "workbook.typ"),
            f"query(<{label}>).map(m => m.value)",
        )
        if r.returncode != 0:
            sys.exit(f"오류  대응표 추출 실패\n{r.stderr}")
        return json.loads(r.stdout)

    sol_pages = {m["id"]: m["page"] for m in positions("solutions")}
    manifest = {
        "title": course.workbook["title"],
        "set": opts.set_name or "workbook",
        "built_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "style": style,
        "lang": lang,
        "font": font,
        "files": {part: f"{OUTPUT}/{pdf_name(course_path, opts.set_name, style, part)}" for part in MODES.values()},
        "questions": [
            {
                "number": m["number"],
                "id": m["id"],
                "section": m["section"],
                "type": course.questions[m["id"]]["type"],
                "status": course.questions[m["id"]]["status"],
                "origin": course.questions[m["id"]]["origin"]["kind"],
                "round": None if course.questions[m["id"]]["origin"]["kind"] == "past" else course.questions[m["id"]].get("round", 1),
                "past": course.questions[m["id"]]["origin"].get("label"),
                "page": m["page"],
                "solution_page": sol_pages.get(m["id"]),
                "hash": hashes[m["id"]],
            }
            for m in positions("exam")
        ],
    }
    write_json(build_dir / "manifest.json", manifest)

    # 5. 검증 상태 ───────────────────────────────────────────
    states = verification_states(course, hashes)
    unverified = [qid for qid in course.ordered_ids if states[qid]["verdict"] == "pending"]
    flagged = [qid for qid in course.ordered_ids if states[qid]["verdict"] == "flagged"]

    elapsed = time.perf_counter() - t0
    print(f"빌드 완료 ({elapsed:.2f}초) · 문제 {len(manifest['questions'])}개 · 스타일 {style} · 언어 {lang} · 글꼴 {font}")
    print(f"  다시 검사한 문제 {len(changed)}개" + (f": {', '.join(changed)}" if changed else ""))
    print(f"  PDF  {out_dir}{os.sep}")
    print("    " + " · ".join(outputs))
    print(f"  작업 파일  {build_dir}{os.sep}  (manifest.json · preview/)")
    if unverified:
        print(f"  검증 필요 {len(unverified)}개: {', '.join(unverified)}")
    if flagged:
        past_flagged = [qid for qid in flagged if course.questions[qid]["origin"]["kind"] == "past"]
        made_flagged = [qid for qid in flagged if qid not in past_flagged]
        if made_flagged:
            print(f"  검증 탈락 {len(made_flagged)}개: {', '.join(made_flagged)}")
        if past_flagged:
            print(f"  기출 검토 필요 {len(past_flagged)}개: {', '.join(past_flagged)}  (references/past.md 5절)")
    for line in fit_report(positions("exam", "fit"), number_of={m["id"]: m["number"] for m in manifest["questions"]}):
        print(line)
    # 말투는 검증이 모두 끝난 뒤 마지막 빌드에서 맞춘다. 끝말만 고치면 검증 기록이 남는다 (references/authoring.md)
    if lang == "ko" and not unverified and not flagged:
        tone = {qid: tone_issues(course.questions[qid]) for qid in course.ordered_ids}
        tone = {qid: bad for qid, bad in tone.items() if bad}
        if tone:
            print(f"  말투 {len(tone)}개: 지시는 ~시오, 상황 설명은 ~이다로. 지시면 끝말만 고치고 다시 빌드한다 (검증은 남는다). 상황 설명이면 그대로 둔다")
            for qid, bad in tone.items():
                print(f"    {qid}: " + " | ".join(bad))

    if opts.watch:
        problems = pdf_name(course_path, opts.set_name, style, "problems")
        print(f"\n문제편을 지켜보는 중. 문제 JSON을 저장하면 {problems}가 갱신된다. (Ctrl+C로 종료)")
        os.chdir(course_path)
        os.execvp("typst", ["typst", "watch", *base, "--input", "mode=exam", str(templates / "workbook.typ"), str(out_dir / problems)])
    return 0


if __name__ == "__main__":
    sys.exit(main())
