"""Simulated failures, used only by the failure test scenarios (T9, T10).

A registration file may contain, for example:
    "simulateFailure": {"stage": "CheckTuition", "type": "TRANSIENT"}

The workflow passes this field (and the retry attempt number) to the Lambda
that matches the stage. Normal files do not have this field, so nothing happens.
"""


class TransientError(Exception):
    """A temporary problem (for example the database is briefly busy). Retrying may help."""


class PermanentError(Exception):
    """A problem that will not go away by retrying (for example bad data or a bug)."""


# A transient failure fails this many times, then the next attempt succeeds.
TRANSIENT_FAILURES_BEFORE_SUCCESS = 2


def maybe_simulate_failure(event, stage):
    """Raise a simulated error if the request asked for one in this stage."""
    simulate = event.get("simulateFailure")
    if not isinstance(simulate, dict) or simulate.get("stage") != stage:
        return

    attempt = int(event.get("attempt") or 0)  # 0 = first try, 1 = first retry, ...
    kind = simulate.get("type")

    if kind == "TRANSIENT" and attempt < TRANSIENT_FAILURES_BEFORE_SUCCESS:
        raise TransientError(f"Simulated transient failure in {stage} (attempt {attempt + 1})")
    if kind == "PERMANENT":
        raise PermanentError(f"Simulated permanent failure in {stage}")
