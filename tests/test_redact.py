"""Unit tests for skills/writing-voice-intake/scripts/redact.py."""

from __future__ import annotations

from collections import Counter
from io import StringIO
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _helpers import REPO_ROOT, load_script_module

SCRIPT_PATH = REPO_ROOT / "skills" / "writing-voice-intake" / "scripts" / "redact.py"
redact = load_script_module("redact_helper", SCRIPT_PATH)


class TestRedactHelper(unittest.TestCase):
    def test_secret_and_pii_categories(self) -> None:
        sample = "\n".join(
            [
                "-----BEGIN OPENSSH PRIVATE KEY-----\nABC123SECRET\n-----END OPENSSH PRIVATE KEY-----",
                "Auth header: Bearer myVerySecretBearerToken12345",
                "GitHub pat: ghp_ABCDEFGHIJKLMNOPQRSTUVWXYZ123456",
                "JWT: eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTYifQ.signaturepart123",
                "password=\"my secret phrase\" and api_key=superSecretKeyValue99",
                "Contact jane.doe@example.com or visit https://internal.example.com/docs.",
                "SSN 123-45-6789 and card 4111 1111 1111 1111 here",
                "Host 192.168.100.200 running v1.2.3.4",
                "Call (415) 555-0199 or +1 415-555-0142 on 2026-12-16 (ref imsg-1234567890)",
                "Path /Users/alice/Documents/notes.md and /home/bob/.bashrc",
            ]
        )
        counts: Counter[str] = Counter()
        out = redact.redact_text(sample, terms=["Acme Corp", "Acme"], counts=counts)

        self.assertIn("[REDACTED_KEY]", out)
        self.assertIn("Bearer [REDACTED_TOKEN]", out)
        self.assertIn("[REDACTED_SECRET]", out)
        self.assertIn("[REDACTED_TOKEN]", out)
        self.assertIn('password="[REDACTED_SECRET]"', out)
        self.assertIn("api_key=[REDACTED_SECRET]", out)
        self.assertIn("[EMAIL]", out)
        self.assertIn("[URL].", out)
        self.assertIn("SSN [REDACTED_ID] and card [REDACTED_ID] here", out)
        self.assertIn("[IP]", out)
        self.assertIn("v1.2.3.4", out)
        self.assertIn("[PHONE]", out)
        self.assertIn("2026-12-16", out)
        self.assertIn("imsg-1234567890", out)
        self.assertIn("[LOCAL_PATH]", out)
        self.assertNotIn("jane.doe@example.com", out)
        self.assertNotIn("192.168.100.200", out)
        self.assertNotIn("415", out)

    def test_custom_terms_longest_first_and_word_boundaries(self) -> None:
        counts: Counter[str] = Counter()
        text = "Working at Acme Corp with acme team; acmeism is unrelated."
        out = redact.redact_text(text, terms=["Acme", "Acme Corp"], counts=counts)
        self.assertEqual(out, "Working at [REDACTED] with [REDACTED] team; acmeism is unrelated.")
        self.assertEqual(counts["term"], 2)

    def test_jsonl_preserves_metadata_and_redacts_context(self) -> None:
        lines = [
            json.dumps(
                {
                    "id": "imsg-42",
                    "source": "imessage",
                    "modality": "written",
                    "register_hint": "casual-chat",
                    "timestamp": "2026-12-10T18:00:00Z",
                    "thread_context": "Bob asked bob@example.com about Acme",
                    "text": "ping me at +1 415-555-0100 or https://acme.example.com/a,",
                }
            )
        ]
        counts: Counter[str] = Counter()
        out = redact.redact_jsonl(lines, terms=["Acme"], counts=counts)
        parsed = json.loads(out.strip())
        self.assertEqual(parsed["id"], "imsg-42")
        self.assertEqual(parsed["source"], "imessage")
        self.assertEqual(parsed["timestamp"], "2026-12-10T18:00:00Z")
        self.assertEqual(parsed["thread_context"], "Bob asked [EMAIL] about [REDACTED]")
        self.assertEqual(parsed["text"], "ping me at [PHONE] or [URL],")

    def test_invalid_jsonl_does_not_leak_raw_line(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            bad = Path(tmpdir) / "bad.jsonl"
            bad.write_text('{"text": "TOPSECRETVALUE"\n', encoding="utf-8")
            stderr_buf = StringIO()
            with patch.object(sys, "stderr", stderr_buf):
                rc = redact.main(["-i", str(bad)])
            self.assertEqual(rc, 1)
            self.assertIn("line 1", stderr_buf.getvalue())
            self.assertNotIn("TOPSECRETVALUE", stderr_buf.getvalue())

    def test_custom_terms_skip_builtin_placeholders(self) -> None:
        counts: Counter[str] = Counter()
        text = "Check https://example.com/docs and SSN 123-45-6789; ID=internal URL key"
        out = redact.redact_text(text, terms=["URL", "ID", "KEY"], counts=counts)
        self.assertEqual(
            out,
            "Check [URL] and SSN [REDACTED_ID]; [REDACTED]=internal [REDACTED] [REDACTED]",
        )
        self.assertEqual(counts["term"], 3)

    def test_stdin_auto_detects_jsonl_and_preserves_plain_text(self) -> None:
        jsonl_in = '{"id":"1","text":"Email jane@example.com"}\n{"id":"2","text":"ok"}\n'
        stdout_buf = StringIO()
        stderr_buf = StringIO()
        with (
            patch.object(sys, "stdin", StringIO(jsonl_in)),
            patch.object(sys, "stdout", stdout_buf),
            patch.object(sys, "stderr", stderr_buf),
        ):
            rc = redact.main([])
        self.assertEqual(rc, 0)
        lines = stdout_buf.getvalue().splitlines()
        self.assertEqual(json.loads(lines[0])["text"], "Email [EMAIL]")
        self.assertIn("format=jsonl", stderr_buf.getvalue())

        plain_in = "{not json} email jane@example.com\n"
        stdout_plain = StringIO()
        stderr_plain = StringIO()
        with (
            patch.object(sys, "stdin", StringIO(plain_in)),
            patch.object(sys, "stdout", stdout_plain),
            patch.object(sys, "stderr", stderr_plain),
        ):
            rc = redact.main([])
        self.assertEqual(rc, 0)
        self.assertEqual(stdout_plain.getvalue(), "{not json} email [EMAIL]\n")
        self.assertIn("format=text", stderr_plain.getvalue())

    def test_cli_flag_conflicts_non_dict_jsonl_and_0600_tightening(self) -> None:
        stderr_buf = StringIO()
        with patch.object(sys, "stderr", stderr_buf):
            with self.assertRaises(SystemExit) as ctx:
                redact.main(["--format", "text", "--jsonl"])
        self.assertEqual(ctx.exception.code, 2)

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)
            arr_jsonl = tmp_path / "arr.jsonl"
            arr_jsonl.write_text("[1, 2, 3]\n", encoding="utf-8")
            stderr_err = StringIO()
            with patch.object(sys, "stderr", stderr_err):
                rc = redact.main(["-i", str(arr_jsonl)])
            self.assertEqual(rc, 1)
            self.assertIn("Expected JSON object on line 1", stderr_err.getvalue())

            in_txt = tmp_path / "in.txt"
            in_txt.write_text("hi jane@example.com\n", encoding="utf-8")
            out_txt = tmp_path / "out.txt"
            out_txt.write_text("old", encoding="utf-8")
            os.chmod(out_txt, 0o644)
            stderr_ok = StringIO()
            with patch.object(sys, "stderr", stderr_ok):
                rc = redact.main(["-i", str(in_txt), "-o", str(out_txt)])
            self.assertEqual(rc, 0)
            self.assertEqual(stat.S_IMODE(out_txt.stat().st_mode), 0o600)

    def test_cli_terms_file_permissions_git_warning_and_counts_only_stderr(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)
            terms_file = tmp_path / "terms.txt"
            terms_file.write_text("# comment\n\nSecretProject\n", encoding="utf-8")

            in_file = tmp_path / "sample.jsonl"
            in_file.write_text(
                json.dumps({"id": "1", "text": "Shipping SecretProject to alice@example.com"}) + "\n",
                encoding="utf-8",
            )

            repo_dir = tmp_path / "repo"
            (repo_dir / ".git").mkdir(parents=True)
            out_file = repo_dir / "clean.jsonl"

            stderr_buf = StringIO()
            with patch.object(sys, "stderr", stderr_buf):
                rc = redact.main(
                    ["-i", str(in_file), "-o", str(out_file), "--terms-file", str(terms_file)]
                )
            self.assertEqual(rc, 0)
            self.assertEqual(stat.S_IMODE(out_file.stat().st_mode), 0o600)
            err = stderr_buf.getvalue()
            self.assertIn("git repository", err)
            self.assertIn("format=jsonl", err)
            self.assertNotIn("SecretProject", err)
            self.assertNotIn("alice@example.com", err)


if __name__ == "__main__":
    unittest.main()
