# Source Recipe: Docs, Comments & Personal Notes

Covers zero-setup pasted text, local Markdown/Obsidian notes, and comment-heavy work tools (Confluence, Notion, Jira, Linear, Google Docs).

## Personal Notes & Obsidian Vaults

- Ask the user to select specific folders/files (e.g., essays, blog drafts, journal reflections) rather than scanning an entire vault blindly.
- Note that private scratch notes often skew **more fragmented and exploratory** than messages sent to other people. Ask whether the user wants notes to inform `long-form` / `base` vocabulary only, or also casual structure.
- Exclude clipped web articles, AI-generated summaries, and third-party quotes inside notes.

## Confluence, Notion, Jira & Linear

- Focus on **comments, RFC feedback, and hand-written ticket updates** rather than rigid issue templates.
- Map collaborative doc/ticket feedback to `docs-comment` (and standalone RFCs/design docs to `long-form` if distinct).
- Redact internal project codenames, customer names, ticket keys (`[TICKET]`), and internal URLs (`[URL]`) via `scripts/redact.py --term ...` before persisting excerpts.

## Direct Copy-Paste (Fastest Universal Path)

When no connector or export is convenient, ask the user to paste 10–30 messages or paragraphs they wrote themselves, labeled roughly by context (e.g., "casual texts", "Teams with peers", "PR comments", "client emails").
