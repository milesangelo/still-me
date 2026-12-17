# Source Recipe: GitHub & Git

Use standard CLIs (`gh`, `gh-axi`, `git`) or an installed GitHub MCP/plugin to pull writing authored by the user without needing an extra wrapper script.

## GitHub PRs, Reviews & Issue Comments

Confirm the user's GitHub handle and which repos/org scope are fair game (skip private/NDA repos unless the user explicitly wants them included).

Examples with `gh` (read-only):

```bash
# Recent PR titles & bodies authored by you
gh search prs --author=@me --limit 30 --json title,body,createdAt,url

# Recent issue/PR comments authored by you
gh search issues --commenter=@me --limit 30 --json title,url,updatedAt
```

For inline PR review comments on specific repos (high signal for `code-review` voice):

```bash
gh api "repos/OWNER/REPO/pulls/comments?sort=created&direction=desc&per_page=50" \
  --jq '[.[] | select(.user.login == "YOUR_HANDLE") | {created_at, body}]'
```

**Hygiene notes:**
- Ask whether PR descriptions are heavily AI-assisted; if so, rely primarily on inline PR review comments and review summaries instead.
- Strip markdown diff suggestions/code fences when analyzing prose voice, keeping only how the user frames feedback (`nit:`, directness, hedging, praise).
- Pipe through `scripts/redact.py` if pulling from private repos.

## Git Commit Messages

Useful for `code-review` / technical-summary phrasing if the user writes meaningful commit bodies:

```bash
git log --author="YOUR_NAME_OR_EMAIL" --no-merges -n 50 --pretty=format:"---%n%aI%n%s%n%b"
```

Strip `Signed-off-by:`, `Co-authored-by:`, and ticket prefixes before analyzing prose.
