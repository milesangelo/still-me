#!/usr/bin/env python3
"""Deterministic local PII and secret scrubber for voice-intake text and JSONL."""

from __future__ import annotations

import argparse
from collections import Counter
import json
import os
from pathlib import Path
import re
import sys

PEM_KEY_RE = re.compile(
    r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z0-9 ]*PRIVATE KEY-----"
)
BEARER_RE = re.compile(r"\bBearer\s+(?!\[REDACTED)[A-Za-z0-9\-._~+/]{12,}=*")
API_PREFIX_RE = re.compile(
    r"\b(?:github_pat_[A-Za-z0-9_]{20,}|gh[pousr]_[A-Za-z0-9]{20,}|"
    r"sk-ant-[A-Za-z0-9_-]{16,}|sk-[A-Za-z0-9_-]{16,}|AIza[0-9A-Za-z_-]{20,}|"
    r"AKIA[0-9A-Z]{16}|xox[baprs]-[A-Za-z0-9-]{10,}|npm_[A-Za-z0-9]{20,}|"
    r"pypi-[A-Za-z0-9_-]{20,})\b"
)
JWT_RE = re.compile(r"\beyJ[A-Za-z0-9_-]{6,}\.[A-Za-z0-9_-]{6,}\.[A-Za-z0-9_-]{6,}\b")
KV_SECRET_RE = re.compile(
    r"(\b(?:password|passwd|pwd|secret|api[_-]?key|access[_-]?token|auth[_-]?token)"
    r"\s*[:=]\s*)(?!\[REDACTED)(?:(['\"])([^\n'\"]{8,})\2|([^\s'\",;]{8,}))",
    re.IGNORECASE,
)
EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
URL_RE = re.compile(r"https?://[^\s<>)\"'`]+", re.IGNORECASE)
SSN_RE = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
CARD_CANDIDATE_RE = re.compile(r"(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)")
IPV4_RE = re.compile(
    r"(?<![A-Za-z\d.])(?:(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)\.){3}"
    r"(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)(?![\d.])"
)
ISO_DATE_RE = re.compile(r"^\d{4}[-/]\d{2}[-/]\d{2}$")
PHONE_RE = re.compile(
    r"(?<![A-Za-z0-9_-])"
    r"(?:\+\d{1,3}[\s.-]?(?:\(?\d{1,4}\)?[\s.-]?){1,4}\d{2,4}"
    r"|\(\d{3}\)[\s.-]?\d{3}[\s.-]?\d{4}"
    r"|\d{3}[\s.-]\d{3}[\s.-]\d{4})"
    r"(?![A-Za-z0-9_-])"
)
LOCAL_PATH_RE = re.compile(
    r"(?:(?:/Users/|/home/)[^\s'\",;:<>)\]]+|C:\\Users\\[^\s'\",;:<>)\]]+)"
)
BUILTIN_PLACEHOLDER_RE = re.compile(
    r"\[(?:NAME|EMAIL|PHONE|URL|IP|LOCAL_PATH|REPO|PROJECT|TICKET|COMPANY|"
    r"REDACTED|REDACTED_ID|REDACTED_SECRET|REDACTED_TOKEN|REDACTED_KEY)\]"
)


def _luhn_valid(digits: str) -> bool:
    if not (13 <= len(digits) <= 19) or not digits.isdigit():
        return False
    total = 0
    reverse_digits = digits[::-1]
    for idx, ch in enumerate(reverse_digits):
        n = int(ch)
        if idx % 2 == 1:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return total % 10 == 0


def _compile_term_patterns(terms: list[str]) -> list[re.Pattern[str]]:
    unique_terms = sorted({t.strip() for t in terms if t.strip()}, key=len, reverse=True)
    patterns: list[re.Pattern[str]] = []
    for term in unique_terms:
        escaped = re.escape(term)
        prefix = r"\b" if term[0].isalnum() or term[0] == "_" else ""
        suffix = r"\b" if term[-1].isalnum() or term[-1] == "_" else ""
        patterns.append(re.compile(f"{prefix}{escaped}{suffix}", re.IGNORECASE))
    return patterns


def _apply_term_patterns(
    text: str,
    compiled_terms: list[re.Pattern[str]],
    tracker: Counter[str],
) -> str:
    """Apply custom terms across non-placeholder segments so built-in tokens stay intact."""
    if not compiled_terms:
        return text
    out: list[str] = []
    cursor = 0
    for ph_match in BUILTIN_PLACEHOLDER_RE.finditer(text):
        segment = text[cursor : ph_match.start()]
        for pattern in compiled_terms:
            segment, n = pattern.subn("[REDACTED]", segment)
            if n:
                tracker["term"] += n
        out.append(segment)
        out.append(ph_match.group(0))
        cursor = ph_match.end()

    tail = text[cursor:]
    for pattern in compiled_terms:
        tail, n = pattern.subn("[REDACTED]", tail)
        if n:
            tracker["term"] += n
    out.append(tail)
    return "".join(out)


def _redact_with_compiled(
    text: str,
    compiled_terms: list[re.Pattern[str]],
    tracker: Counter[str],
) -> str:
    def _sub(pattern: re.Pattern[str], repl: str, category: str, value: str) -> str:
        new_value, n = pattern.subn(repl, value)
        if n:
            tracker[category] += n
        return new_value

    result = text
    result = _sub(PEM_KEY_RE, "[REDACTED_KEY]", "key", result)
    result = _sub(BEARER_RE, "Bearer [REDACTED_TOKEN]", "token", result)
    result = _sub(API_PREFIX_RE, "[REDACTED_SECRET]", "secret", result)
    result = _sub(JWT_RE, "[REDACTED_TOKEN]", "token", result)

    def _kv_repl(match: re.Match[str]) -> str:
        tracker["secret"] += 1
        quote_ch = match.group(2) or ""
        return f"{match.group(1)}{quote_ch}[REDACTED_SECRET]{quote_ch}"

    result = KV_SECRET_RE.sub(_kv_repl, result)
    result = _sub(EMAIL_RE, "[EMAIL]", "email", result)

    def _url_repl(match: re.Match[str]) -> str:
        raw = match.group(0)
        trimmed = raw.rstrip(".,;:!?")
        trailing = raw[len(trimmed) :]
        tracker["url"] += 1
        return f"[URL]{trailing}"

    result = URL_RE.sub(_url_repl, result)
    result = _sub(SSN_RE, "[REDACTED_ID]", "id", result)

    def _card_repl(match: re.Match[str]) -> str:
        raw = match.group(0)
        digits = re.sub(r"\D", "", raw)
        if _luhn_valid(digits):
            tracker["id"] += 1
            return "[REDACTED_ID]"
        return raw

    result = CARD_CANDIDATE_RE.sub(_card_repl, result)
    result = _sub(IPV4_RE, "[IP]", "ip", result)

    def _phone_repl(match: re.Match[str]) -> str:
        raw = match.group(0)
        if ISO_DATE_RE.match(raw):
            return raw
        digits = re.sub(r"\D", "", raw)
        if 10 <= len(digits) <= 15:
            tracker["phone"] += 1
            return "[PHONE]"
        return raw

    result = PHONE_RE.sub(_phone_repl, result)
    result = _sub(LOCAL_PATH_RE, "[LOCAL_PATH]", "local_path", result)
    return _apply_term_patterns(result, compiled_terms, tracker)


def redact_text(
    text: str,
    terms: list[str] | None = None,
    counts: Counter[str] | None = None,
) -> str:
    """Apply deterministic redaction passes to text and record category counts."""
    tracker = counts if counts is not None else Counter()
    compiled_terms = _compile_term_patterns(terms) if terms else []
    return _redact_with_compiled(text, compiled_terms, tracker)


def redact_jsonl(
    lines: list[str],
    terms: list[str] | None = None,
    counts: Counter[str] | None = None,
) -> str:
    """Redact text and thread_context fields across JSONL lines."""
    tracker = counts if counts is not None else Counter()
    compiled_terms = _compile_term_patterns(terms) if terms else []
    out_lines: list[str] = []
    for line_no, raw_line in enumerate(lines, start=1):
        stripped = raw_line.strip()
        if not stripped:
            continue
        try:
            obj = json.loads(stripped)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid JSON on line {line_no}: {exc.msg}") from exc
        if not isinstance(obj, dict):
            raise ValueError(f"Expected JSON object on line {line_no}")

        for field in ("text", "thread_context"):
            val = obj.get(field)
            if isinstance(val, str):
                obj[field] = _redact_with_compiled(val, compiled_terms, tracker)
        out_lines.append(json.dumps(obj, ensure_ascii=False))
    return "\n".join(out_lines) + ("\n" if out_lines else "")


def load_terms_file(path: Path) -> list[str]:
    """Read newline-separated redaction terms, ignoring blanks and # comments."""
    terms: list[str] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        terms.append(stripped)
    return terms


# Intentionally duplicated (no cross-import with imessage.py) so each script runs standalone.
def _inside_git_repo(path: Path) -> bool:
    resolved = path.expanduser().resolve()
    for parent in [resolved.parent, *resolved.parent.parents]:
        if (parent / ".git").exists():
            return True
    return False


def write_secure_output(path: Path, content: str) -> None:
    """Write output file with 0600 permissions and warn if inside a git repository."""
    if _inside_git_repo(path):
        print(
            f"Warning: writing output inside a git repository ({path}); "
            "prefer /tmp and delete after intake.",
            file=sys.stderr,
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC
    fd = os.open(path, flags, 0o600)
    try:
        os.chmod(path, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
    except Exception:
        try:
            os.close(fd)
        except OSError:
            pass
        raise


def _looks_like_jsonl(lines: list[str]) -> bool:
    non_empty = [line.strip() for line in lines if line.strip()]
    if not non_empty:
        return False
    for line in non_empty:
        if not line.startswith("{"):
            return False
        try:
            parsed = json.loads(line)
        except json.JSONDecodeError:
            return False
        if not isinstance(parsed, dict):
            return False
    return True


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Scrub secrets, PII, and custom terms from plain text or JSONL."
    )
    parser.add_argument(
        "-i",
        "--input",
        type=Path,
        default=None,
        help="Input file path (default: stdin)",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=None,
        help="Output file path written with 0600 permissions (default: stdout)",
    )
    fmt_group = parser.add_mutually_exclusive_group()
    fmt_group.add_argument(
        "--format",
        choices=("auto", "jsonl", "text"),
        dest="format",
        help="Input format (default: auto; jsonl for .jsonl files or JSON-object lines on stdin)",
    )
    fmt_group.add_argument(
        "--jsonl",
        action="store_const",
        const="jsonl",
        dest="format",
        help="Shorthand for --format jsonl",
    )
    fmt_group.add_argument(
        "--text",
        action="store_const",
        const="text",
        dest="format",
        help="Shorthand for --format text",
    )
    parser.set_defaults(format="auto")
    parser.add_argument(
        "--term",
        action="append",
        default=[],
        help="Repeatable custom sensitive string to redact as [REDACTED]",
    )
    parser.add_argument(
        "--terms-file",
        type=Path,
        default=None,
        help="Path to newline-separated sensitive terms (# comments ignored)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    terms = list(args.term)
    if args.terms_file is not None:
        try:
            terms.extend(load_terms_file(args.terms_file))
        except OSError as exc:
            print(f"Error reading --terms-file: {exc}", file=sys.stderr)
            return 1

    try:
        if args.input is not None:
            raw = args.input.read_text(encoding="utf-8")
        else:
            raw = sys.stdin.read()
    except OSError as exc:
        print(f"Error reading input: {exc}", file=sys.stderr)
        return 1

    lines = raw.splitlines()
    fmt = args.format
    if fmt == "auto":
        if args.input is not None and args.input.name.lower().endswith(".jsonl"):
            fmt = "jsonl"
        elif args.input is None and _looks_like_jsonl(lines):
            fmt = "jsonl"
        else:
            fmt = "text"

    counts: Counter[str] = Counter()
    try:
        if fmt == "jsonl":
            output = redact_jsonl(lines, terms=terms, counts=counts)
        else:
            output = redact_text(raw, terms=terms, counts=counts)
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    if args.output is not None:
        write_secure_output(args.output, output)
    else:
        sys.stdout.write(output)

    if counts:
        summary = " ".join(f"{k}={v}" for k, v in sorted(counts.items()))
    else:
        summary = "none=0"
    print(f"redact.py: format={fmt} redactions: {summary}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
