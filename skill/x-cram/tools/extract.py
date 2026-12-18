#!/usr/bin/env python3
"""입력 자료(강의자료, 시험 자료)를 쪽 단위 글과 이미지로 뽑는다.

    xcram extract <과목 폴더>
    xcram extract <과목 폴더> --force     # 이미 뽑은 것도 다시

input/lectures, input/exams, input/solutions(교수 풀이) 아래의 파일마다 work/extracted/<분류>/<파일 이름>/ 을 만든다.
  all.txt       전체 글. "=== p.14 ===" 로 쪽을 나눈다 (훑어 읽기·검색용)
  p014.png      쪽 이미지 (그림·표·수식이 많은 쪽, 스캔본은 이걸 직접 본다)
  index.json    쪽별 글자 수, 그림 수, 글이 적은 쪽 표시

PDF는 글과 쪽 이미지를, PPTX는 글만 뽑는다 (그림까지 보려면 PDF로 내보내서 넣는다).
이미지 파일(jpg, png)은 그대로 두고 목록에만 올린다. 에이전트가 직접 본다.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

LOW_TEXT = 80  # 이보다 글자가 적은 쪽은 그림 위주로 본다
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp", ".heic"}


def extract_pdf(src: Path, out: Path, ppi: int) -> list[dict]:
    import pymupdf

    pages = []
    texts = []
    with pymupdf.open(src) as doc:
        for i, page in enumerate(doc, 1):
            text = page.get_text().strip()
            page.get_pixmap(dpi=ppi).save(out / f"p{i:03d}.png")
            n_images = len(page.get_images())
            n_drawings = len(page.get_drawings())
            pages.append({
                "page": i,
                "chars": len(text),
                "images": n_images,
                "drawings": n_drawings,
                "low_text": len(text) < LOW_TEXT,
                "image": f"p{i:03d}.png",
            })
            texts.append(f"=== p.{i} ===\n{text}\n")
    (out / "all.txt").write_text("\n".join(texts), encoding="utf-8")
    return pages


def extract_pptx(src: Path, out: Path) -> list[dict]:
    from pptx import Presentation

    pages = []
    texts = []
    for i, slide in enumerate(Presentation(str(src)).slides, 1):
        parts = []
        for shape in slide.shapes:
            if shape.has_text_frame:
                parts.append(shape.text_frame.text)
            if getattr(shape, "has_table", False) and shape.has_table:
                for row in shape.table.rows:
                    parts.append(" | ".join(cell.text for cell in row.cells))
        if slide.has_notes_slide and slide.notes_slide.notes_text_frame is not None:
            notes = slide.notes_slide.notes_text_frame.text.strip()
            if notes:
                parts.append(f"[발표자 노트] {notes}")
        text = "\n".join(p for p in parts if p.strip())
        n_pics = sum(1 for s in slide.shapes if s.shape_type == 13)
        pages.append({"page": i, "chars": len(text), "images": n_pics, "low_text": len(text) < LOW_TEXT})
        texts.append(f"=== p.{i} ===\n{text}\n")
    (out / "all.txt").write_text("\n".join(texts), encoding="utf-8")
    return pages


def main() -> int:
    ap = argparse.ArgumentParser(description="입력 자료 → 쪽 단위 글과 이미지")
    ap.add_argument("course", type=Path)
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--ppi", type=int, default=110, help="쪽 이미지 해상도 (기본 110)")
    opts = ap.parse_args()

    course = opts.course.resolve()
    found = False
    for group in ("lectures", "exams", "solutions"):
        for src in sorted((course / "input" / group).glob("*")):
            # 점으로 시작하는 파일(macOS의 ._*, .DS_Store)은 자료가 아니다
            if src.name.startswith(".") or src.name == "__MACOSX":
                continue
            if src.is_dir():
                print(f"{src.relative_to(course).as_posix()}/: 하위 폴더는 읽지 않는다. 안의 파일을 input/{group}/ 바로 아래로 옮긴다")
                continue
            if not src.is_file():
                continue
            found = True
            ext = src.suffix.lower()
            rel = src.relative_to(course).as_posix()
            if ext in IMAGE_EXT:
                print(f"{rel}: 이미지. 뽑을 글이 없으니 직접 본다")
                continue
            if ext not in (".pdf", ".pptx"):
                print(f"{rel}: 지원하지 않는 형식 ({ext}). PDF로 바꿔 넣는다")
                continue
            out = course / "work" / "extracted" / group / src.stem
            index_path = out / "index.json"
            if index_path.is_file() and not opts.force and index_path.stat().st_mtime >= src.stat().st_mtime:
                print(f"{rel}: 이미 뽑음 → {out.relative_to(course).as_posix()}/")
                continue
            out.mkdir(parents=True, exist_ok=True)
            pages = extract_pdf(src, out, opts.ppi) if ext == ".pdf" else extract_pptx(src, out)
            index_path.write_text(
                json.dumps({"source": rel, "pages": pages}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
            low = [p["page"] for p in pages if p["low_text"]]
            total = sum(p["chars"] for p in pages)
            line = f"{rel}: {len(pages)}쪽, 글자 {total}자 → {out.relative_to(course).as_posix()}/"
            if low:
                shown = ", ".join(map(str, low[:15])) + (" …" if len(low) > 15 else "")
                line += f"\n    글이 적은 쪽(이미지로 볼 것) {len(low)}개: {shown}"
            print(line)
    if not found:
        print("input/lectures, input/exams, input/solutions 에 파일이 없다.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
