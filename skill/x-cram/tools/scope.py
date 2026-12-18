#!/usr/bin/env python3
"""시험 범위: 파일과 쪽 구간으로 한 번 정해 두면 search, map, stats, pool, draw가 그 안에서만 본다.

    xcram scope <과목 폴더>                                   정해 둔 범위와 지금 쓰는 범위
    xcram scope <과목 폴더> set mid Lecture_2 Lecture_4:1-30   범위 'mid'를 정하고 바로 쓴다 (쪽은 슬라이드에 찍힌 번호)
    xcram scope <과목 폴더> use mid | use all                  쓰는 범위 바꾸기 / 범위 풀기
    xcram scope <과목 폴더> rm mid

work/scopes.json에 적는다. 쓰는 범위가 있으면 명령마다 첫 줄에 무엇을 가렸는지 알린다.
한 번만 범위를 벗어나 보려면 그 명령에 --scope all (다른 범위로 보려면 --scope <이름>).

범위 안인지는 이렇게 정한다.
  강의 카드     그 파일·쪽이 범위 안
  시험 문항·후기  이어진 강의 쪽이 하나라도 범위 안. 이어진 강의 쪽이 없으면 알 수 없으니 가리지 않는다
  교수 풀이     푸는 문항이 모두 가려졌을 때만 가린다
  문제         근거 쪽이 모두 범위 안 (기출은 근거가 없으면 그 시험 문항을 따른다)
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from textkit import hint  # noqa: E402


def scopes_path(course: Path) -> Path:
    return course / "work" / "scopes.json"


def _load(course: Path) -> dict:
    try:
        data = json.loads(scopes_path(course).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    data.setdefault("scopes", {})
    data.setdefault("active", None)
    return data


def _spans(text: str | None) -> list[tuple[int, int]]:
    spans = []
    for piece in re.split(r"[,\s]+", text or ""):
        if m := re.fullmatch(r"p?(\d+)(?:[-~–](\d+))?", piece):
            a, b = int(m.group(1)), int(m.group(2) or m.group(1))
            spans.append((min(a, b), max(a, b)))
    return spans


@dataclass
class Scope:
    name: str
    rules: list[dict] = field(default_factory=list)  # {"file": 이름이나 glob, "pages": "1-30" 또는 없음}
    note: str = ""

    def has(self, file: str, page: int | None, label: str | None = None) -> bool:
        """그 파일의 그 쪽이 범위 안인가. 쪽은 슬라이드에 찍힌 번호(label)로 견주고, 없으면 PDF 쪽으로 견준다."""
        stem, name = Path(file).stem.lower(), Path(file).name.lower()
        number = int(label) if label and str(label).isdigit() else page
        for rule in self.rules:
            pat = rule["file"].lower()
            if not (fnmatch.fnmatchcase(stem, pat) or fnmatch.fnmatchcase(name, pat)):
                continue
            spans = _spans(rule.get("pages"))
            if not spans or number is None or any(a <= number <= b for a, b in spans):
                return True
        return False

    def describe(self) -> str:
        return ", ".join(r["file"] + (f" p.{r['pages']}" if r.get("pages") else "") for r in self.rules)


def load_scope(course: Path, name: str | None = None) -> Scope | None:
    """쓸 범위. name이 None이면 지금 쓰는 범위, 'all'이면 범위 없음."""
    data = _load(course)
    name = data["active"] if name is None else name
    if not name or name == "all":
        return None
    if name not in data["scopes"]:
        sys.exit(f"오류  범위 '{name}'가 없다.{hint(name, data['scopes'])} 정해 둔 범위: {', '.join(data['scopes']) or '(없음)'}"
                 "  (xcram scope <과목 폴더> set <이름> <파일[:쪽]> …)")
    raw = data["scopes"][name]
    return Scope(name=name, rules=[r for r in raw.get("files", []) if isinstance(r, dict) and r.get("file")], note=raw.get("note", ""))


def hidden_ids(docs, links, scope: Scope | None) -> set[str]:
    """범위 밖이라 가릴 문서 id. docs: (id, kind, file, page, label) … / links: (src, rel, dst, part) …"""
    if scope is None:
        return set()
    docs = list(docs)
    kind_of = {d[0]: d[1] for d in docs}
    lecture_in = {d[0]: scope.has(d[2], d[3], d[4]) for d in docs if d[1] == "lecture"}
    hidden = {did for did, ok in lecture_in.items() if not ok}
    asked_by: dict[str, list[str]] = {}  # 시험 단서 → 그 내용을 다루는 강의 카드
    solves: dict[str, list[str]] = {}  # 풀이 카드 → 푸는 문항
    cites: dict[str, list[str]] = {}  # 문제 → 근거 강의 카드
    based: dict[str, list[str]] = {}  # 문제 → 바탕이 된 시험 단서
    for src, rel, dst, _part in links:
        if rel == "evidence" and kind_of.get(src) == "lecture":
            asked_by.setdefault(dst, []).append(src)
        elif rel == "solves":
            solves.setdefault(src, []).append(dst)
        elif rel == "cites":
            cites.setdefault(src, []).append(dst)
        elif rel in ("past", "modeled_on"):
            based.setdefault(src, []).append(dst)
    for did, kind, *_ in docs:
        if kind in ("exam", "hint"):
            cards = asked_by.get(did, [])
            if cards and not any(lecture_in.get(c) for c in cards):
                hidden.add(did)
    for did, kind, file, page, label in docs:
        if kind == "solution":
            items = solves.get(did, [])
            if items and all(i in hidden for i in items):
                hidden.add(did)
        elif kind == "question":
            pages = cites.get(did, [])
            if pages:
                # 근거 카드가 색인에 없으면(건너뛴 쪽 등) 파일·쪽으로 직접 견준다
                if not all(lecture_in[c] if c in lecture_in else _cite_in(scope, c) for c in pages):
                    hidden.add(did)
            elif based.get(did) and all(i in hidden for i in based[did]):
                hidden.add(did)
    return hidden


def _cite_in(scope: Scope, card_id: str) -> bool:
    m = re.fullmatch(r"(.+?)#p(\d+)(#\d+)?", card_id)
    return scope.has(m.group(1), int(m.group(2))) if m else True


def notice(scope: Scope | None, n_hidden: int) -> str:
    if scope is None:
        return ""
    return f"지금 보는 범위: {scope.name} ({scope.describe()}) · 범위 밖 {n_hidden}건을 가렸다 · 전부 보려면 --scope all"


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="xcram scope", description="시험 범위 정하기 (work/scopes.json)")
    ap.add_argument("course", type=Path)
    sub = ap.add_subparsers(dest="action")
    s = sub.add_parser("set", help="범위를 정하고 바로 쓴다")
    s.add_argument("name")
    s.add_argument("files", nargs="+", metavar="파일[:쪽]", help="Lecture_2 (파일 전체), Lecture_4:1-30 (찍힌 번호 1-30쪽), 'Lecture_[2-4]*' (glob)")
    s.add_argument("--note", default="", help="무슨 범위인지 (예: 2026 중간고사)")
    u = sub.add_parser("use", help="쓰는 범위를 바꾼다. all이면 범위를 푼다")
    u.add_argument("name")
    r = sub.add_parser("rm", help="범위를 지운다")
    r.add_argument("name")
    opts = ap.parse_args(argv)
    course = opts.course.resolve()
    if not course.is_dir():
        sys.exit(f"오류  과목 폴더가 없다: {course}")
    data = _load(course)

    def save() -> None:
        scopes_path(course).parent.mkdir(parents=True, exist_ok=True)
        scopes_path(course).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    if opts.action == "set":
        if opts.name == "all":
            sys.exit("오류  'all'은 범위를 푼다는 뜻으로 쓴다. 다른 이름을 준다")
        known = sorted(p for p in (course / "input" / "lectures").glob("*") if p.is_file() and not p.name.startswith("."))
        names = [p.stem for p in known] + [p.name for p in known]
        rules = []
        for spec in opts.files:
            file, _, pages = spec.partition(":")
            if pages and not _spans(pages):
                sys.exit(f"오류  '{spec}': 쪽은 1-30, 1-10,15-20 꼴로 준다")
            if not any(fnmatch.fnmatchcase(n.lower(), file.lower()) for n in names):
                sys.exit(f"오류  '{file}'에 맞는 강의자료가 없다.{hint(file, [p.stem for p in known])} 있는 파일: {', '.join(p.name for p in known) or '(없음)'}")
            rules.append({"file": file, **({"pages": pages} if pages else {})})
        data["scopes"][opts.name] = {"files": rules, **({"note": opts.note} if opts.note else {})}
        data["active"] = opts.name
        save()
        print(f"적음  범위 {opts.name}: {Scope(opts.name, rules).describe()}  (지금부터 이 범위로 본다. 풀려면 xcram scope <과목 폴더> use all)")
        return 0
    if opts.action == "use":
        if opts.name != "all" and opts.name not in data["scopes"]:
            sys.exit(f"오류  범위 '{opts.name}'가 없다.{hint(opts.name, data['scopes'])} 정해 둔 범위: {', '.join(data['scopes']) or '(없음)'}")
        data["active"] = None if opts.name == "all" else opts.name
        save()
        print("범위를 풀었다 (전부 본다)" if opts.name == "all" else f"지금부터 범위 {opts.name}로 본다")
        return 0
    if opts.action == "rm":
        if opts.name not in data["scopes"]:
            sys.exit(f"오류  범위 '{opts.name}'가 없다.{hint(opts.name, data['scopes'])}")
        del data["scopes"][opts.name]
        if data["active"] == opts.name:
            data["active"] = None
        save()
        print(f"지움  범위 {opts.name}")
        return 0
    if not data["scopes"]:
        print("정해 둔 범위가 없다 (전부 본다).  xcram scope <과목 폴더> set <이름> <파일[:쪽]> …")
        return 0
    for name, raw in data["scopes"].items():
        mark = "* " if name == data["active"] else "  "
        sc = Scope(name, raw.get("files", []), raw.get("note", ""))
        print(f"{mark}{name}: {sc.describe()}" + (f"  ({sc.note})" if sc.note else ""))
    print("(* 지금 쓰는 범위)" if data["active"] else "(지금은 범위 없이 전부 본다)")
    return 0
