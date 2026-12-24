"""A calculator (stage 9; ADR 0005 C70), so sums are worked out and not guessed. Reads nothing and changes nothing: one
expression of numbers, operators and a few functions, parsed here and never run as code."""

from __future__ import annotations

import ast
import operator
from decimal import Decimal, DivisionByZero, InvalidOperation, localcontext

MAX_LENGTH = 2000
MAX_POWER = 1000
MAX_DIGITS = 60  # a bigger number than this isn't a family sum

OPERATORS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
             ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod, ast.Pow: operator.pow}


def _round(value, places=Decimal(0)):
    if places != int(places) or not 0 <= places <= 10:
        raise ValueError
    return value.quantize(Decimal(1).scaleb(-int(places)))


FUNCTIONS = {"sum": lambda *a: sum(a, Decimal(0)), "min": lambda *a: min(a), "max": lambda *a: max(a),
             "avg": lambda *a: sum(a, Decimal(0)) / len(a), "count": lambda *a: Decimal(len(a)), "abs": lambda x: abs(x),
             "sqrt": lambda x: x.sqrt(), "round": _round}


def _work(node) -> Decimal:
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        return Decimal(str(node.value))
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        value = _work(node.operand)
        return -value if isinstance(node.op, ast.USub) else value
    if isinstance(node, ast.BinOp) and type(node.op) in OPERATORS:
        left, right = _work(node.left), _work(node.right)
        if isinstance(node.op, ast.Pow) and abs(right) > MAX_POWER:
            raise ValueError
        return _small(OPERATORS[type(node.op)](left, right))
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in FUNCTIONS and node.args \
            and not node.keywords:
        return _small(FUNCTIONS[node.func.id](*(_work(a) for a in node.args)))
    raise ValueError


def _small(value: Decimal) -> Decimal:
    if not value.is_finite() or (value and value.adjusted() > MAX_DIGITS):
        raise ValueError
    return value


def work_out(expression: str) -> Decimal:
    """Raises ValueError with nothing in it when it can't be worked out."""
    text = str(expression or "").replace("×", "*").replace("÷", "/").replace("^", "**")
    if not text.strip() or len(text) > MAX_LENGTH:
        raise ValueError
    try:
        with localcontext() as c:
            c.prec = 40
            return _work(ast.parse(text.strip(), mode="eval").body)
    except (SyntaxError, InvalidOperation, DivisionByZero, ArithmeticError, TypeError, RecursionError, MemoryError) as e:
        raise ValueError from e


def calculate(ctx, expression: str) -> str:
    """Work out a sum exactly. Use it for any arithmetic beyond the very simplest, and one call per figure needed.

    Args:
        expression: Numbers without thousands separators, + - * / // % **, brackets, and sum, avg, min, max, count,
            round(x, places), abs, sqrt. For example "sum(1200, 850.50, 99) * 1.15".
    """
    ctx.deps.tool_calls += 1
    try:
        value = work_out(expression)
    except ValueError:
        return "<data tool=\"calculate\"><empty>That couldn't be worked out. Write it as one plain expression.</empty></data>"
    shown = format(value.normalize() if value == value.to_integral_value() else round(value, 10).normalize(), ",f")
    return f"<data tool=\"calculate\"><result>{shown}</result></data>"
