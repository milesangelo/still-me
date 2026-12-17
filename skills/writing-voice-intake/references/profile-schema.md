# Voice Profile Schema & Storage Resolution

This document defines where a user's personal voice profile lives and the exact layout of its files. Profiles always live **outside** any skill installation directory and outside public repositories.

## 1. Profile Directory Resolution Order

Resolve `<profile_dir>` in this exact order:

1. **`AIIW_PROFILE_DIR` environment variable** — if set and non-empty, expand `~` and use it.
2. **Pointer file `${XDG_CONFIG_HOME:-$HOME/.config}/as-if-im-writing/config.json`** — if present and contains a non-empty `"profile_dir"` string, expand `~`; if relative, resolve against `config.json`'s parent directory.
3. **Default XDG directory** — `${XDG_CONFIG_HOME:-$HOME/.config}/as-if-im-writing/`.

Store real personal profiles outside cloned skill/public repositories (only inside a repo if the user explicitly points `AIIW_PROFILE_DIR` or `config.json` at their own private repository).

### Optional `config.json` Format

```json
{
  "profile_dir": "~/private-dotfiles/voice-profile"
}
```

## 2. Directory Layout

```text
<profile_dir>/
├── manifest.json
├── base.md
├── changelog.md
└── registers/
    ├── casual-chat.md
    ├── work-chat.md
    ├── code-review.md
    └── ...
```

Create only the `registers/<slug>.md` files that are backed by real user samples or explicitly requested by the user.

## 3. `manifest.json` Schema

`manifest.json` uses JSON (zero-dependency friendly) and stores metadata, channel aliases, privacy preferences, and **opaque ingestion watermarks** (never raw messages or contact names).

```json
{
  "schema_version": "1",
  "owner_label": "alex",
  "created_at": "2026-12-16T18:00:00Z",
  "updated_at": "2026-12-16T18:00:00Z",
  "privacy": {
    "allow_excerpts": true,
    "store_raw_corpus": false
  },
  "preferences": {
    "default_intensity": "match",
    "keep_quirks": ["lowercase casual openings", "em-dashes"],
    "drop_quirks": ["typos", "double exclamation marks"]
  },
  "register_aliases": {
    "imessage": "casual-chat",
    "sms": "casual-chat",
    "whatsapp": "casual-chat",
    "signal": "casual-chat",
    "slack": "work-chat",
    "teams": "work-chat",
    "discord": "work-chat",
    "github-pr": "code-review",
    "pr-review": "code-review",
    "gitlab-mr": "code-review",
    "gmail": "email",
    "outlook": "email",
    "confluence": "docs-comment",
    "jira": "docs-comment",
    "linear": "docs-comment",
    "notion": "docs-comment"
  },
  "registers": ["casual-chat", "code-review"],
  "sources": [
    {
      "id": "src-001",
      "source": "imessage",
      "modality": "written",
      "ingested_at": "2026-12-16T18:00:00Z",
      "date_range": {
        "from": "2026-06-01T00:00:00Z",
        "to": "2026-12-15T23:10:00Z"
      },
      "sample_count": 140,
      "registers_updated": ["casual-chat"],
      "watermark": "2026-12-15T23:10:00Z"
    }
  ]
}
```

### Invariants

- `privacy.store_raw_corpus` MUST always be `false`.
- `preferences.default_intensity` is `"light"` | `"match"` (default) | `"raw"`, setting the baseline intensity when the user does not specify one per request.
- `registers` MUST list every `<slug>` present under `registers/<slug>.md` (all lowercase kebab-case `^[a-z0-9]+(-[a-z0-9]+)*$`).
- `register_aliases` maps tool/channel names to tool-agnostic register slugs; update it whenever a user adds a custom channel or register.
- `sources[*].watermark` holds an opaque cursor (timestamp, commit SHA, or page/date marker) so incremental refreshes do not double-count earlier samples. Never put raw text, emails, phone numbers, or contact identifiers inside `manifest.json`.

## 4. `base.md` Structure

Target `<= 150` lines. Captures universal habits that apply across all writing unless a register overrides them.

```markdown
---
schema_version: "1"
updated_at: "2026-12-16T18:00:00Z"
confidence: medium
---

# Base Voice

## Core Voice
- ...

## Cadence & Structure
- ...

## Word Choice & Phrasing
- ...

## Mechanics & Formatting
- ...

## Never Say (Anti-Patterns)
- ...

## Pinned Rules
- [pinned] ...

## Redacted Anchor Excerpts
- ...
```

- `confidence`: `low` | `medium` | `high` (use `low` when total input is sparse, e.g., `< 10` short messages or `< 300` words).
- Omit or leave `## Redacted Anchor Excerpts` empty when `privacy.allow_excerpts` is `false`.
- Add an optional `## Spoken vs. Written Notes` section only if `spoken` audio/transcript samples were ingested, capturing vocabulary/directness observations without forcing spoken filler or punctuation onto written output.

## 5. `registers/<slug>.md` Structure

Target `<= 120` lines per file. Captures **only deltas from `base.md`** for a specific communication mode.

Suggested tool-agnostic archetypes (not mandatory — use whatever matches the user's writing):
- `casual-chat` (texts, DMs with friends/family)
- `work-chat` (Slack, Teams, Discord at work)
- `code-review` (PR reviews, inline code comments, issue triage)
- `email` (Gmail, Outlook, external messages)
- `docs-comment` (Confluence, Notion, Jira, Linear, Google Docs comments)
- `long-form` (notes, RFCs, blog posts, design docs)

```markdown
---
slug: code-review
label: Code Review & Technical Comments
updated_at: "2026-12-16T18:00:00Z"
confidence: high
based_on_modalities: ["written"]
---

# Register: Code Review

## When to Use
- ...

## Tone & Directness Shift
- ...

## Length & Formatting Shift
- ...

## Typical Openings & Closings
- ...

## Register-Specific Habits & Avoids
- ...

## Pinned Rules
- [pinned] ...

## Redacted Excerpts
- ...
```

- `based_on_modalities`: non-empty subset of `["written", "screenshot", "spoken"]` reflecting the samples that informed this register.
- Omit or leave `## Redacted Excerpts` empty when `privacy.allow_excerpts` is `false`.

## 6. `changelog.md` Format

Reverse-chronological (newest entry at the top). Concise bullets describing what changed and why, with **zero unredacted quotes or raw personal data**.

```markdown
# Voice Profile Changelog

## 2026-12-16 — update — Refined code-review openings
- Added rule to skip "Great catch!" preambles and lead with the concrete suggestion.
- Pinned lowercase `nit:` prefix preference in `registers/code-review.md`.

## 2026-12-15 — intake — Initial profile from iMessage and GitHub PRs
- Created `base.md`, `registers/casual-chat.md`, and `registers/code-review.md`.
```

## 7. Pinning Convention

Any rule placed under `## Pinned Rules` or prefixed with `[pinned]` is explicitly locked by the user. Automated merges and incremental refreshes MUST NOT overwrite, soften, or delete a pinned rule without surfacing the conflict and getting explicit user confirmation first.
