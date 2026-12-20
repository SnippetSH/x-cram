"""소문항 나누기: 문항 번호 머리('5. (50 pts) …')를 소문항으로 읽지 않는다.

    uv run --project <x-cram 폴더> python tests/test_parts.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
from index import pick_part  # noqa: E402
from textkit import split_parts  # noqa: E402

CASES = [
    # (원문, 소문항 표시들)
    ("5. (50 pts) Sequence detector.\n1) (15pts) Draw.\n2) (20pts) Design.\n3) (15pts) Compare.", ["1", "2", "3"]),
    ("3. (15 points) F = ∑m(0,3).\n1) Find EPIs.\n2) Find minimum SOP.", ["1", "2"]),
    ("1. Consider f.\na) Find x.\nb) Find y.", ["a", "b"]),
    ("1. Consider f.\n1) Find x.\n2) Find y.", ["1", "2"]),
    ("4. (10 pts) Only one part.\n1) Find x.", []),
    ("a. Find X.\nb. Find Y.", ["a", "b"]),
    ("1. Find X.\n2. Find Y.", ["1", "2"]),
    ("Explain why.\n1. first\n2. second", ["1", "2"]),
    ("다음 물음에 답하시오.\nㄱ. 참\nㄴ. 거짓", ["ㄱ", "ㄴ"]),
    ("No parts here. 1. inline", []),
]


def main() -> int:
    bad = 0
    for text, want in CASES:
        got = [label for label, _ in split_parts(text)[1]]
        if got != want:
            bad += 1
            print(f"틀림  {text[:30]!r}: {got} (기대 {want})")
    stem, part = pick_part(CASES[0][0], "1")
    if not stem.startswith("5. (50 pts)") or not part.startswith("1)"):
        bad += 1
        print(f"틀림  pick_part: 공통 발문 {stem!r}, 소문항 {part!r}")
    print(f"소문항 나누기 {len(CASES) + 1 - bad}/{len(CASES) + 1}개 통과")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
