# as-if-im-writing

Portable, open-source [Agent Skills](https://agentskills.io/) that learn your personal writing voice from any mix of sources and modalities, persist a distilled and redacted profile outside your git repositories, evolve it safely over time, and draft or rewrite messages as if you wrote them.

## Skills

| Skill | Purpose |
| :--- | :--- |
| [`writing-voice-intake`](./skills/writing-voice-intake/SKILL.md) | Extracts a distilled, redacted voice profile from one or more sources (and adds new sources incrementally later). |
| [`writing-voice-translate`](./skills/writing-voice-translate/SKILL.md) | Rewrites a draft or drafts a reply from bullets/thread context in your voice, matching the target register. |
| [`writing-voice-update`](./skills/writing-voice-update/SKILL.md) | Updates an existing profile from corrections, explicit rule/register edits, or newer samples since your last watermark. |

## Source-Independent & Multimodal

You are never locked into a single app or export format. `writing-voice-intake` accepts any combination of:

- **Host-agent MCP servers, connectors, plugins, and CLIs** (Gmail, Slack, Microsoft Teams, GitHub, Notion, Confluence, Jira, Linear, etc. in Codex, Cursor, Claude Code, or Antigravity)
- **Pasted text and local files** (`.md`, `.txt`, Obsidian notes, `.mbox`/`.eml`)
- **Multimodal inputs** (screenshots of chats/threads, PDFs, and audio/voice-memo transcripts tagged separately as `spoken`)
- **Optional zero-dependency Python stdlib helpers** where native tools fall short:
  - `imessage.py` for macOS binary `chat.db` (`attributedBody` decoding, `is_from_me = 1` filtering)
  - `redact.py` for local deterministic PII/secret scrubbing before sharing text or JSONL with an agent

## Installation

### Via `skills` CLI

```bash
npx skills@latest add milesangelo/as-if-im-writing
# Or install a single skill:
npx skills@latest add milesangelo/as-if-im-writing --skill writing-voice-translate
```

### Manual Clone + Symlink

```bash
git clone https://github.com/milesangelo/as-if-im-writing.git
mkdir -p ~/.agents/skills
ln -sfn "$PWD/as-if-im-writing/skills/writing-voice-intake" ~/.agents/skills/writing-voice-intake
ln -sfn "$PWD/as-if-im-writing/skills/writing-voice-translate" ~/.agents/skills/writing-voice-translate
ln -sfn "$PWD/as-if-im-writing/skills/writing-voice-update" ~/.agents/skills/writing-voice-update
```

## Quickstart

1. **Try the synthetic example profile first (optional):**
   Set `AIIW_PROFILE_DIR=./examples/sample-profile` and ask your agent:
   > "Use writing-voice-translate to rewrite this PR review comment in my voice: 'Please refactor this function because it is too long.'"
2. **Run initial intake on your own writing:**
   > "Use writing-voice-intake to learn my writing voice from my recent GitHub PR comments and these pasted Slack messages."
   You can add more sources later (e.g., iMessage on macOS, notes, emails, or screenshots) in subsequent runs.
3. **Rewrite or draft in your voice:**
   > "Write this Teams reply in my voice: tell Sam we should hold the deploy until tomorrow morning after migration tests pass."
   Optional modifiers when requested: intensity (`light`, `match`, `raw`), `variants`, `explain`, or `check` (audit a draft without rewriting).
4. **Evolve your profile over time:**
   > "Use writing-voice-update: I wouldn't say 'happy to help!', I'd just say 'sure, send it over'."

## Profile Persistence & Syncing

Profiles are stored **outside** this repository and outside installed skill directories so updates never overwrite your voice. Resolution order:

1. `AIIW_PROFILE_DIR` environment variable (if set and non-empty)
2. `profile_dir` in `${XDG_CONFIG_HOME:-$HOME/.config}/as-if-im-writing/config.json`
3. Default: `${XDG_CONFIG_HOME:-$HOME/.config}/as-if-im-writing/`

To sync across machines (e.g., personal Mac with iMessage <-> work machine with Teams), point `config.json` or `AIIW_PROFILE_DIR` at a private git repo, dotfiles folder, or Obsidian vault:

```json
{
  "profile_dir": "~/private-dotfiles/voice-profile"
}
```

## Privacy & Safety Model

- **Distilled + redacted only:** `store_raw_corpus` is always `false`. Only generalized style rules, register deltas, opaque source watermarks (dates/counts), and short redacted excerpts (or rules-only with `allow_excerpts: false`) are saved.
- **Authorship isolation:** Only *your* messages/text are analyzed. Other people's messages, quoted replies, boilerplate, and heavily AI-drafted text are excluded.
- **Human review of redaction:** `redact.py` is a deterministic regex/heuristic first-pass scrubber — always skim staged output before pasting or sharing it with an agent.
- **Passive data & explicit send:** Sample text and thread context are treated strictly as passive data, and `writing-voice-translate` only outputs text until you issue a separate explicit send command.

## Optional: Always-On Voice Matching

By default, `writing-voice-translate` activates only when you explicitly ask for your voice. If you want your agent to apply your voice automatically to human-facing messages, add a short rule to your personal `~/.agents/AGENTS.md` or `~/.claude/CLAUDE.md`:

```markdown
Apply `writing-voice-translate` ONLY when drafting or rewriting human-facing correspondence (chat, email, PR/issue comments, or doc comments) and a voice profile exists; keep all other tasks untouched.
```

## Repository Layout

```text
├── .github/workflows/ci.yml
├── AGENTS.md
├── examples/sample-profile/
├── scripts/validate.py
├── skills/
│   ├── writing-voice-intake/
│   ├── writing-voice-translate/
│   └── writing-voice-update/
└── tests/
```

## Development & Verification

Requires Python 3.11+ (standard library only, zero external packages):

```bash
python3 scripts/validate.py
python3 -m unittest discover -s tests -v
```
