#!/usr/bin/env python3
"""입력 자료(강의자료, 시험 자료)를 쪽 단위 글과 이미지로 뽑는다.

    xcram extract <과목 폴더>
    xcram extract <과목 폴더> --force     # 이미 뽑은 것도 다시
    xcram extract <과목 폴더> --rotate 시험.pdf:1-4=90   # 1~4쪽을 원래 모습에서 시계 방향으로 90° 돌려 세운다 (기억해 둔다)
    xcram dupes <과목 폴더>               # 파일끼리 같은 쪽 (합본과 낱개 파일, 같은 시험의 다른 스캔)

input/lectures, input/exams, input/solutions(교수 풀이) 아래의 파일마다 work/extracted/<분류>/<파일 이름>/ 을 만든다.
  all.txt       전체 글. "=== p.14 ===" 로 쪽을 나눈다 (훑어 읽기·검색용)
  p014.png      쪽 이미지 (그림·표·수식이 많은 쪽, 스캔본은 이걸 직접 본다)
  pNNN-L.png, pNNN-R.png   2단 시험지(시험 자료·풀이)의 왼쪽 단과 오른쪽 단. 읽는 순서대로 보면 된다
  index.json    쪽별 글자 수, 그림 수, 글이 적은 쪽 표시, 뽑힌 글이 깨진 쪽 표시(garbled),
                쪽 지문(hash: 원본이 바뀌면 달라진 쪽만 알 수 있다), 그림 지문(figs: 같은 그림이 다른 자료에 또 나오는지),
                스캔 쪽(scanned), 읽을 수 없는 글 층(unreadable), 돌려 세운 각도(rotated, 정해 둔 것이면 turn_fixed),
                먼저 볼 쪽(orientation_check), 쪽 크기(size), 2단(columns, split),
                (파일끼리 같은 쪽은 쪽 이미지의 잉크로 견준다: xcram dupes)

스캔본 돕기 (OCR은 하지 않는다. 글이 없는 쪽은 에이전트가 이미지로 읽는다):
  - 시험 자료·풀이의 쪽 이미지는 강의자료보다 해상도를 높인다 (--exam-ppi, 기본 200)
  - 글 층이 있는 쪽은 글줄 방향으로 바로 세운다. 스캔은 스스로 돌리지 않는다 (줄 모양 짐작은 실제 스캔에서 틀렸다).
    대신 스캔이 든 파일마다 쪽 모음(pages.png)을 만들고, 다른 시험지와 가로세로가 반대인 쪽을 먼저 볼 쪽으로 표시한다.
    방향은 --rotate 파일:쪽=각도 (원래 모습에서 시계 방향 절대 각도)로 정한다
  - 2단 시험지는 단 사이의 빈 띠를 찾아 단마다 잘라 두고, 글은 왼쪽 단 → 오른쪽 단 순서로 all.txt에 적는다
  - 다 뽑은 뒤 파일끼리 같은 쪽을 알린다 (xcram dupes와 같다)

PDF는 글과 쪽 이미지를, PPTX는 글만 뽑는다 (그림까지 보려면 PDF로 내보내서 넣는다).
이미지 파일(jpg, png)은 그대로 두고 목록에만 올린다. 에이전트가 직접 본다.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from textkit import garbled, unreadable  # noqa: E402

LOW_TEXT = 80  # 이보다 글자가 적은 쪽은 그림 위주로 본다
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp", ".heic"}
PAPER_GROUPS = ("exams", "solutions")  # 시험지 꼴 자료: 해상도를 높이고 2단을 나눈다
EXAM_PPI = 200
ROTATIONS = "rotations.json"  # work/extracted/ 안: 에이전트가 정한 쪽 방향 (파일 → 쪽 → 원래 모습에서 시계 방향으로 돌린 각도)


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


# ── 스캔본 돕기: 방향, 2단, 생김새 지문 ──────────────────────


def _gray(page, dpi: int = 60):
    """쪽을 흑백 배열로 (화면에 보이는 방향 그대로). 0 = 검정."""
    import numpy as np
    import pymupdf

    pix = page.get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY)
    return np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width)


def is_scanned(page) -> bool:
    """쪽 대부분을 이미지 한 장이 덮고 있다 (스캔·사진). 글 층(OCR)이 있어도 스캔이다."""
    area = page.rect.get_area() or 1
    try:
        boxes = [info["bbox"] for info in page.get_image_info()]
    except Exception:
        return False
    import pymupdf

    return any(pymupdf.Rect(b).get_area() >= 0.6 * area for b in boxes)


def text_angle(page) -> int | None:
    """글줄의 방향 (원래 쪽 좌표에서 시계 방향 각도: 0, 90, 180, 270). 글이 거의 없으면 None."""
    weight = {0: 0, 90: 0, 180: 0, 270: 0}
    for block in page.get_text("dict").get("blocks", []):
        for line in block.get("lines", []):
            dx, dy = line["dir"]
            n = sum(len(s["text"].strip()) for s in line["spans"])
            if abs(dx) >= abs(dy):
                weight[0 if dx > 0 else 180] += n
            else:
                weight[90 if dy > 0 else 270] += n
    total = sum(weight.values())
    if total < 40:
        return None
    angle, n = max(weight.items(), key=lambda kv: kv[1])
    return angle if n >= 0.6 * total else None


def _bands(ink) -> list[tuple[int, int]]:
    """글줄(잉크가 있는 가로 띠)의 [위, 아래) 목록. 한 줄짜리 틈은 같은 줄로 본다."""
    import numpy as np

    rows = np.flatnonzero(ink.any(axis=1))
    bands: list[list[int]] = []
    for y in rows:
        if bands and y - bands[-1][1] <= 2:
            bands[-1][1] = y + 1
        else:
            bands.append([y, y + 1])
    return [(a, b) for a, b in bands]


def gutter(gray) -> float | None:
    """2단 시험지의 단 사이 빈 띠의 가운데 (쪽 너비에 대한 비율). 없으면 None.

    글줄마다 그 띠를 가로지르는지 본다. 맨 위의 머리(제목·안내문)는 가로질러도 되지만, 그 아래의 글줄은
    하나도 가로지르면 안 된다 (코드 상자의 테두리, 표, 긴 문장이 걸리면 2단이 아니다).
    가운데 세로줄(구분선)은 빈 띠로 친다. 왼쪽 단은 쪽의 왼쪽 여백에서 시작하고 오른쪽 단은 오른쪽 여백까지 가야 한다
    (한 단짜리 쪽의 코드·표 안 빈칸을 단 사이로 잘못 보지 않게)."""
    import numpy as np

    h, w = gray.shape
    ink = gray < 128
    ink[:, ink.mean(axis=0) > 0.5] = False  # 쪽을 길게 가로지르는 세로줄
    bands = _bands(ink)
    if len(bands) < 8:
        return None
    lo, hi = int(0.3 * w), int(0.7 * w)
    # 띠마다, 열마다 잉크가 있는가 (옆 한 칸까지)
    cover = np.array([ink[a:b].any(axis=0) for a, b in bands])
    cover = cover | np.roll(cover, 1, axis=1) | np.roll(cover, -1, axis=1)
    ok = np.zeros(w, dtype=bool)
    head_at = np.zeros(w, dtype=int)
    for x in range(lo, hi):
        crossing = cover[:, x]
        head = int(np.argmin(crossing)) if not crossing.all() else len(bands)
        if head < len(bands) and not crossing[head:].any():
            ok[x], head_at[x] = True, head
    best, best_span, run = None, 0, None
    for x in range(lo, hi + 1):
        if x < hi and ok[x]:
            run = x if run is None else run
            continue
        if run is not None and x - run > best_span:
            best_span, best = x - run, (run + x) // 2
        run = None
    if best is None or best_span < 0.015 * w:
        return None
    head = head_at[best]
    body = cover[head:]
    if len(body) < 6:
        return None
    cut = best
    left_rows = body[:, :cut].any(axis=1)
    right_rows = body[:, cut:].any(axis=1)
    if left_rows.sum() < 4 or right_rows.sum() < 4:
        return None
    all_x = np.flatnonzero(cover.any(axis=0))
    left_x = np.flatnonzero(body[:, :cut].any(axis=0))
    right_x = np.flatnonzero(body[:, cut:].any(axis=0)) + cut
    if left_x[0] - all_x[0] > 0.03 * w or all_x[-1] - right_x[-1] > 0.08 * w:
        return None
    return round(float(best) / w, 4)


def column_text(page, split: float) -> str | None:
    """2단 쪽의 글을 읽는 순서대로: 두 단에 걸친 머리 → 왼쪽 단 → 오른쪽 단 → 나머지.
    split은 화면에 보이는 쪽 너비에 대한 비율이고, 쪽이 돌려져 있지 않을 때만 쓴다."""
    width = page.rect.width
    x = split * width
    blocks = [b for b in page.get_text("blocks") if b[6] == 0 and b[4].strip()]
    if not blocks:
        return None
    left = [b for b in blocks if b[2] <= x + 2]
    right = [b for b in blocks if b[0] >= x - 2]
    span = [b for b in blocks if b not in left and b not in right]
    if not left or not right:
        return None
    top = min(b[1] for b in left + right)
    head = [b for b in span if b[3] <= top + 2]
    tail = [b for b in span if b not in head]
    order = sorted(head, key=lambda b: b[1]) + sorted(left, key=lambda b: (b[1], b[0])) \
        + sorted(right, key=lambda b: (b[1], b[0])) + sorted(tail, key=lambda b: b[1])
    return "\n".join(b[4].strip() for b in order)


def save_columns(pix, split: float, out: Path, stem: str) -> None:
    """쪽 이미지를 단 사이에서 잘라 왼쪽 단·오른쪽 단 이미지로 둔다 (가운데가 조금 겹치게)."""
    from PIL import Image

    mode = {1: "L", 3: "RGB"}.get(pix.n)
    if mode is None:
        return
    img = Image.frombytes(mode, (pix.width, pix.height), pix.samples)
    cut, pad = int(split * pix.width), int(0.01 * pix.width)
    img.crop((0, 0, min(pix.width, cut + pad), pix.height)).save(out / f"{stem}-L.png")
    img.crop((max(0, cut - pad), 0, pix.width, pix.height)).save(out / f"{stem}-R.png")


def load_rotations(course: Path) -> dict:
    try:
        return json.loads((course / "work" / "extracted" / ROTATIONS).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def extract_pdf(src: Path, out: Path, ppi: int, paper: bool = False, fixed: dict | None = None) -> list[dict]:
    """paper: 시험지 꼴 자료(시험·풀이)라 2단을 나눈다. fixed: 에이전트가 정한 쪽 방향 {쪽: 시계 방향 각도}."""
    import pymupdf

    pages = []
    texts = []
    fixed = {int(k): v for k, v in (fixed or {}).items()}
    for old in out.glob("p*-[LR].png"):
        old.unlink()
    with pymupdf.open(src) as doc:
        for i, page in enumerate(doc, 1):
            text = page.get_text().strip()
            scanned = is_scanned(page)
            # 바로 세우기: PDF를 열면 보이는 모습에서 시계 방향으로 몇 도 돌릴지.
            # 글 층이 있는 쪽만 글줄 방향으로 스스로 정한다. 스캔은 줄 모양으로 짐작하면 틀리므로(실제 스캔에서 정상 쪽을
            # 눕히고 틀린 방향을 확정했다) 돌리지 않고, 에이전트가 쪽 모음 이미지를 보고 --rotate로 정한다.
            suspect = False
            angle = text_angle(page)
            if i in fixed:
                turn = fixed[i] % 360
            elif angle is not None and not scanned:
                turn = (-(angle + page.rotation)) % 360
            else:
                turn = 0
                # 스캔에 붙은 OCR 글이 다른 방향을 가리키면 확인할 쪽으로만 표시한다
                suspect = scanned and angle is not None and (-(angle + page.rotation)) % 360 != 0
            if turn:
                page.set_rotation((page.rotation + turn) % 360)
            pix = page.get_pixmap(dpi=ppi)
            pix.save(out / f"p{i:03d}.png")
            gray = _gray(page)
            split = gutter(gray) if paper else None
            if split is not None:
                save_columns(pix, split, out, f"p{i:03d}")
                if page.rotation == 0 and text:
                    text = column_text(page, split) or text
            n_images = len(page.get_images())
            n_drawings = len(page.get_drawings())
            broken = garbled(text)
            useless = bool(text) and unreadable(text)
            pages.append({
                "page": i,
                "chars": len(text),
                "images": n_images,
                "drawings": n_drawings,
                "low_text": len(text) < LOW_TEXT,
                **({"garbled": broken} if broken else {}),
                **({"unreadable": True} if useless else {}),
                **({"scanned": True} if scanned else {}),
                **({"rotated": turn} if turn else {}),
                **({"turn_fixed": True} if i in fixed else {}),
                **({"orientation_check": "OCR 글의 방향이 다르다"} if suspect else {}),
                "size": [round(page.rect.width), round(page.rect.height)],
                **({"columns": 2, "split": split} if split is not None else {}),
                "image": f"p{i:03d}.png",
                "hash": hashlib.sha256(text.encode("utf-8") + bytes(pix.samples)).hexdigest()[:12],
                "figs": figure_hashes(doc, page),
            })
            texts.append(f"=== p.{i} ===\n{text}\n")
    (out / "all.txt").write_text("\n".join(texts), encoding="utf-8")
    return pages


# ── 방향 확인: 다른 시험지와 가로세로가 다른 쪽, 쪽 모음 이미지 ──

ORIENT_MAJORITY = 0.7  # 시험 자료 쪽의 이만큼이 세로(또는 가로)면 반대인 쪽을 누운 것으로 의심한다


def _paper_indexes(course: Path) -> list[Path]:
    return [p for g in PAPER_GROUPS for p in sorted((course / "work" / "extracted" / g).glob("*/index.json"))]


def page_sheet(folder: Path, pages: list[dict], flagged: set[int]) -> Path | None:
    """쪽 이미지를 작게 모은 한 장 (pages.png). 먼저 볼 쪽은 빨간 테두리. 에이전트가 이것 하나로 방향을 훑는다."""
    from PIL import Image, ImageDraw

    thumbs = []
    for p in pages:
        path = folder / p.get("image", f"p{p['page']:03d}.png")
        if not path.is_file():
            continue
        with Image.open(path) as img:
            img = img.convert("RGB")
            img.thumbnail((220, 220))
            thumbs.append((p, img.copy()))
    if not thumbs:
        return None
    cols = min(6, len(thumbs))
    cell_w, cell_h = 236, 252
    rows = (len(thumbs) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * cell_w, rows * cell_h), "white")
    draw = ImageDraw.Draw(sheet)
    for k, (p, img) in enumerate(thumbs):
        x, y = (k % cols) * cell_w + 8, (k // cols) * cell_h + 24
        sheet.paste(img, (x, y))
        mark = p["page"] in flagged
        label = f"p.{p['page']}" + (f"  turned {p['rotated']}" if p.get("rotated") else "") + ("  CHECK" if mark else "")
        draw.text((x, y - 18), label, fill=(200, 0, 0) if mark else (0, 0, 0))
        if mark:
            draw.rectangle([x - 3, y - 3, x + img.width + 2, y + img.height + 2], outline=(220, 0, 0), width=3)
    out = folder / "pages.png"
    sheet.save(out)
    return out


def review_orientation(course: Path) -> list[tuple[str, Path, list[tuple[int, str]]]]:
    """시험 자료·풀이 가운데 스캔·읽을 수 없는 쪽이 있는 파일마다 쪽 모음을 만들고, 먼저 볼 쪽을 고른다.
    먼저 볼 쪽: 대부분의 시험지와 가로세로가 반대인 쪽(시험지를 옆으로 스캔한 것), OCR 글의 방향이 다른 쪽.
    방향을 정해 둔 쪽(--rotate)은 고르지 않는다."""
    loaded = []
    for index in _paper_indexes(course):
        try:
            loaded.append((index, json.loads(index.read_text(encoding="utf-8"))))
        except (OSError, json.JSONDecodeError):
            continue
    shapes = [p["size"][0] > 1.05 * p["size"][1] for _, d in loaded for p in d.get("pages", []) if p.get("size")]
    landscape_share = sum(shapes) / len(shapes) if shapes else 0.0
    usual = None
    if len(shapes) >= 6 and landscape_share <= 1 - ORIENT_MAJORITY:
        usual = False  # 대개 세로
    elif len(shapes) >= 6 and landscape_share >= ORIENT_MAJORITY:
        usual = True
    found = []
    for index, data in loaded:
        pages = data.get("pages", [])
        flagged: list[tuple[int, str]] = []
        changed = False
        for p in pages:
            reason = p.get("orientation_check") if p.get("orientation_check") != "가로세로가 다른 시험지와 반대다" else None
            if usual is not None and p.get("size") and not p.get("turn_fixed") and (p["size"][0] > 1.05 * p["size"][1]) != usual:
                reason = "가로세로가 다른 시험지와 반대다"
            if reason != p.get("orientation_check"):
                changed = True
                if reason:
                    p["orientation_check"] = reason
                else:
                    p.pop("orientation_check", None)
            if reason:
                flagged.append((p["page"], "가로세로 반대" if reason.startswith("가로세로") else "OCR 방향"))
        if changed:
            index.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        if not (flagged or any(p.get("scanned") or p.get("unreadable") for p in pages)):
            continue
        sheet = index.parent / "pages.png"
        if changed or not sheet.is_file() or sheet.stat().st_mtime < index.stat().st_mtime:
            sheet = page_sheet(index.parent, pages, {n for n, _ in flagged}) or sheet
        found.append((data.get("source", index.parent.name), sheet, flagged))
    return found


# ── 같은 쪽 찾기 (합본과 낱개 파일, 같은 시험의 다른 스캔) ───────

INK_WIDTH = 160  # 견줄 때 쪽을 이 너비(픽셀)로 줄인다
INK_SHIFT = 6  # 스캔마다 위치가 조금씩 다르므로 이만큼까지 밀어 가며 맞춘다
INK_SAME = 0.93  # 한쪽의 인쇄 잉크가 다른 쪽에 이만큼 들어 있으면 같은 쪽
INK_CLEAN = 0.9  # 반대 방향도 이만큼이면 그대로 같은 쪽, 아니면 필기·표시가 더해진 같은 쪽
INK_OTHER = 0.6  # 반대 방향이 이보다 작으면 같은 쪽으로 보지 않는다 (한쪽에 다른 내용이 많다)


def _ink(path: Path):
    """쪽 이미지의 잉크 자리 (작게 줄인 흑백). 쪽을 가로지르는 긴 줄(틀, 단 구분선)은 뺀다:
    같은 양식의 다른 시험지가 틀만으로 닮아 보이지 않게."""
    import numpy as np
    from PIL import Image

    with Image.open(path) as img:
        img = img.convert("L")
        h = max(1, round(img.height * INK_WIDTH / img.width))
        small = np.asarray(img.resize((INK_WIDTH, h), Image.Resampling.BOX), dtype=np.uint8)
    ink = small < 215
    ink[:, ink.mean(axis=0) > 0.4] = False
    ink[ink.mean(axis=1) > 0.4, :] = False
    return ink


def _dilate(m):
    out = m.copy()
    out[1:] |= m[:-1]
    out[:-1] |= m[1:]
    out[:, 1:] |= m[:, :-1]
    out[:, :-1] |= m[:, 1:]
    return out


def _coarse(m, k: int = 4):
    """k×k 칸마다 잉크가 하나라도 있으면 칠한 작은 판 (빨리 거르기용)."""
    h, w = (m.shape[0] // k) * k, (m.shape[1] // k) * k
    return m[:h, :w].reshape(h // k, k, w // k, k).any(axis=(1, 3))


def _contained(a, b, shift: int = INK_SHIFT, min_ink: int = 30) -> float:
    """a의 잉크 가운데 b(조금 굵게)에 들어 있는 비율. 위치를 조금씩 밀어 가며 가장 큰 값."""
    import numpy as np

    h = min(a.shape[0], b.shape[0])
    a, b = a[:h], _dilate(b[:h])
    total = int(a.sum())
    if total < min_ink:
        return 0.0
    best = 0
    for dy in range(-shift, shift + 1):
        rolled = np.roll(b, dy, axis=0)
        for dx in range(-shift, shift + 1):
            best = max(best, int((a & np.roll(rolled, dx, axis=1)).sum()))
    return best / total


def _ink_kind(a, b) -> str | None:
    """두 쪽이 같은가: same(같다), marked(같은 쪽에 필기·표시가 더해졌다), None(다르다)."""
    if abs(a.shape[0] / a.shape[1] - b.shape[0] / b.shape[1]) > 0.08:
        return None  # 가로세로 비율이 다르다 (방향이 다르거나 다른 판형)
    na, nb = int(a.sum()), int(b.sum())
    if not na or not nb or min(na, nb) / max(na, nb) < 0.5:
        return None
    # 먼저 4배 줄인 판으로 거른다 (대부분의 다른 쪽이 여기서 빠진다)
    ca, cb = _coarse(a), _coarse(b)
    if max(_contained(ca, cb, 2, 5), _contained(cb, ca, 2, 5)) < 0.85:
        return None
    ab, ba = _contained(a, b), _contained(b, a)
    hi, lo = max(ab, ba), min(ab, ba)
    if hi < INK_SAME or lo < INK_OTHER:
        return None
    return "same" if lo >= INK_CLEAN else "marked"


def _page_texts(folder: Path) -> dict[int, str]:
    try:
        raw = (folder / "all.txt").read_text(encoding="utf-8")
    except OSError:
        return {}
    out = {}
    for chunk in raw.split("=== p.")[1:]:
        head, _, body = chunk.partition(" ===")
        if head.isdigit():
            # 줄 순서는 빼고 견준다 (2단으로 다시 늘어놓은 글과 원래 순서의 글이 같게)
            out[int(head)] = "".join(sorted(re.sub(r"\s+", "", line) for line in body.splitlines() if line.strip()))
    return out


def _span(pages: list[int]) -> str:
    return f"{pages[0]}" if len(pages) == 1 else f"{pages[0]}-{pages[-1]}"


def find_duplicates(course: Path) -> list[dict]:
    """다른 파일끼리 같은 쪽을 이어진 구간으로 묶는다. 한쪽이라도 시험 자료·풀이인 쌍만 본다
    (강의자료끼리는 표지·간지처럼 같은 양식의 쪽이 많아 겹쳐도 문제가 아니다).

    둘 다 읽을 수 있는 글이 있고 글이 같으면 같은 쪽이다. 아니면 쪽 이미지로 견준다: 한쪽의 인쇄 잉크가 다른 쪽에
    거의 다 들어 있으면 같은 쪽이고, 반대 방향으로는 덜 들어 있으면 필기·표시가 더해진 같은 쪽이다.
    (학생 필기가 있는 합본과 깨끗한 낱개 파일, 다시 스캔한 시험지가 이렇게 잡힌다)"""
    docs = []
    for index in sorted((course / "work" / "extracted").glob("*/*/index.json")):
        try:
            data = json.loads(index.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        texts = _page_texts(index.parent)
        pages = []
        for p in data.get("pages", []):
            text = texts.get(p["page"], "")
            readable = text if len(text) >= LOW_TEXT and not p.get("unreadable") else ""
            image = index.parent / p.get("image", f"p{p['page']:03d}.png")
            pages.append((p["page"], readable, image if p.get("image") and image.is_file() else None))
        docs.append((data.get("source", index.parent.name), pages))
    ink_cache: dict[Path, object] = {}

    def ink(path: Path):
        if path not in ink_cache:
            try:
                ink_cache[path] = _ink(path)
            except Exception:
                ink_cache[path] = None
        return ink_cache[path]

    pairs: dict[tuple[str, str], list[tuple[int, int, str]]] = {}
    for a in range(len(docs)):
        for b in range(a + 1, len(docs)):
            (name_a, pages_a), (name_b, pages_b) = docs[a], docs[b]
            if not any(f"/{g}/" in f"/{n}" for g in PAPER_GROUPS for n in (name_a, name_b)):
                continue
            for pa, ta, ia in pages_a:
                for pb, tb, ib in pages_b:
                    kind = None
                    if ta and tb and ta == tb:
                        kind = "same"
                    elif ia is not None and ib is not None:
                        ma, mb = ink(ia), ink(ib)
                        if ma is not None and mb is not None:
                            kind = _ink_kind(ma, mb)
                    if kind:
                        pairs.setdefault((name_a, name_b), []).append((pa, pb, kind))
    found = []
    counts = {name: len(pages) for name, pages in docs}
    for (name_a, name_b), matches in sorted(pairs.items()):
        matches.sort()
        runs: list[list[tuple[int, int, str]]] = []
        for pa, pb, kind in matches:
            if runs and pa == runs[-1][-1][0] + 1 and pb == runs[-1][-1][1] + 1:
                runs[-1].append((pa, pb, kind))
            else:
                runs.append([(pa, pb, kind)])
        for run in runs:
            found.append({
                "a": name_a, "a_pages": [p for p, _, _ in run], "a_total": counts[name_a],
                "b": name_b, "b_pages": [p for _, p, _ in run], "b_total": counts[name_b],
                "kind": "marked" if any(k == "marked" for _, _, k in run) else "same",
                "marked": [(pa, pb) for pa, pb, k in run if k == "marked"],
            })
    return found


DUPES_CACHE = "dupes.json"  # work/extracted/ 안: 마지막으로 찾은 겹치는 쪽 (validate가 합본의 겹친 쪽을 빼고 문항 등록을 셀 때 쓴다)


def save_duplicates(course: Path, found: list[dict]) -> None:
    path = course / "work" / "extracted" / DUPES_CACHE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(found, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def describe_duplicates(found: list[dict]) -> list[str]:
    lines = []
    for d in found:
        a, b = Path(d["a"]).name, Path(d["b"]).name
        whole_a, whole_b = len(d["a_pages"]) == d["a_total"], len(d["b_pages"]) == d["b_total"]
        note = " (필기·표시가 더해진 쪽이 있다)" if d["kind"] == "marked" else ""
        if whole_a and whole_b:
            lines.append(f"{a} = {b}: 같은 시험지다{note}")
        elif whole_a:
            lines.append(f"{a} 전체가 {b} p.{_span(d['b_pages'])}에 들어 있다 (합본){note}")
        elif whole_b:
            lines.append(f"{b} 전체가 {a} p.{_span(d['a_pages'])}에 들어 있다 (합본){note}")
        else:
            lines.append(f"{a} p.{_span(d['a_pages'])} = {b} p.{_span(d['b_pages'])}{note}")
    return lines


def cited_conflicts(found: list[dict], evidence: dict | None) -> list[str]:
    """겹치는 같은 쪽이 시험 단서에서 두 출처로 모두 쓰였는가 (같은 문항을 두 번 옮겼을 수 있다).
    합본에서 낱개 파일에 없는 쪽만 썼으면 문제가 아니다."""
    if not evidence:
        return []
    files = {s["id"]: s.get("file") for s in evidence.get("sources", [])}
    used: dict[str, dict[int, list[str]]] = {}
    for item in evidence.get("items", []):
        file, page = files.get(item.get("source")), item.get("page")
        if file and page:
            used.setdefault(file, {}).setdefault(int(page), []).append(item["id"])
    out = []
    for d in found:
        for pa, pb in zip(d["a_pages"], d["b_pages"]):
            ia, ib = used.get(d["a"], {}).get(pa), used.get(d["b"], {}).get(pb)
            if ia and ib:
                out.append(f"{Path(d['a']).name} p.{pa}의 {', '.join(ia)}와 {Path(d['b']).name} p.{pb}의 {', '.join(ib)}: "
                           "같은 쪽이 두 출처로 쓰였다. 같은 문항이면 하나만 남긴다")
    return out


DUPES_ADVICE = ("같은 시험지는 한 파일만 시험 단서의 출처로 쓴다 (낱개 파일을 쓰고 합본은 빼거나, 낱개에 없는 쪽만 합본에서 쓴다).\n"
                "  같은 문항을 두 번 옮기면 출제 횟수가 부풀고 기출이 겹친다. 강의자료에 시험지가 섞여 있으면 input/exams/로 옮긴다.")


def cmd_dupes(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="xcram dupes", description="파일끼리 같은 쪽: 합본과 낱개 파일, 같은 시험의 다른 스캔")
    ap.add_argument("course", type=Path)
    ap.add_argument("--json", action="store_true")
    opts = ap.parse_args(argv)
    found = find_duplicates(opts.course.resolve())
    save_duplicates(opts.course.resolve(), found)
    if opts.json:
        print(json.dumps(found, ensure_ascii=False, indent=2))
        return 0
    if not found:
        print("파일끼리 겹치는 쪽이 없다.")
        return 0
    for line in describe_duplicates(found):
        print(line)
    print("\n" + DUPES_ADVICE)
    return 0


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


def _pages_list(pages: list[int]) -> str:
    return ", ".join(map(str, pages[:15])) + (" …" if len(pages) > 15 else "")


def _parse_rotate(course: Path, specs: list[str]) -> dict[str, dict[int, int | None]]:
    """'시험.pdf:3=180', '시험:1-4=90', '시험:2,5=auto' → {input/exams/시험.pdf: {3: 180, …}}.
    각도는 PDF를 열면 보이는 원래 모습에서 시계 방향으로 돌릴 절대 각도다 (몇 번 돌려도 결과가 같다). auto는 None: 정한 것을 지운다."""
    files = [p for g in ("lectures", "exams", "solutions") for p in sorted((course / "input" / g).glob("*")) if p.suffix.lower() == ".pdf"]
    out: dict[str, dict[int, int | None]] = {}
    for spec in specs:
        m = re.fullmatch(r"(.+):([\d,\-]+)=(-?\d+|auto)", spec.strip())
        if not m or (m.group(3) != "auto" and int(m.group(3)) % 90):
            sys.exit(f"오류  --rotate {spec}: '파일:쪽=각도' 꼴로 적는다 (각도는 원래 모습에서 시계 방향 0·90·180·270, 또는 auto). "
                     "예: 2017-mid.pdf:1-4=90")
        name, pages, angle = m.group(1), m.group(2), None if m.group(3) == "auto" else int(m.group(3)) % 360
        hits = [f for f in files if name in (f.name, f.stem)] or [f for f in files if name.lower() in f.name.lower()]
        if len(hits) != 1:
            sys.exit(f"오류  --rotate {spec}: '{name}'에 맞는 PDF가 {'없다' if not hits else '여럿이다'}. "
                     f"있는 파일: {', '.join(f.name for f in files) or '(없음)'}")
        numbers = []
        for part in pages.split(","):
            a, _, b = part.partition("-")
            numbers += list(range(int(a), int(b or a) + 1))
        out.setdefault(hits[0].relative_to(course).as_posix(), {}).update({n: angle for n in numbers})
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="입력 자료 → 쪽 단위 글과 이미지")
    ap.add_argument("course", type=Path)
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--ppi", type=int, default=110, help="강의자료 쪽 이미지 해상도 (기본 110)")
    ap.add_argument("--exam-ppi", type=int, default=EXAM_PPI, help=f"시험 자료·풀이 쪽 이미지 해상도 (기본 {EXAM_PPI}. 수식 첨자를 읽을 수 있게)")
    ap.add_argument("--rotate", nargs="+", metavar="파일:쪽=각도",
                    help="쪽 방향을 정한다: PDF를 열면 보이는 원래 모습에서 시계 방향으로 돌릴 절대 각도 (0, 90, 180, 270). "
                         "auto는 정한 것을 지운다. 기억해 두고 다시 뽑아도 쓴다. 예: 2017-mid.pdf:1-4=90, scan:2,5=0, scan:3=auto")
    opts = ap.parse_args()

    course = opts.course.resolve()
    rotations = load_rotations(course)
    redo: set[str] = set()
    if opts.rotate:
        for rel, turns in _parse_rotate(course, opts.rotate).items():
            mine = rotations.setdefault(rel, {})
            for page, angle in turns.items():
                if angle is None:
                    mine.pop(str(page), None)
                else:
                    mine[str(page)] = angle
            if not mine:
                rotations.pop(rel)
            redo.add(rel)
        path = course / "work" / "extracted" / ROTATIONS
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(rotations, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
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
            if (index_path.is_file() and not opts.force and rel not in redo
                    and index_path.stat().st_mtime >= src.stat().st_mtime):
                print(f"{rel}: 이미 뽑음 → {out.relative_to(course).as_posix()}/")
                continue
            out.mkdir(parents=True, exist_ok=True)
            paper = group in PAPER_GROUPS
            if ext == ".pdf":
                pages = extract_pdf(src, out, opts.exam_ppi if paper else opts.ppi, paper, rotations.get(rel))
            else:
                pages = extract_pptx(src, out)
            index_path.write_text(
                json.dumps({"source": rel, "pages": pages}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
            low = [p["page"] for p in pages if p["low_text"]]
            total = sum(p["chars"] for p in pages)
            line = f"{rel}: {len(pages)}쪽, 글자 {total}자 → {out.relative_to(course).as_posix()}/"
            scanned = [p["page"] for p in pages if p.get("scanned")]
            if scanned:
                no_text = [n for n in scanned if n in low]
                line += f"\n    스캔 쪽 {len(scanned)}개: {_pages_list(scanned)}" + (
                    f"  (글 층이 없는 쪽 {_pages_list(no_text)}: 쪽 이미지를 보고 옮긴다)" if no_text else "  (글 층이 있지만 OCR 글이라 이미지와 견준다)")
                low = [n for n in low if n not in scanned]
            if low:
                line += f"\n    글이 적은 쪽(이미지로 볼 것) {len(low)}개: {_pages_list(low)}"
            junk = [p["page"] for p in pages if p.get("unreadable")]
            if junk:
                line += (f"\n    글 층을 읽을 수 없는 쪽 {len(junk)}개: {_pages_list(junk)}  (글꼴에 글자 정보가 없어 기호만 뽑힌다. "
                         "스캔처럼 쪽 이미지를 보고 옮긴다)")
            bad = [p["page"] for p in pages if p.get("garbled") and not p.get("unreadable")]
            if bad:
                line += f"\n    뽑힌 글이 깨진 쪽(수식·기호는 이미지로 볼 것) {len(bad)}개: {_pages_list(bad)}"
            turned = [p for p in pages if p.get("rotated")]
            if turned:
                line += "\n    돌려 세운 쪽: " + ", ".join(
                    f"p.{p['page']}({p['rotated']}°{', 정한 대로' if p.get('turn_fixed') else ', 글줄 방향'})" for p in turned[:15])
            cols = [p["page"] for p in pages if p.get("columns") == 2]
            if cols:
                line += f"\n    2단 쪽 {len(cols)}개: {_pages_list(cols)} → pNNN-L.png(왼쪽 단), pNNN-R.png(오른쪽 단). 글은 왼쪽 단 → 오른쪽 단 순서"
            print(line)
    if not found:
        print("input/lectures, input/exams, input/solutions 에 파일이 없다.")
        return 1
    checks = review_orientation(course)
    if checks:
        print("\n방향 확인 (스캔은 스스로 돌리지 않는다): 쪽 모음 이미지를 열어 누운 쪽·거꾸로 선 쪽을 찾는다")
        for rel, sheet, flagged in checks:
            print(f"  {rel}\n    쪽 모음  {sheet}" + (
                f"\n    먼저 볼 쪽: " + ", ".join(f"p.{n}({why})" for n, why in flagged[:12]) if flagged else ""))
        print("  고치기: xcram extract <과목 폴더> --rotate <파일>:<쪽>=<각도>  (각도는 PDF 원래 모습에서 시계 방향 0·90·180·270, 쪽은 1-4나 2,5도 된다)\n"
              "  맞게 서 있으면 =0으로 확정한다. 정한 방향은 work/extracted/rotations.json에 남는다.")
    dupes = find_duplicates(course)
    save_duplicates(course, dupes)
    if dupes:
        print("\n파일끼리 겹치는 쪽:")
        for line in describe_duplicates(dupes):
            print(f"  {line}")
        print("  " + DUPES_ADVICE)
    return 0


if __name__ == "__main__":
    sys.exit(main())
