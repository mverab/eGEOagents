# cloud/ — hosted app (open core)

The hosted app described in `openspec/changes/add-hosted-app/`. MIT like the rest of
the repository; self-hostable with your own keys (billing turns off when no Stripe key
is set). Not part of the PyPI wheel.

## Layout

| Path | What |
|---|---|
| `app.py` | FastAPI app: sign-in, projects, dashboard, prompt pages, fixes, billing, account |
| `settings.py`, `db.py`, `migrations/` | Settings from the environment; SQLite (WAL) with versioned migrations |
| `auth.py`, `mailer.py`, `security.py` | Email-link sign-in, sessions, CSRF; console or SMTP mail; hashed tokens |
| `projects.py`, `account.py` | Projects, competitors, prompts, quotas; data export and account deletion |
| `engines/`, `extract.py`, `metrics.py` | Engine adapters (`EngineAnswer`); citations and mentions; rates with Wilson intervals |
| `worker.py`, `runtime.py` | Weekly and manual runs, usage caps; wiring (subscriptions, access rules, analyses, worker process) |
| `dashboard.py`, `notify.py`, `fixes.py` | Dashboard data; digest and alert emails; fixes through the fidelity gate and re-measurement |
| `billing.py` | Stripe Checkout, Customer Portal, webhook verification, subscription state, quotas |
| `backup.py`, `__main__.py` | Verified SQLite backups; `python -m cloud web \| worker \| backup` |
| `templates/`, `static/` | Server-rendered pages and one stylesheet (no JavaScript, no third-party requests) |

Tests live flat in `tests/test_cloud_*.py` (a `tests/cloud/` package would shadow
this one); fixtures in `tests/cloud_fixtures/`. Deployment: `deploy/cloud/` and its
[runbook](../deploy/cloud/README.md).

## Conventions

- Python ≥ 3.9 syntax compatible with 3.11 CI; type hints with `typing`.
- No network in tests. Every module that calls an HTTP API takes a `transport`
  callable so tests inject recorded responses:

  ```python
  Transport = Callable[[str, str, Dict[str, str], Optional[bytes], float], Tuple[int, bytes]]
  # transport(method, url, headers, body, timeout) -> (status_code, response_body)
  ```

  The default transport uses `urllib.request` (no extra dependency).
- App-only dependencies: `fastapi`, `jinja2`, `uvicorn`; `httpx` for tests. Forms are parsed
  with the standard library (no `python-multipart`).
  No Stripe or OpenAI SDKs; the APIs are called over HTTPS with the transport.
- Money is stored as integer cents or float USD estimates named `*_usd`.
- Times are UTC ISO-8601 strings in the database.

## Engine contract (`cloud/engines/`)

```python
@dataclass(frozen=True)
class EngineAnswer:
    engine: str                 # "openai" | "perplexity" | "gemini" | "ai_overview"
    prompt: str
    status: str                 # "ok" | "missing" (failure, timeout, quota) — never counted as "not cited"
    text: str                   # answer text; "" when missing
    cited_urls: Tuple[str, ...] # in the order the engine lists them
    error: Optional[str]        # short reason when missing
    cost_usd: float             # estimate for this call
    raw: Dict[str, Any]         # trimmed provider response for debugging

class Engine(Protocol):
    name: str
    def ask(self, prompt: str) -> EngineAnswer: ...

def build_engines(env: Mapping[str, str], transport: Optional[Transport] = None) -> Dict[str, Engine]:
    """Only engines whose keys are present in env."""
```

## Billing contract (`cloud/billing.py`)

```python
class StripeClient:  # __init__(self, secret_key: str, transport: Optional[Transport] = None)
    def create_checkout_session(self, *, price_id, customer_email, client_reference_id, success_url, cancel_url) -> Dict[str, Any]
    def create_portal_session(self, *, customer_id, return_url) -> Dict[str, Any]
    def cancel_subscription(self, subscription_id: str) -> Dict[str, Any]

def verify_webhook(payload: bytes, sig_header: str, secret: str, *, now: Optional[float] = None, tolerance: int = 300) -> Dict[str, Any]  # raises WebhookError

@dataclass(frozen=True)
class SubscriptionState:
    account_id: str; customer_id: str; subscription_id: str
    status: str                       # "active" | "trialing" | "past_due" | "canceled" | "incomplete"
    current_period_end: Optional[str]; past_due_since: Optional[str]

def apply_event(event: Dict[str, Any], current: Optional[SubscriptionState], *, now: str) -> Optional[SubscriptionState]
def tracking_allowed(state: Optional[SubscriptionState], *, now: str, grace_days: int = 7, billing_enabled: bool = True) -> bool
```

## Run it locally

```bash
pip install -r requirements.txt -r cloud/requirements.txt
python -m cloud            # web app on http://127.0.0.1:8000
python -m cloud worker     # in a second terminal: weekly runs, fixes, emails
```

Enter any email on the sign-in page and copy the link from the log (the console mailer
prints it). Billing stays off without the Stripe variables, so every feature is available.
Engines turn on when their keys are set; without any, runs are stored as skipped.

The full list of variables, with comments, is [`deploy/cloud/.env.example`](../deploy/cloud/.env.example).
The main ones:

| Variable | Default | What |
|---|---|---|
| `EGEO_CLOUD_DB` | `egeo-cloud.sqlite3` | SQLite file |
| `EGEO_CLOUD_BASE_URL` | `http://localhost:8000` | Public URL; `https://` turns on Secure cookies and HSTS |
| `EGEO_CLOUD_MAILER` | `console` | `console` or `smtp` (`EGEO_CLOUD_SMTP_*`, `EGEO_CLOUD_MAIL_FROM`) |
| `OPENAI_API_KEY`, `PERPLEXITY_API_KEY`, `GEMINI_API_KEY`, `GOANYAPI_API_KEY` | | One per engine; an engine is on when its key is set |
| `TYPESAFE_API_KEY` (+ `OPENAI_API_KEY`) | | Fixes (fidelity judge and rewriter); `GEO_EVAL_MOCK=1` for an offline demo |
| `EGEO_CLOUD_DAILY_BUDGET_USD`, `EGEO_CLOUD_ACCOUNT_MONTHLY_USD` | `20`, `15` | Cost caps; a run that does not fit is skipped with the reason |
| `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET`, `STRIPE_PRICE_ID` | | All three turn billing on |
