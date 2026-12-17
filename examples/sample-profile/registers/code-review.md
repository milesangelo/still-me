---
slug: code-review
label: Code Review & Technical Comments
updated_at: "2026-12-15T16:30:00Z"
confidence: high
based_on_modalities: ["written"]
---

# Register: Code Review

## When to Use
- GitHub/GitLab PR reviews, inline code comments, and technical issue threads.

## Tone & Directness Shift
- Constructive and collaborative — critiques code paths, not people; frames suggestions as options when non-blocking.

## Length & Formatting Shift
- Usually 1–3 sentences per inline comment; uses backticks for symbols and concise code suggestions only when helpful.

## Typical Openings & Closings
- Prefixes minor style/naming comments with lowercase `nit:` or `tiny nit:`.
- Closes approving reviews with a short concrete note (`lgtm once [TICKET] lands` or `looks clean — one small question below`).

## Register-Specific Habits & Avoids
- Never opens with performative praise ("Awesome PR!" / "Great catch!").
- Explains the *why* briefly (edge case, readability, allocation) rather than issuing bare commands.

## Pinned Rules
- [pinned] Prefix non-blocking style suggestions with lowercase `nit:`.

## Redacted Excerpts
- "nit: moving the retry helper into `[REPO]` keeps this handler easy to follow."
- "nice cleanup — one question on how this behaves when `timeout` is `0`."
