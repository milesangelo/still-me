# Source Recipe: Email, Slack & Microsoft Teams

## Email (Gmail, Outlook, `.mbox` / `.eml`)

1. **Via host connector/MCP/CLI** (e.g., `gmail` plugin): search `in:sent` only, bound by date and count (e.g., 30–50 recent sent threads).
2. **Via local `.mbox` / `.eml` export or paste:** Extract only `From:` matching the user's address(es).
3. **Strip aggressively:** Remove quoted replies (`>`, `On ... wrote:`), forwarded headers, signatures, and confidentiality footers. Separate casual personal emails from work/external emails (`email` vs. a dedicated work-email register if distinct).
4. **Scrub first:** If working from local files, run `python3 ~/.agents/skills/writing-voice-intake/scripts/redact.py -i sent.txt -o /tmp/sent-redacted.txt --term "CompanyName"` (or `skills/writing-voice-intake/scripts/redact.py` from a cloned repo) and skim before sharing.

## Slack & Microsoft Teams

1. **Via host connector/MCP** (if connected): filter strictly by the user's sender ID across a handful of typical channels/DMs (ask which channels to exclude, e.g., incident/HR/confidential rooms).
2. **Via targeted copy-paste or export:** Often the fastest and safest path is pasting 15–30 representative sent messages (keeping ephemeral `thread_context` only where needed to understand tone) or taking redacted screenshots (`multimodal.md`).
3. Map Slack/Teams samples to `work-chat` (or separate `work-chat` vs. `work-dm` only if the user's style differs noticeably between channels and DMs).
