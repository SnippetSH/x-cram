#!/usr/bin/env python3
"""수식 답이 같은지 SymPy로 판정한다.

    xcram mathcheck "sqrt(8)/4" "1/sqrt(2)"                    # 같다
    xcram mathcheck "2x + 4y = 2" "x + 2y - 1 = 0"              # 같다 (방정식은 0이 아닌 상수배까지 같다)
    xcram mathcheck "{2, -3}" "{-3, 2}"                         # 같다 (해의 모임: 순서 무관)
    xcram mathcheck "(1+4t, 2+5t, 3+6t)" "(5,7,9) + s(8,10,12)" --form line   # 같은 직선

form (없으면 답의 꼴로 정한다):
  expr      수·무리수·분수·함수식. 식을 정리해 차가 0인지, 안 되면 여러 값을 넣어 본다
  set       해가 여럿: {a, b, c}. 순서는 보지 않는다
  tuple     벡터·점: (a, b, c), <a, b, c>, [a, b, c]. 순서대로 같아야 한다
  direction 방향 벡터: 0이 아닌 상수배까지 같다 (법선 벡터, 직선의 방향)
  equation  방정식 하나 (평면, 평면 위의 직선, 곡선): 양변을 한쪽으로 모아 0이 아닌 상수배까지 같다
  line      공간의 직선: 매개변수 꼴 (1+4t, 2+5t, 3+6t), 점과 방향 (1,2,3) + t(4,5,6),
            대칭 꼴 (x-1)/4 = (y-2)/5 = (z-3)/6, 두 평면 x+y=1, x-z=2. 방향이 평행하고 한 점이 다른 직선 위에 있으면 같다

식 쓰는 법: SymPy 문법에 가깝게. x^2 와 x**2 둘 다 된다. 곱셈 기호는 빼도 된다 (2x, 3sin(x)).
sqrt, exp, log(자연로그, ln도 된다), sin, cos, tan, asin(arcsin), atan(arctan), pi(π), E(e의 거듭제곱은 exp나 E**x), 허수 단위 I.

SymPy 객체를 print한 꼴도 읽는다: Eq(lhs, rhs), Matrix([...]), Point3D(...), FiniteSet(...), Line3D(...), Plane(...).

판정은 같다 / 다르다 / 모른다(읽지 못함)다. "모른다"는 사람이(에이전트가) 보고 정한다.
"""

from __future__ import annotations

import argparse
import random
import re
import sys

FORMS = ("expr", "set", "tuple", "direction", "equation", "line")
SAMPLES = 8


class Unreadable(ValueError):
    """식으로 읽지 못했다."""


# ── 읽기 ────────────────────────────────────────────────────

_REPLACE = [
    ("π", "pi"), ("√", "sqrt"), ("·", "*"), ("×", "*"), ("−", "-"), ("–", "-"), ("÷", "/"),
    ("²", "**2"), ("³", "**3"), ("∞", "oo"),
]
_FUNC_ALIAS = {"ln": "log", "arcsin": "asin", "arccos": "acos", "arctan": "atan", "e": "E"}


def _prepare(text: str) -> str:
    s = str(text).strip().strip("$").strip()
    for a, b in _REPLACE:
        s = s.replace(a, b)
    s = s.replace("^", "**")
    s = re.sub(r"\\(left|right)", "", s)
    s = re.sub(r"\\frac\{([^{}]*)\}\{([^{}]*)\}", r"((\1)/(\2))", s)
    s = re.sub(r"\\sqrt\{([^{}]*)\}", r"sqrt(\1)", s)
    s = re.sub(r"\\(pi|sin|cos|tan|ln|log|exp|cdot)", lambda m: "*" if m.group(1) == "cdot" else m.group(1), s)
    s = s.replace("{", "(").replace("}", ")") if not s.startswith("{") else s
    return s


def _locals(names: set[str] | None = None) -> dict:
    import sympy as sp

    table = {"E": sp.E, "e": sp.E, "I": sp.I, "pi": sp.pi, "oo": sp.oo,
             "ln": sp.log, "arcsin": sp.asin, "arccos": sp.acos, "arctan": sp.atan}
    return table


def parse(text: str):
    """식 하나를 SymPy 식으로."""
    from sympy.parsing.sympy_parser import (convert_xor, implicit_multiplication_application, parse_expr,
                                            standard_transformations)

    s = _prepare(text)
    if not s:
        raise Unreadable("빈 식")
    try:
        return parse_expr(s, local_dict=_locals(), transformations=standard_transformations
                          + (implicit_multiplication_application, convert_xor), evaluate=True)
    except Exception as e:  # SymPy는 여러 종류의 예외를 낸다
        raise Unreadable(f"식으로 읽지 못했다: {text!r} ({type(e).__name__})") from e


def _split_top(s: str, sep: str = ",") -> list[str]:
    """괄호 바깥의 sep로 나눈다."""
    parts, depth, cur = [], 0, ""
    for ch in s:
        if ch in "([{<" and not (ch == "<" and cur.rstrip().endswith(("=", "<"))):
            depth += 1
        elif ch in ")]}>" and depth > 0:
            depth -= 1
        if ch == sep and depth == 0:
            parts.append(cur)
            cur = ""
        else:
            cur += ch
    parts.append(cur)
    return [p.strip() for p in parts if p.strip()]


def _strip_brackets(s: str) -> str | None:
    """'(a, b)', '<a, b>', '[a, b]', '{a, b}'의 안쪽. 바깥 괄호가 하나로 짝지어지지 않으면 None."""
    s = s.strip()
    pairs = {"(": ")", "[": "]", "<": ">", "{": "}", "⟨": "⟩"}
    if len(s) < 2 or s[0] not in pairs or s[-1] != pairs[s[0]]:
        return None
    depth = 0
    for i, ch in enumerate(s):
        if ch in "([{<⟨":
            depth += 1
        elif ch in ")]}>⟩":
            depth -= 1
            if depth == 0 and i != len(s) - 1:
                return None
    return s[1:-1]


# 확인 스크립트가 SymPy 객체를 그대로 print한 꼴: Eq(x + 2*y, 3), Matrix([[1], [2], [3]]), FiniteSet(2, -3),
# Point3D(1, 2, 3), Line3D(Point3D(...), Point3D(...)), Plane(Point3D(...), (a, b, c))
_SYMPY_REPR = re.compile(r"^\s*(Eq|Equality|Matrix|ImmutableMatrix|ImmutableDenseMatrix|MutableDenseMatrix|FiniteSet|Tuple|"
                         r"Point|Point2D|Point3D|Line|Line2D|Line3D|Plane|Set|frozenset)\s*\(")


def sympy_object(text):
    """SymPy 객체를 print한 글이면 그 객체, 아니면 None."""
    if not isinstance(text, str) or not _SYMPY_REPR.match(text):
        return None
    import sympy as sp

    names = {n: getattr(sp, n) for n in ("Eq", "Matrix", "ImmutableMatrix", "ImmutableDenseMatrix", "MutableDenseMatrix", "FiniteSet",
                                         "Tuple", "Point", "Point2D", "Point3D", "Line", "Line2D", "Line3D", "Plane",
                                         "sqrt", "Rational", "Integer", "Float", "pi", "E", "I", "exp", "log", "sin", "cos", "tan",
                                         "asin", "acos", "atan", "Symbol", "oo")}
    names["Equality"] = sp.Eq
    names["Set"] = sp.FiniteSet
    names["frozenset"] = lambda *a: sp.FiniteSet(*(a[0] if len(a) == 1 else a))
    try:
        from sympy.parsing.sympy_parser import convert_xor, parse_expr, standard_transformations

        return parse_expr(text.strip(), local_dict=names, transformations=standard_transformations + (convert_xor,), evaluate=True)
    except Exception:
        return None


def _object_items(obj) -> list | None:
    """SymPy 객체의 성분 (벡터·점·모임)."""
    import sympy as sp

    if isinstance(obj, sp.MatrixBase):
        return list(obj)
    if isinstance(obj, (sp.Tuple, sp.Point, sp.FiniteSet, tuple, list, set, frozenset)):
        return [sp.sympify(v) for v in obj]
    return None


def parse_items(text) -> list:
    """여러 값: JSON 배열, '{a, b}', '(a, b, c)', 'a, b', SymPy 객체(Matrix, FiniteSet, Point3D) → 식의 목록."""
    if isinstance(text, (list, tuple)):
        return [parse(str(t)) for t in text]
    obj = sympy_object(text)
    if obj is not None and (items := _object_items(obj)) is not None:
        return items
    s = str(text).strip().strip("$").strip()
    s = re.sub(r"^[A-Za-z]\w*\s*=\s*(?=[\[({<⟨])", "", s)  # "x = {1, 2}", "v = (1,2,3)"
    inner = _strip_brackets(s)
    body = inner if inner is not None else s
    items = _split_top(body)
    if not items:
        raise Unreadable(f"값이 없다: {text!r}")
    return [parse(t) for t in items]


def _equation(text: str):
    """'lhs = rhs' → lhs - rhs. 등호가 없으면 식 = 0으로 본다. Eq(lhs, rhs)와 Plane(...)도 읽는다."""
    obj = sympy_object(text)
    if obj is not None:
        import sympy as sp

        if isinstance(obj, sp.Equality):
            return obj.lhs - obj.rhs
        if isinstance(obj, sp.Plane):
            return obj.equation(*sp.symbols("x y z"))
    s = str(text)
    if "==" in s:
        s = s.replace("==", "=")
    parts = s.split("=")
    if len(parts) == 1:
        return parse(parts[0])
    if len(parts) != 2:
        raise Unreadable(f"등호가 둘 이상이다 (직선의 대칭 꼴이면 --form line): {text!r}")
    return parse(parts[0]) - parse(parts[1])


# ── 견주기 ──────────────────────────────────────────────────


def _numeric_equal(a, b) -> bool | None:
    """여러 값을 넣어 견준다. 정의되지 않는 점은 건너뛴다. 넣어 본 값이 모자라면 None."""
    import sympy as sp

    symbols = sorted((a.free_symbols | b.free_symbols), key=str)
    rng = random.Random(12345)
    tried = 0
    for _ in range(SAMPLES * 4):
        point = {s: sp.Rational(rng.randint(-170, 170), 61) for s in symbols}
        try:
            va = complex(sp.N(a.subs(point), 30))
            vb = complex(sp.N(b.subs(point), 30))
        except (TypeError, ValueError, ZeroDivisionError, OverflowError):
            continue
        if any(v != v or abs(v) == float("inf") for v in (va, vb)):  # nan, inf
            continue
        tried += 1
        if abs(va - vb) > 1e-9 * max(1.0, abs(va), abs(vb)):
            return False
        if tried >= SAMPLES:
            return True
    return None


def equal_expr(a, b) -> bool | None:
    import sympy as sp

    if a.free_symbols == set() and b.free_symbols == set():
        try:
            va, vb = complex(sp.N(a, 30)), complex(sp.N(b, 30))
            return abs(va - vb) <= 1e-9 * max(1.0, abs(va), abs(vb))
        except (TypeError, ValueError):
            pass
    try:
        diff = sp.simplify(a - b)
        if diff == 0:
            return True
    except Exception:
        pass
    return _numeric_equal(a, b)


def equal_set(a: list, b: list) -> bool | None:
    if len(a) != len(b):
        # 중복을 뺀 뒤에도 수가 다르면 다르다
        pass
    left = list(a)
    unknown = False
    for x in b:
        hit = None
        for i, y in enumerate(left):
            r = equal_expr(x, y)
            if r:
                hit = i
                break
            if r is None:
                unknown = True
        if hit is None:
            return None if unknown else False
        left.pop(hit)
    if left:
        return False
    return True


def equal_tuple(a: list, b: list) -> bool | None:
    if len(a) != len(b):
        return False
    results = [equal_expr(x, y) for x, y in zip(a, b)]
    if all(r is True for r in results):
        return True
    if any(r is False for r in results):
        return False
    return None


def parallel(a: list, b: list) -> bool | None:
    """0이 아닌 상수배인가."""
    import sympy as sp

    if len(a) != len(b):
        return False
    if all(sp.simplify(x) == 0 for x in a) or all(sp.simplify(y) == 0 for y in b):
        return None  # 영벡터는 방향이 없다
    # 모든 2×2 소행렬식이 0
    for i in range(len(a)):
        for j in range(i + 1, len(a)):
            r = equal_expr(a[i] * b[j], a[j] * b[i])
            if r is not True:
                return r
    return True


def equal_equation(a, b) -> bool | None:
    """f = 0 과 g = 0 이 같은 방정식인가: f/g 가 0이 아닌 상수."""
    import sympy as sp

    try:
        ratio = sp.simplify(sp.together(a / b))
    except Exception:
        ratio = None
    if ratio is not None and ratio.free_symbols == set() and ratio != 0 and ratio.is_finite:
        return True
    if ratio is not None and ratio.free_symbols:
        # 상수가 아닌 비 → 다른 방정식. 단 정리가 덜 된 것일 수 있으니 수치로 한 번 더 본다
        symbols = sorted(a.free_symbols | b.free_symbols, key=str)
        rng = random.Random(7)
        values = []
        for _ in range(SAMPLES * 3):
            point = {s: sp.Rational(rng.randint(-170, 170), 61) for s in symbols}
            try:
                va, vb = complex(sp.N(a.subs(point))), complex(sp.N(b.subs(point)))
            except (TypeError, ValueError, ZeroDivisionError):
                continue
            if abs(vb) < 1e-12:
                continue
            values.append(va / vb)
            if len(values) >= SAMPLES:
                break
        if len(values) >= 3:
            first = values[0]
            return all(abs(v - first) <= 1e-9 * max(1.0, abs(first)) for v in values) and abs(first) > 1e-12
        return None
    return None


_SPACE = ("x", "y", "z")


def parse_line(text) -> tuple[list, list]:
    """공간의 직선 → (한 점, 방향)."""
    import sympy as sp
    from sympy.geometry.line import LinearEntity

    obj = sympy_object(text)
    if obj is not None and isinstance(obj, LinearEntity):
        p1, p2 = obj.points
        return list(p1), [b - a for a, b in zip(p1, p2)]
    s = str(text).strip().strip("$").strip()
    s = re.sub(r"^\s*(r\s*\(\s*[a-z]\s*\)|\(\s*x\s*,\s*y\s*,\s*z\s*\)|\[\s*x\s*,\s*y\s*,\s*z\s*\]|<\s*x\s*,\s*y\s*,\s*z\s*>)\s*=\s*", "", s)
    x, y, z = sp.symbols("x y z")
    if "=" in s:
        # 대칭 꼴(a = b = c) 또는 방정식 여럿(쉼표로)
        eqs = []
        for part in _split_top(s.replace(";", ",")):
            sides = part.split("=")
            if len(sides) < 2:
                raise Unreadable(f"직선의 방정식으로 읽지 못했다: {part!r}")
            exprs = [parse(t) for t in sides]
            eqs += [exprs[i] - exprs[i + 1] for i in range(len(exprs) - 1)]
        sol = sp.linsolve(eqs, [x, y, z])
        if not sol or len(sol) != 1:
            raise Unreadable(f"직선이 아니다 (해가 없거나 점·평면이다): {text!r}")
        point_expr = list(next(iter(sol)))
        free = sorted(set().union(*(e.free_symbols for e in point_expr)) & {x, y, z}, key=str)
        if len(free) != 1:
            raise Unreadable(f"직선이 아니다 (자유 변수 {len(free)}개): {text!r}")
        t = free[0]
        return [e.subs(t, 0) for e in point_expr], [sp.diff(e, t) for e in point_expr]
    # 점 + t·방향
    m = None
    parts = _split_top_plus(s)
    if len(parts) == 2:
        p0, rest = parts
        point = _strip_brackets(p0)
        m = re.match(r"^\s*([a-zA-Z])\s*\*?\s*(.+)$", rest)
        if point is not None and m and _strip_brackets(m.group(2)) is not None:
            return [parse(v) for v in _split_top(point)], [parse(v) for v in _split_top(_strip_brackets(m.group(2)))]
    # 매개변수 꼴 (1+4t, 2+5t, 3+6t)
    comps = parse_items(s)
    params = sorted(set().union(*(c.free_symbols for c in comps)) - {x, y, z}, key=str)
    if len(params) != 1:
        raise Unreadable(f"직선으로 읽지 못했다 (매개변수가 하나여야 한다): {text!r}")
    t = params[0]
    if any(sp.diff(c, t, 2) != 0 for c in comps):
        raise Unreadable(f"직선이 아니다 (매개변수에 대해 일차가 아니다): {text!r}")
    return [c.subs(t, 0) for c in comps], [sp.diff(c, t) for c in comps]


def _split_top_plus(s: str) -> list[str]:
    """괄호 바깥의 첫 '+'에서 둘로 나눈다 ('(1,2,3) + t(4,5,6)')."""
    depth = 0
    for i, ch in enumerate(s):
        if ch in "([{<":
            depth += 1
        elif ch in ")]}>":
            depth -= 1
        elif ch == "+" and depth == 0 and i > 0:
            return [s[:i].strip(), s[i + 1:].strip()]
    return [s]


def equal_line(a, b) -> bool | None:
    pa, da = parse_line(a)
    pb, db = parse_line(b)
    if len(pa) != len(pb):
        return False
    par = parallel(da, db)
    if par is not True:
        return par
    diff = [u - v for u, v in zip(pa, pb)]
    import sympy as sp

    if all(equal_expr(d, sp.Integer(0)) for d in diff):
        return True
    return parallel(diff, db)


# ── 꼴 고르기와 입구 ───────────────────────────────────────


def guess_form(text) -> str:
    if isinstance(text, (list, tuple)):
        return "set"
    s = str(text).strip().strip("$").strip()
    obj = sympy_object(s)
    if obj is not None:
        import sympy as sp
        from sympy.geometry.line import LinearEntity

        if isinstance(obj, (sp.Equality, sp.Plane)):
            return "equation"
        if isinstance(obj, LinearEntity):
            return "line"
        if isinstance(obj, sp.FiniteSet):
            return "set"
        return "tuple"
    if s.count("=") >= 2 or re.search(r"\)\s*\+\s*[a-z]\s*\*?\s*[(<\[]", s):
        return "line"
    if "=" in s and not re.match(r"^[A-Za-z]\w*\s*=\s*[\[({<]", s):
        return "equation"
    if s.startswith("{"):
        return "set"
    if _strip_brackets(s) is not None and len(_split_top(_strip_brackets(s))) >= 2:
        return "tuple"
    if len(_split_top(s)) >= 2:
        return "set"
    return "expr"


def equivalent(got, want, form: str | None = None) -> tuple[bool | None, str]:
    """(같은가, 까닭). 같은가: True / False / None(모른다)."""
    if not form:
        form = guess_form(want)
        if form == "tuple" and guess_form(got) == "line":
            form = "line"  # 확인 스크립트가 Line3D를 찍었고 정답은 매개변수 꼴 (1+4t, …)
    try:
        if form == "expr":
            decimal = re.fullmatch(r"\s*-?\d+\.(\d+)\s*", str(got))
            target = parse(want)
            if decimal and not target.free_symbols:
                # 정확한 값(√2/2)을 소수로 적은 답: 적은 자릿수의 반올림 차이까지 같다고 본다
                import sympy as sp

                tol = 0.5 * 10 ** (-len(decimal.group(1))) + 1e-12
                close = abs(float(got) - complex(sp.N(target, 30)).real) <= tol and abs(complex(sp.N(target)).imag) < 1e-12
                return close, f"expr: {'같다 (소수 근삿값)' if close else '다르다'}"
            result = equal_expr(parse(got), target)
        elif form == "set":
            result = equal_set(parse_items(got), parse_items(want))
        elif form == "tuple":
            result = equal_tuple(parse_items(got), parse_items(want))
        elif form == "direction":
            result = parallel(parse_items(got), parse_items(want))
        elif form == "equation":
            result = equal_equation(_equation(got), _equation(want))
        elif form == "line":
            result = equal_line(got, want)
        else:
            return None, f"모르는 form '{form}' ({', '.join(FORMS)})"
    except Unreadable as e:
        return None, str(e)
    except Exception as e:  # SymPy 안에서 난 예외
        return None, f"판정 중 오류 ({type(e).__name__}: {e})"
    word = {True: "같다", False: "다르다", None: "모른다 (정리도 수치 대입도 결론을 못 냈다)"}[result]
    return result, f"{form}: {word}"


def check_readable(text, form: str | None = None) -> str | None:
    """정답 식을 읽을 수 있는지. 못 읽으면 까닭."""
    form = form or guess_form(text)
    try:
        if form == "expr":
            parse(text)
        elif form in ("set", "tuple", "direction"):
            parse_items(text)
        elif form == "equation":
            _equation(text)
        elif form == "line":
            parse_line(text)
        else:
            return f"모르는 form '{form}' ({', '.join(FORMS)})"
    except Unreadable as e:
        return str(e)
    except Exception as e:
        return f"{type(e).__name__}: {e}"
    return None


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="xcram mathcheck", description="수식 답이 같은지 SymPy로 판정한다",
                                 formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    ap.add_argument("got", help="견줄 답")
    ap.add_argument("want", help="정답")
    ap.add_argument("--form", choices=FORMS, help="답의 꼴 (없으면 정답의 꼴로 정한다)")
    opts = ap.parse_args(argv)
    result, why = equivalent(opts.got, opts.want, opts.form)
    print(why)
    return {True: 0, False: 1, None: 2}[result]


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
