#!/usr/bin/env python3
"""색인: 한 번 읽어 글로 남긴 쪽 카드와 시험 단서·문제를 찾아보는 도구. x-tutor 스킬이 쓴다.

    xcram index  <과목 폴더> [--force]            카드·시험 단서·문제·요약을 색인하고 과목 지도를 다시 만든다
    xcram index  <과목 폴더> --todo [--file F]    카드를 써야 할 파일과 쪽 (에이전트가 쓸 차례)
    xcram index  <과목 폴더> --audit N [--pack]   카드 N장(수치를 글에서 확인 못 한 카드부터): 다른 에이전트가 원본과 대조한다. --pack: 묶음으로 찍는다
    xcram index  <과목 폴더> --verdict ID=판정[:메모] …   대조 결과를 work/index/audit.json에 적는다 (ok | flaw | wrong)
    xcram audit  <과목 폴더> [N] [--pack [id …]] [--verdict …]   위 셋을 한 명령으로
    xcram search <과목 폴더> "질의" [--kind K …] [--topic T] [--file F] [-k 8] [--scope S] [--first]
    xcram card   <과목 폴더> <id …> [--part j] [--kind K …] [--budget 줄]   카드 전체 (L1). 시험 문항·문제·요약의 id도 된다. --part: 소문항 하나만. --kind: 그 종류만 연다
    xcram page   <과목 폴더> <파일 또는 카드 id> [쪽 …]   원본 글과 쪽 이미지 경로 (L2). 쪽은 슬라이드에 찍힌 번호 (--pdf: PDF의 쪽)
    xcram map    <과목 폴더> [--start] [--scope S] [--budget 줄]   과목 지도 (L0). --start: 풀이 스타일·설정·최근 대화 메모까지
    xcram map    <과목 폴더> --file F             파일 하나의 목차와 그 내용을 물은 시험 단서만
    xcram weak   <과목 폴더> [add|seen|resolved …]   약점 기록 보기, 더하기(--card: 그 내용을 다루는 강의 쪽), 횟수 늘리기, 고쳐짐

색인할 때 도구가 스스로 보는 것: 증분 슬라이드(앞 쪽의 글이 다음 쪽에 그대로 든 쪽)를 묶어 카드를 쓸 쪽에서 빼고, 뽑힌 글이 깨진 쪽을 표시하고,
다른 시험끼리 비슷한 문항을 이어 두고, 쪽마다 지문을 남겨 원본이 바뀌면 달라진 쪽만 알린다. 시험 범위(xcram scope)가 정해져 있으면 그 안에서만 본다.

세 층으로 나눠 읽는다.
  L0 과목 지도   work/course_map.md               대화를 시작할 때 한 번
  L1 쪽 카드     work/index/cards/<분류>/<파일>.json  검색해서 몇 장만 (에이전트가 쓴다. references/cards.md)
  L2 원본        work/extracted/…/all.txt, pNNN.png  정확한 수식·문장·그림이 필요할 때만

색인(work/index/index.sqlite)은 지워도 다시 만들어진다. 카드는 에이전트가 원본을 읽고 쓴 것이므로 지우지 않는다.

쪽 번호: 화면에 찍는 쪽은 슬라이드에 찍힌 번호(카드의 printed)다. PDF의 쪽과 다르면 "(PDF N쪽)"을 붙인다.
카드 id의 #pN과 쪽 이미지 pNNN.png의 N은 언제나 PDF의 쪽이다.
"""

from __future__ import annotations

import argparse
import datetime
import fnmatch
import hashlib
import json
import math
import random
import re
import sqlite3
import sys
import unicodedata
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jsonschema import Draft202012Validator  # noqa: E402
from scope import Scope, hidden_ids, load_scope, notice as scope_notice  # noqa: E402
from textkit import close, find_repeats, garbled, hint, overlay_groups, part_marks  # noqa: E402
from validate import PLACEHOLDER, SCHEMA_DIR, load_course  # noqa: E402

CARD_GROUPS = {"lectures": "lecture", "solutions": "solution"}  # 카드를 쓰는 분류 → 색인의 kind
PAGE_GROUPS = ("lectures", "exams", "solutions")  # 원본 쪽을 열 수 있는 분류
KINDS = ("lecture", "solution", "exam", "hint", "question", "summary")
KIND_KO = {"lecture": "강의", "solution": "풀이", "exam": "기출", "hint": "후기", "question": "문제", "summary": "요약"}
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp", ".heic"}
DOC_EXT = {".pdf", ".pptx"}
LOW_TEXT = 80

FIELDS = ("title", "keywords", "facts", "summary", "figure", "body")
WEIGHTS = (10.0, 6.0, 4.0, 2.0, 1.0, 1.0)  # 필드 가중치: title > keywords > facts > summary > figure, body
K1 = 1.2
SCHEMA_VERSION = 3
MAX_PAGES = 3  # 질문 하나에 여는 원본 쪽 수의 기준
VERDICTS = {"ok": "맞음", "flaw": "흠", "wrong": "틀림"}
REPEAT_KO = {"same": "거의 같음", "variant": "수·이름만 다름", "similar": "비슷함", "recalled": "후기와 겹침"}

# 조사: 질의어 끝에 붙어 있으면 뗀 꼴로도 찾는다 ("주소를" → "주소")
PARTICLES = ("으로", "에서", "에게", "이란", "이라는", "란", "은", "는", "이", "가", "을", "를", "의", "에", "와", "과", "도", "로", "만")

# 화면 인코딩(cp949 등)에 없는 글자를 물음표 대신 비슷한 글자로 찍는다
ASCII_LOOKALIKE = {"–": "-", "—": "-", "−": "-", "‑": "-", "‒": "-", "’": "'", "‘": "'", "“": '"', "”": '"',
                   "•": "*", "⇒": "=>", "⟶": "->", "⟵": "<-", "⟷": "<->", "≔": ":=", "\u00a0": " ", "\u200b": "",
                   "⊕": " XOR ", "≈": "~=", "¬": "NOT ", "✓": "(v)", "✗": "(x)", "⌈": "ceil(", "⌉": ")", "⌊": "floor(", "⌋": ")"}


_budget = {"limit": 0, "used": 0, "dropped": 0}


def set_budget(lines: int | None) -> None:
    """출력 줄 수의 상한. 넘는 줄은 찍지 않고 세어 두었다가 budget_note()가 알린다. 0이나 None이면 상한 없음."""
    _budget.update(limit=max(lines or 0, 0), used=0, dropped=0)


def budget_note() -> None:
    if _budget["dropped"]:
        print(f"… 외 {_budget['dropped']}줄 생략 (--budget {_budget['limit']}). 전부 보려면 --budget 0, 좁히려면 --file, --part, -k")
    _budget.update(dropped=0, used=0)


def out(text: str = "") -> None:
    if _budget["limit"]:
        n = text.count("\n") + 1
        if _budget["used"] + n > _budget["limit"]:
            keep = _budget["limit"] - _budget["used"]
            _budget["dropped"] += n - max(keep, 0)
            if keep <= 0:
                return
            text = "\n".join(text.split("\n")[:keep])
            n = keep
        _budget["used"] += n
    enc = (sys.stdout.encoding or "utf-8").lower().replace("-", "").replace("_", "")
    if enc != "utf8":
        chars = []
        for ch in text:
            try:
                ch.encode(sys.stdout.encoding)
                chars.append(ch)
            except UnicodeEncodeError:
                alt = ASCII_LOOKALIKE.get(ch)
                if alt is None:
                    alt = unicodedata.normalize("NFKD", ch).encode("ascii", "ignore").decode()
                if not alt:
                    # 물음표로 뭉개지 않고 무슨 글자였는지 남긴다
                    alt = f"[{unicodedata.name(ch, f'U+{ord(ch):04X}').lower()}]"
                chars.append(alt)
        text = "".join(chars)
    print(text)


def note(text: str) -> None:
    """결과가 아닌 안내는 stderr로 (--json 출력을 더럽히지 않게)."""
    print(text, file=sys.stderr)


def _load(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def file_hash(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()[:16]


def ranges(pages) -> str:
    """[21, 22, 23, 30] → '21-23, 30'"""
    pages = sorted(set(pages))
    spans, start = [], None
    for i, p in enumerate(pages):
        if start is None:
            start = p
        if i + 1 == len(pages) or pages[i + 1] != p + 1:
            spans.append(str(start) if start == p else f"{start}-{p}")
            start = None
    return ", ".join(spans)


def one_line(text: str, n: int = 100) -> str:
    s = " ".join(str(text).split())
    return s if len(s) <= n else s[: n - 1] + "…"


def split_ref(ref: str) -> tuple[str, str]:
    """시험 단서 참조를 (id, 소문항)으로 나눈다. '2022-2-mid-8#b' → ('2022-2-mid-8', 'b'). 소문항이 없으면 ''."""
    base, _, part = ref.partition("#")
    return base, part.strip()


def group_refs(refs) -> dict[str, list[str]]:
    """참조들을 id별로 묶는다: {'2022-2-mid-8': ['b', 'e'], '2022-2-mid-3': []}"""
    grouped: dict[str, list[str]] = {}
    for ref in refs:
        base, part = split_ref(ref)
        parts = grouped.setdefault(base, [])
        if part and part not in parts:
            parts.append(part)
    return grouped


def show_refs(refs, short: bool = False) -> str:
    """'2022-2-mid-8 (소문항 b, e), 2022-2-mid-3'. short면 '2022-2-mid-8(b, e)'."""
    return ", ".join(base + ((f"({', '.join(parts)})" if short else f" (소문항 {', '.join(parts)})") if parts else "")
                     for base, parts in group_refs(refs).items())


class PageLabels:
    """PDF의 쪽 ↔ 슬라이드에 찍힌 쪽 번호. 카드의 printed로 안다 (없으면 PDF 쪽과 같다).
    카드가 없는 쪽(표지·간지)은 바로 앞 카드의 차이를 따른다."""

    def __init__(self, cards=()):
        self.exact: dict[int, str] = {}
        ints = set()
        for card in cards:
            if not isinstance(card, dict) or not isinstance(card.get("page"), int):
                continue
            label = str(card.get("printed", card["page"])).strip() or str(card["page"])
            self.exact.setdefault(card["page"], label)
            if label.isdigit():
                ints.add((card["page"], int(label)))
        self.ints = sorted(ints)

    def label(self, page: int) -> str:
        if page in self.exact:
            return self.exact[page]
        before = [x for x in self.ints if x[0] < page]
        ref = before[-1] if before else self.ints[0] if self.ints else None
        return str(max(1, page + ref[1] - ref[0])) if ref else str(page)

    def pdf_pages(self, label: str) -> list[int]:
        """찍힌 번호가 가리키는 PDF 쪽들 (같은 번호가 여러 쪽에 찍혀 있으면 여럿)."""
        hits = sorted(p for p, l in self.exact.items() if l == label)
        if hits or not label.isdigit():
            return hits
        n = int(label)
        before = [x for x in self.ints if x[1] < n]
        ref = before[-1] if before else self.ints[0] if self.ints else None
        return [max(1, n - (ref[1] - ref[0]))] if ref else [n]

    def where(self, page: int | None) -> str:
        """'p.43 (PDF 42쪽)' 또는 'p.43'"""
        if not page:
            return ""
        label = self.label(page)
        return f"p.{label}" + (f" (PDF {page}쪽)" if label != str(page) else "")

    def span(self, pages) -> str:
        """쪽들을 찍힌 번호의 범위로: PDF 39-43쪽 → '40-44'. PDF에서 이어진 쪽들은 첫 번호-끝 번호로 적는다."""
        pages = sorted(set(pages))
        runs: list[list[int]] = []
        for p in pages:
            if runs and p == runs[-1][-1] + 1:
                runs[-1].append(p)
            else:
                runs.append([p])
        spans = []
        for run in runs:
            a, b = self.label(run[0]), self.label(run[-1])
            spans.append(a if a == b else f"{a}-{b}")
        return ", ".join(dict.fromkeys(spans))


def labels_by_stem(course: Path) -> dict[str, PageLabels]:
    """파일 이름(확장자 없이) → 쪽 번호 대응. 카드 파일만 읽는다 (색인을 만들지 않는다)."""
    found = {}
    for path in sorted((course / "work" / "index" / "cards" / "lectures").glob("*.json")):
        data = _load(path, {})
        cards = data.get("cards", []) if isinstance(data, dict) else []
        found[path.stem] = PageLabels([c for c in cards if isinstance(c, dict)])
    return found


# 사실(facts)의 기계 검사: 카드에 적힌 수치·주소가 그 쪽에서 뽑은 글에 실제로 있는지 본다.
# 에이전트의 판정에 기대지 않는다. 그림 안에만 있는 값은 글에 없으므로 "글로는 확인 못 함"으로 남는다.
_FACT_TOKEN = re.compile(r"0x[0-9a-f_]+|0b[01_]+|(?<![a-z0-9._])\d+\.\d+"
                         r"|(?<![a-z0-9._,])\d{1,3}(?:,\d{3})+(?![a-z,\d])|(?<![a-z0-9._])\d[\d_]*\d(?![a-z])")


def _squash(text: str) -> str:
    """견주기 좋게: 전각·위첨자를 풀고, 소문자로, 숫자 사이의 자릿수 구분(쉼표·밑줄)과 모든 공백을 없앤다."""
    text = unicodedata.normalize("NFKC", text).lower()
    text = re.sub(r"(?<=[0-9a-f])[,_](?=[0-9a-f])", "", text)
    return re.sub(r"\s+", "", text)


# 진법 아래첨자: 53_10, (0.7)_10, 1101_{2}, 45.75₁₀. 뽑힌 글에는 아래첨자가 떨어져 있거나 빠져 있으므로 수와 떼어 놓는다
_RADIX_SUB = re.compile(r"(?<=[0-9a-f)])_\{?(?:2|8|10|16)\}?(?![0-9a-z])|[₀-₉]+")


def fact_tokens(fact: str) -> list[str]:
    """사실 한 줄에서 견줄 토막: 16진수·2진수, 소수, 두 자리 넘는 수. 한 자리 수와 이름에 붙은 숫자(R13, REV16)는 뺀다.
    진법 아래첨자(53_10의 10)는 수에 붙이지 않는다. 0과 1뿐인 네 자리 이하(상태 코드 01, 진리표 칸 110)는 어느 쪽에나 흔해 견주지 않는다."""
    found = []
    fact = _RADIX_SUB.sub(" ", fact)
    for m in _FACT_TOKEN.finditer(unicodedata.normalize("NFKC", fact).lower()):
        token = re.sub(r"[,_]", "", m.group(0))
        if re.fullmatch(r"[01]{1,4}", token):
            continue
        if token not in found:
            found.append(token)
    return found


def unverified_facts(card: dict, page_text: str) -> tuple[int, list[str]]:
    """(견준 토막 수, 그 쪽의 글에서 찾지 못한 토막들)"""
    text = _squash(page_text)
    tokens = list(dict.fromkeys(t for fact in card.get("facts", []) for t in fact_tokens(fact)))
    return len(tokens), [t for t in tokens if t not in text]


LINK_FIELDS = ("evidence", "solves", "topics")  # 원본과 견주는 내용이 아니라 다른 것과 잇는 칸


def card_digest(card: dict, links: bool = False) -> str:
    """카드 한 장의 지문. 대조한 뒤 카드가 바뀌었는지 안다. 잇는 칸(evidence, solves, topics)은 빼고 센다:
    시험 문항을 이어도 원본과 견준 판정은 그대로다. links=True는 예전 기록(잇는 칸까지 센 지문)과 견줄 때 쓴다."""
    body = card if links else {k: v for k, v in card.items() if k not in LINK_FIELDS}
    return hashlib.sha256(json.dumps(body, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:12]


def same_card(card: dict, digest: str | None) -> bool:
    """대조 기록의 지문이 지금 카드의 것인가 (예전 꼴의 지문도 받는다)."""
    return digest in (card_digest(card), card_digest(card, links=True))


# ── 입력 파일과 카드 ────────────────────────────────────────


@dataclass
class Source:
    group: str
    path: Path
    rel: str
    pages: list[dict] | None  # 쪽 정보 (extract의 index.json). None이면 아직 추출하지 않았다
    is_image: bool = False

    @property
    def stem(self) -> str:
        return self.path.stem

    @property
    def kind(self) -> str:
        return CARD_GROUPS.get(self.group, "exam")

    def extracted(self, course: Path) -> Path:
        return course / "work" / "extracted" / self.group / self.stem

    def texts(self, course: Path) -> dict[int, str]:
        """쪽별로 뽑힌 글 (없으면 빈 dict)."""
        if self.is_image or self.pages is None:
            return {}
        try:
            return split_pages((self.extracted(course) / "all.txt").read_text(encoding="utf-8"))
        except OSError:
            return {}

    def card_path(self, course: Path) -> Path:
        return course / "work" / "index" / "cards" / self.group / f"{self.stem}.json"


def input_sources(course: Path, groups=tuple(CARD_GROUPS)) -> list[Source]:
    found = []
    for group in groups:
        for src in sorted((course / "input" / group).glob("*")):
            if src.name.startswith(".") or not src.is_file():
                continue
            ext = src.suffix.lower()
            rel = src.relative_to(course).as_posix()
            if ext in IMAGE_EXT:
                found.append(Source(group, src, rel, [{"page": 1, "chars": 0, "low_text": True}], is_image=True))
            elif ext in DOC_EXT:
                idx = _load(course / "work" / "extracted" / group / src.stem / "index.json")
                found.append(Source(group, src, rel, idx.get("pages") if isinstance(idx, dict) else None))
    return found


@dataclass
class CardFile:
    source: Source
    path: Path
    data: dict | None = None  # 검사를 통과한 카드 파일
    hash: str = ""  # 지금 원본의 해시
    stale: bool = False  # 카드를 쓴 뒤 원본이 바뀌었다
    todo: list[int] = field(default_factory=list)  # 카드도 없고 건너뛰지도 않은 쪽 (묶인 쪽 제외)
    merged: dict[int, int] = field(default_factory=dict)  # 증분 슬라이드: 묶인 쪽 → 그 묶음의 마지막 쪽
    garbled: dict[int, str] = field(default_factory=dict)  # 뽑힌 글이 깨진 쪽 → 이유
    changed: list[int] | None = None  # 원본이 바뀌었을 때: 달라진 쪽 (쪽 지문이 있을 때만 안다)
    errors: list[str] = field(default_factory=list)

    @property
    def cards(self) -> list[dict]:
        return self.data["cards"] if self.data else []

    @property
    def labels(self) -> PageLabels:
        return PageLabels(self.cards)


@dataclass
class Doc:
    id: str
    kind: str
    file: str  # 보여줄 파일 이름
    page: int | None
    title: str
    line: str  # 검색 결과에 찍는 한 줄
    fts: tuple  # FIELDS 순서
    show: list  # card 명령이 찍는 [라벨, 값] 목록
    raw: dict
    topics: list[str] = field(default_factory=list)
    needs_original: bool = False
    label: str | None = None  # 슬라이드에 찍힌 쪽 번호 (PDF 쪽과 다를 때만 뜻이 있다)
    unverified: list[str] = field(default_factory=list)  # 사실의 수치 가운데 그 쪽의 글에서 찾지 못한 것


@dataclass
class Collected:
    course: Path
    profile: dict = field(default_factory=dict)
    topics: list[dict] = field(default_factory=list)
    evidence: dict | None = None
    questions: dict = field(default_factory=dict)
    cardfiles: list[CardFile] = field(default_factory=list)
    docs: list[Doc] = field(default_factory=list)
    links: list[tuple[str, str, str, str]] = field(default_factory=list)  # (어디서, 관계, 어디로, 소문항)
    weak: list[dict] = field(default_factory=list)
    labels: dict[str, PageLabels] = field(default_factory=dict)  # 파일 이름(확장자 없이) → 쪽 번호 대응
    fact_tokens: int = 0  # 기계 검사로 견준 수치 토막 수
    fact_audited: int = 0  # 글에서는 못 찾았지만 원본과 견준 기록(맞음·흠)이 있어 표시를 뗀 토막 수
    fact_garbled: list = field(default_factory=list)  # [(카드 id, 못 찾은 토막 수)]: 뽑힌 글이 깨진 쪽이라 글로 견주지 못한 것
    repeats: list[dict] = field(default_factory=list)  # 다른 시험끼리의 재출제·변형 후보 쌍 (textkit.find_repeats)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def lang(self) -> str:
        return self.profile.get("output_lang") or "ko"


def _exam_head(source: dict) -> str:
    exam = source.get("exam") or {}
    when = "-".join(str(x) for x in (exam.get("year"), exam.get("semester")) if x)
    return f"{when} {exam.get('name') or source['id']}".strip()


def _item_title(source: dict, item: dict, lang: str) -> str:
    head = _exam_head(source)
    if item.get("number"):
        return f"{head} Q{item['number']}" if lang == "en" else f"{head} {item['number']}번"
    return f"{head} ({'recalled' if lang == 'en' else '후기에 적힌 문항'})" if item["fidelity"] == "recalled" else head


def _answer_text(q: dict) -> str:
    ans, parts = q["answer"], []
    if "choice" in ans:
        picks = ans["choice"] if isinstance(ans["choice"], list) else [ans["choice"]]
        for c in picks:
            text = q["choices"][c - 1] if 0 < c <= len(q.get("choices", [])) else ""
            parts.append(f"{c}번 {text}".strip())
    for key in ("value", "text", "model"):
        if key in ans:
            parts.append(f"{ans[key]}" + (f" {ans['unit']}" if key != "model" and "unit" in ans else ""))
    return "\n".join(parts) if parts else json.dumps(ans, ensure_ascii=False)


def _has_part(text: str, part: str) -> bool:
    """문항 원문에 그 소문항 표시가 있는가: 줄머리의 'b.', 'b)', '(b)', '(2)', 'ㄴ.'"""
    return re.search(r"(?mi)^\s*\(?" + re.escape(part) + r"\s*[.):]", text) is not None


def pick_part(text: str, part: str) -> tuple[str, str] | None:
    """문항 원문에서 (공통 발문, 그 소문항)만 뽑는다. 소문항은 줄머리에 표시가 있어야 한다. 못 찾으면 None.
    첫 줄의 문항 번호 머리('5. (50 pts) …')는 소문항이 아니라 공통 발문이다 (textkit.part_marks)."""
    lines = text.splitlines()
    marks = [i for i, _label in part_marks(lines)]
    start = next((i for i in marks if _has_part(lines[i], part)), None)
    if start is None:
        return None
    end = next((i for i in marks if i > start), len(lines))
    return "\n".join(lines[: marks[0]]).strip(), "\n".join(lines[start:end]).strip()


def _check_cards(c: Collected, cf: CardFile, validator, evidence_ids: set[str], item_ids: set[str],
                 topic_ids: set[str], seen_ids: dict[str, str], texts: dict[str, str]) -> None:
    src, label = cf.source, cf.path.relative_to(c.course).as_posix()
    n_pages = len(src.pages) if src.pages else None
    try:
        data = json.loads(cf.path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        cf.errors.append(f"{label}: JSON 문법 오류 (줄 {e.lineno}, 칸 {e.colno}): {e.msg}")
        return
    except OSError as e:
        cf.errors.append(f"{label}: 읽을 수 없음: {e}")
        return
    for err in sorted(validator.iter_errors(data), key=lambda e: list(e.absolute_path)):
        where = "/".join(str(p) for p in err.absolute_path) or "(최상위)"
        cf.errors.append(f"{label}: {where}: {err.message}")
    if cf.errors:
        return
    if data["source"] != src.rel:
        cf.errors.append(f"{label}: source가 '{data['source']}'인데 이 카드 파일의 원본은 '{src.rel}'이다")
    used = set()
    for card in data["cards"]:
        cid, page = card["id"], card["page"]
        if not re.fullmatch(re.escape(f"{src.stem}#p{page}") + r"(#\d+)?", cid):
            cf.errors.append(f"{label}: 카드 id '{cid}'는 '{src.stem}#p{page}' 꼴이어야 한다 (page {page})")
        if n_pages is not None and page > n_pages:
            cf.errors.append(f"{label}: {cid}: {page}쪽은 없다 (원본은 {n_pages}쪽)")
        if cid in seen_ids:
            cf.errors.append(f"{label}: 카드 id '{cid}'가 {seen_ids[cid]}에도 있다")
        seen_ids[cid] = label
        used.add(page)
        if src.kind != "solution" and card.get("solves"):
            c.warnings.append(f"{label}: {cid}: solves는 교수 풀이(input/solutions/) 카드에만 쓴다")
        for key, known, what in (("evidence", evidence_ids, "시험 단서"), ("solves", item_ids, "시험 문항")):
            bad = [ref for ref in card.get(key, []) if split_ref(ref)[0] not in known]
            if bad:
                why = "work/exam_evidence.json이 없다" if c.evidence is None else f"exam_evidence.json에 없는 {what}"
                c.warnings.append(f"{label}: {cid}: {key}의 {', '.join(bad)}: {why}. 이 연결은 빼고 색인한다")
            for ref in card.get(key, []):
                base, part = split_ref(ref)
                if part and base in known and not _has_part(texts.get(base, ""), part):
                    c.warnings.append(f"{label}: {cid}: {key}의 {ref}: 문항 원문에 소문항 '{part}' 표시가 보이지 않는다 (원문의 표시 그대로 적는다: a, (2), ㄴ)")
        if topic_ids:
            bad = [t for t in card.get("topics", []) if t not in topic_ids]
            if bad:
                c.warnings.append(f"{label}: {cid}: topics의 {', '.join(bad)}가 work/topic_map.json에 없다")
    skipped = set(data.get("skipped", []))
    if n_pages is not None:
        over = sorted(p for p in skipped if p > n_pages)
        if over:
            cf.errors.append(f"{label}: skipped의 {ranges(over)}쪽은 없다 (원본은 {n_pages}쪽)")
        for entry in data.get("outline", []):
            a, b = entry["pages"]
            if a > b or b > n_pages:
                cf.errors.append(f"{label}: outline '{entry['title']}'의 쪽 범위 [{a}, {b}]가 맞지 않다 (원본은 {n_pages}쪽)")
    if cf.errors:
        return
    if not data.get("hash"):
        # 카드 파일은 에이전트의 것이다. 여러 에이전트가 동시에 쓰는 중일 수 있으니 도구가 고쳐 쓰지 않는다
        c.warnings.append(f"{label}: hash가 없다. \"hash\": \"{cf.hash}\"를 적어 둔다 (원본이 바뀌었는지 알 수 있게)")
    elif data["hash"] != cf.hash:
        cf.stale = True
    cf.data = data
    cf.todo = [p["page"] for p in (src.pages or []) if p["page"] not in used and p["page"] not in skipped and p["page"] not in cf.merged]


def collect(course: Path) -> Collected:
    """과목 폴더에서 색인 재료를 모은다. 과목 폴더의 파일은 고치지 않는다."""
    c = Collected(course=course)
    c.profile = _load(course / "work" / "course_profile.json", {}) or {}
    topic_map = _load(course / "work" / "topic_map.json", {})
    c.topics = [t for t in (topic_map.get("topics", []) if isinstance(topic_map, dict) else []) if isinstance(t, dict) and "id" in t]
    base = load_course(course)
    c.questions, c.evidence = base.questions, base.evidence
    if c.evidence is None and (course / "work" / "exam_evidence.json").is_file():
        c.errors += [e for e in base.errors if "exam_evidence" in e] or ["exam_evidence.json을 읽을 수 없다 (xcram validate)"]
    c.weak = load_weak(course)

    items = c.evidence["items"] if c.evidence else []
    hints = c.evidence["hints"] if c.evidence else []
    ev_sources = {s["id"]: s for s in c.evidence["sources"]} if c.evidence else {}
    item_ids = {x["id"] for x in items}
    evidence_ids = item_ids | {x["id"] for x in hints}
    topic_ids = {t["id"] for t in c.topics}
    texts = {x["id"]: x.get("text", "") for x in items + hints}
    topics_of = defaultdict(list)  # 시험 단서 id → 토픽 id
    for t in c.topics:
        for ref in t.get("evidence", []) or []:
            topics_of[ref].append(t["id"])

    # 카드
    # 원본과 견줘 맞다고(또는 흠만 있다고) 적힌 뒤 바뀌지 않은 카드는 사실 검사에서 뺀다
    audited = {row.get("digest") for audit in load_audits(course) for row in audit["cards"]
               if isinstance(row, dict) and row.get("verdict") in ("ok", "flaw")}
    page_hashes = _load(index_dir(course) / "pages.json", {}) or {}
    validator = Draft202012Validator(json.loads((SCHEMA_DIR / "cards.schema.json").read_text(encoding="utf-8")))
    seen_ids: dict[str, str] = {}
    known_paths = set()
    for src in input_sources(course):
        cf = CardFile(source=src, path=src.card_path(course), hash=file_hash(src.path))
        known_paths.add(cf.path)
        c.cardfiles.append(cf)
        if src.pages is None:
            c.warnings.append(f"{src.rel}: 아직 추출하지 않았다 (xcram extract)")
        raw_texts = src.texts(course)  # 쪽별로 뽑힌 글
        if src.kind == "lecture":
            cf.merged = overlay_groups(raw_texts, {p["page"]: p for p in src.pages or []})
        cf.garbled = {page: why for page, text in sorted(raw_texts.items()) if (why := garbled(text))}
        if not cf.path.is_file():
            cf.todo = [p["page"] for p in src.pages or [] if p["page"] not in cf.merged]
            continue
        _check_cards(c, cf, validator, evidence_ids, item_ids, topic_ids, seen_ids, texts)
        c.errors += cf.errors
        if cf.stale:
            cf.changed = changed_pages(page_hashes.get(src.rel), src)
            which = "전부 다시 쓴다" if cf.changed is None else \
                f"달라진 쪽은 {ranges(cf.changed) or '없다'} ({len(cf.changed)}쪽). 그 쪽의 카드만 다시 쓴다"
            c.warnings.append(f"{src.rel}: 카드를 쓴 뒤 원본이 바뀌었다. {which}. 다 고쳤으면 hash를 {cf.hash}로 고친다")
        labels = cf.labels
        c.labels[src.stem] = labels
        page_texts = raw_texts if cf.cards and raw_texts else None
        for card in cf.cards:
            # 손글씨 풀이(전사)는 글 추출에 잡히지 않으니 강의자료 카드만 본다. 원본과 견준 카드(대조 기록)는 뺀다
            checked, missing = unverified_facts(card, page_texts.get(card["page"], "")) \
                if page_texts is not None and src.kind == "lecture" else (0, [])
            c.fact_tokens += checked
            if card_digest(card) in audited or card_digest(card, links=True) in audited:
                c.fact_audited += len(missing)
                missing = []
            # 뽑힌 글이 깨진 쪽(수식 개체가 한 글자씩 흩어진 쪽)에서 못 찾은 값은 잘못 옮긴 값이라는 표시가 아니다: 따로 센다
            broken = missing if src.kind == "lecture" and card["page"] in cf.garbled else []
            if broken:
                c.fact_garbled.append((card["id"], len(broken)))
                missing = []
            evidence = [r for r in card.get("evidence", []) if split_ref(r)[0] in evidence_ids]
            solves = [r for r in card.get("solves", []) if split_ref(r)[0] in item_ids]
            c.links += [(card["id"], "evidence", *split_ref(r)) for r in evidence] + [(card["id"], "solves", *split_ref(r)) for r in solves]
            show = [["제목", card["title"]], ["요약", card["summary"]], ["사실", card.get("facts", [])],
                    ["원문 주의 (오타·오류로 보이는 곳)", card.get("caveats", [])],
                    ["그림", card.get("figure", "")], ["전사", card.get("transcript", "")],
                    ["키워드", ", ".join(card["keywords"])], ["토픽", ", ".join(card.get("topics", []))],
                    ["물은 시험 단서", show_refs(evidence)], ["푸는 문항", show_refs(solves)]]
            if missing:
                show.append(["글에서 확인 안 된 수치", f"{', '.join(missing)}  (이 쪽에서 뽑은 글에 없다. 그림 안의 값이거나 잘못 옮긴 값이다. "
                             f"이 값을 답에 쓰려면 쪽 이미지를 본다: xcram page <과목 폴더> {card['id']})"])
            if broken:
                show.append(["글이 깨진 쪽에서 확인 못 한 수치", f"{', '.join(broken)}  (뽑힌 글이 흩어져 있어 글로 견주지 못했다: {cf.garbled[card['page']]}. "
                             f"이 값을 답에 쓰려면 쪽 이미지를 본다: xcram page <과목 폴더> {card['id']})"])
            if card.get("needs_original"):
                show.append(["원본 필요", f"글로 옮기지 못한 쪽이다. 쪽 이미지를 본다: xcram page <과목 폴더> {card['id']}"])
            c.docs.append(Doc(
                id=card["id"], kind=src.kind, file=src.path.name, page=card["page"], label=labels.label(card["page"]), title=card["title"],
                unverified=missing,
                line=one_line(card["summary"]), topics=card.get("topics", []), needs_original=bool(card.get("needs_original")),
                fts=(card["title"], " ".join(card["keywords"]), "\n".join(card.get("facts", []) + card.get("caveats", [])), card["summary"],
                     card.get("figure", ""), card.get("transcript", "")),
                show=show, raw={"source": src.rel, **card},
            ))
    for group in CARD_GROUPS:
        for path in sorted((course / "work" / "index" / "cards" / group).glob("*.json")):
            if path not in known_paths:
                c.warnings.append(f"{path.relative_to(course).as_posix()}: 원본 파일이 input/{group}/에 없다. 색인하지 않는다")

    # 시험 단서
    for item in items:
        source = ev_sources.get(item["source"], {"id": item["source"]})
        ans = item.get("answer") or {}
        answer = ""
        if ans.get("text"):
            how = {"given": "자료에 있는 정답", "inferred": "추정 정답", "none": "미확정"}[ans["status"]]
            conf = f", 확신 {ans['confidence']:.2f}" if "confidence" in ans else ""
            answer = f"{ans['text']}  ({how}{conf})"
        meta = [item.get("type"), f"{item['points']:g}점" if "points" in item else None,
                {"full": "시험지 원문", "outline": "시험지 문항의 요지 (원문은 쪽 이미지를 본다)"}.get(
                    item["fidelity"], "기억으로 옮긴 요약 (빠진 조건이 있을 수 있다)")]
        title = _item_title(source, item, c.lang)
        c.docs.append(Doc(
            id=item["id"], kind="exam", file=Path(source["file"]).name if source.get("file") else source["id"],
            page=item.get("page"), title=title, line=one_line(item["text"]), topics=topics_of.get(item["id"], []),
            fts=(title, " ".join(item.get("keywords", [])), ans.get("text", ""), item["text"], "", "\n".join(item.get("choices", []))),
            show=[["제목", title], ["구분", " · ".join(m for m in meta if m)], ["원문", item["text"]],
                  ["보기", [f"{i}) {ch}" for i, ch in enumerate(item.get("choices", []), 1)]],
                  ["주어진 자료", ", ".join(item.get("given", []))], ["정답", answer],
                  ["키워드", ", ".join(item.get("keywords", []))], ["토픽", ", ".join(topics_of.get(item["id"], []))]],
            raw={"source_file": source.get("file"), **item},
        ))
    for h in hints:
        source = ev_sources.get(h["source"], {"id": h["source"]})
        title = f"{_exam_head({**source, **({'exam': h['exam']} if 'exam' in h else {})})} 후기 ({h['about']})"
        c.docs.append(Doc(
            id=h["id"], kind="hint", file=Path(source["file"]).name if source.get("file") else source["id"], page=None,
            title=title, line=one_line(h["text"]), topics=topics_of.get(h["id"], []),
            fts=(title, " ".join(h.get("keywords", [])), "", h["text"], "", ""),
            show=[["제목", title], ["언급", h["text"]], ["비중", {"up": "올림", "down": "내림"}.get(h.get("effect"), "")],
                  ["키워드", ", ".join(h.get("keywords", []))], ["토픽", ", ".join(topics_of.get(h["id"], []))]],
            raw=h,
        ))

    # 다른 시험끼리 견준 재출제·변형 후보. 문항 카드에 "비슷한 다른 시험 문항"으로 보인다
    c.repeats = find_repeats(c.evidence)
    for p in c.repeats:
        a = p["a"] + (f"#{p['part_a']}" if p["part_a"] else "")
        b = p["b"] + (f"#{p['part_b']}" if p["part_b"] else "")
        c.links += [(a, "repeat", p["b"], p["part_b"]), (b, "repeat", p["a"], p["part_a"])]

    # 문제 (기출 해설 포함)
    for qid, q in sorted(c.questions.items()):
        if PLACEHOLDER in q["stem"] or PLACEHOLDER in q["explanation"]:
            continue  # 아직 채우는 중인 기출 뼈대
        past = q["origin"]["kind"] == "past"
        title = q["origin"].get("label") if past else f"예상 문제 {qid} ({q['type']})"
        answer = _answer_text(q)
        no_labels = PageLabels()
        srcs = [f"{s['file']} {c.labels.get(Path(s['file']).stem, no_labels).where(s['page'])}" for s in q.get("sources", [])]
        c.links += [(qid, "past" if past else "modeled_on", r, "") for r in q["origin"].get("modeled_on", [])]
        c.links += [(qid, "cites", f"{Path(s['file']).stem}#p{s['page']}", "") for s in q.get("sources", [])]
        first = q["sources"][0] if q.get("sources") else {}
        c.docs.append(Doc(
            id=qid, kind="question", file=first.get("file", ""), page=first.get("page"), title=title or qid,
            label=c.labels.get(Path(first["file"]).stem, no_labels).label(first["page"]) if first.get("page") else None,
            line=one_line(q["stem"]), topics=[q["topic"]],
            fts=(title or qid, f"{q['topic']} {q.get('angle', '')}", answer, q["stem"] + "\n" + "\n".join(q.get("choices", [])), "", q["explanation"]),
            show=[["제목", title or qid],
                  ["구분", " · ".join([("기출" if past else "예상 문제"), q["type"], f"토픽 {q['topic']}", f"검증 상태 {q['status']}"])],
                  ["발문", q["stem"]], ["보기", [f"{i}) {ch}" for i, ch in enumerate(q.get("choices", []), 1)]],
                  ["정답", answer + ("  (추정 정답)" if q["origin"].get("answer_from") == "inferred" else
                                     "  (정답 미확정)" if q["origin"].get("answer_from") == "unknown" else "")],
                  ["해설", q["explanation"]], ["근거", ", ".join(srcs)]],
            raw=q,
        ))

    # 요약
    for path in sorted((course / "work" / "summary").glob("*.typ")):
        text = path.read_text(encoding="utf-8")
        m = re.search(r'#topic\(\s*"([^"]+)"', text)
        body = "\n".join(line for line in text.splitlines() if not line.startswith("#import"))
        first = next((ln for ln in body.splitlines() if ln.strip() and not ln.startswith("#topic")), "")
        title = m.group(1) if m else path.stem
        c.docs.append(Doc(
            id=f"summary:{path.stem}", kind="summary", file=path.name, page=None, title=title, line=one_line(first),
            fts=(title, "", "", "", "", body), show=[["제목", title], ["요약 원문 (Typst)", body.strip()]],
            raw={"file": path.relative_to(course).as_posix(), "text": body},
        ))
    return c


def changed_pages(snapshot: dict | None, src: Source) -> list[int] | None:
    """카드를 쓸 때의 쪽 지문(snapshot)과 지금 추출한 쪽 지문을 견줘 달라진 쪽을 낸다. 견줄 수 없으면 None(전부 다시).
    쪽이 끼어들거나 빠져 뒤가 밀리면 밀린 쪽이 모두 달라진 것으로 나온다."""
    now = {p["page"]: p.get("hash") for p in src.pages or []}
    if not snapshot or not isinstance(snapshot.get("pages"), dict) or not now or not all(now.values()):
        return None
    old = {int(k): v for k, v in snapshot["pages"].items()}
    return sorted(page for page in set(old) | set(now) if old.get(page) != now.get(page))


def _save_page_hashes(c: Collected) -> None:
    """카드가 지금 원본에 맞는 파일(hash가 같은 파일)의 쪽 지문을 남긴다. 나중에 원본이 바뀌면 달라진 쪽만 알 수 있다."""
    path = index_dir(c.course) / "pages.json"
    data = _load(path, {}) or {}
    before = json.dumps(data, sort_keys=True)
    for cf in c.cardfiles:
        pages = {str(p["page"]): p["hash"] for p in cf.source.pages or [] if p.get("hash")}
        if cf.data and not cf.stale and cf.data.get("hash") == cf.hash and pages:
            data[cf.source.rel] = {"hash": cf.hash, "pages": pages}
    if json.dumps(data, sort_keys=True) != before:
        path.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


# ── 색인 만들기 ─────────────────────────────────────────────


def index_dir(course: Path) -> Path:
    return course / "work" / "index"


def fingerprint(course: Path) -> str:
    """색인 재료의 지문. 달라지면 색인이 낡은 것이다."""
    work = course / "work"
    paths = [work / name for name in ("exam_evidence.json", "topic_map.json", "course_profile.json", "weak_points.json", "solution_style.md",
                                      "scopes.json")]
    for pattern in ("input/lectures/*", "input/solutions/*", "work/extracted/*/*/index.json", "work/index/cards/*/*.json", "work/index/audit.json",
                    "questions/*.json", "work/summary/*.typ"):
        paths += sorted(course.glob(pattern))
    h = hashlib.sha256(str(SCHEMA_VERSION).encode())
    for p in paths:
        if p.is_file() and not p.name.startswith("."):
            st = p.stat()
            h.update(f"{p.relative_to(course).as_posix()}|{st.st_size}|{st.st_mtime_ns}\n".encode())
    return h.hexdigest()[:16]


def _create(con: sqlite3.Connection) -> bool:
    """표를 새로 만든다. trigram 토크나이저를 쓸 수 있으면 True."""
    for name in ("fts", "docs", "links", "meta"):
        con.execute(f"DROP TABLE IF EXISTS {name}")
    con.execute("CREATE TABLE docs(id TEXT PRIMARY KEY, kind TEXT, file TEXT, page INTEGER, title TEXT, line TEXT,"
                " topics TEXT, needs_original INTEGER, data TEXT, label TEXT)")
    con.execute("CREATE TABLE links(src TEXT, rel TEXT, dst TEXT, part TEXT)")
    con.execute("CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT)")
    cols = ", ".join(FIELDS)
    try:
        con.execute(f"CREATE VIRTUAL TABLE fts USING fts5({cols}, tokenize='trigram')")
        return True
    except sqlite3.OperationalError:
        # 오래된 SQLite: trigram이 없다. 표만 두고 검색은 훑어 찾기로 한다
        try:
            con.execute(f"CREATE VIRTUAL TABLE fts USING fts5({cols})")
        except sqlite3.OperationalError:
            con.execute(f"CREATE TABLE fts({cols})")
        return False


def build(course: Path) -> Collected:
    c = collect(course)
    index_dir(course).mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(index_dir(course) / "index.sqlite")
    try:
        with con:
            trigram = _create(con)
            for doc in c.docs:
                cur = con.execute(
                    "INSERT OR IGNORE INTO docs VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (doc.id, doc.kind, doc.file, doc.page, doc.title, doc.line, json.dumps(doc.topics, ensure_ascii=False),
                     int(doc.needs_original), json.dumps({"show": doc.show, "raw": doc.raw}, ensure_ascii=False),
                     doc.label if doc.label is not None else (str(doc.page) if doc.page else None)),
                )
                if cur.rowcount:
                    con.execute(f"INSERT INTO fts(rowid, {', '.join(FIELDS)}) VALUES (?,?,?,?,?,?,?)", (cur.lastrowid, *doc.fts))
            con.executemany("INSERT INTO links VALUES (?,?,?,?)", c.links)
            con.execute("INSERT INTO meta VALUES ('trigram', ?)", (str(int(trigram)),))
    finally:
        con.close()
    _save_page_hashes(c)
    (course / "work" / "course_map.md").write_text(render_map(c, load_scope(course)), encoding="utf-8")
    counts = defaultdict(int)
    for doc in c.docs:
        counts[doc.kind] += 1
    manifest = {
        "schema": SCHEMA_VERSION,
        "indexed_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "fingerprint": fingerprint(course),
        "counts": dict(counts),
        "files": {
            cf.source.rel: {"hash": cf.hash, "pages": len(cf.source.pages or []), "cards": len(cf.cards),
                            "todo": len(cf.todo), "stale": cf.stale, "errors": len(cf.errors)}
            for cf in c.cardfiles
        },
    }
    (index_dir(course) / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return c


def is_fresh(course: Path) -> bool:
    manifest = _load(index_dir(course) / "manifest.json", {}) or {}
    return (index_dir(course) / "index.sqlite").is_file() and manifest.get("schema") == SCHEMA_VERSION \
        and manifest.get("fingerprint") == fingerprint(course)


def open_db(course: Path) -> sqlite3.Connection:
    """색인을 연다. 없거나 낡았으면 먼저 다시 만든다."""
    if not is_fresh(course):
        c = build(course)
        note(f"(색인을 새로 만들었다: {len(c.docs)}건" + (f", 오류 {len(c.errors)}개: xcram index로 확인" if c.errors else "") + ")")
    return sqlite3.connect(index_dir(course) / "index.sqlite")


def _course(arg: Path) -> Path:
    course = arg.resolve()
    if not course.is_dir():
        sys.exit(f"오류  과목 폴더가 없다: {course}")
    return course


# ── 과목 지도 (L0) ──────────────────────────────────────────


def outline_rows(cf: CardFile, known: set[str], scope: Scope | None = None) -> list[dict]:
    """파일의 목차 줄: [{pages: PDF 쪽들, title, refs: 그 쪽들의 내용을 물은 시험 단서 참조}].
    outline이 있으면 그것, 없으면 카드 제목을 이어 붙인다. 범위가 있으면 줄마다 범위 안의 쪽만 남긴다 (남는 쪽이 없는 줄은 뺀다)."""
    asked = defaultdict(list)  # 쪽 → 시험 단서 참조 (소문항 포함)
    for card in cf.cards:
        asked[card["page"]] += [r for r in card.get("evidence", []) if split_ref(r)[0] in known]
    if cf.data and cf.data.get("outline"):
        spans = [(list(range(e["pages"][0], e["pages"][1] + 1)), e["title"]) for e in cf.data["outline"]]
    else:
        spans = []
        for card in sorted(cf.cards, key=lambda x: x["page"]):
            label = re.sub(r"\s*\((cont\.?|continued|계속)\)\s*$", "", card["title"], flags=re.I)
            if spans and spans[-1][1] == label:
                spans[-1][0].append(card["page"])
            else:
                spans.append(([card["page"]], label))
        spans = [(pages, one_line(label, 40)) for pages, label in spans]
    if scope is not None:
        labels = cf.labels
        spans = [([p for p in pages if scope.has(cf.source.path.name, p, labels.label(p))], title) for pages, title in spans]
        spans = [(pages, title) for pages, title in spans if pages]
    return [{"pages": pages, "title": title, "refs": list(dict.fromkeys(r for p in pages for r in asked.get(p, [])))} for pages, title in spans]


def in_scope(cf: CardFile, pages, scope: Scope | None) -> bool:
    if scope is None:
        return True
    labels = cf.labels
    return any(scope.has(cf.source.path.name, p, labels.label(p)) for p in pages)


def _outline(cf: CardFile, known: set[str], scope: Scope | None = None) -> list[str]:
    """목차 줄을 글로. 줄마다 그 쪽들의 내용을 물은 시험 단서 id를 붙인다 ("이 강의에서 시험에 나온 것"을 지도만으로 답할 수 있게).
    범위가 있으면 범위 안의 줄만."""
    labels = cf.labels
    return [f"p{labels.span(r['pages'])} {r['title']}" + (f" | 시험: {show_refs(r['refs'], short=True)}" if r["refs"] else "")
            for r in outline_rows(cf, known, scope)]


def _known_evidence(c: Collected) -> set[str]:
    return {x["id"] for key in ("items", "hints") for x in (c.evidence or {}).get(key, [])}


def _file_block(cf: CardFile, known: set[str], scope: Scope | None = None) -> list[str]:
    """지도에서 파일 하나가 차지하는 줄들: 머리 한 줄과 목차. 범위 안의 줄이 하나도 없으면 빈 목록."""
    rows = _outline(cf, known, scope)
    if scope is not None and not rows and not in_scope(cf, [p["page"] for p in cf.source.pages or []] or [None], scope):
        return []
    n = len(cf.source.pages or [])
    state = f"카드 {len(cf.cards)}장" if cf.cards else "카드 없음"
    if cf.cards and cf.todo:
        state += f", 카드 없는 쪽 {len(cf.todo)}"
    if any(str(card.get("printed", card["page"])) != str(card["page"]) for card in cf.cards):
        state += ", 찍힌 번호가 PDF 쪽과 다른 곳이 있다"
    carded = {card["page"] for card in cf.cards}
    if set(cf.merged) - carded:
        state += f", 증분 슬라이드의 앞 단계라 카드를 쓰지 않은 쪽 {len(set(cf.merged) - carded)}"
    return [f"- {cf.source.stem} ({n}쪽, {state})"] + [f"  - {row}" for row in rows]


def _item_line(item: dict) -> str:
    """시험 문항 한 줄: id (번호, 배점, 유형): 원문 앞부분"""
    meta = ", ".join(m for m in (f"{item['number']}번" if item.get("number") else None,
                                 f"{item['points']:g}점" if "points" in item else None, item.get("type")) if m)
    return f"{item['id']}" + (f" ({meta})" if meta else "") + f": {one_line(item['text'], 60)}"


def render_file(c: Collected, pattern: str) -> str | None:
    """파일 하나의 목차와 그 파일의 내용을 물은 시험 단서. 긴 대화에서 지도 전체를 다시 읽지 않게 한다."""
    hits = [cf for cf in c.cardfiles if any(fnmatch.fnmatch(x.lower(), pattern.lower())
                                             for x in (cf.source.stem, cf.source.path.name, cf.source.rel))]
    if not hits:
        return None
    known = _known_evidence(c)
    items = {x["id"]: x for x in (c.evidence or {}).get("items", [])}
    hints = {x["id"]: x for x in (c.evidence or {}).get("hints", [])}
    lines = ["(쪽 번호는 슬라이드에 찍힌 번호다. x-cram의 sources·#src는 PDF 쪽(카드 id의 #pN)을 쓴다. `시험: id(b, e)`의 괄호는 그 문항의 소문항)"]
    for cf in hits:
        lines += _file_block(cf, known)
        asked = group_refs(r for card in cf.cards for r in card.get("evidence", []) if split_ref(r)[0] in known)
        if asked:
            lines.append("  이 파일의 내용을 물은 시험 단서:")
            for ref, parts in asked.items():
                part = f" [소문항 {', '.join(parts)}]" if parts else ""
                if ref in items:
                    lines.append(f"  - {_item_line(items[ref])}{part}")
                elif ref in hints:
                    lines.append(f"  - {ref} [후기: {hints[ref]['about']}] {one_line(hints[ref]['text'], 80)}")
        elif cf.cards:
            lines.append("  이 파일의 내용을 물은 시험 단서: 없음 (카드에 이어진 것이 없다)")
    return "\n".join(lines)


def scope_hidden(c: Collected, scope: Scope | None) -> set[str]:
    return hidden_ids(((d.id, d.kind, d.file, d.page, d.label) for d in c.docs), c.links, scope)


def render_map(c: Collected, scope: Scope | None = None) -> str:
    name = c.profile.get("course") or c.course.name
    hidden = scope_hidden(c, scope)
    lines = [f"# 과목 지도: {name}", "",
             "(xcram index / xcram map이 만든다. 직접 고치지 않는다. 자세한 내용은 xcram search → xcram card로 찾는다)",
             "(쪽 번호는 슬라이드에 찍힌 번호다. 학생에게 답할 때 근거에는 이 번호를 단다. "
             "x-cram이 문제의 sources와 요약의 #src에 적는 쪽은 PDF 쪽(카드 id의 #pN)이다. `시험: id(b, e)`의 괄호는 그 문항의 소문항)", ""]
    if c.profile.get("scope"):
        lines += [f"범위: {c.profile['scope']}", ""]
    if scope is not None:
        lines += [scope_notice(scope, len(hidden)), ""]

    by_group = defaultdict(list)
    for cf in c.cardfiles:
        by_group[cf.source.group].append(cf)

    known_evidence = _known_evidence(c)
    lines.append("## 강의자료 (쪽 범위와 내용 | 그 내용을 물은 시험 단서)")
    if not by_group["lectures"]:
        lines.append("- 없음 (input/lectures/)")
    for cf in by_group["lectures"]:
        lines += _file_block(cf, known_evidence, scope)
    lines.append("")

    # 토픽
    pages_by_topic = defaultdict(lambda: defaultdict(set))
    for cf in c.cardfiles:
        if cf.source.kind == "lecture":
            for card in cf.cards:
                for t in card.get("topics", []):
                    pages_by_topic[t][cf.source.stem].add(card["page"])
    if c.topics:
        lines.append("## 토픽 (출제 가능성 순: 등급 가중치 id: 제목 | 강의 쪽 | 시험 단서)")
        for t in sorted(c.topics, key=lambda t: -(t.get("weight") or 0)):
            none = PageLabels()
            if scope is not None:
                spots = [(lec["file"], pg) for lec in t.get("lectures", []) or [] if lec.get("file") for pg in lec.get("pages", [])] \
                    or [(stem, pg) for stem, pages in pages_by_topic.get(t["id"], {}).items() for pg in pages]
                if spots and not any(scope.has(f, pg, c.labels.get(Path(f).stem, none).label(pg)) for f, pg in spots):
                    continue
            where = [f"{Path(lec['file']).stem} p{c.labels.get(Path(lec['file']).stem, none).span(lec.get('pages', []))}"
                     for lec in t.get("lectures", []) or [] if lec.get("file")]
            if not where:
                where = [f"{stem} p{c.labels.get(stem, none).span(pages)}" for stem, pages in sorted(pages_by_topic.get(t["id"], {}).items())]
            row = f"- {t.get('grade') or '-'} {t.get('weight') or 0:.2f} {t['id']}: {t.get('title', t['id'])}"
            if where:
                row += " | " + "; ".join(where)
            if t.get("evidence"):
                row += " | " + ", ".join(t["evidence"])
            lines.append(row)
            if t.get("asked_as"):
                lines.append(f"  - 물은 각도: {', '.join(t['asked_as'])}")
        lines.append("")
    # 토픽 지도가 없으면 토픽 목록을 싣지 않는다. 카드에 붙은 토픽 id는 목차와 겹치고 지도만 길어진다

    # 시험 단서
    lines.append("## 기출·시험 단서")
    if not c.evidence or not (c.evidence["items"] or c.evidence["hints"]):
        exam_files = [p.name for p in sorted((c.course / "input" / "exams").glob("*")) if p.is_file() and not p.name.startswith(".")]
        if exam_files and not c.evidence:
            lines.append(f"- input/exams/에 파일이 있는데({', '.join(exam_files)}) work/exam_evidence.json이 아직 없다")
        else:
            lines.append("- 없음")
    else:
        solved, explained = defaultdict(list), {}
        for src, rel, dst, part in c.links:
            if rel == "solves":
                solved[dst].append(src + (f"({part})" if part else ""))
            elif rel == "past":
                explained[dst] = src
        for source in c.evidence["sources"]:
            every = [x for x in c.evidence["items"] if x["source"] == source["id"]]
            mine = [x for x in every if x["id"] not in hidden]
            kind = {"exam_paper": "시험지", "review": "후기", "note": "메모"}[source["kind"]]
            lines.append(f"- {source['id']}: {_exam_head(source)} {kind}" + (f" ({source['file']})" if source.get("file") else "")
                         + (f", 문항 {len(every)}개" if every else "") + (f" (범위 밖 {len(every) - len(mine)}개 가림)" if len(mine) < len(every) else ""))
            for item in mine:
                extra = "".join([f" [교수 풀이 {', '.join(solved[item['id']])}]" if item["id"] in solved else "",
                                 f" [해설 {explained[item['id']]}]" if item["id"] in explained else ""])
                lines.append(f"  - {_item_line(item)}{extra}")
        shown_hints = [h for h in c.evidence["hints"] if h["id"] not in hidden]
        if shown_hints:
            lines.append("- 후기 언급")
            for h in shown_hints:
                lines.append(f"  - {h['id']} [{h['about']}] {one_line(h['text'], 80)}")
        referenced = {s.get("file") for s in c.evidence["sources"]}
        loose = [src.path.name for src in input_sources(c.course, ("exams",)) if src.rel not in referenced]
        if loose:
            lines.append(f"- 시험 단서에 아직 옮기지 않은 시험 파일: {', '.join(loose)} (input/exams/에 있는데 출처로 적힌 곳이 없다)")
        if scope is not None:
            lines.append("- (강의 쪽에 이어지지 않은 단서는 범위 안인지 알 수 없어 가리지 않았다)")
        if c.repeats:
            kinds = defaultdict(int)
            for p in c.repeats:
                kinds[p["kind"]] += 1
            lines.append("- 다른 시험끼리 비슷한 문항(재출제·변형 후보) " + ", ".join(
                f"{REPEAT_KO[k]} {n}쌍" for k, n in kinds.items()) + ": xcram repeats <과목 폴더>")
    lines.append("")

    # 교수 풀이
    lines.append("## 교수 풀이")
    if not by_group["solutions"]:
        lines.append("- 없음 (input/solutions/에 교수 풀이·모범답안·채점 기준을 넣으면 풀이 방식을 맞춰 볼 수 있다)")
    for cf in by_group["solutions"]:
        solves = sorted({r for card in cf.cards for r in card.get("solves", [])})
        state = f"카드 {len(cf.cards)}장" if cf.cards else "카드 없음"
        lines.append(f"- {cf.source.path.name} ({state})" + (f": 푸는 문항 {', '.join(solves)}" if solves else ""))
    style = c.course / "work" / "solution_style.md"
    if by_group["solutions"]:
        lines.append(f"- 풀이 스타일 프로파일: {'work/solution_style.md' if style.is_file() else '아직 없다 (references/solutions.md대로 쓴다)'}")
    lines.append("")

    active = [w for w in c.weak if not w.get("resolved")]
    if c.weak:
        lines.append("## 약점 (자주 틀린 것)")
        if len(active) < len(c.weak):
            lines.append(f"- (고쳐진 것 {len(c.weak) - len(active)}건은 뺐다: xcram weak)")
        for w in sorted(active, key=lambda w: (-w.get("seen", 1), w.get("id", ""))):
            where = f", 강의 쪽 {', '.join(w['cards'])}" if w.get("cards") else ""
            lines.append(f"- {w.get('id', '?')} {w.get('topic', '-')}: {w.get('what', '')} ({w.get('seen', 1)}회, 최근 {w.get('last', '?')}{where})")
        lines.append("")

    counts = defaultdict(int)
    for doc in c.docs:
        counts[doc.kind] += 1
    lines.append("## 색인 상태")
    lines.append("- " + ", ".join(f"{KIND_KO[k]} {counts[k]}건" for k in KINDS if counts[k]) if c.docs else "- 색인된 것이 없다")
    todo = [f"{cf.source.stem} {'전체' if not cf.cards else f'{len(cf.todo)}쪽'}" for cf in c.cardfiles if cf.todo or not cf.cards]
    if todo:
        lines.append(f"- 카드를 쓸 차례: {', '.join(todo)} (xcram index <과목 폴더> --todo)")
    stale = [cf.source.stem for cf in c.cardfiles if cf.stale]
    if stale:
        lines.append(f"- 원본이 바뀐 파일: {', '.join(stale)} (카드를 다시 쓴다)")
    if any(cf.cards for cf in c.cardfiles):
        lines.append(f"- {facts_line(c)}")
        lines.append(f"- {audit_line(c)}")
    return "\n".join(lines).rstrip() + "\n"


def cmd_map(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="xcram map", description="과목 지도 (L0)를 다시 만들어 찍는다")
    ap.add_argument("course", type=Path)
    ap.add_argument("--start", action="store_true", help="대화를 시작할 때: 풀이 스타일 프로파일, 학생 설정, 지난 대화 메모까지 찍는다")
    ap.add_argument("--file", help="이 파일의 목차와 그 내용을 물은 시험 단서만 (이름이나 glob: Lecture_6). 지도 전체를 다시 읽지 않아도 된다")
    ap.add_argument("--scope", help="이 범위로 본다 (기본: xcram scope로 정해 둔 범위). all이면 범위 없이 전부")
    ap.add_argument("--budget", type=int, metavar="줄", help="출력 줄 수의 상한. 넘으면 접고 몇 줄을 뺐는지 알린다")
    ap.add_argument("--notes", type=int, default=NOTE_DAYS, metavar="N",
                    help=f"--start: 지난 대화 메모를 최근 N일치만 찍는다 (기본 {NOTE_DAYS}. 0이면 전부). 파일은 그대로 둔다")
    opts = ap.parse_args(argv)
    course = _course(opts.course)
    set_budget(opts.budget)
    if opts.file:
        text = render_file(collect(course), opts.file)
        if text is None:
            known = input_sources(course)
            names = ", ".join(s.path.name for s in known)
            sys.exit(f"오류  '{opts.file}'에 해당하는 강의자료·풀이 파일이 없다.{hint(opts.file, [s.stem for s in known])} 있는 파일: {names or '(없음)'}")
        out(text)
        budget_note()
        return 0
    if opts.scope is not None:
        # 정해 둔 것과 다른 범위로 한 번 본다: 파일은 고치지 않고 그려서 찍기만 한다
        out(render_map(collect(course), load_scope(course, opts.scope)).rstrip())
    else:
        if not is_fresh(course) or not (course / "work" / "course_map.md").is_file():
            build(course)
        out((course / "work" / "course_map.md").read_text(encoding="utf-8").rstrip())
    if opts.start:
        work = course / "work"
        for label, path in (("풀이 스타일 프로파일", work / "solution_style.md"), ("학생 설정", work / "tutor_prefs.json")):
            out(f"\n--- {label} ({path.relative_to(course).as_posix()}) ---")
            out(path.read_text(encoding="utf-8").strip() if path.is_file() else "(아직 없다)")
        path = work / "tutor_notes.md"
        out(f"\n--- 지난 대화 메모 ({path.relative_to(course).as_posix()}) ---")
        if path.is_file():
            text, older = recent_notes(path.read_text(encoding="utf-8"), opts.notes)
            out(text or "(아직 없다)")
            if older:
                out(f"(이보다 앞선 메모 {older}줄은 찍지 않았다. 필요하면 파일을 읽거나 --notes 0)")
        else:
            out("(아직 없다)")
    budget_note()
    return 0


NOTE_DAYS = 5  # map --start가 찍는 메모: 최근 며칠치 (날짜 제목 ## YYYY-MM-DD 단위)


def recent_notes(text: str, days: int) -> tuple[str, int]:
    """메모에서 최근 며칠치만 (찍을 글, 찍지 않은 줄 수). 날짜 제목(## 2026-12-18)으로 나눈다. 제목이 없으면 끝의 40줄."""
    text = text.strip()
    if days <= 0 or not text:
        return text, 0
    lines = text.splitlines()
    heads = [i for i, ln in enumerate(lines) if re.match(r"#{1,3}\s*\d{4}-\d{2}-\d{2}", ln)]
    if not heads:
        keep = lines[-40:]
        return "\n".join(keep), len(lines) - len(keep)
    if len(heads) <= days:
        return text, 0
    start = heads[-days]
    return "\n".join(lines[start:]), sum(1 for ln in lines[:start] if ln.strip())


# ── index ───────────────────────────────────────────────────


def _todo(course: Path, c: Collected, pattern: str | None) -> list[dict]:
    rows = []
    for cf in c.cardfiles:
        src = cf.source
        if pattern and not any(fnmatch.fnmatch(x.lower(), pattern.lower()) for x in (src.stem, src.path.name, src.rel)):
            continue
        if not (cf.todo or cf.errors or cf.stale or not cf.cards):
            continue
        ext = src.extracted(course)
        existing = [p["page"] for p in src.pages or []]
        if not cf.stale:
            pages = cf.todo
        elif cf.changed is not None:
            # 달라진 쪽과, 원래 남아 있던 쪽만. 달라지지 않은 쪽의 카드는 그대로 쓴다
            pages = sorted((set(cf.changed) | set(cf.todo)) & set(existing) - set(cf.merged))
        else:
            pages = [p for p in existing if p not in cf.merged]
        low = {p["page"] for p in src.pages or [] if p.get("low_text")}
        finals = defaultdict(list)
        for page, final in sorted(cf.merged.items()):
            finals[final].append(page)
        rows.append({
            "source": src.rel, "kind": src.kind, "hash": cf.hash, "pages": len(src.pages or []),
            "card_file": cf.path.relative_to(course).as_posix(), "cards": len(cf.cards),
            "text": None if src.is_image or src.pages is None else (ext / "all.txt").relative_to(course).as_posix(),
            "images": src.rel if src.is_image else None if src.pages is None or src.path.suffix.lower() != ".pdf"
            else (ext / "pNNN.png").relative_to(course).as_posix(),
            "todo": pages, "low_text": sorted(low & set(pages)), "garbled": sorted(set(cf.garbled) & set(pages)),
            "merged": [{"pages": ps, "into": final} for final, ps in sorted(finals.items())],
            "removed": sorted(set(cf.changed or []) - set(existing)),
            "state": "errors" if cf.errors else "changed" if cf.stale and cf.changed is not None else "stale" if cf.stale
            else "missing" if not cf.cards else "partial",
        })
    return rows


def cmd_index(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="xcram index", description="카드·시험 단서·문제를 색인한다")
    ap.add_argument("course", type=Path)
    ap.add_argument("--force", action="store_true", help="바뀐 것이 없어도 다시 색인한다")
    ap.add_argument("--todo", action="store_true", help="카드를 써야 할 파일과 쪽을 보여준다")
    ap.add_argument("--file", help="--todo: 이 파일만 (이름이나 glob)")
    ap.add_argument("--audit", type=int, metavar="N", help="카드 N장을 뽑아 원본과 대조할 목록을 만든다 (수치를 글에서 확인하지 못한 카드부터, 나머지는 무작위)")
    ap.add_argument("--seed", type=int, help="--audit의 시드")
    ap.add_argument("--verdict", nargs="+", metavar="ID=판정[:메모]",
                    help="대조 결과를 work/index/audit.json에 적는다. 판정: ok 맞음 | flaw 흠 | wrong 틀림")
    ap.add_argument("--pack", nargs="*", metavar="카드 id",
                    help="대조할 묶음을 한 번에 찍는다: 카드, 원본 쪽의 글, 쪽 이미지 경로, 이어진 문항 원문. "
                         "--audit N과 같이 주면 뽑힌 카드들을, 카드 id를 주면 그 카드들을")
    ap.add_argument("--json", action="store_true")
    opts = ap.parse_args(argv)
    course = _course(opts.course)

    if opts.audit:
        return _audit(course, opts)
    if opts.pack is not None:
        if not opts.pack:
            sys.exit("오류  --pack에 카드 id를 주거나 --audit N과 같이 쓴다")
        c = collect(course)
        status = _pack(course, c, opts.pack)
        # 본 때의 지문을 남긴다: 카드를 고친 뒤에 판정을 적어도 고치기 전의 카드에 대한 판정으로 남는다
        current = {card["id"]: card for cf in c.cardfiles for card in cf.cards}
        seen = [cid for cid in dict.fromkeys(opts.pack) if cid in current]
        if seen:
            audits = load_audits(course)
            audits.append({"date": datetime.date.today().isoformat(), "seed": None,
                           "cards": [{"id": cid, "digest": card_digest(current[cid]), "verdict": "", "note": ""} for cid in seen]})
            _save_audits(course, audits)
            _verdict_hint(course, seen[0])
        return status
    if opts.verdict:
        return _verdict(course, opts)
    fresh = is_fresh(course) and not opts.force
    c = collect(course) if fresh else build(course)
    todo = _todo(course, c, opts.file)

    if opts.todo:
        if opts.json:
            out(json.dumps(todo, ensure_ascii=False, indent=2))
            return 0
        if not todo:
            out("카드를 쓸 파일이 없다.")
        for row in todo:
            why = {"errors": "카드 파일에 오류가 있다 (xcram index가 알려준다)", "stale": "원본이 바뀌었다: 전부 다시 쓴다",
                   "changed": "원본이 바뀌었다: 달라진 쪽의 카드만 다시 쓰고 hash를 고친다 (나머지 카드는 그대로 쓴다)",
                   "missing": "카드 없음", "partial": f"카드 {row['cards']}장, 일부 쪽이 남았다"}[row["state"]]
            out(f"{row['source']}  ({row['pages']}쪽, hash {row['hash']})  {why}")
            out(f"    카드 파일   {row['card_file']}")
            if row["text"]:
                out(f"    글          {row['text']}   (=== p.N === 으로 쪽 구분)")
            if row["images"]:
                out(f"    쪽 이미지   {row['images']}")
            if row["pages"] == 0:
                out("    아직 추출하지 않았다: xcram extract <과목 폴더>")
            elif row["todo"]:
                out(f"    카드를 쓸 쪽 {len(row['todo'])}개: {ranges(row['todo'])}")
                if row["low_text"]:
                    out(f"    그중 글이 적은 쪽(이미지로 볼 것): {ranges(row['low_text'])}")
                if row["garbled"]:
                    out(f"    그중 뽑힌 글이 깨진 쪽(수식·기호는 글을 믿지 말고 이미지로 볼 것): {ranges(row['garbled'])}")
            if row["removed"]:
                out(f"    없어진 쪽(카드를 지운다): {ranges(row['removed'])}")
            if row["merged"]:
                out("    증분 슬라이드로 묶은 쪽(앞 단계라 카드를 쓰지 않는다. 완성된 쪽에 쓴다): "
                    + ", ".join(f"{ranges(m['pages'])} → {m['into']}" for m in row["merged"]))
                out("      (앞 단계에만 있는 그림·내용이 있으면 그 쪽에도 카드를 쓴다. 쓰면 묶음에서 빠진다)")
        _exam_notice(course)
        return 0

    for w in c.warnings:
        out(f"주의  {w}")
    for e in c.errors:
        out(f"오류  {e}")
    counts = defaultdict(int)
    for doc in c.docs:
        counts[doc.kind] += 1
    summary = ", ".join(f"{KIND_KO[k]} {counts[k]}건" for k in KINDS if counts[k]) or "색인된 것이 없다"
    out(f"색인  work/index/index.sqlite  {summary}" + ("  (바뀐 것이 없어 그대로 둠)" if fresh else ""))
    for cf in c.cardfiles:
        n = len(cf.source.pages or [])
        state = "카드 파일 오류" if cf.errors else "카드 없음" if not cf.cards else f"카드 {len(cf.cards)}장" + (
            f", 건너뜀 {len(cf.data.get('skipped', []))}쪽" if cf.data.get("skipped") else "") + (f", 남은 쪽 {len(cf.todo)}" if cf.todo else "")
        out(f"  {cf.source.rel}  {n}쪽  {state}" + ("  (원본이 바뀜)" if cf.stale else ""))
    if todo:
        out(f"카드를 쓸 차례: 파일 {len(todo)}개  → xcram index <과목 폴더> --todo")
    if any(cf.cards for cf in c.cardfiles):
        out(facts_line(c))
        if any(doc.unverified for doc in c.docs):
            out("  → 그 카드들을 쪽 이미지와 견줘 본다 (xcram index <과목 폴더> --audit N 이 이 카드들부터 뽑는다). 맞으면 --verdict로 적으면 표시가 사라진다")
        out(audit_line(c))
    _exam_notice(course)
    out("과목 지도  work/course_map.md  (xcram map)")
    return 1 if c.errors else 0


def _exam_notice(course: Path) -> None:
    exams = [p.name for p in sorted((course / "input" / "exams").glob("*")) if p.is_file() and not p.name.startswith(".")]
    if exams and not (course / "work" / "exam_evidence.json").is_file():
        out(f"시험 자료({', '.join(exams)})가 있는데 work/exam_evidence.json이 없다. 시험 자료는 카드가 아니라 시험 단서로 정리한다 (x-cram의 references/ingest.md 2절)")


def audit_path(course: Path) -> Path:
    return index_dir(course) / "audit.json"


def load_audits(course: Path) -> list[dict]:
    data = _load(audit_path(course), {})
    audits = data.get("audits", []) if isinstance(data, dict) else []
    return [a for a in audits if isinstance(a, dict) and isinstance(a.get("cards"), list)]


def audit_state(c: Collected) -> dict:
    """대조 기록을 지금 카드와 견준다. 카드마다 마지막 판정만 본다."""
    current = {card["id"]: card for cf in c.cardfiles for card in cf.cards}
    last: dict[str, dict] = {}
    for audit in load_audits(c.course):
        for row in audit["cards"]:
            if isinstance(row, dict) and row.get("verdict") in VERDICTS and row.get("id") in current:
                last[row["id"]] = {**row, "date": audit.get("date", "?")}
    state = {"total": len(current), "checked": len(last), "counts": {v: 0 for v in VERDICTS}, "unfixed": [], "changed": [],
             "date": max((r["date"] for r in last.values()), default=None)}
    for cid, row in last.items():
        changed = not same_card(current[cid], row.get("digest"))
        state["counts"][row["verdict"]] += 1
        if row["verdict"] == "wrong" and not changed:
            state["unfixed"].append(cid)  # 틀렸다고 해 놓고 아직 그대로인 카드
        elif row["verdict"] == "ok" and changed:
            state["changed"].append(cid)  # 맞다고 본 뒤에 바뀐 카드: 그 판정은 지금 카드의 것이 아니다
    return state


def audit_line(c: Collected) -> str:
    st = audit_state(c)
    if not st["checked"]:
        return "카드 대조: 기록 없음 (카드가 원본과 맞는지 아무도 견줘 보지 않았다)"
    counts = ", ".join(f"{VERDICTS[v]} {n}" for v, n in st["counts"].items())
    line = f"카드 대조: {st['total']}장 중 {st['checked']}장을 원본과 견줌 ({counts}), 최근 {st['date']}"
    if st["unfixed"]:
        line += f". 틀림인데 아직 고치지 않은 카드: {', '.join(sorted(st['unfixed']))} (이 카드로 답하지 말고 원본을 연다)"
    if st["changed"]:
        line += f". 대조한 뒤 바뀐 카드 {len(st['changed'])}장"
    return line


def facts_line(c: Collected) -> str:
    """사실의 기계 검사 결과 한 줄."""
    flagged = [doc for doc in c.docs if doc.unverified]
    if not c.fact_tokens:
        return "사실 검사: 견줄 수치가 없다"
    missing = sum(len(doc.unverified) for doc in flagged)
    garbled = sum(n for _, n in c.fact_garbled)
    line = f"사실 검사(기계): 카드의 수치 {c.fact_tokens}개 중 {c.fact_tokens - missing - c.fact_audited - garbled}개를 그 쪽의 글에서 찾음"
    if c.fact_audited:
        line += f", {c.fact_audited}개는 글에 없지만 원본과 견준 기록이 있음"
    if flagged:
        line += (f". 못 찾은 것 {missing}개 (카드 {len(flagged)}장: {', '.join(doc.id for doc in flagged[:12])}"
                 + (" …" if len(flagged) > 12 else "") + "). 그림 안의 값이거나 잘못 옮긴 값이다")
    if c.fact_garbled:
        ids = [cid for cid, _ in c.fact_garbled]
        line += (f". 뽑힌 글이 깨진 쪽이라 견주지 못한 것 {garbled}개 (카드 {len(ids)}장: {', '.join(ids[:6])}"
                 + (" …" if len(ids) > 6 else "") + "): 그 값을 쓰려면 쪽 이미지를 본다")
    return line


def _save_audits(course: Path, audits: list[dict]) -> None:
    audit_path(course).parent.mkdir(parents=True, exist_ok=True)
    audit_path(course).write_text(json.dumps({"audits": audits}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _audit(course: Path, opts) -> int:
    c = collect(course)
    cards = [(cf, card) for cf in c.cardfiles for card in cf.cards]
    if not cards:
        out("카드가 없다.")
        return 1
    seed = opts.seed if opts.seed is not None else random.randrange(10_000)
    # 기계 검사로 수치를 확인하지 못한 카드부터 뽑고, 남는 자리를 나머지에서 뽑는다
    rng = random.Random(seed)
    flagged_ids = {doc.id for doc in c.docs if doc.unverified} | {cid for cid, _ in c.fact_garbled}  # 글로 확인 못 한 카드부터 대조한다
    first = [x for x in cards if x[1]["id"] in flagged_ids]
    rest = [x for x in cards if x[1]["id"] not in flagged_ids]
    rng.shuffle(first)
    rng.shuffle(rest)
    picked = (first + rest)[: min(opts.audit, len(cards))]
    unverified_of = {doc.id: doc.unverified for doc in c.docs if doc.unverified}
    rows = []
    for cf, card in picked:
        src = cf.source
        image = src.path if src.is_image else src.extracted(course) / f"p{card['page']:03d}.png"
        rows.append({"id": card["id"], "source": src.rel, "page": card["page"], "printed": cf.labels.label(card["page"]),
                     "image": str(image) if image.is_file() else None, "card": card})
    # 무엇을 견줬는지 남긴다. 판정은 대조한 에이전트가 --verdict로 채운다
    audits = load_audits(course)
    audits.append({"date": datetime.date.today().isoformat(), "seed": seed,
                   "cards": [{"id": card["id"], "digest": card_digest(card), "verdict": "", "note": ""} for _, card in picked]})
    _save_audits(course, audits)
    if opts.json:
        out(json.dumps({"seed": seed, "cards": rows}, ensure_ascii=False, indent=2))
        return 0
    out(f"대조할 카드 {len(rows)}장 (시드 {seed}). 카드를 쓰지 않은 에이전트가 원본 쪽과 견준다:")
    out("  요약이 쪽 내용과 맞는가 / facts의 수치·식·정의가 원문 그대로인가 / 그림 전사에 빠지거나 지어낸 것이 없는가 / printed가 슬라이드에 찍힌 번호인가")
    if opts.pack is not None:
        _pack(course, c, [row["id"] for row in rows])
        _verdict_hint(course, rows[0]["id"])
        return 0
    for row in rows:
        out(f"\n{row['id']}  {row['source']} {cf_where(row)}"
            + (f"   ← 글에서 확인 안 된 수치: {', '.join(unverified_of[row['id']])}" if row["id"] in unverified_of else ""))
        out(f'    카드    xcram card "{course.as_posix()}" "{row["id"]}"')
        out(f'    원본    xcram page "{course.as_posix()}" "{row["id"]}"' + (f"   이미지 {row['image']}" if row["image"] else ""))
    out("\n(카드와 원본을 한 번에 보려면 --pack을 붙인다: xcram index <과목 폴더> --pack <카드 id> …)")
    _verdict_hint(course, rows[0]["id"])
    return 0


def _verdict_hint(course: Path, first_id: str) -> None:
    out("\n다 견줬으면 판정을 적는다 (ok 맞음 | flaw 흠 | wrong 틀림. 메모는 무엇이 다른지):")
    out(f'    xcram index "{course.as_posix()}" --verdict "{first_id}=ok" "<id>=flaw:그림 전사에 표의 3행이 빠짐" …')


def _pack(course: Path, c: Collected, ids: list[str]) -> int:
    """대조용 묶음: 카드, 원본 쪽의 글, 쪽 이미지 경로, 이어진 문항 원문을 나란히 찍는다 (card, page를 따로 부르지 않게)."""
    by_id = {card["id"]: (cf, card) for cf in c.cardfiles for card in cf.cards}
    docs = {d.id: d for d in c.docs}
    items = {x["id"]: x for key in ("items", "hints") for x in (c.evidence or {}).get(key, [])}
    status = 0
    text_cache: dict[str, dict[int, str]] = {}
    for cid in ids:
        if cid not in by_id:
            out(f"\n[{cid}] 그런 카드가 없다.{hint(cid, by_id)}")
            status = 1
            continue
        cf, card = by_id[cid]
        src, doc = cf.source, docs[cid]
        texts = text_cache.setdefault(src.rel, src.texts(course))
        text = texts.get(card["page"], "")
        out(f"\n━━ {cid}  {src.rel} {cf.labels.where(card['page'])} ━━")
        out("[카드]")
        if "printed" in card:
            out(f"printed: {card['printed']}")
        for label, value in doc.show:
            if not value or label in ("물은 시험 단서", "푸는 문항", "토픽"):
                continue
            if isinstance(value, list):
                out(f"{label}:")
                for v in value:
                    out(f"  - {v}")
            else:
                out(f"{label}: {value}" if "\n" not in value else f"{label}:\n" + "\n".join("  " + ln for ln in value.splitlines()))
        out(f"[원본 쪽의 글] (글자 {len(text)}자)")
        out(text or "(뽑힌 글이 없다)")
        image = src.path if src.is_image else src.extracted(course) / f"p{card['page']:03d}.png"
        info = next((p for p in src.pages or [] if p["page"] == card["page"]), {})
        why = (f"뽑힌 글이 깨져 있다({cf.garbled[card['page']]}): 이미지로 견준다" if card["page"] in cf.garbled
               else "글이 적은 쪽: 이미지로 견준다" if info.get("low_text") or card.get("needs_original") or card.get("figure") or card.get("transcript")
               else "글로 견주고, 그림·표·찍힌 쪽 번호는 이미지로 확인한다")
        out(f"[쪽 이미지] {image if image.is_file() else '(없다)'}  ← {why}")
        refs = [("물은 시험 단서", r) for r in card.get("evidence", [])] + [("푸는 문항", r) for r in card.get("solves", [])]
        if refs:
            out("[이어진 문항 원문] (이 쪽이 그 문항의 내용을 다루는지도 본다)")
        for what, ref in refs:
            base, part = split_ref(ref)
            item = items.get(base)
            if item is None:
                out(f"- {ref}: 시험 단서에 없다")
                continue
            body = item.get("text", "")
            if part and (picked := pick_part(body, part)):
                body = "\n".join(x for x in picked if x)
            out(f"- {what} {ref}:")
            for line in body.splitlines():
                out(f"    {line}")
    return status


def cf_where(row: dict) -> str:
    return f"p.{row['printed']}" + (f" (PDF {row['page']}쪽)" if row["printed"] != str(row["page"]) else "")


def _verdict(course: Path, opts) -> int:
    c = collect(course)
    current = {card["id"]: card_digest(card) for cf in c.cardfiles for card in cf.cards}
    audits = load_audits(course)
    today = datetime.date.today().isoformat()
    extra = None  # --audit가 뽑지 않은 카드를 견줬을 때 쌓는 묶음
    status = 0
    for arg in opts.verdict:
        m = re.fullmatch(r"(.+?)=(ok|flaw|wrong)(?::(.*))?", arg, flags=re.S)
        if not m:
            out(f"오류  '{arg}': <카드 id>=ok|flaw|wrong[:메모] 꼴로 적는다")
            status = 1
            continue
        cid, verdict, memo = m.group(1), m.group(2), (m.group(3) or "").strip()
        if cid not in current:
            out(f"오류  {cid}: 그런 카드가 없다")
            status = 1
            continue
        # 판정이 아직 비어 있는 가장 최근 기록을 채운다. 없으면 오늘 날짜의 새 묶음에 적는다
        row = next((r for a in reversed(audits) for r in a["cards"] if isinstance(r, dict) and r.get("id") == cid and not r.get("verdict")), None)
        if row is None:
            if extra is None:
                extra = {"date": today, "seed": None, "cards": []}
                audits.append(extra)
            row = {"id": cid, "digest": current[cid]}
            extra["cards"].append(row)
        row.update(verdict=verdict, note=memo)
        out(f"적음  {cid}: {VERDICTS[verdict]}" + (f" ({memo})" if memo else ""))
    _save_audits(course, audits)
    out(audit_line(collect(course)))
    return status


def cmd_audit(argv: list[str]) -> int:
    """xcram audit: 카드 대조를 한 명령으로 (xcram index의 --audit / --pack / --verdict와 같다)."""
    ap = argparse.ArgumentParser(prog="xcram audit", description="카드를 원본과 견준다: 뽑기, 묶음 보기, 판정 적기")
    ap.add_argument("course", type=Path)
    ap.add_argument("n", nargs="?", type=int, help="뽑을 카드 수 (수치를 글에서 확인하지 못한 카드부터)")
    ap.add_argument("--seed", type=int)
    ap.add_argument("--pack", nargs="*", metavar="카드 id", help="카드·원본 쪽의 글·이미지 경로·이어진 문항 원문을 한 번에. id가 없으면 뽑힌 카드들")
    ap.add_argument("--verdict", nargs="+", metavar="ID=판정[:메모]", help="판정을 적는다: ok 맞음 | flaw 흠 | wrong 틀림")
    ap.add_argument("--json", action="store_true")
    opts = ap.parse_args(argv)
    rest = [str(opts.course)]
    if opts.n:
        rest += ["--audit", str(opts.n)] + (["--seed", str(opts.seed)] if opts.seed is not None else [])
    if opts.pack is not None:
        rest += ["--pack", *opts.pack]
    if opts.verdict:
        rest += ["--verdict", *opts.verdict]
    if opts.json:
        rest.append("--json")
    if len(rest) == 1 or rest[1:] == ["--json"]:
        c = collect(_course(opts.course))
        out(facts_line(c))
        out(audit_line(c))
        out("뽑아서 보기: xcram audit <과목 폴더> 5 --pack   /   판정 적기: xcram audit <과목 폴더> --verdict <id>=ok …")
        return 0
    return cmd_index(rest)


# ── search ──────────────────────────────────────────────────


def parse_query(query: str) -> list[str]:
    """질의를 낱말(따옴표로 묶으면 구)로 나눈다. OR/AND는 버린다 (낱말 중 하나라도 맞으면 나오고, 많이 맞을수록 위로 온다)."""
    terms = []
    for phrase, word in re.findall(r'"([^"]+)"|(\S+)', query):
        term = (phrase or word).strip().strip("?!.,;:()[]{}'`").casefold()
        if phrase == "" and term in ("or", "and", "|"):
            continue
        if len(term) >= 2 and term not in terms:
            terms.append(term)
    return terms


def aliases_path(course: Path) -> Path:
    return course / "work" / "aliases.json"


def load_aliases(course: Path) -> list[list[str]]:
    """같은 것을 가리키는 말의 묶음들 (work/aliases.json). 에이전트가 채우고, 검색이 질의어를 묶음의 다른 말로도 넓혀 찾는다."""
    data = _load(aliases_path(course), {})
    groups = data.get("groups", []) if isinstance(data, dict) else []
    return [[str(x).strip() for x in g if str(x).strip()] for g in groups if isinstance(g, list)]


def _variants(term: str, aliases: list[list[str]] = ()) -> list[tuple[str, float]]:
    """(찾을 꼴, 점수 배율). 한글 낱말 끝의 조사를 뗀 꼴도 낮은 배율로 찾는다. 동의어 묶음에 든 말이면 묶음의 다른 말로도 찾는다."""
    found = [(term, 1.0)]
    if " " not in term and "\uac00" <= term[-1] <= "\ud7a3":
        for p in PARTICLES:
            if term.endswith(p) and len(term) - len(p) >= 2:
                found.append((term[: -len(p)], 0.8))
                break
    forms = {f for f, _ in found}
    for group in aliases:
        folded = [x.casefold() for x in group]
        if forms & set(folded):
            found += [(x, 0.9) for x in folded if x not in forms and len(x) >= 2]
    return list(dict.fromkeys(found))


def _saturate(tf: float) -> float:
    return tf * (K1 + 1) / (tf + K1)


def search(course: Path, query: str, kinds: list[str] | None = None, topic: str | None = None,
           file: str | None = None, k: int = 8, scope: Scope | None = None, terms: list[str] | None = None,
           info: dict | None = None) -> list[dict]:
    """색인에서 찾는다. scope: 범위 밖은 뺀다 / terms: 질의 대신 낱말 목록을 직접 준다 / info: 가린 건수 등을 채워 돌려준다."""
    con = open_db(course)
    aliases = load_aliases(course)
    try:
        trigram = (con.execute("SELECT value FROM meta WHERE key='trigram'").fetchone() or ("0",))[0] == "1"
        hidden = hidden_ids(con.execute("SELECT id, kind, file, page, label FROM docs").fetchall(),
                            con.execute("SELECT src, rel, dst, part FROM links").fetchall(), scope)
        hidden_rows = set()
        docs = {}
        for rowid, did, kind, fname, page, title, line, topics, needs, label in con.execute(
                "SELECT rowid, id, kind, file, page, title, line, topics, needs_original, label FROM docs"):
            topics = json.loads(topics)
            if kinds and kind not in kinds:
                continue
            if topic and topic not in topics:
                continue
            if file and not any(fnmatch.fnmatch(x.lower(), file.lower()) for x in (fname, Path(fname).stem)):
                continue
            if did in hidden:
                hidden_rows.add(rowid)
                continue
            docs[rowid] = {"id": did, "kind": kind, "file": fname, "page": page, "printed": label, "title": title, "line": line,
                           "topics": topics, "needs_original": bool(needs)}
        total = con.execute("SELECT count(*) FROM docs").fetchone()[0]
        terms = list(dict.fromkeys(t.casefold() for t in terms if len(t) >= 2)) if terms is not None else parse_query(query)
        cols = ", ".join(FIELDS)
        cache: dict[int, list[str]] = {}
        everything = False

        def fields_of(rowids=None) -> dict[int, list[str]]:
            """쪽별 글(소문자). rowids가 없으면 전부."""
            nonlocal everything
            if rowids is None:
                if not everything:
                    for row in con.execute(f"SELECT rowid, {cols} FROM fts"):
                        cache[row[0]] = [str(x or "").casefold() for x in row[1:]]
                    everything = True
                return cache
            missing = [r for r in rowids if r not in cache]
            for i in range(0, len(missing), 500):
                chunk = missing[i : i + 500]
                for row in con.execute(f"SELECT rowid, {cols} FROM fts WHERE rowid IN ({','.join('?' * len(chunk))})", chunk):
                    cache[row[0]] = [str(x or "").casefold() for x in row[1:]]
            return {r: cache[r] for r in rowids if r in cache}

        scores, matched = defaultdict(float), defaultdict(set)
        for i, term in enumerate(terms):
            best: dict[int, float] = {}
            for variant, scale in _variants(term, aliases):
                if trigram and len(variant) >= 3:
                    phrase = '"' + variant.replace('"', '""') + '"'
                    rows = fields_of([r[0] for r in con.execute("SELECT rowid FROM fts WHERE fts MATCH ?", (phrase,))])
                    floor = WEIGHTS[-1]  # 색인은 찾았는데 글자 접기 차이로 세지 못한 경우
                else:
                    # trigram은 세 글자부터 걸린다. 두 글자 낱말("캐시", "PC")은 훑어서 찾는다
                    rows, floor = fields_of(), 0.0
                tfs = {rowid: sum(w * min(f.count(variant), 3) for w, f in zip(WEIGHTS, fields)) or floor
                       for rowid, fields in rows.items()}
                tfs = {rowid: tf for rowid, tf in tfs.items() if tf}
                # 흔한 낱말일수록 낮게, 제목·키워드에 있을수록 높게 (bm25의 꼴. 쪽 길이는 비슷하다고 보고 뺀다)
                idf = math.log(1 + (total - len(tfs) + 0.5) / (len(tfs) + 0.5))
                for rowid, tf in tfs.items():
                    best[rowid] = max(best.get(rowid, 0.0), idf * _saturate(tf) * scale)
            for rowid, score in best.items():
                scores[rowid] += score
                matched[rowid].add(i)
    finally:
        con.close()
    if info is not None:
        info["hidden_hits"] = len(hidden_rows & set(scores))
        info["hidden"] = len(hidden)
    results = []
    for rowid, score in scores.items():
        if rowid in docs:
            # 질의의 낱말을 많이 맞힌 문서를 위로
            coverage = len(matched[rowid]) / max(len(terms), 1)
            results.append({**docs[rowid], "score": round(score * (0.4 + 0.6 * coverage), 2),
                            "matched": [terms[i] for i in sorted(matched[rowid])]})
    results.sort(key=lambda r: (-r["score"], r["id"]))
    return results[:k]


def _where(page, label) -> str:
    """' p.43 (PDF 42쪽)'. 찍힌 번호가 PDF 쪽과 같으면 ' p.43'."""
    if not page:
        return ""
    label = label or str(page)
    return f" p.{label}" + (f" (PDF {page}쪽)" if label != str(page) else "")


def cmd_search(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="xcram search", description="색인에서 찾는다. 짧은 행만 돌려준다")
    ap.add_argument("course", type=Path)
    ap.add_argument("query", nargs="+", help="찾을 낱말들. 하나라도 맞으면 나오고 많이 맞을수록 위. 구는 따옴표로 묶는다")
    ap.add_argument("--kind", nargs="+", choices=KINDS, help="종류: lecture 강의 카드, solution 교수 풀이, exam 시험 문항, hint 후기 언급, question 문제·기출 해설, summary 요약")
    ap.add_argument("--topic", help="이 토픽 id가 달린 것만")
    ap.add_argument("--file", help="이 파일만 (이름이나 glob: 'Lecture_4*')")
    ap.add_argument("-k", type=int, default=8, help="돌려줄 행 수 (기본 8)")
    ap.add_argument("--scope", help="이 범위로 본다 (기본: xcram scope로 정해 둔 범위). all이면 범위 없이 전부")
    ap.add_argument("--first", action="store_true", help="낱말마다 강의자료에서 처음 나오는 쪽을 찾는다 (선행 개념이 어디서 시작하는지)")
    ap.add_argument("--json", action="store_true")
    opts = ap.parse_args(argv)
    course = _course(opts.course)
    query = " ".join(opts.query)
    if opts.first:
        return _first_seen(course, query, opts.json)
    scope, info = load_scope(course, opts.scope), {}
    results = search(course, query, opts.kind, opts.topic, opts.file, opts.k, scope=scope, info=info)
    if opts.json:
        out(json.dumps(results, ensure_ascii=False, indent=2))
        return 0
    if scope is not None and info["hidden_hits"]:
        if not results:
            out(f"범위 {scope.name} 안에는 결과가 없다. 범위 밖에 {info['hidden_hits']}건이 있다: 같은 명령에 --scope all을 붙여 다시 찾는다 "
                "(그것으로 답할 때는 범위 밖이라고 밝힌다).")
            return 0
        out(f"(범위 {scope.name}: 이 질의에 맞는 범위 밖 {info['hidden_hits']}건을 가렸다. 전부 보려면 --scope all)")
    if not results:
        out("결과 없음. 동의어를 한국어·영어로 넓히거나(예: 비트밴딩 bit-band alias) 낱말을 줄여 다시 찾는다."
            " 자주 쓰는 동의어는 xcram alias로 묶어 두면 검색이 알아서 넓힌다.")
        return 0
    width = max(len(r["id"]) for r in results)
    for r in results:
        where = r["file"] + _where(r["page"], r["printed"])
        flag = "  [원본 필요]" if r["needs_original"] else ""
        out(f"{r['score']:6.2f}  {r['id']:<{width}}  {r['kind']:<8}  {where}  {r['title']} | {one_line(r['line'], 90)}{flag}")
    return 0


def natural_key(name: str) -> list:
    """Lecture_2 < Lecture_10 이 되게 숫자를 수로 견준다."""
    return [int(x) if x.isdigit() else x.lower() for x in re.split(r"(\d+)", name)]


def _first_seen(course: Path, query: str, as_json: bool) -> int:
    """낱말마다 강의자료에서 처음 나오는 쪽. 파일은 이름 순(숫자는 수로), 쪽은 앞에서부터."""
    con = open_db(course)
    aliases = load_aliases(course)
    try:
        rows = con.execute(f"SELECT d.id, d.file, d.page, d.label, d.title, {', '.join('f.' + x for x in FIELDS)} "
                           "FROM docs d JOIN fts f ON f.rowid = d.rowid WHERE d.kind = 'lecture'").fetchall()
    finally:
        con.close()
    rows.sort(key=lambda r: (natural_key(r[1]), r[2] or 0))
    found = []
    for term in parse_query(query):
        forms = [v for v, _ in _variants(term, aliases)]
        hit = next((r for r in rows if any(f in str(x or "").casefold() for x in r[5:] for f in forms)), None)
        count = sum(1 for r in rows if any(f in str(x or "").casefold() for x in r[5:] for f in forms))
        found.append({"term": term, "id": hit[0] if hit else None, "file": hit[1] if hit else None, "page": hit[2] if hit else None,
                      "printed": hit[3] if hit else None, "title": hit[4] if hit else None, "cards": count})
    if as_json:
        out(json.dumps(found, ensure_ascii=False, indent=2))
        return 0
    for f in found:
        if f["id"] is None:
            out(f"{f['term']}: 강의 카드에 없다")
        else:
            out(f"{f['term']}: 처음 나오는 곳 {f['id']}  {f['file']}{_where(f['page'], f['printed'])}  {one_line(f['title'], 60)}  (모두 {f['cards']}장에 나온다)")
    return 0


# ── card ────────────────────────────────────────────────────

LINK_LABEL = {
    "evidence": "이 내용을 다루는 강의 쪽", "solves": "교수 풀이", "past": "기출 해설", "modeled_on": "이 문항을 바탕으로 만든 문제",
    "cites": "이 쪽을 근거로 한 문제", "repeat": "비슷한 다른 시험 문항 (재출제·변형 후보. 같은 것을 묻는지는 읽고 정한다)",
}


def cmd_card(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="xcram card", description="카드 전체 (L1). 시험 문항·문제·요약 id도 된다")
    ap.add_argument("course", type=Path)
    ap.add_argument("ids", nargs="+", help="xcram search가 돌려준 id")
    ap.add_argument("--part", help="시험 문항의 소문항 하나만: 공통 발문과 그 소문항, 그 소문항에 이어진 것만 찍는다 (--part j)")
    ap.add_argument("--budget", type=int, metavar="줄", help="출력 줄 수의 상한. 넘으면 접고 몇 줄을 뺐는지 알린다")
    ap.add_argument("--kind", nargs="+", choices=KINDS,
                    help="이 종류만 연다. 다른 종류의 id는 열지 않고, 이어진 것도 이 종류만 보인다 (가리고 푸는 쪽: --kind lecture solution summary)")
    ap.add_argument("--json", action="store_true")
    opts = ap.parse_args(argv)
    course = _course(opts.course)
    con = open_db(course)
    scope = load_scope(course)
    set_budget(None if opts.json else opts.budget)
    allowed = set(opts.kind or KINDS)
    kinds_of = dict(con.execute("SELECT id, kind FROM docs").fetchall()) if opts.kind else {}
    status, payload = 0, []
    try:
        outside = hidden_ids(con.execute("SELECT id, kind, file, page, label FROM docs").fetchall(),
                             con.execute("SELECT src, rel, dst, part FROM links").fetchall(), scope)
        for did in opts.ids:
            row = con.execute("SELECT id, kind, file, page, data, label FROM docs WHERE id = ?", (did,)).fetchone()
            if row is None:
                near = [r[0] for r in con.execute("SELECT id FROM docs WHERE id LIKE ? ORDER BY id LIMIT 6", (f"%{did}%",))] \
                    or close(did, [r[0] for r in con.execute("SELECT id FROM docs")])
                out(f"[{did}] 색인에 없다." + (f" 비슷한 id: {', '.join(near)}" if near else " xcram search로 id를 찾는다."))
                status = 1
                continue
            did, kind, fname, page, data, label = row
            if kind not in allowed:
                out(f"[{did}] {kind}: 여기서는 열지 않는다 (--kind {' '.join(opts.kind)}만 연다)")
                status = 1
                continue
            data = json.loads(data)
            base = re.sub(r"(#p\d+)#\d+$", r"\1", did)
            incoming: dict[str, dict[str, list[str]]] = defaultdict(dict)  # 관계 → {어디서: [소문항 …]}
            for src, rel, part in con.execute("SELECT src, rel, part FROM links WHERE dst IN (?, ?) ORDER BY src", (did, base)):
                if opts.kind and (kinds_of.get(src) or kinds_of.get(re.sub(r"(#p\d+)#\d+$", r"\1", src)) or kinds_of.get(src.split("#")[0])) not in allowed:
                    continue  # 열 수 없는 종류는 이어진 것으로도 보이지 않는다 (가리고 푸는 쪽에 문제·해설이 드러나지 않게)
                parts = incoming[rel].setdefault(src, [])
                if part and part not in parts:
                    parts.append(part)
            part_note = ""
            if opts.part:
                picked = pick_part(data["raw"].get("text", ""), opts.part) if kind == "exam" else None
                if picked is None:
                    note(f"({did}: 소문항 '{opts.part}'를 원문에서 찾지 못해 전체를 보여준다. 소문항은 줄머리의 표시로 찾는다: a. / (2) / ㄴ.)")
                else:
                    stem, text = picked
                    data["show"] = [[lab, (f"{stem}\n{text}" if stem else text) if lab == "원문" else val] for lab, val in data["show"]
                                    if lab != "키워드"]  # 키워드는 문항 전체의 것이라 소문항 하나에는 맞지 않는다
                    data["raw"] = {**data["raw"], "part": opts.part, "text": f"{stem}\n{text}" if stem else text}
                    # 이 소문항에 이어진 것과, 소문항을 적지 않은(문항 전체에 대한) 것만 남긴다
                    incoming = {rel: kept for rel, srcs in incoming.items()
                                if (kept := {src: parts for src, parts in srcs.items() if not parts or opts.part in parts})}
                    part_note = f" · 소문항 {opts.part}만"
            if opts.json:
                payload.append({"id": did, "kind": kind, **({"printed": label} if label and page else {}), **data["raw"],
                                "linked_from": {rel: [{"id": src, "parts": parts} for src, parts in srcs.items()] for rel, srcs in incoming.items()}})
                continue
            out(f"[{did}] {kind}" + (f" · {fname}" if fname else "") + _where(page, label) + part_note
                + (f" · 범위({scope.name}) 밖" if did in outside else ""))
            for label, value in data["show"]:
                if not value:
                    continue
                if isinstance(value, list):
                    out(f"{label}:")
                    for v in value:
                        out(f"  - {v}")
                elif "\n" in value:
                    out(f"{label}:")
                    for line in value.splitlines():
                        out(f"  {line}")
                else:
                    out(f"{label}: {value}")
            for rel, srcs in incoming.items():
                if rel == "repeat":
                    out(f"{LINK_LABEL[rel]}:")
                    for src, parts in sorted(srcs.items()):
                        other, other_part = split_ref(src)
                        title = con.execute("SELECT title FROM docs WHERE id = ?", (other,)).fetchone()
                        out(f"  - {other}" + (f" (소문항 {other_part})" if other_part else "")
                            + (f" ↔ 이 문항의 소문항 {', '.join(parts)}" if parts else "") + (f"  {one_line(title[0], 60)}" if title else ""))
                    continue
                # 이어진 것이 무엇인지 제목까지 보여준다 (어느 것을 열지 고를 수 있게)
                rows = con.execute(f"SELECT id, title, page, label FROM docs WHERE id IN ({','.join('?' * len(srcs))})", list(srcs)).fetchall()
                titles = {r[0]: r[1] for r in rows}
                # 찍힌 번호가 PDF 쪽과 다른 것은 근거에 달 번호를 같이 보여준다 (카드 id의 #pN은 PDF 쪽이다)
                printed = {r[0]: f" [p.{r[3]}]" for r in rows if r[2] and r[3] and r[3] != str(r[2])}
                out(f"{LINK_LABEL[rel]}:")
                # 소문항이 적힌 것은 소문항 순으로 (T/F 묶음에서 "e는 어느 쪽?"을 바로 찾게)
                for src, parts in sorted(srcs.items(), key=lambda x: (not x[1], x[1], x[0])):
                    out(f"  - {src}{printed.get(src, '')}" + (f" (소문항 {', '.join(parts)})" if parts else "")
                        + (f"  {one_line(titles[src], 60)}" if titles.get(src) else ""))
            out()
    finally:
        con.close()
    if opts.json:
        out(json.dumps(payload, ensure_ascii=False, indent=2))
    budget_note()
    return status


# ── page ────────────────────────────────────────────────────


def split_pages(text: str) -> dict[int, str]:
    parts = re.split(r"^=== p\.(\d+) ===\n", text, flags=re.M)
    return {int(parts[i]): parts[i + 1].strip() for i in range(1, len(parts) - 1, 2)}


def _find_source(course: Path, name: str) -> Source | None:
    wanted = name.replace("\\", "/").casefold()
    sources = input_sources(course, PAGE_GROUPS)
    for test in (lambda s: s.rel.casefold() == wanted, lambda s: s.path.name.casefold() == wanted,
                 lambda s: s.stem.casefold() == wanted, lambda s: fnmatch.fnmatch(s.path.name.casefold(), wanted)):
        hits = [s for s in sources if test(s)]
        if hits:
            # 같은 이름이 여러 분류에 있으면 강의자료가 먼저다
            return hits[0]
    return None


def _page_numbers(args: list[str]) -> list[int]:
    pages = []
    for arg in args:
        m = re.fullmatch(r"p?(\d+)(?:[-~](\d+))?", arg)
        if not m:
            sys.exit(f"오류  쪽 번호가 아니다: {arg}  (예: 21, 21-23)")
        a, b = int(m.group(1)), int(m.group(2) or m.group(1))
        pages += range(a, b + 1)
    return list(dict.fromkeys(pages))


def cmd_page(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="xcram page", description="원본 쪽의 글과 쪽 이미지 경로 (L2)")
    ap.add_argument("course", type=Path)
    ap.add_argument("target", help="파일 이름(확장자 없어도 된다) 또는 카드 id (Lecture_4#p21)")
    ap.add_argument("pages", nargs="*", help="쪽 번호들 (21, 21-23): 슬라이드에 찍힌 번호. 카드 id를 줬으면 없어도 된다")
    ap.add_argument("--pdf", action="store_true", help="쪽 번호를 PDF의 쪽으로 읽는다")
    ap.add_argument("--json", action="store_true")
    opts = ap.parse_args(argv)
    course = _course(opts.course)
    name, pages = opts.target, _page_numbers(opts.pages)
    as_pdf = opts.pdf
    m = re.fullmatch(r"(.+?)#p(\d+)(#\d+)?", name)
    if m:
        name = m.group(1)
        if not pages:
            pages, as_pdf = [int(m.group(2))], True  # 카드 id의 쪽은 PDF의 쪽이다
    src = _find_source(course, name)
    if src is None:
        known = input_sources(course, PAGE_GROUPS)
        names = ", ".join(s.path.name for s in known)
        sys.exit(f"오류  '{name}'에 해당하는 입력 파일이 없다.{hint(name, [s.stem for s in known])} 있는 파일: {names or '(없음)'}")
    if src.pages is None:
        sys.exit(f"오류  {src.rel}: 아직 추출하지 않았다 (xcram extract <과목 폴더>)")
    if not pages:
        sys.exit(f"오류  쪽 번호를 준다 ({src.path.name}은 {len(src.pages)}쪽)")
    texts = {} if src.is_image else split_pages((src.extracted(course) / "all.txt").read_text(encoding="utf-8"))
    info = {p["page"]: p for p in src.pages}
    card_list = [c for c in (_load(src.card_path(course), {}) or {}).get("cards", []) if isinstance(c, dict)] \
        if src.group in CARD_GROUPS else []
    cards = {c["page"]: c for c in card_list if isinstance(c.get("page"), int)}
    labels = PageLabels(card_list)
    if not as_pdf:
        # 찍힌 번호 → PDF의 쪽
        pages = list(dict.fromkeys(p for n in pages for p in (labels.pdf_pages(str(n)) or [n])))
    merged = overlay_groups(texts, info) if src.group == "lectures" else {}
    rows, status = [], 0
    for page in pages:
        if page not in info:
            note(f"{src.path.name}: PDF {page}쪽은 없다 (1-{len(src.pages)}쪽)")
            status = 1
            continue
        image = src.path if src.is_image else src.extracted(course) / f"p{page:03d}.png"
        text = texts.get(page, "")
        broken = garbled(text)
        rows.append({"file": src.rel, "page": page, "printed": labels.label(page), "chars": len(text), "text": text,
                     "image": str(image) if image.is_file() else None, "garbled": broken, "merged_into": merged.get(page),
                     "look_at_image": bool(broken or info[page].get("low_text") or src.group == "exams"
                                           or cards.get(page, {}).get("needs_original"))})
    if opts.json:
        out(json.dumps(rows, ensure_ascii=False, indent=2))
        return status
    for row in rows:
        out(f"=== {src.rel}{_where(row['page'], row['printed'])} (글자 {row['chars']}자) ===")
        out(row["text"] or "(뽑힌 글이 없다)")
        if row["merged_into"]:
            out(f"(증분 슬라이드의 앞 단계다. 완성된 쪽은 PDF {row['merged_into']}쪽이고 카드도 그 쪽에 있다)")
        if row["image"]:
            why = (f"  ← 뽑힌 글이 깨지거나 흩어져 있다({row['garbled']}). 수식·기호·표는 글을 믿지 말고 이미지를 본다" if row["garbled"]
                   else "  ← 글만으로는 모자란 쪽이다. 이미지를 본다" if row["look_at_image"] else "  (그림·표·수식을 확인할 때만 본다)")
            out(f"쪽 이미지: {row['image']}{why}")
            halves = [Path(row["image"]).with_name(Path(row["image"]).stem + f"-{side}.png") for side in "LR"]
            if all(h.is_file() for h in halves):
                out(f"2단 쪽: 왼쪽 단 {halves[0]}, 오른쪽 단 {halves[1]} (이 순서로 읽는다)")
        out()
    if len(rows) > MAX_PAGES:
        note(f"(원본 {len(rows)}쪽을 열었다. 질문 하나에 {MAX_PAGES}쪽까지가 기준이다)")
    return status


# ── weak ────────────────────────────────────────────────────


def weak_path(course: Path) -> Path:
    return course / "work" / "weak_points.json"


def load_weak(course: Path) -> list[dict]:
    data = _load(weak_path(course), {})
    items = data.get("items", []) if isinstance(data, dict) else []
    return [w for w in items if isinstance(w, dict)]


def cmd_weak(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="xcram weak", description="약점 기록 (work/weak_points.json). 튜터가 쌓고 x-cram이 새 회차에 반영한다")
    ap.add_argument("course", type=Path)
    sub = ap.add_subparsers(dest="action")
    add = sub.add_parser("add", help="새 약점을 적는다 (학생의 실수를 확인했을 때만)")
    add.add_argument("--card", nargs="+", metavar="카드 id", default=[],
                     help="그 내용을 다루는 강의 쪽의 카드 id (Lecture_4#p21). 나중에 토픽 지도가 생기거나 바뀌어도 x-cram이 쪽으로 토픽을 찾는다")
    add.add_argument("--topic", help="토픽 id. 지도에 '토픽' 절이 있을 때만 준다. 없으면 --card에서 정해진다")
    add.add_argument("--what", required=True, help="무엇을 틀렸는지 한 줄")
    add.add_argument("--example", help="어디서 봤는지 (예: '2022 중간 5번 풀이 첨삭')")
    seen = sub.add_parser("seen", help="같은 실수를 또 봤다: 횟수를 늘린다")
    seen.add_argument("id")
    seen.add_argument("--card", nargs="+", metavar="카드 id", default=[], help="이번에 본 강의 쪽 (앞의 것에 더한다)")
    seen.add_argument("--example")
    done = sub.add_parser("resolved", help="고쳐졌다: 학생이 같은 유형을 도움 없이 맞게 풀었다. 기록은 남고 새 회차 배정에서는 빠진다")
    done.add_argument("id")
    done.add_argument("--example", help="어디서 확인했는지")
    opts = ap.parse_args(argv)
    course = _course(opts.course)
    items = load_weak(course)
    today = datetime.date.today().isoformat()

    def save() -> None:
        weak_path(course).parent.mkdir(parents=True, exist_ok=True)
        weak_path(course).write_text(json.dumps({"items": items}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    def check_cards(cards: list[str]) -> dict[str, list[str]]:
        """카드 id가 색인에 있는지 보고, 카드마다 붙어 있는 토픽을 돌려준다."""
        if not cards:
            return {}
        con = open_db(course)
        try:
            found = {cid: json.loads(row[0]) for cid in cards
                     if (row := con.execute("SELECT topics FROM docs WHERE id = ? AND kind IN ('lecture', 'solution')", (cid,)).fetchone())}
        finally:
            con.close()
        missing = [cid for cid in cards if cid not in found]
        if missing:
            con2 = open_db(course)
            try:
                known_cards = [r[0] for r in con2.execute("SELECT id FROM docs WHERE kind IN ('lecture', 'solution')")]
            finally:
                con2.close()
            sys.exit(f"오류  카드가 없다: {', '.join(missing)}.{hint(missing[0], known_cards)}  (xcram search가 돌려준 강의 카드 id를 그대로 준다)")
        return found

    if opts.action == "add":
        topics_of = check_cards(opts.card)
        if not opts.topic and not opts.card:
            sys.exit("오류  --card(그 내용을 다루는 강의 카드 id)나 --topic 중 하나는 준다")
        # 토픽을 주지 않았으면 카드에 붙은 것을 쓴다. 이 이름은 임시다: x-cram은 cards의 쪽으로 토픽을 다시 찾는다
        topic = opts.topic or next((t for cid in opts.card for t in topics_of[cid]), "-")
        numbers = [int(m.group(1)) for w in items if (m := re.fullmatch(r"w-(\d+)", str(w.get("id", ""))))]
        item = {"id": f"w-{max(numbers, default=0) + 1:02d}", "topic": topic, "cards": opts.card, "what": opts.what, "seen": 1, "last": today,
                "examples": [opts.example] if opts.example else []}
        items.append(item)
        save()
        out(f"적음  {item['id']} {item['topic']}" + (f" ({', '.join(opts.card)})" if opts.card else "") + f": {item['what']}")
        return 0
    if opts.action == "seen":
        item = next((w for w in items if w.get("id") == opts.id), None)
        if item is None:
            sys.exit(f"오류  {opts.id}가 없다.{hint(opts.id, [w.get('id', '') for w in items])} xcram weak <과목 폴더>로 id를 본다")
        check_cards(opts.card)
        item["seen"] = item.get("seen", 1) + 1
        item["last"] = today
        item.pop("resolved", None)  # 고쳐졌다던 실수를 또 했다: 다시 살린다
        item["box"] = 1  # 복습 상자도 처음으로 (xcram review)
        item.pop("due", None)
        if opts.card:
            item["cards"] = list(dict.fromkeys(item.get("cards", []) + opts.card))
        if opts.example:
            item.setdefault("examples", []).append(opts.example)
        save()
        out(f"적음  {item['id']} {item.get('topic', '-')}: {item.get('what', '')} ({item['seen']}회)")
        return 0
    if opts.action == "resolved":
        item = next((w for w in items if w.get("id") == opts.id), None)
        if item is None:
            sys.exit(f"오류  {opts.id}가 없다.{hint(opts.id, [w.get('id', '') for w in items])} xcram weak <과목 폴더>로 id를 본다")
        item["resolved"] = today
        if opts.example:
            item.setdefault("examples", []).append(f"고쳐짐: {opts.example}")
        save()
        out(f"적음  {item['id']} {item.get('topic', '-')}: {item.get('what', '')} (고쳐짐 {today})")
        return 0
    if not items:
        out("약점 기록이 없다.")
        return 0
    for w in sorted(items, key=lambda w: (bool(w.get("resolved")), -w.get("seen", 1), str(w.get("id", "")))):
        state = f"고쳐짐 {w['resolved']}" if w.get("resolved") else f"최근 {w.get('last', '?')}"
        out(f"{w.get('id', '?')}  {w.get('topic', '-')}  {w.get('seen', 1)}회 ({state})  {w.get('what', '')}")
        if w.get("cards"):
            out(f"      강의 쪽: {', '.join(w['cards'])}")
        for ex in w.get("examples", [])[-3:]:
            out(f"      - {ex}")
    return 0


COMMANDS = {"index": cmd_index, "search": cmd_search, "card": cmd_card, "page": cmd_page, "map": cmd_map, "weak": cmd_weak,
            "audit": cmd_audit}
