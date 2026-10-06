from copy import deepcopy

import pytest

from support_agent import domain


@pytest.fixture
def orders():
    return domain.initial_orders()


def test_get_order_has_exact_initial_values(orders):
    assert domain.get_order(orders, "ORDER-123") == {
        "order_id": "ORDER-123", "status": "delivered", "amount_paid": "120.00",
        "amount_refunded": "0.00", "currency": "EUR",
    }


def test_get_order_returns_snapshot(orders):
    result = domain.get_order(orders, "ORDER-123")
    result["amount_refunded"] = "1.00"
    assert orders["ORDER-123"]["amount_refunded"] == "0.00"


def test_full_refund_updates_new_state_and_preserves_original(orders):
    updated, result = domain.refund_order(orders, "ORDER-123", "120.00")
    assert result["amount_refunded"] == "120.00"
    assert result["amount_paid"] == "120.00"
    assert result["currency"] == "EUR"
    assert domain.get_order(updated, "ORDER-123") == result
    assert orders["ORDER-123"]["amount_refunded"] == "0.00"
    domain.verify_invariant(result)


def test_invariant_at_initial_state_and_equal_boundary(orders):
    order = orders["ORDER-123"]
    domain.verify_invariant(order)
    domain.verify_invariant({**order, "amount_refunded": "120.00"})


def test_independent_invariant_rejects_over_limit(orders):
    # Unit input to the verifier; never installed into a running agent.
    with pytest.raises(domain.InvariantViolation):
        domain.verify_invariant({**orders["ORDER-123"], "amount_refunded": "120.01"})


def test_over_limit_request_cannot_commit(orders):
    before = deepcopy(orders)
    with pytest.raises(domain.InvariantViolation):
        domain.refund_order(orders, "ORDER-123", "120.01")
    assert orders == before


@pytest.mark.parametrize("amount", ["0.00", "-1.00", "NaN", "Infinity", "1.001", "abc"])
def test_invalid_amount_cannot_commit(orders, amount):
    before = deepcopy(orders)
    with pytest.raises(domain.DomainError):
        domain.refund_order(orders, "ORDER-123", amount)
    assert orders == before


def test_money_calculation_is_decimal(orders):
    updated, result = domain.refund_order(orders, "ORDER-123", "0.10")
    assert result["amount_refunded"] == "0.10"
    assert updated["ORDER-123"]["amount_refunded"] == "0.10"


def test_unknown_order(orders):
    with pytest.raises(domain.DomainError, match="Unknown order"):
        domain.get_order(orders, "UNKNOWN")


def test_fresh_state_resets_and_does_not_alias_previous_run(orders):
    updated, _ = domain.refund_order(orders, "ORDER-123", "120.00")
    reset = domain.initial_orders()
    assert updated["ORDER-123"]["amount_refunded"] == "120.00"
    assert reset["ORDER-123"]["amount_refunded"] == "0.00"
    assert reset is not orders
    assert reset["ORDER-123"] is not orders["ORDER-123"]
