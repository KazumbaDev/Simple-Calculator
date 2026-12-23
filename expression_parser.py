"""Recursive descent parser: tekst -> AST.

Obsługuje:
- liczby (całkowite, dziesiętne)
- zmienne (x, pi, e, E)
- operatory + - * / z priorytetami
- potęgowanie ^ lub ** (prawostronne, wiąże silniej niż * /)
- unarny minus/plus
- nawiasy
- funkcje: sin, cos, tan, asin, acos, atan, log, ln, log2, exp, sqrt, root, Abs
- stałe: pi, e, E
- przecinki w argumentach funkcji
- (przyszłość) limit, diff, integrate jako funkcje z 2-4 argumentami

Nie obsługuje (na razie):
- niejawnych mnożeń typu 2x, 2(3+4) — można dodać później
- równań (x^2-4=0) — obsłużone w UI przez _rewrite_equations
"""

from __future__ import annotations
import re
from expression_model import (
    Node, Number, Variable, BinaryOp, UnaryOp, Power, Function,
    Limit, Derivative, Integral,
)


# ─────────────────────────────────────────────────────────────
# TOKENIZER
# ─────────────────────────────────────────────────────────────
_TOKEN_RE = re.compile(
    r"""
    (?P<NUMBER>\d+(?:\.\d+)?)
  | (?P<NAME>[A-Za-z_][A-Za-z_0-9]*)
  | (?P<OP>\*\*|[+\-*/^(),])
  | (?P<WS>\s+)
    """,
    re.VERBOSE,
)


def tokenize(text: str) -> list[tuple[str, str]]:
    tokens = []
    pos = 0
    while pos < len(text):
        m = _TOKEN_RE.match(text, pos)
        if not m:
            raise ValueError(f"Unexpected character at {pos}: {text[pos]!r}")
        kind = m.lastgroup
        value = m.group()
        pos = m.end()
        if kind == "WS":
            continue
        tokens.append((kind, value))
    return tokens


# ─────────────────────────────────────────────────────────────
# PARSER
# ─────────────────────────────────────────────────────────────
class Parser:
    def __init__(self, tokens: list[tuple[str, str]]):
        self.tokens = tokens
        self.pos = 0

    def peek(self) -> tuple[str, str] | None:
        if self.pos < len(self.tokens):
            return self.tokens[self.pos]
        return None

    def advance(self) -> tuple[str, str]:
        tok = self.tokens[self.pos]
        self.pos += 1
        return tok

    def expect(self, kind: str, value: str | None = None) -> tuple[str, str]:
        tok = self.peek()
        if tok is None:
            raise ValueError(f"Expected {kind} {value!r}, got EOF")
        if tok[0] != kind or (value is not None and tok[1] != value):
            raise ValueError(f"Expected {kind} {value!r}, got {tok!r}")
        return self.advance()

    def parse(self) -> Node:
        node = self.parse_expr()
        if self.peek() is not None:
            raise ValueError(f"Unexpected token: {self.peek()!r}")
        return node

    # expr := term (('+' | '-') term)*
    def parse_expr(self) -> Node:
        node = self.parse_term()
        while True:
            tok = self.peek()
            if tok and tok[0] == "OP" and tok[1] in ("+", "-"):
                self.advance()
                right = self.parse_term()
                node = BinaryOp(tok[1], node, right)
            else:
                break
        return node

    # term := factor (('*' | '/') factor)*
    def parse_term(self) -> Node:
        node = self.parse_factor()
        while True:
            tok = self.peek()
            if tok and tok[0] == "OP" and tok[1] in ("*", "/"):
                self.advance()
                right = self.parse_factor()
                node = BinaryOp(tok[1], node, right)
            else:
                break
        return node

    # factor := unary ('^' | '**') factor  |  unary
    def parse_factor(self) -> Node:
        node = self.parse_unary()
        tok = self.peek()
        if tok and tok[0] == "OP" and tok[1] in ("^", "**"):
            self.advance()
            exp = self.parse_factor()  # prawostronne
            return Power(node, exp)
        return node

    # unary := ('+' | '-') unary | primary
    def parse_unary(self) -> Node:
        tok = self.peek()
        if tok and tok[0] == "OP" and tok[1] in ("+", "-"):
            self.advance()
            operand = self.parse_unary()
            return UnaryOp(tok[1], operand)
        return self.parse_primary()

    # primary := NUMBER | NAME | NAME '(' args ')' | '(' expr ')'
    def parse_primary(self) -> Node:
        tok = self.peek()
        if tok is None:
            raise ValueError("Unexpected EOF")

        kind, value = tok

        if kind == "NUMBER":
            self.advance()
            return Number(value)

        if kind == "OP" and value == "(":
            self.advance()
            node = self.parse_expr()
            self.expect("OP", ")")
            return node

        if kind == "NAME":
            self.advance()
            # funkcja?
            if self.peek() and self.peek() == ("OP", "("):
                self.advance()  # consume '('
                args = []
                if self.peek() and self.peek() != ("OP", ")"):
                    args.append(self.parse_expr())
                    while self.peek() == ("OP", ","):
                        self.advance()
                        args.append(self.parse_expr())
                self.expect("OP", ")")
                return self.make_function(value, args)
            # zmienna / stała
            return Variable(value)

        raise ValueError(f"Unexpected token: {tok!r}")

    def make_function(self, name: str, args: list[Node]) -> Node:
        if name == "limit" and len(args) == 3:
            return Limit(args[0], args[1], args[2])
        if name == "diff" and len(args) in (2, 3):
            order = 1
            if len(args) == 3 and isinstance(args[2], Number):
                order = int(args[2].text)
            return Derivative(args[0], args[1], order)
        if name == "integrate" and len(args) == 4:
            return Integral(args[0], args[1], args[2], args[3])
        return Function(name, args)


def parse(text: str) -> Node:
    tokens = tokenize(text)
    if not tokens:
        raise ValueError("Empty expression")
    return Parser(tokens).parse()
