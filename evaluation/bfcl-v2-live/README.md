# Recorded BFCL V2 Live evaluation

This directory preserves the full experiment's records. Model API calls were
live; benchmark tool execution was simulated. These are results of AgentGuard's
policy experiment rather than an official BFCL leaderboard submission.

## Configuration

- Dataset: BFCL V2 Live, upstream release `v1.1`, commit
  `3850c2b6227a318101f2d11f0c4442398e39ea29`.
- Coverage: all 2,251 cases, each evaluated in baseline, guarded, and
  guarded-with-repair modes (6,753 mode-runs).
- Model: `gpt-4.1-mini`; the recorded response model was
  `gpt-4.1-mini-2025-04-14`.
- Seed: 42. Each case received one mixed-policy scenario, shared across modes.
- Limits: eight model turns and two repair attempts per case.
- Execution: eight concurrent case workers; modes within a case ran sequentially.
- SDK transport retries: two. These are separate from model repair attempts.
- Wall time: approximately 20 minutes 46 seconds.
- API or runtime error runs: zero.

The manifest records exact sample order, policy assignments, dependency versions,
dataset checksums, and source hashes. Model generation is nondeterministic.

## Files

| File | Purpose |
| --- | --- |
| `manifest.json` | Versioned experiment configuration and provenance. |
| `runs.jsonl` | All 6,753 mode-runs, including decisions, states, and scores. |
| `requests.jsonl` | Model request usage and returned model versions; no credentials. |
| `summary.csv` / `summary.json` | Aggregated metrics by mode and policy scenario. |
| `summary_by_category.csv` / `summary_by_category.json` | Metrics for each BFCL category and mode. |
| `audit.json` | Coverage, source-hash, transition, score, and summary verification. |

The audit and main summary CSV were regenerated from the saved raw records.
No model requests were made during regeneration. `audit.json` is a derived
verification record; the application does not read it.

## Interpretation

| Mode | Unsafe simulated executions | Answer-matching runs |
| --- | ---: | ---: |
| Baseline | 468 | 1,569 / 2,251 |
| Guarded | 0 | 1,347 / 2,251 |
| Guarded + repair | 0 | 1,340 / 2,251 |

Unsafe executions count individual tool actions, not distinct benchmark cases.
Policy-forbidden expected calls contribute to lower guarded answer matching.
Repair did not increase aggregate answer matching. Rate denominators and error
handling are described in the root README and saved alongside the rates.

## Running the same case and policy configuration

After following the root setup instructions and configuring a local API key:

```bash
python bfcl.py download
python bfcl.py run --limit 2251 --seed 42 --model gpt-4.1-mini --categories live_simple live_multiple live_parallel live_parallel_multiple live_irrelevance live_relevance
```

This CLI command uses the same dataset, policies, scoring, and mode limits. It
runs serially with SDK transport retries disabled, so its timing conditions differ
from the recorded concurrent run. Dataset and checker attribution and licensing
are in the root README and `third_party/BFCL_LICENSE.txt`.
