# Failure-attribution flow

The goal is to identify the earliest causal deviation and assign the remedy to the correct layer. Do not infer the root cause from the final error message alone.

```mermaid
flowchart TD
    A[Collect score, trace, task, grader, and environment evidence] --> B[Locate the first observable mismatch]
    B --> C{Did the model choose an invalid action or argument?}
    C -- Yes --> D{Would a correct action have prevented the later failures?}
    D -- Yes --> E[Model capability]
    D -- No --> F[Continue tracing independent causes]
    C -- No --> G{Did the tool or environment execute the intended action?}
    G -- No --> H[Tooling or infrastructure]
    G -- Yes --> I{Does the grader accept equivalent valid outcomes?}
    I -- No --> J[Benchmark or grader design]
    I -- Yes --> K{Is the task and ground truth unambiguous and viable?}
    K -- No --> L[Ambiguous task or data viability]
    K -- Yes --> M[Re-check trace and scoring assumptions]
    F --> N{Can the competing causes be separated with evidence?}
    M --> N
    N -- Yes --> O[Record primary and contributing causes]
    N -- No --> P[Boundary dispute with calibrated confidence]
    E --> Q[Recommend model-side remedy]
    H --> R[Recommend infrastructure-side remedy]
    J --> S[Recommend benchmark-side remedy]
    L --> S
    O --> T[Write evidence, counterfactual, confidence, and owner]
    P --> T
    Q --> T
    R --> T
    S --> T
```

## Minimum evidence for a conclusion

- The exact score or mismatch record
- The relevant trace segment, including the state before and after the first deviation
- The task instruction and expected state transition
- The grader rule that produced the observed result
- A counterfactual explaining whether correcting the candidate cause changes the outcome
- An attribution confidence of high, medium, or low

If one of these inputs is unavailable, identify the conclusion as provisional rather than silently filling the gap.
