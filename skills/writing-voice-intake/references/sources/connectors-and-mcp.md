# Source Recipe: Native MCP Servers, Connectors, Plugins & CLIs

Use whatever tools the user's host agent already provides (Codex, Cursor, Claude Code, Antigravity, etc.) — Gmail, Google Drive, Slack, Microsoft Teams, GitHub, Notion, Confluence, Jira, Linear, etc.

## Steps

1. **Ask permission & bound the query:** Confirm which connected tool(s) to query, the date window (e.g., last 3–6 months), a sample cap (e.g., 50–150 items), and any channels/folders/repos to exclude.
2. **Filter strictly to the user's authorship:**
   - Email: query `in:sent` or `from:me` (never inbox threads from others); strip quoted replies and signatures.
   - Chat (Slack / Teams): query `from:@me` or match the user's verified user ID; ignore bot notifications and thread replies by others.
   - Issue/doc trackers (GitHub / Jira / Linear / Confluence / Notion): filter by `author:<handle>` or user ID and prefer comments/descriptions over auto-generated templates.
3. **Normalize mentally & discard raw payloads:** Map fetched items into `sample-contract.md` (`source`, `modality: "written"`, `channel`, `register_hint`, `timestamp`, `text`) in memory, distill the voice rules, and record only an opaque watermark (e.g., latest `timestamp`) in `manifest.json`. Never write raw connector dumps to disk.
