"""Billing for the hosted app: one Stripe subscription plan.

What lives here (see the "Billing contract" in ``cloud/README.md``):

- :class:`StripeClient` calls the Stripe REST API over HTTPS with form-encoded
  bodies through an injectable ``transport`` (no Stripe SDK).
- :func:`verify_webhook` checks the ``Stripe-Signature`` header and returns the
  parsed event.
- :class:`SubscriptionState` and :func:`apply_event` turn verified webhook events
  into plan status. :func:`apply_event` is pure: the caller loads the current
  state, applies the event and saves the result (and records the event id so a
  repeated event is ignored).
- :func:`tracking_allowed` and :func:`quotas_for` decide what an account may do:
  a past-due subscription keeps tracking for ``grace_days`` (7) and then pauses;
  its data stays readable.
- :func:`billing_enabled` is False when the Stripe settings are missing. A
  self-hosted instance then runs with every feature on.

Stdlib only. Times are UTC ISO-8601 strings (``YYYY-MM-DDTHH:MM:SSZ``).
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Mapping, NamedTuple, Optional, Tuple

Transport = Callable[[str, str, Dict[str, str], Optional[bytes], float], Tuple[int, bytes]]
"""``transport(method, url, headers, body, timeout) -> (status_code, response_body)``."""

API_BASE = "https://api.stripe.com"
DEFAULT_TIMEOUT = 30.0

BILLING_ENV_KEYS = ("STRIPE_SECRET_KEY", "STRIPE_WEBHOOK_SECRET", "STRIPE_PRICE_ID")

STATUSES = ("active", "trialing", "past_due", "canceled", "incomplete")

GRACE_DAYS = 7

# Events the webhook endpoint should subscribe to in the Stripe dashboard.
HANDLED_EVENTS = (
    "checkout.session.completed",
    "customer.subscription.created",
    "customer.subscription.updated",
    "customer.subscription.deleted",
    "invoice.payment_failed",
    "invoice.paid",
)

PRO_QUOTAS: Dict[str, int] = {
    "projects": 3,
    "prompts": 50,
    "engines": 4,
    "manual_runs_per_month": 10,
    "competitors_per_project": 5,
    "fixes_per_month": 20,
    "audits_per_month": 100,
    "history_days": 365,
}

# No subscription, or tracking paused: nothing new can be added or run, and the
# existing history stays readable.
READ_ONLY_QUOTAS: Dict[str, int] = {
    "projects": 0,
    "prompts": 0,
    "engines": 0,
    "manual_runs_per_month": 0,
    "competitors_per_project": 0,
    "fixes_per_month": 0,
    "audits_per_month": 0,
    "history_days": PRO_QUOTAS["history_days"],
}

# Stripe subscription status -> plan status. "unpaid" follows "past_due" once
# Stripe stops retrying; it keeps the grace clock that past_due started.
# "incomplete_expired" is terminal like "canceled". "paused" (a trial that ended
# without a payment method) can resume, so it is not "canceled".
_STRIPE_STATUS = {
    "active": "active",
    "trialing": "trialing",
    "past_due": "past_due",
    "unpaid": "past_due",
    "canceled": "canceled",
    "incomplete_expired": "canceled",
    "incomplete": "incomplete",
    "paused": "incomplete",
}


# --------------------------------------------------------------------------- errors


class StripeError(Exception):
    """A Stripe API call failed. ``message`` is Stripe's ``error.message``."""

    def __init__(
        self,
        message: str,
        *,
        status: int,
        code: Optional[str] = None,
        error_type: Optional[str] = None,
        param: Optional[str] = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status = status  # HTTP status; 0 when Stripe could not be reached
        self.code = code
        self.error_type = error_type
        self.param = param

    def __str__(self) -> str:
        return f"{self.message} (HTTP {self.status})" if self.status else self.message


class WebhookError(ValueError):
    """A webhook failed verification. ``reason`` says why."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


# --------------------------------------------------------------------------- time


def utc_now_iso() -> str:
    return _iso(datetime.now(timezone.utc))


def _iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_utc(value: str) -> datetime:
    """Parse an ISO-8601 time; a time without an offset is taken as UTC.

    Accepts the ``Z`` suffix and any number of fractional digits on Python 3.9+.
    """
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"not an ISO-8601 time: {value!r}")
    text = value.strip()
    if text[-1] in "Zz":
        text = text[:-1] + "+00:00"
    text = re.sub(r"(T\d{2}:\d{2}:\d{2})\.\d+", r"\1", text)
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        raise ValueError(f"not an ISO-8601 time: {value!r}") from None
    if moment.tzinfo is None:
        return moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc)


def _iso_from_unix(value: Any) -> Optional[str]:
    if isinstance(value, bool) or value is None:
        return None
    try:
        seconds = float(value)
    except (TypeError, ValueError):
        return None
    return _iso(datetime.fromtimestamp(seconds, tz=timezone.utc))


# --------------------------------------------------------------------------- client


def encode_form(params: Mapping[str, Any]) -> str:
    """Form-encode ``params`` the way Stripe expects nested values.

    ``{"line_items": [{"price": "p"}]}`` becomes ``line_items[0][price]=p``;
    booleans become ``true``/``false``; ``None`` values are left out.
    """
    pairs: List[Tuple[str, str]] = []
    for key, value in params.items():
        _flatten(str(key), value, pairs)
    return urllib.parse.urlencode(pairs, safe="[]")


def _flatten(prefix: str, value: Any, out: List[Tuple[str, str]]) -> None:
    if value is None:
        return
    if isinstance(value, Mapping):
        for key, item in value.items():
            _flatten(f"{prefix}[{key}]", item, out)
    elif isinstance(value, (list, tuple)):
        for index, item in enumerate(value):
            _flatten(f"{prefix}[{index}]", item, out)
    elif isinstance(value, bool):
        out.append((prefix, "true" if value else "false"))
    else:
        out.append((prefix, str(value)))


def urllib_transport(
    method: str, url: str, headers: Dict[str, str], body: Optional[bytes], timeout: float
) -> Tuple[int, bytes]:
    """Default transport: ``urllib.request`` with certificate verification."""
    request = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as exc:
        try:
            return exc.code, exc.read()
        finally:
            exc.close()


class StripeClient:
    """The few Stripe calls the app needs, over HTTPS with form encoding."""

    timeout = DEFAULT_TIMEOUT

    def __init__(self, secret_key: str, transport: Optional[Transport] = None) -> None:
        if not secret_key:
            raise ValueError("a Stripe secret key is required")
        self._secret_key = secret_key
        self._transport: Transport = transport or urllib_transport

    def __repr__(self) -> str:
        return f"StripeClient(secret_key='{self._secret_key[:8]}…')"

    def create_checkout_session(
        self,
        *,
        price_id: str,
        customer_email: Optional[str],
        client_reference_id: str,
        success_url: str,
        cancel_url: str,
    ) -> Dict[str, Any]:
        """Start a Checkout Session for one subscription to ``price_id``.

        ``client_reference_id`` is the app's account id; it comes back on
        ``checkout.session.completed``. It is also stored as ``account_id``
        metadata on the session and the subscription, for support lookups.
        Redirect the user to the returned ``url``.
        """
        if not client_reference_id:
            raise ValueError("client_reference_id (the account id) is required")
        params: Dict[str, Any] = {
            "mode": "subscription",
            "line_items": [{"price": price_id, "quantity": 1}],
            "customer_email": customer_email or None,
            "client_reference_id": client_reference_id,
            "success_url": success_url,
            "cancel_url": cancel_url,
            "allow_promotion_codes": True,
            "metadata": {"account_id": client_reference_id},
            "subscription_data": {"metadata": {"account_id": client_reference_id}},
        }
        return self._request("POST", "/v1/checkout/sessions", params)

    def create_portal_session(self, *, customer_id: str, return_url: str) -> Dict[str, Any]:
        """Open the Customer Portal (payment method, invoices, cancellation)."""
        params = {"customer": customer_id, "return_url": return_url}
        return self._request("POST", "/v1/billing_portal/sessions", params)

    def cancel_subscription(self, subscription_id: str) -> Dict[str, Any]:
        """Cancel immediately (used when an account is deleted)."""
        if not subscription_id:
            raise ValueError("subscription_id is required")
        path = "/v1/subscriptions/" + urllib.parse.quote(subscription_id, safe="")
        return self._request("DELETE", path)

    def _request(
        self, method: str, path: str, params: Optional[Mapping[str, Any]] = None
    ) -> Dict[str, Any]:
        url = API_BASE + path
        headers = {
            "Authorization": f"Bearer {self._secret_key}",
            "Accept": "application/json",
        }
        body: Optional[bytes] = None
        if params:
            encoded = encode_form(params)
            if method in ("GET", "DELETE"):
                url = f"{url}?{encoded}"
            else:
                body = encoded.encode("ascii")
                headers["Content-Type"] = "application/x-www-form-urlencoded"
        try:
            status, raw = self._transport(method, url, headers, body, self.timeout)
        except OSError as exc:  # URLError, timeouts, TLS and connection errors
            raise StripeError(f"could not reach Stripe: {exc}", status=0) from exc
        data = _json_or_none(raw)
        if 200 <= status < 300:
            if not isinstance(data, dict):
                raise StripeError("Stripe returned a body that is not a JSON object", status=status)
            return data
        error = data.get("error") if isinstance(data, dict) else None
        if isinstance(error, dict) and error.get("message"):
            raise StripeError(
                str(error["message"]),
                status=status,
                code=error.get("code"),
                error_type=error.get("type"),
                param=error.get("param"),
            )
        raise StripeError(f"Stripe returned HTTP {status}", status=status)


def _json_or_none(raw: Any) -> Any:
    if not raw:
        return None
    try:
        return json.loads(raw)
    except (TypeError, ValueError):
        return None


# --------------------------------------------------------------------------- webhooks


def verify_webhook(
    payload: bytes,
    sig_header: str,
    secret: str,
    *,
    now: Optional[float] = None,
    tolerance: int = 300,
) -> Dict[str, Any]:
    """Verify a Stripe webhook and return the parsed event.

    ``payload`` must be the raw request body. ``sig_header`` is the
    ``Stripe-Signature`` header: ``t=<unix>,v1=<hex>[,v1=<hex>...]`` (other
    schemes such as ``v0`` are ignored). The expected signature is the
    HMAC-SHA256 of ``"<t>." + payload`` keyed with the endpoint secret
    (``whsec_...``); any matching ``v1`` passes. A timestamp more than
    ``tolerance`` seconds from ``now`` is rejected (``tolerance <= 0`` turns that
    check off, as in Stripe's libraries).
    """
    if not secret:
        raise WebhookError("no webhook secret configured")
    if isinstance(payload, str):
        payload = payload.encode("utf-8")
    elif not isinstance(payload, bytes):
        payload = bytes(payload)
    timestamp, signatures = _parse_signature_header(sig_header)
    signed = f"{timestamp}.".encode("ascii") + payload
    expected = hmac.new(secret.encode("utf-8"), signed, hashlib.sha256).hexdigest().encode("ascii")
    if not any(
        hmac.compare_digest(expected, candidate.encode("utf-8")) for candidate in signatures
    ):
        raise WebhookError("signature mismatch")
    current = time.time() if now is None else now
    if tolerance > 0 and abs(current - timestamp) > tolerance:
        raise WebhookError("timestamp outside the tolerance window")
    try:
        event = json.loads(payload)
    except ValueError:
        raise WebhookError("payload is not valid JSON") from None
    if not isinstance(event, dict) or not event.get("id") or not event.get("type"):
        raise WebhookError("payload is not a Stripe event")
    return event


def _parse_signature_header(sig_header: str) -> Tuple[int, List[str]]:
    if not sig_header:
        raise WebhookError("missing Stripe-Signature header")
    timestamp: Optional[str] = None
    signatures: List[str] = []
    for item in sig_header.split(","):
        key, sep, value = item.strip().partition("=")
        if not sep:
            continue
        if key == "t" and timestamp is None:
            timestamp = value.strip()
        elif key == "v1" and value.strip():
            signatures.append(value.strip())
    if timestamp is None:
        raise WebhookError("no timestamp in Stripe-Signature header")
    if not re.fullmatch(r"\d{1,12}", timestamp):
        raise WebhookError("timestamp in Stripe-Signature header is not an integer")
    if not signatures:
        raise WebhookError("no v1 signature in Stripe-Signature header")
    return int(timestamp), signatures


# --------------------------------------------------------------------------- state


@dataclass(frozen=True)
class SubscriptionState:
    account_id: str
    customer_id: str
    subscription_id: str
    status: str  # "active" | "trialing" | "past_due" | "canceled" | "incomplete"
    current_period_end: Optional[str]
    past_due_since: Optional[str]


class EventRefs(NamedTuple):
    """Ids an event carries, so the webhook route can load the current state."""

    account_id: Optional[str]
    customer_id: Optional[str]
    subscription_id: Optional[str]


def event_refs(event: Mapping[str, Any]) -> EventRefs:
    """Account, customer and subscription ids found in a handled event.

    The account id comes from ``client_reference_id`` on checkout sessions and
    from the ``account_id`` metadata set at checkout otherwise. Load the state by
    account id when present, else by subscription id, else by customer id;
    :func:`apply_event` still refuses to overwrite a state that belongs to
    another customer or subscription.
    """
    etype = str(event.get("type") or "")
    obj = _event_object(event)
    if obj is None:
        return EventRefs(None, None, None)
    customer = _id(obj.get("customer"))
    if etype.startswith("checkout.session."):
        account = _str(obj.get("client_reference_id")) or _metadata_account(obj)
        return EventRefs(account, customer, _id(obj.get("subscription")))
    if etype.startswith("customer.subscription."):
        return EventRefs(_metadata_account(obj), customer, _id(obj.get("id")))
    if etype.startswith("invoice."):
        parent = obj.get("parent")
        details = parent.get("subscription_details") if isinstance(parent, Mapping) else None
        if not isinstance(details, Mapping):
            details = obj.get("subscription_details")  # API versions before 2025-03-31
        account = _metadata_account(details) if isinstance(details, Mapping) else None
        return EventRefs(account, customer, _invoice_subscription_id(obj))
    return EventRefs(None, customer, None)


def apply_event(
    event: Dict[str, Any], current: Optional[SubscriptionState], *, now: str
) -> Optional[SubscriptionState]:
    """Return the state after a verified Stripe ``event``. Pure.

    - ``checkout.session.completed`` creates the state (active; incomplete while
      an asynchronous payment is still unpaid).
    - ``customer.subscription.created``/``updated`` map the Stripe status and
      period end; entering past_due starts the grace clock once, leaving it stops
      it. A canceled subscription stays canceled.
    - ``customer.subscription.deleted`` cancels.
    - ``invoice.payment_failed`` makes an active or trialing plan past due.
    - ``invoice.paid`` makes it active again and stops the grace clock.

    Other events, and events for another customer or subscription than
    ``current``, return ``current`` unchanged.
    """
    stamp = _iso(_parse_utc(now))
    obj = _event_object(event)
    handler = _HANDLERS.get(str(event.get("type") or ""))
    if obj is None or handler is None:
        return current
    return handler(obj, current, stamp)


def _on_checkout_completed(
    obj: Mapping[str, Any], current: Optional[SubscriptionState], now: str
) -> Optional[SubscriptionState]:
    if obj.get("mode") not in (None, "subscription"):
        return current
    account_id = _str(obj.get("client_reference_id"))
    customer_id = _id(obj.get("customer"))
    subscription_id = _id(obj.get("subscription"))
    if not (account_id and customer_id and subscription_id):
        return current
    status = "incomplete" if obj.get("payment_status") == "unpaid" else "active"
    period_end = None
    if current is not None and current.subscription_id == subscription_id:
        period_end = current.current_period_end
    return SubscriptionState(
        account_id=account_id,
        customer_id=customer_id,
        subscription_id=subscription_id,
        status=status,
        current_period_end=period_end,
        past_due_since=None,
    )


def _on_subscription_changed(
    obj: Mapping[str, Any], current: Optional[SubscriptionState], now: str
) -> Optional[SubscriptionState]:
    if current is None or not _same_subscription(
        current, _id(obj.get("id")), _id(obj.get("customer"))
    ):
        return current
    if current.status == "canceled":
        return current  # canceled is final in Stripe; a late snapshot cannot revive it
    raw = str(obj.get("status") or "")
    status = _STRIPE_STATUS.get(raw)
    if status is None:
        return current
    if raw == "incomplete" and current.status != "incomplete":
        return current  # Stripe never returns to incomplete: a stale creation snapshot
    return replace(
        current,
        status=status,
        current_period_end=_period_end(obj) or current.current_period_end,
        past_due_since=_grace_start(status, current, now),
    )


def _on_subscription_deleted(
    obj: Mapping[str, Any], current: Optional[SubscriptionState], now: str
) -> Optional[SubscriptionState]:
    if current is None or not _same_subscription(
        current, _id(obj.get("id")), _id(obj.get("customer"))
    ):
        return current
    return replace(
        current,
        status="canceled",
        current_period_end=_period_end(obj) or current.current_period_end,
        past_due_since=None,
    )


def _on_invoice_payment_failed(
    obj: Mapping[str, Any], current: Optional[SubscriptionState], now: str
) -> Optional[SubscriptionState]:
    if current is None or not _same_subscription(
        current, _invoice_subscription_id(obj), _id(obj.get("customer"))
    ):
        return current
    if current.status in ("canceled", "incomplete"):
        return current  # a first payment that fails never starts a grace period
    return replace(current, status="past_due", past_due_since=current.past_due_since or now)


def _on_invoice_paid(
    obj: Mapping[str, Any], current: Optional[SubscriptionState], now: str
) -> Optional[SubscriptionState]:
    if current is None or not _same_subscription(
        current, _invoice_subscription_id(obj), _id(obj.get("customer"))
    ):
        return current
    if current.status == "canceled":
        return current
    if current.status == "trialing" and not _positive(obj.get("amount_paid")):
        return current  # the $0 invoice that opens a trial
    return replace(current, status="active", past_due_since=None)


_HANDLERS: Dict[
    str,
    Callable[[Mapping[str, Any], Optional[SubscriptionState], str], Optional[SubscriptionState]],
] = {
    "checkout.session.completed": _on_checkout_completed,
    "customer.subscription.created": _on_subscription_changed,
    "customer.subscription.updated": _on_subscription_changed,
    "customer.subscription.deleted": _on_subscription_deleted,
    "invoice.payment_failed": _on_invoice_payment_failed,
    "invoice.paid": _on_invoice_paid,
}


def _same_subscription(
    current: SubscriptionState, subscription_id: Optional[str], customer_id: Optional[str]
) -> bool:
    if not subscription_id or subscription_id != current.subscription_id:
        return False
    return not customer_id or customer_id == current.customer_id


def _grace_start(status: str, current: SubscriptionState, now: str) -> Optional[str]:
    if status != "past_due":
        return None
    return current.past_due_since or now


def _period_end(subscription: Mapping[str, Any]) -> Optional[str]:
    """``current_period_end`` as UTC ISO.

    Stripe API versions before 2025-03-31 put it on the subscription; later
    versions put it on each subscription item (the latest one wins).
    """
    top = _iso_from_unix(subscription.get("current_period_end"))
    if top:
        return top
    items = subscription.get("items")
    data = items.get("data") if isinstance(items, Mapping) else None
    ends: List[float] = [
        float(item["current_period_end"])
        for item in (data or [])
        if isinstance(item, Mapping) and _positive(item.get("current_period_end"))
    ]
    return _iso_from_unix(max(ends)) if ends else None


def _invoice_subscription_id(invoice: Mapping[str, Any]) -> Optional[str]:
    """Subscription id of an invoice in old (``subscription``) and new
    (``parent.subscription_details.subscription``) API shapes, else from a line."""
    found = _id(invoice.get("subscription"))
    if found:
        return found
    parent = invoice.get("parent")
    if isinstance(parent, Mapping):
        details = parent.get("subscription_details")
        if isinstance(details, Mapping) and _id(details.get("subscription")):
            return _id(details.get("subscription"))
    lines = invoice.get("lines")
    for line in (lines.get("data") if isinstance(lines, Mapping) else None) or []:
        if not isinstance(line, Mapping):
            continue
        found = _id(line.get("subscription"))
        line_parent = line.get("parent")
        if not found and isinstance(line_parent, Mapping):
            item = line_parent.get("subscription_item_details")
            if isinstance(item, Mapping):
                found = _id(item.get("subscription"))
        if found:
            return found
    return None


def _event_object(event: Mapping[str, Any]) -> Optional[Mapping[str, Any]]:
    data = event.get("data") if isinstance(event, Mapping) else None
    obj = data.get("object") if isinstance(data, Mapping) else None
    return obj if isinstance(obj, Mapping) else None


def _metadata_account(obj: Mapping[str, Any]) -> Optional[str]:
    metadata = obj.get("metadata")
    return _str(metadata.get("account_id")) if isinstance(metadata, Mapping) else None


def _id(value: Any) -> Optional[str]:
    """A Stripe reference: an id string, or an expanded object with ``id``."""
    if isinstance(value, Mapping):
        value = value.get("id")
    return _str(value)


def _str(value: Any) -> Optional[str]:
    return value if isinstance(value, str) and value else None


def _positive(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0


# --------------------------------------------------------------------------- access


def tracking_allowed(
    state: Optional[SubscriptionState],
    *,
    now: str,
    grace_days: int = GRACE_DAYS,
    billing_enabled: bool = True,
) -> bool:
    """May scheduled and manual runs start for this account?

    Billing disabled: always. No state: no. Active or trialing: yes. Past due:
    for ``grace_days`` from ``past_due_since`` (inclusive), then no. Canceled,
    incomplete or unknown: no.
    """
    if not billing_enabled:
        return True
    if state is None:
        return False
    if state.status in ("active", "trialing"):
        return True
    if state.status != "past_due":
        return False
    moment = _parse_utc(now)
    if not state.past_due_since:
        return False
    try:
        since = _parse_utc(state.past_due_since)
    except ValueError:
        return False
    return moment - since <= timedelta(days=grace_days)


def quotas_for(
    state: Optional[SubscriptionState],
    billing_enabled: bool = True,
    *,
    now: Optional[str] = None,
    grace_days: int = GRACE_DAYS,
) -> Dict[str, int]:
    """:data:`PRO_QUOTAS` while tracking is allowed or billing is disabled,
    else :data:`READ_ONLY_QUOTAS`. Returns a new dict each call."""
    if not billing_enabled:
        return dict(PRO_QUOTAS)
    allowed = tracking_allowed(state, now=now or utc_now_iso(), grace_days=grace_days)
    return dict(PRO_QUOTAS if allowed else READ_ONLY_QUOTAS)


def billing_enabled(env: Optional[Mapping[str, str]] = None) -> bool:
    """True only when the Stripe secret key, webhook secret and price id are all set.

    ``env`` defaults to ``os.environ``.
    """
    source: Mapping[str, str] = os.environ if env is None else env
    return all((source.get(key) or "").strip() for key in BILLING_ENV_KEYS)
