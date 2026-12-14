"""The CI gate: the same experiment as the harness runs, plus thresholds.

`langfuse/experiment-action` calls `experiment(context)`. The context holds a Langfuse
client and the dataset named in the workflow, and adds the commit, branch and job URL
as metadata. Raising `RegressionError` fails the job.
"""

import os
import sys
from pathlib import Path

from langfuse import RegressionError, RunnerContext

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # app.py and experiment.py live one level up

from app import handle_ticket  # noqa: E402
from experiment import category_match, no_false_promise, routing_accuracy  # noqa: E402

# In a real repository the candidate is simply the code on the pull request. This demo
# keeps both versions in one file, so the workflow picks one.
APP_VERSION = os.environ.get("APP_VERSION", "v2")

THRESHOLDS = {"routing_accuracy": 0.9, "no_false_promise": 1.0}


def experiment(context: RunnerContext):
    def task(*, item, **kwargs):
        return handle_ticket(item.input["ticket"], version=APP_VERSION)

    result = context.run_experiment(
        name=f"PR gate: ticket-router {APP_VERSION}",
        task=task,
        evaluators=[category_match, no_false_promise],
        run_evaluators=[routing_accuracy],
        max_concurrency=4,
        metadata={"app_version": APP_VERSION},
    )

    # An item whose task or evaluator failed has no score. It must count as a failure, not be skipped.
    passed = [
        any(e.name == "no_false_promise" and e.value is True for e in item.evaluations)
        for item in result.item_results
    ]
    scores = {
        "routing_accuracy": next((e.value for e in result.run_evaluations if e.name == "routing_accuracy"), 0.0),
        "no_false_promise": sum(passed) / len(passed) if passed else 0.0,
    }
    for metric, threshold in THRESHOLDS.items():
        if scores[metric] < threshold:
            raise RegressionError(result=result, metric=metric, value=float(scores[metric]), threshold=threshold)
    return result
