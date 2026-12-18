#!/usr/bin/env python3
"""입력 자료(강의자료, 시험 자료)를 쪽 단위 글과 이미지로 뽑는다.

    xcram extract <과목 폴더>
    xcram extract <과목 폴더> --force     # 이미 뽑은 것도 다시

input/lectures, input/exams, input/solutions(교수 풀이) 아래의 파일마다 work/extracted/<분류>/<파일 이름>/ 을 만든다.
  all.txt       전체 글. "=== p.14 ===" 로 쪽을 나눈다 (훑어 읽기·검색용)
  p014.png      쪽 이미지 (그림·표·수식이 많은 쪽, 스캔본은 이걸 직접 본다)
  index.json    쪽별 글자 수, 그림 수, 글이 적은 쪽 표시, 뽑힌 글이 깨진 쪽 표시(garbled),
                쪽 지문(hash: 원본이 바뀌면 달라진 쪽만 알 수 있다), 그림 지문(figs: 같은 그림이 다른 자료에 또 나오는지)

PDF는 글과 쪽 이미지를, PPTX는 글만 뽑는다 (그림까지 보려면 PDF로 내보내서 넣는다).
이미지 파일(jpg, png)은 그대로 두고 목록에만 올린다. 에이전트가 직접 본다.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from textkit import garbled  # noqa: E402

LOW_TEXT = 80  # 이보다 글자가 적은 쪽은 그림 위주로 본다
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp", ".heic"}


FIG_MIN = 48  # 이보다 작은 그림(아이콘, 글머리 기호)은 지문을 남기지 않는다


def dhash(pix) -> str | None:
    """그림의 지각 지문 (64비트 dHash, 16진수 16자). 크기·압축이 달라도 같은 그림이면 거의 같은 값이 나온다.
    거의 한 색인 그림(빈 칸, 배경)은 None."""
    import pymupdf

    try:
        if pix.alpha:
            pix = pymupdf.Pixmap(pix, 0)  # 투명도 제거
        gray = pix if pix.colorspace and pix.colorspace.n == 1 else pymupdf.Pixmap(pymupdf.csGRAY, pix)
        small = pymupdf.Pixmap(gray, 9, 8)
    except Exception:
        return None
    px, bits = small.samples, 0
    for row in range(8):
        for col in range(8):
            bits = (bits << 1) | (px[row * 9 + col] > px[row * 9 + col + 1])
    ones = bin(bits).count("1")
    return f"{bits:016x}" if 6 <= ones <= 58 else None


def figure_hashes(doc, page) -> list[str]:
    """쪽에 든 그림들의 지문: 박힌 이미지마다 하나, 그리고 선으로 그린 그림이 있으면 그 영역 하나."""
    import pymupdf

    found = []
    for img in page.get_images(full=True):
        try:
            pix = pymupdf.Pixmap(doc, img[0])
            if pix.colorspace is not None and pix.colorspace.n > 3:
                pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
        except Exception:
            continue
        if pix.width >= FIG_MIN and pix.height >= FIG_MIN and (h := dhash(pix)) and h not in found:
            found.append(h)
    # 선·도형으로 그린 그림(회로도, 블록도): 쪽 전체를 덮는 배경과 가는 장식선을 빼고 나머지가 차지하는 영역
    area = page.rect.get_area() or 1
    box = None
    n = 0
    for d in page.get_drawings():
        r = d.get("rect")
        if r is None or r.is_empty or r.get_area() > 0.6 * area or (r.width < 3 and r.height < 3):
            continue
        box = r if box is None else box | r
        n += 1
    if box is not None and n >= 4 and box.width >= FIG_MIN and box.height >= FIG_MIN:
        try:
            h = dhash(page.get_pixmap(dpi=50, clip=box & page.rect))
        except Exception:
            h = None
        if h and "v" + h not in found:
            found.append("v" + h)  # 맨 앞의 v: 박힌 이미지가 아니라 그린 그림(vector)의 영역이다
    return found


def extract_pdf(src: Path, out: Path, ppi: int) -> list[dict]:
    import pymupdf

    pages = []
    texts = []
    with pymupdf.open(src) as doc:
        for i, page in enumerate(doc, 1):
            text = page.get_text().strip()
            pix = page.get_pixmap(dpi=ppi)
            pix.save(out / f"p{i:03d}.png")
            n_images = len(page.get_images())
            n_drawings = len(page.get_drawings())
            broken = garbled(text)
            pages.append({
                "page": i,
                "chars": len(text),
                "images": n_images,
                "drawings": n_drawings,
                "low_text": len(text) < LOW_TEXT,
                **({"garbled": broken} if broken else {}),
                "image": f"p{i:03d}.png",
                "hash": hashlib.sha256(text.encode("utf-8") + bytes(pix.samples)).hexdigest()[:12],
                "figs": figure_hashes(doc, page),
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
        broken = garbled(text)
        pages.append({"page": i, "chars": len(text), "images": n_pics, "low_text": len(text) < LOW_TEXT,
                      **({"garbled": broken} if broken else {}), "hash": hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]})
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
            bad = [p["page"] for p in pages if p.get("garbled")]
            if bad:
                shown = ", ".join(map(str, bad[:15])) + (" …" if len(bad) > 15 else "")
                line += f"\n    뽑힌 글이 깨진 쪽(수식·기호는 이미지로 볼 것) {len(bad)}개: {shown}"
            print(line)
    if not found:
        print("input/lectures, input/exams, input/solutions 에 파일이 없다.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
