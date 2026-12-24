# E-GEO Documentation Site

Astro Starlight site for [egeoagents.com](https://egeoagents.com), deployable to Cloudflare Pages.

## Commands

| Command | Action |
|---|---|
| `npm install` | Install dependencies |
| `npm run dev` | Local dev server at `localhost:4321` |
| `npm run build` | Build production site to `./dist/` |
| `./verify.sh` | Post-build checks (routes, llms.txt, JSON-LD, sitemap) |

## Build flags

| Variable | `true` publishes |
|---|---|
| `PUBLIC_AUDIT_ENABLED` | The free URL audit form on `/`, `/docs/url-audit/`, its sidebar entry and its `llms.txt` line |
| `PUBLIC_APP_ENABLED` | The hosted app: `/pricing/`, `/docs/cloud/`, their sidebar entries and `llms.txt`/`llms-full.txt` lines, the landing section and links, and the audit report's "Track this page weekly" link |

Each part is built only when its variable is exactly `true`. `.github/workflows/site.yml` sets `PUBLIC_AUDIT_ENABLED`; `PUBLIC_APP_ENABLED` is unset there, so the hosted app's pages stay out until the owner adds `PUBLIC_APP_ENABLED: 'true'` at launch. Run `./verify.sh` with the same variables as the build: it checks that each part matches its flag.

Content lives in `src/content/docs/`. `public/llms.txt` and `public/llms-full.txt` follow the [llmstxt.org](https://llmstxt.org/) spec.
