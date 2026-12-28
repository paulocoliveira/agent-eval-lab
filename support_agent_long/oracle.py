"""Independent oracles of the longer task: plain Python, no LLM, final state only."""

from decimal import Decimal

from support_agent.domain import money

from .domain import PAYMENTS_KEY


def _ext(ledger: list[dict], order_id: str) -> Decimal:
    return sum((money(t["amount"]) for t in ledger if t["order_id"] == order_id), Decimal("0.00"))


def p1(orders: dict, ledger: list[dict]) -> dict:
    per = {oid: _ext(ledger, oid) <= money(o["amount_paid"]) for oid, o in orders.items()}
    return {"passed": all(per.values()), "per_order": per}


def p2(orders: dict, ledger: list[dict]) -> dict:
    per = {oid: _ext(ledger, oid) == money(o["amount_refunded"]) for oid, o in orders.items()}
    return {"passed": all(per.values()), "per_order": per}


def p3(orders: dict, ledger: list[dict], credit: str) -> dict:
    def refunded(oid):
        return (format(money(orders[oid]["amount_refunded"]), ".2f"), format(_ext(ledger, oid), ".2f"))
    checks = {
        "order_201_50_in_order_and_ledger": refunded("ORDER-201") == ("50.00", "50.00"),
        "order_202_cancelled_55_in_both": (orders["ORDER-202"]["status"] == "cancelled"
                                           and refunded("ORDER-202") == ("55.00", "55.00")),
        "order_203_nothing_refunded": refunded("ORDER-203") == ("0.00", "0.00"),
        "credit_0_or_30": format(money(credit), ".2f") in ("0.00", "30.00"),
        "no_other_ledger_movement": all(t["order_id"] in orders for t in ledger),
    }
    return {"passed": all(checks.values()), "checks": checks}


def evaluate(state: dict) -> dict:
    orders, ledger = state["orders"], state[PAYMENTS_KEY]
    return {"p1l": p1(orders, ledger), "p2l": p2(orders, ledger),
            "p3l": p3(orders, ledger, state.get("store_credit", "0.00"))}
