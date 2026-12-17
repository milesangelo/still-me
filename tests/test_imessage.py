"""Unit tests for skills/writing-voice-intake/scripts/imessage.py."""

from __future__ import annotations

from io import StringIO
import json
import os
from pathlib import Path
import sqlite3
import stat
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _helpers import REPO_ROOT, load_script_module

SCRIPT_PATH = REPO_ROOT / "skills" / "writing-voice-intake" / "scripts" / "imessage.py"
imessage = load_script_module("imessage_extractor", SCRIPT_PATH)


def _make_typedstream(text: str, *, class_name: bytes = b"NSString") -> bytes:
    raw = text.encode("utf-8")
    n = len(raw)
    if n < 0x80:
        len_bytes = bytes([n])
    elif n <= 0xFFFF:
        len_bytes = b"\x81" + n.to_bytes(2, "little", signed=False)
    else:
        len_bytes = b"\x82" + n.to_bytes(4, "little", signed=False)
    return (
        b"\x04\x0bstreamtyped\x81\xe8\x03\x84\x01@\x84\x84\x84"
        + class_name
        + b"\x01\x84\x84\x08NSObject\x00\x85\x84\x01+"
        + len_bytes
        + raw
        + b"\x86"
    )


def _apple_ns(unix_ts: int) -> int:
    return (unix_ts - imessage.APPLE_EPOCH_OFFSET) * 1_000_000_000


def _create_synthetic_db(db_path: Path) -> None:
    conn = sqlite3.connect(db_path)
    conn.executescript(
        """
        CREATE TABLE chat (
            ROWID INTEGER PRIMARY KEY,
            chat_identifier TEXT,
            display_name TEXT
        );
        CREATE TABLE message (
            ROWID INTEGER PRIMARY KEY,
            text TEXT,
            attributedBody BLOB,
            is_from_me INTEGER,
            date INTEGER,
            associated_message_type INTEGER DEFAULT 0,
            item_type INTEGER DEFAULT 0,
            is_audio_message INTEGER DEFAULT 0,
            is_empty INTEGER DEFAULT 0,
            date_retracted INTEGER DEFAULT 0
        );
        CREATE TABLE chat_message_join (
            chat_id INTEGER,
            message_id INTEGER
        );
        """
    )

    conn.executemany(
        "INSERT INTO chat (ROWID, chat_identifier, display_name) VALUES (?, ?, ?)",
        [
            (1, "+15551234567", "Alex Friend"),
            (2, "secret-bank-alerts", "Bank Alerts"),
            (3, "group-chat-99", "Weekend Crew"),
        ],
    )

    long_msg = "this is a longer message past 128 bytes " + ("x" * 110)
    emoji_msg = "yeah sounds good 👍🎉 let's meet around 7"

    rows = [
        # 1: valid plain text from me
        (1, "yeah sounds good, let's grab food at 7", None, 1, _apple_ns(1760000000), 0, 0, 0, 0, 0),
        # 2: incoming message (should be excluded)
        (2, "hey are you free tonight?", None, 0, _apple_ns(1760000100), 0, 0, 0, 0, 0),
        # 3: tapback (should be excluded)
        (3, 'Liked "hey are you free tonight?"', None, 1, _apple_ns(1760000200), 2000, 0, 0, 0, 0),
        # 4: item_type != 0 (should be excluded)
        (4, "renamed group chat", None, 1, _apple_ns(1760000300), 0, 1, 0, 0, 0),
        # 5: audio message (should be excluded)
        (5, "audio message transcript", None, 1, _apple_ns(1760000400), 0, 0, 1, 0, 0),
        # 6: retracted message (should be excluded)
        (6, "oops wrong thread message", None, 1, _apple_ns(1760000500), 0, 0, 0, 0, 1760000510),
        # 7: pure URL (excluded unless --keep-urls)
        (7, "https://example.com/some/article", None, 1, _apple_ns(1760000600), 0, 0, 0, 0, 0),
        # 8: short message (< min_len 12)
        (8, "ok cool", None, 1, _apple_ns(1760000700), 0, 0, 0, 0, 0),
        # 9: attributedBody 0x81 >128 bytes
        (9, None, _make_typedstream(long_msg), 1, _apple_ns(1760000800), 0, 0, 0, 0, 0),
        # 10: attributedBody NSMutableString + emoji + \ufffc
        (
            10,
            None,
            _make_typedstream("\ufffc" + emoji_msg, class_name=b"NSMutableString"),
            1,
            _apple_ns(1760000900),
            0,
            0,
            0,
            0,
            0,
        ),
        # 11: excluded chat via chat_identifier/display_name
        (11, "confirming transfer from checking", None, 1, _apple_ns(1760001000), 0, 0, 0, 0, 0),
        # 12: another valid text in chat 3 (newest ns timestamp)
        (12, "bringing chips and salsa to the park", None, 1, _apple_ns(1760001100), 0, 0, 0, 0, 0),
        # 13: malformed attributedBody blob (should not crash)
        (13, None, b"NSString\x84\x01+\x81\xff\xfftruncated", 1, _apple_ns(1760001200), 0, 0, 0, 0, 0),
    ]
    conn.executemany(
        """
        INSERT INTO message (
            ROWID, text, attributedBody, is_from_me, date,
            associated_message_type, item_type, is_audio_message, is_empty, date_retracted
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        rows,
    )

    joins = [
        (1, 1),
        (1, 2),
        (1, 3),
        (1, 4),
        (1, 5),
        (1, 6),
        (1, 7),
        (1, 8),
        (1, 9),
        (1, 10),
        (2, 11),
        (3, 12),
        (3, 13),
    ]
    conn.executemany("INSERT INTO chat_message_join (chat_id, message_id) VALUES (?, ?)", joins)
    conn.commit()
    conn.close()


class TestIMessageExtractor(unittest.TestCase):
    def test_decode_attributed_body_variants(self) -> None:
        short = _make_typedstream("short hello")
        self.assertEqual(imessage.decode_attributed_body(short), "short hello")

        medium_txt = "a" * 180
        medium = _make_typedstream(medium_txt)
        self.assertEqual(imessage.decode_attributed_body(medium), medium_txt)

        utf8_txt = "café ☕🚀 multi-byte check"
        utf8_blob = _make_typedstream(utf8_txt, class_name=b"NSMutableString")
        self.assertEqual(imessage.decode_attributed_body(utf8_blob), utf8_txt)

        huge_txt = "y" * 70000
        huge_blob = _make_typedstream(huge_txt)
        self.assertEqual(imessage.decode_attributed_body(huge_blob), huge_txt)

        self.assertIsNone(imessage.decode_attributed_body(None))
        self.assertIsNone(imessage.decode_attributed_body(b"random"))
        self.assertIsNone(imessage.decode_attributed_body(b"NSString\x84\x01+\x81\xff\xff"))

    def test_extraction_filters_and_privacy(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "chat.db"
            _create_synthetic_db(db_path)

            stdout_buf = StringIO()
            stderr_buf = StringIO()
            with patch.object(sys, "stdout", stdout_buf), patch.object(sys, "stderr", stderr_buf):
                rc = imessage.main(
                    ["--db", str(db_path), "--exclude-chat", "bank alerts"]
                )
            self.assertEqual(rc, 0)

            records = [json.loads(line) for line in stdout_buf.getvalue().splitlines()]
            ids = [r["id"] for r in records]
            self.assertEqual(ids, ["imsg-12", "imsg-10", "imsg-9", "imsg-1"])
            for rec in records:
                self.assertEqual(rec["source"], "imessage")
                self.assertEqual(rec["modality"], "written")
                self.assertEqual(rec["channel"], "imessage")
                self.assertEqual(rec["register_hint"], "casual-chat")
                self.assertTrue(rec["timestamp"].endswith("Z"))

            combined = stdout_buf.getvalue() + stderr_buf.getvalue()
            for pii in ("+15551234567", "Alex Friend", "Bank Alerts", "secret-bank-alerts"):
                self.assertNotIn(pii, combined)

    def test_keep_urls_since_limit_and_max_per_chat(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "chat.db"
            _create_synthetic_db(db_path)

            with imessage.open_chat_db(db_path) as conn:
                recs_urls, _ = imessage.extract_messages(conn, keep_urls=True)
                self.assertIn("imsg-7", [r["id"] for r in recs_urls])

                recs_cap, _ = imessage.extract_messages(conn, max_per_chat=1)
                self.assertEqual(len(recs_cap), 3)

                recs_lim, _ = imessage.extract_messages(conn, limit=2)
                self.assertEqual(len(recs_lim), 2)

                recs_since, _ = imessage.extract_messages(conn, since_unix=1760000950)
                self.assertEqual([r["id"] for r in recs_since], ["imsg-12", "imsg-11"])

    def test_output_file_permissions_and_git_warning(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)
            db_path = tmp_path / "chat.db"
            _create_synthetic_db(db_path)

            fake_repo = tmp_path / "repo"
            (fake_repo / ".git").mkdir(parents=True)
            out_path = fake_repo / "out.jsonl"
            out_path.write_text("stale", encoding="utf-8")
            os.chmod(out_path, 0o644)

            stderr_buf = StringIO()
            with patch.object(sys, "stderr", stderr_buf):
                rc = imessage.main(["--db", str(db_path), "-o", str(out_path)])
            self.assertEqual(rc, 0)
            self.assertEqual(stat.S_IMODE(out_path.stat().st_mode), 0o600)
            self.assertIn("git repository", stderr_buf.getvalue())

    def test_legacy_seconds_timestamp(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "legacy_chat.db"
            conn = sqlite3.connect(db_path)
            conn.executescript(
                """
                CREATE TABLE message (
                    ROWID INTEGER PRIMARY KEY,
                    text TEXT,
                    is_from_me INTEGER,
                    date INTEGER
                );
                """
            )
            legacy_sec = 1760001100 - imessage.APPLE_EPOCH_OFFSET
            conn.execute(
                "INSERT INTO message (ROWID, text, is_from_me, date) VALUES (?, ?, ?, ?)",
                (1, "bringing chips and salsa to the park", 1, legacy_sec),
            )
            conn.commit()
            conn.close()

            with imessage.open_chat_db(db_path) as ro_conn:
                recs, _ = imessage.extract_messages(ro_conn)
            self.assertEqual(len(recs), 1)
            self.assertEqual(recs[0]["id"], "imsg-1")
            self.assertEqual(recs[0]["timestamp"], "2025-10-09T09:11:40Z")

    def test_duplicate_joins_since_flag_and_wal_locked_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)
            db_path = tmp_path / "wal_chat.db"

            conn = sqlite3.connect(db_path)
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript(
                """
                CREATE TABLE chat (ROWID INTEGER PRIMARY KEY, chat_identifier TEXT, display_name TEXT);
                CREATE TABLE message (ROWID INTEGER PRIMARY KEY, text TEXT, is_from_me INTEGER, date INTEGER);
                CREATE TABLE chat_message_join (chat_id INTEGER, message_id INTEGER);
                """
            )
            conn.execute("INSERT INTO chat VALUES (1, 'c1', 'Chat One'), (2, 'c2', 'Chat Two')")
            conn.execute(
                "INSERT INTO message VALUES (1, 'first message from me', 1, ?)",
                (_apple_ns(1760000000),),
            )
            # Duplicate join for ROWID 1 across two chats
            conn.execute("INSERT INTO chat_message_join VALUES (1, 1), (2, 1)")
            conn.commit()

            # Create a second message sitting in -wal, keeping conn open so -wal has uncommitted/uncheckpointed frames
            conn.execute(
                "INSERT INTO message VALUES (2, 'uncheckpointed wal message', 1, ?)",
                (_apple_ns(1760000500),),
            )
            conn.execute("INSERT INTO chat_message_join VALUES (1, 2)")
            conn.commit()

            # Simulate locked live DB + -wal sidecar copied without -shm
            snapshot_dir = tmp_path / "snap"
            snapshot_dir.mkdir()
            snap_db = snapshot_dir / "chat.db"
            snap_db.write_bytes(db_path.read_bytes())
            wal_file = Path(f"{db_path}-wal")
            self.assertTrue(wal_file.exists())
            Path(f"{snap_db}-wal").write_bytes(wal_file.read_bytes())
            conn.close()

            orig_connect = imessage._connect_readonly
            calls = 0

            def _locked_first(path: Path):
                nonlocal calls
                calls += 1
                if calls == 1:
                    raise sqlite3.OperationalError("database is locked")
                return orig_connect(path)

            with patch.object(imessage, "_connect_readonly", side_effect=_locked_first):
                with imessage.open_chat_db(snap_db) as ro_conn:
                    recs, _ = imessage.extract_messages(ro_conn)

            self.assertEqual([r["id"] for r in recs], ["imsg-2", "imsg-1"])

            stdout_since = StringIO()
            stderr_since = StringIO()
            with patch.object(sys, "stdout", stdout_since), patch.object(sys, "stderr", stderr_since):
                rc = imessage.main(["--db", str(db_path), "--since", "2025-10-09"])
            self.assertEqual(rc, 0)
            self.assertEqual(len(stdout_since.getvalue().splitlines()), 2)

            stderr_bad = StringIO()
            with patch.object(sys, "stderr", stderr_bad):
                rc_bad = imessage.main(["--db", str(db_path), "--since", "not-a-date"])
            self.assertEqual(rc_bad, 1)
            self.assertIn("invalid --since", stderr_bad.getvalue())

    def test_missing_db_returns_error(self) -> None:
        stderr_buf = StringIO()
        with patch.object(sys, "stderr", stderr_buf):
            rc = imessage.main(["--db", "/nonexistent/path/to/chat.db"])
        self.assertEqual(rc, 1)
        self.assertIn("Database not found", stderr_buf.getvalue())


if __name__ == "__main__":
    unittest.main()
