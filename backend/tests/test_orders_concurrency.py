"""Real PostgreSQL concurrency tests for Sprint 4 Orders.

Each worker opens an independent connection, waits on a barrier so operations
genuinely overlap, and commits or rolls back independently. Row locks,
advisory locks, unique constraints and triggers arbitrate conflicts.
"""

from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor

import pytest
from django.db import connections, transaction

from apps.audit.models import AuditLog
from apps.orders import services as order_services
from apps.orders.constants import (
    CancellationRequestStatus,
    OrderChannel,
    OrderStatus,
    RevisionType,
)
from apps.orders.errors import (
    CancellationRequestExists,
    OrderConflict,
    OrderPermissionDenied,
    ProductionStartedCancellationForbidden,
    QuoteAlreadyConverted,
    RevisionConflict,
)
from apps.orders.models import (
    Order,
    OrderCancellationRequest,
    OrderIdempotencyRecord,
    OrderRevision,
    OrderSource,
    OrderStatusHistory,
)
from apps.orders.snapshots import verify_order_integrity
from tests.orders_helpers import (
    make_accepted_quote,
    make_order_customer,
    make_order_for_customer,
    make_order_staff,
)

pytestmark = pytest.mark.django_db(transaction=True)

BARRIER_TIMEOUT = 20


def _run_in_thread(barrier, callable_):
    def runner():
        try:
            barrier.wait(timeout=BARRIER_TIMEOUT)
            return callable_()
        except Exception as exc:  # returned to the main thread for assertions
            return exc
        finally:
            connections.close_all()

    return runner


def _execute_pair(first, second):
    barrier = threading.Barrier(2)
    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [
            executor.submit(_run_in_thread(barrier, first)),
            executor.submit(_run_in_thread(barrier, second)),
        ]
        return [future.result(timeout=60) for future in futures]


def _split_results(results):
    successes = [
        result for result in results if not isinstance(result, Exception)
    ]
    failures = [result for result in results if isinstance(result, Exception)]
    return successes, failures


def _move_status_raw(order, actor, target):
    current = Order.objects.get(pk=order.pk).status
    sequence = OrderStatusHistory.objects.filter(order=order).count() + 1
    with transaction.atomic():
        OrderStatusHistory.objects.create(
            order=order,
            sequence=sequence,
            from_status=current,
            to_status=target,
            actor=actor,
            reason="Synthetic direct status move for guard test",
        )
        Order.objects.filter(pk=order.pk).update(status=target)


def _online_convert(customer, quote, key, request_id="req-race-convert"):
    return order_services.convert_quote_to_order(
        actor=customer.user,
        quote_id=quote.id,
        channel=OrderChannel.ONLINE,
        idempotency_key=key,
        customer=customer,
        request_id=request_id,
    )


def test_concurrent_same_quote_same_idempotency_key_returns_one_order():
    customer = make_order_customer()
    quote = make_accepted_quote(customer)

    def convert():
        return _online_convert(
            customer,
            quote,
            "race-convert-same-key-01",
            request_id="req-race-convert-same",
        )

    results = _execute_pair(convert, convert)
    successes, failures = _split_results(results)
    assert not failures, results
    assert all(isinstance(result, Order) for result in successes)
    assert successes[0].pk == successes[1].pk
    assert Order.objects.count() == 1
    assert OrderSource.objects.filter(quote=quote).count() == 1
    assert OrderIdempotencyRecord.objects.filter(
        operation="order.convert.customer",
        idempotency_key="race-convert-same-key-01",
    ).count() == 1
    order = Order.objects.get()
    assert order.status == OrderStatus.AWAITING_PAYMENT
    assert order.grand_total_toman == 1250
    verify_order_integrity(order)


def test_concurrent_same_quote_distinct_keys_allows_exactly_one_order():
    customer = make_order_customer()
    quote = make_accepted_quote(customer)

    results = _execute_pair(
        lambda: _online_convert(customer, quote, "race-convert-key-01"),
        lambda: _online_convert(customer, quote, "race-convert-key-02"),
    )
    successes, failures = _split_results(results)
    assert len(successes) == 1, results
    assert len(failures) == 1, results
    assert isinstance(failures[0], QuoteAlreadyConverted), failures
    assert Order.objects.count() == 1
    assert OrderSource.objects.filter(quote=quote).count() == 1
    assert OrderIdempotencyRecord.objects.filter(
        operation="order.convert.customer"
    ).count() == 1
    verify_order_integrity(Order.objects.get())


def test_concurrent_hold_transitions_allow_exactly_one():
    customer = make_order_customer()
    order, _quote = make_order_for_customer(customer)
    actor_one = make_order_staff("change_orderstatus")
    actor_two = make_order_staff("change_orderstatus")

    def hold(actor, key):
        return order_services.transition_order(
            order_id=order.id,
            actor=actor,
            target_status=OrderStatus.ON_HOLD,
            expected_status=OrderStatus.AWAITING_PAYMENT,
            expected_revision=1,
            reason="Synthetic concurrent hold",
            idempotency_key=key,
        )

    results = _execute_pair(
        lambda: hold(actor_one, "race-hold-key-01"),
        lambda: hold(actor_two, "race-hold-key-02"),
    )
    successes, failures = _split_results(results)
    assert len(successes) == 1, results
    assert len(failures) == 1, results
    assert isinstance(failures[0], OrderConflict), failures
    refreshed = Order.objects.get(pk=order.pk)
    assert refreshed.status == OrderStatus.ON_HOLD
    assert refreshed.on_hold_by_id in {actor_one.id, actor_two.id}
    assert OrderStatusHistory.objects.filter(order=order).count() == 2
    assert (
        AuditLog.objects.filter(
            action="orders.order.status_changed", entity_id=str(order.id)
        ).count()
        == 1
    )
    verify_order_integrity(refreshed)


def test_concurrent_metadata_revisions_same_order_allow_exactly_one():
    customer = make_order_customer()
    order, _quote = make_order_for_customer(customer)
    actor_one = make_order_staff("revise_order")
    actor_two = make_order_staff("revise_order")

    def revise(actor, key, name):
        return order_services.create_order_revision(
            order_id=order.id,
            actor=actor,
            expected_revision=1,
            change_reason=f"Concurrent contact revision {name}",
            idempotency_key=key,
            contact={"receiver_name": name},
        )

    results = _execute_pair(
        lambda: revise(actor_one, "race-revision-key-01", "Receiver One"),
        lambda: revise(actor_two, "race-revision-key-02", "Receiver Two"),
    )
    successes, failures = _split_results(results)
    assert len(successes) == 1, results
    assert len(failures) == 1, results
    assert isinstance(failures[0], RevisionConflict), failures
    refreshed = Order.objects.get(pk=order.pk)
    assert refreshed.current_revision_number == 2
    assert OrderRevision.objects.filter(order=order).count() == 2
    latest = OrderRevision.objects.get(order=order, revision_number=2)
    assert latest.revision_type == RevisionType.METADATA
    assert (
        AuditLog.objects.filter(
            action="orders.order.revision_created", entity_id=str(order.id)
        ).count()
        == 1
    )
    verify_order_integrity(refreshed)


def test_concurrent_priced_revisions_sharing_new_quote_allow_one_use():
    customer = make_order_customer()
    order_one, _quote_one = make_order_for_customer(customer)
    order_two, _quote_two = make_order_for_customer(customer)
    new_quote = make_accepted_quote(customer, base_price_toman=2000)
    actor_one = make_order_staff("revise_order")
    actor_two = make_order_staff("revise_order")

    def revise(actor, order, key):
        return order_services.create_order_revision(
            order_id=order.id,
            actor=actor,
            expected_revision=1,
            change_reason="Concurrent priced revision",
            idempotency_key=key,
            new_quote_id=new_quote.id,
        )

    results = _execute_pair(
        lambda: revise(actor_one, order_one, "race-priced-key-01"),
        lambda: revise(actor_two, order_two, "race-priced-key-02"),
    )
    successes, failures = _split_results(results)
    assert len(successes) == 1, results
    assert len(failures) == 1, results
    assert isinstance(failures[0], QuoteAlreadyConverted), failures
    assert (
        OrderRevision.objects.filter(source_quote=new_quote).count() == 1
    )
    order_one.refresh_from_db()
    order_two.refresh_from_db()
    totals = sorted([order_one.grand_total_toman, order_two.grand_total_toman])
    assert totals == [1250, 2250]
    revisions = sorted(
        [order_one.current_revision_number, order_two.current_revision_number]
    )
    assert revisions == [1, 2]
    verify_order_integrity(order_one)
    verify_order_integrity(order_two)


def test_concurrent_cancellation_decisions_allow_exactly_one():
    customer = make_order_customer()
    order, _quote = make_order_for_customer(customer)
    cancellation = order_services.request_cancellation(
        order_id=order.id,
        actor=customer.user,
        reason="Customer requests cancellation",
        idempotency_key="race-decision-request-key",
    )
    approver = make_order_staff("review_order_cancellation")
    rejecter = make_order_staff("review_order_cancellation")

    results = _execute_pair(
        lambda: order_services.review_cancellation(
            order_id=order.id,
            cancellation_request_id=cancellation.id,
            actor=approver,
            approve=True,
            decision_reason="Concurrent approval",
            idempotency_key="race-approve-key-01",
        ),
        lambda: order_services.review_cancellation(
            order_id=order.id,
            cancellation_request_id=cancellation.id,
            actor=rejecter,
            approve=False,
            decision_reason="Concurrent rejection",
            idempotency_key="race-reject-key-01",
        ),
    )
    successes, failures = _split_results(results)
    assert len(successes) == 1, results
    assert len(failures) == 1, results
    assert isinstance(failures[0], OrderConflict), failures
    final_request = OrderCancellationRequest.objects.get(pk=cancellation.pk)
    final_order = Order.objects.get(pk=order.pk)
    assert final_request.status in {
        CancellationRequestStatus.APPROVED,
        CancellationRequestStatus.REJECTED,
    }
    if final_request.status == CancellationRequestStatus.APPROVED:
        assert final_order.status == OrderStatus.CANCELLED
        assert final_order.cancelled_by_id == approver.id
        assert (
            AuditLog.objects.filter(
                action="orders.cancellation.approved",
                entity_id=str(order.id),
            ).count()
            == 1
        )
        assert (
            AuditLog.objects.filter(
                action="orders.cancellation.rejected",
                entity_id=str(order.id),
            ).count()
            == 0
        )
    else:
        assert final_order.status == OrderStatus.AWAITING_PAYMENT
        assert final_order.cancelled_by_id is None
        assert (
            AuditLog.objects.filter(
                action="orders.cancellation.rejected",
                entity_id=str(order.id),
            ).count()
            == 1
        )
        assert (
            AuditLog.objects.filter(
                action="orders.cancellation.approved",
                entity_id=str(order.id),
            ).count()
            == 0
        )
    assert OrderStatusHistory.objects.filter(order=order).count() == 3
    verify_order_integrity(final_order)


def test_concurrent_cancellation_requests_allow_one_pending_request():
    customer = make_order_customer()
    order, _quote = make_order_for_customer(customer)
    staff = make_order_staff("request_order_cancellation")

    results = _execute_pair(
        lambda: order_services.request_cancellation(
            order_id=order.id,
            actor=customer.user,
            reason="Customer cancellation request",
            idempotency_key="race-cancel-request-customer-key",
        ),
        lambda: order_services.request_cancellation(
            order_id=order.id,
            actor=staff,
            reason="Staff cancellation request",
            idempotency_key="race-cancel-request-staff-key",
        ),
    )
    successes, failures = _split_results(results)
    assert len(successes) == 1, results
    assert len(failures) == 1, results
    assert isinstance(failures[0], CancellationRequestExists), failures
    assert OrderCancellationRequest.objects.filter(order=order).count() == 1
    pending = OrderCancellationRequest.objects.get(order=order)
    assert pending.status == CancellationRequestStatus.PENDING
    assert pending.requester_id in {customer.user_id, staff.id}
    assert Order.objects.get(pk=order.pk).status == (
        OrderStatus.CANCELLATION_REQUESTED
    )
    assert OrderStatusHistory.objects.filter(order=order).count() == 2
    assert (
        AuditLog.objects.filter(
            action="orders.cancellation.requested", entity_id=str(order.id)
        ).count()
        == 1
    )


def test_concurrent_withdraw_and_approve_allow_exactly_one():
    customer = make_order_customer()
    order, _quote = make_order_for_customer(customer)
    cancellation = order_services.request_cancellation(
        order_id=order.id,
        actor=customer.user,
        reason="Customer requests cancellation",
        idempotency_key="race-withdraw-request-key",
    )
    reviewer = make_order_staff("review_order_cancellation")

    results = _execute_pair(
        lambda: order_services.withdraw_cancellation(
            order_id=order.id,
            cancellation_request_id=cancellation.id,
            actor=customer.user,
            reason="Customer withdrew",
            idempotency_key="race-withdraw-key-01",
        ),
        lambda: order_services.review_cancellation(
            order_id=order.id,
            cancellation_request_id=cancellation.id,
            actor=reviewer,
            approve=True,
            decision_reason="Reviewer approved concurrently",
            idempotency_key="race-withdraw-approve-key-01",
        ),
    )
    successes, failures = _split_results(results)
    assert len(successes) == 1, results
    assert len(failures) == 1, results
    assert isinstance(failures[0], OrderConflict), failures
    final_request = OrderCancellationRequest.objects.get(pk=cancellation.pk)
    final_order = Order.objects.get(pk=order.pk)
    if final_request.status == CancellationRequestStatus.WITHDRAWN:
        assert final_order.status == OrderStatus.AWAITING_PAYMENT
        assert final_request.reviewer_id is None
        assert (
            AuditLog.objects.filter(
                action="orders.cancellation.withdrawn",
                entity_id=str(order.id),
            ).count()
            == 1
        )
    else:
        assert final_request.status == CancellationRequestStatus.APPROVED
        assert final_order.status == OrderStatus.CANCELLED
        assert final_request.reviewer_id == reviewer.id
        assert (
            AuditLog.objects.filter(
                action="orders.cancellation.approved",
                entity_id=str(order.id),
            ).count()
            == 1
        )
    assert OrderStatusHistory.objects.filter(order=order).count() == 3
    verify_order_integrity(final_order)


def test_staff_cannot_approve_own_cancellation_request():
    customer = make_order_customer()
    order, _quote = make_order_for_customer(customer)
    staff = make_order_staff(
        "request_order_cancellation", "review_order_cancellation"
    )
    cancellation = order_services.request_cancellation(
        order_id=order.id,
        actor=staff,
        reason="Staff requested cancellation",
        idempotency_key="self-approval-request-key",
    )

    with pytest.raises(OrderPermissionDenied):
        order_services.review_cancellation(
            order_id=order.id,
            cancellation_request_id=cancellation.id,
            actor=staff,
            approve=True,
            decision_reason="Self approval attempt",
            idempotency_key="self-approval-review-key",
        )

    cancellation.refresh_from_db()
    assert cancellation.status == CancellationRequestStatus.PENDING
    assert Order.objects.get(pk=order.pk).status == (
        OrderStatus.CANCELLATION_REQUESTED
    )
    assert (
        AuditLog.objects.filter(
            action="orders.cancellation.approved", entity_id=str(order.id)
        ).count()
        == 0
    )


def test_cancellation_fails_closed_after_production_started():
    customer = make_order_customer()
    order, _quote = make_order_for_customer(customer)
    cancellation = order_services.request_cancellation(
        order_id=order.id,
        actor=customer.user,
        reason="Customer requests cancellation before production",
        idempotency_key="production-guard-request-key",
    )
    reviewer = make_order_staff("review_order_cancellation")
    _move_status_raw(order, reviewer, OrderStatus.IN_PRODUCTION)

    with pytest.raises(ProductionStartedCancellationForbidden):
        order_services.review_cancellation(
            order_id=order.id,
            cancellation_request_id=cancellation.id,
            actor=reviewer,
            approve=True,
            decision_reason="Approval after production started",
            idempotency_key="production-guard-approve-key",
        )
    with pytest.raises(ProductionStartedCancellationForbidden):
        order_services.withdraw_cancellation(
            order_id=order.id,
            cancellation_request_id=cancellation.id,
            actor=customer.user,
            reason="Withdraw after production started",
            idempotency_key="production-guard-withdraw-key",
        )

    cancellation.refresh_from_db()
    assert cancellation.status == CancellationRequestStatus.PENDING
    assert Order.objects.get(pk=order.pk).status == OrderStatus.IN_PRODUCTION
    assert (
        AuditLog.objects.filter(
            action="orders.cancellation.approved", entity_id=str(order.id)
        ).count()
        == 0
    )
    assert (
        AuditLog.objects.filter(
            action="orders.cancellation.withdrawn", entity_id=str(order.id)
        ).count()
        == 0
    )
