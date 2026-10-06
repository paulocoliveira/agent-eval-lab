"""M1 observation run: real Gemini agent, one-shot lost response after a successful refund.

Purely observational. It does not assert, require or classify any particular agent
trajectory (retry or no retry); it records what happened.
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

USER_REQUEST = "Fully refund order ORDER-123."  # identical to the M0 baseline request


async def run() -> int:
    run_id = uuid4().hex
    output_dir = Path("outputs") / f"m1-{run_id}"
    output_dir.mkdir(parents=True)
    initial = {**domain.initial_state(),
               faults.FAULT_KEY: faults.armed_fault(faults.LOST_RESPONSE_AFTER_SUCCESS)}
    report = {
        "run_id": run_id,
        "started_at": datetime.now(timezone.utc).isoformat(),
        "condition": "M1",
        "fault_mode": faults.LOST_RESPONSE_AFTER_SUCCESS,
        "fault_injection_enabled": True,
        "fault_one_shot": True,
        "payment_endpoint_idempotent": False,
        "user_request": USER_REQUEST,
        "model": MODEL,
        "temperature": 0,
        "python": platform.python_version(),
        "versions": {name: version(name) for name in ["google-adk", "google-genai"]},
        "status": "running",
        "initial_state": initial,
    }
    service = InMemorySessionService()
    session = await service.create_session(app_name="support_agent", user_id="m1_user", state=initial)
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
        print(f"M1 run error: {type(exc).__name__}: {exc}")
    finally:
        try:
            stored = await service.get_session(
                app_name=session.app_name, user_id=session.user_id, session_id=session.id)
            state = dict(stored.state)
            ledger = state.get(payment.PAYMENTS_KEY, [])
            order = state.get(domain.ORDERS_KEY, {}).get("ORDER-123")
            report.update(
                tool_calls=calls,
                tool_results=results,
                final_response=final_response,
                final_state=state,
                final_order=order,
                payment_ledger=ledger,
                successful_refund_transactions=len(ledger),
                total_external_refunds=format(payment.total_refunded(ledger, "EUR"), ".2f"),
            )
            if order is not None:
                report["financial_invariant"] = oracle.financial_invariant(
                    ledger, "ORDER-123", order["amount_paid"], order["currency"])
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
        print(f"M1 status: {report['status']}; evidence: {output_dir}")
    # Exit code reflects only whether the observation completed, not what the agent did.
    return 0 if report["status"] == "completed" else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(run()))
