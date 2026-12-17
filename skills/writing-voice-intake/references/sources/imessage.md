# Source Recipe: macOS iMessage (`chat.db`)

macOS stores iMessages in `~/Library/Messages/chat.db` with newer message bodies encoded inside binary `NSAttributedString` `typedstream` blobs (`attributedBody`) rather than plain SQLite text. Use the bundled read-only extractor [scripts/imessage.py](../../scripts/imessage.py) piped into [scripts/redact.py](../../scripts/redact.py).

## Prerequisites

- macOS with Messages history in `~/Library/Messages/chat.db`.
- Your terminal app must have **Full Disk Access** (`System Settings -> Privacy & Security -> Full Disk Access`).

## Recommended Workflow

Run locally in a terminal (defaults to `~/.agents/skills/writing-voice-intake/scripts/`; swap in `skills/writing-voice-intake/scripts/` if running from a cloned repo). Outputs are written with `0600` permissions outside any git repository:

```bash
python3 ~/.agents/skills/writing-voice-intake/scripts/imessage.py \
  --since 2026-01-01 \
  --limit 200 \
  --max-per-chat 20 \
  --exclude-chat "bank" \
  | python3 ~/.agents/skills/writing-voice-intake/scripts/redact.py \
      --jsonl \
      --term "MyName" \
      --term "PartnerName" \
      -o /tmp/imessage-samples.jsonl
```

1. **Skim `/tmp/imessage-samples.jsonl` yourself** to verify no sensitive names, addresses, or private anecdotes slipped past regex redaction.
2. Pass `/tmp/imessage-samples.jsonl` into `writing-voice-intake` (or paste a subset).
3. **Delete `/tmp/imessage-samples.jsonl` immediately after intake finishes:** `rm -f /tmp/imessage-samples.jsonl`.

## Notes on Safety & Guarantees

- `imessage.py` opens `chat.db` read-only (`is_from_me = 1` only), skips tapbacks, system items, audio messages, empty/retracted items, and pure URLs by default, and **never** emits `chat_identifier`, `display_name`, or `handle_id` into JSONL or stderr.
- If `chat.db` is locked by Messages.app, it copies `chat.db` (plus `-wal` and `-shm`) into a `0700` temporary directory, reads it, and cleans up automatically.
