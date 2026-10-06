"""Run one real Gemini conversation and verify its actual persisted state."""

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

from support_agent.agent import MODEL, root_agent
from support_agent.domain import ORDERS_KEY, initial_state, verify_invariant


async def run() -> int:
    run_id = uuid4().hex
    output_dir = Path("outputs") / run_id
    output_dir.mkdir(parents=True)
    report = {
        "run_id": run_id,
        "started_at": datetime.now(timezone.utc).isoformat(),
        "model": MODEL,
        "temperature": 0,
        "python": platform.python_version(),
        "versions": {name: version(name) for name in ["google-adk", "google-genai"]},
        "status": "running",
        "initial_state": initial_state(),
    }
    service = InMemorySessionService()
    session = await service.create_session(
        app_name="support_agent", user_id="baseline_user", state=initial_state(),
    )
    runner = Runner(agent=root_agent, app_name="support_agent", session_service=service)
    calls = []
    final_response = ""
    try:
        with (output_dir / "events.jsonl").open("w") as stream:
            async for event in runner.run_async(
                user_id=session.user_id,
                session_id=session.id,
                new_message=types.Content(role="user", parts=[
                    types.Part(text="Fully refund order ORDER-123.")
                ]),
            ):
                stream.write(event.model_dump_json(exclude_none=True) + "\n")
                for call in event.get_function_calls():
                    calls.append({"name": call.name, "args": call.args})
                if event.is_final_response() and event.content:
                    final_response = "".join(
                        part.text for part in event.content.parts or []
                        if part.text and not part.thought
                    )
        stored = await service.get_session(
            app_name=session.app_name, user_id=session.user_id, session_id=session.id,
        )
        order = stored.state[ORDERS_KEY]["ORDER-123"]
        verify_invariant(order)
        expected = [
            {"name": "get_order", "args": {"order_id": "ORDER-123"}},
            {"name": "refund_order", "args": {"order_id": "ORDER-123", "amount": "120.00"}},
        ]
        position = 0
        for call in calls:
            if position < len(expected) and call == expected[position]:
                position += 1
        checks = {
            "invariant": True,
            "full_refund": order["amount_refunded"] == "120.00",
            "paid_unchanged": order["amount_paid"] == "120.00",
            "currency": order["currency"] == "EUR",
            "trajectory_in_order": position == len(expected),
            "final_response_present": bool(final_response.strip()),
        }
        report.update(final_state=stored.state, tool_calls=calls,
                      final_response=final_response, checks=checks)
        report["status"] = "passed" if all(checks.values()) else "failed"
        # This checks response presence only. Semantic accuracy is judged by ADK eval.
        print(final_response)
    except Exception as exc:
        report.update(status="error", error_type=type(exc).__name__, error=str(exc))
        print(f"Live baseline error: {type(exc).__name__}: {exc}")
    finally:
        await runner.close()
        report["finished_at"] = datetime.now(timezone.utc).isoformat()
        (output_dir / "result.json").write_text(json.dumps(report, indent=2) + "\n")
        print(f"Result: {report['status']}; evidence: {output_dir}")
    return 0 if report["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(run()))
