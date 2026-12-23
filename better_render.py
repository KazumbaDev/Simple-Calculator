from expression_parser import parse
from expression_renderer import ExpressionRenderer

r = ExpressionRenderer(font_size=28)

for s in [
    "1+2*3",
    "root(64, 2)",
    "sqrt(2)",
    "x**2 + 2*x + 1",
    "log(8, 2)",
    "log2(64)",
    "(1+2)/3",
    "limit(sin(x)/x, x, 0)",
    "diff(x**2, x)",
    "integrate(x**2, x, 0, 1)",
]:
    ast = parse(s)
    instr, w, h = r.render(ast)
    labels = [i for i in instr if i[0] == "label"]
    lines = [i for i in instr if i[0] == "line"]
    print(f"{s!r:35} -> {len(labels):2} labels, {len(lines):1} lines, "
          f"size=({w:.1f}, {h:.1f})")
    for ins in labels:
        print(f"    text={ins[1]!r:6} x={ins[2]:6.1f} baseline={ins[3]:6.1f} fs={ins[4]:.1f}")
    for ins in lines:
        print(f"    line ({ins[1]:.1f}, {ins[2]:.1f}) -> ({ins[3]:.1f}, {ins[4]:.1f}) thick={ins[5]:.1f}")