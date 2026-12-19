"""mathcheck 회귀 테스트. 실행: uv run --project <스킬 폴더> python tests/test_mathcheck.py (pytest로도 돈다)"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
from mathcheck import equivalent  # noqa: E402

# (견줄 답, 정답, form, 기대: True 같다 / False 다르다 / None 모른다)
CASES = [
    ("sqrt(8)/4", "1/sqrt(2)", None, True),
    ("0.7071067811865476", "1/sqrt(2)", None, True),
    ("2/3", "0.666", None, False),
    ("e^(2x)", "exp(x)^2", None, True),
    ("sin(x)^2 + cos(x)^2", "1", None, True),
    ("2x + 4y = 2", "x + 2y - 1 = 0", None, True),
    ("2x + 4y = 3", "x + 2y - 1 = 0", None, False),
    ("y = 2x + 1", "2x - y + 1 = 0", None, True),
    ("2x - y + 1 = 0", "y = 2x + 1", None, True),
    ("x^2 + y^2 = 4", "2x^2 + 2y^2 - 8 = 0", None, True),
    ("{2, -3}", "{-3, 2}", None, True),
    ("[2, -3]", "{-3, 2}", "set", True),
    ("{2, 3}", "{-3, 2}", None, False),
    ("{2, -3, 1}", "{-3, 2}", None, False),
    ("(1, 2, 3)", "<1, 2, 3>", None, True),
    ("(1, 2, 3)", "(1, 3, 2)", None, False),
    ("(2, 4, 6)", "(1, 2, 3)", "direction", True),
    ("(2, 4, 7)", "(1, 2, 3)", "direction", False),
    ("(1+4t, 2+5t, 3+6t)", "(5,7,9) + s(8,10,12)", "line", True),
    ("(1+4t, 2+5t, 3+6t)", "(5,7,10) + s(8,10,12)", "line", False),
    ("(x-1)/4 = (y-2)/5 = (z-3)/6", "(1+4t, 2+5t, 3+6t)", "line", True),
    ("x + y = 3, x - z = 1", "(1+t, 2-t, t)", "line", True),
    ("r(t) = (1, 2, 3) + t(4, 5, 6)", "(x-1)/4 = (y-2)/5 = (z-3)/6", None, True),
    ("\\frac{\\pi}{4}", "atan(1)", None, True),
    ("π/4", "pi/4", None, True),
    ("x^2+2x+1", "(x+1)^2", None, True),
    ("3sin(x)cos(x)", "3/2 sin(2x)", None, True),
    ("1/(x-1) - 1/(x+1)", "2/(x^2-1)", None, True),
    ("garbage$$(", "1", None, None),
    ("2", ["2"], "set", True),
    ("Eq(x + 2*y - z, 3)", "x + 2y - z = 3", None, True),
    ("Eq(2*x + 4*y - 2*z, 6)", "x + 2y - z = 3", None, True),
    ("Eq(x + 2*y - z, 4)", "x + 2y - z = 3", None, False),
    ("x + 2*y - z = 3", "Eq(x + 2*y - z, 3)", None, True),
    ("Eq(y, 2*x + 1)", "2x - y + 1 = 0", "equation", True),
    ("Plane(Point3D(0, 0, -3), (1, 2, -1))", "x + 2y - z = 3", None, True),
    ("Matrix([[1], [2], [3]])", "(1, 2, 3)", None, True),
    ("Matrix([1, 2, 3])", "(2, 4, 6)", "direction", True),
    ("Point3D(1, 2, 3)", "(1, 2, 3)", None, True),
    ("FiniteSet(2, -3)", "{-3, 2}", None, True),
    ("{-3, 2}", "FiniteSet(2, -3)", None, True),
    ("Line3D(Point3D(1, 2, 3), Point3D(5, 7, 9))", "(1+4t, 2+5t, 3+6t)", None, True),
    ("Line3D(Point3D(1, 2, 3), Point3D(5, 7, 10))", "(1+4t, 2+5t, 3+6t)", "line", False),
    ("Matrix([sqrt(2)/2, 1/3])", "(1/sqrt(2), 0.3333333333333333)", None, True),
]


def test_mathcheck():
    wrong = []
    for got, want, form, expected in CASES:
        result, why = equivalent(got, want, form)
        if result != expected:
            wrong.append(f"{got!r} vs {want!r} (form {form}): {result} ({why}), 기대 {expected}")
    assert not wrong, "\n".join(wrong)


if __name__ == "__main__":
    test_mathcheck()
    print(f"mathcheck {len(CASES)}개 통과")
