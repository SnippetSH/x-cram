#!/usr/bin/env python3
"""문제 JSON과 문제집 구성을 검사한다.

    xcram validate <과목 폴더>

문제: 스키마, 파일 이름과 id 일치, 문제집이 가리키는 id의 존재, 그림 파일 존재, 객관식 정답 범위,
      아직 채우지 않은 칸(@@).
문제집 점검(lint): 근거로 적은 강의 쪽이 실제로 있는지, 빈 해설·정답, 배점이 일부에만 있는지, 기출 번호 겹침,
      토픽 지도의 가중치와 문제 수가 어긋나는 곳, 난이도 분포가 목표(style_profile.json의 difficulty)와 어긋나는 곳,
      만든 문제가 기출 원문과 거의 같은지(복붙).
시험 단서(work/exam_evidence.json): 스키마, id 중복, 출처 참조, 문제의 modeled_on 참조.
예상 문제의 근거: 강의자료가 있으면 sources(강의 쪽), 강의자료가 없는 과목(기출 전용)이면 기출 문항
      (변형·복원은 modeled_on의 원문·기억 문항, 신규·융합은 토픽 지도에서 그 토픽의 evidence에 든 문항).
기출(origin.kind past): 원문 문항을 가리키는지, 옮긴 글이 원문과 얼마나 같은지, 출처 표시가 맞는지.
Typst 문법은 build.py가 문제별 컴파일로 본다. 문제가 아직 없는 과목도 검사할 수 있다.
"""

from __future__ import annotations

import difflib
import hashlib
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

from jsonschema import Draft202012Validator

sys.path.insert(0, str(Path(__file__).resolve().parent))
from textkit import grams, jaccard, norm  # noqa: E402
from tone import tone_key  # noqa: E402

SKILL = Path(__file__).resolve().parent.parent
SCHEMA_DIR = SKILL / "schema"

# 문제지에 찍히는 내용이 아니라 진행 상태·분류를 적는 필드. 해시에서 뺀다.
# (검증 통과로 status가 바뀌거나 회차·각도·난이도 표시를 달아도 "내용이 바뀌었다"로 잡히지 않게)
STATE_FIELDS = ("status", "rev", "flag_reason", "angle", "round", "variant_of", "work", "difficulty")
# difficulty를 해시에서 빼기 전에 남긴 검증 기록을 알아보는 데 쓴다 (verify.py)
LEGACY_STATE_FIELDS = tuple(f for f in STATE_FIELDS if f != "difficulty")

# 난이도 수준별 목표 분포 (references/analyze.md의 "난이도"). 문항 수 기준의 비율
DIFFICULTY_MIX = {
    "easy": {1: 0.15, 2: 0.4, 3: 0.35, 4: 0.1},
    "standard": {2: 0.2, 3: 0.4, 4: 0.3, 5: 0.1},
    "hard": {3: 0.3, 4: 0.45, 5: 0.25},
}
HARD = 4  # 이 난이도 이상을 "어려운 문제"로 센다
SMALL_SET = 8  # 이 문항 수 이하면 5단계 자리를 기출 배점 상위 문항의 유형부터 채운다
# 블루프린트의 4·5 자리에 적는 technique (references/generate.md의 "어렵게 만드는 법")
TECHNIQUES = ("거꾸로 묻기", "두 개념 엮기", "낯선 상황", "조건 숨기기", "그림 읽기", "착각 겨냥", "합답형", "오류 찾기", "소문항 사다리")

# xcram past import 가 뼈대에 남기는 표시. 이것이 남아 있으면 빌드하지 않는다.
PLACEHOLDER = "@@"

# 기출을 옮긴 글(stem + choices)과 시험지 원문의 글자 유사도. 표기만 다르면 이보다 높다.
PAST_SIMILARITY_ERROR = 0.75
PAST_SIMILARITY_WARN = 0.9

# 만든 문제의 발문·보기가 기출 원문과 이만큼 같으면 복붙으로 본다 (글자 묶음 유사도)
COPY_WARN = 0.8
COPY_WARN_VARIANT = 0.95  # 그 문항의 수치 변형으로 만든 문제는 수치만 다른 것이 정상이다: 거의 그대로일 때만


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


def content_hash(course_path: Path, q: dict, legacy: bool = False, raw: bool = False) -> str:
    """문제 내용의 해시. 본문과 그 문제가 쓰는 그림(또는 그림 소스)·스크립트 파일을 포함한다.
    발문·보기는 문장 끝 어미를 걷어내고 본다 (tone.tone_key): 끝말만 고쳐 말투를 맞추면 검증 기록이 남는다.
    raw: 어미를 그대로 보던 방식, legacy: 거기에 difficulty까지 넣던 방식 (그때 남긴 검증 기록을 알아보려고)."""
    skip = LEGACY_STATE_FIELDS if legacy else STATE_FIELDS
    body = {k: v for k, v in q.items() if k not in skip}
    if not (raw or legacy):
        if isinstance(body.get("stem"), str):
            body["stem"] = tone_key(body["stem"])
        if isinstance(body.get("choices"), list):
            body["choices"] = [tone_key(c) if isinstance(c, str) else c for c in body["choices"]]
    h = hashlib.sha256(json.dumps(body, ensure_ascii=False, sort_keys=True).encode("utf-8"))
    for rel in sorted(hashed_paths(q)):
        p = course_path / rel
        h.update(rel.encode("utf-8"))
        h.update(p.read_bytes() if p.is_file() else b"<missing>")
    return h.hexdigest()[:16]


def is_past(q: dict) -> bool:
    return q["origin"]["kind"] == "past"


def _bare(text: str) -> str:
    """원문 대조용으로 표기 차이를 걷어낸 글: Typst 마크업, 보기 기호, 공백, 문장 부호를 뺀다."""
    text = re.sub(r"```[A-Za-z]*", "", text)
    text = re.sub(r"#(blank|h|v|linebreak|parbreak)(\([^)]*\))?", "", text)
    text = re.sub(r"[①-⑩]|^\s*(\(?[A-Ja-j1-9]\)|[1-9]\.)\s", "", text, flags=re.M)
    text = re.sub(r"[\s$`*_\\#\[\]{}()\"'.,:;~^|<>=+\-]+", "", text)
    return text.lower()


def evidence_text(item: dict) -> str:
    return "\n".join([item["text"], *item.get("choices", [])])


def past_similarity(q: dict, item: dict) -> float:
    """기출 문제의 발문·보기가 시험지 원문과 얼마나 같은지 (0–1)."""
    ours = "\n".join([q["stem"], *q.get("choices", [])])
    a, b = _bare(ours), _bare(evidence_text(item))
    if not a or not b:
        return 0.0
    return difflib.SequenceMatcher(None, a, b, autojunk=False).ratio()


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
        # 문제가 아직 없는 단계, 또는 기출만 옮겨 다른 세트(sets/)만 있는 과목에서는 기본 세트가 없는 게 정상
        if set_name or (question_files and not set_names(course_path)):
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
    _check_past(course)
    _check_coverage(course)
    _check_made_basis(course)
    _check_topics(course)
    _lint(course)
    return course


def _lint(course: Course) -> None:
    """문제집 점검. 모두 주의로 낸다 (빌드를 막지 않는다)."""
    qs = course.questions
    if not qs:
        return
    # 1. 근거로 적은 강의 쪽이 실제로 있는가
    lec_dir = course.path / "input" / "lectures"
    files = {p.name: p for p in lec_dir.glob("*") if p.is_file() and not p.name.startswith(".")} if lec_dir.is_dir() else {}
    n_pages: dict[str, int | None] = {}
    for qid, q in sorted(qs.items()):
        for src in q["sources"]:
            name = Path(src["file"]).name
            if files and name not in files:
                course.warnings.append(f"{qid}: 근거 {src['file']}이 input/lectures/에 없다 (있는 파일: {', '.join(sorted(files))})")
                continue
            if name not in n_pages:
                try:
                    idx = json.loads((course.path / "work" / "extracted" / "lectures" / Path(name).stem / "index.json").read_text(encoding="utf-8"))
                    n_pages[name] = len(idx["pages"])
                except (OSError, json.JSONDecodeError, KeyError, TypeError):
                    n_pages[name] = None
            if n_pages[name] is not None and src["page"] > n_pages[name]:
                course.warnings.append(f"{qid}: 근거 {src['file']} {src['page']}쪽은 없다 (그 파일은 {n_pages[name]}쪽)")
    # 2. 빈 해설·정답
    for qid, q in sorted(qs.items()):
        if not q["explanation"].strip():
            course.warnings.append(f"{qid}: 해설이 비어 있다")
        ans = q["answer"]
        if not any(str(ans.get(k, "")).strip() for k in ("choice", "value", "text", "model")):
            course.warnings.append(f"{qid}: 정답이 비어 있다")
    # 3. 이 세트 안에서 배점이 일부에만 있는가, 기출 번호가 겹치는가
    ordered = [qs[qid] for qid in course.ordered_ids if qid in qs]
    with_points = [q for q in ordered if "points" in q]
    if with_points and len(with_points) < len(ordered):
        missing = [q["id"] for q in ordered if "points" not in q]
        course.warnings.append(f"배점이 일부 문제에만 있다: 없는 문제 {', '.join(missing[:8])}" + (" …" if len(missing) > 8 else ""))
    if course.workbook.get("numbering") == "original":
        seen: dict[str, str] = {}
        for q in ordered:
            number = q["origin"].get("number")
            if number and number in seen:
                course.warnings.append(f"{q['id']}: 시험지 번호 {number}가 {seen[number]}와 겹친다 (numbering이 original인 세트)")
            elif number:
                seen[number] = q["id"]
    # 4. 토픽 지도의 가중치와 문제 수 (기본 문제집의 만든 문제만 본다: 뽑은 세트와 기출 모음은 범위가 다르다)
    try:
        topics = json.loads((course.path / "work" / "topic_map.json").read_text(encoding="utf-8")).get("topics", [])
    except (OSError, json.JSONDecodeError, AttributeError):
        topics = []
    made = [q for q in ordered if not is_past(q)]
    if course.set_name is None and topics and len(made) >= 8:
        count: dict[str, int] = {}
        for q in made:
            count[q["topic"]] = count.get(q["topic"], 0) + 1
        for t in topics:
            if not isinstance(t, dict) or "id" not in t:
                continue
            n, weight = count.get(t["id"], 0), t.get("weight") or 0
            if t.get("grade") == "A" and n == 0:
                course.warnings.append(f"토픽 {t['id']}: A등급(가중치 {weight:.2f})인데 이 문제집에 문제가 없다")
            elif n >= 3 and weight and n / len(made) > 3 * weight:
                course.warnings.append(f"토픽 {t['id']}: 가중치는 {weight:.2f}인데 문제 {n}개로 {n / len(made):.2f}를 차지한다")
    # 5. 난이도: 블루프린트의 4·5 자리, 문제집의 분포
    if course.set_name is None or course.set_name.isdigit():
        _lint_blueprint(course)
    _lint_difficulty(course, made)
    # 6. 만든 문제가 기출 원문과 거의 같은가 (기출이면 past로 옮기고, 아니면 바꿔 낸다)
    if course.evidence:
        items = [(x, grams(norm(evidence_text(x)))) for x in course.evidence["items"] if x["fidelity"] == "full"]
        for qid, q in sorted(qs.items()):
            if is_past(q) or PLACEHOLDER in q["stem"]:
                continue
            mine = grams(norm("\n".join([q["stem"], *q.get("choices", [])])))
            based = set(q["origin"].get("modeled_on", []))
            for item, theirs in items:
                ratio = jaccard(mine, theirs)
                limit = COPY_WARN_VARIANT if item["id"] in based and q["origin"]["kind"] == "variant" else COPY_WARN
                if ratio >= limit:
                    course.warnings.append(
                        f"{qid}: 발문·보기가 기출 원문({item['id']})과 거의 같다 (유사도 {ratio:.2f}). "
                        "기출을 그대로 실으려면 기출 재조판(past)으로 옮기고, 예상 문제면 수치·조건·묻는 각도를 바꾼다")


def _style_profile(course_path: Path) -> dict:
    try:
        d = json.loads((course_path / "work" / "style_profile.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return d if isinstance(d, dict) else {}


def _int_mix(mix) -> dict[int, float] | None:
    if not isinstance(mix, dict):
        return None
    try:
        out = {int(k): float(v) for k, v in mix.items()}
    except (TypeError, ValueError):
        return None
    return out if sum(out.values()) > 0 else None


def mix_mean(mix: dict[int, float]) -> float:
    return sum(k * v for k, v in mix.items()) / sum(mix.values())


def mix_hard(mix: dict[int, float]) -> float:
    return sum(v for k, v in mix.items() if k >= HARD) / sum(mix.values())


def difficulty_target(course_path: Path) -> tuple[str, dict[int, float]] | None:
    """style_profile.json의 difficulty → (수준, {난이도: 비율}). mix가 없으면 수준의 기본 분포. 정하지 않았으면 None."""
    d = _style_profile(course_path).get("difficulty")
    if not isinstance(d, dict):
        return None
    level = d.get("level", "standard")
    mix = _int_mix(d.get("mix")) or DIFFICULTY_MIX.get(level)
    return (level, mix) if mix else None


def past_difficulty(course_path: Path) -> dict[int, float] | None:
    """기출 문항을 같은 기준으로 매긴 분포 (style_profile.json의 difficulty.past.mix)."""
    d = _style_profile(course_path).get("difficulty")
    past = d.get("past") if isinstance(d, dict) else None
    return _int_mix(past.get("mix")) if isinstance(past, dict) else None


def figure_share(course_path: Path) -> float | None:
    """기출에서 그림을 읽어야 풀리는 문항의 몫 (style_profile.json의 format.figure_share)."""
    fs = _style_profile(course_path).get("format", {}).get("figure_share")
    value = fs.get("value") if isinstance(fs, dict) else fs
    return float(value) if isinstance(value, (int, float)) else None


def felt_difficulties(course_path: Path, questions: list[dict]) -> dict[str, float]:
    """가리고 푼 쪽이 매긴 체감 난이도. 풀이 묶음의 발문이 지금 문제와 같은 것만 (고친 뒤 다시 풀지 않은 답은 뺀다)."""
    answers = course_path / "work" / "verify" / "answers"
    blind = course_path / "work" / "verify" / "blind"
    out = {}
    for q in questions:
        try:
            ans = json.loads((answers / f"{q['id']}.json").read_text(encoding="utf-8"))
            packet = json.loads((blind / f"{q['id']}.json").read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(ans, dict) and isinstance(ans.get("difficulty"), (int, float)) and packet.get("stem") == q["stem"]:
            out[q["id"]] = ans["difficulty"]
    return out


def _dist(values) -> str:
    values = list(values)
    return " ".join(f"{k}:{sum(1 for v in values if round(v) == k)}" for k in range(1, 6))


def _lint_difficulty(course: Course, made: list[dict]) -> None:
    """만든 문제의 난이도 분포가 style_profile.json의 목표와 맞는가 (예상 문제 회차만: 기본 문제집과 이름이 숫자인 세트).
    가리고 푼 쪽의 체감 난이도가 있으면 그것으로, 없으면 적은 난이도로 센다 (적은 값은 높게 매겨지기 쉽다)."""
    if course.set_name is not None and not course.set_name.isdigit():
        return
    if len(made) < 8:
        return
    unlabeled = [q["id"] for q in made if "difficulty" not in q]
    if unlabeled:
        course.warnings.append(f"난이도(difficulty)를 적지 않은 문제 {len(unlabeled)}개: {', '.join(unlabeled[:8])}" + (" …" if len(unlabeled) > 8 else "")
                               + " (references/authoring.md의 \"난이도\" 기준으로 적는다)")
    target = difficulty_target(course.path)
    if not target:
        return
    level, mix = target
    # 1. hard 목표는 기출보다 어려워야 한다
    past = past_difficulty(course.path)
    if level == "hard" and past:
        if mix_mean(mix) < mix_mean(past) + 0.5 or mix_hard(mix) < mix_hard(past) + 0.15:
            course.warnings.append(
                f"hard 목표(평균 {mix_mean(mix):.2f}, {HARD} 이상 {mix_hard(mix):.0%})가 기출(평균 {mix_mean(past):.2f}, {HARD} 이상 {mix_hard(past):.0%})보다 "
                "충분히 어렵지 않다. 평균은 0.5 이상, 4 이상의 몫은 15%p 이상 높게 mix를 다시 정한다 (references/analyze.md의 \"난이도\")")
    # 2. 그림을 읽어야 풀리는 문제의 몫 (hard)
    share = figure_share(course.path)
    if level == "hard" and share:
        with_fig = [q for q in made if any(f.get("where") == "stem" for f in q.get("figures", []))]
        want = round(share * len(made))
        if len(with_fig) < want:
            course.warnings.append(
                f"발문에 그림이 있는 문제가 {len(with_fig)}개다. 기출에서 그림을 읽어야 풀리는 문항이 {share:.0%}이므로 hard에서는 {want}개 이상이다 "
                "(회로도·상태 그래프·파형에서 풀이에 필요한 것을 읽어 내게 한다. references/generate.md의 \"어렵게 만드는 법\")")
    # 3. 분포: 체감이 있으면 체감으로
    felt = felt_difficulties(course.path, made)
    labeled = {q["id"]: q["difficulty"] for q in made if "difficulty" in q}
    values = {**labeled, **felt}
    if len(values) < 8:
        return
    basis = f"가리고 푼 쪽의 체감 {len(felt)}문제" + (f"와 적은 난이도 {len(values) - len(felt)}문제" if len(values) > len(felt) else "") if felt else "적은 난이도"
    n = len(values)
    hard_want, easy_want = mix_hard(mix), sum(v for k, v in mix.items() if k <= 2) / sum(mix.values())
    hard_got = sum(1 for d in values.values() if d >= HARD)
    easy_got = sum(1 for d in values.values() if d <= 2)
    dist = _dist(values.values())
    fix = " 체감이 낮은 문제는 다시 쓴다 (난이도 값만 낮추지 않는다)" if felt and level != "easy" else ""
    if hard_got < round(hard_want * n) - max(1, round(0.1 * n)):
        course.warnings.append(f"난이도 {HARD} 이상이 {hard_got}문제다. 목표({level})로는 {round(hard_want * n)}문제쯤이다 ({basis} 기준 분포 {dist}).{fix}")
    if easy_got > round(easy_want * n) + max(1, round(0.15 * n)):
        course.warnings.append(f"난이도 2 이하가 {easy_got}문제다. 목표({level})로는 {round(easy_want * n)}문제쯤이다 ({basis} 기준 분포 {dist}).{fix}")
    five_want = mix.get(5, 0) / sum(mix.values())
    five_got = sum(1 for d in values.values() if d >= 5)
    if level == "hard" and five_want and five_got < round(five_want * n) - max(1, round(0.1 * n)):
        course.warnings.append(f"난이도 5가 {five_got}문제다. 목표(hard)로는 {round(five_want * n)}문제쯤이다 ({basis} 기준). "
                               "강의·기출에 나온 개념 안에서 설계·경우 나누기·오류 찾기로 올린다 (강의 밖 이론이나 형식 증명으로 올리지 않는다)."
                               + (" 다시 쓰기를 두 번 했으면 멈추고 보고한다" if felt else ""))


def _lint_blueprint(course: Course) -> None:
    """블루프린트(work/blueprint.json, 회차면 work/blueprint-<회차>.json)의 4·5 자리를 본다."""
    name = "blueprint.json" if course.set_name is None else f"blueprint-{course.set_name}.json"
    try:
        bp = json.loads((course.path / "work" / name).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return
    slots = bp.get("slots", []) if isinstance(bp, dict) else []
    no_tech, unknown, given = [], [], []
    for i, slot in enumerate(slots, 1):
        if not isinstance(slot, dict) or not isinstance(slot.get("difficulty"), int) or slot["difficulty"] < HARD:
            continue
        tech = slot.get("technique")
        techs = tech if isinstance(tech, list) else [tech] if tech else []
        if not techs:
            no_tech.append(str(i))
        unknown += [str(t) for t in techs if t not in TECHNIQUES]
        if slot.get("given"):
            given.append(f"{i}({', '.join(map(str, slot['given'])) if isinstance(slot['given'], list) else slot['given']})")
    if no_tech:
        course.warnings.append(f"work/{name}: 난이도 4·5 자리 {', '.join(no_tech)}번에 technique(어렵게 만드는 방법)이 없다 (references/generate.md의 \"어렵게 만드는 법\")")
    if unknown:
        course.warnings.append(f"work/{name}: 모르는 technique {', '.join(sorted(set(unknown)))} (쓸 수 있는 것: {', '.join(TECHNIQUES)})")
    if given:
        course.warnings.append(f"work/{name}: 난이도 4·5 자리인데 발문이 풀이 단계를 대신 준다: {'; '.join(given)}. "
                               "그 단계는 난이도에 들지 않는다 (주어진 것에 대입·추적만 남으면 2)")
    # 8문제 이하: 5단계 자리가 기출에서 배점이 가장 큰 문항의 토픽을 덮는가
    fives = {slot.get("topic") for slot in slots if isinstance(slot, dict) and slot.get("difficulty") == 5}
    if fives and len(slots) <= SMALL_SET and course.evidence:
        top = _top_point_topics(course, len(fives))
        if top and {t for _, t in top} - fives:
            course.warnings.append(
                f"work/{name}: {len(slots)}문제라 5단계 자리는 기출에서 배점이 가장 큰 문항의 유형부터 채운다. 배점 상위: "
                + ", ".join(f"{iid}({t})" for iid, t in top) + f". 지금 5단계 토픽: {', '.join(sorted(map(str, fives)))} "
                "(references/generate.md 1절의 \"8문제 이하\")")


def _top_point_topics(course: Course, n: int = 3) -> list[tuple[str, str]]:
    """배점이 가장 큰 기출 문항 n개와 그 토픽 (토픽 지도의 evidence로 찾는다). 토픽을 못 찾은 문항은 뺀다."""
    try:
        topics = json.loads((course.path / "work" / "topic_map.json").read_text(encoding="utf-8")).get("topics", [])
    except (OSError, json.JSONDecodeError, AttributeError):
        return []
    owner = {}
    for t in topics:
        for ev in t.get("evidence", []) if isinstance(t, dict) else []:
            owner.setdefault(str(ev).split("#")[0], t.get("id"))
    items = [x for x in course.evidence["items"] if isinstance(x.get("points"), (int, float)) and x["id"] in owner]
    items.sort(key=lambda x: -x["points"])
    out, seen = [], set()
    for x in items:
        if owner[x["id"]] not in seen:
            out.append((x["id"], owner[x["id"]]))
            seen.add(owner[x["id"]])
        if len(out) == n:
            break
    return out


def _check_topics(course: Course) -> None:
    """토픽 지도가 있으면 문제의 topic이 지도에 있는지."""
    path = course.path / "work" / "topic_map.json"
    if not path.is_file():
        return
    try:
        known = {t["id"] for t in json.loads(path.read_text(encoding="utf-8")).get("topics", [])}
    except (OSError, json.JSONDecodeError, KeyError, TypeError):
        course.warnings.append("work/topic_map.json을 읽을 수 없다")
        return
    for qid, q in sorted(course.questions.items()):
        if PLACEHOLDER not in q["topic"] and q["topic"] not in known:
            course.warnings.append(f"{qid}: topic '{q['topic']}'가 work/topic_map.json에 없다")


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
    """시험 단서가 어느 수준까지 있는지. 뒤 단계의 전략을 가른다."""
    if not evidence:
        return "none"
    fidelities = {item["fidelity"] for item in evidence["items"]}
    if fidelities & {"full", "outline"}:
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

    # 뽑기에서 깨진 글을 그대로 옮겼는가 (위첨자·꺾쇠가 '?'로 바뀐 것 등): 비슷한 문제 찾기와 변형이 이 글을 쓴다
    from textkit import broken_transcription

    for x in ev["items"]:
        bit = broken_transcription(" ".join([x.get("text", ""), *x.get("choices", [])]))
        if bit:
            course.warnings.append(f"exam_evidence.json: {x['id']}: 옮긴 글에 깨진 흔적이 있다: …{bit}… (쪽 이미지를 보고 원문대로 고친다)")

    # 문제가 가리키는 단서가 실제로 있는지. 요지만 등록한(outline) 문항을 바탕으로 쓰면 원문을 전사해야 한다
    evidence_ids = {x["id"] for x in ev["items"] + ev["hints"]}
    outline = {x["id"] for x in ev["items"] if x["fidelity"] == "outline"}
    for qid, q in sorted(course.questions.items()):
        for ref in q["origin"].get("modeled_on", []):
            if ref not in evidence_ids:
                course.errors.append(f"{qid}: origin.modeled_on의 '{ref}'가 exam_evidence.json에 없다")
            elif ref in outline and not is_past(q):
                course.errors.append(f"{qid}: 바탕 문항 '{ref}'는 요지만 등록돼 있다. 쪽 이미지를 보고 원문을 전사해 fidelity를 full로 바꾼다 "
                                     "(원문을 보고 만들어야 조건·수치를 제대로 바꾸고 베끼지 않았는지 견줄 수 있다)")


def _check_past(course: Course) -> None:
    """기출 문제: 원문 문항 하나를 가리키는지, 옮긴 글이 원문과 같은지, 출처 표시가 맞는지."""
    past = {qid: q for qid, q in sorted(course.questions.items()) if is_past(q)}
    if not past:
        return
    if course.evidence is None:
        if not any("exam_evidence.json" in e for e in course.errors):
            course.errors.append("기출 문제가 있는데 work/exam_evidence.json이 없다")
        return
    items = {x["id"]: x for x in course.evidence["items"]}
    taken: dict[str, str] = {}
    for qid, q in past.items():
        ref = q["origin"]["modeled_on"][0]
        item = items.get(ref)
        if item is None:
            continue  # 없는 단서는 _load_evidence가 이미 알렸다
        if item["fidelity"] == "outline":
            course.errors.append(f"{qid}: '{ref}'는 요지만 등록한 문항이다. 쪽 이미지를 보고 원문을 전사해 fidelity를 full로 바꾼다")
            continue
        if item["fidelity"] != "full":
            course.errors.append(f"{qid}: 기출(past)은 시험지 원문 문항만 옮긴다. '{ref}'는 기억으로 옮긴 단서다 (reconstructed로 만든다)")
            continue
        if ref in taken:
            course.errors.append(f"{qid}: '{ref}'는 이미 {taken[ref]}로 옮겼다")
        taken.setdefault(ref, qid)
        if "number" in item and q["origin"]["number"] != item["number"]:
            course.warnings.append(f"{qid}: origin.number '{q['origin']['number']}'가 시험지 번호 '{item['number']}'와 다르다")
        ev_status = (item.get("answer") or {}).get("status", "none")
        if q["origin"]["answer_from"] == "given" and ev_status != "given":
            course.warnings.append(f"{qid}: answer_from이 given(시험지 정답)인데 단서 {ref}에는 시험지 정답이 없다 (status {ev_status})")
        elif ev_status == "given" and q["origin"]["answer_from"] != "given":
            course.warnings.append(f"{qid}: 단서 {ref}에 시험지 정답이 있는데 answer_from이 {q['origin']['answer_from']}이다")
        if q["origin"].get("no_lecture_source") and q["sources"]:
            course.warnings.append(f"{qid}: origin.no_lecture_source가 true인데 sources가 있다. 둘 중 하나를 고친다")
        if q["origin"]["answer_from"] == "unknown":
            course.warnings.append(f"{qid}: 정답 미확정(answer_from unknown). 강의자료로 풀었으면 inferred로 바꾼다")
        if "points" in item and q.get("points") != item["points"]:
            course.warnings.append(f"{qid}: 배점 {q.get('points')}이 시험지 배점 {item['points']:g}와 다르다")
        if any(PLACEHOLDER in text for text in [q["stem"], *q.get("choices", [])]):
            continue  # 발문·보기를 아직 채우는 중이면 원문 대조는 미룬다
        ratio = past_similarity(q, item)
        if ratio < PAST_SIMILARITY_ERROR:
            course.errors.append(
                f"{qid}: 발문·보기가 시험지 원문({ref})과 많이 다르다 (유사도 {ratio:.2f}). 기출은 문장을 바꾸지 않는다"
            )
        elif ratio < PAST_SIMILARITY_WARN:
            course.warnings.append(
                f"{qid}: 발문·보기가 시험지 원문({ref})과 조금 다르다 (유사도 {ratio:.2f}). 표기 차이가 아니면 원문대로 되돌린다"
            )


COVERAGE_LEVELS = ("quick", "standard", "full")


def coverage_level(course_path: Path) -> str:
    """기출 처리 수준 (course_profile.json의 exam_coverage). 없으면 standard."""
    try:
        level = json.loads((course_path / "work" / "course_profile.json").read_text(encoding="utf-8")).get("exam_coverage")
    except (OSError, json.JSONDecodeError, AttributeError):
        level = None
    return level if level in COVERAGE_LEVELS else "standard"


def _top_number(number) -> str | None:
    m = re.match(r"\s*(\d+)", str(number or ""))
    return m.group(1) if m else None


def _check_coverage(course: Course) -> None:
    """기출 처리 수준에 맞게 시험지 문항이 등록됐는가 (references/ingest.md 2절).
    standard·full: 시험지마다 모든 문항이 등록돼야 한다. 글이 뽑히는 시험지는 skeleton이 찾은 번호와 견준다.
    full: 모든 문항이 원문(full)이어야 한다. quick: 대표 문항만 고르므로 보지 않는다."""
    ev = course.evidence
    if not ev:
        return
    level = coverage_level(course.path)
    if level == "quick":
        return
    if level == "full":
        thin = [x["id"] for x in ev["items"] if x["fidelity"] == "outline"]
        if thin:
            course.warnings.append(f"기출 처리 수준이 full인데 요지만 등록한 문항 {len(thin)}개: {', '.join(thin[:8])}"
                                   + (" …" if len(thin) > 8 else "") + " (원문을 전사한다)")
    # 합본처럼 다른 파일과 겹치는 쪽은, 그 쪽의 문항을 더 많이 등록한 쪽(대개 낱개 파일)에서만 센다
    by_file: dict[str, list[dict]] = {}
    for x in ev["items"]:
        f = next((s.get("file") for s in ev["sources"] if s["id"] == x["source"]), None)
        if f:
            by_file.setdefault(f, []).append(x)
    skip: dict[str, set[int]] = {}
    try:
        dupes = json.loads((course.path / "work" / "extracted" / "dupes.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        dupes = []
    for d in dupes if isinstance(dupes, list) else []:
        on_a = sum(1 for x in by_file.get(d["a"], []) if x.get("page") in d["a_pages"])
        on_b = sum(1 for x in by_file.get(d["b"], []) if x.get("page") in d["b_pages"])
        loser, pages = (d["b"], d["b_pages"]) if (on_a, -d["a_total"]) >= (on_b, -d["b_total"]) else (d["a"], d["a_pages"])
        skip.setdefault(loser, set()).update(pages)
    for src in ev["sources"]:
        if src.get("kind") != "exam_paper" or "file" not in src:
            continue
        mine = [x for x in ev["items"] if x["source"] == src["id"]]
        if not mine and skip.get(src["file"]):
            continue  # 겹치는 쪽뿐인 합본: 낱개 파일에서 센다
        if not mine:
            course.warnings.append(f"시험지 {src['file']}({src['id']})의 문항이 하나도 등록되지 않았다 "
                                   f"(기출 처리 수준 {level}: 모든 문항을 적어도 요지로 등록한다)")
            continue
        folder = course.path / "work" / "extracted" / "exams" / Path(src["file"]).stem
        try:
            index = json.loads((folder / "index.json").read_text(encoding="utf-8"))
            raw = (folder / "all.txt").read_text(encoding="utf-8")
        except (OSError, json.JSONDecodeError):
            continue
        junk = {p["page"] for p in index.get("pages", []) if p.get("unreadable") or (p.get("scanned") and p.get("low_text"))}
        junk |= skip.get(src["file"], set())
        texts = {}
        for chunk in raw.split("=== p.")[1:]:
            head, _, body = chunk.partition(" ===")
            if head.isdigit() and int(head) not in junk:
                texts[int(head)] = body
        if not texts:
            continue  # 스캔본: 번호를 글로 셀 수 없다
        from insight import skeleton

        found = {_top_number(r["number"]) for r in skeleton(texts)} - {None}
        have = {_top_number(x.get("number")) for x in mine} - {None}
        missing = sorted(found - have, key=int)
        if missing and len(found) >= 2:
            course.warnings.append(f"시험지 {src['file']}에서 등록하지 않은 문항 번호: {', '.join(missing)} "
                                   f"(skeleton이 찾은 번호 {len(found)}개 가운데. 기출 처리 수준 {level})")


def has_lectures(course_path: Path) -> bool:
    """강의자료가 하나라도 있는가. 없으면 기출 전용 과목이다 (예상 문제의 근거가 기출 문항이다)."""
    d = course_path / "input" / "lectures"
    return d.is_dir() and any(p.is_file() and not p.name.startswith(".") for p in d.iterdir())


def _check_made_basis(course: Course) -> None:
    """예상 문제(기출이 아닌 것)의 근거.

    강의자료가 있는 과목: sources(강의 쪽)가 있어야 한다. 찾아봤지만 강의 범위 밖이면 origin.no_lecture_source.
    강의자료가 없는 과목(기출 전용): sources 없이 기출 문항을 근거로 삼는다.
      변형·복원(variant, reconstructed): modeled_on에 시험 문항(items)이 하나 이상
      신규·융합(new, fusion): 기출에 나온 토픽 안에서만. 토픽 지도에서 그 토픽의 evidence에 시험 문항이 있어야 한다
    """
    made = {qid: q for qid, q in sorted(course.questions.items()) if not is_past(q)}
    if not made:
        return
    lectures = has_lectures(course.path)
    item_ids = {x["id"] for x in course.evidence["items"]} if course.evidence else set()
    try:
        topics = json.loads((course.path / "work" / "topic_map.json").read_text(encoding="utf-8")).get("topics", [])
        topic_items = {t["id"]: [e for e in t.get("evidence", []) if e in item_ids] for t in topics if isinstance(t, dict) and "id" in t}
    except (OSError, json.JSONDecodeError, AttributeError):
        topic_items = None
    for qid, q in made.items():
        flagged_out = q["origin"].get("no_lecture_source")
        if q["sources"]:
            if flagged_out:
                course.warnings.append(f"{qid}: origin.no_lecture_source가 true인데 sources가 있다. 둘 중 하나를 고친다")
            continue
        if lectures and not flagged_out:
            course.errors.append(
                f"{qid}: 강의자료 근거(sources)가 없다. 강의 쪽을 단다. 찾아봤지만 강의 범위 밖이면 origin.no_lecture_source를 true로 둔다"
            )
            continue
        if lectures:
            continue  # 강의 범위 밖으로 확인한 문제 (기출 전용일 때 만든 문제에 나중에 강의자료가 더해진 경우)
        # 기출 전용: 근거는 기출 문항
        if PLACEHOLDER in q["topic"]:
            continue
        kind = q["origin"]["kind"]
        if not item_ids:
            course.errors.append(f"{qid}: 강의자료도 시험 문항(work/exam_evidence.json의 items)도 없어 근거로 삼을 것이 없다")
        elif kind in ("variant", "reconstructed"):
            if not any(ref in item_ids for ref in q["origin"].get("modeled_on", [])):
                course.errors.append(
                    f"{qid}: 강의자료가 없는 과목의 {kind} 문제는 바탕이 된 시험 문항을 origin.modeled_on에 적는다 (그 문항이 근거다)"
                )
        elif topic_items is None:
            course.errors.append(f"{qid}: 강의자료가 없는 과목의 {kind} 문제는 토픽 지도(work/topic_map.json)로 기출 토픽인지 본다. 지도가 없다")
        elif not topic_items.get(q["topic"]):
            course.errors.append(
                f"{qid}: 강의자료가 없는 과목에서는 기출에 나온 토픽 안에서만 {kind} 문제를 낸다. "
                f"토픽 '{q['topic']}'의 evidence에 시험 문항이 없다"
            )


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
    if "math" in q["answer"] and PLACEHOLDER not in q["answer"]["math"]:
        from mathcheck import check_readable

        why = check_readable(q["answer"]["math"], q["answer"].get("form"))
        if why:
            course.errors.append(f"{qid}: answer.math를 읽지 못했다: {why} (xcram mathcheck로 확인한다)")
    if "variant_of" in q and not (course.path / "questions" / f"{q['variant_of']}.json").is_file():
        course.errors.append(f"{qid}: variant_of가 가리키는 {q['variant_of']}가 없다")
    if "rubric" in q and "points" in q:
        total = sum(r["points"] for r in q["rubric"])
        if abs(total - q["points"]) > 1e-9:
            course.warnings.append(f"{qid}: 채점 기준 합계({total:g})가 배점({q['points']:g})과 다르다")
    for name, text in markup_fields(q):
        if _tilde_outside_code(text):
            course.warnings.append(f"{qid}: {name}의 ~는 공백으로 찍힌다. 물결표는 \\~, 범위는 –(en dash)로 쓴다")
    alts = [(f"figures[{i}].alt", f["alt"]) for i, f in enumerate(q.get("figures", []))]
    blanks = [name for name, text in [("topic", q["topic"]), ("angle", q.get("angle", "")), *markup_fields(q), *alts]
              if PLACEHOLDER in text]
    if blanks:
        course.errors.append(f"{qid}: 아직 채우지 않은 칸({PLACEHOLDER}): {', '.join(blanks)}")
    if course.workbook.get("lang") == "en":
        # 기출의 발문·보기는 시험지 언어 그대로다. 해설·모범답안·채점 기준은 문제집 언어로 쓴다.
        skip = ("stem", "choices[") if is_past(q) else ()
        for name, text in markup_fields(q):
            if skip and name.startswith(skip):
                continue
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
    total = sum(course.questions[qid].get("points", 0) for qid in course.ordered_ids if qid in course.questions)
    print(f"문제 {len(course.questions)}개" + (f" (이 문제집 {len(course.ordered_ids)}문제, 배점 합 {total:g})" if total else "")
          + f", 오류 {len(course.errors)}개, 주의 {len(course.warnings)}개")
    return 1 if course.errors else 0


if __name__ == "__main__":
    sys.exit(main())
