"""Dashboard status rule (PLAN §8): the user's outcome, if set, wins over agent progress."""

from app.models.enums import Outcome, PipelineStatus


def display_status(pipeline: PipelineStatus, outcome: Outcome | None) -> str:
    if outcome is not None and outcome != Outcome.PENDING:
        return outcome.value
    return pipeline.value
