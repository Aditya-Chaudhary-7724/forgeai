import pytest

from forgeai.tools.base import ToolError
from forgeai.tools.calculator import safe_eval


@pytest.mark.parametrize("expr,expected", [
    ("2 + 3 * 4", 14), ("(2 + 3) * 4", 20), ("10 / 4", 2.5), ("2 ** 10", 1024), ("-5 + 2", -3),
    ("1,200 * 3", 3600), ("$420.50 * 2", 841), ("round(10 / 3, 2)", 3.33), ("max(3, 7, 5)", 7),
    ("200 * 15%", 30), ("12 × 3", 36), ("2^3", 8), ("sqrt(16)", 4),
])
def test_valid_expressions(expr: str, expected: float) -> None:
    assert safe_eval(expr) == expected


@pytest.mark.parametrize("expr", [
    "__import__('os').system('ls')",
    "open('/etc/passwd').read()",
    "().__class__.__bases__[0]",
    "[x for x in range(10)]",
    "lambda: 1",
    "a + 1",
    "'abc' * 3",
    "eval('1+1')",
    "9 ** 9 ** 9",
    "10 ** 1000",
    "1 / 0",
    "1" * 300,
    "",
    "True + 1",
])
def test_rejects_unsafe_or_invalid(expr: str) -> None:
    with pytest.raises(ToolError):
        safe_eval(expr)


def test_calculator_never_uses_eval() -> None:
    import ast
    import inspect

    from forgeai.tools import calculator

    tree = ast.parse(inspect.getsource(calculator))
    called = {n.func.id for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
    assert not called & {"eval", "exec", "compile", "__import__"}
