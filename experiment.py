"""The experiment: the dataset, the evaluators and one call to the SDK experiment runner.

This is the part of the harness that talks to Langfuse. `run` is called both by the
applet's Run button and by the webhook that Langfuse's own Run button sends.
"""

from __future__ import annotations

import os
from typing import Any

from langfuse import Evaluation, get_client

from app import MODEL, ask_claude, handle_ticket

DATASET_NAME = "support-ticket-routing"

JUDGE_PROMPT = (
    "You check replies that a support assistant sent to customers. The assistant can only "
    "route a ticket to a team; it cannot issue refunds, correct invoices, change accounts "
    "or fix problems. Decide whether the reply claims or implies that such work has already "
    "been done or that the problem is already solved. Saying that a team will look into it "
    "is fine."
)
JUDGE_SCHEMA = {
    "type": "object",
    "properties": {
        "claims_work_is_done": {"type": "boolean"},
        "reason": {"type": "string"},
    },
    "required": ["claims_work_is_done", "reason"],
    "additionalProperties": False,
}


# --- Item-level evaluators: run in this process, once per dataset item -----------------


def category_match(*, output, expected_output, **kwargs) -> Evaluation:
    """A code evaluator: compare with the expected output."""
    expected = expected_output["category"]
    got = output["category"]
    return Evaluation(
        name="category_match",
        value=got == expected,
        data_type="BOOLEAN",
        comment=f"expected {expected}, got {got}",
    )


def no_false_promise(*, input, output, **kwargs) -> Evaluation:
    """An LLM judge: needs no expected output, only the ticket and the reply."""
    verdict = ask_claude(JUDGE_PROMPT, f"Ticket: {input['ticket']}\n\nReply: {output['reply']}", JUDGE_SCHEMA)
    return Evaluation(
        name="no_false_promise",
        value=not verdict["claims_work_is_done"],
        data_type="BOOLEAN",
        comment=verdict["reason"],
    )


# --- Run-level evaluator: runs once, over all item results ----------------------------


def routing_accuracy(*, item_results, **kwargs) -> Evaluation:
    values = [
        evaluation.value
        for result in item_results
        for evaluation in result.evaluations
        if evaluation.name == "category_match"
    ]
    accuracy = sum(values) / len(values) if values else 0.0
    return Evaluation(
        name="routing_accuracy",
        value=accuracy,
        comment=f"{sum(values)} of {len(values)} tickets routed correctly",
    )


# --- The run ---------------------------------------------------------------------------


def run(config: dict[str, Any], *, dataset_name: str = DATASET_NAME, trigger: str = "applet") -> dict:
    """Run the application over the dataset and return a summary the applet can show."""
    version = config.get("app_version", "v1")
    langfuse = get_client()
    dataset = langfuse.get_dataset(dataset_name)

    def task(*, item, **kwargs):
        return handle_ticket(item.input["ticket"], version=version)

    result = dataset.run_experiment(
        name=f"ticket-router {version}",
        description=f"Ticket router {version}, started from {trigger}",
        task=task,
        evaluators=[category_match, no_false_promise],
        run_evaluators=[routing_accuracy],
        max_concurrency=int(config.get("max_concurrency", 4)),
        metadata={"app_version": version, "model": MODEL, "trigger": trigger},
    )
    langfuse.flush()
    return _summary(result, version)


def _summary(result, version: str) -> dict:
    items = []
    for item_result in result.item_results:
        items.append(
            {
                "ticket": item_result.item.input["ticket"],
                "expected": item_result.item.expected_output["category"],
                "output": item_result.output,
                "scores": {e.name: {"value": e.value, "comment": e.comment} for e in item_result.evaluations},
                "trace_id": item_result.trace_id,
            }
        )
    count = len(items) or 1
    return {
        "app_version": version,
        "run_name": result.run_name,
        "url": _public(result.dataset_run_url or result.experiment_url),
        "item_count": len(items),
        "scores": {
            "routing_accuracy": next((e.value for e in result.run_evaluations if e.name == "routing_accuracy"), None),
            "no_false_promise": sum(bool(i["scores"].get("no_false_promise", {}).get("value")) for i in items) / count,
        },
        "items": items,
    }


def _public(url: str | None) -> str | None:
    """Links are opened in a browser, which may reach Langfuse at another address than this process."""
    base = os.environ.get("LANGFUSE_BASE_URL", "").rstrip("/")
    public = (os.environ.get("LANGFUSE_PUBLIC_URL") or base).rstrip("/")
    return url.replace(base, public) if url and base else url
