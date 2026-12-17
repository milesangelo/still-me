#!/usr/bin/env python3
"""Read-only extractor for macOS Messages chat.db into normalized voice JSONL."""

from __future__ import annotations

import argparse
from collections import defaultdict
from contextlib import contextmanager
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import sys
import tempfile
from typing import Iterator
from urllib.parse import quote

APPLE_EPOCH_OFFSET = 978307200
DEFAULT_DB = Path("~/Library/Messages/chat.db")
PURE_URL_RE = re.compile(r"^https?://\S+$", re.IGNORECASE)
SLUG_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")


def decode_attributed_body(blob: bytes | bytearray | memoryview | None) -> str | None:
    """Decode plain text from an Apple NSAttributedString typedstream blob."""
    if not blob:
        return None
    data = bytes(blob)
    ns_idx = data.find(b"NSString")
    if ns_idx == -1:
        ns_idx = data.find(b"NSMutableString")
    if ns_idx == -1:
        return None
    marker_idx = data.find(b"\x84\x01+", ns_idx, ns_idx + 40)
    if marker_idx == -1:
        return None

    pos = marker_idx + 3
    if pos >= len(data):
        return None

    length_byte = data[pos]
    pos += 1

    if length_byte < 0x80:
        byte_len = length_byte
    elif length_byte == 0x81:
        if pos + 2 > len(data):
            return None
        byte_len = int.from_bytes(data[pos : pos + 2], "little", signed=False)
        pos += 2
    elif length_byte == 0x82:
        if pos + 4 > len(data):
            return None
        byte_len = int.from_bytes(data[pos : pos + 4], "little", signed=False)
        pos += 4
    else:
        return None

    if byte_len <= 0 or pos + byte_len > len(data):
        return None

    raw_bytes = data[pos : pos + byte_len]
    return raw_bytes.decode("utf-8", errors="replace")


def clean_text(raw: str | None) -> str:
    """Normalize extracted message text by removing Apple object placeholders."""
    if not raw:
        return ""
    return raw.replace("\ufffc", "").replace("\x00", "").strip()


def apple_date_to_unix(raw: int | float | None) -> float | None:
    """Convert macOS Apple epoch timestamp (seconds or nanoseconds) to Unix seconds."""
    if raw is None:
        return None
    value = float(raw)
    if value <= 0:
        return None
    if abs(value) > 10**12:
        value /= 1_000_000_000.0
    return value + APPLE_EPOCH_OFFSET


def unix_to_iso_utc(unix_ts: float | None) -> str | None:
    """Format a Unix timestamp as ISO-8601 UTC string ending in Z."""
    if unix_ts is None:
        return None
    dt = datetime.fromtimestamp(unix_ts, tz=timezone.utc).replace(microsecond=0)
    return dt.isoformat().replace("+00:00", "Z")


def parse_since(value: str) -> float:
    """Parse YYYY-MM-DD or ISO-8601 timestamp into Unix epoch seconds (UTC)."""
    text = value.strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        dt = datetime.strptime(text, "%Y-%m-%d").replace(tzinfo=timezone.utc)
        return dt.timestamp()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    dt = datetime.fromisoformat(text)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.timestamp()


# Intentionally duplicated (no cross-import with redact.py) so each script runs standalone.
def _inside_git_repo(path: Path) -> bool:
    """Return True if target path lies inside a git repository working tree."""
    resolved = path.expanduser().resolve()
    for parent in [resolved.parent, *resolved.parent.parents]:
        if (parent / ".git").exists():
            return True
    return False


def write_secure_output(path: Path, content: str) -> None:
    """Write output file with 0600 permissions and warn if inside a git repository."""
    if _inside_git_repo(path):
        print(
            f"Warning: writing staged samples inside a git repository ({path}); "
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


def _connect_readonly(db_path: Path) -> sqlite3.Connection:
    uri = f"file:{quote(str(db_path))}?mode=ro"
    return sqlite3.connect(uri, uri=True, timeout=2.0)


@contextmanager
def open_chat_db(db_path: Path) -> Iterator[sqlite3.Connection]:
    """Open chat.db read-only, copying DB + WAL/SHM to a 0700 tempdir if locked."""
    expanded = db_path.expanduser()
    if not expanded.exists():
        raise FileNotFoundError(f"Database not found: {expanded}")

    conn: sqlite3.Connection | None = None
    try:
        conn = _connect_readonly(expanded)
        conn.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone()
    except PermissionError as exc:
        if conn is not None:
            conn.close()
        raise PermissionError(
            f"Permission denied reading {expanded}. On macOS, grant Full Disk Access "
            "to your terminal in System Settings -> Privacy & Security."
        ) from exc
    except sqlite3.OperationalError as exc:
        if conn is not None:
            conn.close()
        msg = str(exc).lower()
        if "unable to open" in msg or "authorization" in msg or "not permitted" in msg:
            raise PermissionError(
                f"Cannot open {expanded} ({exc}). On macOS, grant Full Disk Access "
                "to your terminal in System Settings -> Privacy & Security."
            ) from exc
        if "locked" not in msg and "busy" not in msg:
            raise
    else:
        try:
            yield conn
        finally:
            conn.close()
        return

    with tempfile.TemporaryDirectory(prefix="still_me_imsg_") as tmpdir:
        os.chmod(tmpdir, 0o700)
        tmp_db = Path(tmpdir) / expanded.name
        shutil.copy2(expanded, tmp_db)
        os.chmod(tmp_db, 0o600)
        for suffix in ("-wal", "-shm"):
            sidecar = Path(f"{expanded}{suffix}")
            if sidecar.exists():
                tmp_sidecar = Path(f"{tmp_db}{suffix}")
                shutil.copy2(sidecar, tmp_sidecar)
                os.chmod(tmp_sidecar, 0o600)
        # Open the isolated temporary copy normally so SQLite can recover -wal cleanly.
        tmp_conn = sqlite3.connect(str(tmp_db), timeout=2.0)
        try:
            yield tmp_conn
        finally:
            tmp_conn.close()


def _build_message_query(conn: sqlite3.Connection) -> str:
    """Build a schema-defensive SELECT over message + optional chat tables."""
    cols = {row[1] for row in conn.execute("PRAGMA table_info(message)").fetchall()}
    tables = {
        row[0]
        for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
    }

    has_chat_join = {"chat", "chat_message_join"}.issubset(tables)
    chat_cols: set[str] = set()
    if has_chat_join:
        chat_cols = {row[1] for row in conn.execute("PRAGMA table_info(chat)").fetchall()}

    select_parts = [
        "m.ROWID AS rowid",
        "m.text AS text" if "text" in cols else "NULL AS text",
        "m.attributedBody AS attributed_body"
        if "attributedBody" in cols
        else "NULL AS attributed_body",
        "m.date AS msg_date" if "date" in cols else "NULL AS msg_date",
    ]

    if has_chat_join:
        join_sql = (
            "LEFT JOIN chat_message_join cmj ON cmj.message_id = m.ROWID "
            "LEFT JOIN chat c ON c.ROWID = cmj.chat_id"
        )
        select_parts.extend(
            [
                "cmj.chat_id AS chat_id",
                "c.chat_identifier AS chat_identifier"
                if "chat_identifier" in chat_cols
                else "NULL AS chat_identifier",
                "c.display_name AS display_name"
                if "display_name" in chat_cols
                else "NULL AS display_name",
            ]
        )
    else:
        join_sql = ""
        select_parts.extend(
            [
                "NULL AS chat_id",
                "NULL AS chat_identifier",
                "NULL AS display_name",
            ]
        )

    where_clauses = ["m.is_from_me = 1"]
    for zero_col in (
        "associated_message_type",
        "item_type",
        "is_audio_message",
        "is_empty",
        "date_retracted",
    ):
        if zero_col in cols:
            where_clauses.append(f"(m.{zero_col} IS NULL OR m.{zero_col} = 0)")

    order_sql = "ORDER BY m.date DESC, m.ROWID DESC" if "date" in cols else "ORDER BY m.ROWID DESC"
    return (
        f"SELECT {', '.join(select_parts)} FROM message m "
        f"{join_sql} WHERE {' AND '.join(where_clauses)} {order_sql}"
    )


def extract_messages(
    conn: sqlite3.Connection,
    *,
    since_unix: float | None = None,
    limit: int = 200,
    min_len: int = 12,
    max_per_chat: int = 25,
    exclude_chats: list[str] | None = None,
    register: str = "casual-chat",
    keep_urls: bool = False,
) -> tuple[list[dict[str, object]], int]:
    """Extract authored messages from chat.db connection into normalized records."""
    query = _build_message_query(conn)
    excludes = [pattern.lower() for pattern in (exclude_chats or []) if pattern]
    per_chat_counts: dict[int, int] = defaultdict(int)
    seen_rowids: set[int] = set()
    records: list[dict[str, object]] = []
    excluded_count = 0

    for row in conn.execute(query):
        rowid, raw_text, attributed_body, msg_date, chat_id, chat_ident, display_name = row
        if rowid in seen_rowids:
            continue
        seen_rowids.add(rowid)

        if excludes:
            haystack = f"{chat_ident or ''}\n{display_name or ''}".lower()
            if any(pat in haystack for pat in excludes):
                excluded_count += 1
                continue

        unix_ts = apple_date_to_unix(msg_date)
        if since_unix is not None and (unix_ts is None or unix_ts < since_unix):
            continue

        body = clean_text(raw_text)
        if not body:
            body = clean_text(decode_attributed_body(attributed_body))

        if len(body) < min_len:
            continue
        if not keep_urls and PURE_URL_RE.match(body):
            continue

        if chat_id is not None:
            if per_chat_counts[int(chat_id)] >= max_per_chat:
                continue
            per_chat_counts[int(chat_id)] += 1

        record: dict[str, object] = {
            "id": f"imsg-{rowid}",
            "source": "imessage",
            "modality": "written",
            "channel": "imessage",
            "register_hint": register,
        }
        iso_ts = unix_to_iso_utc(unix_ts)
        if iso_ts is not None:
            record["timestamp"] = iso_ts
        record["text"] = body

        records.append(record)
        if len(records) >= limit:
            break

    return records, excluded_count


def _positive_int(value: str) -> int:
    parsed = int(value)
    if parsed < 1:
        raise argparse.ArgumentTypeError("must be >= 1")
    return parsed


def _valid_slug(value: str) -> str:
    if not SLUG_RE.fullmatch(value):
        raise argparse.ArgumentTypeError("must be lowercase kebab-case (a-z, 0-9, -)")
    return value


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Read-only macOS iMessage extractor producing normalized voice JSONL."
    )
    parser.add_argument(
        "--db",
        type=Path,
        default=DEFAULT_DB,
        help="Path to Messages chat.db (default: ~/Library/Messages/chat.db)",
    )
    parser.add_argument(
        "--since",
        type=str,
        default=None,
        help="Only include messages on/after YYYY-MM-DD or ISO-8601 timestamp",
    )
    parser.add_argument(
        "--limit",
        type=_positive_int,
        default=200,
        help="Maximum messages to emit (default: 200)",
    )
    parser.add_argument(
        "--min-len",
        type=_positive_int,
        default=12,
        help="Minimum cleaned message length in characters (default: 12)",
    )
    parser.add_argument(
        "--max-per-chat",
        type=_positive_int,
        default=25,
        help="Maximum messages emitted per chat thread (default: 25)",
    )
    parser.add_argument(
        "--exclude-chat",
        action="append",
        default=[],
        help="Repeatable case-insensitive substring matching chat identifier or display name",
    )
    parser.add_argument(
        "--register",
        type=_valid_slug,
        default="casual-chat",
        help="register_hint slug written to each JSONL record (default: casual-chat)",
    )
    parser.add_argument(
        "--keep-urls",
        action="store_true",
        help="Keep messages that consist solely of a single URL",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=None,
        help="Write JSONL to PATH with 0600 permissions instead of stdout",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    since_unix: float | None = None
    if args.since:
        try:
            since_unix = parse_since(args.since)
        except ValueError as exc:
            print(f"Error: invalid --since value: {exc}", file=sys.stderr)
            return 1

    try:
        with open_chat_db(args.db) as conn:
            records, excluded_count = extract_messages(
                conn,
                since_unix=since_unix,
                limit=args.limit,
                min_len=args.min_len,
                max_per_chat=args.max_per_chat,
                exclude_chats=args.exclude_chat,
                register=args.register,
                keep_urls=args.keep_urls,
            )
    except (FileNotFoundError, PermissionError, sqlite3.Error) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    output_text = "".join(json.dumps(rec, ensure_ascii=False) + "\n" for rec in records)
    if args.output is not None:
        write_secure_output(args.output, output_text)
    else:
        sys.stdout.write(output_text)

    timestamps = [str(r["timestamp"]) for r in records if "timestamp" in r]
    if timestamps:
        date_summary = f"{min(timestamps)} .. {max(timestamps)}"
    else:
        date_summary = "n/a"

    print(
        f"imessage.py: extracted={len(records)} excluded_by_chat_filter={excluded_count} "
        f"date_range={date_summary}",
        file=sys.stderr,
    )
    if args.output is not None:
        print(
            "Reminder: skim the staged file, pass it through redact.py, and delete it after intake.",
            file=sys.stderr,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
