"""Unit tests for scripts/validate.py."""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _helpers import REPO_ROOT, load_script_module

SCRIPT_PATH = REPO_ROOT / "scripts" / "validate.py"
validator = load_script_module("repo_validator", SCRIPT_PATH)


def _copy_minimal_valid_repo(dest: Path) -> None:
    shutil.copytree(REPO_ROOT / "skills", dest / "skills")
    shutil.copytree(REPO_ROOT / "examples", dest / "examples")
    shutil.copytree(REPO_ROOT / "scripts", dest / "scripts")
    shutil.copy2(REPO_ROOT / "README.md", dest / "README.md")


class TestRepoValidator(unittest.TestCase):
    def test_real_repo_passes(self) -> None:
        errors = validator.validate_repo(REPO_ROOT)
        self.assertEqual(errors, [])

    def test_frontmatter_validation_failures(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            _copy_minimal_valid_repo(root)
            skill_md = root / "skills" / "writing-voice-translate" / "SKILL.md"
            original = skill_md.read_text(encoding="utf-8")

            # Mismatched name
            skill_md.write_text(
                original.replace("name: writing-voice-translate", "name: wrong-name"),
                encoding="utf-8",
            )
            self.assertTrue(any("does not match directory" in e for e in validator.validate_repo(root)))

            # Unknown frontmatter key
            skill_md.write_text(
                original.replace("license: MIT", "license: MIT\nextra_bad_key: foo"),
                encoding="utf-8",
            )
            self.assertTrue(any("unknown frontmatter keys" in e for e in validator.validate_repo(root)))

            # Overlong description
            skill_md.write_text(
                f"---\nname: writing-voice-translate\ndescription: {'x' * 1025}\n---\n# Hi\n",
                encoding="utf-8",
            )
            self.assertTrue(any("exceeds 1024 chars" in e for e in validator.validate_repo(root)))

            # Over 500 lines
            skill_md.write_text(original + ("\nline" * 500), encoding="utf-8")
            self.assertTrue(any("exceeds 500-line limit" in e for e in validator.validate_repo(root)))

            # Duplicate top-level key
            skill_md.write_text(
                "---\nname: writing-voice-translate\ndescription: First\ndescription: Second\n---\n# Hi\n",
                encoding="utf-8",
            )
            self.assertTrue(any("duplicate frontmatter key" in e.lower() for e in validator.validate_repo(root)))

            # Duplicate metadata key
            skill_md.write_text(
                "---\nname: writing-voice-translate\ndescription: Ok\nmetadata:\n  author: a\n  author: b\n---\n# Hi\n",
                encoding="utf-8",
            )
            self.assertTrue(any("duplicate metadata key" in e.lower() for e in validator.validate_repo(root)))

            # Unquoted ": " in scalar
            skill_md.write_text(
                "---\nname: writing-voice-translate\ndescription: Mode: strict voice check\n---\n# Hi\n",
                encoding="utf-8",
            )
            self.assertTrue(any("unquoted" in e.lower() for e in validator.validate_repo(root)))

            # Unquoted YAML indicator character
            skill_md.write_text(
                "---\nname: writing-voice-translate\ndescription: [bad scalar start\n---\n# Hi\n",
                encoding="utf-8",
            )
            self.assertTrue(any("unquoted" in e.lower() for e in validator.validate_repo(root)))

    def test_invalid_skill_dir_name_and_missing_skill_md(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            _copy_minimal_valid_repo(root)

            bad_dir = root / "skills" / "Bad_Name"
            bad_dir.mkdir()
            (bad_dir / "SKILL.md").write_text(
                "---\nname: Bad_Name\ndescription: Bad name\n---\n# Hi\n",
                encoding="utf-8",
            )
            errors = validator.validate_repo(root)
            self.assertTrue(any("invalid 'name'" in e for e in errors))

            shutil.rmtree(bad_dir)
            empty_dir = root / "skills" / "missing-skill"
            empty_dir.mkdir()
            errors = validator.validate_repo(root)
            self.assertTrue(any("missing SKILL.md" in e for e in errors))

    def test_link_parity_and_readme_failures(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            _copy_minimal_valid_repo(root)

            intake_md = root / "skills" / "writing-voice-intake" / "SKILL.md"
            original = intake_md.read_text(encoding="utf-8")

            # Broken relative link
            intake_md.write_text(original + "\nSee [missing](references/does-not-exist.md).\n", encoding="utf-8")
            self.assertTrue(any("broken relative link" in e for e in validator.validate_repo(root)))

            # Escaping ../ link
            intake_md.write_text(original + "\nSee [readme](../../README.md).\n", encoding="utf-8")
            self.assertTrue(any("escapes writing-voice-intake/" in e for e in validator.validate_repo(root)))
            intake_md.write_text(original, encoding="utf-8")

            # Drifted parity copy
            copy_schema = root / "skills" / "writing-voice-translate" / "references" / "profile-schema.md"
            copy_schema.write_text(copy_schema.read_text(encoding="utf-8") + "\ndrift\n", encoding="utf-8")
            self.assertTrue(any("Synced reference drifted" in e for e in validator.validate_repo(root)))
            copy_schema.write_bytes(
                (root / "skills" / "writing-voice-intake" / "references" / "profile-schema.md").read_bytes()
            )

            # Missing README link
            (root / "README.md").write_text("# Docs without skill links\n", encoding="utf-8")
            self.assertTrue(any("README.md" in e for e in validator.validate_repo(root)))

    def test_example_profile_failures(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            _copy_minimal_valid_repo(root)

            manifest_path = root / "examples" / "sample-profile" / "manifest.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            manifest["privacy"]["store_raw_corpus"] = True
            manifest["registers"] = ["casual-chat"]
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

            errors = validator.validate_repo(root)
            self.assertTrue(any("store_raw_corpus must be false" in e for e in errors))
            self.assertTrue(any("do not match registers/*.md" in e for e in errors))

            # Line targets, slug mismatch, and invalid confidence
            base_md = root / "examples" / "sample-profile" / "base.md"
            base_md.write_text(
                "---\nschema_version: \"1\"\nupdated_at: \"2026-12-15T16:30:00Z\"\nconfidence: bogus\n---\n"
                + ("\nline" * 160),
                encoding="utf-8",
            )
            reg_md = root / "examples" / "sample-profile" / "registers" / "casual-chat.md"
            reg_md.write_text(
                "---\nslug: wrong-slug\nconfidence: invalid\n---\n" + ("\nline" * 130),
                encoding="utf-8",
            )
            errors = validator.validate_repo(root)
            self.assertTrue(any("exceeds 150-line target" in e for e in errors))
            self.assertTrue(any("exceeds 120-line target" in e for e in errors))
            self.assertTrue(any("confidence" in e for e in errors))
            self.assertTrue(any("slug" in e for e in errors))


if __name__ == "__main__":
    unittest.main()
