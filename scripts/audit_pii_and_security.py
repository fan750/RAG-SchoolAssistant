#!/usr/bin/env python3
"""Static security, PII, and desktop/frontend hygiene auditor for the Tongji Campus Assistant repo.

Scans `backend/app/`, `frontend/src/`, `desktop/`, and `docs/` using Python stdlib only.
Exits 0 when zero violations are found and 1 when one or more violations exist.
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

ROOT_DEFAULT = Path(__file__).resolve().parent.parent

IGNORED_DIR_NAMES = frozenset(
    {"__pycache__", ".venv", "node_modules", "dist", ".git", "target", "build"}
)
TEXT_SUFFIXES = frozenset(
    {".py", ".ts", ".tsx", ".vue", ".js", ".jsx", ".md", ".json", ".css", ".html", ".yml", ".yaml"}
)
FRONTEND_CODE_SUFFIXES = frozenset({".ts", ".tsx", ".vue", ".js", ".jsx"})
DESKTOP_SUFFIXES = frozenset({".swift", ".rs", ".json", ".sh", ".md"})

# Explicit local-loopback default allowed by DES-11 (backend/app/external_gateways/llm_client.py).
ALLOWED_LOCAL_API_KEY_FILE = Path("backend/app/external_gateways/llm_client.py")
ALLOWED_LOCAL_API_KEY_VALUE = "magpie-skill"

# Allowed variable names that define forbidden/whitelisted CLI flags rather than invoking them.
FLAG_POLICY_VAR_NAMES = frozenset({"_FORBIDDEN_FLAGS", "FORBIDDEN_FLAGS"})
MUTATING_TONGJI_FLAGS = ("--submit", "--apply", "--reserve", "--withdraw", "--renew")
MUTATING_FLAG_RE = re.compile(r"(?<![A-Za-z0-9-])--(submit|apply|reserve|withdraw|renew)\b")

# Secret / credential patterns.
SK_KEY_RE = re.compile(r"(?<![A-Za-z0-9_-])sk-(?:proj-|ant-)?[A-Za-z0-9_-]{8,}\b")
GHP_KEY_RE = re.compile(r"(?<![A-Za-z0-9_])gh[pousr]_[A-Za-z0-9]{10,}\b")
JSESSIONID_RE = re.compile(r"JSESSIONID\s*=\s*([^\s\"'`,;<>]+)")
COOKIE_HEADER_RE = re.compile(r"(?<![A-Za-z0-9_-])Cookie:\s*([^\s\r\n\"'`]+)")
BEARER_TOKEN_RE = re.compile(r"\bBearer\s+([A-Za-z0-9._~+/=-]{8,})")
HARDCODED_CREDENTIAL_RE = re.compile(
    r"(?i)\b(?:student_?pwd|tongji_?password|campus_?password|iam_?password|api_?secret)"
    r"\s*[:=]\s*[\"']?([^\s\"'`,;]{3,})"
)

# Raw PII patterns (Chinese 11-digit mobile, 18-digit resident ID card, unmasked email).
CN_PHONE_RE = re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")
CN_ID_CARD_RE = re.compile(
    r"(?<!\d)[1-9]\d{5}(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{3}[\dXx](?!\d)"
)
EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@([A-Za-z0-9.-]+\.[A-Za-z]{2,})\b")
SYNTHETIC_EMAIL_DOMAINS = frozenset({"example.com", "example.org", "example.net", "test.local"})

# Frontend hygiene & unsafe JS execution patterns.
TS_ANY_RE = re.compile(r"(?::\s*any\b|\bas\s+any\b)")
CONSOLE_LOG_RE = re.compile(r"\bconsole\.log\s*\(")
JS_UNSAFE_EXEC_RE = re.compile(r"(?:\beval\s*\(|\bnew\s+Function\s*\()")
JS_BLOCK_COMMENT_RE = re.compile(r"/\*.*?\*/", re.DOTALL)
HTML_COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)

# Desktop (Swift / Rust / Shell) unsafe shell execution & interpolation patterns.
SWIFT_C_SHELL_CALL_RE = re.compile(r"(?:Darwin\.)?(?<![.\w])(?:system|popen)\s*\(")
SWIFT_SHELL_FLAG_INTERP_RE = re.compile(r"""["']-c["']\s*,\s*["'][^"']*\\\(""")
RUST_LIBC_SYSTEM_RE = re.compile(r"\blibc::system\s*\(")
RUST_SHELL_CMD_RE = re.compile(
    r"""Command::new\s*\(\s*["'](?:/bin/)?(?:sh|bash|zsh|cmd(?:\.exe)?)["']\s*\)"""
)
RUST_FORMAT_INTERP_RE = re.compile(r"\bformat!\s*\(")
SHELL_EVAL_RE = re.compile(r"(?:^|[;&|]\s*)eval\s+")
SHELL_DASH_C_INTERP_RE = re.compile(r"""\b(?:sh|bash|zsh)\s+-c\s+"[^"]*\$""")
SHELL_CURL_PIPE_RE = re.compile(r"\b(?:curl|wget)\b[^|\n]*\|\s*(?:sh|bash|zsh)\b")


@dataclass(frozen=True)
class Violation:
    rule: str
    path: str
    line: int
    message: str
    snippet: str


def _iter_files(base_dir: Path, suffixes: frozenset[str]) -> list[Path]:
    if not base_dir.exists():
        return []
    found: list[Path] = []
    for path in sorted(base_dir.rglob("*")):
        if any(part in IGNORED_DIR_NAMES for part in path.parts):
            continue
        if path.is_file() and path.suffix.lower() in suffixes:
            found.append(path)
    return found


def _is_placeholder_secret(value: str) -> bool:
    cleaned = value.strip().strip("\"'")
    lowered = cleaned.lower()
    if not cleaned:
        return True
    if cleaned.startswith(("${", "{", "<", "[REDACTED")):
        return True
    return lowered in {"redacted", "[redacted]", "your-token-here", "placeholder", "changeme"}


def _mask_snippet(line_text: str, limit: int = 120) -> str:
    compact = " ".join(line_text.strip().split())
    if len(compact) <= limit:
        return compact
    return compact[: limit - 3] + "..."


def _check_secrets(rel_path: Path, lines: list[str]) -> list[Violation]:
    violations: list[Violation] = []
    is_llm_client = rel_path == ALLOWED_LOCAL_API_KEY_FILE
    rel_str = rel_path.as_posix()

    for lineno, line in enumerate(lines, start=1):
        if SK_KEY_RE.search(line):
            violations.append(
                Violation(
                    rule="hardcoded_secret",
                    path=rel_str,
                    line=lineno,
                    message="Detected hardcoded sk-* API key token",
                    snippet=_mask_snippet(line),
                )
            )
        if GHP_KEY_RE.search(line):
            violations.append(
                Violation(
                    rule="hardcoded_secret",
                    path=rel_str,
                    line=lineno,
                    message="Detected hardcoded GitHub personal access token",
                    snippet=_mask_snippet(line),
                )
            )
        for match in JSESSIONID_RE.finditer(line):
            if not _is_placeholder_secret(match.group(1)):
                violations.append(
                    Violation(
                        rule="hardcoded_cookie",
                        path=rel_str,
                        line=lineno,
                        message="Detected raw JSESSIONID cookie value",
                        snippet=_mask_snippet(line),
                    )
                )
        for match in COOKIE_HEADER_RE.finditer(line):
            if not _is_placeholder_secret(match.group(1)):
                violations.append(
                    Violation(
                        rule="hardcoded_cookie",
                        path=rel_str,
                        line=lineno,
                        message="Detected hardcoded Cookie header value",
                        snippet=_mask_snippet(line),
                    )
                )
        for match in BEARER_TOKEN_RE.finditer(line):
            token = match.group(1)
            if _is_placeholder_secret(token):
                continue
            if is_llm_client and token == ALLOWED_LOCAL_API_KEY_VALUE:
                continue
            violations.append(
                Violation(
                    rule="hardcoded_bearer",
                    path=rel_str,
                    line=lineno,
                    message="Detected hardcoded Bearer token outside local loopback default",
                    snippet=_mask_snippet(line),
                )
            )
        for match in HARDCODED_CREDENTIAL_RE.finditer(line):
            if not _is_placeholder_secret(match.group(1)):
                violations.append(
                    Violation(
                        rule="hardcoded_credential",
                        path=rel_str,
                        line=lineno,
                        message="Detected hardcoded password or secret credential",
                        snippet=_mask_snippet(line),
                    )
                )
    return violations


def _check_pii(rel_path: Path, lines: list[str]) -> list[Violation]:
    violations: list[Violation] = []
    rel_str = rel_path.as_posix()

    for lineno, line in enumerate(lines, start=1):
        if CN_PHONE_RE.search(line):
            violations.append(
                Violation(
                    rule="raw_pii_phone",
                    path=rel_str,
                    line=lineno,
                    message="Detected raw 11-digit Chinese mobile phone number",
                    snippet=_mask_snippet(line),
                )
            )
        if CN_ID_CARD_RE.search(line):
            violations.append(
                Violation(
                    rule="raw_pii_id_card",
                    path=rel_str,
                    line=lineno,
                    message="Detected raw 18-digit Chinese resident ID card number",
                    snippet=_mask_snippet(line),
                )
            )
        for match in EMAIL_RE.finditer(line):
            domain = match.group(1).lower()
            if domain in SYNTHETIC_EMAIL_DOMAINS:
                continue
            violations.append(
                Violation(
                    rule="raw_pii_email",
                    path=rel_str,
                    line=lineno,
                    message=f"Detected unmasked email address (@{domain})",
                    snippet=_mask_snippet(line),
                )
            )
    return violations


def _collect_docstring_nodes(tree: ast.AST) -> set[int]:
    doc_node_ids: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            if (
                node.body
                and isinstance(node.body[0], ast.Expr)
                and isinstance(node.body[0].value, ast.Constant)
                and isinstance(node.body[0].value.value, str)
            ):
                doc_node_ids.add(id(node.body[0].value))
    return doc_node_ids


def _collect_policy_flag_nodes(tree: ast.AST) -> set[int]:
    allowed_ids: set[int] = set()
    for node in ast.walk(tree):
        target_names: list[str] = []
        value_node: ast.AST | None = None
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    target_names.append(target.id)
            value_node = node.value
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            target_names.append(node.target.id)
            value_node = node.value

        if value_node is not None and any(name in FLAG_POLICY_VAR_NAMES for name in target_names):
            for child in ast.walk(value_node):
                if isinstance(child, ast.Constant) and isinstance(child.value, str):
                    allowed_ids.add(id(child))
    return allowed_ids


def _check_python_ast(rel_path: Path, source: str, lines: list[str]) -> list[Violation]:
    violations: list[Violation] = []
    rel_str = rel_path.as_posix()
    try:
        tree = ast.parse(source, filename=rel_str)
    except SyntaxError as exc:
        violations.append(
            Violation(
                rule="python_syntax_error",
                path=rel_str,
                line=exc.lineno or 1,
                message=f"Failed to parse Python source: {exc.msg}",
                snippet="",
            )
        )
        return violations

    docstring_ids = _collect_docstring_nodes(tree)
    policy_flag_ids = _collect_policy_flag_nodes(tree)

    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            func = node.func
            lineno = getattr(node, "lineno", 1)
            line_text = lines[lineno - 1] if 1 <= lineno <= len(lines) else ""

            if isinstance(func, ast.Name) and func.id in {"eval", "exec"}:
                violations.append(
                    Violation(
                        rule="unsafe_execution",
                        path=rel_str,
                        line=lineno,
                        message=f"Disallowed dynamic execution call: {func.id}()",
                        snippet=_mask_snippet(line_text),
                    )
                )

            if (
                isinstance(func, ast.Attribute)
                and isinstance(func.value, ast.Name)
                and func.value.id == "os"
                and func.attr in {"system", "popen"}
            ):
                violations.append(
                    Violation(
                        rule="unsafe_execution",
                        path=rel_str,
                        line=lineno,
                        message=f"Disallowed shell execution call: os.{func.attr}()",
                        snippet=_mask_snippet(line_text),
                    )
                )

            for kw in node.keywords:
                if (
                    kw.arg == "shell"
                    and isinstance(kw.value, ast.Constant)
                    and kw.value.value is True
                ):
                    violations.append(
                        Violation(
                            rule="unsafe_subprocess",
                            path=rel_str,
                            line=getattr(kw, "lineno", lineno),
                            message="Disallowed subprocess execution with shell=True",
                            snippet=_mask_snippet(line_text),
                        )
                    )

        if (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and id(node) not in docstring_ids
            and id(node) not in policy_flag_ids
        ):
            flag_match = MUTATING_FLAG_RE.search(node.value)
            if flag_match:
                lineno = getattr(node, "lineno", 1)
                line_text = lines[lineno - 1] if 1 <= lineno <= len(lines) else ""
                violations.append(
                    Violation(
                        rule="mutating_tongji_flag",
                        path=rel_str,
                        line=lineno,
                        message=(
                            f"Disallowed mutating tongji CLI flag '{flag_match.group(0)}' "
                            "outside forbidden-flag policy definition"
                        ),
                        snippet=_mask_snippet(line_text),
                    )
                )

    return violations


def _strip_js_comments_preserving_lines(source: str) -> list[str]:
    def _preserve_newlines(match: re.Match[str]) -> str:
        return "\n" * match.group(0).count("\n")

    cleaned = HTML_COMMENT_RE.sub(_preserve_newlines, source)
    cleaned = JS_BLOCK_COMMENT_RE.sub(_preserve_newlines, cleaned)
    result_lines: list[str] = []
    for line in cleaned.splitlines():
        # Strip single-line `//` comments while preserving URLs like `https://`.
        stripped = re.sub(r"(?<!:)//.*$", "", line)
        result_lines.append(stripped)
    return result_lines


def _check_frontend_code(rel_path: Path, source: str, raw_lines: list[str]) -> list[Violation]:
    violations: list[Violation] = []
    rel_str = rel_path.as_posix()
    code_lines = _strip_js_comments_preserving_lines(source)

    for lineno, code_line in enumerate(code_lines, start=1):
        raw_line = raw_lines[lineno - 1] if lineno <= len(raw_lines) else code_line
        if TS_ANY_RE.search(code_line):
            violations.append(
                Violation(
                    rule="frontend_any_type",
                    path=rel_str,
                    line=lineno,
                    message="Disallowed TypeScript `any` annotation or cast in frontend/src",
                    snippet=_mask_snippet(raw_line),
                )
            )
        if CONSOLE_LOG_RE.search(code_line):
            violations.append(
                Violation(
                    rule="frontend_console_log",
                    path=rel_str,
                    line=lineno,
                    message="Disallowed console.log() call in frontend/src",
                    snippet=_mask_snippet(raw_line),
                )
            )
        if JS_UNSAFE_EXEC_RE.search(code_line):
            violations.append(
                Violation(
                    rule="unsafe_execution",
                    path=rel_str,
                    line=lineno,
                    message="Disallowed dynamic code execution (eval / new Function)",
                    snippet=_mask_snippet(raw_line),
                )
            )

    return violations


def _strip_c_style_comments_preserving_lines(source: str) -> list[str]:
    def _preserve_newlines(match: re.Match[str]) -> str:
        return "\n" * match.group(0).count("\n")

    cleaned = JS_BLOCK_COMMENT_RE.sub(_preserve_newlines, source)
    result_lines: list[str] = []
    for line in cleaned.splitlines():
        stripped = re.sub(r"(?<!:)//.*$", "", line)
        result_lines.append(stripped)
    return result_lines


def _check_desktop_code(
    rel_path: Path, suffix: str, source: str, raw_lines: list[str]
) -> list[Violation]:
    violations: list[Violation] = []
    rel_str = rel_path.as_posix()

    if suffix == ".swift":
        code_lines = _strip_c_style_comments_preserving_lines(source)
        for lineno, code_line in enumerate(code_lines, start=1):
            raw_line = raw_lines[lineno - 1] if lineno <= len(raw_lines) else code_line
            if SWIFT_C_SHELL_CALL_RE.search(code_line):
                violations.append(
                    Violation(
                        rule="desktop_unsafe_shell",
                        path=rel_str,
                        line=lineno,
                        message="Disallowed C shell execution call (system/popen) in Swift",
                        snippet=_mask_snippet(raw_line),
                    )
                )
            if SWIFT_SHELL_FLAG_INTERP_RE.search(code_line):
                violations.append(
                    Violation(
                        rule="desktop_shell_interpolation",
                        path=rel_str,
                        line=lineno,
                        message="Unsafe Swift string interpolation inside shell -c command",
                        snippet=_mask_snippet(raw_line),
                    )
                )
            elif (
                re.search(r"""["']-c["']""", code_line)
                and lineno < len(code_lines)
                and r"\(" in code_lines[lineno]
            ):
                violations.append(
                    Violation(
                        rule="desktop_shell_interpolation",
                        path=rel_str,
                        line=lineno + 1,
                        message="Unsafe Swift string interpolation following shell -c flag",
                        snippet=_mask_snippet(raw_lines[lineno]),
                    )
                )
    elif suffix == ".rs":
        code_lines = _strip_c_style_comments_preserving_lines(source)
        for lineno, code_line in enumerate(code_lines, start=1):
            raw_line = raw_lines[lineno - 1] if lineno <= len(raw_lines) else code_line
            if RUST_LIBC_SYSTEM_RE.search(code_line):
                violations.append(
                    Violation(
                        rule="desktop_unsafe_shell",
                        path=rel_str,
                        line=lineno,
                        message="Disallowed libc::system() shell execution in Rust",
                        snippet=_mask_snippet(raw_line),
                    )
                )
            if RUST_SHELL_CMD_RE.search(code_line):
                window = "\n".join(code_lines[lineno - 1 : min(len(code_lines), lineno + 4)])
                if RUST_FORMAT_INTERP_RE.search(window):
                    violations.append(
                        Violation(
                            rule="desktop_shell_interpolation",
                            path=rel_str,
                            line=lineno,
                            message="Unsafe format!() interpolation passed to shell Command",
                            snippet=_mask_snippet(raw_line),
                        )
                    )
    elif suffix == ".sh":
        for lineno, raw_line in enumerate(raw_lines, start=1):
            stripped = raw_line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            code_part = re.sub(r"(?<!\$)#.*$", "", raw_line)
            if SHELL_EVAL_RE.search(code_part):
                violations.append(
                    Violation(
                        rule="desktop_unsafe_shell",
                        path=rel_str,
                        line=lineno,
                        message="Disallowed eval execution in desktop shell script",
                        snippet=_mask_snippet(raw_line),
                    )
                )
            if SHELL_DASH_C_INTERP_RE.search(code_part):
                violations.append(
                    Violation(
                        rule="desktop_shell_interpolation",
                        path=rel_str,
                        line=lineno,
                        message="Unsafe variable interpolation inside sh/bash/zsh -c command",
                        snippet=_mask_snippet(raw_line),
                    )
                )
            if SHELL_CURL_PIPE_RE.search(code_part):
                violations.append(
                    Violation(
                        rule="desktop_unsafe_shell",
                        path=rel_str,
                        line=lineno,
                        message="Disallowed remote script piped directly to shell",
                        snippet=_mask_snippet(raw_line),
                    )
                )

    return violations


def run_audit(root: Path) -> dict[str, object]:
    root = root.resolve()
    violations: list[Violation] = []
    scanned_counts: dict[str, int] = {
        "backend/app": 0,
        "frontend/src": 0,
        "desktop": 0,
        "docs": 0,
    }

    # 1. Backend production source (`backend/app/`)
    backend_files = _iter_files(root / "backend" / "app", TEXT_SUFFIXES)
    scanned_counts["backend/app"] = len(backend_files)
    for file_path in backend_files:
        rel_path = file_path.relative_to(root)
        content = file_path.read_text(encoding="utf-8", errors="ignore")
        lines = content.splitlines()
        violations.extend(_check_secrets(rel_path, lines))
        violations.extend(_check_pii(rel_path, lines))
        if file_path.suffix.lower() == ".py":
            violations.extend(_check_python_ast(rel_path, content, lines))

    # 2. Frontend source (`frontend/src/`)
    frontend_files = _iter_files(root / "frontend" / "src", TEXT_SUFFIXES)
    scanned_counts["frontend/src"] = len(frontend_files)
    for file_path in frontend_files:
        rel_path = file_path.relative_to(root)
        content = file_path.read_text(encoding="utf-8", errors="ignore")
        lines = content.splitlines()
        violations.extend(_check_secrets(rel_path, lines))
        violations.extend(_check_pii(rel_path, lines))
        if file_path.suffix.lower() in FRONTEND_CODE_SUFFIXES:
            violations.extend(_check_frontend_code(rel_path, content, lines))

    # 3. Desktop host source (`desktop/`)
    desktop_files = _iter_files(root / "desktop", DESKTOP_SUFFIXES)
    scanned_counts["desktop"] = len(desktop_files)
    for file_path in desktop_files:
        rel_path = file_path.relative_to(root)
        content = file_path.read_text(encoding="utf-8", errors="ignore")
        lines = content.splitlines()
        violations.extend(_check_secrets(rel_path, lines))
        violations.extend(_check_pii(rel_path, lines))
        suffix = file_path.suffix.lower()
        if suffix in {".swift", ".rs", ".sh"}:
            violations.extend(_check_desktop_code(rel_path, suffix, content, lines))

    # 4. Documentation (`docs/`)
    doc_files = _iter_files(root / "docs", TEXT_SUFFIXES)
    scanned_counts["docs"] = len(doc_files)
    for file_path in doc_files:
        rel_path = file_path.relative_to(root)
        content = file_path.read_text(encoding="utf-8", errors="ignore")
        lines = content.splitlines()
        violations.extend(_check_secrets(rel_path, lines))
        violations.extend(_check_pii(rel_path, lines))

    violations.sort(key=lambda item: (item.path, item.line, item.rule))
    return {
        "status": "pass" if not violations else "fail",
        "root": root.as_posix(),
        "scanned_files": scanned_counts,
        "total_scanned": sum(scanned_counts.values()),
        "violation_count": len(violations),
        "violations": [asdict(item) for item in violations],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Static security, PII, and frontend hygiene auditor."
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=ROOT_DEFAULT,
        help="Repository root directory to scan (defaults to parent of scripts/).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit machine-readable JSON audit report to stdout.",
    )
    args = parser.parse_args(argv)

    report = run_audit(args.root)
    violation_count = int(report["violation_count"])  # type: ignore[arg-type]

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        scanned = report["scanned_files"]
        print(
            f"Security & PII audit: scanned {report['total_scanned']} files "
            f"(backend/app={scanned['backend/app']}, "  # type: ignore[index]
            f"frontend/src={scanned['frontend/src']}, "  # type: ignore[index]
            f"desktop={scanned['desktop']}, "  # type: ignore[index]
            f"docs={scanned['docs']}), "  # type: ignore[index]
            f"violations={violation_count}."
        )
        for item in report["violations"]:  # type: ignore[attr-defined]
            print(
                f"  [{item['rule']}] {item['path']}:{item['line']} - {item['message']}\n"
                f"    {item['snippet']}",
                file=sys.stderr,
            )

    return 0 if violation_count == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
