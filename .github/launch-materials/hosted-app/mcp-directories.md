# MCP Registry and MCP directories (DRAFT)

The hosted app serves MCP at `https://app.egeoagents.com/mcp`, over Streamable HTTP, with a bearer token from the account page.

**What it needs.** It is useful only with an E-GEO Pro account or a self-hosted instance. Say so in every listing.

## Listing copy

**Name:** E-GEO

**Short description (one line):** AI-search citation data for your site: visibility, share of voice and fidelity-checked fixes from ChatGPT, Perplexity, Gemini and Google AI Overviews.

**Long description:**

> Read your E-GEO projects from an AI assistant. E-GEO checks weekly whether ChatGPT, Perplexity, Gemini and Google AI Overviews cite your site for the prompts you track. It compares you with your competitors and offers section rewrites that pass a deterministic fidelity check.
>
> The MCP server exposes the same data as the REST API:
> - **Visibility.** Citation and visibility rates, share of voice and position per engine and competitor. Each comes with its sample size (k/n), a 95% interval and the missing answers.
> - **Answers.** The latest answers for a prompt, with the URLs and domains they cite.
> - **Runs.** Recent runs, and queuing a manual run within the plan's limits.
> - **Fixes.** The candidate prompts, requested fixes, and one fix's proposed text. The text appears only if the fix passed the fidelity check. Once a fix is deployed, the fix also carries an observational before/after comparison.
>
> Each token reads only its own account's data. The server and the rest of the app are MIT-licensed and self-hostable: https://github.com/mverab/eGEOagents

**Tools:**
- `list_projects`
- `get_project`
- `get_visibility`
- `get_prompt_answers`
- `list_runs`
- `queue_run`
- `list_fixes`
- `get_fix`
- `request_fix`

**Auth:** `Authorization: Bearer egeo_...`. Create a token on the account page at app.egeoagents.com. It is shown once and can be revoked.

**Transport:** Streamable HTTP, stateless, JSON responses. Protocol versions 2025-03-26, 2025-06-18 and 2025-11-25.

**Categories:** SEO, Marketing, Analytics, Search

## Client setup

Claude Code:

```bash
claude mcp add --transport http egeo https://app.egeoagents.com/mcp --header "Authorization: Bearer egeo_..."
```

For clients that take a server URL and headers in JSON:

```json
{
  "mcpServers": {
    "egeo": {
      "url": "https://app.egeoagents.com/mcp",
      "headers": { "Authorization": "Bearer egeo_..." }
    }
  }
}
```

Check each client's current docs: the key names for remote servers differ between clients.

## Where to list it

| Directory | How | Notes |
|---|---|---|
| Official MCP Registry | `server.json` with a `remotes` entry (type `streamable-http`, the URL and the `Authorization` header), published with the registry's publisher CLI | Pick the namespace first: `io.github.mverab/...` (GitHub sign-in) or `com.egeoagents/...` (DNS verification). Use the schema version current on the day; it has changed before |
| Directories that index public MCP servers | Submit the repository URL and the listing copy above | Each has its own form; some read the registry |

Before submitting anywhere:
- **App is live.** The app is live and `/mcp` answers an `initialize` request with a valid token.
- **Docs are live.** `/docs/cloud/#api-and-mcp-access` is live, which needs the site flag on.
- **Copy matches.** The listing copy matches the tool list in `cloud/mcp.py` on the day.
