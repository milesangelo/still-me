#!/usr/bin/env python3
"""Zero-dependency repository validator for agentskills.io compliance and parity."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import py_compile
import re
import sys
import tempfile

ALLOWED_FRONTMATTER_KEYS = {
    "name",
    "description",
    "license",
    "compatibility",
    "metadata",
    "allowed-tools",
}
CONFIDENCE_LEVELS = {"low", "medium", "high"}
YAML_INDICATOR_PREFIXES = tuple("[{*&!@`")
SKILL_NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
FENCED_BLOCK_RE = re.compile(r"(```|~~~)[\s\S]*?\1")
INLINE_CODE_RE = re.compile(r"`[^`\n]+`")
MD_LINK_RE = re.compile(r"!?\[[^\]]*\]\(([^)]+)\)")

# Sanity-check patterns to ensure synthetic examples never accidentally leak real secrets/PII.
EXAMPLE_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
EXAMPLE_SECRET_RE = re.compile(
    r"\b(?:github_pat_[A-Za-z0-9_]{20,}|gh[pousr]_[A-Za-z0-9]{20,}|"
    r"sk-ant-[A-Za-z0-9_-]{16,}|sk-[A-Za-z0-9_-]{16,}|AKIA[0-9A-Z]{16})\b"
)
EXAMPLE_PHONE_RE = re.compile(
    r"(?<![A-Za-z0-9_-])(?:\+\d{1,3}[\s.-]?\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}"
    r"|\(\d{3}\)[\s.-]?\d{3}[\s.-]?\d{4})(?![A-Za-z0-9_-])"
)

PARITY_GROUPS: list[tuple[str, list[str]]] = [
    (
        "skills/writing-voice-intake/references/profile-schema.md",
        [
            "skills/writing-voice-translate/references/profile-schema.md",
            "skills/writing-voice-update/references/profile-schema.md",
        ],
    ),
    (
        "skills/writing-voice-intake/references/sample-contract.md",
        [
            "skills/writing-voice-update/references/sample-contract.md",
        ],
    ),
]


def _is_quoted(raw: str) -> bool:
    s = raw.strip()
    return len(s) >= 2 and (
        (s[0] == '"' and s[-1] == '"') or (s[0] == "'" and s[-1] == "'")
    )


def _unquote(raw: str) -> str:
    s = raw.strip()
    if _is_quoted(s):
        inner = s[1:-1]
        if s[0] == '"':
            inner = inner.replace('\\"', '"').replace("\\\\", "\\")
        return inner
    return s


def _check_yaml_scalar_safety(key: str, raw_val: str, line_no: int) -> None:
    stripped = raw_val.strip()
    if not stripped or _is_quoted(stripped):
        return
    if stripped[0] in YAML_INDICATOR_PREFIXES:
        raise ValueError(
            f"Unquoted YAML indicator character in '{key}' at frontmatter line {line_no}"
        )
    if ": " in stripped:
        raise ValueError(
            f"Unquoted ': ' in scalar '{key}' at frontmatter line {line_no}; wrap value in quotes"
        )


def parse_frontmatter(text: str, *, strict_scalars: bool = False) -> dict[str, object]:
    """Parse minimal YAML frontmatter (scalars, > / | blocks, and 1-level metadata map)."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        raise ValueError("Missing opening YAML frontmatter delimiter '---'")

    end_idx = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            end_idx = idx
            break
    if end_idx is None:
        raise ValueError("Missing closing YAML frontmatter delimiter '---'")

    fm_lines = lines[1:end_idx]
    data: dict[str, object] = {}

    i = 0
    while i < len(fm_lines):
        raw_line = fm_lines[i]
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            i += 1
            continue
        if raw_line[0].isspace():
            raise ValueError(f"Unexpected indentation at frontmatter line {i + 2}")
        if ":" not in raw_line:
            raise ValueError(f"Invalid key-value line at frontmatter line {i + 2}")

        key, rest = raw_line.split(":", 1)
        key = key.strip()
        if not key:
            raise ValueError(f"Empty key at frontmatter line {i + 2}")
        if key in data:
            raise ValueError(f"Duplicate frontmatter key '{key}' at line {i + 2}")
        val_part = rest.strip()

        if val_part in (">", "|", ">-", "|-"):
            block_lines: list[str] = []
            i += 1
            while i < len(fm_lines):
                nxt = fm_lines[i]
                if nxt.strip() == "":
                    block_lines.append("")
                    i += 1
                    continue
                if nxt[0].isspace():
                    block_lines.append(nxt.lstrip())
                    i += 1
                else:
                    break
            joiner = "\n" if val_part.startswith("|") else " "
            data[key] = joiner.join(line for line in block_lines).strip()
            continue

        if val_part == "":
            mapping: dict[str, str] = {}
            i += 1
            while i < len(fm_lines):
                nxt = fm_lines[i]
                if nxt.strip() == "" or nxt.strip().startswith("#"):
                    i += 1
                    continue
                if not nxt[0].isspace():
                    break
                sub = nxt.strip()
                if ":" not in sub:
                    raise ValueError(f"Invalid nested mapping entry under '{key}' at line {i + 2}")
                sub_k, sub_v = sub.split(":", 1)
                sub_key = sub_k.strip()
                if sub_key in mapping:
                    raise ValueError(
                        f"Duplicate metadata key '{sub_key}' under '{key}' at line {i + 2}"
                    )
                if strict_scalars:
                    _check_yaml_scalar_safety(f"{key}.{sub_key}", sub_v, i + 2)
                mapping[sub_key] = _unquote(sub_v)
                i += 1
            data[key] = mapping
            continue

        if strict_scalars:
            _check_yaml_scalar_safety(key, val_part, i + 2)
        data[key] = _unquote(val_part)
        i += 1

    return data


def _strip_code(md_text: str) -> str:
    no_fenced = FENCED_BLOCK_RE.sub("", md_text)
    return INLINE_CODE_RE.sub("", no_fenced)


def validate_skill_dir(skill_dir: Path, errors: list[str]) -> None:
    """Validate a single skills/<name>/ directory against agentskills.io rules."""
    skill_md = skill_dir / "SKILL.md"
    if not skill_md.is_file():
        errors.append(f"{skill_dir}: missing SKILL.md")
        return

    content = skill_md.read_text(encoding="utf-8")
    line_count = len(content.splitlines())
    if line_count > 500:
        errors.append(f"{skill_md}: {line_count} lines exceeds 500-line limit")

    try:
        fm = parse_frontmatter(content, strict_scalars=True)
    except ValueError as exc:
        errors.append(f"{skill_md}: frontmatter error: {exc}")
        return

    unknown_keys = set(fm.keys()) - ALLOWED_FRONTMATTER_KEYS
    if unknown_keys:
        errors.append(
            f"{skill_md}: unknown frontmatter keys: {', '.join(sorted(unknown_keys))}"
        )

    name = fm.get("name")
    if not isinstance(name, str) or not name:
        errors.append(f"{skill_md}: missing required 'name'")
    else:
        if len(name) > 64 or not SKILL_NAME_RE.fullmatch(name):
            errors.append(
                f"{skill_md}: invalid 'name' {name!r} (1-64 chars, a-z/0-9/- only)"
            )
        if name != skill_dir.name:
            errors.append(
                f"{skill_md}: frontmatter name {name!r} does not match directory {skill_dir.name!r}"
            )

    desc = fm.get("description")
    if not isinstance(desc, str) or not desc.strip():
        errors.append(f"{skill_md}: missing required non-empty 'description'")
    elif len(desc) > 1024:
        errors.append(f"{skill_md}: 'description' length {len(desc)} exceeds 1024 chars")

    compat = fm.get("compatibility")
    if compat is not None:
        if not isinstance(compat, str) or len(compat) > 500:
            errors.append(f"{skill_md}: 'compatibility' must be a string <= 500 chars")

    meta = fm.get("metadata")
    if meta is not None:
        if not isinstance(meta, dict) or not all(
            isinstance(k, str) and isinstance(v, str) for k, v in meta.items()
        ):
            errors.append(f"{skill_md}: 'metadata' must be a string-to-string mapping")

    resolved_skill_root = skill_dir.resolve()
    for md_file in sorted(skill_dir.rglob("*.md")):
        cleaned = _strip_code(md_file.read_text(encoding="utf-8"))
        for match in MD_LINK_RE.finditer(cleaned):
            raw_target = match.group(1).strip()
            if not raw_target:
                continue
            if raw_target.startswith("<") and raw_target.endswith(">"):
                raw_target = raw_target[1:-1].strip()
            lowered = raw_target.lower()
            if lowered.startswith(("http://", "https://", "mailto:", "#")):
                continue
            target_path_str = raw_target.split("#", 1)[0].strip()
            if not target_path_str:
                continue
            resolved_target = (md_file.parent / target_path_str).resolve()
            try:
                resolved_target.relative_to(resolved_skill_root)
            except ValueError:
                errors.append(
                    f"{md_file}: relative link {raw_target!r} escapes {skill_dir.name}/"
                )
                continue
            if not resolved_target.exists():
                errors.append(
                    f"{md_file}: broken relative link {raw_target!r}"
                )


def validate_readme_links(root: Path, skill_dirs: list[Path], errors: list[str]) -> None:
    """Verify README.md exists and links every skill directory to its SKILL.md."""
    readme_path = root / "README.md"
    if not readme_path.is_file():
        errors.append("Missing README.md at repository root")
        return

    cleaned = _strip_code(readme_path.read_text(encoding="utf-8"))
    linked_paths: set[Path] = set()
    for match in MD_LINK_RE.finditer(cleaned):
        raw_target = match.group(1).strip()
        if raw_target.lower().startswith(("http://", "https://", "mailto:", "#")):
            continue
        target_str = raw_target.split("#", 1)[0].strip()
        if target_str:
            linked_paths.add((readme_path.parent / target_str).resolve())

    for skill_dir in skill_dirs:
        expected = (skill_dir / "SKILL.md").resolve()
        if expected not in linked_paths:
            errors.append(
                f"README.md: missing link to ./skills/{skill_dir.name}/SKILL.md"
            )


def validate_parity(root: Path, errors: list[str]) -> None:
    """Verify synced reference files across skills are byte-for-byte identical."""
    for canonical_rel, copy_rels in PARITY_GROUPS:
        canonical = root / canonical_rel
        if not canonical.is_file():
            errors.append(f"Missing canonical reference file: {canonical_rel}")
            continue
        canonical_bytes = canonical.read_bytes()
        for copy_rel in copy_rels:
            copy_path = root / copy_rel
            if not copy_path.is_file():
                errors.append(
                    f"Missing synced copy: {copy_rel} (fix: cp {canonical_rel} {copy_rel})"
                )
                continue
            if copy_path.read_bytes() != canonical_bytes:
                errors.append(
                    f"Synced reference drifted: {copy_rel} != {canonical_rel} "
                    f"(fix: cp {canonical_rel} {copy_rel})"
                )


def validate_example_profile(root: Path, errors: list[str]) -> None:
    """Validate synthetic examples/sample-profile/ schema, line targets, and privacy sanity."""
    profile_dir = root / "examples" / "sample-profile"
    if not profile_dir.is_dir():
        errors.append("Missing examples/sample-profile directory")
        return

    manifest_path = profile_dir / "manifest.json"
    base_path = profile_dir / "base.md"
    changelog_path = profile_dir / "changelog.md"
    registers_dir = profile_dir / "registers"

    for req in (manifest_path, base_path, changelog_path):
        if not req.is_file():
            errors.append(f"Missing sample profile file: {req}")
    if not registers_dir.is_dir():
        errors.append("Missing examples/sample-profile/registers directory")
        return
    if not manifest_path.is_file():
        return

    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        errors.append(f"{manifest_path}: invalid JSON: {exc}")
        return

    for key in (
        "schema_version",
        "privacy",
        "preferences",
        "register_aliases",
        "registers",
        "sources",
    ):
        if key not in manifest:
            errors.append(f"{manifest_path}: missing required key {key!r}")

    privacy = manifest.get("privacy")
    if not isinstance(privacy, dict) or privacy.get("store_raw_corpus") is not False:
        errors.append(f"{manifest_path}: privacy.store_raw_corpus must be false")

    aliases = manifest.get("register_aliases")
    if isinstance(aliases, dict):
        for channel, target in aliases.items():
            if not isinstance(target, str) or not SKILL_NAME_RE.fullmatch(target):
                errors.append(
                    f"{manifest_path}: register_aliases[{channel!r}]={target!r} must be kebab-case"
                )
    else:
        errors.append(f"{manifest_path}: register_aliases must be an object")

    listed_regs = manifest.get("registers")
    if not isinstance(listed_regs, list) or not all(
        isinstance(r, str) and SKILL_NAME_RE.fullmatch(r) for r in listed_regs
    ):
        errors.append(f"{manifest_path}: registers must be a list of kebab-case slugs")
        listed_regs = []

    actual_regs = sorted(p.stem for p in registers_dir.glob("*.md"))
    if sorted(listed_regs) != actual_regs:
        errors.append(
            f"{manifest_path}: registers {sorted(listed_regs)} do not match "
            f"registers/*.md {actual_regs}"
        )

    if base_path.is_file():
        base_text = base_path.read_text(encoding="utf-8")
        if len(base_text.splitlines()) > 150:
            errors.append(f"{base_path}: exceeds 150-line target")
        try:
            base_fm = parse_frontmatter(base_text)
        except ValueError as exc:
            errors.append(f"{base_path}: {exc}")
        else:
            if base_fm.get("confidence") not in CONFIDENCE_LEVELS:
                errors.append(
                    f"{base_path}: confidence must be one of {sorted(CONFIDENCE_LEVELS)}"
                )

    for reg_file in sorted(registers_dir.glob("*.md")):
        if not SKILL_NAME_RE.fullmatch(reg_file.stem):
            errors.append(f"{reg_file}: filename stem must be kebab-case")
        reg_text = reg_file.read_text(encoding="utf-8")
        if len(reg_text.splitlines()) > 120:
            errors.append(f"{reg_file}: exceeds 120-line target")
        try:
            reg_fm = parse_frontmatter(reg_text)
        except ValueError as exc:
            errors.append(f"{reg_file}: {exc}")
        else:
            if reg_fm.get("slug") != reg_file.stem:
                errors.append(
                    f"{reg_file}: frontmatter slug {reg_fm.get('slug')!r} != {reg_file.stem!r}"
                )
            if reg_fm.get("confidence") not in CONFIDENCE_LEVELS:
                errors.append(
                    f"{reg_file}: confidence must be one of {sorted(CONFIDENCE_LEVELS)}"
                )

    for sample_file in sorted(profile_dir.rglob("*")):
        if not sample_file.is_file():
            continue
        text = sample_file.read_text(encoding="utf-8")
        if EXAMPLE_EMAIL_RE.search(text):
            errors.append(f"{sample_file}: contains literal email address")
        if EXAMPLE_SECRET_RE.search(text):
            errors.append(f"{sample_file}: contains secret-like token")
        if EXAMPLE_PHONE_RE.search(text):
            errors.append(f"{sample_file}: contains literal phone number")


def validate_python_compile(root: Path, errors: list[str]) -> int:
    """Compile all Python files into a temp dir so no __pycache__ is created."""
    py_files: list[Path] = []
    for folder in ("skills", "scripts", "tests"):
        base = root / folder
        if base.is_dir():
            py_files.extend(sorted(base.rglob("*.py")))

    with tempfile.TemporaryDirectory(prefix="aiiw_pyc_") as tmpdir:
        tmp_path = Path(tmpdir)
        for idx, py_file in enumerate(py_files):
            try:
                py_compile.compile(
                    str(py_file),
                    cfile=str(tmp_path / f"mod_{idx}.pyc"),
                    doraise=True,
                )
            except py_compile.PyCompileError as exc:
                errors.append(f"{py_file}: compile error: {exc.msg}")
    return len(py_files)


def validate_repo(root: Path) -> list[str]:
    """Run all repository checks and return a list of error strings."""
    errors: list[str] = []
    skills_dir = root / "skills"
    if not skills_dir.is_dir():
        errors.append(f"Missing skills directory: {skills_dir}")
        return errors

    skill_dirs = sorted(p for p in skills_dir.iterdir() if p.is_dir())
    if not skill_dirs:
        errors.append("No skill directories found under skills/")
    for skill_dir in skill_dirs:
        validate_skill_dir(skill_dir, errors)

    validate_readme_links(root, skill_dirs, errors)
    validate_parity(root, errors)
    validate_example_profile(root, errors)
    validate_python_compile(root, errors)
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate as-if-im-writing repository.")
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parent.parent,
        help="Repository root directory to validate",
    )
    args = parser.parse_args(argv)
    root = args.root.resolve()
    errors = validate_repo(root)
    if errors:
        print(f"Validation failed with {len(errors)} error(s):", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1

    skill_count = sum(1 for p in (root / "skills").iterdir() if p.is_dir())
    print(
        f"Validation passed: {skill_count} skills, relative links, README links, "
        "reference parity, examples/sample-profile, and Python syntax OK."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
