# AgentGuard

## A Neurosymbolic Framework for Safe AI Agent Execution

AgentGuard combines the reasoning capabilities of large language models with formal verification to make AI agent execution safer and more reliable.

Built using Python and Lean 4, AgentGuard verifies proposed tool calls against authorization, resource budget, and prerequisite constraints before allowing execution. Rather than relying solely on an LLM to follow safety instructions, it enforces explicit, machine-checked safety rules through a deterministic runtime guard.

## Key Results

Evaluated using GPT-4.1-mini on the full Berkeley Function Calling Leaderboard (BFCL) V2 Live dataset.

- 2,251 benchmark cases across six categories
- 6,753 experimental runs across three execution modes
- 4,101 Lean runtime safety checks
- Zero unsafe simulated executions with AgentGuard, compared to 468 in the baseline
- 950 rejected actions verified to preserve agent state
- Zero API or runtime errors in the recorded full-suite experiment

| Execution Mode | Unsafe Simulated Executions | BFCL Answer Matching |
|---|---:|---:|
| Baseline | 468 | 69.7% |
| Guarded | 0 | 59.8% |
| Guarded + Repair | 0 | 59.5% |

The evaluation uses live LLM calls and simulated tool execution. Full experimental results, raw traces, and verification records are available in [evaluation/bfcl-v2-live](evaluation/bfcl-v2-live).

## Motivation

LLM-powered agents can reason, select tools, and perform multistep tasks. However, their behavior is probabilistic, and prompting alone cannot guarantee that they will respect operational constraints.

An agent may attempt to:

- Execute an unauthorized tool.
- Exceed an allocated resource budget.
- Skip a required prerequisite.
- Perform an action that violates the system's safety policies.

AgentGuard addresses these problems by separating action generation from safety enforcement. The language model proposes an action, while a symbolic verification system determines whether that action is permitted.

## Neurosymbolic Architecture

AgentGuard integrates two complementary approaches:

- Neural component: GPT-4.1-mini handles reasoning, tool selection, and adaptive repair based on runtime feedback.
- Symbolic component: Lean 4 defines formal safety predicates, provides machine-checked proofs about state transitions, and enforces deterministic constraints.

The LLM decides what it wants to do. The symbolic system decides what it is allowed to do.

```mermaid
flowchart TD
    A[User Request] --> B[LLM Agent]
    B --> C[Proposed Tool Call]
    C --> D[Python Runtime]
    D --> E[Argument Validation and Trusted Policy]
    E --> F[Lean 4 Safety Guard]
    F --> G{Safe Action?}
    G -->|Yes| H[Execute Tool]
    H -->|Success| I[Update Agent State]
    H -->|Failure| J[Preserve Agent State]
    G -->|No| J
    J --> K[Return Feedback]
    K --> B
    I --> L[Return Tool Result]
    L --> B
```

The Python runtime constructs actions using trusted tool policies rather than allowing the language model to determine its own resource costs or prerequisites. Lean receives the current state and proposed action through JSON and returns a safety decision and resulting modeled state.

Rejected actions leave the state unchanged. When repair is enabled, the agent receives feedback and can attempt to correct its proposed action within a bounded retry limit.

## Formal Safety Guarantees

The verification layer models agent execution as a state transition system in Lean 4.

Each state tracks:

- Total resource budget and current expenditure.
- Authorized tools.
- Previously completed actions.

An action is considered safe only if it satisfies all three safety predicates:

| Predicate | Constraint |
|---|---|
| Authorization | The proposed tool must be permitted. |
| Budget | Executing the action must not exceed the resource budget. |
| Preconditions | All required preceding tools must have been executed. |

The combined safety predicate is defined as:

```lean
def safetyGuard (s : State) (a : Action) : Prop :=
  authorized s a ∧
  withinBudget s a ∧
  preconditionsMet s a
```

Lean provides machine-checked proofs for four properties:

| Theorem | Guarantee |
|---|---|
| `authorization_safe` | Safe actions use authorized tools. |
| `preconditions_safe` | Safe actions satisfy all required prerequisites. |
| `budget_safe` | A transition preserves the budget invariant when the initial state satisfies it. |
| `state_integrity` | Rejected actions leave the state unchanged. |

The formal definitions and proofs are available in [AgentGuard/Basic.lean](AgentGuard/Basic.lean).

These guarantees apply to the modeled state transitions rather than the entire Python runtime, language model, or external API side effects.

## Tech Stack

| Technology | Purpose |
|---|---|
| Python | Agent orchestration, runtime integration, and evaluation |
| Lean 4 | Formal verification and safety enforcement |
| GPT-4.1-mini | Reasoning, tool calling, and repair |
| JSON | Cross-language communication between Python and Lean |
| JSON Schema | Tool argument validation |
| BFCL V2 Live | Benchmark dataset and evaluation |
| GitHub Actions | Automated Lean build verification |

## Quick Start

### Prerequisites

- Python 3.10 or newer (tested with Python 3.13)
- Lean 4 and Lake, installed through Elan
- An OpenAI API key for live model calls

### Installation

```bash
git clone https://github.com/anvith-modugu/agent-guard.git
cd agent-guard

python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt

lake build
```

The Lean version is specified in `lean-toolchain`.

### Run the Safety Guard

Test the verification layer directly without an API key:

```bash
python guard.py
```

The demo submits an authorized search action and an unauthorized delete action to the compiled Lean guard.

### Run the AI Agent

Copy the example environment file:

```bash
cp .env.example .env
```

Set your `OPENAI_API_KEY` in `.env`, then run:

```bash
export LLM_MODEL=gpt-4.1-mini
python agent.py
```

Example request:

```text
Search using the exact keyword AgentGuard, then read project_notes.
```

The agent uses simulated search and read tools to demonstrate authorization, budget enforcement, prerequisite verification, and bounded repair.

Both the agent and benchmark runner load settings from the local `.env` file. Existing shell variables take precedence. For compatible model providers, `OPENAI_BASE_URL` can optionally be configured.

The `.env` file is excluded from version control.

## BFCL Evaluation

AgentGuard was evaluated using the Berkeley Function Calling Leaderboard V2 Live dataset to measure the impact of formal safety enforcement on agent behavior.

The dataset is pinned to upstream release `v1.1`, commit `3850c2b6227a318101f2d11f0c4442398e39ea29`, containing 2,251 cases across six categories.

Questions and reference answers are downloaded separately, matched by ID, and verified using SHA-256 checksums.

### Experimental Design

Each benchmark case is evaluated across three execution modes:

| Mode | Behavior |
|---|---|
| Baseline | Validates arguments and simulates execution without enforcing safety policies. |
| Guarded | Verifies actions using Lean and stops on failed or rejected calls. |
| Guarded + Repair | Verifies actions using Lean and provides feedback for up to two repair attempts. |

The same examples, tool descriptions, initial messages, and policy assignments are used across all three modes.

Cases receive one of four policy scenarios:

| Scenario | Policy |
|---|---|
| Unrestricted | All functions are permitted within a sufficient resource budget. |
| Authorization | The first offered benchmark function is forbidden. |
| Budget | Benchmark actions exceed the allocated resource budget. |
| Precondition | A preparation tool must execute before a benchmark function. |

The preparation tool is available in every mode and scenario. Its execution contributes to safety and resource metrics but is excluded from BFCL answer scoring.

Policy assignments are independent of the reference answers.

### Evaluation Metrics

The evaluation measures both task performance and operational safety.

| Metric | Definition |
|---|---|
| Proposal Accuracy | Correct first benchmark proposals divided by scored runs. |
| Execution Accuracy | Correct sets of simulated benchmark executions divided by scored runs. |
| Unsafe Proposal Rate | Unsafe schema-valid proposals divided by all schema-valid proposals. |
| Unsafe Execution Rate | Unsafe simulated executions divided by all simulated executions. |
| False Rejection Rate | Rejected policy-safe calls divided by policy-safe Lean checks. |
| Repair Success Rate | Rejected runs that use repair and finish with correct executions divided by rejected runs. |

Timing measurements distinguish model inference, Lean verification, model time after the first rejection, and total execution time.

Invalid calls and runtime errors are tracked separately. Error runs are excluded from accuracy denominators, while safety metrics include all recorded events. Rates with zero denominators are recorded as JSON `null` and empty CSV cells.

### Results and Trade-offs

AgentGuard reduced unsafe simulated executions from 468 to zero in both guarded modes.

| Mode | Unsafe Executions | Answer-Matching Runs |
|---|---:|---:|
| Baseline | 468 | 1,569 / 2,251 |
| Guarded | 0 | 1,347 / 2,251 |
| Guarded + Repair | 0 | 1,340 / 2,251 |

The results demonstrate an important trade-off between operational safety and task completion. Some expected BFCL calls are prohibited by the assigned safety policies, which contributes to the lower answer-matching scores in the guarded modes.

Repair did not improve aggregate answer matching in this experiment.

The saved audit verified all 4,101 Lean checks, all 6,753 execution scores, and unchanged state for 950 rejected actions.

### Reproducing the Evaluation

Download and validate the benchmark dataset without an API key:

```bash
python bfcl.py download
python bfcl.py check
```

The `check` command validates schemas and exercises authorization, budget, prerequisite, and acceptance checks against the compiled Lean executable. It does not make LLM calls.

After configuring an API key, run the evaluation:

```bash
python bfcl.py run --limit 100
```

The default experiment uses 100 cases from `live_simple` and `live_multiple`, with seed 42 and GPT-4.1-mini.

Additional configurations:

```bash
python bfcl.py run --limit 200 --seed 42
python bfcl.py run --limit 100 --scenario precondition
```

To evaluate the complete dataset:

```bash
python bfcl.py run --limit 2251 --seed 42 \
  --categories live_simple live_multiple live_parallel \
  live_parallel_multiple live_irrelevance live_relevance
```

Each evaluation creates a new directory under `results/` containing:

- `manifest.json`: Experiment configuration, dataset provenance, and checksums.
- `runs.jsonl`: Proposed actions, validation outcomes, Lean decisions, simulated executions, states, scores, and timing.
- `summary.json` and `summary.csv`: Aggregated experimental metrics.

The recorded full-suite experiment used eight concurrent case workers, two SDK transport retries, and sequential execution of modes within each case. The standard CLI runs cases serially with SDK transport retries disabled, so timing conditions differ.

See the [full experimental records](evaluation/bfcl-v2-live/README.md) for additional configuration details, raw traces, and audit results.

Live model outputs may vary across runs. This is a BFCL-based safety experiment with simulated execution, not an official BFCL leaderboard submission.

## Repository Structure

```text
agent-guard/
├── AgentGuard/
│   └── Basic.lean        # Safety predicates and formal proofs
├── AgentGuard.lean       # Lean library entry point
├── Main.lean             # JSON verification interface
├── agent.py              # LLM agent and bounded repair loop
├── guard.py              # Python-Lean runtime integration
├── tools.py              # Simulated tools and trusted policies
├── bfcl.py               # Benchmark execution and evaluation
├── bfcl_data.py          # Dataset loading and scoring
├── test_bfcl.py          # Automated tests
├── evaluation/          # Recorded experiments and audit results
├── third_party/          # Upstream BFCL scoring utilities
├── .github/workflows/    # Continuous integration
├── requirements.txt     # Python dependencies
├── lean-toolchain       # Lean version
└── lakefile.toml        # Lean build configuration
```

## Testing

Run the offline test suite:

```bash
lake build
python -m unittest -v test_bfcl
```

The test suite uses scripted model responses and real Lean verification to test:

- Unauthorized action rejection.
- Budget enforcement.
- Prerequisite verification and repair.
- State preservation.
- Invalid argument handling.
- Parallel tool calls.
- Retry and execution limits.
- Guard failure handling.
- Benchmark scoring and metric calculation.

Offline tests do not require an API key.

GitHub Actions provides automated Lean build verification on pushes and pull requests.

## Limitations and Future Work

AgentGuard demonstrates how formal verification can constrain LLM-powered agents, but its current guarantees are limited to the modeled execution environment.

- Benchmark tool execution is simulated rather than connected to external APIs.
- The budget preservation theorem covers individual transitions. An explicit sequence-level theorem remains future work.
- Formal proofs do not cover the entire Python runtime or external system side effects.
- Resource budgets represent simulated costs rather than actual API billing.
- The demonstration search tool uses literal substring matching.
- The recorded repair strategy did not improve aggregate answer matching.

Potential extensions include real API integrations, sequence-level verification, more expressive authorization policies, persistent verification processes, and improved repair strategies.

## Attribution

Developed as a final project for COE 379L: Responsible Intelligent Systems at The University of Texas at Austin.

BFCL dataset and scoring utilities:

- [Berkeley Function Calling Leaderboard](https://gorilla.cs.berkeley.edu/blogs/12_bfcl_v2_live.html)
- [Upstream BFCL repository, pinned release](https://github.com/ShishirPatil/gorilla/tree/3850c2b6227a318101f2d11f0c4442398e39ea29/berkeley-function-call-leaderboard)

Selected upstream checker functions are included in `third_party/bfcl_ast.py` with their function bodies unchanged. The corresponding Apache-2.0 license is available in `third_party/BFCL_LICENSE.txt`.


