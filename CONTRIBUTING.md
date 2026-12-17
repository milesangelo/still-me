# Contributing to `as-if-im-writing`

Thanks for contributing! This repository follows the [agentskills.io](https://agentskills.io/) open specification and keeps every skill self-contained and zero-dependency.

## Core Rules

1. **Skill directory structure, `SKILL.md` limits & `README.md` index:**
   - Each skill lives at `skills/<skill-name>/SKILL.md`.
   - YAML `name` must match `<skill-name>` exactly (`a-z`, `0-9`, `-` only, max 64 chars).
   - `description` must be non-empty, `<= 1024` chars, and YAML-safe (quote any scalar containing `": "` or starting with YAML indicator characters).
   - Keep `SKILL.md` concise (`<= 500` lines); push deep guidance into `references/`.
   - Every relative Markdown link inside `skills/<name>/` must resolve strictly inside `skills/<name>/` (no `../` links to other skills or the repo root) so `npx skills add` works per-skill.
   - `README.md` must link every skill under `skills/` to `./skills/<skill-name>/SKILL.md`.

2. **Keep synced reference files identical:**
   - `profile-schema.md` is authored canonically in `skills/writing-voice-intake/references/profile-schema.md` and copied byte-for-byte into `writing-voice-translate` and `writing-voice-update`.
   - `sample-contract.md` is authored canonically in `skills/writing-voice-intake/references/sample-contract.md` and copied byte-for-byte into `writing-voice-update`.
   - `python3 scripts/validate.py` verifies exact parity and prints the `cp` commands if copies drift.

3. **Adding source support (recipes vs. scripts):**
   - Prefer concise Markdown recipes under `skills/writing-voice-intake/references/sources/` that leverage native MCP/connectors/plugins, exports, multimodal inputs, or standard CLIs (`gh`, `git`).
   - Only propose a new helper script under `scripts/` when a source uses a local binary or non-trivial format that agents cannot read cleanly without deterministic decoding.
   - Scripts must use Python 3.11+ standard library only, operate read-only on source data, and remain standalone (no cross-imports between `imessage.py` and `redact.py`) so each runs directly from an installed skill directory.

4. **Privacy in PRs and fixtures:**
   - Never commit real personal writing samples, voice profiles, emails, phone numbers, internal URLs, or credentials.
   - Use clearly synthetic data for tests and `examples/`.

## Running Checks

```bash
python3 scripts/validate.py
python3 -m unittest discover -s tests -v
```
