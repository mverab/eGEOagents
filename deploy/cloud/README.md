# Hosted app: deploy and run

Runbook for the hosted app in `cloud/` (`openspec/changes/add-hosted-app`). The app has two processes from the same code: **web** (`python -m cloud web`) and **worker** (`python -m cloud worker`). Both use one SQLite file.

```
browser ──HTTPS──▶ Cloudflare ──Tunnel──▶ cloudflared ──▶ web :8000 ─┐
                                                                     ├─ cloud.sqlite3 (WAL)
                                          worker (weekly runs, fixes, emails) ─┘
Stripe ──webhook──▶ https://app.egeoagents.com/stripe/webhook
```

- **No published ports.** The only way in is the tunnel. Never publish port 8000.
- **State:** one SQLite file, with nightly verified backups (14 kept).

## What the owner provides before launch

| Item | Where it goes |
|---|---|
| Stripe account: product "Pro" with a monthly price, Customer Portal enabled, webhook endpoint `https://app.egeoagents.com/stripe/webhook` with the events below | `STRIPE_SECRET_KEY`, `STRIPE_PRICE_ID`, `STRIPE_WEBHOOK_SECRET` |
| SMTP provider (any) and a sender on egeoagents.com (SPF/DKIM set up) | `EGEO_CLOUD_SMTP_*`, `EGEO_CLOUD_MAIL_FROM` |
| Engine keys and a monthly budget | `OPENAI_API_KEY`, `PERPLEXITY_API_KEY`, `GEMINI_API_KEY`, `GOANYAPI_API_KEY`, `EGEO_CLOUD_DAILY_BUDGET_USD`, `EGEO_CLOUD_ACCOUNT_MONTHLY_USD` |
| Fixes: TypeSafe key (fidelity judge); the rewriter uses `OPENAI_API_KEY` | `TYPESAFE_API_KEY` |
| DNS: `app.egeoagents.com` routed through the Cloudflare tunnel | tunnel ingress |
| Terms of service and privacy policy | site pages (task 9.3) |

Stripe webhook events to send: `checkout.session.completed`, `customer.subscription.created`, `customer.subscription.updated`, `customer.subscription.deleted`, `invoice.paid` and `invoice.payment_failed` (the list is `cloud.billing.HANDLED_EVENTS`).

Every variable is listed in [`.env.example`](.env.example). With no Stripe keys, billing is off and every feature is available (self-hosting).

## Deploy without Docker (owner VPS)

The VPS user has no Docker access, so production runs as systemd **user** services, like the audit API (`docs/audit-service.md`).

1. Code and environment:

   ```bash
   D=~/.local/share/egeo-cloud
   git clone https://github.com/mverab/eGEOagents.git $D/app
   python3 -m venv $D/venv
   $D/venv/bin/pip install $D/app -r $D/app/cloud/requirements.txt
   ```

2. Configuration: copy `deploy/cloud/.env.example`. Put the non-secret lines in `$D/cloud.env`, including `EGEO_CLOUD_DB=$HOME/.local/share/egeo-cloud/data/cloud.sqlite3` written as an absolute path. Put the keys in `$D/secrets.env` with `chmod 600`. Then create the data directory: `mkdir -p $D/data $D/backups`.

3. Services:

   ```bash
   cp $D/app/deploy/cloud/systemd/* ~/.config/systemd/user/
   systemctl --user daemon-reload
   systemctl --user enable --now egeo-cloud-web egeo-cloud-worker egeo-cloud-backup.timer egeo-cloud-health.timer
   ```

4. **Tunnel.** Add an ingress rule for `app.egeoagents.com → http://127.0.0.1:8000` to the existing tunnel config, above the catch-all rule. Create the DNS route with `cloudflared tunnel route dns <tunnel> app.egeoagents.com`, then restart the tunnel service. Set `EGEO_CLOUD_HOST=127.0.0.1` so the app only listens locally.

5. **Check:**
   - `curl -fsS https://app.egeoagents.com/healthz` returns `{"status":"ok"}`;
   - sign in with your own address;
   - the worker log (`journalctl --user -u egeo-cloud-worker`) lists the enabled engines.

## Deploy with Docker

```bash
cp deploy/cloud/.env.example deploy/cloud/.env   # fill in, never commit
docker compose -f deploy/cloud/compose.yml up -d --build
```

`compose.yml` runs `web`, `worker` and `cloudflared` (`CLOUDFLARE_TUNNEL_TOKEN`), with the database on the `cloud-data` volume. For backups, run `docker compose -f deploy/cloud/compose.yml exec web python -m cloud backup /data/backups 14` from cron.

## Update

```bash
cd ~/.local/share/egeo-cloud/app && git pull --ff-only
~/.local/share/egeo-cloud/venv/bin/pip install . -r cloud/requirements.txt
systemctl --user restart egeo-cloud-web egeo-cloud-worker
```

Migrations apply on start: they are versioned SQL files in `cloud/migrations/`, each in its own transaction. Take a backup first (`python -m cloud backup ...`).

## Rotate a key

- Edit `secrets.env` (or `.env`) and restart both services.
- **Stripe webhook secret:** in Stripe, roll the endpoint secret, update `STRIPE_WEBHOOK_SECRET`, and restart `web`. Stripe retries events that failed in between.
- **Sign-in sessions** are random tokens stored hashed. To sign everyone out, run `DELETE FROM sessions` on the database.

## Restore

```bash
systemctl --user stop egeo-cloud-web egeo-cloud-worker
cp ~/.local/share/egeo-cloud/backups/cloud-<stamp>.sqlite3 ~/.local/share/egeo-cloud/data/cloud.sqlite3
rm -f ~/.local/share/egeo-cloud/data/cloud.sqlite3-wal ~/.local/share/egeo-cloud/data/cloud.sqlite3-shm
systemctl --user start egeo-cloud-web egeo-cloud-worker
```

Every backup was opened and checked with `PRAGMA integrity_check` when it was written. Practise a restore on a copy before launch.

## Costs and caps

- Each engine call is recorded in the `usage` table with an estimated cost; prices are in `cloud/engines/__init__.py` (`DEFAULT_PRICES`).
- A run starts only if its estimate fits both the account's monthly budget (`EGEO_CLOUD_ACCOUNT_MONTHLY_USD`, default 15) and the service's daily budget (`EGEO_CLOUD_DAILY_BUDGET_USD`, default 20). Otherwise it is stored as skipped, with the reason shown on the dashboard.
- Spend so far today:

  ```bash
  sqlite3 cloud.sqlite3 "SELECT ROUND(SUM(cost_usd),2) FROM usage WHERE created_at >= date('now')"
  ```

- Compare the estimates with the providers' bills in the first weeks. The AI Overview price per credit (`EGEO_CLOUD_PRICE_AI_OVERVIEW_PER_CREDIT`) is a guess until then.

## Health and alerts

- `egeo-cloud-health.timer` runs `deploy/cloud/healthcheck.sh` every five minutes. On failure it pipes one line to `EGEO_CLOUD_ALERT_CMD` (for example `hermes send -t telegram`).
- Worker errors go to the journal. A run that crashed is marked failed after six hours, so the project can run again.
