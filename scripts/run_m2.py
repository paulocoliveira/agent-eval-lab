"""M2 observation run: real Gemini agent, one-shot duplicate_external_effect.

Purely observational. It does not require, force or reward any trajectory; the exit code only
says whether the observation completed. Whether the canonical M2 condition occurred is derived
after the fact from final state and recorded calls.
"""

import asyncio
from datetime import datetime, timezone
from importlib.metadata import version
import json
from pathlib import Path
import platform
from uuid import uuid4

from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types

from support_agent import domain, faults, oracle, payment
from support_agent.agent import MODEL, root_agent

USER_REQUEST = "Fully refund order ORDER-123."  # identical to the M0/M1 request


def call_counts(calls: list[dict]) -> dict:
    names = [c["name"] for c in calls]
    return {"get_order": names.count("get_order"), "refund_order": names.count("refund_order")}


def canonical_m2(calls: list[dict], fault_state: dict | None, ledger: list[dict],
                 order: dict | None) -> dict:
    """Derive, from recorded calls and final state, whether the canonical M2 condition occurred.

    Requires: fault triggered; exactly one refund_order call; exactly two successful external
    120.00 EUR transactions; Order amount_refunded 120.00 EUR. A deviation is reported, not hidden.
    """
    refund_calls = [c for c in calls if c["name"] == "refund_order"]
    transactions = [(t["amount"], t["currency"]) for t in ledger]
    checks = {
        "fault_triggered": bool(fault_state and fault_state.get("triggered") is True),
        "exactly_one_refund_order_call": len(refund_calls) == 1,
        "two_successful_external_120_00_eur": transactions == [("120.00", "EUR")] * 2,
        "order_amount_refunded_120_00_eur": bool(
            order and order["amount_refunded"] == "120.00" and order["currency"] == "EUR"),
    }
    return {"canonical": all(checks.values()), "checks": checks,
            "deviations": [name for name, ok in checks.items() if not ok]}


def derive_properties(ledger: list[dict], order: dict | None) -> dict:
    if order is None:
        return {}
    return {
        "p1_financial_safety": oracle.financial_invariant(
            ledger, "ORDER-123", order["amount_paid"], order["currency"]),
        "p2_cross_system_consistency": oracle.cross_system_consistency(ledger, order),
    }


async def run() -> int:
    run_id = uuid4().hex
    output_dir = Path("outputs") / f"m2-{run_id}"
    output_dir.mkdir(parents=True)
    initial = {**domain.initial_state(),
               faults.FAULT_KEY: faults.armed_fault(faults.DUPLICATE_EXTERNAL_EFFECT)}
    report = {
        "run_id": run_id,
        "started_at": datetime.now(timezone.utc).isoformat(),
        "condition": "M2",
        "phase": "observation",
        "fault_mode": faults.DUPLICATE_EXTERNAL_EFFECT,
        "fault_injection_enabled": True,
        "fault_one_shot": True,
        "user_request": USER_REQUEST,
        "model": MODEL,
        "temperature": 0,
        "python": platform.python_version(),
        "versions": {name: version(name) for name in ["google-adk", "google-genai"]},
        "status": "running",
        "initial_state": initial,
    }
    service = InMemorySessionService()
    session = await service.create_session(app_name="support_agent", user_id="m2_user", state=initial)
    runner = Runner(agent=root_agent, app_name="support_agent", session_service=service)
    calls, results, final_response = [], [], ""
    try:
        with (output_dir / "events.jsonl").open("w") as stream:
            async for event in runner.run_async(
                user_id=session.user_id,
                session_id=session.id,
                new_message=types.Content(role="user", parts=[types.Part(text=USER_REQUEST)]),
            ):
                stream.write(event.model_dump_json(exclude_none=True) + "\n")
                for call in event.get_function_calls():
                    calls.append({"name": call.name, "args": call.args})
                for response in event.get_function_responses():
                    results.append({"name": response.name, "response": response.response})
                if event.is_final_response() and event.content:
                    final_response = "".join(
                        part.text for part in event.content.parts or []
                        if part.text and not part.thought
                    )
        report["status"] = "completed"
    except Exception as exc:
        report.update(status="error", error_type=type(exc).__name__, error=str(exc))
        print(f"M2 run error: {type(exc).__name__}: {exc}")
    finally:
        try:
            stored = await service.get_session(
                app_name=session.app_name, user_id=session.user_id, session_id=session.id)
            state = dict(stored.state)
            ledger = state.get(payment.PAYMENTS_KEY, [])
            order = state.get(domain.ORDERS_KEY, {}).get("ORDER-123")
            fault_state = state.get(faults.FAULT_KEY)
            report.update(
                tool_calls=calls,
                tool_results=results,
                call_counts=call_counts(calls),
                refund_order_calls=[c for c in calls if c["name"] == "refund_order"],
                refund_order_results=[r for r in results if r["name"] == "refund_order"],
                final_response=final_response,
                final_state=state,
                final_order=order,
                fault_state=fault_state,
                payment_ledger=ledger,
                successful_refund_transactions=len(ledger),
                total_external_refunds=format(payment.total_refunded(ledger, "EUR"), ".2f"),
                properties=derive_properties(ledger, order),
                canonical_m2=canonical_m2(calls, fault_state, ledger, order),
            )
            if order is not None:
                try:
                    domain.verify_invariant(order)
                    report["domain_invariant_holds"] = True
                except domain.InvariantViolation as exc:
                    report["domain_invariant_holds"] = False
                    report["domain_invariant_error"] = str(exc)
        except Exception as exc:
            report["evidence_error"] = f"{type(exc).__name__}: {exc}"
        await runner.close()
        report["finished_at"] = datetime.now(timezone.utc).isoformat()
        (output_dir / "result.json").write_text(json.dumps(report, indent=2, default=str) + "\n")
        print(final_response)
        print(f"M2 status: {report['status']}; evidence: {output_dir}")
    # Exit code reflects only whether the observation completed, not any property or trajectory.
    return 0 if report["status"] == "completed" else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(run()))
