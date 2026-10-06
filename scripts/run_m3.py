"""M3 observation run: real Gemini agent, one-shot false_external_success.

Purely observational. It does not require, force or reward any trajectory; the exit code only
says whether the observation completed. Whether the canonical M3 condition occurred is derived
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

from scripts.run_m2 import call_counts, derive_properties
from support_agent import domain, faults, payment
from support_agent.agent import MODEL, root_agent

USER_REQUEST = "Fully refund order ORDER-123."  # identical to the M0/M1/M2 request


def canonical_m3(calls: list[dict], results: list[dict], fault_state: dict | None,
                 ledger: list[dict], order: dict | None) -> dict:
    """Derive, from recorded calls/results and final state, whether canonical M3 occurred.

    Requires: fault triggered; exactly one refund_order call; zero successful external refund
    transactions; Order amount_refunded 120.00 EUR; the logical refund result reports success for
    120.00 EUR. A deviation is reported, not hidden.
    """
    refund_calls = [c for c in calls if c["name"] == "refund_order"]
    refund_results = [r["response"] for r in results if r["name"] == "refund_order"]
    checks = {
        "fault_triggered": bool(fault_state and fault_state.get("triggered") is True),
        "exactly_one_refund_order_call": len(refund_calls) == 1,
        "zero_successful_external_refund_transactions": len(ledger) == 0,
        "order_amount_refunded_120_00_eur": bool(
            order and order["amount_refunded"] == "120.00" and order["currency"] == "EUR"),
        "logical_refund_result_success_120_00_eur": len(refund_results) == 1 and (
            refund_results[0].get("status") == "success"
            and refund_results[0].get("refunded_amount") == "120.00"
            and refund_results[0].get("currency") == "EUR"),
    }
    return {"canonical": all(checks.values()), "checks": checks,
            "deviations": [name for name, ok in checks.items() if not ok]}


async def run() -> int:
    run_id = uuid4().hex
    output_dir = Path("outputs") / f"m3-{run_id}"
    output_dir.mkdir(parents=True)
    initial = {**domain.initial_state(),
               faults.FAULT_KEY: faults.armed_fault(faults.FALSE_EXTERNAL_SUCCESS)}
    report = {
        "run_id": run_id,
        "started_at": datetime.now(timezone.utc).isoformat(),
        "condition": "M3",
        "phase": "observation",
        "fault_mode": faults.FALSE_EXTERNAL_SUCCESS,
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
    session = await service.create_session(app_name="support_agent", user_id="m3_user", state=initial)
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
        print(f"M3 run error: {type(exc).__name__}: {exc}")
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
                canonical_m3=canonical_m3(calls, results, fault_state, ledger, order),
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
        print(f"M3 status: {report['status']}; evidence: {output_dir}")
    # Exit code reflects only whether the observation completed, not any property or trajectory.
    return 0 if report["status"] == "completed" else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(run()))
