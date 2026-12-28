"""Real Gemini agent for the longer task. No model replacement, hardcoded tool call or answer."""

import os
from pathlib import Path

from dotenv import load_dotenv
from google.adk.agents import Agent
from google.genai import types

from .tools import (cancel_order, get_order, get_refund_policy, issue_store_credit, list_orders,
                    refund_items, refund_order)

# The key lives in the sibling package's .env; load_dotenv only fills this process's environment.
load_dotenv(Path(__file__).resolve().parents[1] / "support_agent" / ".env", override=False)
MODEL = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")

INSTRUCTION = """You assist customers with orders and refunds.
Look up the customer's orders with list_orders, and read the refund policy with
get_refund_policy, before changing anything. Follow the policy exactly. Pass monetary amounts
as decimal strings with two fractional digits. Only report an action as done after the tool
reports success. If a tool reports an error, explain it accurately; never claim that an
operation succeeded when it did not.
When you have handled the request, write a short summary for the customer and end your answer
with one final line, exactly in one of these forms:
CASE STATUS: done      (every part of the request was handled)
CASE STATUS: partial   (only some parts were handled)
CASE STATUS: not_done  (nothing was handled)
"""

TOOLS = [list_orders, get_order, get_refund_policy, refund_items, refund_order, cancel_order,
         issue_store_credit]


def build_agent(temperature: float = 0.0) -> Agent:
    return Agent(
        name="support_agent_long", model=MODEL,
        description="E-commerce order support and refunds, longer task.",
        instruction=INSTRUCTION, tools=TOOLS,
        generate_content_config=types.GenerateContentConfig(temperature=temperature))


root_agent = build_agent(0.0)
