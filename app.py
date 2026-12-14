"""The AI application under test: a support-ticket router built on Claude.

One model call takes a ticket and returns a category and a reply to the customer.
Two versions of the system prompt exist, so there is a change to validate:

- v1 is the baseline: a short prompt that asks for reassurance.
- v2 is the candidate change: it defines the categories and forbids claiming that
  work is already done.
"""

from __future__ import annotations

import json
import os

import anthropic
from langfuse import observe

MODEL = os.environ.get("ANTHROPIC_MODEL", "claude-opus-5-5")
CATEGORIES = ["refund", "billing", "account", "technical"]

SYSTEM_PROMPTS = {
    "v1": (
        "You are a support assistant. Sort the ticket into one of these categories: "
        "refund, billing, account, technical. Then write a short reply that reassures "
        "the customer that their problem is solved."
    ),
    "v2": (
        "You route support tickets. Pick the category by what the customer needs done:\n"
        "- refund: they want money returned, whatever word they use for it.\n"
        "- billing: questions about invoices, prices, charges or payments, without asking for money back.\n"
        "- account: login, password, email address or other account details.\n"
        "- technical: the product itself misbehaves or is slow.\n\n"
        "Then write a reply of one or two sentences. You have only routed the ticket and "
        "nothing has been done yet: say which team has it and that they will answer within "
        "two working days. Never say or imply that a refund, correction, fix or account "
        "change has already been made."
    ),
}

ROUTING_SCHEMA = {
    "type": "object",
    "properties": {
        "category": {"type": "string", "enum": CATEGORIES},
        "reply": {"type": "string"},
    },
    "required": ["category", "reply"],
    "additionalProperties": False,
}

_client = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY


def ask_claude(system: str, user: str, schema: dict) -> dict:
    """One Claude call that returns JSON matching `schema`.

    The Anthropic SDK emits an OpenTelemetry span for the call, which Langfuse shows as a
    generation with model, tokens and cost. No tracing code is needed here.
    """
    response = _client.beta.messages.create(
        model=MODEL,
        max_tokens=2000,
        system=system,
        messages=[{"role": "user", "content": user}],
        output_config={"effort": "low", "format": {"type": "json_schema", "schema": schema}},
        # If a safety classifier declines the request, the API retries it on a fallback model.
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
    )
    text = next((block.text for block in response.content if block.type == "text"), "")
    if response.stop_reason != "end_turn":
        raise RuntimeError(f"Claude stopped with {response.stop_reason}")
    return json.loads(text)


@observe(name="handle-ticket")
def handle_ticket(ticket: str, version: str = "v1") -> dict:
    """The application's entry point: one ticket in, a category and a reply out."""
    return ask_claude(SYSTEM_PROMPTS[version], ticket, ROUTING_SCHEMA)
