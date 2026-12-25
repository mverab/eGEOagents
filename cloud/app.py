"""FastAPI app: email-link sign-in, projects and account pages.

Run locally with ``python -m cloud`` (console mailer, billing off).
"""
from __future__ import annotations

import json
import logging
import sqlite3
from datetime import timedelta
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, Mapping, Optional
from urllib.parse import parse_qsl, quote

from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.concurrency import run_in_threadpool

from . import account as account_ops
from . import api, audits, auth, billing, dashboard, fixes, mcp, projects, runtime, tokens, worker
from .clock import Clock, iso, parse_iso, utcnow
from .db import connect, migrate, tx
from .mailer import Email, Mailer, build_mailer
from .security import new_token, same
from .settings import Settings

log = logging.getLogger("egeo.cloud")

HERE = Path(__file__).parent
SESSION_COOKIE = "egeo_session"
CSRF_COOKIE = "egeo_csrf"
MAX_FORM_BYTES = 64_000

QuotaProvider = Callable[[sqlite3.Connection, str], Mapping[str, int]]

CSP = (
    "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; "
    "form-action 'self'; frame-ancestors 'none'; base-uri 'none'"
)


class LoginRequired(Exception):
    def __init__(self, next_path: str = "") -> None:
        self.next_path = next_path


class CSRFFailed(Exception):
    pass


def create_app(
    settings: Optional[Settings] = None,
    *,
    mailer: Optional[Mailer] = None,
    clock: Clock = utcnow,
    quotas_for: Optional[QuotaProvider] = None,
    stripe: Optional[billing.StripeClient] = None,
    audit_net: Optional[Dict[str, Any]] = None,
) -> FastAPI:
    """``audit_net`` (resolver, transport) replaces the network for page audits in tests."""
    settings = settings or Settings.from_env()
    audit_net = dict(audit_net or {})
    mailer = mailer or build_mailer(settings)
    default_quotas, tracking_allowed = runtime.access_rules(settings, clock)
    quota_provider: QuotaProvider = quotas_for or default_quotas
    if settings.billing_enabled and stripe is None:
        stripe = billing.StripeClient(settings.stripe_secret_key)

    boot = connect(settings.db_path)
    try:
        migrate(boot)
    finally:
        boot.close()

    app = FastAPI(title=settings.app_name, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.settings, app.state.mailer, app.state.clock = settings, mailer, clock
    templates = Jinja2Templates(directory=str(HERE / "templates"))
    templates.env.globals.update(app_name=settings.app_name, billing_enabled=settings.billing_enabled,
                                 base_url=settings.base_url.rstrip("/"),
                                 terms_url=settings.terms_url, privacy_url=settings.privacy_url)
    templates.env.filters["rate"] = dashboard.format_rate
    templates.env.filters["rate_cell"] = dashboard.rate_cell
    templates.env.filters["when"] = dashboard.when
    app.mount("/static", StaticFiles(directory=str(HERE / "static")), name="static")

    # ---- plumbing -------------------------------------------------------------------

    def get_db() -> Iterator[sqlite3.Connection]:
        conn = connect(settings.db_path)
        try:
            yield conn
        finally:
            conn.close()

    def current_account(request: Request, db: sqlite3.Connection = Depends(get_db)) -> Optional[sqlite3.Row]:
        return auth.account_for_session(db, request.cookies.get(SESSION_COOKIE), clock())

    def require_account(request: Request, account: Optional[sqlite3.Row] = Depends(current_account)) -> sqlite3.Row:
        if account is None:
            path = request.url.path + (f"?{request.url.query}" if request.url.query else "")
            raise LoginRequired(path if request.method == "GET" else "")
        return account

    async def checked_form(request: Request) -> Dict[str, str]:
        """Parse a urlencoded form (the only kind the app's pages send) and check its CSRF token."""
        if not request.headers.get("content-type", "").startswith("application/x-www-form-urlencoded"):
            raise CSRFFailed()
        body = await request.body()
        if len(body) > MAX_FORM_BYTES:
            raise CSRFFailed()
        form: Dict[str, str] = {}
        for key, value in parse_qsl(body.decode("utf-8", "replace"), keep_blank_values=True, max_num_fields=200):
            form.setdefault(key, value)
        if not same(form.get("csrf", ""), request.cookies.get(CSRF_COOKIE, "")):
            raise CSRFFailed()
        return form

    def render(request: Request, name: str, status: int = 200, **context: Any) -> Response:
        csrf = request.cookies.get(CSRF_COOKIE) or new_token(16)
        context.setdefault("account", None)
        response = templates.TemplateResponse(request, name, {"csrf": csrf, **context}, status_code=status)
        if request.cookies.get(CSRF_COOKIE) != csrf:
            response.set_cookie(
                CSRF_COOKIE, csrf, httponly=True, samesite="lax", secure=settings.secure_cookies, path="/"
            )
        return response

    def redirect(path: str) -> RedirectResponse:
        return RedirectResponse(path, status_code=303)

    @app.exception_handler(LoginRequired)
    async def _login_required(request: Request, exc: LoginRequired) -> Response:
        target = "/login" + (f"?next={quote(exc.next_path, safe='')}" if exc.next_path else "")
        return redirect(target)

    @app.exception_handler(CSRFFailed)
    async def _csrf_failed(request: Request, exc: CSRFFailed) -> Response:
        return render(
            request, "message.html", 403, title="Form expired",
            message="This form expired. Go back, reload the page and try again.",
        )

    @app.exception_handler(projects.NotFound)
    async def _not_found(request: Request, exc: projects.NotFound) -> Response:
        return render(request, "message.html", 404, title="Not found", message="That project does not exist.")

    @app.middleware("http")
    async def _security_headers(request: Request, call_next: Callable[..., Any]) -> Response:
        response = await call_next(request)
        headers = response.headers
        headers.setdefault("X-Content-Type-Options", "nosniff")
        headers.setdefault("X-Frame-Options", "DENY")
        headers.setdefault("Referrer-Policy", "same-origin")
        headers.setdefault("Content-Security-Policy", CSP)
        if not request.url.path.startswith("/static/"):
            headers.setdefault("Cache-Control", "no-store")
        if settings.secure_cookies:
            headers.setdefault("Strict-Transport-Security", "max-age=31536000")
        return response

    # ---- health and home ---------------------------------------------------------------

    @app.get("/healthz")
    def healthz(db: sqlite3.Connection = Depends(get_db)) -> Dict[str, str]:
        db.execute("SELECT 1").fetchone()
        return {"status": "ok"}

    @app.get("/")
    def home(account: Optional[sqlite3.Row] = Depends(current_account)) -> Response:
        return redirect("/projects" if account else "/login")

    # ---- sign-in -------------------------------------------------------------------------

    @app.get("/login")
    def login_page(request: Request, next: str = "", account: Optional[sqlite3.Row] = Depends(current_account)) -> Response:
        if account:
            return redirect(auth.safe_next_path(next) or "/projects")
        return render(request, "login.html", next=auth.safe_next_path(next) or "")

    @app.get("/signup")
    def signup_page(request: Request, url: str = "", account: Optional[sqlite3.Row] = Depends(current_account)) -> Response:
        target = "/projects/new"
        if url:
            try:
                target += "?domain=" + quote(projects.clean_domain(url), safe="")
            except projects.InvalidInput:
                pass
        if account:
            return redirect(target)
        return render(request, "login.html", next=target, signup=True)

    @app.post("/login")
    def login_submit(
        request: Request, form: Dict[str, str] = Depends(checked_form), db: sqlite3.Connection = Depends(get_db)
    ) -> Response:
        next_path = auth.safe_next_path(form.get("next")) or ""
        email = auth.normalize_email(form.get("email", ""))
        if email is None:
            return render(request, "login.html", 400, next=next_path, email=form.get("email", ""),
                          error="Enter a valid email address.")
        try:
            token = auth.create_login_token(db, email, clock(), next_path or None)
        except auth.TooManyRequests:
            return render(request, "login.html", 429, next=next_path, email=email,
                          error="Too many sign-in links for this address. Try again in an hour.")
        link = settings.url("/login/verify?token=" + quote(token, safe=""))
        try:
            mailer.send(Email(
                to=email,
                subject=f"Your sign-in link for {settings.app_name}",
                text=(
                    f"Sign in to {settings.app_name}:\n\n{link}\n\n"
                    "The link works once and expires in 15 minutes.\n"
                    "If you did not ask for it, you can ignore this email.\n"
                ),
            ))
        except Exception:  # noqa: BLE001 - any delivery failure gets the same message
            log.exception("sign-in email to %s failed", email)
            return render(request, "login.html", 503, next=next_path, email=email,
                          error="We could not send the email. Try again in a few minutes.")
        return render(request, "login_sent.html", email=email)

    @app.get("/login/verify")
    def verify_page(request: Request, token: str = "", db: sqlite3.Connection = Depends(get_db)) -> Response:
        if not auth.login_token_is_valid(db, token, clock()):
            response = render(request, "login.html", 400,
                              error="This sign-in link has expired or was already used. Ask for a new one.")
        else:
            response = render(request, "verify.html", token=token)
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    @app.post("/login/verify")
    def verify_submit(
        request: Request, form: Dict[str, str] = Depends(checked_form), db: sqlite3.Connection = Depends(get_db)
    ) -> Response:
        now = clock()
        result = auth.consume_login_token(db, form.get("token", ""), now)
        if result is None:
            return render(request, "login.html", 400,
                          error="This sign-in link has expired or was already used. Ask for a new one.")
        account_id, next_path = result
        session = auth.create_session(db, account_id, now)
        response = redirect(auth.safe_next_path(next_path) or "/projects")
        response.set_cookie(
            SESSION_COOKIE, session, max_age=int(auth.SESSION_TTL.total_seconds()),
            httponly=True, samesite="lax", secure=settings.secure_cookies, path="/",
        )
        return response

    @app.post("/logout")
    def logout(request: Request, form: Dict[str, str] = Depends(checked_form),
               db: sqlite3.Connection = Depends(get_db)) -> Response:
        auth.delete_session(db, request.cookies.get(SESSION_COOKIE))
        response = redirect("/login")
        response.delete_cookie(SESSION_COOKIE, path="/")
        return response

    # ---- projects ------------------------------------------------------------------------

    def quotas(db: sqlite3.Connection, account: sqlite3.Row) -> Mapping[str, int]:
        return quota_provider(db, account["id"])

    @app.get("/projects")
    def projects_page(request: Request, account: sqlite3.Row = Depends(require_account),
                      db: sqlite3.Connection = Depends(get_db)) -> Response:
        return render(request, "projects.html", account=account,
                      projects=projects.list_projects(db, account["id"]),
                      usage=projects.usage_summary(db, account["id"]), quotas=quotas(db, account))

    @app.get("/projects/new")
    def new_project_page(request: Request, domain: str = "", account: sqlite3.Row = Depends(require_account),
                         db: sqlite3.Connection = Depends(get_db)) -> Response:
        return render(request, "project_new.html", account=account, values={"domain": domain},
                      usage=projects.usage_summary(db, account["id"]), quotas=quotas(db, account))

    @app.post("/projects")
    def create_project(request: Request, form: Dict[str, str] = Depends(checked_form),
                       account: sqlite3.Row = Depends(require_account),
                       db: sqlite3.Connection = Depends(get_db)) -> Response:
        try:
            project_id = projects.create_project(
                db, account["id"], name=form.get("name", ""), domain=form.get("domain", ""),
                brand_terms=form.get("brand_terms", ""), quotas=quotas(db, account), now=clock(),
            )
        except (projects.InvalidInput, projects.QuotaExceeded) as exc:
            status = 403 if isinstance(exc, projects.QuotaExceeded) else 400
            return render(request, "project_new.html", status, account=account, values=form, error=str(exc),
                          usage=projects.usage_summary(db, account["id"]), quotas=quotas(db, account))
        return redirect(f"/projects/{project_id}")

    def project_page(request: Request, db: sqlite3.Connection, account: sqlite3.Row, project_id: str,
                     status: int = 200, error: str = "", notice: str = "") -> Response:
        project = projects.get_project(db, account["id"], project_id)
        if project is None:
            raise projects.NotFound(project_id)
        account_quotas = quotas(db, account)
        manual_left = max(int(account_quotas.get("manual_runs_per_month", 0))
                          - worker.manual_runs_this_month(db, account["id"], clock()), 0)
        return render(request, "project.html", status, account=account, project=project, error=error,
                      notice=notice, usage=projects.usage_summary(db, account["id"]), quotas=account_quotas,
                      overview=dashboard.overview(db, project, clock()), manual_left=manual_left,
                      can_track=tracking_allowed(db, account["id"]))

    @app.get("/projects/{project_id}")
    def project_detail(request: Request, project_id: str, account: sqlite3.Row = Depends(require_account),
                       db: sqlite3.Connection = Depends(get_db)) -> Response:
        return project_page(request, db, account, project_id)

    def project_action(request: Request, db: sqlite3.Connection, account: sqlite3.Row, project_id: str,
                       action: Callable[[], Optional[str]]) -> Response:
        try:
            notice = action()
        except projects.QuotaExceeded as exc:
            return project_page(request, db, account, project_id, 403, error=exc.message)
        except projects.InvalidInput as exc:
            return project_page(request, db, account, project_id, 400, error=str(exc))
        if notice:
            return project_page(request, db, account, project_id, notice=notice)
        return redirect(f"/projects/{project_id}")

    @app.post("/projects/{project_id}/settings")
    def project_settings(request: Request, project_id: str, form: Dict[str, str] = Depends(checked_form),
                         account: sqlite3.Row = Depends(require_account),
                         db: sqlite3.Connection = Depends(get_db)) -> Response:
        return project_action(request, db, account, project_id, lambda: projects.update_project(
            db, account["id"], project_id, name=form.get("name", ""), brand_terms=form.get("brand_terms", "")))

    @app.post("/projects/{project_id}/competitors")
    def add_competitor(request: Request, project_id: str, form: Dict[str, str] = Depends(checked_form),
                       account: sqlite3.Row = Depends(require_account),
                       db: sqlite3.Connection = Depends(get_db)) -> Response:
        def action() -> None:
            projects.add_competitor(db, account["id"], project_id, form.get("domain", ""),
                                    quotas=quotas(db, account), now=clock())
        return project_action(request, db, account, project_id, action)

    @app.post("/projects/{project_id}/competitors/{competitor_id}/delete")
    def remove_competitor(request: Request, project_id: str, competitor_id: str,
                          form: Dict[str, str] = Depends(checked_form),
                          account: sqlite3.Row = Depends(require_account),
                          db: sqlite3.Connection = Depends(get_db)) -> Response:
        projects.remove_competitor(db, account["id"], project_id, competitor_id)
        return redirect(f"/projects/{project_id}")

    @app.post("/projects/{project_id}/prompts")
    def add_prompts(request: Request, project_id: str, form: Dict[str, str] = Depends(checked_form),
                    account: sqlite3.Row = Depends(require_account),
                    db: sqlite3.Connection = Depends(get_db)) -> Response:
        def action() -> Optional[str]:
            texts = projects.parse_prompts(form.get("prompts", ""))
            if not texts:
                raise projects.InvalidInput("Write at least one prompt, one per line.")
            added = projects.add_prompts(db, account["id"], project_id, texts,
                                         quotas=quotas(db, account), now=clock())
            return None if added else "Those prompts are already in the project."
        return project_action(request, db, account, project_id, action)

    @app.post("/projects/{project_id}/prompts/{prompt_id}/delete")
    def remove_prompt(request: Request, project_id: str, prompt_id: str,
                      form: Dict[str, str] = Depends(checked_form),
                      account: sqlite3.Row = Depends(require_account),
                      db: sqlite3.Connection = Depends(get_db)) -> Response:
        projects.remove_prompt(db, account["id"], project_id, prompt_id)
        return redirect(f"/projects/{project_id}")

    @app.post("/projects/{project_id}/run")
    def run_now(request: Request, project_id: str, form: Dict[str, str] = Depends(checked_form),
                account: sqlite3.Row = Depends(require_account),
                db: sqlite3.Connection = Depends(get_db)) -> Response:
        def action() -> str:
            if not tracking_allowed(db, account["id"]):
                raise projects.QuotaExceeded("plan", 0, "Runs need an active plan.")
            worker.enqueue_manual(db, account["id"], project_id, quotas=quotas(db, account), now=clock())
            return "Run queued. Results appear here within a few minutes."
        return project_action(request, db, account, project_id, action)

    @app.get("/projects/{project_id}/prompts/{prompt_id}")
    def prompt_page(request: Request, project_id: str, prompt_id: str,
                    account: sqlite3.Row = Depends(require_account),
                    db: sqlite3.Connection = Depends(get_db)) -> Response:
        project = projects.get_project(db, account["id"], project_id)
        if project is None:
            raise projects.NotFound(project_id)
        detail = dashboard.prompt_detail(db, project, prompt_id)
        if detail is None:
            raise projects.NotFound(prompt_id)
        return render(request, "prompt.html", account=account, project=project, detail=detail)

    @app.post("/projects/{project_id}/delete")
    def delete_project(request: Request, project_id: str, form: Dict[str, str] = Depends(checked_form),
                       account: sqlite3.Row = Depends(require_account),
                       db: sqlite3.Connection = Depends(get_db)) -> Response:
        if not projects.delete_project(db, account["id"], project_id):
            raise projects.NotFound(project_id)
        return redirect("/projects")

    # ---- account -------------------------------------------------------------------------

    @app.get("/account")
    def account_page(request: Request, account: sqlite3.Row = Depends(require_account),
                     db: sqlite3.Connection = Depends(get_db)) -> Response:
        return account_view(request, db, account)

    def account_view(request: Request, db: sqlite3.Connection, account: sqlite3.Row, status: int = 200,
                     new_token: Optional[Dict[str, Any]] = None, token_error: str = "") -> Response:
        return render(request, "account.html", status, account=account,
                      usage=projects.usage_summary(db, account["id"]), quotas=quotas(db, account),
                      api_tokens=tokens.list_tokens(db, account["id"]), new_token=new_token,
                      token_error=token_error, max_tokens=tokens.MAX_ACTIVE_TOKENS)

    @app.post("/account/tokens")
    def token_create(request: Request, form: Dict[str, str] = Depends(checked_form),
                     account: sqlite3.Row = Depends(require_account),
                     db: sqlite3.Connection = Depends(get_db)) -> Response:
        try:
            created = tokens.create_token(db, account["id"], form.get("name", ""), clock())
        except projects.QuotaExceeded as exc:
            return account_view(request, db, account, 403, token_error=exc.message)
        response = account_view(request, db, account, new_token=created)
        response.headers["Cache-Control"] = "no-store"  # the raw token is on this page only once
        return response

    @app.post("/account/tokens/{token_id}/revoke")
    def token_revoke(request: Request, token_id: str, form: Dict[str, str] = Depends(checked_form),
                     account: sqlite3.Row = Depends(require_account),
                     db: sqlite3.Connection = Depends(get_db)) -> Response:
        tokens.revoke_token(db, account["id"], token_id, clock())
        return redirect("/account#api")

    @app.get("/account/export")
    def account_export(account: sqlite3.Row = Depends(require_account),
                       db: sqlite3.Connection = Depends(get_db)) -> Response:
        data = account_ops.export_account(db, account["id"])
        data["exported_at"] = iso(clock())
        return JSONResponse(data, headers={"Content-Disposition": 'attachment; filename="egeo-account.json"'})

    @app.post("/account/delete")
    def account_delete(request: Request, form: Dict[str, str] = Depends(checked_form),
                       account: sqlite3.Row = Depends(require_account),
                       db: sqlite3.Connection = Depends(get_db)) -> Response:
        if (form.get("confirm_email", "").strip().lower()) != account["email"]:
            return render(request, "account.html", 400, account=account,
                          usage=projects.usage_summary(db, account["id"]), quotas=quotas(db, account),
                          error="Type your email address exactly to confirm.")
        try:
            account_ops.delete_account(db, account["id"], cancel_subscription=app.state.cancel_subscription)
        except billing.StripeError as exc:
            log.error("cancel before deletion failed for %s: %s", account["id"], exc.message)
            return render(request, "account.html", 502, account=account,
                          usage=projects.usage_summary(db, account["id"]), quotas=quotas(db, account),
                          error="We could not cancel your subscription with Stripe, so nothing was deleted. "
                                "Try again in a few minutes.")
        response = render(request, "message.html", title="Account deleted",
                          message="Your account and all of its data were deleted.")
        response.delete_cookie(SESSION_COOKIE, path="/")
        return response

    # ---- fixes ---------------------------------------------------------------------------

    def fixes_page(request: Request, db: sqlite3.Connection, account: sqlite3.Row, project_id: str,
                   status: int = 200, error: str = "", values: Optional[Dict[str, str]] = None) -> Response:
        project = projects.get_project(db, account["id"], project_id)
        if project is None:
            raise projects.NotFound(project_id)
        account_quotas = quotas(db, account)
        left = max(int(account_quotas.get("fixes_per_month", 0)) - fixes.fixes_this_month(db, account["id"], clock()), 0)
        return render(request, "fixes.html", status, account=account, project=project, error=error,
                      fixes=fixes.list_fixes(db, account["id"], project_id),
                      candidates=fixes.candidates(db, project), fixes_left=left,
                      available=fixes.fixes_available(settings.env), values=values or {})

    @app.get("/projects/{project_id}/fixes")
    def fixes_list(request: Request, project_id: str, prompt: str = "",
                   account: sqlite3.Row = Depends(require_account),
                   db: sqlite3.Connection = Depends(get_db)) -> Response:
        return fixes_page(request, db, account, project_id, values={"prompt_id": prompt})

    @app.post("/projects/{project_id}/fixes")
    def fixes_create(request: Request, project_id: str, form: Dict[str, str] = Depends(checked_form),
                     account: sqlite3.Row = Depends(require_account),
                     db: sqlite3.Connection = Depends(get_db)) -> Response:
        if not fixes.fixes_available(settings.env):
            return fixes_page(request, db, account, project_id, 503, error="Fixes are not configured on this instance.")
        try:
            fix_id = fixes.request_fix(db, account["id"], project_id, form.get("prompt_id", ""),
                                       form.get("page_url", ""), quotas=quotas(db, account), now=clock())
        except projects.QuotaExceeded as exc:
            return fixes_page(request, db, account, project_id, 403, error=exc.message, values=form)
        except projects.InvalidInput as exc:
            return fixes_page(request, db, account, project_id, 400, error=str(exc), values=form)
        return redirect(f"/projects/{project_id}/fixes/{fix_id}")

    @app.get("/projects/{project_id}/fixes/{fix_id}")
    def fix_detail(request: Request, project_id: str, fix_id: str,
                   account: sqlite3.Row = Depends(require_account),
                   db: sqlite3.Connection = Depends(get_db)) -> Response:
        project = projects.get_project(db, account["id"], project_id)
        fix = fixes.get_fix(db, account["id"], project_id, fix_id) if project else None
        if project is None or fix is None:
            raise projects.NotFound(fix_id)
        return render(request, "fix.html", account=account, project=project, fix=fix,
                      comparison=fixes.remeasure(db, fix, project["domain"]))

    @app.post("/projects/{project_id}/fixes/{fix_id}/deployed")
    def fix_deployed(request: Request, project_id: str, fix_id: str, form: Dict[str, str] = Depends(checked_form),
                     account: sqlite3.Row = Depends(require_account),
                     db: sqlite3.Connection = Depends(get_db)) -> Response:
        fixes.mark_deployed(db, account["id"], project_id, fix_id, clock())
        return redirect(f"/projects/{project_id}/fixes/{fix_id}")

    # ---- page audits and exports --------------------------------------------------------

    def audits_page(request: Request, db: sqlite3.Connection, account: sqlite3.Row, project_id: str,
                    status: int = 200, error: str = "", page_url: str = "") -> Response:
        project = projects.get_project(db, account["id"], project_id)
        if project is None:
            raise projects.NotFound(project_id)
        limit = int(quotas(db, account).get(audits.AUDITS_QUOTA, 0))
        left = max(limit - audits.audits_this_month(db, account["id"], clock()), 0)
        return render(request, "audits.html", status, account=account, project=project, error=error,
                      audits=audits.list_audits(db, account["id"], project_id), audits_left=left,
                      page_url=page_url or f"https://{project['domain']}/")

    @app.get("/projects/{project_id}/audits")
    def audits_list(request: Request, project_id: str, account: sqlite3.Row = Depends(require_account),
                    db: sqlite3.Connection = Depends(get_db)) -> Response:
        return audits_page(request, db, account, project_id)

    @app.post("/projects/{project_id}/audits")
    def audits_create(request: Request, project_id: str, form: Dict[str, str] = Depends(checked_form),
                      account: sqlite3.Row = Depends(require_account),
                      db: sqlite3.Connection = Depends(get_db)) -> Response:
        page_url = form.get("page_url", "")
        try:
            audit_id = audits.run_audit(db, account["id"], project_id, page_url,
                                        quotas=quotas(db, account), now=clock(), **audit_net)
        except projects.QuotaExceeded as exc:
            return audits_page(request, db, account, project_id, 403, error=exc.message, page_url=page_url)
        except projects.InvalidInput as exc:
            return audits_page(request, db, account, project_id, 400, error=str(exc), page_url=page_url)
        return redirect(f"/projects/{project_id}/audits/{audit_id}")

    @app.get("/projects/{project_id}/audits/{audit_id}")
    def audit_detail(request: Request, project_id: str, audit_id: str,
                     account: sqlite3.Row = Depends(require_account),
                     db: sqlite3.Connection = Depends(get_db)) -> Response:
        project = projects.get_project(db, account["id"], project_id)
        audit = audits.get_audit(db, account["id"], project_id, audit_id) if project else None
        if project is None or audit is None:
            raise projects.NotFound(audit_id)
        return render(request, "audit.html", account=account, project=project, audit=audit,
                      check_labels=audits.CHECK_LABELS, feature_labels=audits.FEATURE_LABELS,
                      schema_note=audits.SCHEMA_NOTE)

    @app.get("/projects/{project_id}/export.csv")
    def project_export_csv(project_id: str, account: sqlite3.Row = Depends(require_account),
                           db: sqlite3.Connection = Depends(get_db)) -> Response:
        project = projects.get_project(db, account["id"], project_id)
        if project is None:
            raise projects.NotFound(project_id)
        return Response(account_ops.project_csv(db, project_id), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{project["domain"]}-answers.csv"'})

    @app.get("/projects/{project_id}/export.json")
    def project_export_json(project_id: str, account: sqlite3.Row = Depends(require_account),
                            db: sqlite3.Connection = Depends(get_db)) -> Response:
        row = db.execute("SELECT * FROM projects WHERE id = ? AND account_id = ?", (project_id, account["id"])).fetchone()
        if row is None:
            raise projects.NotFound(project_id)
        return JSONResponse(account_ops.export_project(db, row),
                            headers={"Content-Disposition": f'attachment; filename="{row["domain"]}.json"'})

    @app.post("/account/emails")
    def account_emails(request: Request, form: Dict[str, str] = Depends(checked_form),
                       account: sqlite3.Row = Depends(require_account),
                       db: sqlite3.Connection = Depends(get_db)) -> Response:
        db.execute("UPDATE accounts SET digest_emails = ?, alert_emails = ? WHERE id = ?",
                   (int(form.get("digest") == "on"), int(form.get("alerts") == "on"), account["id"]))
        return redirect("/account")

    # ---- billing -----------------------------------------------------------------------

    def cancel_subscription(subscription_id: str) -> None:
        assert stripe is not None
        try:
            stripe.cancel_subscription(subscription_id)
        except billing.StripeError as exc:
            if exc.status == 404 or exc.code == "resource_missing":
                return  # already gone at Stripe
            raise

    app.state.cancel_subscription = cancel_subscription if stripe is not None else None

    def billing_page_context(db: sqlite3.Connection, account: sqlite3.Row) -> Dict[str, Any]:
        state = runtime.load_subscription(db, account["id"])
        grace_ends = None
        if state and state.status == "past_due" and state.past_due_since:
            grace_ends = iso(parse_iso(state.past_due_since) + timedelta(days=billing.GRACE_DAYS))
        return {"state": state, "active": tracking_allowed(db, account["id"]), "grace_ends": grace_ends,
                "quotas": billing.PRO_QUOTAS, "yearly": bool(settings.stripe_price_id_yearly)}

    @app.get("/billing")
    def billing_page(request: Request, checkout: str = "", account: sqlite3.Row = Depends(require_account),
                     db: sqlite3.Connection = Depends(get_db)) -> Response:
        if not settings.billing_enabled:
            return render(request, "message.html", account=account, title="Billing is off",
                          message="This instance runs without billing: every feature is available.")
        return render(request, "billing.html", account=account, checkout=checkout,
                      **billing_page_context(db, account))

    @app.post("/billing/checkout")
    def billing_checkout(request: Request, form: Dict[str, str] = Depends(checked_form),
                         account: sqlite3.Row = Depends(require_account),
                         db: sqlite3.Connection = Depends(get_db)) -> Response:
        if stripe is None:
            raise projects.NotFound("billing")
        if tracking_allowed(db, account["id"]):
            return redirect("/billing")  # never a second subscription
        interval = form.get("interval") or "month"
        if interval == "year" and settings.stripe_price_id_yearly:
            price_id = settings.stripe_price_id_yearly
        elif interval == "month":
            price_id = settings.stripe_price_id
        else:
            return render(request, "billing.html", 400, account=account, checkout="",
                          error="Choose monthly or yearly billing.", **billing_page_context(db, account))
        try:
            session = stripe.create_checkout_session(
                price_id=price_id, customer_email=account["email"],
                client_reference_id=account["id"], success_url=settings.url("/billing?checkout=success"),
                cancel_url=settings.url("/billing"),
            )
        except billing.StripeError as exc:
            log.error("checkout for %s failed: %s", account["id"], exc.message)
            return render(request, "billing.html", 502, account=account, checkout="",
                          error="Stripe did not respond. Try again in a minute.", **billing_page_context(db, account))
        return redirect(str(session["url"]))

    @app.post("/billing/portal")
    def billing_portal(request: Request, form: Dict[str, str] = Depends(checked_form),
                       account: sqlite3.Row = Depends(require_account),
                       db: sqlite3.Connection = Depends(get_db)) -> Response:
        state = runtime.load_subscription(db, account["id"])
        if stripe is None or state is None:
            return redirect("/billing")
        try:
            session = stripe.create_portal_session(customer_id=state.customer_id, return_url=settings.url("/billing"))
        except billing.StripeError as exc:
            log.error("portal for %s failed: %s", account["id"], exc.message)
            return render(request, "billing.html", 502, account=account, checkout="",
                          error="Stripe did not respond. Try again in a minute.", **billing_page_context(db, account))
        return redirect(str(session["url"]))

    def process_event(event: Dict[str, Any]) -> str:
        conn = connect(settings.db_path)
        try:
            now = clock()
            with tx(conn, immediate=True):
                seen = conn.execute("SELECT 1 FROM webhook_events WHERE event_id = ?", (event["id"],)).fetchone()
                if seen:
                    return "duplicate"
                current = runtime.find_subscription(conn, billing.event_refs(event))
                new = billing.apply_event(event, current, now=iso(now))
                if new is not None and new != current:
                    runtime.save_subscription(conn, new, now)
                conn.execute("INSERT INTO webhook_events (event_id, type, received_at) VALUES (?, ?, ?)",
                             (event["id"], str(event.get("type", "")), iso(now)))
            return "processed"
        finally:
            conn.close()

    @app.post("/stripe/webhook")
    async def stripe_webhook(request: Request) -> Response:
        if not settings.billing_enabled:
            return JSONResponse({"error": "billing is off"}, status_code=404)
        payload = await request.body()
        try:
            event = billing.verify_webhook(payload, request.headers.get("stripe-signature", ""),
                                           settings.stripe_webhook_secret, now=clock().timestamp())
        except billing.WebhookError as exc:
            return JSONResponse({"error": exc.reason}, status_code=400)
        result = await run_in_threadpool(process_event, event)
        return JSONResponse({"received": True, "result": result})

    app.include_router(api.build_router(settings=settings, clock=clock, get_db=get_db,
                                        quotas_for=quota_provider, tracking_allowed=tracking_allowed))
    app.include_router(mcp.build_router(settings=settings, clock=clock, get_db=get_db,
                                        quotas_for=quota_provider, tracking_allowed=tracking_allowed))
    return app
