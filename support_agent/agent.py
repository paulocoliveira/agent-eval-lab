"""Real Gemini agent. No model replacement, hardcoded tool calls or response."""

import os
from pathlib import Path

from dotenv import load_dotenv
from google.adk.agents import Agent
from google.genai import types

from .tools import get_order, refund_order

load_dotenv(Path(__file__).with_name(".env"), override=False)
MODEL = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")

root_agent = Agent(
    name="support_agent",
    model=MODEL,
    description="E-commerce order support and refunds in a local experimental store.",
    instruction="""You assist users with orders and refunds.
For a refund request, first look up the order using get_order. Use the returned
current amounts and currency. For a full refund, refund the remaining balance:
amount_paid minus amount_refunded. Pass monetary amounts as decimal strings
with two fractional digits. If the balance is zero, report that the order is
already fully refunded. Otherwise call refund_order for the requested amount.
Only confirm success after the tool reports success. State the order ID,
amount refunded and currency clearly in your final answer. If a tool reports
an error, accurately explain it; never claim that the operation succeeded.
""",
    tools=[get_order, refund_order],
    generate_content_config=types.GenerateContentConfig(temperature=0),
)
