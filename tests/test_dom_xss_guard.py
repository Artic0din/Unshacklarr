"""Enforce the DOM XSS invariant in README.md and SOURCERY.md across unshacklarr/static/js/*.js.

Every dynamic string from the server, Sonarr, a service, or the user must be rendered via DOM nodes and
textContent; innerHTML and insertAdjacentHTML are reserved for static icon markup written in code.
"""

from pathlib import Path
import re

ROOT = Path(__file__).resolve().parent.parent
JS_DIR = ROOT / "unshacklarr" / "static" / "js"

FORBIDDEN_SINKS = re.compile(r"\b(?:outerHTML|document\.write\s*\(|eval\s*\(|new\s+Function\s*\()")
CONST_IDENT = r"[A-Z][A-Z0-9_]*"
CONST_EXPR = re.compile(
    rf"^(?:{CONST_IDENT}(?:\.[A-Za-z0-9_$]+|\[[^\]]+\])?)"
    rf"(?:\s*\|\|\s*{CONST_IDENT}(?:\.[A-Za-z0-9_$]+|\[[^\]]+\])?)*$"
)
CONST_TERNARY = re.compile(rf"^[^?]+\?\s*{CONST_IDENT}\s*:\s*{CONST_IDENT}$")

# Icon-only helper parameters audited in unshacklarr/static/js/.
AUDITED_HELPER_INTERPOLATIONS = {
    ("activity.js", "svg"),
    ("activity.js", "icon"),
    ("activity.js", "a.icon"),
    ("core.js", "className"),
    ("quality.js", "path"),
}
AUDITED_HELPER_EXPRESSIONS = {
    ("activity.js", "path"),
    ("cookies-cdm.js", "svg"),
    ("settings-options.js", "label"),
}

HTML_WRITE = re.compile(
    r"""(?:\binnerHTML\s*(?:=|:)|\binsertAdjacentHTML\s*\(\s*["'][^"']+["']\s*,)\s*"""
    r"""(?P<expr>`(?:\\.|[^`])*`|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|[^;,\n})]+)""",
    re.DOTALL,
)
TEMPLATE_HOLE = re.compile(r"\$\{([^}]+)\}")


def _strip_js_comments(source: str) -> str:
    """Replace // and /* */ comments with spaces (keeping newlines) without touching strings."""
    out: list[str] = []
    i, n = 0, len(source)
    while i < n:
        ch = source[i]
        if ch in ("'", '"', "`"):
            quote = ch
            out.append(ch)
            i += 1
            while i < n:
                c = source[i]
                out.append(c)
                i += 1
                if c == "\\" and i < n:
                    out.append(source[i])
                    i += 1
                elif c == quote:
                    break
        elif ch == "/" and i + 1 < n and source[i + 1] == "/":
            while i < n and source[i] != "\n":
                out.append(" ")
                i += 1
        elif ch == "/" and i + 1 < n and source[i + 1] == "*":
            out.append("  ")
            i += 2
            while i + 1 < n and not (source[i] == "*" and source[i + 1] == "/"):
                out.append("\n" if source[i] == "\n" else " ")
                i += 1
            if i + 1 < n:
                out.append("  ")
                i += 2
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def _check_markup_expr(filename: str, expr: str) -> str | None:
    expr = expr.strip()
    if (expr.startswith("'") and expr.endswith("'")) or (expr.startswith('"') and expr.endswith('"')):
        return None
    if expr.startswith("`") and expr.endswith("`"):
        bad_holes = []
        for raw_hole in TEMPLATE_HOLE.findall(expr[1:-1]):
            hole = raw_hole.strip()
            if CONST_EXPR.match(hole) or (filename, hole) in AUDITED_HELPER_INTERPOLATIONS:
                continue
            bad_holes.append(hole)
        if not bad_holes:
            return None
        return f"dynamic template interpolation(s) {bad_holes} in `{expr[:60]}...`"
    if CONST_EXPR.match(expr) or CONST_TERNARY.match(expr) or (filename, expr) in AUDITED_HELPER_EXPRESSIONS:
        return None
    return f"non-constant HTML write `{expr}`"


def test_no_forbidden_dom_or_eval_sinks():
    violations: list[str] = []
    for path in sorted(JS_DIR.glob("*.js")):
        cleaned = _strip_js_comments(path.read_text(encoding="utf8"))
        for match in FORBIDDEN_SINKS.finditer(cleaned):
            lineno = cleaned.count("\n", 0, match.start()) + 1
            violations.append(f"{path.name}:{lineno} `{match.group(0).strip()}`")
    assert not violations, (
        "Avoid outerHTML, document.write, eval, and new Function in browser scripts: " + ", ".join(violations)
    )


def test_innerhtml_and_insertadjacenthtml_are_static_icons_only():
    violations: list[str] = []
    for path in sorted(JS_DIR.glob("*.js")):
        cleaned = _strip_js_comments(path.read_text(encoding="utf8"))
        for match in HTML_WRITE.finditer(cleaned):
            problem = _check_markup_expr(path.name, match.group("expr"))
            if problem:
                lineno = cleaned.count("\n", 0, match.start()) + 1
                violations.append(f"{path.name}:{lineno}: {problem}")
    assert not violations, (
        "Build DOM nodes with el() and textContent instead of passing dynamic data into "
        "innerHTML/insertAdjacentHTML (see README.md#security and SOURCERY.md):\n"
        + "\n".join(violations)
    )
