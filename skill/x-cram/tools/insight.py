#!/usr/bin/env python3
"""시험 단서와 강의 쪽 사이의 재료를 기계적으로 뽑는다. 해석과 판정은 하지 않는다.

    xcram repeats <과목 폴더> [--threshold 0.5]        다른 시험끼리 비슷한 문항: 재출제·수와 이름만 바꾼 변형 후보
    xcram stats   <과목 폴더> [-k 20] [--scope S]      목차 줄마다 이어진 문항 수·연도·배점·후기 언급·약점, 한 번도 묻지 않은 곳
    xcram stats   <과목 폴더> --draft-topics           토픽 지도 초안(work/topic_map.draft.json): 목차 줄마다 토픽 후보
    xcram link    <과목 폴더> suggest [문항 id …]      문항(소문항)마다 그 내용을 다룰 만한 강의 쪽 후보와 겹친 낱말
    xcram link    <과목 폴더> add <카드 id> <문항 id[#소문항]> …   카드의 evidence에 잇는다 (rm: 뗀다)
    xcram alias   <과목 폴더> [add 말 말 … | rm 말]    동의어 묶음 (work/aliases.json). 검색이 질의어를 묶음의 다른 말로도 넓혀 찾는다
    xcram skeleton <과목 폴더> [시험 파일]             시험지 글에서 문항·소문항 경계와 배점을 뽑아 시험 단서 뼈대를 만든다
    xcram figures <과목 폴더>                          같은 그림이 다른 자료에 또 나오는 곳 (그림 지문이 가까운 쪽들)

도구는 유사도·집계·후보만 낸다. "같은 개념을 묻는가", "나올 것인가", "이 쪽이 그 문항을 다루는가"는 읽는 쪽이 정한다.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from index import (REPEAT_KO, _course, _exam_head, _item_title, _known_evidence, aliases_path, collect,  # noqa: E402
                   group_refs, input_sources, load_aliases, natural_key, one_line, out, outline_rows,
                   scope_hidden, search, split_ref)
from scope import load_scope, notice as scope_notice  # noqa: E402
from textkit import STOPWORDS, cluster, find_repeats, hint, points_breakdown, points_of_parts, split_parts, words  # noqa: E402


def _ref(base: str, part: str) -> str:
    return f"{base}#{part}" if part else base


def _unit_text(item: dict, part: str) -> str:
    text = item.get("text", "")
    if part:
        for label, body in split_parts(text)[1]:
            if label.lower() == part.lower():
                return body
    return text


# ── repeats ─────────────────────────────────────────────────


def cmd_repeats(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="xcram repeats", description="다른 시험끼리 비슷한 문항: 재출제·변형 후보")
    ap.add_argument("course", type=Path)
    ap.add_argument("--threshold", type=float, default=0.5, help="이 유사도 이상인 쌍만 (기본 0.5)")
    ap.add_argument("--json", action="store_true")
    opts = ap.parse_args(argv)
    c = collect(_course(opts.course))
    if not c.evidence:
        out("시험 단서(work/exam_evidence.json)가 없다.")
        return 0
    pairs = find_repeats(c.evidence, opts.threshold)
    items = {x["id"]: x for x in c.evidence["items"]}
    sources = {s["id"]: s for s in c.evidence["sources"]}
    exams = {_exam_head(s) for s in sources.values() if any(x["source"] == s["id"] for x in c.evidence["items"])}
    if opts.json:
        out(json.dumps({"pairs": pairs, "clusters": cluster(pairs)}, ensure_ascii=False, indent=2))
        return 0
    if len(exams) < 2:
        out(f"견줄 시험이 하나뿐이다 ({', '.join(sorted(exams)) or '문항 없음'}). 다른 연도의 시험지나 후기가 더해지면 견준다.")
        return 0
    if not pairs:
        out(f"비슷한 문항이 없다 (시험 {len(exams)}개를 서로 견줌, 기준 {opts.threshold}).")
        return 0
    groups = cluster(pairs)
    out(f"비슷한 문항 {len(pairs)}쌍, 묶으면 {len(groups)}묶음 (시험 {len(exams)}개를 서로 견줌). 같은 것을 묻는지는 읽고 정한다:")
    out("  유사도는 글자 묶음 기준. '가리고'는 수와 이름(R0, x)을 가리고 다시 견준 값. 후기는 낱말 겹침만 본다.")
    kind = None
    for p in pairs:
        if p["kind"] != kind:
            kind = p["kind"]
            out(f"\n[{REPEAT_KO[kind]}]")
        score = (f"낱말 겹침 {p['overlap']:.2f}" if kind == "recalled" else f"유사도 {p['raw']:.2f}, 가리고 {p['masked']:.2f}")
        out(f"- {score}" + (f"  · 겹친 낱말: {', '.join(p['shared'][:8])}" if kind in ("recalled", "similar") else ""))
        for side in ("a", "b"):
            item = items[p[side]]
            title = _item_title(sources.get(item["source"], {"id": item["source"]}), item, c.lang)
            part = p[f"part_{side}"]
            out(f"    {_ref(p[side], part):<22} {title}" + (f" 소문항 {part}" if part else "") + f" | {one_line(_unit_text(item, part), 70)}")
    return 0


# ── stats ───────────────────────────────────────────────────


def _points(item: dict, parts: list[str]) -> tuple[float, bool]:
    """이어진 부분의 배점과, 어림인지. 소문항에 배점이 적혀 있으면 그것, 없으면 문항 배점을 소문항 수로 나눈다."""
    total = item.get("points")
    if not parts:
        return (float(total), False) if total is not None else (0.0, False)
    table = points_of_parts(item.get("text", ""), total)
    got, approx = 0.0, False
    for part in parts:
        if part.lower() in table:
            got += table[part.lower()][0]
            approx = approx or table[part.lower()][1]
    return got, approx


def gather_stats(c, scope) -> dict:
    known = _known_evidence(c)
    ev = c.evidence or {"items": [], "hints": [], "sources": []}
    items = {x["id"]: x for x in ev["items"]}
    hints = {x["id"]: x for x in ev["hints"]}
    sources = {s["id"]: s for s in ev["sources"]}
    hidden = scope_hidden(c, scope)
    active = [w for w in c.weak if not w.get("resolved")]
    rows, linked = [], set()
    for cf in c.cardfiles:
        if cf.source.kind != "lecture":
            continue
        labels = cf.labels
        for r in outline_rows(cf, known, scope):
            refs = group_refs(r["refs"])
            asked, points, approx, years = [], 0.0, False, Counter()
            for ref, parts in refs.items():
                if ref not in items:
                    continue
                item = items[ref]
                source = sources.get(item["source"], {"id": item["source"]})
                pts, ap = _points(item, parts)
                points += pts
                approx = approx or ap
                years[_exam_head(source) + ("" if item["fidelity"] != "recalled" else " 후기")] += 1
                asked.append({"id": ref, "parts": parts, "exam": _exam_head(source), "fidelity": item["fidelity"], "points": round(pts, 2)})
                linked.add(ref)
            mentions = [ref for ref in refs if ref in hints]
            ids = {f"{cf.source.stem}#p{p}" for p in r["pages"]}
            weak = [{"id": w.get("id"), "seen": w.get("seen", 1), "what": w.get("what", "")} for w in active
                    if any(re.sub(r"(#p\d+)#\d+$", r"\1", cid) in ids for cid in w.get("cards", []))]
            rows.append({"file": cf.source.stem, "pages": labels.span(r["pages"]), "pdf_pages": r["pages"], "title": r["title"],
                         "items": asked, "n_items": len(asked), "points": round(points, 2), "points_approx": approx,
                         "exams": dict(years), "hints": mentions, "weak": weak, "weak_seen": sum(w["seen"] for w in weak)})
    asked_rows = sorted((r for r in rows if r["n_items"] or r["hints"] or r["weak"]),
                        key=lambda r: (-r["n_items"], -r["points"], -len(r["hints"]), -r["weak_seen"], natural_key(r["file"]), r["pdf_pages"]))
    gaps = [r for r in rows if not (r["n_items"] or r["hints"])]
    papers = [s for s in ev["sources"] if s["kind"] == "exam_paper"]
    unlinked = [x["id"] for x in ev["items"] if x["fidelity"] != "recalled" and x["id"] not in hidden
                and not any(split_ref(r)[0] == x["id"] for cf in c.cardfiles if cf.source.kind == "lecture"
                            for card in cf.cards for r in card.get("evidence", []))]
    shown_items = [x["id"] for x in ev["items"] if x["id"] not in hidden]
    return {"scope": scope.name if scope else None, "hidden": len(hidden),
            "sources": {"exam_paper": len(papers), "other": len(ev["sources"]) - len(papers)},
            "items": len(shown_items), "items_all": len(ev["items"]), "linked_items": len(linked & set(shown_items)),
            "asked": asked_rows, "gaps": gaps, "unlinked_items": unlinked}


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.casefold()).strip("-")


_HEAD_TITLE = re.compile(r"^\s*(objectives?|learning objectives|outline|contents|overview|agenda|목표|학습 목표|개요|목차)\b", re.I)


def _dominant(cards: list[dict]) -> str:
    tally = Counter(t for card in cards for t in card.get("topics", []))
    return tally.most_common(1)[0][0] if tally else ""


def draft_topics(c, scope) -> list[dict]:
    """토픽 지도 초안: 강의 목차 줄을 토픽 후보로 삼되, 같은 파일에서 이어지는 줄이 같은 토픽(카드 토픽의 최빈값)이면 합치고,
    'Objectives' 같은 머리 쪽은 다음 줄에 붙인다. 쪽 범위·이어진 시험 단서·강의 비중(카드를 쓴 쪽 수)·출제 집계를 채우고
    weight·grade·asked_as는 비워 둔다 (읽고 정할 것)."""
    st = gather_stats(c, scope)
    known = _known_evidence(c)
    items = {x["id"] for x in (c.evidence or {}).get("items", [])}
    counted = {(r["file"], tuple(r["pdf_pages"])): r for r in st["asked"] + st["gaps"]}
    groups, total = [], 0  # [{cf, rows: [목차 줄], cards}]
    for cf in c.cardfiles:
        if cf.source.kind != "lecture":
            continue
        by_page = defaultdict(list)
        for card in cf.cards:
            by_page[card["page"]].append(card)
        for r in outline_rows(cf, known, scope):
            cards = [card for p in r["pages"] for card in by_page.get(p, [])]
            total += len(cards)
            prev = groups[-1] if groups and groups[-1]["cf"] is cf else None
            head = prev is not None and len(prev["rows"]) == 1 and _HEAD_TITLE.match(prev["rows"][0]["title"]) and not prev["rows"][0]["refs"]
            if prev is not None and (head or (_dominant(cards) and _dominant(cards) == _dominant(prev["cards"]))):
                prev["rows"].append(r)
                prev["cards"] += cards
            else:
                groups.append({"cf": cf, "rows": [r], "cards": cards})
    topics, used = [], Counter()
    for i, g in enumerate(groups, 1):
        cf, rows, cards = g["cf"], g["rows"], g["cards"]
        titles = [r["title"] for r in rows if not _HEAD_TITLE.match(r["title"]) or len(rows) == 1]
        tally = Counter(t for card in cards for t in card.get("topics", []))
        base = _dominant(cards) or _slug(titles[0]) or f"{_slug(cf.source.stem) or 'topic'}-{i}"
        used[base] += 1
        tid = base if used[base] == 1 else f"{base}-{used[base]}"
        refs = group_refs([ref for r in rows for ref in r["refs"]])
        stats = [counted.get((cf.source.stem, tuple(r["pages"])), {}) for r in rows]
        asked = {}  # 문항 id → 배점. 한 문항이 합친 줄 여럿에 이어져 있어도 한 번만 센다
        exams = Counter()
        for x in stats:
            for it in x.get("items", []):
                if it["id"] not in asked:
                    exams[it["exam"] + (" 후기" if it["fidelity"] == "recalled" else "")] += 1
                asked[it["id"]] = max(asked.get(it["id"], 0), it["points"])
        topics.append({
            "id": tid, "title": " · ".join(dict.fromkeys(titles)),
            "lectures": [{"file": cf.source.path.name, "pages": [p for r in rows for p in r["pages"]]}],
            "evidence": [ref for ref in refs if ref in items] + [ref for ref in refs if ref not in items],
            "lecture_share": round(len(cards) / total, 3) if total else 0,
            "weight": None, "grade": None, "asked_as": [], "note": "",
            "draft": {"cards": len(cards), "outline_rows": len(rows), "card_topics": [t for t, _ in tally.most_common()],
                      "n_items": len(asked), "points": round(sum(asked.values()), 2), "exams": dict(exams),
                      "hints": list(dict.fromkeys(h for x in stats for h in x.get("hints", [])))},
        })
    return topics


def cmd_stats(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="xcram stats", description="목차 줄마다 이어진 문항 수·연도·배점·후기 언급·약점, 한 번도 묻지 않은 곳")
    ap.add_argument("course", type=Path)
    ap.add_argument("-k", type=int, default=20, help="물은 곳을 위에서 몇 줄까지 (기본 20. 0이면 전부)")
    ap.add_argument("--scope", help="이 범위로 본다 (기본: xcram scope로 정해 둔 범위). all이면 범위 없이 전부")
    ap.add_argument("--draft-topics", action="store_true",
                    help="토픽 지도 초안을 work/topic_map.draft.json에 쓴다: 목차 줄을 토픽 후보로 (같은 토픽이 이어지는 줄은 합친다. 쪽 범위, 이어진 시험 단서, 강의 비중, 출제 집계)")
    ap.add_argument("--json", action="store_true")
    opts = ap.parse_args(argv)
    course = _course(opts.course)
    c = collect(course)
    scope = load_scope(course, opts.scope)
    if opts.draft_topics:
        return _write_draft(course, c, scope)
    st = gather_stats(c, scope)
    if opts.json:
        out(json.dumps(st, ensure_ascii=False, indent=2))
        return 0
    out(f"출제 집계: 시험지 {st['sources']['exam_paper']}개, 후기·메모 {st['sources']['other']}개 · "
        + (f"범위 안 문항 {st['items']}개(전체 {st['items_all']}개)" if scope is not None else f"문항 {st['items']}개")
        + f" 중 강의 쪽에 이어진 것 {st['linked_items']}개")
    if scope is not None:
        out(scope_notice(scope, st["hidden"]))
    if not st["items"]:
        out("시험 단서가 없어 집계할 것이 없다.")
        return 0
    out("\n물은 곳 (카드에 이어 둔 연결을 센 것이다. 한 문항이 여러 줄에 이어지면 줄마다 센다. ~는 문항 배점을 소문항 수로 나눈 어림)")
    shown = st["asked"] if not opts.k else st["asked"][: opts.k]
    for r in shown:
        bits = []
        if r["n_items"]:
            bits.append(f"문항 {r['n_items']} ({', '.join(f'{k}×{v}' for k, v in r['exams'].items())})")
            if r["points"]:
                bits.append(f"배점 {'~' if r['points_approx'] else ''}{r['points']:g}")
        if r["hints"]:
            bits.append(f"후기 언급 {len(r['hints'])}")
        if r["weak"]:
            bits.append(f"약점 {r['weak_seen']}회 ({', '.join(w['id'] for w in r['weak'])})")
        ids = ", ".join(x["id"] + (f"({', '.join(x['parts'])})" if x["parts"] else "") for x in r["items"])
        out(f"  {r['file']} p{r['pages']} {one_line(r['title'], 44)} | " + " · ".join(bits) + (f" | {ids}" if ids else ""))
    if len(shown) < len(st["asked"]):
        out(f"  … 외 {len(st['asked']) - len(shown)}줄 (-k 0)")
    if not st["asked"]:
        out("  없음: 카드에 시험 단서가 이어져 있지 않다 (xcram link <과목 폴더> suggest)")
    out(f"\n한 번도 묻지 않은 곳 {len(st['gaps'])}줄 (이어진 시험 단서가 없다. 안 나온다는 뜻이 아니다: 단서가 적거나 연결이 빠졌을 수 있다)")
    by_file = defaultdict(list)
    for r in st["gaps"]:
        by_file[r["file"]].append(f"p{r['pages']} {one_line(r['title'], 30)}")
    for name, rows in by_file.items():
        out(f"  {name}: " + " / ".join(rows))
    if st["unlinked_items"]:
        out(f"\n강의 쪽에 이어지지 않은 시험지 문항 {len(st['unlinked_items'])}개: {', '.join(st['unlinked_items'])}")
        out("  (범위 밖이거나 연결이 빠진 것이다. 후보 보기: xcram link <과목 폴더> suggest)")
    return 0


def _write_draft(course: Path, c, scope) -> int:
    if not any(cf.cards for cf in c.cardfiles if cf.source.kind == "lecture"):
        out("강의 카드가 없다: 초안을 만들 재료가 없다 (x-tutor의 references/cards.md로 카드를 먼저 쓴다)")
        return 1
    topics = draft_topics(c, scope)
    path = course / "work" / "topic_map.draft.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"topics": topics}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    rows = sum(t["draft"]["outline_rows"] for t in topics)
    out(f"토픽 지도 초안: {path} (토픽 후보 {len(topics)}개. 강의 목차 {rows}줄에서 같은 토픽이 이어지는 줄과 머리 쪽을 합쳤다)")
    if scope is not None:
        out(scope_notice(scope, len(scope_hidden(c, scope))))
    out("  id · 쪽 · 강의 비중 · 이어진 문항(배점) · 후기 언급")
    for t in topics:
        d = t["draft"]
        lec = t["lectures"][0]
        span = f"{Path(lec['file']).stem} p{lec['pages'][0]}" + (f"-{lec['pages'][-1]}" if len(lec["pages"]) > 1 else "")
        bits = [f"{t['lecture_share']:.3f}"]
        if d["n_items"]:
            bits.append(f"문항 {d['n_items']}" + (f"({d['points']:g}점)" if d["points"] else ""))
        if d["hints"]:
            bits.append(f"후기 {len(d['hints'])}")
        out(f"  {t['id']} · {span} · " + " · ".join(bits) + f" · {one_line(t['title'], 40)}")
    out("다음: 합치거나 나누고 weight·grade·asked_as·note를 정해 work/topic_map.json으로 쓴다 (draft 칸은 옮기지 않는다)."
        " 이미 지도가 있으면 쓰던 토픽 id는 그대로 둔다.")
    return 0


# ── link ────────────────────────────────────────────────────

LINK_K = 4
QUERY_TERMS = 24


def _query_terms(text: str, keywords=()) -> list[str]:
    """문항 글에서 찾을 낱말: 키워드 먼저, 그다음 글에 나온 차례대로. 흔한 말은 뺀다."""
    found = [k.casefold() for k in keywords if len(k) >= 2 and k.casefold() not in STOPWORDS]
    for w in words(text):
        if w not in found and w not in STOPWORDS and not re.fullmatch(r"\d{1,2}", w):
            found.append(w)
    return found[:QUERY_TERMS]


def suggest(course: Path, c, ids: list[str], k: int) -> list[dict]:
    items = {x["id"]: x for x in (c.evidence or {}).get("items", [])}
    have = defaultdict(set)  # (문항, 소문항) → 이미 이어진 카드
    for src, rel, dst, part in c.links:
        if rel == "evidence":
            have[(dst, part.lower())].add(src)
            have[(dst, "*")].add(src)
    # 다른 시험의 거의 같은 문항(재출제·변형 후보)이 이미 이어져 있으면 그 쪽이 가장 좋은 후보다
    twins = defaultdict(list)  # (문항, 소문항) → [(닮은 문항, 소문항, 종류)]
    for p in c.repeats:
        if p["kind"] in ("same", "variant"):
            twins[(p["a"], p["part_a"].lower())].append((p["b"], p["part_b"], p["kind"]))
            twins[(p["b"], p["part_b"].lower())].append((p["a"], p["part_a"], p["kind"]))
    titles = {d.id: d for d in c.docs}
    rows = []
    for iid in ids:
        item = items[iid]
        _stem, parts = split_parts(item.get("text", ""))
        units = [(label, body) for label, body in parts] or [("", item.get("text", ""))]
        for label, body in units:
            terms = _query_terms(body, item.get("keywords", []) if not label else [])
            hits = search(course, "", kinds=["lecture"], k=k, terms=terms) if terms else []
            linked = have[(iid, label.lower())] | have[(iid, "")] if label else have[(iid, "*")]
            cands = []
            for other, other_part, kind in twins.get((iid, label.lower()), []) + (twins.get((iid, ""), []) if label else []):
                for cid in sorted(have[(other, other_part.lower())] if other_part else have[(other, "*")]):
                    d = titles.get(cid)
                    if d is not None and cid not in [x["id"] for x in cands]:
                        cands.append({"id": cid, "file": d.file, "page": d.page, "printed": d.label, "title": d.title, "score": None, "matched": [],
                                      "linked": cid in linked, "via": f"{other}{'#' + other_part if other_part else ''} ({REPEAT_KO[kind]})"})
            cands += [{"id": h["id"], "file": h["file"], "page": h["page"], "printed": h["printed"], "title": h["title"],
                       "score": h["score"], "matched": h["matched"], "linked": h["id"] in linked}
                      for h in hits if h["id"] not in [x["id"] for x in cands]]
            rows.append({"item": iid, "part": label, "text": one_line(body, 90), "linked": sorted(linked), "candidates": cands})
    return rows


def _write_cards(path: Path, data: dict) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def cmd_link(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="xcram link", description="강의 쪽 ↔ 시험 문항 잇기: 후보 보기, 잇기, 떼기")
    ap.add_argument("course", type=Path)
    sub = ap.add_subparsers(dest="action", required=True)
    sg = sub.add_parser("suggest", help="문항(소문항)마다 그 내용을 다룰 만한 강의 쪽 후보. 잇는 것은 읽고 정한다")
    sg.add_argument("ids", nargs="*", help="시험 문항 id (없으면 강의 쪽에 이어지지 않은 문항·소문항 전부)")
    sg.add_argument("--all", action="store_true", help="이미 이어진 문항도 다시 본다")
    sg.add_argument("-k", type=int, default=LINK_K, help=f"문항마다 후보 수 (기본 {LINK_K})")
    sg.add_argument("--json", action="store_true")
    for name, helptext in (("add", "카드의 evidence에 문항을 잇는다"), ("rm", "카드의 evidence에서 문항을 뗀다")):
        sp = sub.add_parser(name, help=helptext)
        sp.add_argument("card", help="강의 카드 id (Lecture_4#p21)")
        sp.add_argument("refs", nargs="+", metavar="문항 id[#소문항]", help="2022-2-mid-6 또는 2022-2-mid-6#a (소문항은 시험지의 표시 그대로)")
    opts = ap.parse_args(argv)
    course = _course(opts.course)
    c = collect(course)
    ev = c.evidence or {"items": [], "hints": []}
    items = {x["id"]: x for x in ev["items"]}
    known = _known_evidence(c)

    if opts.action == "suggest":
        bad = [i for i in opts.ids if i not in items]
        if bad:
            sys.exit(f"오류  없는 시험 문항: {', '.join(bad)}.{hint(bad[0], items)}")
        rows = suggest(course, c, opts.ids or list(items), opts.k)
        if not opts.ids and not opts.all:
            rows = [r for r in rows if not r["linked"]]
        if opts.json:
            out(json.dumps(rows, ensure_ascii=False, indent=2))
            return 0
        if not rows:
            out("후보를 볼 문항이 없다 (모든 문항·소문항이 강의 쪽에 이어져 있다. 다시 보려면 --all).")
            return 0
        out("강의 쪽 후보 (검색 점수 순. 겹친 낱말만 본 것이다: 그 쪽이 문항의 내용을 다루는지 카드를 읽고 정한다. 범위 밖 문항은 후보가 맞지 않는다)")
        last = None
        for r in rows:
            if r["item"] != last:
                last = r["item"]
                out(f"\n{r['item']}" + (f" ({items[last]['points']:g}점)" if "points" in items[last] else "")
                    + ("" if r["part"] else f": {r['text']}"))
            if r["part"]:
                out(f"  {r['text']}")
            if r["linked"]:
                out(f"      이미 이어짐: {', '.join(r['linked'])}")
            if not r["candidates"]:
                out("      후보 없음 (겹치는 낱말이 없다: 범위 밖이거나 표현이 다르다)")
            for h in r["candidates"]:
                where = f"p.{h['printed'] or h['page']}"
                how = f"닮은 문항 {h['via']}이 이어진 쪽" if h.get("via") else f"겹친 낱말: {', '.join(h['matched'][:6])}"
                score = "  닮음" if h.get("via") else f"{h['score']:6.2f}"
                out(f"      {score}  {h['id']} [{where}] {one_line(h['title'], 44)} | {how}" + ("  (이미 이어짐)" if h["linked"] else ""))
        out("\n잇기: xcram link <과목 폴더> add <카드 id> <문항 id[#소문항]> …")
        return 0

    by_id = {card["id"]: cf for cf in c.cardfiles for card in cf.cards}
    if opts.card not in by_id:
        sys.exit(f"오류  카드가 없다: {opts.card}.{hint(opts.card, by_id)}")
    cf = by_id[opts.card]
    if cf.source.kind != "lecture":
        sys.exit(f"오류  {opts.card}: evidence는 강의 카드에 단다 (교수 풀이 카드는 solves를 직접 적는다)")
    for ref in opts.refs:
        base, part = split_ref(ref)
        if base not in known:
            sys.exit(f"오류  시험 단서에 없다: {base}.{hint(base, known)}")
        if part and base in items and part.lower() not in [label.lower() for label, _ in split_parts(items[base].get('text', ''))[1]]:
            marks = [label for label, _ in split_parts(items[base].get("text", ""))[1]]
            sys.exit(f"오류  {base}에 소문항 '{part}'가 없다. 원문의 소문항 표시: {', '.join(marks) or '(없음)'}")
    data = json.loads(cf.path.read_text(encoding="utf-8"))
    card = next(x for x in data["cards"] if x["id"] == opts.card)
    before = list(card.get("evidence", []))
    if opts.action == "add":
        card["evidence"] = list(dict.fromkeys(before + opts.refs))
    else:
        card["evidence"] = [r for r in before if r not in opts.refs]
        if not card["evidence"]:
            card.pop("evidence")
    after = card.get("evidence", [])
    if after == before:
        out(f"바뀐 것이 없다  {opts.card}: evidence {', '.join(before) or '(없음)'}")
        return 0
    _write_cards(cf.path, data)
    out(f"{'이음' if opts.action == 'add' else '뗌'}  {opts.card}: evidence {', '.join(after) or '(없음)'}")
    return 0


# ── alias ───────────────────────────────────────────────────


def cmd_alias(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="xcram alias", description="동의어 묶음 (work/aliases.json). 검색이 질의어를 묶음의 다른 말로도 찾는다")
    ap.add_argument("course", type=Path)
    sub = ap.add_subparsers(dest="action")
    a = sub.add_parser("add", help="같은 것을 가리키는 말들을 한 묶음으로 (이미 있는 묶음의 말이 끼어 있으면 그 묶음에 더한다)")
    a.add_argument("terms", nargs="+", help='플립플롭 flip-flop FF  (띄어 쓴 말은 따옴표로: "bit band")')
    r = sub.add_parser("rm", help="말 하나를 묶음에서 뺀다")
    r.add_argument("term")
    opts = ap.parse_args(argv)
    course = _course(opts.course)
    groups = load_aliases(course)

    def save() -> None:
        aliases_path(course).parent.mkdir(parents=True, exist_ok=True)
        aliases_path(course).write_text(json.dumps({"groups": groups}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    if opts.action == "add":
        terms = list(dict.fromkeys(t.strip() for t in opts.terms if t.strip()))
        if len(terms) < 2:
            sys.exit("오류  말을 둘 이상 준다")
        folded = {t.casefold() for t in terms}
        merged, rest = list(terms), []
        for g in groups:
            if folded & {x.casefold() for x in g}:
                merged += [x for x in g if x.casefold() not in {m.casefold() for m in merged}]
            else:
                rest.append(g)
        groups[:] = rest + [merged]
        save()
        out(f"적음  {' = '.join(merged)}")
        return 0
    if opts.action == "rm":
        hit = next((g for g in groups if opts.term.casefold() in [x.casefold() for x in g]), None)
        if hit is None:
            sys.exit(f"오류  '{opts.term}'이 든 묶음이 없다.{hint(opts.term, [x for g in groups for x in g])}")
        hit[:] = [x for x in hit if x.casefold() != opts.term.casefold()]
        groups[:] = [g for g in groups if len(g) >= 2]
        save()
        out(f"뺌  {opts.term}")
        return 0
    if not groups:
        out("동의어 묶음이 없다.  xcram alias <과목 폴더> add 플립플롭 flip-flop FF")
        return 0
    for g in groups:
        out(" = ".join(g))
    return 0


# ── skeleton ────────────────────────────────────────────────

_TOP = re.compile(r"^\s*(?:(?:문제|문항|problem|question|prob\.?|q)\s*(\d{1,2})\s*[.):]?|\[(\d{1,2})\]|(\d{1,2})\s*[.)])(?=\s|$|[^\d])", re.I)
_SUB = re.compile(r"^\s*\(?([a-zA-Z]|[ㄱ-ㅎ]|[가나다라마바사아자차카타파하]|\d{1,2})\s*[.):]")


def skeleton(pages: dict[int, str]) -> list[dict]:
    """시험지 글에서 문항 뼈대를 뽑는다: 번호, 쪽, 배점, 소문항 표시와 배점, 뽑힌 글.
    큰 번호는 1부터 차례로 늘어나는 것만 문항으로 본다 (본문의 '3.' 같은 것을 문항으로 잘못 끊지 않게)."""
    def scan(any_start: bool) -> list[dict]:
        found: list[dict] = []
        expect = 1
        for page in sorted(pages):
            for line in pages[page].splitlines():
                m = _TOP.match(line)
                number = int(next(g for g in m.groups() if g)) if m else None
                if number is not None and (number in (expect, expect + 1) if found else number == 1 or any_start):
                    found.append({"number": str(number), "page": page, "lines": [line.strip()]})
                    expect = number + 1
                elif found:
                    found[-1]["lines"].append(line.rstrip())
        return found

    # 1번부터 시작하는 번호를 먼저 찾고, 없으면(시험지의 일부만 있는 파일) 처음 보이는 번호부터 센다
    found = scan(False) or scan(True)
    rows = []
    for q in found:
        text = "\n".join(q["lines"]).strip()
        body = "\n".join(q["lines"][1:]) if len(q["lines"]) > 1 else ""
        _stem, parts = split_parts(body)
        head = q["lines"][0] + " " + " ".join(q["lines"][1:3])
        points = points_breakdown(head)[0]
        table = points_of_parts(head + "\n" + "\n".join(b for _, b in parts)) if parts else {}
        sub = [{"part": label, **({"points": table[label.lower()][0]} if label.lower() in table and not table[label.lower()][1] else {})}
               for label, _ in parts]
        if points is None and sub and all("points" in s for s in sub):
            points = sum(s["points"] for s in sub)
        rows.append({"number": q["number"], "page": q["page"], **({"points": points} if points is not None else {}),
                     "parts": sub, "text": text})
    return rows


def cmd_skeleton(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="xcram skeleton", description="시험지 글에서 문항·소문항 경계와 배점을 뽑아 시험 단서 뼈대를 만든다")
    ap.add_argument("course", type=Path)
    ap.add_argument("file", nargs="?", help="input/exams/의 파일 (이름이나 일부. 없으면 전부)")
    ap.add_argument("--json", action="store_true", help="exam_evidence.json의 items에 옮겨 붙일 꼴로 찍는다 (id와 source는 채워야 한다)")
    opts = ap.parse_args(argv)
    course = _course(opts.course)
    sources = [s for s in input_sources(course, ("exams",)) if not s.is_image]
    if opts.file:
        want = opts.file.lower()
        hits = [s for s in sources if want in (s.stem.lower(), s.path.name.lower())] or [s for s in sources if want in s.path.name.lower()]
        if not hits:
            sys.exit(f"오류  '{opts.file}'에 해당하는 시험 파일이 없다.{hint(opts.file, [s.stem for s in sources])} "
                     f"있는 파일: {', '.join(s.path.name for s in sources) or '(없음)'}")
        sources = hits
    if not sources:
        out("글을 뽑을 수 있는 시험 파일(PDF)이 input/exams/에 없다. 이미지는 직접 보고 옮긴다.")
        return 0
    payload = []
    for src in sources:
        texts = src.texts(course)
        if not texts:
            out(f"{src.rel}: 아직 추출하지 않았다 (xcram extract <과목 폴더>)")
            continue
        junk = {p["page"] for p in (src.pages or []) if p.get("unreadable")}
        rows = skeleton({n: t for n, t in texts.items() if n not in junk})  # 읽을 수 없는 글 층은 문항으로 끊지 않는다
        chars = sum(len(t) for t in texts.values())
        if opts.json:
            payload.append({"file": src.rel, "items": [
                {"id": "@@", "source": "@@", "fidelity": "full", "number": r["number"], "page": r["page"],
                 **({"points": r["points"]} if "points" in r else {}), "text": r["text"]} for r in rows]})
            continue
        out(f"{src.rel}: {len(texts)}쪽, 글자 {chars}자 → 문항 {len(rows)}개" + (
            f", 배점 합 {sum(r.get('points', 0) for r in rows):g}" if any('points' in r for r in rows) else ""))
        scan = [p for p in (src.pages or []) if (p.get("scanned") and p.get("low_text")) or p.get("unreadable")]
        if scan:
            folder = src.extracted(course).relative_to(course).as_posix()
            shown = ", ".join(
                f"p.{p['page']} → " + (f"p{p['page']:03d}-L.png, p{p['page']:03d}-R.png" if p.get("columns") == 2 else f"p{p['page']:03d}.png")
                for p in scan[:12])
            out(f"  글 층이 없거나 읽을 수 없는 쪽 {len(scan)}개: 이미지를 보고 문항을 옮긴다 ({folder}/)")
            out(f"    {shown}" + (" …" if len(scan) > 12 else ""))
            checks = [p["page"] for p in (src.pages or []) if p.get("orientation_check")]
            if checks:
                out(f"    방향을 먼저 확인할 쪽 {', '.join(map(str, checks))}: {folder}/pages.png를 보고 "
                    f"xcram extract <과목 폴더> --rotate {src.path.name}:<쪽>=<원래 모습에서 시계 방향 각도>")
        if not rows and len(scan) < len(texts):
            out("  문항 번호를 찾지 못했다 (번호 표시가 다르다). 쪽 이미지를 보고 옮긴다.")
        for r in rows:
            sub = ", ".join(s["part"] + (f"({s['points']:g}점)" if "points" in s else "") for s in r["parts"])
            out(f"  {r['number']}번  p.{r['page']}" + (f"  {r['points']:g}점" if "points" in r else "  배점 못 찾음")
                + (f"  소문항 {sub}" if sub else "") + f"  | {one_line(r['text'], 70)}")
    if opts.json:
        out(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        out("\n(글에서 번호·소문항 표시·배점만 기계적으로 끊은 뼈대다. 2단으로 알아본 쪽은 왼쪽 단 → 오른쪽 단 순서지만, 못 알아본 쪽은 순서가 섞일 수 있고 그림·수식은 빠진다.")
        out(" 쪽 이미지와 견줘 원문을 맞춘 뒤 work/exam_evidence.json에 옮긴다: --json이 옮겨 붙일 꼴을 준다)")
    return 0


# ── figures ─────────────────────────────────────────────────

FIG_DISTANCE = 3  # 64비트 지문에서 이만큼까지 다르면 같은 그림으로 본다 (6이면 다른 그림도 걸린다)
FIG_COMMON = 0.3  # 한 파일의 쪽 가운데 이 비율 넘게 나오는 그림(로고, 틀)은 뺀다


def cmd_figures(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="xcram figures", description="같은 그림이 다른 자료에 또 나오는 곳 (그림 지문이 가까운 쪽들)")
    ap.add_argument("course", type=Path)
    ap.add_argument("--distance", type=int, default=FIG_DISTANCE, help=f"지문이 이만큼까지 다르면 같은 그림 (기본 {FIG_DISTANCE}, 0이면 똑같은 것만)")
    ap.add_argument("--within", action="store_true", help="같은 파일 안에서 되풀이되는 그림도 보인다 (기본: 다른 파일끼리만)")
    ap.add_argument("--json", action="store_true")
    opts = ap.parse_args(argv)
    course = _course(opts.course)
    figs = []  # (지문 값, 종류, 파일, 분류, 쪽)
    missing = []
    for src in input_sources(course, ("lectures", "exams", "solutions")):
        if src.is_image or not src.pages:
            continue
        if not any("figs" in p for p in src.pages):
            missing.append(src.path.name)
            continue
        seen = Counter(h for p in src.pages for h in set(p.get("figs", [])))
        for p in src.pages:
            for h in p.get("figs", []):
                if seen[h] > max(2, FIG_COMMON * len(src.pages)):
                    continue
                kind = "drawn" if h.startswith("v") else "image"
                figs.append((int(h.lstrip("v"), 16), kind, src.stem, src.group, p["page"]))
    if missing and not opts.json:
        out(f"그림 지문이 없는 파일: {', '.join(missing)}  (예전에 추출한 것이다: xcram extract <과목 폴더> --force)")
    pairs = []
    for i, a in enumerate(figs):
        for b in figs[i + 1:]:
            if a[1] != b[1] or (a[2] == b[2] and (not opts.within or a[4] == b[4])):
                continue
            d = bin(a[0] ^ b[0]).count("1")
            if d <= opts.distance:
                pairs.append({"distance": d, "kind": a[1], "a": {"file": a[2], "group": a[3], "page": a[4]},
                              "b": {"file": b[2], "group": b[3], "page": b[4]}})
    pairs.sort(key=lambda p: (p["a"]["group"] == p["b"]["group"], p["distance"], natural_key(p["a"]["file"]), p["a"]["page"]))
    if opts.json:
        out(json.dumps(pairs, ensure_ascii=False, indent=2))
        return 0
    if not pairs:
        out(f"다른 자료에 또 나오는 그림을 찾지 못했다 (그림 지문 {len(figs)}개를 견줌). 스캔한 시험지의 그림은 쪽 전체가 한 장이라 잡히지 않는다.")
        return 0
    out(f"같은 그림으로 보이는 곳 {len(pairs)}쌍 (그림 지문 {len(figs)}개를 견줌. 후보일 뿐이다: 쪽 이미지를 보고 같은 그림인지 정한다)")
    for p in pairs[:40]:
        a, b = p["a"], p["b"]
        what = "박힌 이미지" if p["kind"] == "image" else "그린 그림"
        out(f"  {a['file']} PDF {a['page']}쪽 ({a['group']})  ↔  {b['file']} PDF {b['page']}쪽 ({b['group']})   {what}, 차이 {p['distance']}")
    if len(pairs) > 40:
        out(f"  … 외 {len(pairs) - 40}쌍 (--json)")
    out("(쪽은 PDF의 쪽이다. 보기: xcram page <과목 폴더> <파일> <쪽> --pdf)")
    return 0


COMMANDS = {"repeats": cmd_repeats, "stats": cmd_stats, "link": cmd_link, "alias": cmd_alias, "skeleton": cmd_skeleton,
            "figures": cmd_figures}
