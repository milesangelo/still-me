# Agent Notes

- **Conventions & limits:** Read [CONTRIBUTING.md](CONTRIBUTING.md) before editing skills, references, or fixtures.
- **Canonical synced references:** Author `profile-schema.md` and `sample-contract.md` in `skills/writing-voice-intake/references/` and copy them byte-for-byte to sibling skills (`writing-voice-translate`, `writing-voice-update`); never replace copies with `../` links across skills.
- **Standalone scripts:** Keep `imessage.py`, `redact.py`, and `scripts/validate.py` Python 3.11+ stdlib only with zero cross-imports between scripts so each runs directly from an installed skill directory.
- **Verification:** Run `python3 scripts/validate.py` and `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v` after edits.
- **Local dogfeed links:** Symlink `skills/writing-voice-{intake,translate,update}` into `~/.agents/skills/` (never install or vendor external skills into this repo).
- **Privacy:** Never read real `~/Library/Messages/chat.db`, write to `~/.config/as-if-im-writing/`, or commit personal profiles or `.jsonl` exports during development/testing; test only with synthetic fixtures in `/tmp`.
