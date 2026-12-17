#!/usr/bin/env python3
"""문제 JSON과 문제집 구성을 검사한다.

    xcram validate <과목 폴더>

문제: 스키마, 파일 이름과 id 일치, 문제집이 가리키는 id의 존재, 그림 파일 존재, 객관식 정답 범위.
시험 단서(work/exam_evidence.json): 스키마, id 중복, 출처 참조, 문제의 modeled_on 참조.
Typst 문법은 build.py가 문제별 컴파일로 본다. 문제가 아직 없는 과목도 검사할 수 있다.
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

from jsonschema import Draft202012Validator

SKILL = Path(__file__).resolve().parent.parent
SCHEMA_DIR = SKILL / "schema"

# 문제지에 찍히는 내용이 아니라 진행 상태·분류를 적는 필드. 해시에서 뺀다.
# (검증 통과로 status가 바뀌거나 회차·각도 표시를 달아도 "내용이 바뀌었다"로 잡히지 않게)
STATE_FIELDS = ("status", "rev", "flag_reason", "angle", "round", "variant_of")


@dataclass
class Course:
    path: Path
    workbook: dict = field(default_factory=dict)
    questions: dict[str, dict] = field(default_factory=dict)  # id → 문제
    invalid: set[str] = field(default_factory=set)  # 검사에 실패한 문제 파일의 id
    set_name: str | None = None  # 지금 다루는 세트 (None = workbook.json)
    evidence: dict | None = None  # work/exam_evidence.json (없으면 None)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def ordered_ids(self) -> list[str]:
        return [qid for sec in self.workbook.get("sections", []) for qid in sec.get("questions", [])]


def _load_json(path: Path, course: Course):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        course.errors.append(f"{path.name}: JSON 문법 오류 (줄 {e.lineno}, 칸 {e.colno}): {e.msg}")
    except OSError as e:
        course.errors.append(f"{path.name}: 읽을 수 없음: {e}")
    return None


def _schema_errors(validator: Draft202012Validator, data, label: str) -> list[str]:
    out = []
    for err in sorted(validator.iter_errors(data), key=lambda e: list(e.absolute_path)):
        where = "/".join(str(p) for p in err.absolute_path) or "(최상위)"
        out.append(f"{label}: {where}: {err.message}")
    return out


def figure_paths(q: dict) -> list[str]:
    """문제가 의존하는 파일 경로 (과목 폴더 기준)."""
    paths = []
    for f in q.get("figures", []):
        paths.append(f["file"])
        if "source" in f:
            paths.append(f["source"])
    if "solution_check" in q:
        paths.append(q["solution_check"])
    return paths


def markup_fields(q: dict) -> list[tuple[str, str]]:
    """Typst 마크업으로 해석되는 필드를 (JSON 경로, 내용)으로 나열한다."""
    fields = [("stem", q["stem"])]
    fields += [(f"choices[{i}]", c) for i, c in enumerate(q.get("choices", []))]
    for key in ("text", "unit", "model"):
        if key in q["answer"]:
            fields.append((f"answer.{key}", q["answer"][key]))
    fields += [(f"rubric[{i}].criterion", r["criterion"]) for i, r in enumerate(q.get("rubric", []))]
    fields.append(("explanation", q["explanation"]))
    return fields


def hashed_paths(q: dict) -> list[str]:
    """내용 해시에 들어가는 파일. 소스에서 만들어지는 그림은 결과물이 아니라 소스를 본다
    (그림을 다시 생성해도 내용이 바뀐 것으로 치지 않도록)."""
    paths = [f.get("source") or f["file"] for f in q.get("figures", [])]
    if "solution_check" in q:
        paths.append(q["solution_check"])
    return paths


def content_hash(course_path: Path, q: dict) -> str:
    """문제 내용의 해시. 본문과 그 문제가 쓰는 그림(또는 그림 소스)·스크립트 파일을 포함한다."""
    body = {k: v for k, v in q.items() if k not in STATE_FIELDS}
    h = hashlib.sha256(json.dumps(body, ensure_ascii=False, sort_keys=True).encode("utf-8"))
    for rel in sorted(hashed_paths(q)):
        p = course_path / rel
        h.update(rel.encode("utf-8"))
        h.update(p.read_bytes() if p.is_file() else b"<missing>")
    return h.hexdigest()[:16]


def set_path(course_path: Path, set_name: str | None) -> Path:
    """세트(문제집 구성) 파일의 경로. 이름이 없으면 기본 세트인 workbook.json."""
    return course_path / "workbook.json" if not set_name else course_path / "sets" / f"{set_name}.json"


def set_names(course_path: Path) -> list[str]:
    return sorted(p.stem for p in (course_path / "sets").glob("*.json"))


def load_course(course_path: Path, set_name: str | None = None) -> Course:
    """과목 폴더를 읽는다. set_name을 주면 workbook.json 대신 sets/<이름>.json을 문제집 구성으로 쓴다."""
    course = Course(path=course_path)
    course.set_name = set_name
    q_validator = Draft202012Validator(json.loads((SCHEMA_DIR / "question.schema.json").read_text(encoding="utf-8")))
    wb_validator = Draft202012Validator(json.loads((SCHEMA_DIR / "workbook.schema.json").read_text(encoding="utf-8")))

    wb_path = set_path(course_path, set_name)
    wb_label = wb_path.relative_to(course_path).as_posix()
    question_files = sorted((course_path / "questions").glob("*.json"))
    if not wb_path.is_file():
        if question_files or set_name:  # 문제가 아직 없는 단계에서는 문제집도 없는 게 정상
            course.errors.append(f"{wb_label}이 없다")
    else:
        wb = _load_json(wb_path, course)
        if wb is not None:
            errs = _schema_errors(wb_validator, wb, wb_label)
            course.errors += errs
            if not errs:
                course.workbook = wb

    for path in question_files:
        q = _load_json(path, course)
        if q is None:
            course.invalid.add(path.stem)
            continue
        errs = _schema_errors(q_validator, q, path.name)
        if errs:
            course.errors += errs
            course.invalid.add(path.stem)
            continue
        if q["id"] != path.stem:
            course.errors.append(f"{path.name}: id가 '{q['id']}'인데 파일 이름과 다르다")
            course.invalid.add(path.stem)
            continue
        course.questions[q["id"]] = q
        _check_question(course, q)

    _check_workbook(course)
    _load_evidence(course)
    return course


def _tilde_outside_code(text: str) -> bool:
    stripped = re.sub(r"```.*?```|`[^`]*`|//[^\n]*|\"[^\"\n]*\"", "", text, flags=re.S)
    return re.search(r"(?<!\\)~", stripped) is not None


def summary_warnings(course_path: Path) -> list[str]:
    """요약 파일(work/summary/*.typ)에서 흔한 실수를 찾는다."""
    out = []
    for p in sorted((course_path / "work" / "summary").glob("*.typ")):
        for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
            if _tilde_outside_code(line):
                out.append(f"work/summary/{p.name}:{n}: ~는 공백으로 찍힌다. 범위는 –(en dash)로 쓴다")
    return out


def evidence_level(evidence: dict | None) -> str:
    """시험 단서가 어느 수준까지 있는지. 뒤 단계의 전략을 가른다 (DESIGN.md 4장)."""
    if not evidence:
        return "none"
    fidelities = {item["fidelity"] for item in evidence["items"]}
    if "full" in fidelities:
        return "papers"
    if "recalled" in fidelities:
        return "recalled"
    return "hints" if evidence["hints"] else "none"


def _load_evidence(course: Course) -> None:
    path = course.path / "work" / "exam_evidence.json"
    if not path.is_file():
        return
    ev = _load_json(path, course)
    if ev is None:
        return
    validator = Draft202012Validator(json.loads((SCHEMA_DIR / "exam_evidence.schema.json").read_text(encoding="utf-8")))
    errs = _schema_errors(validator, ev, "exam_evidence.json")
    if errs:
        course.errors += errs
        return
    course.evidence = ev

    source_ids = [s["id"] for s in ev["sources"]]
    all_ids = source_ids + [x["id"] for x in ev["items"]] + [x["id"] for x in ev["hints"]]
    for dup in sorted({i for i in all_ids if all_ids.count(i) > 1}):
        course.errors.append(f"exam_evidence.json: id '{dup}'가 겹친다")
    for src in ev["sources"]:
        if "file" in src and not (course.path / src["file"]).is_file():
            course.errors.append(f"exam_evidence.json: {src['id']}: 파일이 없다: {src['file']}")
    for x in ev["items"] + ev["hints"]:
        if x["source"] not in source_ids:
            course.errors.append(f"exam_evidence.json: {x['id']}: 출처 '{x['source']}'가 sources에 없다")

    # 문제가 가리키는 단서가 실제로 있는지
    evidence_ids = {x["id"] for x in ev["items"] + ev["hints"]}
    for qid, q in sorted(course.questions.items()):
        for ref in q["origin"].get("modeled_on", []):
            if ref not in evidence_ids:
                course.errors.append(f"{qid}: origin.modeled_on의 '{ref}'가 exam_evidence.json에 없다")


def evidence_summary(course: Course) -> str | None:
    ev = course.evidence
    if ev is None:
        return None
    full = sum(1 for x in ev["items"] if x["fidelity"] == "full")
    recalled = len(ev["items"]) - full
    return (
        f"시험 단서: 출처 {len(ev['sources'])}개, 원문 문항 {full}개, 기억으로 옮긴 문항 {recalled}개, "
        f"경향 언급 {len(ev['hints'])}개 → 수준 '{evidence_level(ev)}'"
    )


def _check_question(course: Course, q: dict) -> None:
    qid = q["id"]
    # 소스에서 만들어지는 그림 파일은 아직 없어도 된다 (figure.py가 만든다).
    generated = {f["file"] for f in q.get("figures", []) if "source" in f}
    for rel in figure_paths(q):
        if rel not in generated and not (course.path / rel).is_file():
            course.errors.append(f"{qid}: 파일이 없다: {rel}")
    fig_ids = [f["id"] for f in q.get("figures", [])]
    if len(fig_ids) != len(set(fig_ids)):
        course.errors.append(f"{qid}: figures의 id가 겹친다")
    if q["type"] == "mcq":
        choice = q["answer"]["choice"]
        picks = choice if isinstance(choice, list) else [choice]
        for c in picks:
            if c > len(q["choices"]):
                course.errors.append(f"{qid}: 정답 {c}번이 보기 개수({len(q['choices'])})를 넘는다")
    if "variant_of" in q and not (course.path / "questions" / f"{q['variant_of']}.json").is_file():
        course.errors.append(f"{qid}: variant_of가 가리키는 {q['variant_of']}가 없다")
    if "rubric" in q:
        total = sum(r["points"] for r in q["rubric"])
        if abs(total - q["points"]) > 1e-9:
            course.warnings.append(f"{qid}: 채점 기준 합계({total:g})가 배점({q['points']:g})과 다르다")
    for name, text in markup_fields(q):
        if _tilde_outside_code(text):
            course.warnings.append(f"{qid}: {name}의 ~는 공백으로 찍힌다. 물결표는 \\~, 범위는 –(en dash)로 쓴다")
    if course.workbook.get("lang") == "en":
        for name, text in markup_fields(q):
            if any("\uac00" <= ch <= "\ud7a3" for ch in text):
                course.warnings.append(f"{qid}: 문제집 언어가 en인데 {name}에 한글이 있다")
                break
    if q["status"] == "flagged" and not q.get("flag_reason"):
        course.warnings.append(f"{qid}: flagged인데 flag_reason이 없다")


def _check_workbook(course: Course) -> None:
    label = set_path(course.path, course.set_name).relative_to(course.path).as_posix()
    ordered = course.ordered_ids
    seen = set()
    for qid in ordered:
        if qid in seen:
            course.errors.append(f"{label}: {qid}가 두 번 들어 있다")
        seen.add(qid)
        if qid not in course.questions and qid not in course.invalid:
            course.errors.append(f"{label}: {qid}에 해당하는 문제 파일이 없다")
    # 한 세트 안에 원래 문제와 그 수치 변형이 같이 있으면 사실상 같은 문제가 두 번 나온다
    for qid in ordered:
        base = course.questions.get(qid, {}).get("variant_of")
        if base in seen:
            course.warnings.append(f"{label}: {qid}는 {base}의 수치 변형인데 둘이 같은 세트에 들어 있다")
    # 어느 세트에도 안 들어간 문제만 알린다 (다른 세트에 들어 있으면 정상)
    used = set(seen)
    for other in [None, *set_names(course.path)]:
        if other == course.set_name:
            continue
        try:
            wb = json.loads(set_path(course.path, other).read_text(encoding="utf-8"))
            used |= {q for sec in wb.get("sections", []) for q in sec.get("questions", [])}
        except (OSError, json.JSONDecodeError, AttributeError):
            pass
    for qid in sorted(set(course.questions) - used):
        course.warnings.append(f"{qid}: 어느 문제집에도 들어 있지 않다")
    for qid in ordered:
        q = course.questions.get(qid)
        if q and q["status"] == "flagged":
            course.warnings.append(f"{qid}: flagged 상태로 문제집에 들어 있다")


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    course = load_course(Path(sys.argv[1]).resolve())
    for w in course.warnings:
        print(f"주의  {w}")
    for e in course.errors:
        print(f"오류  {e}")
    summary = evidence_summary(course)
    if summary:
        print(summary)
    print(f"문제 {len(course.questions)}개, 오류 {len(course.errors)}개, 주의 {len(course.warnings)}개")
    return 1 if course.errors else 0


if __name__ == "__main__":
    sys.exit(main())
