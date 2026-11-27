"""Safe arithmetic via AST whitelisting. Never uses eval()."""

from __future__ import annotations

import ast
import math
import operator
import re
from typing import Any

from forgeai.tools.base import Tool, ToolContext, ToolError

_BIN = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
        ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod, ast.Pow: operator.pow}
_UNARY = {ast.UAdd: operator.pos, ast.USub: operator.neg}
_FUNCS = {"round": round, "min": min, "max": max, "abs": abs, "sqrt": math.sqrt, "ceil": math.ceil,
          "floor": math.floor}
_CONSTS = {"pi": math.pi, "e": math.e}
MAX_EXPR_LEN = 200
MAX_ABS = 1e15


def _prep(expr: str) -> str:
    e = expr.strip()
    e = e.replace("×", "*").replace("÷", "/").replace("^", "**").replace("−", "-")
    e = re.sub(r"(?<=\d),(?=\d{3}\b)", "", e)  # 1,200 -> 1200
    e = re.sub(r"[$€£₹]", "", e)
    e = re.sub(r"(\d+(?:\.\d+)?)\s*%", r"(\1/100)", e)  # 15% -> (15/100)
    return e


def safe_eval(expr: str) -> float | int:
    if not isinstance(expr, str) or not expr.strip():
        raise ToolError("expression must be a non-empty string")
    if len(expr) > MAX_EXPR_LEN:
        raise ToolError(f"expression too long (max {MAX_EXPR_LEN} chars)")
    try:
        tree = ast.parse(_prep(expr), mode="eval")
    except SyntaxError as exc:
        raise ToolError(f"invalid expression: {exc.msg}") from exc

    def ev(node: ast.AST) -> Any:
        if isinstance(node, ast.Expression):
            return ev(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
            return node.value
        if isinstance(node, ast.BinOp) and type(node.op) in _BIN:
            left, right = ev(node.left), ev(node.right)
            if isinstance(node.op, ast.Pow) and (abs(right) > 100 or abs(left) > 1e6):
                raise ToolError("exponent too large")
            try:
                val = _BIN[type(node.op)](left, right)
            except ZeroDivisionError as exc:
                raise ToolError("division by zero") from exc
            if isinstance(val, complex) or abs(val) > MAX_ABS:
                raise ToolError("result out of range")
            return val
        if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY:
            return _UNARY[type(node.op)](ev(node.operand))
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _FUNCS:
            if node.keywords or len(node.args) > 5:
                raise ToolError("unsupported function call")
            try:
                return _FUNCS[node.func.id](*[ev(a) for a in node.args])
            except (ValueError, TypeError) as exc:
                raise ToolError(f"bad function arguments: {exc}") from exc
        if isinstance(node, ast.Name) and node.id in _CONSTS:
            return _CONSTS[node.id]
        raise ToolError(f"disallowed syntax: {type(node).__name__}")

    result = ev(tree)
    if isinstance(result, float):
        result = round(result, 6)
        if result.is_integer():
            result = int(result)
    return result


def _run(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
    expr = args["expression"]
    return {"expression": expr, "result": safe_eval(expr)}


TOOL = Tool(
    name="calculator",
    description="Evaluate an arithmetic expression exactly (+ - * / // % ** and round/min/max/abs/sqrt). "
                "Use it for any multiplication, sum, discount or percentage instead of mental math.",
    args_schema={"type": "object", "properties": {"expression": {"type": "string"}},
                 "required": ["expression"], "additionalProperties": False},
    capability_tags=("numeric_calculation",),
    fn=_run,
    example_args={"expression": "12 * 45.5 * (1 - 0.05)"},
)
