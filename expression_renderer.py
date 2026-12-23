"""Renderer dla ExpressionModel: własny Widget z canvas.

Rysuje:
- tekst przez CoreLabel (blit do canvas.after przez Rectangle(texture=...))
- kreski (ułamki, pierwiastki) przez Line w canvas.after
- indeksy górne (potęgi, stopnie pierwiastków) przez mniejszy font + podniesienie
- indeksy dolne (log o podstawie) przez mniejszy font + obniżenie
- kursor jako pionowa Line

Layout: mierzony rekurencyjnie. Każdy node zwraca Box(width, ascent, descent).
Baseline jest zawsze na y = descent (od dołu boxa).

Punkt zaczepienia rysowania: (base_x, base_y) w układzie widgetu.
- base_x: prawy brzeg = widget.right - 12 (wyrównanie do prawej)
- base_y: środek pionowy: y + (h - content_height)/2

API:
    view = ExpressionView()
    view.set_text("2**3 + root(8, 2)")
    view.text           -> str
    view.cursor_index   -> int
    view.set_cursor(i)  -> None
    view.texture_snapshot()  # opcjonalnie
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from kivy.core.text import Label as CoreLabel
from kivy.graphics import Color, Line, Rectangle
from kivy.metrics import dp
from kivy.uix.widget import Widget

from expression_model import (
    Node, Number, Variable, BinaryOp, UnaryOp, Power, Function,
    Limit, Derivative, Integral, Cursor,
)
from expression_parser import parse


# ─────────────────────────────────────────────────────────────
# LAYOUT BOX
# ─────────────────────────────────────────────────────────────
@dataclass
class Box:
    width: float
    ascent: float   # baseline -> top
    descent: float  # bottom -> baseline

    @property
    def height(self) -> float:
        return self.ascent + self.descent

    @property
    def baseline(self) -> float:
        return self.descent


# ─────────────────────────────────────────────────────────────
# RENDERER
# ─────────────────────────────────────────────────────────────
class ExpressionRenderer:
    """Mierzy i generuje instrukcje rysowania dla AST."""

    def __init__(self, font_size: float = dp(28)):
        self.font_size = font_size
        self.sup_scale = 0.65
        self.sub_scale = 0.65
        self.bar_thickness = dp(2)
        self.bar_gap = dp(4)
        self.frac_padding = dp(6)
        self.frac_scale = 0.9
        self.cursor_thickness = dp(2)
        self._measure_cache: dict[tuple[str, float], tuple[float, float]] = {}

    # ── measurement ─────────────────────────────────────────
    def _measure_text(self, text: str, font_size: float) -> tuple[float, float]:
        """Zwraca (width, height) tekstu przy danym font_size."""
        if not text:
            return 0.0, 0.0
        key = (text, round(font_size, 2))
        if key in self._measure_cache:
            return self._measure_cache[key]
        core = CoreLabel(text=text, font_size=font_size)
        core.refresh()
        if core.texture is None:
            self._measure_cache[key] = (0.0, 0.0)
            return 0.0, 0.0
        w, h = core.texture.size
        self._measure_cache[key] = (w, h)
        return w, h

    def _text_box(self, text: str, font_size: float) -> Box:
        w, h = self._measure_text(text, font_size)
        return Box(width=w, ascent=h * 0.75, descent=h * 0.25)

    # ── layout ──────────────────────────────────────────────
    def layout(self, node: Node, font_size: Optional[float] = None) -> Box:
        if font_size is None:
            font_size = self.font_size

        if isinstance(node, Number):
            return self._text_box(node.text, font_size)

        if isinstance(node, Variable):
            t = "π" if node.name == "pi" else node.name
            return self._text_box(t, font_size)

        if isinstance(node, BinaryOp):
            if node.op == "/":
                return self._layout_fraction(node, font_size)
            return self._layout_binary(node, font_size)

        if isinstance(node, UnaryOp):
            op = self._text_box(node.op, font_size)
            inner = self.layout(node.operand, font_size)
            return Box(
                width=op.width + inner.width,
                ascent=max(op.ascent, inner.ascent),
                descent=max(op.descent, inner.descent),
            )

        if isinstance(node, Power):
            return self._layout_power(node, font_size)

        if isinstance(node, Function):
            return self._layout_function(node, font_size)

        if isinstance(node, Limit):
            return self._layout_limit(node, font_size)

        if isinstance(node, Derivative):
            return self._layout_derivative(node, font_size)

        if isinstance(node, Integral):
            return self._layout_integral(node, font_size)

        return self._text_box(node.to_text(), font_size)

    def _layout_binary(self, node: BinaryOp, fs: float) -> Box:
        l = self.layout(node.left, fs)
        op = self._text_box(node.op, fs)
        r = self.layout(node.right, fs)
        return Box(
            width=l.width + op.width + r.width,
            ascent=max(l.ascent, op.ascent, r.ascent),
            descent=max(l.descent, op.descent, r.descent),
        )

    def _layout_fraction(self, node: BinaryOp, fs: float) -> Box:
        ffs = fs * self.frac_scale
        num = self.layout(node.left, ffs)
        den = self.layout(node.right, ffs)
        w = max(num.width, den.width) + 2 * self.frac_padding
        ascent = num.height + self.bar_gap
        descent = den.height + self.bar_gap
        return Box(width=w, ascent=ascent, descent=descent)

    def _layout_power(self, node: Power, fs: float) -> Box:
        base = self.layout(node.base, fs)
        efs = fs * self.sup_scale
        exp = self.layout(node.exp, efs)
        exp_raise = base.ascent * 0.55
        return Box(
            width=base.width + exp.width,
            ascent=max(base.ascent, exp_raise + exp.ascent),
            descent=base.descent,
        )

    def _layout_function(self, node: Function, fs: float) -> Box:
        name = node.name
        if name == "root" and len(node.args) == 2:
            return self._layout_root(node, fs)
        if name == "sqrt" and len(node.args) == 1:
            return self._layout_sqrt(node, fs)
        if name == "log" and len(node.args) == 2:
            return self._layout_log_base(node, fs)
        if name == "log2" and len(node.args) == 1:
            return self._layout_log_base(
                Function("log", [node.args[0], Number("2")]), fs
            )
        # default: name(a, b, ...)
        nm = self._text_box(name, fs)
        lp = self._text_box("(", fs)
        rp = self._text_box(")", fs)
        cm = self._text_box(",", fs)
        args = [self.layout(a, fs) for a in node.args]

        w = nm.width + lp.width + rp.width
        if args:
            w += sum(a.width for a in args) + cm.width * (len(args) - 1)
        ascent = max([nm.ascent, lp.ascent, rp.ascent] + [a.ascent for a in args])
        descent = max([nm.descent, lp.descent, rp.descent] + [a.descent for a in args])
        return Box(width=w, ascent=ascent, descent=descent)

    def _layout_root(self, node: Function, fs: float) -> Box:
        arg = self.layout(node.args[0], fs)
        dfs = fs * 0.55
        deg = self.layout(node.args[1], dfs)
        rad = self._text_box("√", fs)
        bar_top = arg.ascent + self.bar_gap + self.bar_thickness
        total_w = deg.width + dp(1) + rad.width + arg.width
        total_ascent = max(bar_top, deg.height + arg.ascent * 0.55)
        return Box(width=total_w, ascent=total_ascent, descent=arg.descent)

    def _layout_sqrt(self, node: Function, fs: float) -> Box:
        arg = self.layout(node.args[0], fs)
        rad = self._text_box("√", fs)
        bar_top = arg.ascent + self.bar_gap + self.bar_thickness
        return Box(
            width=rad.width + arg.width,
            ascent=bar_top,
            descent=arg.descent,
        )

    def _layout_log_base(self, node: Function, fs: float) -> Box:
        arg = self.layout(node.args[0], fs)
        bfs = fs * self.sub_scale
        base = self.layout(node.args[1], bfs)
        log = self._text_box("log", fs)
        lp = self._text_box("(", fs)
        rp = self._text_box(")", fs)
        w = log.width + base.width + lp.width + arg.width + rp.width
        ascent = max(log.ascent, arg.ascent, lp.ascent, rp.ascent)
        descent = max(log.descent, arg.descent, base.height)
        return Box(width=w, ascent=ascent, descent=descent)

    def _layout_limit(self, node: Limit, fs: float) -> Box:
        lim = self._text_box("lim", fs)
        sfs = fs * 0.55
        var = self._text_box(node.var.name, sfs)
        arr = self._text_box("→", sfs)
        tgt = self.layout(node.target, sfs)
        sub_w = var.width + arr.width + tgt.width
        sub_h = max(var.height, arr.height, tgt.height)
        expr = self.layout(node.expr, fs)
        w = max(lim.width, sub_w) + dp(2) + expr.width
        ascent = max(lim.ascent, expr.ascent)
        descent = max(lim.descent, sub_h + dp(1), expr.descent)
        return Box(width=w, ascent=ascent, descent=descent)

    def _layout_derivative(self, node: Derivative, fs: float) -> Box:
        d = self._text_box("d/d" + node.var.name, fs)
        expr = self.layout(node.expr, fs)
        return Box(
            width=d.width + dp(2) + expr.width,
            ascent=max(d.ascent, expr.ascent),
            descent=max(d.descent, expr.descent),
        )

    def _layout_integral(self, node: Integral, fs: float) -> Box:
        sym = self._text_box("∫", fs * 1.5)
        lfs = fs * 0.5
        lo = self.layout(node.lower, lfs)
        hi = self.layout(node.upper, lfs)
        expr = self.layout(node.expr, fs)
        lim_w = max(lo.width, hi.width)
        w = lim_w + sym.width + dp(2) + expr.width
        ascent = max(sym.ascent, hi.height + sym.ascent * 0.3, expr.ascent)
        descent = max(sym.descent, lo.height, expr.descent)
        return Box(width=w, ascent=ascent, descent=descent)

    # ── emit ────────────────────────────────────────────────
    def render(self, node: Node) -> tuple[list, float, float]:
        """Generuje instrukcje + zwraca (width, height) contentu.

        Instrukcje:
            ("label", text, x, baseline_y, font_size)
            ("line", x1, y1, x2, y2, thickness)
        Wszystkie w lokalnych koordynatach contentu, origin = bottom-left.
        """
        instr: list = []
        box = self.layout(node)
        self._emit(node, 0.0, 0.0, self.font_size, instr)
        return instr, box.width, box.height

    def _emit(self, node: Node, x: float, y: float, fs: float, instr: list):
        if isinstance(node, Number):
            self._emit_text(node.text, x, y, fs, instr)
            return
        if isinstance(node, Variable):
            t = "π" if node.name == "pi" else node.name
            self._emit_text(t, x, y, fs, instr)
            return
        if isinstance(node, BinaryOp):
            if node.op == "/":
                self._emit_fraction(node, x, y, fs, instr)
            else:
                self._emit_binary(node, x, y, fs, instr)
            return
        if isinstance(node, UnaryOp):
            total = self.layout(node, fs)
            base_y = y + total.descent
            op = self._text_box(node.op, fs)
            inner = self.layout(node.operand, fs)
            self._emit_text(node.op, x, base_y - op.descent, fs, instr)
            self._emit(node.operand, x + op.width, base_y - inner.descent, fs, instr)
            return
        if isinstance(node, Power):
            self._emit_power(node, x, y, fs, instr)
            return
        if isinstance(node, Function):
            self._emit_function(node, x, y, fs, instr)
            return
        if isinstance(node, Limit):
            self._emit_limit(node, x, y, fs, instr)
            return
        if isinstance(node, Derivative):
            self._emit_derivative(node, x, y, fs, instr)
            return
        if isinstance(node, Integral):
            self._emit_integral(node, x, y, fs, instr)
            return

    def _emit_text(self, text: str, x: float, y_bottom: float, fs: float, instr: list):
        """(x, y_bottom) = lewy dolny róg boxa tekstu."""
        if not text:
            return
        w, h = self._measure_text(text, fs)
        descent = h * 0.25
        baseline_y = y_bottom + descent
        instr.append(("label", text, x, baseline_y, fs))

    def _emit_binary(self, node: BinaryOp, x: float, y: float, fs: float, instr: list):
        total = self.layout(node, fs)
        base_y = y + total.descent
        l = self.layout(node.left, fs)
        op = self._text_box(node.op, fs)
        r = self.layout(node.right, fs)
        self._emit(node.left, x, base_y - l.descent, fs, instr)
        self._emit_text(node.op, x + l.width, base_y - op.descent, fs, instr)
        self._emit(node.right, x + l.width + op.width, base_y - r.descent, fs, instr)

    def _emit_fraction(self, node: BinaryOp, x: float, y: float, fs: float, instr: list):
        ffs = fs * self.frac_scale
        num = self.layout(node.left, ffs)
        den = self.layout(node.right, ffs)
        total = self.layout(node, fs)
        bar_y = y + total.descent
        bar_x1 = x
        bar_x2 = x + total.width

        num_x = x + (total.width - num.width) / 2
        self._emit(node.left, num_x, bar_y + self.bar_gap, ffs, instr)
        instr.append(("line", bar_x1, bar_y, bar_x2, bar_y, self.bar_thickness))
        den_x = x + (total.width - den.width) / 2
        self._emit(node.right, den_x, bar_y - self.bar_gap - den.height, ffs, instr)

    def _emit_power(self, node: Power, x: float, y: float, fs: float, instr: list):
        base = self.layout(node.base, fs)
        efs = fs * self.sup_scale
        exp = self.layout(node.exp, efs)
        total = self.layout(node, fs)
        base_y = y + total.descent
        self._emit(node.base, x, base_y - base.descent, fs, instr)
        exp_y = base_y + base.ascent * 0.55 - exp.descent
        self._emit(node.exp, x + base.width, exp_y, efs, instr)

    def _emit_function(self, node: Function, x: float, y: float, fs: float, instr: list):
        name = node.name
        if name == "root" and len(node.args) == 2:
            self._emit_root(node, x, y, fs, instr)
            return
        if name == "sqrt" and len(node.args) == 1:
            self._emit_sqrt(node, x, y, fs, instr)
            return
        if name == "log" and len(node.args) == 2:
            self._emit_log_base(node, x, y, fs, instr)
            return
        if name == "log2" and len(node.args) == 1:
            self._emit_log_base(
                Function("log", [node.args[0], Number("2")]), x, y, fs, instr
            )
            return

        total = self.layout(node, fs)
        base_y = y + total.descent
        nm = self._text_box(name, fs)
        lp = self._text_box("(", fs)
        rp = self._text_box(")", fs)
        cm = self._text_box(",", fs)

        cx = x
        self._emit_text(name, cx, base_y - nm.descent, fs, instr)
        cx += nm.width
        self._emit_text("(", cx, base_y - lp.descent, fs, instr)
        cx += lp.width
        for i, a in enumerate(node.args):
            ab = self.layout(a, fs)
            self._emit(a, cx, base_y - ab.descent, fs, instr)
            cx += ab.width
            if i < len(node.args) - 1:
                self._emit_text(",", cx, base_y - cm.descent, fs, instr)
                cx += cm.width
        self._emit_text(")", cx, base_y - rp.descent, fs, instr)

    def _emit_root(self, node: Function, x: float, y: float, fs: float, instr: list):
        arg = self.layout(node.args[0], fs)
        dfs = fs * 0.55
        deg = self.layout(node.args[1], dfs)
        rad = self._text_box("√", fs)
        total = self.layout(node, fs)
        base_y = y + total.descent

        rad_x = x + deg.width + dp(1)
        self._emit_text("√", rad_x, base_y - rad.descent, fs, instr)

        # deg above-left
        deg_y = base_y + arg.ascent * 0.55
        self._emit(node.args[1], x, deg_y, dfs, instr)

        # arg at baseline
        arg_x = rad_x + rad.width
        self._emit(node.args[0], arg_x, base_y - arg.descent, fs, instr)

        # bar above arg
        bar_x1 = rad_x + rad.width - dp(1)
        bar_x2 = arg_x + arg.width + dp(1)
        bar_y = base_y + arg.ascent + self.bar_gap
        instr.append(("line", bar_x1, bar_y, bar_x2, bar_y, self.bar_thickness))

    def _emit_sqrt(self, node: Function, x: float, y: float, fs: float, instr: list):
        arg = self.layout(node.args[0], fs)
        rad = self._text_box("√", fs)
        total = self.layout(node, fs)
        base_y = y + total.descent
        self._emit_text("√", x, base_y - rad.descent, fs, instr)
        arg_x = x + rad.width
        self._emit(node.args[0], arg_x, base_y - arg.descent, fs, instr)
        bar_x1 = x + rad.width - dp(1)
        bar_x2 = arg_x + arg.width + dp(1)
        bar_y = base_y + arg.ascent + self.bar_gap
        instr.append(("line", bar_x1, bar_y, bar_x2, bar_y, self.bar_thickness))

    def _emit_log_base(self, node: Function, x: float, y: float, fs: float, instr: list):
        arg = self.layout(node.args[0], fs)
        bfs = fs * self.sub_scale
        base = self.layout(node.args[1], bfs)
        log = self._text_box("log", fs)
        lp = self._text_box("(", fs)
        rp = self._text_box(")", fs)
        total = self.layout(node, fs)
        base_y = y + total.descent

        self._emit_text("log", x, base_y - log.descent, fs, instr)
        # base as subscript
        sub_y = base_y - bfs * 0.6
        self._emit(node.args[1], x + log.width, sub_y, bfs, instr)
        cx = x + log.width + base.width
        self._emit_text("(", cx, base_y - lp.descent, fs, instr)
        cx += lp.width
        self._emit(node.args[0], cx, base_y - arg.descent, fs, instr)
        cx += arg.width
        self._emit_text(")", cx, base_y - rp.descent, fs, instr)

    def _emit_limit(self, node: Limit, x: float, y: float, fs: float, instr: list):
        lim = self._text_box("lim", fs)
        sfs = fs * 0.55
        var = self._text_box(node.var.name, sfs)
        arr = self._text_box("→", sfs)
        tgt = self.layout(node.target, sfs)
        total = self.layout(node, fs)
        base_y = y + total.descent

        self._emit_text("lim", x, base_y - lim.descent, fs, instr)
        sub_x = x
        sub_y = base_y - lim.height - dp(2)
        self._emit_text(node.var.name, sub_x, sub_y - var.descent, sfs, instr)
        sub_x += var.width
        self._emit_text("→", sub_x, sub_y - arr.descent, sfs, instr)
        sub_x += arr.width
        self._emit(node.target, sub_x, sub_y - tgt.descent, sfs, instr)

        sub_w = var.width + arr.width + tgt.width
        expr = self.layout(node.expr, fs)
        expr_x = x + max(lim.width, sub_w) + dp(2)
        self._emit(node.expr, expr_x, base_y - expr.descent, fs, instr)

    def _emit_derivative(self, node: Derivative, x: float, y: float, fs: float, instr: list):
        total = self.layout(node, fs)
        base_y = y + total.descent
        d = "d/d" + node.var.name
        db = self._text_box(d, fs)
        self._emit_text(d, x, base_y - db.descent, fs, instr)
        expr = self.layout(node.expr, fs)
        self._emit(node.expr, x + db.width + dp(2), base_y - expr.descent, fs, instr)

    def _emit_integral(self, node: Integral, x: float, y: float, fs: float, instr: list):
        total = self.layout(node, fs)
        base_y = y + total.descent
        ifs = fs * 1.5
        sym = self._text_box("∫", ifs)
        lfs = fs * 0.5
        lo = self.layout(node.lower, lfs)
        hi = self.layout(node.upper, lfs)
        lim_w = max(lo.width, hi.width)

        self._emit(node.lower, x, base_y - sym.ascent * 0.7, lfs, instr)
        self._emit(node.upper, x, base_y + sym.ascent * 0.5, lfs, instr)

        sym_x = x + lim_w
        self._emit_text("∫", sym_x, base_y - sym.descent, ifs, instr)

        expr = self.layout(node.expr, fs)
        expr_x = sym_x + sym.width + dp(2)
        self._emit(node.expr, expr_x, base_y - expr.descent, fs, instr)


# ─────────────────────────────────────────────────────────────
# WIDGET
# ─────────────────────────────────────────────────────────────
class ExpressionView(Widget):
    """Wyświetla AST. Własny canvas, brak TextInput.

    Publiczne API (kompatybilne z tym, czego używa UI.py):
        .text (str)           - źródło prawdy (string)
        .cursor_index (int)   - pozycja kursora w stringu
        .set_cursor(i)        - ustaw kursor
        .focus                - ignorowane (dla kompatybilności)
    """

    def __init__(self, text: str = "", font_size: float = dp(28), **kwargs):
        super().__init__(**kwargs)
        self._text = text
        self._cursor_index = len(text)
        self._show_cursor = True
        self.font_size = font_size
        self.renderer = ExpressionRenderer(font_size=font_size)
        self._instructions: list = []
        self._content_w = 0.0
        self._content_h = 0.0
        self._cursor_x_local = 0.0
        self.bind(pos=self._redraw, size=self._redraw)
        self._rebuild()

    # ── API ─────────────────────────────────────────────────
    @property
    def text(self) -> str:
        return self._text

    @text.setter
    def text(self, value: str):
        self._text = value or ""
        self._cursor_index = min(self._cursor_index, len(self._text))
        self._rebuild()

    @property
    def cursor_index(self) -> int:
        return self._cursor_index

    def set_cursor(self, index: int):
        self._cursor_index = max(0, min(index, len(self._text)))
        self._update_cursor_x()
        self._redraw()

    def set_focus(self, _value: bool):
        # kompatybilność z UI (TextInput.focus = True)
        pass

    def get_cursor_from_index(self, index: int):
        # kompatybilność z UI (display.get_cursor_from_index(i))
        return ("cursor", index)

    # ── rebuild ─────────────────────────────────────────────
    def _rebuild(self):
        if not self._text.strip():
            self._instructions = []
            self._content_w = 0.0
            self._content_h = 0.0
            self._cursor_x_local = 0.0
            self._redraw()
            return
        try:
            ast = parse(self._text)
        except Exception:
            # nie parsuje się — spróbuj z domkniętymi parenami (do podglądu)
            try:
                ast = parse(self._balance_parens(self._text))
            except Exception:
                self._instructions = []
                self._content_w = 0.0
                self._content_h = 0.0
                self._redraw()
                return
        instr, w, h = self.renderer.render(ast)
        self._instructions = instr
        self._content_w = w
        self._content_h = h
        self._update_cursor_x()
        self._redraw()

    def _balance_parens(self, s: str) -> str:
        opens = s.count("(")
        closes = s.count(")")
        if opens > closes:
            return s + ")" * (opens - closes)
        return s

    def _update_cursor_x(self):
        if self._cursor_index <= 0:
            self._cursor_x_local = 0.0
            return
        if self._cursor_index >= len(self._text):
            self._cursor_x_local = self._content_w
            return
        prefix = self._text[:self._cursor_index]
        prefix = self._balance_parens(prefix)
        try:
            ast = parse(prefix)
            box = self.renderer.layout(ast)
            self._cursor_x_local = box.width
        except Exception:
            self._cursor_x_local = self._content_w

    # ── redraw ──────────────────────────────────────────────
    def _redraw(self, *_):
        self.canvas.after.clear()
        if not self._instructions:
            return

        padding = dp(12)
        base_x = self.right - self._content_w - padding
        base_y = self.y + (self.height - self._content_h) / 2

        with self.canvas.after:
            # linie (kreski ułamków/pierwiastków)
            for ins in self._instructions:
                if ins[0] == "line":
                    _, x1, y1, x2, y2, thick = ins
                    Color(1, 1, 1, 1)
                    Line(
                        points=[base_x + x1, base_y + y1, base_x + x2, base_y + y2],
                        width=thick,
                        cap="round",
                    )

            # tekst
            for ins in self._instructions:
                if ins[0] == "label":
                    _, text, x, baseline_y, fs = ins
                    if not text:
                        continue
                    core = CoreLabel(text=text, font_size=fs, color=(1, 1, 1, 1))
                    core.refresh()
                    tex = core.texture
                    if tex is None:
                        continue
                    w, h = tex.size
                    descent = h * 0.25
                    draw_x = base_x + x
                    draw_y = base_y + baseline_y - descent
                    Color(1, 1, 1, 1)
                    Rectangle(texture=tex, pos=(draw_x, draw_y), size=tex.size)

            # kursor
            if self._show_cursor:
                cx = base_x + self._cursor_x_local
                Color(1, 1, 1, 1)
                Line(
                    points=[cx, base_y, cx, base_y + self._content_h],
                    width=dp(2),
                    cap="round",
                )