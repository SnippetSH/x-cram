#!/usr/bin/env python3
"""그림 도구: 소스 → SVG 생성, 규칙 검사, PNG 미리보기.

    xcram figure <과목 폴더>              # 바뀐 그림만 다시 만들고 전부 검사
    xcram figure <과목 폴더> q-0003       # 그 문제의 그림만
    xcram figure <과목 폴더> --force      # 전부 다시 생성
    xcram figure --lint 그림.svg          # 파일 하나만 검사

문제 JSON의 `figures[]`가 대상이다.
  kind: svg, crop            직접 쓴 파일. 생성하지 않고 검사만 한다.
  kind: matplotlib, schemdraw, rdkit   `source`(파이썬)를 실행해 `file`을 만든다. tools/xcram_fig.py 참고.
  kind: graphviz             `source`(.dot)를 dot으로 변환한다.

미리보기는 build/figures/<문제 id>-<그림 id>.png. 에이전트가 열어 보고 겹침·잘림·내용을 확인한다.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from typst_env import FIGURE_WIDTH, SKILL, WORKDIR, common_args, pick_font, require_typst, resolve_style, sync_templates, typst  # noqa: E402
from validate import Course, load_course  # noqa: E402

SVG_NS = "{http://www.w3.org/2000/svg}"
XLINK_HREF = "{http://www.w3.org/1999/xlink}href"
GENERATED = {"matplotlib", "schemdraw", "rdkit", "graphviz"}
FORBIDDEN = {"script", "foreignObject", "animate", "animateTransform", "animateMotion", "set", "iframe", "video", "audio"}
MIN_FONT_PT = 6.0


@dataclass
class Report:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    generated: list[str] = field(default_factory=list)
    previews: list[str] = field(default_factory=list)


# ── 생성 ────────────────────────────────────────────────────


def _source_hash(course_path: Path, q: dict, fig: dict) -> str:
    h = hashlib.sha256(fig["kind"].encode())
    src = course_path / fig["source"]
    h.update(src.read_bytes() if src.is_file() else b"<missing>")
    h.update(json.dumps(q.get("params", {}), sort_keys=True).encode())
    h.update((SKILL / "tools" / "xcram_fig.py").read_bytes())
    return h.hexdigest()[:16]


def generate(course_path: Path, q: dict, fig: dict, max_width: int) -> str | None:
    """소스를 실행해 SVG를 만든다. 실패하면 오류 메시지를 돌려준다."""
    src = course_path / fig["source"]
    out = course_path / fig["file"]
    out.parent.mkdir(parents=True, exist_ok=True)
    if fig["kind"] == "graphviz":
        if shutil.which("dot") is None:
            return "graphviz가 설치되어 있지 않다 (brew install graphviz)"
        cmd = ["dot", "-Tsvg", str(src), "-o", str(out)]
        env = None
    else:
        cmd = [sys.executable, str(src)]
        env = {
            **os.environ,
            "XCRAM_OUT": str(out),
            "XCRAM_PARAMS": json.dumps(q.get("params", {})),
            "XCRAM_MAX_WIDTH": str(max_width),
            "PYTHONPATH": str(SKILL / "tools") + os.pathsep + os.environ.get("PYTHONPATH", ""),
            "MPLBACKEND": "svg",
        }
    out.unlink(missing_ok=True)
    try:
        r = subprocess.run(cmd, cwd=course_path, env=env, capture_output=True, text=True, timeout=120)
    except subprocess.TimeoutExpired:
        return "그림 스크립트가 120초 안에 끝나지 않았다"
    if r.returncode != 0:
        tail = "\n".join(r.stderr.strip().splitlines()[-6:])
        return f"그림 스크립트 실패:\n{tail}"
    if not out.is_file():
        return f"스크립트가 {fig['file']}을 만들지 않았다 (xcram_fig.save를 불렀는지 확인)"
    normalize(out)
    return None


def normalize(path: Path) -> None:
    """생성된 SVG를 조판 규칙에 맞춘다: 크기를 pt로, 글꼴을 sans-serif로."""
    s = path.read_text(encoding="utf-8")
    # 글꼴 이름을 지정하면 Typst가 한글을 엉뚱한 글꼴로 대체할 수 있다.
    s = re.sub(r"font-family:\s*[^;\"]+", "font-family: sans-serif", s)
    s = re.sub(r'font-family="[^"]*"', 'font-family="sans-serif"', s)
    m = re.search(r'viewBox="([^"]+)"', s)
    if m:
        parts = [float(x) for x in re.split(r"[ ,]+", m.group(1).strip())]
        if len(parts) == 4:
            head_end = s.index(">", s.index("<svg"))
            head = s[: head_end + 1]
            new_head = re.sub(r'\s(width|height)="[^"]*"', "", head[:-1]) + f' width="{parts[2]:g}pt" height="{parts[3]:g}pt">'
            s = new_head + s[head_end + 1 :]
    path.write_text(s, encoding="utf-8")


# ── 검사 ────────────────────────────────────────────────────


def _num(value: str | None) -> float | None:
    if value is None:
        return None
    m = re.match(r"\s*(-?\d*\.?\d+)", value)
    return float(m.group(1)) if m else None


def _style(el: ET.Element, prop: str) -> str | None:
    if el.get(prop) is not None:
        return el.get(prop)
    m = re.search(rf"(?:^|;)\s*{prop}\s*:\s*([^;]+)", el.get("style", ""))
    return m.group(1).strip() if m else None


def _inherited(el: ET.Element, parents: dict, prop: str) -> str | None:
    while el is not None:
        v = _style(el, prop)
        if v is not None:
            return v
        el = parents.get(el)
    return None


def _has_transform(el: ET.Element, parents: dict) -> bool:
    while el is not None:
        t = el.get("transform")
        if t and not re.fullmatch(r"\s*rotate\(-?0(\.0+)?\b[^)]*\)\s*", t):
            return True
        el = parents.get(el)
    return False


def _text_width(text: str, size: float) -> float:
    return sum(size * (1.0 if ord(ch) >= 0x1100 else 0.55) for ch in text)


def lint_svg(path: Path, max_width: int = 225) -> tuple[list[str], list[str]]:
    """SVG가 조판 규칙을 지키는지 본다. (오류, 주의)를 돌려준다."""
    errors: list[str] = []
    warnings: list[str] = []
    try:
        root = ET.parse(path).getroot()
    except ET.ParseError as e:
        return [f"XML 문법 오류: {e}"], []
    if root.tag != SVG_NS + "svg":
        return ["최상위 요소가 <svg xmlns=\"http://www.w3.org/2000/svg\">가 아니다"], []

    vb = [float(x) for x in re.split(r"[ ,]+", root.get("viewBox", "").strip()) if x] if root.get("viewBox") else []
    if len(vb) != 4:
        errors.append("viewBox가 없다")
        return errors, warnings
    vx, vy, vw, vh = vb

    # 크기: viewBox와 같은 숫자에 pt. 이래야 1 단위 = 1pt로 찍힌다.
    for attr, expected in (("width", vw), ("height", vh)):
        value = root.get(attr, "")
        if not value.endswith("pt") or abs((_num(value) or 0) - expected) > 0.5:
            errors.append(f'{attr}="{value}" → {attr}="{expected:g}pt"로 적는다 (viewBox와 같은 숫자에 pt)')

    parents = {child: parent for parent in root.iter() for child in parent}
    for el in root.iter():
        tag = el.tag.replace(SVG_NS, "")
        if tag in FORBIDDEN:
            errors.append(f"<{tag}>는 쓸 수 없다")
        href = el.get("href") or el.get(XLINK_HREF)
        if href and not href.startswith("#") and not href.startswith("data:"):
            errors.append(f"외부 파일 참조는 쓸 수 없다: {href[:60]}")

    scale = min(1.0, max_width / vw) if vw > 0 else 1.0
    if scale < 1.0:
        warnings.append(f"폭 {vw:g}pt가 한계 {max_width}pt를 넘어 {scale:.0%}로 줄어든다 (글자도 같이 작아진다)")

    boxes = []
    for el in root.iter(SVG_NS + "text"):
        text = "".join(el.itertext()).strip()
        if not text:
            continue
        size = _num(_inherited(el, parents, "font-size")) or 16.0
        if size * scale < MIN_FONT_PT:
            warnings.append(f'글자 "{text[:20]}"가 인쇄 시 {size * scale:.1f}pt로 너무 작다 (최소 {MIN_FONT_PT:g}pt)')
        x, y = _num(el.get("x")), _num(el.get("y"))
        if x is None or y is None or _has_transform(el, parents):
            continue  # 변환이 걸린 글자는 위치를 어림할 수 없어 건너뛴다
        width = _text_width(text, size)
        anchor = _inherited(el, parents, "text-anchor") or "start"
        x0 = x - width if anchor == "end" else x - width / 2 if anchor == "middle" else x
        box = (x0, y - 0.8 * size, x0 + width, y + 0.2 * size, text)
        if box[0] < vx - 1 or box[2] > vx + vw + 1 or box[1] < vy - 1 or box[3] > vy + vh + 1:
            warnings.append(f'글자 "{text[:20]}"가 그림 영역 밖으로 나갈 수 있다')
        boxes.append(box)

    for i, a in enumerate(boxes):
        for b in boxes[i + 1 :]:
            w = min(a[2], b[2]) - max(a[0], b[0])
            h = min(a[3], b[3]) - max(a[1], b[1])
            if w > 0 and h > 0:
                smaller = min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1]))
                if smaller > 0 and w * h / smaller > 0.15:
                    warnings.append(f'글자 "{a[4][:15]}"와 "{b[4][:15]}"가 겹칠 수 있다')
    return errors, warnings


# ── 미리보기 ────────────────────────────────────────────────


def preview(course_path: Path, svg: Path, png: Path, font: str) -> str | None:
    png.parent.mkdir(parents=True, exist_ok=True)
    r = typst(
        course_path, "compile", *common_args(course_path, font), "--input", f"path={svg.relative_to(course_path).as_posix()}",
        "--ppi", "220", "--diagnostic-format", "short", str(course_path / WORKDIR / "figure.typ"), str(png),
    )
    return None if r.returncode == 0 else r.stderr.strip()


# ── 과목 단위 처리 ──────────────────────────────────────────


def process_course(course: Course, ids: list[str] | None = None, force: bool = False, font: str | None = None, style: str | None = None) -> Report:
    """바뀐 그림을 다시 만들고, 대상 그림을 전부 검사하고, 바뀐 것의 미리보기를 만든다."""
    report = Report()
    build_dir = course.path / "build"
    state_path = build_dir / ".figures.json"
    try:
        state = json.loads(state_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        state = {}
    style = style or resolve_style(course.workbook)
    font = font or pick_font(course.workbook, style, course.path)
    max_width = FIGURE_WIDTH[style]
    sync_templates(course.path)

    for qid in sorted(course.questions):
        if ids and qid not in ids:
            continue
        q = course.questions[qid]
        for fig in q.get("figures", []):
            label = f"{qid}/{fig['id']}"
            path = course.path / fig["file"]
            png = build_dir / "figures" / f"{qid}-{fig['id']}.png"
            regenerated = False
            if fig["kind"] in GENERATED:
                if "source" not in fig:
                    report.errors.append(f"{label}: kind가 {fig['kind']}인데 source가 없다")
                    continue
                h = _source_hash(course.path, q, fig)
                if force or state.get(fig["file"]) != h or not path.is_file():
                    err = generate(course.path, q, fig, max_width)
                    if err:
                        report.errors.append(f"{label}: {err}")
                        state.pop(fig["file"], None)
                        continue
                    state[fig["file"]] = h
                    report.generated.append(label)
                    regenerated = True
            if not path.is_file():
                report.errors.append(f"{label}: 파일이 없다: {fig['file']}")
                continue
            if path.suffix.lower() == ".svg":
                errs, warns = lint_svg(path, max_width)
                report.errors += [f"{label}: {e}" for e in errs]
                report.warnings += [f"{label}: {w}" for w in warns]
                if errs:
                    continue
            if regenerated or not png.is_file() or png.stat().st_mtime < path.stat().st_mtime:
                err = preview(course.path, path, png, font)
                if err:
                    report.errors.append(f"{label}: 미리보기 실패: {err}")
                else:
                    report.previews.append(png.relative_to(course.path).as_posix())

    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
    return report


def print_report(report: Report) -> None:
    for w in report.warnings:
        print(f"주의  {w}")
    for e in report.errors:
        print(f"오류  {e}")
    if report.generated:
        print(f"다시 만든 그림 {len(report.generated)}개: {', '.join(report.generated)}")
    for p in report.previews:
        print(f"미리보기  {p}")


def main() -> int:
    ap = argparse.ArgumentParser(description="그림 생성·검사·미리보기")
    ap.add_argument("course", nargs="?", type=Path)
    ap.add_argument("ids", nargs="*", help="문제 id (없으면 전부)")
    ap.add_argument("--force", action="store_true", help="전부 다시 생성")
    ap.add_argument("--lint", type=Path, metavar="SVG", help="SVG 파일 하나만 검사")
    opts = ap.parse_args()

    if opts.lint:
        errors, warnings = lint_svg(opts.lint)
        for w in warnings:
            print(f"주의  {w}")
        for e in errors:
            print(f"오류  {e}")
        print(f"오류 {len(errors)}개, 주의 {len(warnings)}개")
        return 1 if errors else 0
    if not opts.course:
        ap.error("과목 폴더가 필요하다")

    course = load_course(opts.course.resolve())
    if course.errors:
        for e in course.errors:
            print(f"오류  {e}")
        return 1
    require_typst()
    report = process_course(course, opts.ids or None, opts.force)
    print_report(report)
    print(f"그림 오류 {len(report.errors)}개, 주의 {len(report.warnings)}개")
    return 1 if report.errors else 0


if __name__ == "__main__":
    sys.exit(main())
