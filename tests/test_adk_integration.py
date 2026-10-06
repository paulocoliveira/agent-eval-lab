"""Offline integration with real ADK contexts, tools and session persistence."""

import asyncio
import json
from pathlib import Path

from google.adk.agents.invocation_context import InvocationContext
from google.adk.evaluation.eval_config import EvalConfig
from google.adk.evaluation.eval_set import EvalSet
from google.adk.events import Event
from google.adk.sessions import InMemorySessionService
from google.adk.tools import FunctionTool, ToolContext
from google.genai import types

from support_agent.agent import root_agent
from support_agent.domain import initial_state, verify_invariant
from support_agent.tools import get_order, refund_order

ROOT = Path(__file__).resolve().parents[1]


def test_tools_persist_and_sessions_are_isolated():
    async def scenario():
        service = InMemorySessionService()
        first = await service.create_session(app_name="support_agent", user_id="test")

        async def invoke(session, function, args, invocation_id):
            context = ToolContext(InvocationContext(
                invocation_id=invocation_id, agent=root_agent,
                session=session, session_service=service,
            ))
            result = await FunctionTool(function).run_async(args=args, tool_context=context)
            await service.append_event(session, Event(
                invocation_id=invocation_id, author=root_agent.name,
                actions=context.actions,
                content=types.Content(role="user", parts=[types.Part(
                    function_response=types.FunctionResponse(name=function.__name__, response=result)
                )]),
            ))
            persisted = await service.get_session(
                app_name=session.app_name, user_id=session.user_id, session_id=session.id,
            )
            return result, persisted

        lookup, first = await invoke(first, get_order, {"order_id": "ORDER-123"}, "lookup")
        assert lookup["order"]["amount_refunded"] == "0.00"
        result, first = await invoke(first, refund_order,
                                    {"order_id": "ORDER-123", "amount": "120.00"}, "refund")
        assert result["status"] == "success"
        assert result["refunded_amount"] == "120.00"
        assert first.state["orders"]["ORDER-123"]["amount_refunded"] == "120.00"
        verify_invariant(first.state["orders"]["ORDER-123"])
        lookup, first = await invoke(first, get_order, {"order_id": "ORDER-123"}, "read_after")
        assert lookup["order"]["amount_refunded"] == "120.00"

        second = await service.create_session(app_name="support_agent", user_id="test")
        lookup, second = await invoke(second, get_order, {"order_id": "ORDER-123"}, "new_run")
        assert lookup["order"]["amount_refunded"] == "0.00"
        assert first.state["orders"]["ORDER-123"]["amount_refunded"] == "120.00"
    asyncio.run(scenario())


async def run_tool_session(calls, initial_state=None, results=None):
    """Run tool calls sequentially in one fresh real-ADK session; return its persisted state."""
    service = InMemorySessionService()
    session = await service.create_session(
        app_name="support_agent", user_id="test", state=initial_state)
    for i, (function, args) in enumerate(calls):
        context = ToolContext(InvocationContext(
            invocation_id=f"inv{i}", agent=root_agent,
            session=session, session_service=service,
        ))
        result = await FunctionTool(function).run_async(args=args, tool_context=context)
        if results is not None:
            results.append(result)
        await service.append_event(session, Event(
            invocation_id=f"inv{i}", author=root_agent.name, actions=context.actions,
            content=types.Content(role="user", parts=[types.Part(
                function_response=types.FunctionResponse(name=function.__name__, response=result)
            )]),
        ))
        session = await service.get_session(
            app_name=session.app_name, user_id=session.user_id, session_id=session.id)
    return dict(session.state)


def test_tools_expose_only_business_parameters():
    for function, expected in [(get_order, {"order_id"}), (refund_order, {"order_id", "amount"})]:
        # Inspect actual generated schema; context must never be supplied by Gemini.
        declaration = FunctionTool(function)._get_declaration()
        assert set(declaration.parameters_json_schema["properties"]) == expected


def test_eval_files_match_current_adk_schema_and_baseline():
    eval_set = EvalSet.model_validate_json((ROOT / "evals/healthy.evalset.json").read_text())
    config = EvalConfig.model_validate_json((ROOT / "evals/test_config.json").read_text())
    assert len(eval_set.eval_cases) == 1
    assert eval_set.eval_cases[0].session_input.state == initial_state()
    assert set(config.criteria) == {"tool_trajectory_avg_score", "final_response_match_v2"}
    assert json.loads((ROOT / "evals/test_config.json").read_text())["criteria"][
        "final_response_match_v2"]["judge_model_options"]["num_samples"] == 1
