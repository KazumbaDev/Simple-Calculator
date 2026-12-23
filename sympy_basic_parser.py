"""Scientific arithmetic parser for the calculator frontend.

Supports:
- arithmetic +, -, *, /, powers (^ or **), parentheses
- unary minus/plus, implicit multiplication (2(3+4), 2pi, 2x)
- exact rationals (1/3 stays 1/3)
- functions: sin, cos, tan, asin, acos, atan, log, ln, log2, exp, sqrt, root, Abs, factorial
- constants: pi, e, E, I
- variable x and solve() for equations
- DEG/RAD angle mode
- equations: top-level '=' rewritten to (lhs)-(rhs)
- inequalities: <, >, <=, >=, !=
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

from sympy import (
    Abs, E, I, Rational, SympifyError, Symbol,
    acos, asin, atan, cos, exp, factorial, factor, log, pi,
    real_root, simplify, sin, solve, sqrt, tan,
)
from sympy.core.expr import Expr
from sympy.parsing.sympy_parser import (
    convert_xor,
    factorial_notation,
    implicit_multiplication_application,
    parse_expr,
    rationalize,
    standard_transformations,
)


_REPLACEMENTS = {
    "×": "*", "·": "*", "÷": "/",
    "−": "-", "–": "-", "—": "-",
    "≤": "<=", "≥": ">=", "≠": "!=",
    "π": "pi",
}

# Allow: digits, letters (function names), math punctuation, comparison ops
_ALLOWED = re.compile(r"^[0-9A-Za-z_\.\,\+\-\*\/\(\)\<\>\=\!\s\^]+$")

_TRANSFORMATIONS = standard_transformations + (
    convert_xor,
    factorial_notation,
    implicit_multiplication_application,
    rationalize,
)


@dataclass(frozen=True)
class ParseResult:
    raw: str
    normalized: str
    value: Expr
    exact_text: str
    decimal_text: str


def _local_dict(degree_mode: bool) -> dict:
    if degree_mode:
        sin_ = lambda x: sin(x * pi / 180)
        cos_ = lambda x: cos(x * pi / 180)
        tan_ = lambda x: tan(x * pi / 180)
        asin_ = lambda x: asin(x) * 180 / pi
        acos_ = lambda x: acos(x) * 180 / pi
        atan_ = lambda x: atan(x) * 180 / pi
    else:
        sin_, cos_, tan_ = sin, cos, tan
        asin_, acos_, atan_ = asin, acos, atan

    return {
        "sin": sin_, "cos": cos_, "tan": tan_,
        "asin": asin_, "acos": acos_, "atan": atan_,
        # log(x) = log10 (calculator convention); log(x, b) = base b
        "log": lambda x, base=10: log(x, base),
        "ln": log,
        "log2": lambda x: log(x, 2),
        "exp": exp,
        "sqrt": sqrt,
        "root": lambda x, n: real_root(x, n),   # real root for odd n
        "Abs": Abs, "abs": Abs,
        "factorial": factorial,
        "pi": pi, "e": E, "E": E, "I": I,
        "x": Symbol("x"),
        "Rational": Rational,
        "solve": lambda expr, var: solve(expr, var),
        "factor": factor,
        "simplify": simplify,
    }


def _rewrite_equations(text: str) -> str:
    """x^2-4=0  ->  (x^2-4)-(0)  (tylko na poziomie 0 nawiasów)"""
    depth = 0
    for i, ch in enumerate(text):
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        elif ch == "=" and depth == 0:
            lhs, rhs = text[:i], text[i + 1:]
            return f"({lhs})-({rhs})"
    return text


def normalize_expression(expr: str) -> str:
    if expr is None:
        raise ValueError("Expression cannot be None")
    text = expr.strip()
    if not text:
        raise ValueError("Expression cannot be empty")
    for old, new in _REPLACEMENTS.items():
        text = text.replace(old, new)
    text = re.sub(r"\s+", "", text)
    return text


def validate_expression(expr: str) -> None:
    if not _ALLOWED.fullmatch(expr):
        raise ValueError(f"Unsupported characters: {expr!r}")


def parse_expression(expr: str, degree_mode: bool = False) -> Expr:
    normalized = normalize_expression(expr)
    validate_expression(normalized)
    normalized = _rewrite_equations(normalized)

    try:
        parsed = parse_expr(
            normalized,
            local_dict=_local_dict(degree_mode),
            transformations=_TRANSFORMATIONS,
            evaluate=True,
        )
    except (SyntaxError, SympifyError, TypeError, ValueError) as exc:
        raise ValueError(f"Could not parse expression: {expr!r}") from exc

    try:
        parsed = simplify(parsed)
    except Exception:
        pass  # simplify potrafi się wywalić na Relational
    return parsed


def format_exact(value: Expr) -> str:
    return str(value)


def format_decimal(value: Expr, digits: int = 12) -> str:
    if digits < 1:
        raise ValueError("digits must be >= 1")
    try:
        return str(value.evalf(digits))
    except Exception:
        return str(value)


def is_exact_nice(value: Expr) -> bool:
    """True, gdy exact_text jest czytelny (całkowita, wymierna, prosty pierwiastek)."""
    try:
        if value.is_Integer or value.is_Rational:
            return True
    except Exception:
        return False
    s = str(value)
    if any(fn in s for fn in ("sin(", "cos(", "tan(", "asin(", "acos(", "atan(",
                              "log(", "ln(", "exp(", "sqrt(", "E**")):
        return False
    return len(s) <= 14


def calculate(
    expr: str,
    digits: Optional[int] = None,
    degree_mode: bool = False,
) -> ParseResult:
    normalized = normalize_expression(expr)
    value = parse_expression(expr, degree_mode=degree_mode)
    exact_text = format_exact(value)
    decimal_text = format_decimal(value, digits or 12)
    return ParseResult(
        raw=expr,
        normalized=normalized,
        value=value,
        exact_text=exact_text,
        decimal_text=decimal_text,
    )