#!/usr/bin/env python3
"""풀이 결과와 복습 일정. 기록하고 세고 날짜를 계산할 뿐, 약점으로 적을지는 튜터가 정한다.

    xcram result <과목 폴더> add q-0003=o 2022-2-mid-6#a=x [--note 메모]   맞음(o)·틀림(x)을 적는다 (work/results.json)
    xcram result <과목 폴더>                                             토픽별 정답률, 두 번 넘게 틀린 곳(약점 후보)
    xcram review <과목 폴더> [--exam 2026-12-22]                         오늘 다시 볼 약점, 시험일까지의 일정
    xcram review <과목 폴더> ok w-01                                     다시 봤고 맞게 풀었다: 다음 상자로 (간격이 늘어난다)

복습 일정은 Leitner 방식이다. 약점마다 상자(1–5)가 있고 상자마다 간격이 있다: 1일, 2일, 4일, 7일, 14일.
맞게 풀면(review ok) 다음 상자로, 또 틀리면(xcram weak seen) 상자 1로 돌아간다. 시험일을 주면 간격을 남은 날에 맞춰 줄인다.
"""

from __future__ import annotations

import argparse
import datetime
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from index import (_course, _known_evidence, _load, collect, labels_by_stem, load_weak, one_line, out, outline_rows,  # noqa: E402
                   split_ref, weak_path)
from scope import load_scope  # noqa: E402
from textkit import hint  # noqa: E402

INTERVALS = {1: 1, 2: 2, 3: 4, 4: 7, 5: 14}
LAST_BOX = max(INTERVALS)


def results_path(course: Path) -> Path:
    return course / "work" / "results.json"


def load_results(course: Path) -> list[dict]:
    data = _load(results_path(course), {})
    rows = data.get("attempts", []) if isinstance(data, dict) else []
    return [r for r in rows if isinstance(r, dict) and "id" in r and "ok" in r]


def _groups(c):
    """기록할 수 있는 id → (묶어 셀 이름, 그 내용을 다루는 강의 카드들).
    문제는 토픽으로, 시험 문항은 토픽 지도가 있으면 토픽으로, 없으면 이어진 강의 쪽의 목차 줄로 묶는다."""
    found: dict[str, tuple[str, list[str]]] = {}
    for qid, q in c.questions.items():
        found[qid] = (f"토픽 {q['topic']}", [f"{Path(s['file']).stem}#p{s['page']}" for s in q.get("sources", [])])
    topic_of = {}
    for t in c.topics:
        for ref in t.get("evidence", []) or []:
            topic_of.setdefault(ref, t["id"])
    known = _known_evidence(c)
    row_of = {}  # 카드 id → 목차 줄 이름
    for cf in c.cardfiles:
        if cf.source.kind != "lecture":
            continue
        labels = cf.labels
        for r in outline_rows(cf, known):
            for p in r["pages"]:
                row_of[f"{cf.source.stem}#p{p}"] = f"{cf.source.stem} p{labels.span(r['pages'])} {one_line(r['title'], 36)}"
    cards_of = defaultdict(list)
    for src, rel, dst, part in c.links:
        if rel == "evidence":
            cards_of[(dst, part.lower())].append(src)
            cards_of[(dst, "*")].append(src)
    item_ids = {item["id"] for item in (c.evidence or {}).get("items", [])}

    def resolve(ref: str) -> tuple[str, list[str]] | None:
        base, part = split_ref(ref)
        if base in c.questions:
            return found[base]
        if base not in item_ids:
            return None
        cards = cards_of.get((base, part.lower())) or cards_of.get((base, "")) or cards_of.get((base, "*")) or []
        cards = list(dict.fromkeys(cards))
        if base in topic_of:
            return f"토픽 {topic_of[base]}", cards
        name = next((row_of[cid] for cid in cards if cid in row_of), None)
        return (name or "(강의 쪽에 이어지지 않은 문항)"), cards

    return resolve


def cmd_result(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="xcram result", description="풀이 결과 기록과 토픽별 정답률 (work/results.json)")
    ap.add_argument("course", type=Path)
    sub = ap.add_subparsers(dest="action")
    a = sub.add_parser("add", help="맞음·틀림을 적는다")
    a.add_argument("marks", nargs="+", metavar="id=o|x", help="q-0003=o 2022-2-mid-6#a=x (문제 id나 시험 문항 id[#소문항])")
    a.add_argument("--note", default="", help="무엇을 틀렸는지 등 (이번에 적는 것 모두에 붙는다)")
    a.add_argument("--date", help="푼 날 (기본 오늘)")
    ap.add_argument("--json", action="store_true")
    opts = ap.parse_args(argv)
    course = _course(opts.course)
    c = collect(course)
    resolve = _groups(c)
    rows = load_results(course)

    if opts.action == "add":
        date = opts.date or datetime.date.today().isoformat()
        known = list(c.questions) + [x["id"] for x in (c.evidence or {}).get("items", [])]
        new = []
        for mark in opts.marks:
            m = re.fullmatch(r"(.+?)=([oOxX○×✓✗]|ok|right|wrong|맞음|틀림)", mark)
            if not m:
                sys.exit(f"오류  '{mark}': <id>=o 또는 <id>=x 꼴로 적는다")
            if resolve(m.group(1)) is None:
                sys.exit(f"오류  '{m.group(1)}': 그런 문제나 시험 문항이 없다.{hint(split_ref(m.group(1))[0], known)}")
            new.append({"date": date, "id": m.group(1), "ok": m.group(2).lower() in ("o", "○", "✓", "ok", "right", "맞음"),
                        **({"note": opts.note} if opts.note else {})})
        rows += new
        results_path(course).parent.mkdir(parents=True, exist_ok=True)
        results_path(course).write_text(json.dumps({"attempts": rows}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        out("적음  " + ", ".join(f"{r['id']} {'맞음' if r['ok'] else '틀림'}" for r in new))

    groups: dict[str, dict] = {}
    per_id = defaultdict(lambda: {"tries": 0, "wrong": 0})
    for r in rows:
        got = resolve(r["id"])
        name, cards = got if got else ("(지금은 없는 id)", [])
        g = groups.setdefault(name, {"name": name, "tries": 0, "right": 0, "wrong_ids": [], "cards": [], "last": ""})
        g["tries"] += 1
        g["right"] += bool(r["ok"])
        g["last"] = max(g["last"], r.get("date", ""))
        per_id[r["id"]]["tries"] += 1
        if not r["ok"]:
            g["wrong_ids"].append(r["id"])
            g["cards"] += [x for x in cards if x not in g["cards"]]
            per_id[r["id"]]["wrong"] += 1
    active = [w for w in load_weak(course) if not w.get("resolved")]

    def covered(g: dict) -> list[str]:
        """이 묶음의 실수를 이미 적어 둔 약점들 (토픽 이름이나 강의 쪽이 겹치는 것)."""
        return [w.get("id", "?") for w in active
                if f"토픽 {w.get('topic')}" == g["name"] or set(w.get("cards", [])) & set(g["cards"])]

    table = sorted(groups.values(), key=lambda g: (g["right"] / g["tries"], -g["tries"], g["name"]))
    candidates = [g for g in table if len(g["wrong_ids"]) >= 2 and not covered(g)]
    if opts.json:
        out(json.dumps({"groups": [{**g, "weak_points": covered(g)} for g in table],
                        "weak_candidates": [g["name"] for g in candidates]}, ensure_ascii=False, indent=2))
        return 0
    if not rows:
        out("풀이 결과 기록이 없다.  xcram result <과목 폴더> add <문제 id>=o <문항 id>=x")
        return 0
    total, right = sum(g["tries"] for g in table), sum(g["right"] for g in table)
    out(f"풀이 결과 {total}건, 맞음 {right}건 ({right / total:.0%}). 정답률이 낮은 순:")
    for g in table:
        weak = covered(g)
        out(f"  {g['right']}/{g['tries']} ({g['right'] / g['tries']:.0%})  {g['name']}"
            + (f"  · 틀린 것: {', '.join(dict.fromkeys(g['wrong_ids']))}" if g["wrong_ids"] else "")
            + (f"  · 약점 {', '.join(weak)}" if weak else ""))
    again = [f"{i} ({v['wrong']}번)" for i, v in per_id.items() if v["wrong"] >= 2]
    if again:
        out(f"같은 것을 두 번 넘게 틀림: {', '.join(again)}")
    if candidates:
        out("\n약점 후보 (두 번 넘게 틀렸는데 약점 기록에 없다. 무엇을 틀리는지 확인되면 적는다):")
        for g in candidates:
            cards = " ".join(g["cards"][:3])
            out(f"  {g['name']}: 틀림 {len(g['wrong_ids'])}번 ({', '.join(dict.fromkeys(g['wrong_ids']))})")
            out(f'    xcram weak <과목 폴더> add {"--card " + cards if cards else "--topic <토픽>"} --what "<무엇을 틀리는지>"')
    return 0


# ── review ──────────────────────────────────────────────────


def _date(text: str | None) -> datetime.date | None:
    try:
        return datetime.date.fromisoformat(str(text)[:10])
    except (TypeError, ValueError):
        return None


def interval(box: int, today: datetime.date, exam: datetime.date | None) -> int:
    """다음에 볼 때까지의 날 수. 시험일이 있으면 남은 날의 절반을 넘지 않게 줄인다 (시험 전에 적어도 한 번은 더 본다)."""
    days = INTERVALS[min(max(box, 1), LAST_BOX)]
    if exam is not None and exam > today:
        days = min(days, max(1, (exam - today).days // 2))
    return days


def due_date(w: dict, today: datetime.date, exam: datetime.date | None) -> datetime.date:
    """약점을 다시 볼 날. 적힌 due가 있으면 그것, 없으면 마지막으로 본 날에서 상자 간격만큼 뒤."""
    if (d := _date(w.get("due"))) is not None:
        return d
    last = _date(w.get("last")) or today
    return last + datetime.timedelta(days=interval(w.get("box", 1), last, exam))


def cmd_review(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="xcram review", description="오늘 다시 볼 약점과 시험일까지의 복습 일정 (Leitner)")
    ap.add_argument("course", type=Path)
    ap.add_argument("action", nargs="?", choices=("ok",), help="ok: 다시 봤고 맞게 풀었다 (다음 상자로)")
    ap.add_argument("id", nargs="?", help="약점 id (w-01)")
    ap.add_argument("--exam", metavar="YYYY-MM-DD", help="시험일을 적어 둔다 (work/review.json). 간격을 남은 날에 맞춘다. none이면 지운다")
    ap.add_argument("--date", metavar="YYYY-MM-DD", help="오늘 대신 이 날로 본다")
    ap.add_argument("--json", action="store_true")
    opts = ap.parse_args(argv)
    course = _course(opts.course)
    cfg_path = course / "work" / "review.json"
    cfg = _load(cfg_path, {}) or {}
    if opts.exam:
        if opts.exam == "none":
            cfg.pop("exam_date", None)
        elif _date(opts.exam) is None:
            sys.exit(f"오류  '{opts.exam}': 날짜는 2026-12-22 꼴로 준다")
        else:
            cfg["exam_date"] = opts.exam
        cfg_path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    today = _date(opts.date) or datetime.date.today()
    exam = _date(cfg.get("exam_date"))
    items = load_weak(course)

    if opts.action == "ok":
        if not opts.id:
            sys.exit("오류  약점 id를 준다: xcram review <과목 폴더> ok w-01")
        w = next((x for x in items if x.get("id") == opts.id), None)
        if w is None:
            sys.exit(f"오류  {opts.id}가 없다.{hint(opts.id, [x.get('id', '') for x in items])}")
        box = min(w.get("box", 1) + 1, LAST_BOX)
        graduated = w.get("box", 1) >= LAST_BOX
        w.update(box=box, due=(today + datetime.timedelta(days=interval(box, today, exam))).isoformat(), reviewed=today.isoformat())
        weak_path(course).write_text(json.dumps({"items": items}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        out(f"적음  {w['id']}: 상자 {box}, 다음에 볼 날 {w['due']}"
            + (f". 마지막 상자를 통과했다: 고쳐졌다고 보면 xcram weak <과목 폴더> resolved {w['id']}" if graduated else ""))
        return 0

    active = [w for w in items if not w.get("resolved")]
    # 시험 범위가 정해져 있으면 범위 밖 약점(적어 둔 강의 쪽이 모두 범위 밖)은 뒤로 돌리고 표시한다
    scope = load_scope(course)
    labels = labels_by_stem(course) if scope else {}

    def outside(w: dict) -> bool:
        spots = [(m.group(1), int(m.group(2))) for cid in w.get("cards", []) if (m := re.fullmatch(r"(.+?)#p(\d+)(#\d+)?", str(cid)))]
        return bool(scope and spots and not any(scope.has(f, p, labels[f].label(p) if f in labels else None) for f, p in spots))

    rows = sorted(({"id": w.get("id", "?"), "box": w.get("box", 1), "due": due_date(w, today, exam).isoformat(), "seen": w.get("seen", 1),
                    "what": w.get("what", ""), "cards": w.get("cards", []), "topic": w.get("topic", "-"), "outside": outside(w)} for w in active),
                  key=lambda r: (r["outside"], r["due"], r["box"], -r["seen"], r["id"]))
    due = [r for r in rows if r["due"] <= today.isoformat()]
    if opts.json:
        out(json.dumps({"today": today.isoformat(), "exam_date": cfg.get("exam_date"), "due": due, "later": [r for r in rows if r not in due]},
                       ensure_ascii=False, indent=2))
        return 0
    head = f"오늘({today.isoformat()}) 다시 볼 약점 {len(due)}개 / 남은 약점 {len(rows)}개"
    if exam:
        left = (exam - today).days
        head += f" · 시험 {exam.isoformat()} ({'D-' + str(left) if left > 0 else 'D-day' if left == 0 else '지남'})"
    out(head)
    if not rows:
        out("약점 기록이 없다 (또는 모두 고쳐졌다).")
        return 0
    for r in due:
        out(f"  {r['id']}  상자 {r['box']} · {r['seen']}회 틀림 · {r['what']}" + (f"  (강의 쪽 {', '.join(r['cards'][:3])})" if r["cards"] else "")
            + (f"  [범위 {scope.name} 밖]" if r["outside"] else ""))
    if due:
        out("  → 같은 유형을 다시 내 보고: 맞으면 xcram review <과목 폴더> ok <id>, 또 틀리면 xcram weak <과목 폴더> seen <id>")
    later = [r for r in rows if r not in due]
    if later:
        by_day = defaultdict(list)
        for r in later:
            by_day[r["due"]].append(r["id"] + ("[범위 밖]" if r["outside"] else ""))
        out("이후: " + " / ".join(f"{day} {', '.join(ids)}" for day, ids in sorted(by_day.items())[:10]))
    if exam and exam > today and rows:
        per_day = -(-len(rows) // max((exam - today).days, 1))
        out(f"(시험 전까지 남은 약점을 한 번씩 더 보려면 하루 {per_day}개꼴)")
    return 0


COMMANDS = {"result": cmd_result, "review": cmd_review}
