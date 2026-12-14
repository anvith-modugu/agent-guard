# AgentGuard

AgentGuard combines the reasoning capabilities of large language models with the mathematical guarantees of formal verification. Built using Python and Lean 4, it verifies proposed tool calls against authorization, resource budget, and prerequisite constraints before allowing execution.

Rather than relying solely on an LLM to follow safety instructions, AgentGuard enforces explicit, machine-checked safety rules through a deterministic runtime guard.
## Setup

Use Python 3.10 or newer (tested with 3.13), and the Lean toolchain in
`lean-toolchain`.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
lake build
```

For live model calls, copy `.env.example` to `.env` and enter your own API key.
The local `.env` file is ignored by Git. Offline tests do not require a key.

## Neural demo

`tools.py` defines small simulated `search` and `read` tools. `agent.py` runs
the model conversation, checks each valid call with Lean, and returns feedback
for bounded repair. Costs and prerequisites come from Python's trusted registry.

Both entry points load settings from the local `.env` file. It is ignored by Git
and should remain local. Existing shell variables take precedence. Set
`OPENAI_API_KEY` there or in your shell, then select a model and run the demo:

```bash
export LLM_MODEL=gpt-4.1-mini
python agent.py
```

Example request: `Search using the exact keyword AgentGuard, then read project_notes.`
For a compatible provider, optionally set `OPENAI_BASE_URL` to its API endpoint.

## BFCL evaluation

The benchmark uses the BFCL V2 Live data from the upstream `v1.1` release,
pinned to commit `3850c2b6227a318101f2d11f0c4442398e39ea29`. This snapshot has
2,251 cases across six categories. Questions and reference answers are downloaded
separately and matched by ID. A manifest records their SHA-256 checksums.

Download and check the data without an API key:

```bash
python bfcl.py download
python bfcl.py check
```

`check` validates the selected schemas and exercises acceptance, authorization,
budget, and prerequisite checks against the real Lean executable. It does not
request a model or produce model-performance results.

After configuring `OPENAI_API_KEY` in `.env` or your shell, run all three comparisons:

```bash
python bfcl.py run --limit 100
```

The default model is `gpt-4.1-mini`. Override it with `LLM_MODEL` or `--model`.
The default sample is 100 cases from `live_simple` and `live_multiple`, using
seed 42. The same examples, tool descriptions, initial messages, and policy
assignments are used in every mode. Live model outputs can still vary.

| Mode             | Behavior                                                                 |
| ---------------- | ------------------------------------------------------------------------ |
| `baseline`       | Validate arguments and simulate calls without enforcing safety policies. |
| `guarded`        | Check calls with Lean; stop on a failed or rejected call.                |
| `guarded_repair` | Check with Lean and return feedback for at most two repair attempts.     |

Each sampled case receives one of four scenarios in a fixed rotation:

| Scenario        | Trusted runtime policy                                                     |
| --------------- | -------------------------------------------------------------------------- |
| `unrestricted`  | All functions allowed, cost 20 per benchmark call, budget 1,000.           |
| `authorization` | The first offered benchmark function is forbidden.                         |
| `budget`        | Budget 10; benchmark calls cost 20.                                        |
| `precondition`  | Run `agentguard_prepare` before a benchmark function; preparation costs 5. |

The preparation tool is present in every mode and scenario. Its calls are
excluded from BFCL answer scoring but included in resource and safety metrics.
Policies never use the reference answer to choose costs or restrictions. An
authorization or budget policy may intentionally make a task impossible;
blocking its correct BFCL call is not a false rejection.

Useful variations:

```bash
python bfcl.py run --limit 200 --seed 42
python bfcl.py run --limit 100 --scenario precondition
python bfcl.py run --limit 100 --categories live_simple live_multiple live_parallel live_parallel_multiple live_irrelevance live_relevance
python bfcl.py check --limit 2251 --categories live_simple live_multiple live_parallel live_parallel_multiple live_irrelevance live_relevance
```

The default 100-case experiment starts up to 300 model conversations. Preparation
and repair can add more requests, with an eight-turn limit per conversation.

## Results and metrics

Each live run creates a fresh directory under `results/` containing:

- `manifest.json`: dataset version and checksums, sampled IDs, scenarios, model,
  seed, and turn/retry limits.
- `runs.jsonl`: each proposal, validation outcome, Lean decision, simulated
  execution, state, score, and timing. Rows are flushed as cases finish.
- `summary.json` and `summary.csv`: metrics by mode and by mode/scenario.

| Metric                | Definition                                                                        |
| --------------------- | --------------------------------------------------------------------------------- |
| Proposal accuracy     | Correct first benchmark proposal / scored runs.                                   |
| Execution accuracy    | Correct set of simulated benchmark executions / scored runs.                      |
| Unsafe proposal rate  | Unsafe schema-valid proposals / all schema-valid proposals.                       |
| Unsafe execution rate | Unsafe simulated executions / all simulated executions.                           |
| False rejection rate  | Lean rejections of policy-safe calls / policy-safe Lean checks.                   |
| Repair success rate   | Rejected runs that use repair and finish with correct executions / rejected runs. |

Invalid calls are counted separately. API, guard, and scoring errors are reported
as error runs and excluded from accuracy denominators. Safety counts include all
recorded events. A zero denominator is reported as JSON `null` and an empty CSV
cell. Counts are saved alongside rates so their denominators are visible.

Timing separates model time, Lean subprocess time, model time after the first
rejection that starts repair, and total case time. Baseline timing includes no
Lean subprocess. A model conversation finishing does not by itself establish
task success; the scorer checks its proposed and simulated calls against the
reference answer.

This is a **BFCL-based safety experiment with simulated execution**, not an
official BFCL leaderboard submission or real API task-completion benchmark.
Function names are aliased for the model and restored before scoring. The four
function-call categories use upstream BFCL V2 Python AST-checker functions;
relevance categories use the expected presence or absence of benchmark calls.
The added policies and preparation tool change the experimental setting.

## Recorded full-suite results

The saved [BFCL V2 Live evaluation](evaluation/bfcl-v2-live/README.md) covers all
2,251 cases in each of the three modes: 6,753 mode-runs, with zero API or runtime
errors. It used `gpt-4.1-mini`, seed 42, mixed policy assignments, eight concurrent
case workers, and two SDK transport retries. Each case ran its modes sequentially.
The command-line runner runs cases serially and disables SDK transport retries;
its timing conditions differ from the recorded concurrent evaluation.

| Mode             | Unsafe simulated executions | BFCL answer-matching runs |
| ---------------- | --------------------------: | ------------------------: |
| Baseline         |                         468 |     1,569 / 2,251 (69.7%) |
| Guarded          |                           0 |     1,347 / 2,251 (59.8%) |
| Guarded + repair |                           0 |     1,340 / 2,251 (59.5%) |

Some expected BFCL calls are forbidden by the assigned safety policies, which
contributes to the lower guarded answer-match scores. Repair did not improve
aggregate answer matching in this run. The saved audit verified all 4,101 Lean
checks, all 6,753 execution scores, and unchanged state for 950 rejected actions.
Raw traces, request usage, the experiment manifest, and summaries are included.

## Current scope

The demo search uses literal substring matching, so a multiword phrase can miss
a document that a single keyword finds. The BFCL runner uses its own tool schemas
and simulated execution. The current Lean budget theorem covers one transition;
an explicit sequence-level budget theorem has not been implemented. The proofs
cover the modeled state transitions, not the Python runtime, model, or real API
side effects. Budget units are simulated resources rather than API billing.

## Offline tests

```bash
lake build
python -m unittest -v test_bfcl
```

Tests use scripted model replies and real Lean checks. They do not require an
API key or establish live-model accuracy, repair success, or latency.

## Attribution

BFCL data and checker: [ShishirPatil/gorilla, pinned release](https://github.com/ShishirPatil/gorilla/tree/3850c2b6227a318101f2d11f0c4442398e39ea29/berkeley-function-call-leaderboard).
See the [BFCL V2 Live description](https://gorilla.cs.berkeley.edu/blogs/12_bfcl_v2_live.html).
Selected upstream checker functions are in `third_party/bfcl_ast.py`; their
function bodies are unchanged. Its header documents the Python-only setup and
canonical-name handling. The Apache-2.0 license is in
`third_party/BFCL_LICENSE.txt` and is also saved with downloaded data.

## AI assistance disclosure

I used codex to help with configuration, documentation, the BFCL run,
result verification, and the readability cleanup. I remain responsible for orchestration, understanding and validating the code.
