"""Contract tests for cloud.billing (openspec/changes/add-hosted-app, billing).

No network: Stripe API calls go through a recording fake transport, and the
webhook payloads are the hand-written fixtures in tests/cloud_fixtures/stripe/.
The fixtures cover both Stripe payload shapes: before API version 2025-03-31
(``current_period_end`` on the subscription, ``invoice.subscription``) and after
it (``current_period_end`` on subscription items,
``invoice.parent.subscription_details.subscription``).
"""
from __future__ import annotations

import copy
import hashlib
import hmac
import io
import json
import time
import urllib.error
import urllib.request
from dataclasses import replace
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import parse_qsl

import pytest

from cloud import billing
from cloud.billing import (
    PRO_QUOTAS,
    READ_ONLY_QUOTAS,
    EventRefs,
    StripeClient,
    StripeError,
    SubscriptionState,
    WebhookError,
    apply_event,
    billing_enabled,
    encode_form,
    event_refs,
    quotas_for,
    tracking_allowed,
    verify_webhook,
)

FIXTURES = Path(__file__).parent / "cloud_fixtures" / "stripe"

WHSEC = "whsec_test_9f8e7d6c5b4a39281706f5e4d3c2b1a0"
SK = "sk_test_51QmZqKLkdIwHu7ixFakeKeyForTestsOnly0000wxyz"
T0 = 1798092005  # 2026-12-24T06:00:05Z, checkout.session.completed

ACCOUNT = "acc_7c9e6679742540de"
CUSTOMER = "cus_RfX2kq8VbN3pLm"
SUBSCRIPTION = "sub_1QnB7pLkdIwHu7ixZx9YvW8u"
PRICE = "price_1QmZw9LkdIwHu7ixP4ro2900"

NOW = "2027-01-10T12:00:00Z"


def fixture_bytes(name: str) -> bytes:
    return (FIXTURES / f"{name}.json").read_bytes()


def fixture(name: str) -> Dict[str, Any]:
    return json.loads(fixture_bytes(name))


def sign(payload: bytes, secret: str = WHSEC, t: int = T0) -> str:
    digest = hmac.new(secret.encode("utf-8"), f"{t}.".encode("ascii") + payload, hashlib.sha256)
    return f"t={t},v1={digest.hexdigest()}"


def state(**overrides: Any) -> SubscriptionState:
    base = SubscriptionState(
        account_id=ACCOUNT,
        customer_id=CUSTOMER,
        subscription_id=SUBSCRIPTION,
        status="active",
        current_period_end="2027-01-24T06:00:00Z",
        past_due_since=None,
    )
    return replace(base, **overrides)


def subscription_event(status: str, event_type: str = "customer.subscription.updated") -> Dict[str, Any]:
    event = fixture("event_customer_subscription_updated_past_due")
    event["type"] = event_type
    event["data"]["object"]["status"] = status
    return event


# --------------------------------------------------------------------------- webhooks


class TestVerifyWebhook:
    def test_valid_signature_returns_parsed_event(self) -> None:
        payload = fixture_bytes("event_checkout_session_completed")
        event = verify_webhook(payload, sign(payload), WHSEC, now=T0 + 3)
        assert event["id"] == "evt_1QnB7tLkdIwHu7ixK9b2Jc4D"
        assert event["type"] == "checkout.session.completed"
        assert event["data"]["object"]["client_reference_id"] == ACCOUNT

    def test_tampered_payload_is_rejected(self) -> None:
        payload = fixture_bytes("event_checkout_session_completed")
        header = sign(payload)
        tampered = payload.replace(ACCOUNT.encode(), b"acc_attacker0000000")
        assert tampered != payload
        with pytest.raises(WebhookError) as err:
            verify_webhook(tampered, header, WHSEC, now=T0)
        assert err.value.reason == "signature mismatch"

    def test_wrong_secret_is_rejected(self) -> None:
        payload = fixture_bytes("event_invoice_paid")
        header = sign(payload, secret="whsec_some_other_endpoint_secret")
        with pytest.raises(WebhookError, match="signature mismatch"):
            verify_webhook(payload, header, WHSEC, now=T0)

    def test_stale_timestamp_is_rejected(self) -> None:
        payload = fixture_bytes("event_invoice_paid")
        header = sign(payload, t=T0)
        assert verify_webhook(payload, header, WHSEC, now=T0 + 300)["type"] == "invoice.paid"
        with pytest.raises(WebhookError) as err:
            verify_webhook(payload, header, WHSEC, now=T0 + 301)
        assert "tolerance" in err.value.reason

    def test_timestamp_far_in_the_future_is_rejected(self) -> None:
        payload = fixture_bytes("event_invoice_paid")
        with pytest.raises(WebhookError, match="tolerance"):
            verify_webhook(payload, sign(payload, t=T0 + 3600), WHSEC, now=T0)

    def test_custom_and_disabled_tolerance(self) -> None:
        payload = fixture_bytes("event_invoice_paid")
        header = sign(payload, t=T0)
        with pytest.raises(WebhookError, match="tolerance"):
            verify_webhook(payload, header, WHSEC, now=T0 + 61, tolerance=60)
        assert verify_webhook(payload, header, WHSEC, now=T0 + 86_400, tolerance=0)

    def test_default_now_is_the_current_time(self) -> None:
        payload = fixture_bytes("event_invoice_paid")
        assert verify_webhook(payload, sign(payload, t=int(time.time())), WHSEC)
        with pytest.raises(WebhookError, match="tolerance"):
            verify_webhook(payload, sign(payload, t=T0), WHSEC)  # signed in 2026

    def test_any_of_several_v1_signatures_may_match(self) -> None:
        payload = fixture_bytes("event_customer_subscription_deleted")
        good = sign(payload).split("v1=")[1]
        old = sign(payload, secret="whsec_rolled_secret").split("v1=")[1]
        header = f"t={T0},v1={old},v1={good},v0=6ffbb59b2300aae63f272406069a9788598b792a944a07aba816edb039989a39"
        assert verify_webhook(payload, header, WHSEC, now=T0)["type"] == "customer.subscription.deleted"
        header_spaced = f"t={T0}, v1={good} , v1={old}"
        assert verify_webhook(payload, header_spaced, WHSEC, now=T0)

    def test_only_non_matching_v1_signatures_fail(self) -> None:
        payload = fixture_bytes("event_customer_subscription_deleted")
        bad = sign(payload, secret="whsec_a").split("v1=")[1]
        worse = sign(payload, secret="whsec_b").split("v1=")[1]
        with pytest.raises(WebhookError, match="signature mismatch"):
            verify_webhook(payload, f"t={T0},v1={bad},v1={worse}", WHSEC, now=T0)

    def test_v0_alone_is_not_accepted(self) -> None:
        payload = fixture_bytes("event_invoice_paid")
        sig = sign(payload).split("v1=")[1]
        with pytest.raises(WebhookError, match="no v1 signature"):
            verify_webhook(payload, f"t={T0},v0={sig}", WHSEC, now=T0)

    @pytest.mark.parametrize(
        "header, reason",
        [
            ("", "missing Stripe-Signature header"),
            ("v1=abc", "no timestamp in Stripe-Signature header"),
            (f"t={T0}", "no v1 signature in Stripe-Signature header"),
            (f"t={T0},v1=", "no v1 signature in Stripe-Signature header"),
            ("t=yesterday,v1=abc", "timestamp in Stripe-Signature header is not an integer"),
            ("garbage", "no timestamp in Stripe-Signature header"),
        ],
    )
    def test_malformed_headers(self, header: str, reason: str) -> None:
        payload = fixture_bytes("event_invoice_paid")
        with pytest.raises(WebhookError) as err:
            verify_webhook(payload, header, WHSEC, now=T0)
        assert err.value.reason == reason

    def test_signature_from_another_timestamp_does_not_verify(self) -> None:
        payload = fixture_bytes("event_invoice_paid")
        sig = sign(payload, t=T0).split("v1=")[1]
        with pytest.raises(WebhookError, match="signature mismatch"):
            verify_webhook(payload, f"t={T0 + 1},v1={sig}", WHSEC, now=T0)

    def test_missing_secret_is_rejected(self) -> None:
        payload = fixture_bytes("event_invoice_paid")
        with pytest.raises(WebhookError, match="no webhook secret configured"):
            verify_webhook(payload, sign(payload), "", now=T0)

    @pytest.mark.parametrize(
        "payload, reason",
        [
            (b"not json", "payload is not valid JSON"),
            (b"[1, 2]", "payload is not a Stripe event"),
            (b'{"object": "event", "type": "invoice.paid"}', "payload is not a Stripe event"),
        ],
    )
    def test_signed_payload_that_is_not_an_event(self, payload: bytes, reason: str) -> None:
        with pytest.raises(WebhookError) as err:
            verify_webhook(payload, sign(payload), WHSEC, now=T0)
        assert err.value.reason == reason

    def test_str_payload_is_signed_as_utf8(self) -> None:
        payload = fixture_bytes("event_invoice_paid")
        assert verify_webhook(payload.decode("utf-8"), sign(payload), WHSEC, now=T0)

    def test_webhook_error_is_a_value_error(self) -> None:
        assert issubclass(WebhookError, ValueError)


# --------------------------------------------------------------------------- apply_event


class TestLifecycle:
    def test_fixture_lifecycle_end_to_end(self) -> None:
        s = apply_event(fixture("event_checkout_session_completed"), None, now="2026-12-24T06:00:05Z")
        assert s == SubscriptionState(ACCOUNT, CUSTOMER, SUBSCRIPTION, "active", None, None)

        # Pre-2025-03-31 payload: current_period_end on the subscription.
        s = apply_event(fixture("event_customer_subscription_created"), s, now="2026-12-24T06:00:06Z")
        assert s is not None and s.status == "active"
        assert s.current_period_end == "2027-01-24T06:00:00Z"

        # Renewal fails: newer invoice shape (parent.subscription_details).
        s = apply_event(fixture("event_invoice_payment_failed"), s, now="2027-01-24T07:02:13Z")
        assert s is not None and s.status == "past_due"
        assert s.past_due_since == "2027-01-24T07:02:13Z"

        # Newer subscription shape: current_period_end on the item. The grace
        # clock keeps its first start.
        s = apply_event(
            fixture("event_customer_subscription_updated_past_due"), s, now="2027-01-24T07:02:14Z"
        )
        assert s is not None and s.status == "past_due"
        assert s.past_due_since == "2027-01-24T07:02:13Z"
        assert s.current_period_end == "2027-02-24T06:00:00Z"

        # Retry succeeds: older invoice shape (invoice.subscription).
        s = apply_event(fixture("event_invoice_paid"), s, now="2027-01-27T09:14:51Z")
        assert s is not None and s.status == "active" and s.past_due_since is None
        assert s.current_period_end == "2027-02-24T06:00:00Z"

        s = apply_event(fixture("event_customer_subscription_deleted"), s, now="2027-03-02T10:20:30Z")
        assert s == SubscriptionState(
            ACCOUNT, CUSTOMER, SUBSCRIPTION, "canceled", "2027-03-24T06:00:00Z", None
        )

    def test_apply_event_does_not_mutate_its_inputs(self) -> None:
        event = fixture("event_customer_subscription_updated_past_due")
        before = copy.deepcopy(event)
        current = state()
        apply_event(event, current, now=NOW)
        assert event == before
        assert current == state()


class TestCheckoutCompleted:
    def test_creates_active_state(self) -> None:
        s = apply_event(fixture("event_checkout_session_completed"), None, now=NOW)
        assert s == SubscriptionState(ACCOUNT, CUSTOMER, SUBSCRIPTION, "active", None, None)

    def test_replaces_the_state_of_an_earlier_subscription(self) -> None:
        old = state(subscription_id="sub_old", status="canceled", current_period_end="2026-06-01T00:00:00Z")
        s = apply_event(fixture("event_checkout_session_completed"), old, now=NOW)
        assert s == SubscriptionState(ACCOUNT, CUSTOMER, SUBSCRIPTION, "active", None, None)

    def test_keeps_period_end_already_known_for_the_same_subscription(self) -> None:
        current = state(status="active", current_period_end="2027-01-24T06:00:00Z")
        s = apply_event(fixture("event_checkout_session_completed"), current, now=NOW)
        assert s is not None and s.current_period_end == "2027-01-24T06:00:00Z"

    def test_unpaid_async_payment_is_incomplete_until_paid(self) -> None:
        event = fixture("event_checkout_session_completed")
        event["data"]["object"]["payment_status"] = "unpaid"
        s = apply_event(event, None, now=NOW)
        assert s is not None and s.status == "incomplete"
        assert not tracking_allowed(s, now=NOW)
        s = apply_event(fixture("event_invoice_paid"), s, now=NOW)
        assert s is not None and s.status == "active"

    def test_trial_checkout_without_payment_is_active(self) -> None:
        event = fixture("event_checkout_session_completed")
        event["data"]["object"]["payment_status"] = "no_payment_required"
        s = apply_event(event, None, now=NOW)
        assert s is not None and s.status == "active"

    def test_expanded_customer_and_subscription_objects(self) -> None:
        event = fixture("event_checkout_session_completed")
        obj = event["data"]["object"]
        obj["customer"] = {"id": CUSTOMER, "object": "customer"}
        obj["subscription"] = {"id": SUBSCRIPTION, "object": "subscription"}
        s = apply_event(event, None, now=NOW)
        assert s is not None and (s.customer_id, s.subscription_id) == (CUSTOMER, SUBSCRIPTION)

    @pytest.mark.parametrize("field", ["client_reference_id", "customer", "subscription"])
    def test_missing_reference_changes_nothing(self, field: str) -> None:
        event = fixture("event_checkout_session_completed")
        event["data"]["object"][field] = None
        assert apply_event(event, None, now=NOW) is None
        current = state(status="canceled")
        assert apply_event(event, current, now=NOW) is current

    def test_one_time_payment_checkout_is_ignored(self) -> None:
        event = fixture("event_checkout_session_completed")
        event["data"]["object"]["mode"] = "payment"
        assert apply_event(event, None, now=NOW) is None


class TestSubscriptionChanged:
    @pytest.mark.parametrize(
        "stripe_status, expected",
        [
            ("active", "active"),
            ("trialing", "trialing"),
            ("past_due", "past_due"),
            ("unpaid", "past_due"),
            ("canceled", "canceled"),
            ("incomplete_expired", "canceled"),
            ("paused", "incomplete"),
        ],
    )
    @pytest.mark.parametrize("event_type", ["customer.subscription.created", "customer.subscription.updated"])
    def test_status_mapping(self, event_type: str, stripe_status: str, expected: str) -> None:
        s = apply_event(subscription_event(stripe_status, event_type), state(), now=NOW)
        assert s is not None and s.status == expected
        assert s.current_period_end == "2027-02-24T06:00:00Z"

    def test_entering_past_due_starts_the_grace_clock_once(self) -> None:
        s = apply_event(subscription_event("past_due"), state(), now="2027-01-24T07:02:13Z")
        assert s is not None and s.past_due_since == "2027-01-24T07:02:13Z"
        s = apply_event(subscription_event("past_due"), s, now="2027-01-26T07:02:13Z")
        assert s is not None and s.past_due_since == "2027-01-24T07:02:13Z"
        s = apply_event(subscription_event("unpaid"), s, now="2027-02-05T00:00:00Z")
        assert s is not None and s.status == "past_due"
        assert s.past_due_since == "2027-01-24T07:02:13Z"

    @pytest.mark.parametrize("stripe_status", ["active", "trialing", "canceled", "paused"])
    def test_leaving_past_due_clears_the_grace_clock(self, stripe_status: str) -> None:
        current = state(status="past_due", past_due_since="2027-01-24T07:02:13Z")
        s = apply_event(subscription_event(stripe_status), current, now=NOW)
        assert s is not None and s.past_due_since is None

    def test_legacy_period_end_on_the_subscription(self) -> None:
        current = state(current_period_end=None)
        s = apply_event(fixture("event_customer_subscription_created"), current, now=NOW)
        assert s is not None and s.current_period_end == "2027-01-24T06:00:00Z"

    def test_missing_period_end_keeps_the_known_one(self) -> None:
        event = subscription_event("active")
        event["data"]["object"]["items"]["data"][0].pop("current_period_end")
        s = apply_event(event, state(current_period_end="2027-01-24T06:00:00Z"), now=NOW)
        assert s is not None and s.current_period_end == "2027-01-24T06:00:00Z"

    def test_unknown_stripe_status_changes_nothing(self) -> None:
        current = state()
        assert apply_event(subscription_event("frozen"), current, now=NOW) is current

    def test_late_incomplete_creation_snapshot_does_not_downgrade(self) -> None:
        current = state(status="active")
        event = subscription_event("incomplete", "customer.subscription.created")
        assert apply_event(event, current, now=NOW) is current
        pending = state(status="incomplete", current_period_end=None)
        s = apply_event(event, pending, now=NOW)
        assert s is not None and s.status == "incomplete"
        assert s.current_period_end == "2027-02-24T06:00:00Z"

    def test_canceled_subscription_is_not_revived_by_a_late_update(self) -> None:
        current = state(status="canceled")
        assert apply_event(subscription_event("active"), current, now=NOW) is current
        assert apply_event(subscription_event("past_due"), current, now=NOW) is current

    def test_deleted_cancels_and_clears_the_grace_clock(self) -> None:
        current = state(status="past_due", past_due_since="2027-01-24T07:02:13Z")
        s = apply_event(fixture("event_customer_subscription_deleted"), current, now=NOW)
        assert s is not None
        assert (s.status, s.past_due_since) == ("canceled", None)
        assert s.current_period_end == "2027-03-24T06:00:00Z"


class TestInvoices:
    def test_payment_failed_makes_active_plan_past_due(self) -> None:
        s = apply_event(fixture("event_invoice_payment_failed"), state(), now="2027-01-24T07:02:13Z")
        assert s is not None
        assert (s.status, s.past_due_since) == ("past_due", "2027-01-24T07:02:13Z")

    def test_payment_failed_again_keeps_the_first_grace_start(self) -> None:
        current = state(status="past_due", past_due_since="2027-01-24T07:02:13Z")
        s = apply_event(fixture("event_invoice_payment_failed"), current, now="2027-01-28T07:00:41Z")
        assert s is not None and s.past_due_since == "2027-01-24T07:02:13Z"

    def test_payment_failed_at_trial_end_is_past_due(self) -> None:
        s = apply_event(fixture("event_invoice_payment_failed"), state(status="trialing"), now=NOW)
        assert s is not None and s.status == "past_due"

    @pytest.mark.parametrize("status", ["canceled", "incomplete"])
    def test_payment_failed_never_grants_grace_without_a_paid_plan(self, status: str) -> None:
        current = state(status=status)
        assert apply_event(fixture("event_invoice_payment_failed"), current, now=NOW) is current

    def test_paid_restores_active_and_clears_the_grace_clock(self) -> None:
        current = state(status="past_due", past_due_since="2027-01-24T07:02:13Z")
        s = apply_event(fixture("event_invoice_paid"), current, now=NOW)
        assert s is not None and (s.status, s.past_due_since) == ("active", None)

    def test_paid_in_the_newer_invoice_shape(self) -> None:
        event = fixture("event_invoice_payment_failed")
        event["type"] = "invoice.paid"
        event["data"]["object"].update({"status": "paid", "amount_paid": 2900, "amount_remaining": 0})
        current = state(status="past_due", past_due_since="2027-01-24T07:02:13Z")
        s = apply_event(event, current, now=NOW)
        assert s is not None and s.status == "active"

    def test_subscription_id_from_a_line_item(self) -> None:
        event = fixture("event_invoice_payment_failed")
        event["data"]["object"]["parent"] = None
        s = apply_event(event, state(), now=NOW)
        assert s is not None and s.status == "past_due"

    def test_paid_does_not_revive_a_canceled_plan(self) -> None:
        current = state(status="canceled")
        assert apply_event(fixture("event_invoice_paid"), current, now=NOW) is current

    def test_zero_amount_trial_invoice_keeps_trialing(self) -> None:
        event = fixture("event_invoice_paid")
        event["data"]["object"].update({"amount_paid": 0, "billing_reason": "subscription_create"})
        current = state(status="trialing")
        assert apply_event(event, current, now=NOW) is current
        s = apply_event(fixture("event_invoice_paid"), current, now=NOW)
        assert s is not None and s.status == "active"

    def test_invoice_without_a_subscription_is_ignored(self) -> None:
        event = fixture("event_invoice_paid")
        obj = event["data"]["object"]
        obj["subscription"] = None
        for line in obj["lines"]["data"]:
            line["subscription"] = None
        current = state(status="past_due", past_due_since="2027-01-24T07:02:13Z")
        assert apply_event(event, current, now=NOW) is current


class TestIsolation:
    EVENTS = [
        "event_customer_subscription_created",
        "event_customer_subscription_updated_past_due",
        "event_customer_subscription_deleted",
        "event_invoice_payment_failed",
        "event_invoice_paid",
    ]

    @pytest.mark.parametrize("name", EVENTS)
    def test_event_for_another_subscription_does_not_overwrite(self, name: str) -> None:
        current = state(subscription_id="sub_1ZzOtherSubscription00", status="past_due",
                        past_due_since="2027-01-24T07:02:13Z")
        assert apply_event(fixture(name), current, now=NOW) is current

    @pytest.mark.parametrize("name", EVENTS)
    def test_event_for_another_customer_does_not_overwrite(self, name: str) -> None:
        current = state(customer_id="cus_SomeoneElse0000", status="past_due",
                        past_due_since="2027-01-24T07:02:13Z")
        assert apply_event(fixture(name), current, now=NOW) is current

    @pytest.mark.parametrize("name", EVENTS)
    def test_only_checkout_creates_state(self, name: str) -> None:
        assert apply_event(fixture(name), None, now=NOW) is None

    @pytest.mark.parametrize(
        "event",
        [
            {"id": "evt_1", "type": "customer.updated", "data": {"object": {"id": CUSTOMER, "object": "customer"}}},
            {"id": "evt_2", "type": "charge.refunded", "data": {"object": {"id": "ch_1", "customer": CUSTOMER}}},
            {"id": "evt_3", "type": "invoice.paid", "data": {}},
            {"id": "evt_4", "type": "customer.subscription.updated"},
            {"id": "evt_5", "type": "invoice.paid", "data": {"object": "in_123"}},
        ],
    )
    def test_unknown_or_malformed_events_return_current(self, event: Dict[str, Any]) -> None:
        current = state(status="past_due", past_due_since="2027-01-24T07:02:13Z")
        assert apply_event(event, current, now=NOW) is current
        assert apply_event(event, None, now=NOW) is None


class TestNow:
    @pytest.mark.parametrize(
        "now",
        ["2027-01-24T07:02:13Z", "2027-01-24T07:02:13.123456+00:00", "2027-01-24T08:02:13+01:00",
         "2027-01-24T07:02:13", "2027-01-24T07:02:13.5Z"],
    )
    def test_grace_start_is_stored_as_utc_iso(self, now: str) -> None:
        s = apply_event(fixture("event_invoice_payment_failed"), state(), now=now)
        assert s is not None and s.past_due_since == "2027-01-24T07:02:13Z"

    def test_invalid_now_raises(self) -> None:
        with pytest.raises(ValueError):
            apply_event(fixture("event_invoice_payment_failed"), state(), now="next tuesday")


class TestEventRefs:
    def test_checkout(self) -> None:
        refs = event_refs(fixture("event_checkout_session_completed"))
        assert refs == EventRefs(ACCOUNT, CUSTOMER, SUBSCRIPTION)

    @pytest.mark.parametrize(
        "name",
        [
            "event_customer_subscription_created",
            "event_customer_subscription_updated_past_due",
            "event_customer_subscription_deleted",
            "event_invoice_payment_failed",
            "event_invoice_paid",
        ],
    )
    def test_subscription_and_invoice_events_in_both_shapes(self, name: str) -> None:
        assert event_refs(fixture(name)) == EventRefs(ACCOUNT, CUSTOMER, SUBSCRIPTION)

    def test_without_metadata_the_account_is_unknown(self) -> None:
        event = fixture("event_customer_subscription_deleted")
        event["data"]["object"]["metadata"] = {}
        assert event_refs(event) == EventRefs(None, CUSTOMER, SUBSCRIPTION)

    def test_unhandled_and_malformed_events(self) -> None:
        event = {"type": "customer.updated", "data": {"object": {"id": CUSTOMER, "customer": None}}}
        assert event_refs(event) == EventRefs(None, None, None)
        assert event_refs({"type": "invoice.paid"}) == EventRefs(None, None, None)


# --------------------------------------------------------------------------- access


class TestTrackingAllowed:
    SINCE = "2027-01-24T07:02:13Z"

    def past_due(self) -> SubscriptionState:
        return state(status="past_due", past_due_since=self.SINCE)

    @pytest.mark.parametrize(
        "now, allowed",
        [
            ("2027-01-24T07:02:13Z", True),   # day 0
            ("2027-01-30T07:02:13Z", True),   # day 6
            ("2027-01-31T07:02:13Z", True),   # exactly 7 days
            ("2027-01-31T07:02:14Z", False),  # 7 days and 1 second
            ("2027-02-01T07:02:13Z", False),  # day 8
        ],
    )
    def test_grace_period_boundaries(self, now: str, allowed: bool) -> None:
        assert tracking_allowed(self.past_due(), now=now) is allowed

    def test_custom_grace_days(self) -> None:
        assert tracking_allowed(self.past_due(), now="2027-01-27T07:02:13Z", grace_days=3)
        assert not tracking_allowed(self.past_due(), now="2027-01-28T07:02:13Z", grace_days=3)

    @pytest.mark.parametrize("status", ["active", "trialing"])
    def test_paid_statuses_track(self, status: str) -> None:
        assert tracking_allowed(state(status=status), now=NOW)

    @pytest.mark.parametrize("status", ["canceled", "incomplete", "something_new"])
    def test_other_statuses_do_not_track(self, status: str) -> None:
        assert not tracking_allowed(state(status=status), now=NOW)

    def test_no_subscription_does_not_track(self) -> None:
        assert not tracking_allowed(None, now=NOW)

    @pytest.mark.parametrize("since", [None, "", "not a date"])
    def test_past_due_without_a_valid_start_does_not_track(self, since: Optional[str]) -> None:
        assert not tracking_allowed(state(status="past_due", past_due_since=since), now=NOW)

    @pytest.mark.parametrize("current", [None, state(status="canceled"), state(status="incomplete")])
    def test_billing_disabled_tracks_everything(self, current: Optional[SubscriptionState]) -> None:
        assert tracking_allowed(current, now=NOW, billing_enabled=False)

    def test_fixture_flow_pauses_after_the_grace_period(self) -> None:
        s = apply_event(fixture("event_checkout_session_completed"), None, now="2026-12-24T06:00:05Z")
        s = apply_event(fixture("event_invoice_payment_failed"), s, now="2027-01-24T07:02:13Z")
        assert tracking_allowed(s, now="2027-01-30T07:00:00Z")
        assert not tracking_allowed(s, now="2027-02-01T07:00:00Z")
        s = apply_event(fixture("event_invoice_paid"), s, now="2027-02-02T00:00:00Z")
        assert tracking_allowed(s, now="2027-02-02T00:00:00Z")


class TestQuotas:
    def test_pro_quotas(self) -> None:
        assert PRO_QUOTAS == {
            "projects": 3,
            "prompts": 50,
            "engines": 4,
            "manual_runs_per_month": 10,
            "competitors_per_project": 5,
            "fixes_per_month": 20,
            "audits_per_month": 100,
            "history_days": 365,
        }

    def test_read_only_quotas_block_additions_and_keep_history(self) -> None:
        assert set(READ_ONLY_QUOTAS) == set(PRO_QUOTAS)
        for key in ("manual_runs_per_month", "prompts", "fixes_per_month", "audits_per_month", "projects",
                    "competitors_per_project", "engines"):
            assert READ_ONLY_QUOTAS[key] == 0
        assert READ_ONLY_QUOTAS["history_days"] == PRO_QUOTAS["history_days"]

    def test_active_plan_gets_pro_quotas_as_a_copy(self) -> None:
        quotas = quotas_for(state(), True, now=NOW)
        assert quotas == PRO_QUOTAS
        quotas["projects"] = 999
        assert PRO_QUOTAS["projects"] == 3

    def test_no_subscription_is_read_only(self) -> None:
        assert quotas_for(None, True, now=NOW) == READ_ONLY_QUOTAS
        assert quotas_for(state(status="canceled"), now=NOW) == READ_ONLY_QUOTAS

    def test_billing_disabled_gets_pro_quotas(self) -> None:
        assert quotas_for(None, False) == PRO_QUOTAS
        assert quotas_for(state(status="canceled"), billing_enabled=False) == PRO_QUOTAS

    def test_past_due_keeps_quotas_during_grace_only(self) -> None:
        s = state(status="past_due", past_due_since="2027-01-24T07:02:13Z")
        assert quotas_for(s, now="2027-01-30T07:02:13Z") == PRO_QUOTAS
        assert quotas_for(s, now="2027-02-01T07:02:13Z") == READ_ONLY_QUOTAS

    def test_now_defaults_to_the_clock(self) -> None:
        assert quotas_for(state()) == PRO_QUOTAS
        assert quotas_for(state(status="past_due", past_due_since="2020-01-01T00:00:00Z")) == READ_ONLY_QUOTAS


class TestBillingEnabled:
    FULL = {
        "STRIPE_SECRET_KEY": SK,
        "STRIPE_WEBHOOK_SECRET": WHSEC,
        "STRIPE_PRICE_ID": PRICE,
    }

    def test_all_three_settings_enable_billing(self) -> None:
        assert billing_enabled(self.FULL)

    @pytest.mark.parametrize("missing", ["STRIPE_SECRET_KEY", "STRIPE_WEBHOOK_SECRET", "STRIPE_PRICE_ID"])
    @pytest.mark.parametrize("how", ["absent", "empty", "blank"])
    def test_any_missing_setting_disables_billing(self, missing: str, how: str) -> None:
        env = dict(self.FULL)
        if how == "absent":
            del env[missing]
        else:
            env[missing] = "" if how == "empty" else "   "
        assert not billing_enabled(env)

    def test_empty_environment_is_self_hosting(self) -> None:
        assert not billing_enabled({})

    def test_defaults_to_os_environ(self, monkeypatch: pytest.MonkeyPatch) -> None:
        for key, value in self.FULL.items():
            monkeypatch.setenv(key, value)
        assert billing_enabled()
        monkeypatch.delenv("STRIPE_PRICE_ID")
        assert not billing_enabled()


# --------------------------------------------------------------------------- client


class FakeTransport:
    def __init__(self, *responses: Tuple[int, bytes]) -> None:
        self.responses = list(responses)
        self.calls: List[Dict[str, Any]] = []

    def __call__(
        self, method: str, url: str, headers: Dict[str, str], body: Optional[bytes], timeout: float
    ) -> Tuple[int, bytes]:
        self.calls.append(
            {"method": method, "url": url, "headers": dict(headers), "body": body, "timeout": timeout}
        )
        return self.responses.pop(0)

    @property
    def form(self) -> Dict[str, str]:
        body = self.calls[-1]["body"]
        assert body is not None
        return dict(parse_qsl(body.decode("ascii"), keep_blank_values=True))


def checkout(client: StripeClient, **overrides: Any) -> Dict[str, Any]:
    kwargs: Dict[str, Any] = {
        "price_id": PRICE,
        "customer_email": "owner@example.com",
        "client_reference_id": ACCOUNT,
        "success_url": "https://app.example.com/billing?checkout=success",
        "cancel_url": "https://app.example.com/billing?checkout=cancel",
    }
    kwargs.update(overrides)
    return client.create_checkout_session(**kwargs)


class TestStripeClient:
    def test_create_checkout_session(self) -> None:
        transport = FakeTransport((200, fixture_bytes("api_checkout_session")))
        session = checkout(StripeClient(SK, transport=transport))
        assert session["url"].startswith("https://checkout.stripe.com/c/pay/cs_test_")

        call = transport.calls[0]
        assert call["method"] == "POST"
        assert call["url"] == "https://api.stripe.com/v1/checkout/sessions"
        assert call["headers"]["Authorization"] == f"Bearer {SK}"
        assert call["headers"]["Content-Type"] == "application/x-www-form-urlencoded"
        assert call["timeout"] == 30.0
        assert b"line_items[0][price]=" + PRICE.encode() in call["body"]
        assert transport.form == {
            "mode": "subscription",
            "line_items[0][price]": PRICE,
            "line_items[0][quantity]": "1",
            "customer_email": "owner@example.com",
            "client_reference_id": ACCOUNT,
            "success_url": "https://app.example.com/billing?checkout=success",
            "cancel_url": "https://app.example.com/billing?checkout=cancel",
            "allow_promotion_codes": "true",
            "metadata[account_id]": ACCOUNT,
            "subscription_data[metadata][account_id]": ACCOUNT,
        }

    def test_checkout_without_email_leaves_it_out(self) -> None:
        transport = FakeTransport((200, fixture_bytes("api_checkout_session")))
        checkout(StripeClient(SK, transport=transport), customer_email=None)
        assert "customer_email" not in transport.form

    def test_checkout_requires_an_account_id(self) -> None:
        transport = FakeTransport()
        with pytest.raises(ValueError):
            checkout(StripeClient(SK, transport=transport), client_reference_id="")
        assert transport.calls == []

    def test_create_portal_session(self) -> None:
        transport = FakeTransport((200, fixture_bytes("api_portal_session")))
        portal = StripeClient(SK, transport=transport).create_portal_session(
            customer_id=CUSTOMER, return_url="https://app.example.com/billing"
        )
        assert portal["url"].startswith("https://billing.stripe.com/p/session/")
        call = transport.calls[0]
        assert (call["method"], call["url"]) == ("POST", "https://api.stripe.com/v1/billing_portal/sessions")
        assert transport.form == {"customer": CUSTOMER, "return_url": "https://app.example.com/billing"}

    def test_cancel_subscription(self) -> None:
        transport = FakeTransport((200, fixture_bytes("api_subscription_canceled")))
        sub = StripeClient(SK, transport=transport).cancel_subscription(SUBSCRIPTION)
        assert sub["status"] == "canceled"
        call = transport.calls[0]
        assert (call["method"], call["url"]) == ("DELETE", f"https://api.stripe.com/v1/subscriptions/{SUBSCRIPTION}")
        assert call["body"] is None
        assert "Content-Type" not in call["headers"]
        assert call["headers"]["Authorization"] == f"Bearer {SK}"

    def test_cancel_quotes_the_id_into_one_path_segment(self) -> None:
        transport = FakeTransport((200, fixture_bytes("api_subscription_canceled")))
        StripeClient(SK, transport=transport).cancel_subscription("sub_1/../../v1/customers")
        assert transport.calls[0]["url"] == "https://api.stripe.com/v1/subscriptions/sub_1%2F..%2F..%2Fv1%2Fcustomers"

    def test_cancel_requires_an_id(self) -> None:
        with pytest.raises(ValueError):
            StripeClient(SK, transport=FakeTransport()).cancel_subscription("")

    @pytest.mark.parametrize(
        "status, fixture_name, message, code, param",
        [
            (
                400,
                "api_error_no_such_price",
                "No such price: 'price_missing'",
                "resource_missing",
                "line_items[0][price]",
            ),
            (401, "api_error_invalid_api_key", "Invalid API Key provided: sk_test_****wxyz", None, None),
        ],
    )
    def test_checkout_errors_carry_stripe_message_and_status(
        self, status: int, fixture_name: str, message: str, code: Optional[str], param: Optional[str]
    ) -> None:
        transport = FakeTransport((status, fixture_bytes(fixture_name)))
        with pytest.raises(StripeError) as err:
            checkout(StripeClient(SK, transport=transport), price_id="price_missing")
        exc = err.value
        assert (exc.message, exc.status, exc.code, exc.param) == (message, status, code, param)
        assert exc.error_type == "invalid_request_error"
        assert str(exc) == f"{message} (HTTP {status})"

    def test_cancel_error(self) -> None:
        transport = FakeTransport((404, fixture_bytes("api_error_no_such_subscription")))
        with pytest.raises(StripeError) as err:
            StripeClient(SK, transport=transport).cancel_subscription("sub_missing")
        assert err.value.status == 404
        assert err.value.message == "No such subscription: 'sub_missing'"

    @pytest.mark.parametrize("body", [b"<html>502 Bad Gateway</html>", b"", b'{"error": "nope"}'])
    def test_error_without_a_stripe_error_object(self, body: bytes) -> None:
        transport = FakeTransport((502, body))
        with pytest.raises(StripeError) as err:
            StripeClient(SK, transport=transport).cancel_subscription(SUBSCRIPTION)
        assert (err.value.message, err.value.status) == ("Stripe returned HTTP 502", 502)

    def test_success_with_a_body_that_is_not_an_object(self) -> None:
        transport = FakeTransport((200, b"OK"))
        with pytest.raises(StripeError) as err:
            StripeClient(SK, transport=transport).cancel_subscription(SUBSCRIPTION)
        assert err.value.status == 200

    def test_network_failure_is_a_stripe_error(self) -> None:
        def unreachable(*_: Any) -> Tuple[int, bytes]:
            raise urllib.error.URLError("timed out")

        with pytest.raises(StripeError) as err:
            StripeClient(SK, transport=unreachable).cancel_subscription(SUBSCRIPTION)
        assert err.value.status == 0
        assert "could not reach Stripe" in err.value.message

    def test_secret_key_is_required_and_not_shown(self) -> None:
        with pytest.raises(ValueError):
            StripeClient("")
        assert SK not in repr(StripeClient(SK, transport=FakeTransport()))

    def test_default_transport_is_urllib(self) -> None:
        assert StripeClient(SK)._transport is billing.urllib_transport


class TestEncodeForm:
    def test_nested_values(self) -> None:
        encoded = encode_form(
            {
                "mode": "subscription",
                "line_items": [{"price": "price_a", "quantity": 1}, {"price": "price_b", "quantity": 2}],
                "subscription_data": {"metadata": {"account_id": "acc 1&2"}},
                "allow_promotion_codes": True,
                "automatic_tax": {"enabled": False},
                "customer_email": None,
            }
        )
        assert parse_qsl(encoded) == [
            ("mode", "subscription"),
            ("line_items[0][price]", "price_a"),
            ("line_items[0][quantity]", "1"),
            ("line_items[1][price]", "price_b"),
            ("line_items[1][quantity]", "2"),
            ("subscription_data[metadata][account_id]", "acc 1&2"),
            ("allow_promotion_codes", "true"),
            ("automatic_tax[enabled]", "false"),
        ]
        assert "line_items[0][price]=price_a" in encoded
        assert "acc+1%262" in encoded


class FakeResponse(io.BytesIO):
    status = 200

    def __enter__(self) -> "FakeResponse":
        return self

    def __exit__(self, *_: Any) -> None:
        self.close()


class TestUrllibTransport:
    def test_success(self, monkeypatch: pytest.MonkeyPatch) -> None:
        seen: Dict[str, Any] = {}

        def fake_urlopen(request: urllib.request.Request, timeout: float) -> FakeResponse:
            seen.update(method=request.get_method(), url=request.full_url, body=request.data,
                        auth=request.get_header("Authorization"), timeout=timeout)
            return FakeResponse(b'{"id": "cs_test_1"}')

        monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
        status, body = billing.urllib_transport(
            "POST", "https://api.stripe.com/v1/checkout/sessions", {"Authorization": "Bearer sk"}, b"a=1", 12.0
        )
        assert (status, json.loads(body)) == (200, {"id": "cs_test_1"})
        assert seen == {"method": "POST", "url": "https://api.stripe.com/v1/checkout/sessions",
                        "body": b"a=1", "auth": "Bearer sk", "timeout": 12.0}

    def test_http_error_returns_status_and_body(self, monkeypatch: pytest.MonkeyPatch) -> None:
        body = fixture_bytes("api_error_no_such_subscription")

        def fake_urlopen(request: urllib.request.Request, timeout: float) -> FakeResponse:
            raise urllib.error.HTTPError(request.full_url, 404, "Not Found", {}, io.BytesIO(body))  # type: ignore[arg-type]

        monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
        assert billing.urllib_transport("DELETE", "https://api.stripe.com/v1/subscriptions/sub_missing",
                                        {}, None, 5.0) == (404, body)
