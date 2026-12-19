#!/usr/bin/env python3
"""기계 검사: 답변에 단 근거가 실제로 있는지, 과목 폴더 전체가 온전한지.

    xcram cite  <과목 폴더> "답변 글 또는 근거들" …    답에 단 근거(카드 id, 파일 p.쪽, 문항 id)가 실제로 있는지 본다
    xcram cite  <과목 폴더> --file 답.md | -          파일이나 표준 입력에서 읽는다
    xcram check <과목 폴더> [--all] [--typst]         색인·카드·대조 기록·연결·문제집·범위를 한 번에 본다. 오류가 있으면 종료 코드 1

cite는 없는 쪽·없는 문항을 지어낸 근거를 잡는다. 근거가 맞는 내용을 가리키는지는 낱말 겹침으로만 본다(주의).
check의 주의는 종료 코드에 넣지 않는다 (--strict면 넣는다).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from index import (PAGE_GROUPS, _course, _exam_head, audit_state, build, collect, facts_line, input_sources, is_fresh,  # noqa: E402
                   load_aliases, load_audits, one_line, out, ranges)
from scope import _load as load_scopes  # noqa: E402
from textkit import grams, hint, norm, numbers, split_parts, words  # noqa: E402
from validate import load_course, set_names  # noqa: E402

# ── cite ────────────────────────────────────────────────────

_PAGE_MARK = r"(?:pp?\.?|slides?|슬라이드)"
_SPAN = r"\d{1,3}(?:\s*[-–~]\s*\d{1,3})?(?![0-9A-Za-z_-])"  # 쪽 번호나 범위. 뒤에 글자·숫자·-가 붙으면 쪽이 아니다 (2022-2-mid-7)


def _shape(name: str) -> str:
    """이름의 꼴: 숫자 자리를 \\d+로 바꾼 정규식. 'Lecture_4' → 'Lecture_\\d+' (없는 파일·문항을 가리키는 근거를 찾는다)."""
    return re.sub(r"\\?\d+", r"\\d+", re.escape(name))


def _numbers(text: str) -> list[int]:
    pages = []
    for a, b in re.findall(r"(\d+)(?:\s*[-–~]\s*(\d+))?", text):
        a, b = int(a), int(b or a)
        pages += range(a, b + 1) if 0 <= b - a <= 60 else [a, b]
    return list(dict.fromkeys(pages))


def _expand(ws: set[str], aliases: list[list[str]]) -> set[str]:
    """동의어 묶음에 든 말이 있으면 묶음의 다른 말도 더한다."""
    more = set(ws)
    for group in aliases:
        folded = {w for x in group for w in words(x, stop=False)}
        if folded & ws:
            more |= folded
    return more


def find_citations(text: str, c) -> list[dict]:
    """답변 글에서 근거를 찾는다. 근거마다 {kind, shown, line, ...}:
    card(카드 id), page(파일과 찍힌 쪽), item(문항·후기·문제 id), exam(연도·시험·번호로 적은 문항), unknown(없는 파일·없는 id)."""
    sources = {s.stem: s for s in input_sources(c.course, PAGE_GROUPS)}
    ev = c.evidence or {"items": [], "hints": [], "sources": []}
    ids = {x["id"] for x in ev["items"]} | {x["id"] for x in ev["hints"]} | set(c.questions)
    found: list[dict] = []
    stems = sorted(sources, key=len, reverse=True)
    stem_alt = "|".join(re.escape(s) for s in stems)
    lines = text.splitlines()

    def add(kind: str, shown: str, line_no: int, start: int, **more) -> None:
        found.append({"kind": kind, "shown": " ".join(shown.split()), "line": line_no, "start": start, **more})

    for n, line in enumerate(lines):
        taken: list[tuple[int, int]] = []

        def free(m) -> bool:
            return not any(a < m.end() and m.start() < b for a, b in taken)

        if stems:
            # 카드 id: Lecture_4#p21 (PDF의 쪽)
            for m in re.finditer(rf"(?<![\w#])({stem_alt})#p(\d+)(?:#\d+)?", line, flags=re.I):
                taken.append(m.span())
                add("card", m.group(0), n, m.start(), file=m.group(1), pdf_pages=[int(m.group(2))])
            # 파일과 쪽: Lecture_4 p.21 / (Lecture_4, p.21–22, 30) / Lecture_4.pdf 21쪽
            pat = (rf"(?<![\w#])({stem_alt})(?:\.pdf|\.pptx)?[\s,:·]*(?:{_PAGE_MARK}\s*({_SPAN}(?:\s*,\s*{_SPAN})*)"
                   rf"|({_SPAN}(?:\s*,\s*{_SPAN})*)\s*(?:쪽|페이지|번\s*슬라이드))")
            for m in re.finditer(pat, line, flags=re.I):
                if not free(m):
                    continue
                taken.append(m.span())
                add("page", m.group(0), n, m.start(), file=m.group(1), printed=_numbers(m.group(2) or m.group(3)))
        # 문항·후기·문제 id (있는 것)
        if ids:
            id_alt = "|".join(re.escape(i) for i in sorted(ids, key=len, reverse=True))
            for m in re.finditer(rf"(?<![\w-])({id_alt})(?!\w)(?:#(\w+)|\s*\(([a-zA-Zㄱ-ㅎ\d]{{1,2}}(?:\s*,\s*[a-zA-Zㄱ-ㅎ\d]{{1,2}})*)\))?", line):
                if free(m):
                    taken.append(m.span())
                    parts = [m.group(2)] if m.group(2) else [p.strip() for p in (m.group(3) or "").split(",") if p.strip()]
                    add("item", m.group(0), n, m.start(), id=m.group(1), parts=parts)
        # 있는 것과 같은 꼴인데 없는 id, 없는 파일
        for shape in sorted({_shape(i) for i in ids}, key=len, reverse=True):
            for m in re.finditer(rf"(?<![\w-]){shape}(?!\w)", line):
                if free(m) and m.group(0) not in ids:
                    taken.append(m.span())
                    add("unknown", m.group(0), n, m.start(), what="id", near=hint(m.group(0), ids))
        for shape in sorted({_shape(s) for s in stems}, key=len, reverse=True):
            for m in re.finditer(rf"(?<![\w#])({shape})(?:\.pdf|\.pptx)?(?:#p\d+|[\s,:·]*{_PAGE_MARK}\s*{_SPAN}|[\s,:·]*{_SPAN}\s*쪽)", line, flags=re.I):
                if free(m) and m.group(1).lower() not in {s.lower() for s in stems}:
                    taken.append(m.span())
                    add("unknown", m.group(0), n, m.start(), what="file", near=hint(m.group(1), stems))
        if stems:
            # 파일 없이 이어 적은 쪽: "(Lecture_4 p.21; p.25)"의 p.25는 바로 앞의 파일을 따른다
            for m in re.finditer(rf"(?<![\w.#])p\.\s*({_SPAN})", line, flags=re.I):
                if free(m):
                    before = [f for f in found if f["line"] == n and f["kind"] == "page" and f["start"] < m.start()]
                    if before:
                        taken.append(m.span())
                        add("page", f"{before[-1]['file']} {m.group(0)}", n, m.start(), file=before[-1]["file"], printed=_numbers(m.group(1)))
                    else:
                        add("loose", m.group(0), n, m.start())
        # 말로 적은 문항: "2022 중간 6번", "2022년 2학기 중간고사 8번 (b)"
        for m in re.finditer(r"(20\d\d)\s*년?(?:\s*-?\s*\d\s*학기)?\s*(중간|기말|mid(?:term)?|final)\w*\s*(\d{1,2})\s*번(?:\s*\(?([a-zA-Zㄱ-ㅎ])\)?(?![\w가-힣]))?", line, flags=re.I):
            if free(m):
                add("exam", m.group(0), n, m.start(), year=int(m.group(1)),
                    term="mid" if m.group(2).lower() in ("중간", "mid", "midterm") else "final", number=m.group(3), parts=[m.group(4)] if m.group(4) else [])
    return found


def _context(lines: list[str], cite: dict, shown: list[str], cited_lines: set[int]) -> str:
    """근거가 달린 문장: 그 줄. 줄에 근거 말고 남는 것이 거의 없으면 바로 앞의 글 있는 줄까지."""
    line = lines[cite["line"]]
    for s in shown:
        line = line.replace(s, " ")
    if len(words(line)) < 3:
        for back in range(cite["line"] - 1, max(cite["line"] - 4, -1), -1):
            if lines[back].strip():
                # 앞줄에 제 근거가 따로 달려 있으면 그 줄은 다른 이야기다
                return line if back in cited_lines else lines[back] + " " + line
    return line


def check_citations(text: str, c) -> list[dict]:
    cites = find_citations(text, c)
    lines = text.splitlines()
    sources = {s.stem.lower(): s for s in input_sources(c.course, PAGE_GROUPS)}
    ev = c.evidence or {"items": [], "hints": [], "sources": []}
    items = {x["id"]: x for x in ev["items"]}
    hints = {x["id"]: x for x in ev["hints"]}
    ev_sources = {s["id"]: s for s in ev["sources"]}
    docs = {d.id: d for d in c.docs}
    cards = {card["id"]: card for cf in c.cardfiles for card in cf.cards}
    cf_of = {cf.source.stem.lower(): cf for cf in c.cardfiles}
    aliases = load_aliases(c.course)
    shown_all = [x["shown"] for x in cites]
    # 문항에 이어진 강의 카드의 제목·키워드: 문항은 영어, 답은 한국어일 때 낱말이 겹칠 자리가 된다
    linked_words = defaultdict(str)
    for src, rel, dst, _part in c.links:
        if rel == "evidence" and src in cards:
            linked_words[dst] += " " + " ".join([cards[src]["title"], *cards[src]["keywords"]])
    text_cache: dict[str, dict[int, str]] = {}
    results = []
    for cite in cites:
        res = {"cite": cite["shown"], "kind": cite["kind"], "status": "ok", "why": "", "target": []}
        target_text = ""
        if cite["kind"] == "loose":
            res.update(status="loose", why="어느 파일의 쪽인지 적혀 있지 않아 확인하지 못했다")
        elif cite["kind"] == "unknown":
            res.update(status="missing", why=("그런 파일이 없다." if cite["what"] == "file" else "그런 id가 없다.") + cite["near"])
        elif cite["kind"] in ("card", "page"):
            src = sources.get(cite["file"].lower())
            cf = cf_of.get(cite["file"].lower())
            n_pages = len(src.pages or []) if src else 0
            if cite["kind"] == "card":
                pdf = cite["pdf_pages"]
                bad = [p for p in pdf if p < 1 or p > n_pages]
                if bad:
                    res.update(status="missing", why=f"{src.path.name}은 {n_pages}쪽이다 (PDF {ranges(bad)}쪽은 없다)")
            else:
                labels = cf.labels if cf else None
                pdf, bad = [], []
                for number in cite["printed"]:
                    hits = [p for p in (labels.pdf_pages(str(number)) if labels else [number]) if 1 <= p <= n_pages]
                    if hits:
                        pdf += hits
                    else:
                        bad.append(number)
                if bad:
                    last = labels.label(n_pages) if labels and n_pages else str(n_pages)
                    res.update(status="missing", why=f"{src.path.name}에 찍힌 번호 {ranges(bad)}인 쪽이 없다 (끝 쪽이 p.{last}, PDF {n_pages}쪽)")
            res["target"] = [f"{src.stem}#p{p}" for p in pdf]
            if res["status"] == "ok":
                texts = text_cache.setdefault(src.rel, src.texts(c.course))
                for p in pdf:
                    card = cards.get(f"{src.stem}#p{p}")
                    target_text += "\n" + texts.get(p, "")
                    if card:
                        target_text += "\n" + " ".join([card["title"], card["summary"], *card["keywords"], *card.get("facts", []),
                                                         card.get("figure", ""), card.get("transcript", "")])
        elif cite["kind"] == "item":
            iid = cite["id"]
            res["target"] = [iid]
            item = items.get(iid)
            if item is not None:
                marks = [label.lower() for label, _ in split_parts(item.get("text", ""))[1]]
                bad = [p for p in cite["parts"] if p.lower() not in marks]
                if bad:
                    res.update(status="missing", why=f"{iid}에 소문항 {', '.join(bad)}가 없다 (원문의 소문항 표시: {', '.join(marks) or '없음'})")
                target_text = " ".join([item.get("text", ""), *item.get("keywords", []), (item.get("answer") or {}).get("text", ""), linked_words[iid]])
            elif iid in hints:
                target_text = " ".join([hints[iid]["text"], *hints[iid].get("keywords", []), linked_words[iid]])
            elif iid in docs:
                target_text = " ".join(str(x) for x in docs[iid].fts)
        elif cite["kind"] == "exam":
            papers = [s for s in ev["sources"] if (s.get("exam") or {}).get("year") == cite["year"]
                      and (("중간" in str((s.get("exam") or {}).get("name", "")) or "mid" in s["id"].lower()) if cite["term"] == "mid"
                           else ("기말" in str((s.get("exam") or {}).get("name", "")) or "final" in s["id"].lower()))]
            full = [s for s in papers if s["kind"] == "exam_paper"]
            hits = [x for x in ev["items"] if x["source"] in {s["id"] for s in papers} and str(x.get("number", "")) == cite["number"]]
            if hits:
                item = hits[0]
                res["target"] = [item["id"]]
                marks = [label.lower() for label, _ in split_parts(item.get("text", ""))[1]]
                bad = [p for p in cite["parts"] if p.lower() not in marks]
                if bad:
                    res.update(status="missing", why=f"{item['id']}에 소문항 {', '.join(bad)}가 없다 (원문의 소문항 표시: {', '.join(marks) or '없음'})")
                target_text = " ".join([item.get("text", ""), *item.get("keywords", []), linked_words[item["id"]]])
            elif full:
                numbers = sorted({str(x.get("number")) for x in ev["items"] if x["source"] in {s["id"] for s in full} and x.get("number")},
                                 key=lambda v: (len(v), v))
                res.update(status="missing", why=f"{_exam_head(full[0])} 시험지에 {cite['number']}번이 없다 (있는 번호: {', '.join(numbers)})")
            else:
                have = ", ".join(sorted({_exam_head(s) for s in ev_sources.values() if s["kind"] == "exam_paper"})) or "없음"
                res.update(status="loose", why=f"그 시험의 시험지가 자료에 없어 확인하지 못했다 (있는 시험지: {have})")
        if res["status"] == "ok" and target_text.strip():
            mine = _expand(set(words(_context(lines, cite, shown_all, {x["line"] for x in cites}))), aliases)
            theirs = set(words(target_text, stop=False))
            shared = mine & theirs
            if len(mine) >= 3 and not shared:
                res.update(status="weak", why="근거가 달린 문장의 낱말이 그 쪽(카드와 원문)에 하나도 없다. 쪽이 맞는지 다시 본다")
            res["shared"] = sorted(shared)[:8]
        results.append(res)
    return results


def cmd_cite(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="xcram cite", description="답에 단 근거가 실제로 있는지 본다 (없는 쪽·없는 문항을 잡는다)")
    ap.add_argument("course", type=Path)
    ap.add_argument("text", nargs="*", help='답변 글이나 근거들: "(Lecture_4, p.21–22)" "2022-2-mid-6#a". - 하나만 주면 표준 입력에서 읽는다')
    ap.add_argument("--file", type=Path, help="답변 글이 든 파일")
    ap.add_argument("--json", action="store_true")
    opts = ap.parse_args(argv)
    course = _course(opts.course)
    if opts.file:
        text = opts.file.read_text(encoding="utf-8")
    elif opts.text == ["-"] or (not opts.text and not sys.stdin.isatty()):
        raw = sys.stdin.buffer.read()
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            text = raw.decode(sys.stdin.encoding or "cp949", errors="replace")
    else:
        text = "\n".join(opts.text)
    if not text.strip():
        sys.exit("오류  확인할 글이 없다. 답변 글이나 근거를 인자로 주거나, --file, 또는 - (표준 입력)")
    c = build(course) if not is_fresh(course) else collect(course)
    results = check_citations(text, c)
    if opts.json:
        out(json.dumps(results, ensure_ascii=False, indent=2))
        return 1 if any(r["status"] == "missing" for r in results) else 0
    count = defaultdict(int)
    for r in results:
        count[r["status"]] += 1
    if not results:
        out("근거를 찾지 못했다. 근거는 '(Lecture_4, p.21)', 'Lecture_4#p21', '2022-2-mid-6#a', '2022 중간 6번' 꼴로 단다.")
        return 0
    out(f"근거 {len(results)}개: 확인 {count['ok']}" + (f", 없음 {count['missing']}" if count["missing"] else "")
        + (f", 내용이 안 맞아 보임 {count['weak']}" if count["weak"] else "") + (f", 확인 못 함 {count['loose']}" if count["loose"] else ""))
    label = {"missing": "없음", "weak": "주의", "loose": "확인 못 함"}
    for r in results:
        if r["status"] != "ok":
            out(f"{label[r['status']]}  {r['cite']}: {r['why']}")
    if count["missing"]:
        out("→ 없는 근거는 답에서 빼거나 맞는 쪽으로 고친다 (xcram search로 다시 찾는다).")
    return 1 if count["missing"] else 0


# ── check ───────────────────────────────────────────────────

MAX_SHOWN = 10


def graph_findings(c) -> list[str]:
    """연결 그래프의 이상: 어디에도 이어지지 않은 시험지 문항, 낱말이 하나도 안 겹치는 연결, 카드가 없는 쪽을 가리키는 것."""
    found = []
    ev = c.evidence or {"items": [], "hints": []}
    items = {x["id"]: x for x in ev["items"]}
    hints = {x["id"]: x for x in ev["hints"]}
    cards = {card["id"]: (cf, card) for cf in c.cardfiles for card in cf.cards}
    aliases = load_aliases(c.course)
    lecture_links = [(src, dst, part) for src, rel, dst, part in c.links if rel == "evidence"]
    linked = {dst for _, dst, _ in lecture_links}
    solved = {dst for src, rel, dst, _ in c.links if rel == "solves"}
    orphans = [x["id"] for x in ev["items"] if x["fidelity"] == "full" and x["id"] not in linked]
    if orphans and input_sources(c.course, ("lectures",)):  # 강의자료가 없는 과목(기출 전용)은 이을 강의 쪽이 없다
        found.append(f"강의 쪽에 이어지지 않은 시험지 문항 {len(orphans)}개: {', '.join(orphans[:12])}" + (" …" if len(orphans) > 12 else "")
                     + "  (범위 밖이 아니면 잇는다: xcram link <과목 폴더> suggest)")
    only_solved = [i for i in orphans if i in solved]
    if only_solved:
        found.append(f"교수 풀이는 있는데 강의 쪽에는 이어지지 않은 문항: {', '.join(only_solved[:12])}")
    text_cache: dict[str, dict[int, str]] = {}
    for src, dst, part in lecture_links:
        if src not in cards:
            continue
        cf, card = cards[src]
        target = items.get(dst) or hints.get(dst)
        if target is None:
            continue
        body = target.get("text", "")
        if part:
            body = next((b for label, b in split_parts(body)[1] if label.lower() == part.lower()), body)
        theirs = _expand(set(words(" ".join([body, *target.get("keywords", [])]))), aliases)
        texts = text_cache.setdefault(cf.source.rel, cf.source.texts(c.course))
        mine = set(words(" ".join([card["title"], card["summary"], *card["keywords"], *card.get("facts", []), card.get("figure", ""),
                                   card.get("transcript", ""), texts.get(card["page"], "")]), stop=False))
        if len(theirs) >= 3 and not (theirs & mine):
            found.append(f"의심스러운 연결  {src} → {dst}{'#' + part if part else ''}: 겹치는 낱말이 없다 "
                         f"(카드 '{one_line(card['title'], 30)}' / 문항 '{one_line(body, 40)}')")
    known = set(cards)
    carded = {cf.source.stem for cf in c.cardfiles if cf.cards}  # 카드를 쓴 파일만 본다 (튜터를 쓰지 않는 과목은 카드가 없다)
    for src, rel, dst, _ in c.links:
        if rel == "cites" and dst not in known and dst.split("#")[0] in carded:
            found.append(f"{src}: 근거로 든 쪽 {dst}에 카드가 없다 (건너뛴 쪽이거나 없는 쪽)")
    for w in c.weak:
        gone = [cid for cid in w.get("cards", []) if cid not in known]
        if gone:
            found.append(f"약점 {w.get('id', '?')}: 강의 쪽 {', '.join(gone)}의 카드가 없다")
    return found


EVIDENCE_OVERLAP = 0.6  # 시험지 원문 문항의 글자 묶음이 그 시험 파일의 글에 이만큼은 들어 있어야 한다


def evidence_findings(c) -> list[str]:
    """시험 단서를 시험 파일과 견준다: 출처가 없는 시험 파일, 한 파일을 가리키는 서로 다른 시험, 파일의 글에 보이지 않는 원문 문항."""
    ev = c.evidence
    if not ev:
        return []
    found = []
    papers = defaultdict(list)
    for s in ev["sources"]:
        if s.get("file") and s["kind"] == "exam_paper":
            papers[s["file"]].append(s)
    for file, group in papers.items():
        exams = sorted({_exam_head(s) for s in group})
        if len(exams) > 1:
            found.append(f"{file}: 서로 다른 시험의 시험지 출처 {len(exams)}개가 이 파일 하나를 가리킨다 ({', '.join(exams)}). 파일이나 시험 이름을 확인한다")
    referenced = {s.get("file") for s in ev["sources"]}
    exam_files = input_sources(c.course, ("exams",))
    for src in exam_files:
        if src.rel not in referenced:
            found.append(f"{src.rel}: 이 파일을 가리키는 출처가 시험 단서에 없다 (아직 옮기지 않은 시험 자료다)")
    for src in exam_files:
        texts = src.texts(c.course)
        whole = "\n".join(texts.values())
        if len(norm(whole)) < 400:
            continue  # 스캔본·이미지: 글로 견줄 수 없다
        file_grams, file_numbers = grams(norm(whole)), numbers(whole)
        ids = {s["id"] for s in papers.get(src.rel, [])}
        for item in ev["items"]:
            if item["source"] not in ids or item["fidelity"] != "full":
                continue
            mine = grams(norm(item.get("text", "")))
            if len(mine) < 30:
                continue
            overlap = len(mine & file_grams) / len(mine)
            lost = sorted(n for n in numbers(item.get("text", "")) if len(n) >= 3 and n not in file_numbers)
            if overlap < EVIDENCE_OVERLAP:
                found.append(f"{item['id']}: 원문이 {src.path.name}의 글에 거의 보이지 않는다 (겹침 {overlap:.2f}). "
                             "다른 파일의 문항이거나 옮기다 바뀐 글이다 (그림으로 된 문항이면 글이 안 뽑혀 그럴 수 있다)")
            elif lost:
                found.append(f"{item['id']}: 원문의 수 {', '.join(lost[:6])}가 {src.path.name}의 글에 없다 (잘못 옮겼거나 그림 안의 값이다)")
    return found


def cmd_check(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="xcram check", description="과목 폴더 전체 점검: 색인·카드·대조 기록·연결·문제집·범위")
    ap.add_argument("course", type=Path)
    ap.add_argument("--all", action="store_true", help=f"주의를 전부 보인다 (기본: 절마다 {MAX_SHOWN}개까지)")
    ap.add_argument("--strict", action="store_true", help="주의가 있어도 종료 코드 1")
    ap.add_argument("--typst", action="store_true", help="조판까지 돌려 본다 (xcram build: output/에 PDF가 만들어지고 문제의 검증 표시가 정리된다)")
    ap.add_argument("--json", action="store_true")
    opts = ap.parse_args(argv)
    course = _course(opts.course)
    c = build(course)  # 색인도 지금 것으로 맞춘다
    sections: list[tuple[str, list[str], list[str], str]] = []  # (절, 오류, 주의, 한 줄 상태)

    # 1. 카드와 색인
    todo = [f"{cf.source.rel}: 카드를 쓸 쪽 {len(cf.todo) if cf.cards else len(cf.source.pages or [])}개" for cf in c.cardfiles if cf.todo or not cf.cards]
    n_cards = sum(len(cf.cards) for cf in c.cardfiles)
    sections.append(("카드·색인", list(c.errors), list(c.warnings) + todo,
                     f"파일 {len(c.cardfiles)}개, 카드 {n_cards}장, 색인 {len(c.docs)}건"))

    # 2. 대조 기록과 사실 검사
    errors, warnings = [], []
    if n_cards:
        st = audit_state(c)
        if st["unfixed"]:
            errors.append(f"원본과 견줘 틀림으로 적힌 뒤 고치지 않은 카드: {', '.join(sorted(st['unfixed']))} (카드를 고치고 다시 견준다)")
        if st["changed"]:
            warnings.append(f"맞음으로 적힌 뒤 내용이 바뀐 카드 {len(st['changed'])}장: {', '.join(sorted(st['changed'])[:8])} (그 판정은 지금 카드의 것이 아니다)")
        if not st["checked"]:
            warnings.append("카드를 원본과 견준 기록이 없다 (xcram audit <과목 폴더> 5 --pack)")
        judged = {r["id"] for a in load_audits(course) for r in a["cards"] if isinstance(r, dict) and r.get("verdict")}
        pending = sorted({r["id"] for a in load_audits(course) for r in a["cards"]
                          if isinstance(r, dict) and r.get("id") and not r.get("verdict")} - judged)
        if pending:
            warnings.append(f"대조하려고 뽑아 놓고 판정을 적지 않은 카드 {len(pending)}장: {', '.join(pending[:8])}" + (" …" if len(pending) > 8 else "")
                            + " (xcram audit <과목 폴더> --verdict <id>=ok|flaw|wrong)")
        flagged = [d for d in c.docs if d.unverified]
        if flagged:
            warnings.append(f"수치를 그 쪽의 글에서 찾지 못한 카드 {len(flagged)}장: {', '.join(d.id for d in flagged[:10])}"
                            + (" …" if len(flagged) > 10 else "") + " (그림 안의 값이거나 잘못 옮긴 값. 견줘서 맞으면 판정을 적는다)")
        state = f"{st['total']}장 중 {st['checked']}장 견줌 · {facts_line(c).split('. ')[0]}"
    else:
        state = "카드 없음"
    sections.append(("대조·사실 검사", errors, warnings, state))

    # 3. 시험 단서를 시험 파일과 견준다
    if c.evidence:
        ev = c.evidence
        sections.append(("시험 단서", [], evidence_findings(c),
                         f"출처 {len(ev['sources'])}개, 문항 {len(ev['items'])}개, 후기 언급 {len(ev['hints'])}개"))

    # 3-1. 자료 파일: 파일끼리 겹치는 쪽(합본·중복), 방향을 추정한 스캔 쪽
    from extract import describe_duplicates, find_duplicates

    warnings = []
    dupes = find_duplicates(course)
    cited = {src.get("file") for src in (c.evidence or {}).get("sources", [])}
    for d, line in zip(dupes, describe_duplicates(dupes)):
        both = d["a"] in cited and d["b"] in cited
        warnings.append(line + (" ← 두 파일이 모두 시험 단서의 출처다. 같은 문항이 두 번 들어갔는지 본다" if both else ""))
    guessed = []
    for src in input_sources(course, ("lectures", "exams", "solutions")):
        pages = [p["page"] for p in (src.pages or []) if p.get("orientation_check")]
        if pages:
            guessed.append(f"{src.path.name} p.{', '.join(map(str, pages))}")
    if guessed:
        warnings.append("방향을 확인하지 않은 쪽 (다른 시험지와 가로세로가 반대거나 OCR 글의 방향이 다르다): " + "; ".join(guessed)
                        + " (쪽 모음 pages.png를 보고 xcram extract <과목 폴더> --rotate 파일:쪽=각도. 맞게 서 있으면 =0)")
    if dupes or guessed:
        sections.append(("자료 파일", [], warnings, f"겹치는 구간 {len(dupes)}개"))

    # 4. 연결 그래프
    graph = graph_findings(c)
    n_links = sum(1 for _, rel, _, _ in c.links if rel in ("evidence", "solves"))
    sections.append(("연결", [], graph, f"강의 쪽 ↔ 시험 단서 연결 {n_links}개, 재출제·변형 후보 {len(c.repeats)}쌍"))

    # 4. 문제와 문제집
    if any((course / "questions").glob("*.json")):
        errors, warnings = [], []
        names = [None, *set_names(course)] if (course / "workbook.json").is_file() else set_names(course) or [None]
        n_questions, seen = 0, set()
        for name in names:
            loaded = load_course(course, name)
            n_questions = len(loaded.questions)
            tag = f"[{name}] " if name else ""
            for e in loaded.errors:
                if e not in seen:
                    seen.add(e)
                    errors.append(tag + e)
            for w in loaded.warnings:
                if w not in seen:
                    seen.add(w)
                    warnings.append(tag + w)
        state = f"문제 {n_questions}개, 세트 {len(names)}개"
        if opts.typst:
            import shutil
            import subprocess

            if shutil.which("typst") is None:
                warnings.append("typst가 없어 조판은 보지 못했다")
            elif not errors:
                r = subprocess.run([sys.executable, str(Path(__file__).with_name("xcram.py")), "build", str(course)],
                                   capture_output=True, text=True, encoding="utf-8", errors="replace")
                if r.returncode != 0:
                    tail = [ln for ln in (r.stdout + r.stderr).splitlines() if ln.strip()][-6:]
                    errors.append("조판 실패 (xcram build): " + " / ".join(tail))
                else:
                    state += ", 조판 통과"
        else:
            state += " (조판 문법은 보지 않았다: --typst 또는 xcram build)"
        sections.append(("문제·문제집", errors, warnings, state))

    # 5. 시험 범위
    scopes = load_scopes(course)
    if scopes["scopes"]:
        warnings = []
        import fnmatch

        names = [s.stem.lower() for s in input_sources(course, ("lectures",))] + [s.path.name.lower() for s in input_sources(course, ("lectures",))]
        for name, raw in scopes["scopes"].items():
            for rule in raw.get("files", []):
                if not any(fnmatch.fnmatchcase(n, str(rule.get("file", "")).lower()) for n in names):
                    warnings.append(f"범위 {name}: '{rule.get('file')}'에 맞는 강의자료가 없다")
        sections.append(("시험 범위", [], warnings, f"정해 둔 범위 {len(scopes['scopes'])}개, 지금 쓰는 범위 {scopes['active'] or '없음(전부)'}"))

    n_err = sum(len(e) for _, e, _, _ in sections)
    n_warn = sum(len(w) for _, _, w, _ in sections)
    if opts.json:
        out(json.dumps({"errors": n_err, "warnings": n_warn,
                        "sections": [{"name": n, "state": s, "errors": e, "warnings": w} for n, e, w, s in sections]}, ensure_ascii=False, indent=2))
    else:
        out(f"점검  오류 {n_err}개, 주의 {n_warn}개" + ("  → 온전하다" if not n_err and not n_warn else ""))
        for name, errors, warnings, state in sections:
            mark = "오류" if errors else "주의" if warnings else "통과"
            out(f"[{mark}] {name}: {state}")
            for e in errors:
                out(f"  오류  {e}")
            shown = warnings if opts.all else warnings[:MAX_SHOWN]
            for w in shown:
                out(f"  주의  {w}")
            if len(shown) < len(warnings):
                out(f"  … 주의 {len(warnings) - len(shown)}개 더 (--all)")
    return 1 if n_err or (opts.strict and n_warn) else 0


COMMANDS = {"cite": cmd_cite, "check": cmd_check}
