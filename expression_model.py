"""AST dla kalkulatora. Fundament pod elastyczny renderer.

Każdy node ma:
- to_text()   -> string (dla debugowania, serializacji)
- to_sympy()  -> SymPy Expr (dla obliczeń)
- children()  -> lista dzieci (dla kursora i renderera)
- replace_child(i, new) -> podmiana dziecka
"""

from __future__ import annotations
from dataclasses import dataclass, field


class Node:
    def to_text(self) -> str:
        raise NotImplementedError

    def to_sympy(self, degree_mode: bool = False):
        raise NotImplementedError

    def children(self) -> list["Node"]:
        return []

    def replace_child(self, index: int, new_child: "Node") -> None:
        raise NotImplementedError


@dataclass
class Number(Node):
    text: str

    def to_text(self) -> str:
        return self.text

    def to_sympy(self, degree_mode: bool = False):
        from sympy import sympify
        return sympify(self.text)


@dataclass
class Variable(Node):
    name: str

    def to_text(self) -> str:
        return self.name

    def to_sympy(self, degree_mode: bool = False):
        from sympy import Symbol, pi, E, I
        if self.name == "pi": return pi
        if self.name == "e": return E
        if self.name == "E": return E
        if self.name == "I": return I
        return Symbol(self.name)


@dataclass
class BinaryOp(Node):
    op: str
    left: Node
    right: Node

    def to_text(self) -> str:
        return f"({self.left.to_text()}{self.op}{self.right.to_text()})"

    def to_sympy(self, degree_mode: bool = False):
        l = self.left.to_sympy(degree_mode)
        r = self.right.to_sympy(degree_mode)
        if self.op == "+": return l + r
        if self.op == "-": return l - r
        if self.op == "*": return l * r
        if self.op == "/": return l / r
        raise ValueError(f"Unknown op: {self.op}")

    def children(self):
        return [self.left, self.right]

    def replace_child(self, index, new_child):
        if index == 0: self.left = new_child
        elif index == 1: self.right = new_child
        else: raise IndexError


@dataclass
class UnaryOp(Node):
    op: str  # "-", "+"
    operand: Node

    def to_text(self) -> str:
        return f"({self.op}{self.operand.to_text()})"

    def to_sympy(self, degree_mode: bool = False):
        v = self.operand.to_sympy(degree_mode)
        return -v if self.op == "-" else v

    def children(self):
        return [self.operand]

    def replace_child(self, index, new_child):
        if index == 0: self.operand = new_child
        else: raise IndexError


@dataclass
class Power(Node):
    base: Node
    exp: Node

    def to_text(self) -> str:
        return f"{self.base.to_text()}**{self.exp.to_text()}"

    def to_sympy(self, degree_mode: bool = False):
        from sympy import Pow
        return Pow(self.base.to_sympy(degree_mode), self.exp.to_sympy(degree_mode))

    def children(self):
        return [self.base, self.exp]

    def replace_child(self, index, new_child):
        if index == 0: self.base = new_child
        elif index == 1: self.exp = new_child
        else: raise IndexError


@dataclass
class Function(Node):
    name: str
    args: list[Node] = field(default_factory=list)

    def to_text(self) -> str:
        args_text = ", ".join(a.to_text() for a in self.args)
        return f"{self.name}({args_text})"

    def to_sympy(self, degree_mode: bool = False):
        from sympy_basic_parser import _local_dict
        local = _local_dict(degree_mode=degree_mode)
        fn = local.get(self.name)
        if fn is None:
            raise ValueError(f"Unknown function: {self.name}")
        return fn(*[a.to_sympy(degree_mode) for a in self.args])

    def children(self):
        return list(self.args)

    def replace_child(self, index, new_child):
        self.args[index] = new_child


@dataclass
class Limit(Node):
    expr: Node
    var: Variable
    target: Node

    def to_text(self) -> str:
        return f"limit({self.expr.to_text()},{self.var.to_text()},{self.target.to_text()})"

    def to_sympy(self, degree_mode: bool = False):
        from sympy import limit
        return limit(
            self.expr.to_sympy(degree_mode),
            self.var.to_sympy(degree_mode),
            self.target.to_sympy(degree_mode),
        )

    def children(self):
        return [self.expr, self.var, self.target]

    def replace_child(self, index, new_child):
        if index == 0: self.expr = new_child
        elif index == 1: self.var = new_child
        elif index == 2: self.target = new_child
        else: raise IndexError


@dataclass
class Derivative(Node):
    expr: Node
    var: Variable
    order: int = 1

    def to_text(self) -> str:
        return f"diff({self.expr.to_text()},{self.var.to_text()},{self.order})"

    def to_sympy(self, degree_mode: bool = False):
        from sympy import diff
        return diff(
            self.expr.to_sympy(degree_mode),
            self.var.to_sympy(degree_mode),
            self.order,
        )

    def children(self):
        return [self.expr, self.var]


@dataclass
class Integral(Node):
    expr: Node
    var: Variable
    lower: Node
    upper: Node

    def to_text(self) -> str:
        return f"integrate({self.expr.to_text()},{self.var.to_text()},{self.lower.to_text()},{self.upper.to_text()})"

    def to_sympy(self, degree_mode: bool = False):
        from sympy import integrate
        return integrate(
            self.expr.to_sympy(degree_mode),
            (self.var.to_sympy(degree_mode),
             self.lower.to_sympy(degree_mode),
             self.upper.to_sympy(degree_mode)),
        )

    def children(self):
        return [self.expr, self.var, self.lower, self.upper]


@dataclass
class Cursor:
    path: list[int] = field(default_factory=list)
    offset: int = 0

    def clone(self) -> "Cursor":
        return Cursor(path=list(self.path), offset=self.offset)