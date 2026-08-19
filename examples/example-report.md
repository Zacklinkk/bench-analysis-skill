# Synthetic benchmark failure analysis

> This example is fictional and uses reserved `.invalid` addresses. It demonstrates the report structure without exposing a production benchmark, user data, or private execution traces.

## Summary

Two of three synthetic tasks failed. The calendar failure is primarily a model-action error with high confidence. The mail failure is primarily a benchmark/grader equivalence issue with high confidence. No infrastructure failure is supported by the available evidence.

| Task | Result | Primary attribution | Confidence | Recommended owner |
| --- | --- | --- | --- | --- |
| `synthetic-calendar-001` | Fail | Model capability | High | Model or agent implementation |
| `synthetic-mail-002` | Fail | Benchmark design | High | Benchmark maintainer |
| `synthetic-files-003` | Pass | None | — | — |

## Case 1: calendar event left in draft state

### Observed mismatch

The grader expected one confirmed event but observed one draft event.

### First causal deviation

The trace shows that the model called `create_event` but omitted the explicit confirmation action required by the task contract. The tool returned successfully, and the environment preserved the event as a draft.

### Counterfactual

If the model had issued `confirm_event` after creation, the observed state would match the grader expectation. No grader or infrastructure change is needed to make that path pass.

### Attribution

- Primary cause: `model_capability`
- Failure mode: `MISSING_REQUIRED_ACTION`
- Confidence: `high`
- Remedy: make the agent verify terminal state requirements before ending the trajectory

## Case 2: equivalent recipient ordering rejected

### Observed mismatch

The expected and actual recipient sets contain the same two synthetic addresses, but their array order differs.

### First causal deviation

The model supplied every requested recipient and the tool applied them successfully. The grader compared the array positionally even though the task did not specify an ordering constraint.

### Counterfactual

Changing only the grader from ordered-list equality to set equality makes the valid trajectory pass. Reordering the model output would also pass, but that would encode an unstated benchmark convention rather than fix the evaluation contract.

### Attribution

- Primary cause: `benchmark_design`
- Failure mode: `EQUIVALENCE_CLASS_TOO_NARROW`
- Confidence: `high`
- Remedy: normalize recipient order or compare recipients as a set

## Evidence gaps

This synthetic report omits full execution traces. In a real review, the final report should link the exact trace segments, task definition, grader code, and environment logs used for each conclusion.
