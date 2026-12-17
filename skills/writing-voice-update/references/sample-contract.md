# Normalized Sample Contract (Source-Agnostic & Multimodal)

`writing-voice-intake` and incremental `writing-voice-update` runs accept **any** combination of sources and modalities through one conceptual contract. Users are never forced into a specific tool, export, or preprocessing script.

## 1. Three Direct Intake Paths

1. **Inline paste or local files:** Plain text, `.md`, `.txt`, or exported logs pasted directly into chat or read from disk.
2. **Host-agent native tools & multimodal attachments:** Live reads from MCP servers, connectors, plugins, or CLIs available in the user's environment (Codex, Cursor, Claude Code, Antigravity), plus images/screenshots, PDFs, or audio/transcripts — mapped conceptually into the fields below without requiring JSONL conversion.
3. **Normalized JSONL (UTF-8, one JSON object per line):** Used by deterministic local helper scripts (such as `imessage.py` and `redact.py`) or custom user adapters.

## 2. Normalized JSONL Record Schema

| Field | Required | Type | Notes |
| :--- | :--- | :--- | :--- |
| `text` | Yes | `string` | Non-empty text authored **strictly by the user**. |
| `id` | No | `string` | Opaque local identifier (e.g., `imsg-1042`). Never a phone/email/handle. |
| `source` | No | `string` | Origin label: `imessage`, `github`, `gmail`, `teams`, `slack`, `obsidian`, `paste`, `screenshot`, etc. |
| `modality` | No | `string` | `"written"` (default), `"spoken"`, or `"screenshot"`. |
| `channel` | No | `string` | Specific surface, e.g., `github-pr`, `imessage`, `teams`, `confluence`. |
| `register_hint` | No | `string` | Target register slug hint, e.g., `casual-chat`, `work-chat`, `code-review`, `email`, `docs-comment`, `long-form`. |
| `audience` | No | `string` | Optional relationship context (`friend`, `peer`, `manager`, `external`, `public`). |
| `timestamp` | No | `string` | ISO-8601 UTC timestamp (`YYYY-MM-DDTHH:MM:SSZ`). |
| `thread_context` | No | `string` | Ephemeral summary/snippet of what the user was replying to. **Used only to interpret tone/intent; never analyzed as the user's voice and never saved.** |

### Example JSONL Lines

```json
{"id": "imsg-101", "source": "imessage", "modality": "written", "channel": "imessage", "register_hint": "casual-chat", "timestamp": "2026-12-10T18:22:00Z", "text": "yeah down for 7 — just grab whatever tacos look good"}
{"id": "gh-204", "source": "github", "modality": "written", "channel": "github-pr", "register_hint": "code-review", "timestamp": "2026-12-11T15:04:00Z", "text": "nit: this works, though moving the retry loop into `[REPO]` client keeps the handler readable"}
```

## 3. Modality Weighting Rules

Tagging modality ensures spoken speech patterns or screenshot UI chrome never corrupt written style:

- **`written`**: Primary signal. Shapes vocabulary, cadence, openings/closings, punctuation, capitalization, emoji/reaction habits, and formatting.
- **`screenshot`**: Treat like `written` **after** isolating only the user's bubbles/comments (confirming sender identity or bubble side if ambiguous) and stripping timestamps, UI buttons, and quoted headers.
- **`spoken`** (voice memos, meeting transcripts, dictated notes): Shapes vocabulary, phrasing, idioms, and directness, and populates `## Spoken vs. Written Notes` in `base.md`. **Do not** transfer transcript artifacts, filler words (`um`, `uh`, `like`), run-on sentence boundaries, or auto-punctuation onto written registers unless the user explicitly asks to preserve them.

## 4. Standard Redaction Placeholders

When scrubbing samples (either manually or via `redact.py`) and when storing redacted excerpts in `base.md` or `registers/*.md`, use these consistent tokens:

- `[NAME]` — people's names or @handles
- `[EMAIL]` — email addresses
- `[PHONE]` — phone numbers
- `[URL]` — links / internal URLs
- `[IP]` — IPv4 / network addresses
- `[LOCAL_PATH]` — local filesystem paths (`/Users/...`, `/home/...`, `C:\Users\...`)
- `[REPO]` — private repository names
- `[PROJECT]` — internal project/product names
- `[TICKET]` — issue/ticket identifiers
- `[COMPANY]` — employer or customer names
- `[REDACTED]` — custom sensitive terms
- `[REDACTED_ID]` — SSNs, payment card numbers, or account IDs
- `[REDACTED_SECRET]` — API keys, passwords, credential assignments
- `[REDACTED_TOKEN]` — Bearer tokens, JWTs
- `[REDACTED_KEY]` — private key blocks
