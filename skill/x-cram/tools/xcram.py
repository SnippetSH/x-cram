#!/usr/bin/env python3
"""x-cram 도구 모음의 입구.

    xcram doctor                      설치 상태 점검 (typst, 글꼴, 스타일별로 쓰일 글꼴)
    xcram init <폴더> [--title 제목]   과목 폴더 뼈대 만들기
    xcram extract <과목 폴더> [--rotate 파일:쪽=각도 ...]   입력 자료 → 쪽별 글과 이미지 (스캔 쪽·방향·2단 시험지 처리)
    xcram dupes <과목 폴더>            파일끼리 같은 쪽: 합본과 낱개 파일, 같은 시험의 다른 스캔
    xcram validate <과목 폴더>         스키마·참조 검사, 시험 단서 수준, 문제집 점검
    xcram figure <과목 폴더> [id ...]  그림 생성·규칙 검사·미리보기
    xcram build <과목 폴더> [--style workbook|csat|plain] [--all-styles] [--font 글꼴|default] [--watch]   PDF는 output/ 에
    xcram build <과목 폴더> --set <이름>   다른 세트(sets/<이름>.json) 뽑기
    xcram verify status|prepare|grade|recompute|record <과목 폴더> ...
    xcram mathcheck "답" "정답" [--form expr|set|tuple|direction|equation|line]   수식 답이 같은지 (SymPy)
    xcram pool <과목 폴더>             이미 낸 문제를 토픽·각도별로 보기, 다음 회차와 다음 문제 id
    xcram similar <과목 폴더> [id ...] 서로 비슷한 문제, 시험 단서와 비슷한 문제 찾기
    xcram draw <과목 폴더> --count N [--seed S] [--avoid 세트 ...] [--scope 이름]   풀에서 뽑아 새 세트 만들기
    xcram past import|status|crop|compare <과목 폴더> ...   기출 재조판: 시험지 원문 문항 → 문제 풀, 그림 자르기, 원문 대조
    xcram styles                      고를 수 있는 문제지 스타일
    xcram fonts [과목 폴더]            글꼴 확인: 폴더에 든 글꼴 이름, 스타일별로 쓰일 글꼴

찾아보기 (x-tutor 스킬이 쓴다. 한 번 읽어 글로 남긴 쪽 카드를 색인하고, 원본은 필요한 쪽만 연다):

    xcram index <과목 폴더> [--todo] [--audit N] [--pack] [--verdict ID=판정 ...]   카드·시험 단서·문제 색인, 카드를 쓸 파일과 쪽, 카드 대조
    xcram search <과목 폴더> "질의" [--kind K] [--topic T] [--file F] [-k 8] [--scope S] [--first]   색인에서 찾기 (짧은 행). --first: 낱말이 처음 나오는 강의 쪽
    xcram card <과목 폴더> <id ...> [--part j] [--kind K ...] [--budget 줄]   카드 전체. 시험 문항·문제·요약 id도 된다. --part: 문항의 소문항 하나만. --kind: 그 종류만 연다
    xcram page <과목 폴더> <파일 또는 카드 id> [쪽 ...] [--pdf]   원본 쪽의 글과 이미지 경로 (쪽은 슬라이드에 찍힌 번호). 글이 깨진 쪽을 알린다
    xcram map <과목 폴더> [--start] [--file F] [--scope S] [--budget 줄]   과목 지도: 강의 목차, 토픽, 기출, 약점. --file: 파일 하나의 목차만
    xcram weak <과목 폴더> [add|seen|resolved ...]   약점 기록

기계가 세고 견주고 확인하는 것 (판정은 하지 않고 재료와 후보만 낸다):

    xcram scope <과목 폴더> [set 이름 파일[:쪽] ... | use 이름|all | rm 이름]   시험 범위. 정해 두면 search, map, stats, pool, draw가 그 안에서만 본다
    xcram stats <과목 폴더> [-k 20]            목차 줄마다 이어진 문항 수·연도·배점·후기 언급·약점, 한 번도 묻지 않은 곳
    xcram stats <과목 폴더> --draft-topics     토픽 지도 초안(work/topic_map.draft.json): 목차 줄마다 쪽 범위·시험 단서·강의 비중·출제 집계
    xcram repeats <과목 폴더>                  다른 시험끼리 비슷한 문항: 재출제, 수·이름만 바꾼 변형 후보
    xcram link <과목 폴더> suggest [문항 id ...] | add|rm <카드 id> <문항 id[#소문항]> ...   강의 쪽 ↔ 시험 문항: 후보 보기, 잇기, 떼기
    xcram audit <과목 폴더> [N] [--pack [카드 id ...]] [--verdict ID=판정 ...]   카드 대조: 뽑기, 카드·원본·이어진 문항을 한 번에 보기, 판정 적기
    xcram cite <과목 폴더> "답변 글이나 근거들" | --file F | -   답에 단 근거(쪽, 문항, 소문항)가 실제로 있는지
    xcram check <과목 폴더> [--all] [--strict] [--typst]   전체 점검: 카드·색인, 대조 기록, 연결, 문제·문제집, 시험 범위. 오류가 있으면 종료 코드 1
    xcram alias <과목 폴더> [add 말 말 ... | rm 말]   동의어 묶음. 검색이 질의어를 묶음의 다른 말로도 찾는다
    xcram result <과목 폴더> [add id=o|x ...]   풀이 결과 기록, 토픽별 정답률, 약점 후보
    xcram review <과목 폴더> [--exam 날짜] [ok <약점 id>]   오늘 다시 볼 약점과 시험일까지의 일정 (Leitner)
    xcram skeleton <과목 폴더> [시험 파일]      시험지 글에서 문항·소문항 경계와 배점을 끊은 뼈대
    xcram figures <과목 폴더>                  같은 그림이 다른 자료에 또 나오는 곳

"xcram"은 다음을 줄여 쓴 것이다 (SKILL은 이 스킬 폴더의 절대 경로):

    uv run --project "SKILL" "SKILL/tools/xcram.py" <명령> ...

같은 일을 하는 짧은 입구: SKILL/xcram <명령> ... (macOS, Linux, Git Bash), SKILL\\xcram.cmd <명령> ... (PowerShell, cmd)

각 명령에 --help 를 붙이면 자세한 사용법이 나온다.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import re
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from typst_env import BOLD_PAIRS, FONTS, INSTALL_HINT, SKILL, STYLE_INFO, STYLES, families_in, font_args, pick_font, run  # noqa: E402


def _font_report(course: Path | None) -> bool:
    """글꼴 폴더의 내용과 스타일별로 쓰일 글꼴을 찍는다. 문제가 없으면 True."""
    ok = True
    variants = run(["typst", "fonts", "--variants", *font_args(course)]).stdout
    weights: dict[str, set[int]] = {}
    files: dict[str, list[str]] = {}
    current = None
    for line in variants.splitlines():
        if line and not line.startswith(" "):
            current = line.strip()
        elif current and "Weight:" in line:
            # "Weight: 700" 또는 가변 글꼴의 "Weight: 300-900 (Default: 300)"
            m = re.search(r"Weight:\s*(\d+)(?:-(\d+))?", line)
            if m:
                weights.setdefault(current, set()).update(int(g) for g in m.groups() if g)
        elif current and ("/" in line or "\\" in line):
            files.setdefault(current, []).append(line.strip().lstrip("├└│ ").strip())

    def has_hangul(family: str) -> bool | None:
        try:
            from fontTools.ttLib import TTFont

            for path in files.get(family, []):
                if 0xAC00 in TTFont(path, fontNumber=0, lazy=True).getBestCmap():
                    return True
            return False if files.get(family) else None
        except Exception:
            return None

    for label, directory in (("과목 폴더 fonts/", course / "fonts" if course else None), ("스킬에 묶인 글꼴", FONTS)):
        if directory is None:
            continue
        names = families_in(directory)
        print(f"{label}  {directory}")
        if not names:
            print("    (글꼴 파일 없음)")
        for name in names:
            notes = []
            if name in BOLD_PAIRS:
                notes.append(f"굵은 글씨는 {BOLD_PAIRS[name]}로 찍힌다")
            elif name not in BOLD_PAIRS.values() and not any(w >= 600 for w in weights.get(name, ())):
                notes.append("굵은 굵기 없음 → 굵은 글씨가 보통 굵기로 찍힌다")
            if has_hangul(name) is False:
                notes.append("한글 없음 → 한글은 뒤따르는 글꼴로 찍힌다")
            print(f"    {name}" + (f"   ※ {' / '.join(notes)}" if notes else ""))

    workbook = {}
    if course and (course / "workbook.json").is_file():
        try:
            workbook = json.loads((course / "workbook.json").read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            pass
    if workbook.get("font"):
        note = "  (fonts/ 폴더를 무시하고 묶인 기본 글꼴)" if workbook["font"] == "default" else ""
        print(f'workbook.json의 font  {workbook["font"]}{note}')
    print("스타일별로 쓰일 글꼴 (왼쪽이 먼저, 없는 글자는 오른쪽 글꼴로)")
    for style in STYLES:
        try:
            print(f"    {style:<9} {pick_font(workbook, style, course).replace(',', ' → ')}")
        except SystemExit as e:
            print(f"    {style:<9} {e}")
            ok = False
    return ok


def cmd_doctor(argv: list[str]) -> int:
    print(f"스킬 폴더  {SKILL}")
    print(f"Python     {platform.python_version()} ({sys.executable})")
    if shutil.which("typst") is None:
        print("typst      없음")
        print("\n" + INSTALL_HINT)
        return 1
    version = run(["typst", "--version"]).stdout.strip()
    print(f"typst      {version}")
    ok = _font_report(None)
    if shutil.which("dot") is None:
        print("graphviz   없음 (kind: graphviz 그림을 쓸 때만 필요)")
    print("\n준비됨." if ok else "\n위 문제를 먼저 해결한다.")
    return 0 if ok else 1


def cmd_fonts(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="xcram fonts", description="글꼴 확인: 폴더에 든 글꼴 이름, 스타일별로 쓰일 글꼴")
    ap.add_argument("course", nargs="?", type=Path, help="과목 폴더 (없으면 스킬에 묶인 글꼴만 본다)")
    opts = ap.parse_args(argv)
    if shutil.which("typst") is None:
        sys.exit("오류  " + INSTALL_HINT)
    course = opts.course.resolve() if opts.course else None
    ok = _font_report(course)
    print("\n다른 글꼴을 쓰려면: 글꼴 파일을 과목 폴더의 fonts/ 에 넣거나(자동으로 쓰인다),")
    print('컴퓨터에 깔린 글꼴이면 workbook.json에 "font": "위에 보이는 꼴의 글꼴 이름"을 적는다.')
    print('이번 빌드만 바꾸려면 xcram build <과목 폴더> --font "글꼴 이름".')
    print('기본 글꼴로 돌아가려면 --font default (계속 쓰려면 workbook.json에 "font": "default").')
    return 0 if ok else 1


def cmd_styles(argv: list[str]) -> int:
    for name in STYLES:
        print(f"{name:<9} {STYLE_INFO[name]}")
    print('\nworkbook.json의 "style"에 적거나, 빌드할 때 --style 로 고른다. 스타일을 바꿔도 문제와 검증 기록은 그대로다.')
    return 0


def cmd_init(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="xcram init", description="과목 폴더 뼈대 만들기")
    ap.add_argument("folder", type=Path)
    ap.add_argument("--title", help="문제집 제목 (나중에 workbook.json에서 바꿀 수 있다)")
    opts = ap.parse_args(argv)
    course = opts.folder.resolve()
    for sub in ("input/lectures", "input/exams", "input/solutions", "work", "questions", "assets"):
        (course / sub).mkdir(parents=True, exist_ok=True)
    ignore = course / ".gitignore"
    if not ignore.exists():
        ignore.write_text("build/\noutput/\n.xcram/\nwork/extracted/\nwork/verify/\nwork/index/index.sqlite\nwork/index/manifest.json\n", encoding="utf-8")
    print(f"과목 폴더  {course}")
    print("  input/lectures/   강의자료 (PDF 권장. PPTX는 글만 읽힌다)")
    print("  input/exams/      족보, 수강 후기 화면, 메모 등 시험에 대해 아는 모든 것 (없어도 된다)")
    print("  input/solutions/  교수 풀이, 모범답안, 채점 기준 (없어도 된다. x-tutor가 풀이 방식을 맞추는 데 쓴다)")
    print("자료를 넣은 뒤: xcram extract <과목 폴더>")
    if opts.title:
        print(f"제목 '{opts.title}'은 문제를 만든 뒤 workbook.json에 적는다.")
    return 0


def _setup_output() -> None:
    """출력 인코딩을 정한다.

    - 파이프·파일로 나갈 때(에이전트가 실행할 때)는 늘 UTF-8. 한국어 Windows에서 파이썬은 파이프에 cp949로 쓰는데,
      받는 쪽은 대개 UTF-8로 읽어 "1회"가 "1ȸ"처럼 깨진다.
    - 콘솔에 바로 찍을 때는 콘솔의 인코딩을 따르되, 없는 글자(cp949의 – 등)에서 멈추지 않게 하고 한글이 없으면 UTF-8로 바꾼다.
    - XCRAM_OUTPUT_ENCODING을 주면 그것을 쓴다 (예: cp949).
    """
    forced = os.environ.get("XCRAM_OUTPUT_ENCODING")
    for stream in (sys.stdout, sys.stderr):
        try:
            if forced:
                stream.reconfigure(encoding=forced, errors="replace")
            elif not stream.isatty():
                stream.reconfigure(encoding="utf-8", errors="replace")
            else:
                "가".encode(stream.encoding)
                stream.reconfigure(errors="replace")
        except (UnicodeEncodeError, LookupError):
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass  # reconfigure가 없는 스트림


def main() -> int:
    _setup_output()
    if len(sys.argv) < 2 or sys.argv[1] in ("-h", "--help", "help"):
        print(__doc__)
        return 0
    cmd, rest = sys.argv[1], sys.argv[2:]
    if cmd == "doctor":
        return cmd_doctor(rest)
    if cmd == "styles":
        return cmd_styles(rest)
    if cmd == "fonts":
        return cmd_fonts(rest)
    if cmd == "init":
        return cmd_init(rest)
    if cmd in ("pool", "similar", "draw"):
        from pool import COMMANDS

        return COMMANDS[cmd](rest)
    if cmd in ("index", "search", "card", "page", "map", "weak", "audit"):
        from index import COMMANDS

        return COMMANDS[cmd](rest)
    if cmd in ("repeats", "stats", "link", "alias", "skeleton", "figures"):
        from insight import COMMANDS

        return COMMANDS[cmd](rest)
    if cmd == "mathcheck":
        from mathcheck import main as mathcheck_main

        return mathcheck_main(rest)
    if cmd == "dupes":
        from extract import cmd_dupes

        return cmd_dupes(rest)
    if cmd == "scope":
        from scope import main as scope_main

        return scope_main(rest)
    if cmd in ("cite", "check"):
        from checks import COMMANDS

        return COMMANDS[cmd](rest)
    if cmd in ("result", "review"):
        from review import COMMANDS

        return COMMANDS[cmd](rest)
    if cmd == "past":
        from past import main as past_main

        return past_main(rest)
    modules = {"extract": "extract", "validate": "validate", "figure": "figure", "build": "build", "verify": "verify"}
    if cmd not in modules:
        print(f"모르는 명령: {cmd}\n")
        print(__doc__)
        return 2
    module = __import__(modules[cmd])
    sys.argv = [f"xcram {cmd}", *rest]
    return module.main()


if __name__ == "__main__":
    sys.exit(main())
