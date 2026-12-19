"""Typst 실행, 템플릿 동기화, 글꼴 선택. build.py, figure.py, verify.py가 같이 쓴다.

스킬 폴더(SKILL)와 과목 폴더는 서로 다른 곳에 있다. Typst는 루트 밖의 파일을 읽지 못하므로
템플릿을 과목 폴더의 .xcram/ 에 복사해 놓고, 과목 폴더를 루트로 삼아 컴파일한다.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent
TEMPLATES = SKILL / "templates"
FONTS = SKILL / "fonts"
WORKDIR = ".xcram"  # 과목 폴더 안에서 템플릿 사본을 두는 곳

STYLES = ("workbook", "csat", "plain")
STYLE_INFO = {
    "workbook": "2단 문제집. 섹션 제목, 풀이 공간, 문제 id 표시",
    "csat": "모의고사(수능) 형식. 2단 + 가운데 세로선, 명조 계열, 배점은 발문 끝",
    "plain": "1단 나열. 제목 아래로 문제만 차례로 (대학 기출 시험지 꼴)",
}
# 그림이 들어갈 수 있는 폭(pt). 225 이하로 그리면 세 스타일 어디에나 그대로 들어간다.
FIGURE_WIDTH = {"workbook": 225, "csat": 225, "plain": 420}

FONT_PREFS = {
    "sans": ["Pretendard", "Apple SD Gothic Neo", "Noto Sans CJK KR", "Noto Sans KR", "Malgun Gothic", "NanumGothic"],
    "serif": ["조선신명조", "Noto Serif CJK KR", "Noto Serif KR", "NanumMyeongjo", "Batang", "AppleMyungjo"],
}
# 굵은 굵기가 따로 없는 묶인 글꼴 → 굵은 글씨에 대신 쓰는 글꼴 (lib.typ의 bold-pairs와 같게 둔다)
BOLD_PAIRS = {"조선신명조": "조선굵은명조"}
STYLE_FONT_KIND = {"workbook": "sans", "csat": "serif", "plain": "sans"}

INSTALL_HINT = """typst가 설치되어 있지 않다.
  macOS    brew install typst
  Windows  winget install --id Typst.Typst
  Linux    https://github.com/typst/typst/releases 에서 받아 PATH에 둔다 (또는 cargo install typst-cli)"""


def require_typst() -> None:
    if shutil.which("typst") is None:
        sys.exit("오류  " + INSTALL_HINT)


def run(cmd: list[str], **kw) -> subprocess.CompletedProcess:
    """다른 프로그램을 실행하고 출력을 UTF-8로 읽는다.
    (encoding을 안 주면 한국어 Windows는 cp949로 읽다가 typst의 출력에서 멈춘다)"""
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", **kw)


def typst(course: Path, *args: str) -> subprocess.CompletedProcess:
    return run(["typst", *args], cwd=course)


def sync_templates(course: Path) -> Path:
    """스킬의 템플릿을 과목 폴더의 .xcram/ 에 맞춰 놓는다 (내용이 다른 것만 다시 쓴다)."""
    dest = course / WORKDIR
    dest.mkdir(parents=True, exist_ok=True)
    wanted = set()
    for src in TEMPLATES.glob("*.typ"):
        wanted.add(src.name)
        target = dest / src.name
        data = src.read_bytes()
        if not target.is_file() or target.read_bytes() != data:
            target.write_bytes(data)
    for stale in dest.glob("*.typ"):
        if stale.name not in wanted:
            stale.unlink()
    _write_if_changed(dest / "evidence-labels.json", json.dumps(evidence_labels(course), ensure_ascii=False, indent=1))
    return dest


def _write_if_changed(path: Path, text: str) -> None:
    if not path.is_file() or path.read_text(encoding="utf-8") != text:
        path.write_text(text, encoding="utf-8")


def evidence_labels(course: Path) -> dict:
    """시험 문항 id → 사람이 읽는 출처 ('2022-2 중간고사 6번'), 언어별. 해설편의 "바탕:"에 id 대신 찍는다."""
    from past import short_label

    try:
        ev = json.loads((course / "work" / "exam_evidence.json").read_text(encoding="utf-8"))
        sources = {s["id"]: s for s in ev["sources"]}
        items = ev["items"]
    except (OSError, ValueError, KeyError, TypeError):
        return {"ko": {}, "en": {}}
    out: dict[str, dict[str, str]] = {"ko": {}, "en": {}}
    for lang in out:
        for item in items:
            src = sources.get(item.get("source"))
            if not src:
                continue
            if item.get("number"):
                out[lang][item["id"]] = short_label(src, str(item["number"]), lang)
            else:  # 후기에서 옮긴 문항: 번호가 없다
                head = short_label(src, "", lang).rsplit(" ", 1)[0]
                out[lang][item["id"]] = f"{head} ({'recalled' if lang == 'en' else '후기'})"
    return out


def _has_fonts(directory: Path) -> bool:
    return directory.is_dir() and any(
        p.suffix.lower() in (".ttf", ".otf", ".ttc") for p in directory.rglob("*") if p.is_file()
    )


def font_dirs(course: Path | None = None) -> list[Path]:
    """글꼴을 찾는 폴더. 과목 폴더의 fonts/ (사용자가 넣은 것)가 스킬의 fonts/ (묶인 것)보다 먼저다."""
    dirs = [course / "fonts"] if course else []
    return [d for d in dirs + [FONTS] if _has_fonts(d)]


def font_args(course: Path | None = None) -> list[str]:
    out = []
    for d in font_dirs(course):
        out += ["--font-path", str(d)]
    return out


def common_args(course: Path, font: str, lang: str = "ko", style: str = "workbook", set_name: str | None = None) -> list[str]:
    workbook = f"/sets/{set_name}.json" if set_name else "/workbook.json"
    return [
        "--root", str(course), "--input", f"font={font}", "--input", f"lang={lang}", "--input", f"style={style}",
        "--input", f"workbook={workbook}", *font_args(course),
    ]


_family_cache: dict[tuple, list[str]] = {}


def _families(*args: str) -> list[str]:
    if args not in _family_cache:
        r = run(["typst", "fonts", *args])
        _family_cache[args] = [ln.strip() for ln in r.stdout.splitlines() if ln.strip()]
    return _family_cache[args]


def families_in(directory: Path) -> list[str]:
    """그 폴더의 글꼴 파일들이 가진 글꼴 이름(family)."""
    if not _has_fonts(directory):
        return []
    embedded = set(_families("--ignore-system-fonts"))
    return [f for f in _families("--ignore-system-fonts", "--font-path", str(directory)) if f not in embedded]


def _by_kind(names: list[str], kind: str) -> str | None:
    """스타일의 계열(고딕/명조)에 맞는 것을 먼저, 없으면 다른 계열, 그것도 없으면 이름순 첫 번째."""
    prefs = FONT_PREFS[kind] + [f for k, fs in FONT_PREFS.items() if k != kind for f in fs]
    for name in prefs:
        if name in names:
            return name
    return sorted(names)[0] if names else None


def default_font(style: str = "workbook") -> str:
    """사용자가 아무것도 정하지 않았을 때의 글꼴: 스킬에 묶인 글꼴 → 시스템 글꼴."""
    kind = STYLE_FONT_KIND.get(style, "sans")
    bundled = families_in(FONTS)
    if kind == "serif":  # 명조가 묶여 있지 않으면 시스템의 명조를 찾는다
        serif = [f for f in bundled if f in FONT_PREFS["serif"]] or [f for f in _families() if f in FONT_PREFS["serif"]]
        if serif:
            return _by_kind(serif, "serif")
    name = _by_kind(bundled, kind) or _by_kind([f for f in _families() if f in sum(FONT_PREFS.values(), [])], kind)
    if name is None:
        sys.exit('오류  한글 글꼴을 찾지 못했다. 과목 폴더의 fonts/ 에 글꼴을 넣거나 workbook.json에 "font"를 적는다.')
    return name


DEFAULT_FONT = "default"  # font 자리에 이 말을 적으면 fonts/ 폴더와 workbook.json의 font를 무시하고 묶인 글꼴로 찍는다


def pick_font(workbook: dict, style: str = "workbook", course: Path | None = None, override: str | None = None) -> str:
    """문서에 쓸 글꼴 목록을 쉼표로 이어 돌려준다 (앞의 것에 없는 글자는 뒤의 것으로 찍힌다).

    고르는 순서:
      0. 빌드의 --font (override). 이번 빌드에만 쓴다
      1. workbook.json의 "font" (이름 하나 또는 배열). 없는 이름이면 멈춘다.
      2. 과목 폴더의 fonts/ 에 사용자가 넣은 글꼴
      3. 스킬에 묶인 글꼴 (스타일의 계열에 맞는 것: csat는 명조, 나머지는 고딕)
      4. 시스템 글꼴
    0, 1이 "default"이면 2를 건너뛰고 3, 4로 고른다 (사용자 글꼴에서 기본 글꼴로 돌아가기).
    1, 2로 골랐을 때는 그 글꼴에 한글이 없을 경우를 대비해 3, 4의 글꼴을 뒤에 붙인다.
    """
    kind = STYLE_FONT_KIND.get(style, "sans")
    chosen: list[str] = []
    wanted = override or workbook.get("font")
    where = "--font" if override else "workbook.json의 font"
    if wanted == DEFAULT_FONT:
        pass
    elif wanted:
        chosen = [wanted] if isinstance(wanted, str) else list(wanted)
        available = set(_families(*font_args(course)))
        missing = [f for f in chosen if f not in available]
        if missing:
            local = sorted({f for d in font_dirs(course) for f in families_in(d)})
            sys.exit(
                f"오류  {where}에 적힌 글꼴이 없다: {', '.join(missing)}\n"
                f"      fonts/ 폴더에 있는 글꼴: {', '.join(local) or '없음'}\n"
                "      이름은 파일 이름이 아니라 글꼴 이름(family)이다. `xcram fonts <과목 폴더>`로 확인한다."
            )
    elif course is not None:
        own = _by_kind(families_in(course / "fonts"), kind)
        if own:
            chosen = [own]
    fallback = [default_font(style)]
    if kind == "serif":  # 묶인 첫 명조에 없는 글자(– — 등)는 다음 명조로 찍는다
        bundled = families_in(FONTS)
        fallback += [f for f in FONT_PREFS["serif"] if f in bundled]
    return ",".join(dict.fromkeys(chosen + fallback))


def resolve_style(workbook: dict, override: str | None = None) -> str:
    style = override or workbook.get("style", "workbook")
    if style not in STYLES:
        sys.exit(f"오류  모르는 스타일 '{style}'. 고를 수 있는 것: {', '.join(STYLES)}")
    return style
