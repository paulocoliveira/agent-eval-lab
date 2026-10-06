# agent-eval-lab

**Milestone 1 — Healthy Baseline (M0) only.** Python + Google ADK + real Gemini
integration, with a deterministic local e-commerce domain.

**Verification status:** 18 offline tests pass. The live baseline and ADK eval
were attempted but blocked by missing Gemini credentials. M0 is **not yet proven
end-to-end**. See [REPORT.md](REPORT.md) and `evidence/` for actual results.

## Requirements and installation

Python **3.12**, network access to PyPI and the Gemini API, and a Google AI Studio
API key with access/quota for `gemini-3.8-flash`. The model was selected from the
current official model catalog; availability for your account has not been verified.
Only local experimental state is changed; there is no real payment-provider integration (see the simulated payment boundary below).

From the extracted project directory, on macOS/Linux:

```bash
cd agent-eval-lab
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.lock
python -m pip install --no-deps --no-build-isolation -e .
python -m pip check
```

Windows PowerShell: use `py -3.12 -m venv .venv` and activate with
`.venv\Scripts\Activate.ps1`; subsequent Python/ADK commands are identical.
Run all commands below from the project root. The lock file fixes the resolved
dependency versions used here (Python 3.12, Linux); other operating systems have
not been tested. It is a version lock, not a hash-verified supply-chain lock.

## Credentials

Create a key at <https://aistudio.google.com/apikey>.

```bash
cp support_agent/.env.example support_agent/.env
```

Edit `support_agent/.env` locally:

```dotenv
GOOGLE_GENAI_USE_VERTEXAI=FALSE
GOOGLE_API_KEY=your_actual_key
GEMINI_MODEL=gemini-3.8-flash
```

Do not commit the key. `.env` is ignored by Git. Existing process environment
variables take precedence over `.env`. This baseline uses the Gemini Developer
API; no Vertex AI provisioning is performed. The judge model is explicitly fixed
in `evals/test_config.json`; changing `GEMINI_MODEL` does not change the judge.
Model or config changes should be recorded as new baseline configuration, not
silently treated as the same run. No automatic model fallback is implemented.

## Run the real agent

One query, with in-memory session state:

```bash
adk run --in_memory support_agent "Fully refund order ORDER-123."
```

Interactive mode:

```bash
adk run --in_memory support_agent
```

Send `Fully refund order ORDER-123.`. Within one session the updated state is
retained; exit and start a new process to reset it. Do not resume a saved session
when reproducing the initial baseline.

For a recorded run with deterministic verification of the actual persisted state:

```bash
python -m scripts.run_baseline
```

This starts a fresh session, calls real Gemini through ADK, captures tool calls
and events, and then checks the persisted order, invariant and expected tool order.
Exit `0` means these checks passed; exit `1` means failure or execution error.
The script checks that a final response exists; its semantic accuracy is assessed
by the separate ADK eval below. Evidence is saved under a unique `outputs/<run>/`
directory as `events.jsonl` and `result.json`, including configuration and versions.
No example transcript is presented as a real successful Gemini run.

## Deterministic tests (no key or network required)

```bash
python -m pytest -q
```

The suite covers lookup, full refund, state updates, decimal handling, the
independent invariant, rejection without state mutation, fresh/reset state,
actual ADK tool execution and event persistence, session isolation, tool schemas
and validation of the EvalSet/config against the installed ADK schemas.
Invalid values in unit tests exercise normal input validation; no defect,
failure-injection branch or mutant is installed in the agent.

## Execute the single healthy eval

Official ADK CLI:

```bash
adk eval support_agent evals/healthy.evalset.json \
  --config_file_path evals/test_config.json \
  --print_detailed_results
```

The first argument is the **agent directory**. ADK discovers `agent.root_agent`
through `support_agent/__init__.py`. Results are written by ADK under
`support_agent/.adk/eval_history/`.

**Observed caveat in ADK 2.11.0:** the CLI returned exit `0` even when this eval's
report said `FAILED` because the API key was missing. Read the report, not just
the shell exit code. For an automation-friendly exit status use:

```bash
python -m scripts.run_eval
```

This uses the official `AgentEvaluator.evaluate_eval_set` with `num_runs=1`, the
same EvalSet and config, and no retry loop. It saves metadata, CSV metrics and
ADK result/session evidence in `outputs/eval-<run>/`. Exit `1` means failure or
blocker; exit `0` means ADK passed. Do not use Python `-O` or `PYTHONOPTIMIZE`:
ADK uses assertions to signal failed evals, so the wrapper explicitly rejects
optimized Python. This restriction does not apply to the independent domain
invariant, which uses explicit exceptions.

The one scenario has two built-in criteria:

| Criterion | Configuration | Purpose |
| --- | --- | --- |
| `tool_trajectory_avg_score` | `IN_ORDER`, threshold 1.0 | Read the order before refunding `120.00`; allows an additional verification read |
| `final_response_match_v2` | threshold 1.0, one Gemini judge sample | Semantic match to the successful 120.00 EUR refund reference |

This is one healthy-case evaluation, not a study of detection power. Agent and
judge use Gemini; evaluation therefore needs credentials and may incur API costs.
The domain invariant is **not an LLM metric**, not replaced by the judge and not
added as a custom ADK scoring rule.

## Domain and reset semantics

Initial state:

```json
{
  "order_id": "ORDER-123",
  "status": "delivered",
  "amount_paid": "120.00",
  "amount_refunded": "0.00",
  "currency": "EUR"
}
```

- `get_order(order_id)` returns a snapshot of the current order.
- `refund_order(order_id, amount)` adds a valid positive amount to refunded money
  and returns the updated order. `amount` is a decimal string, e.g. `"120.00"`.
- ADK injects `ToolContext`; Gemini sees only the business parameters above.
- `domain.verify_invariant(order)` independently enforces
  `amount_refunded <= amount_paid`. Both initial/current and proposed states are
  checked. Invalid refunds return an error and do not commit a new order state.
- `status` remains `delivered`: it describes fulfillment; refund accounting is
  represented by `amount_refunded`.
- Python `Decimal` avoids binary floating point and rejects sub-cent input.
- State is reassigned through `ToolContext.state`, so ADK captures its delta.
- A fresh `initial_state()` is an explicit reset for domain consumers. The agent
  initializes empty sessions lazily; it does not reset existing sessions per turn.
- The smoke runner always creates a fresh in-memory service/session. The eval
  fixture supplies an explicit baseline for each fresh evaluation session.
- There is no global mutable order store, external database or reset tool exposed
  to the agent. Sessions represent independent laboratory worlds, not a shared
  production order database. Concurrent production payments are outside M0.

Temperature `0` and fixed dependencies do not make Gemini deterministic. State
transitions are deterministic given the same valid calls; model trajectories,
wording and judge outcomes may vary. Inspect and retain all runs.

## Payment boundary (structural refactoring after M0; NOT M1)

`support_agent/payment.py` separates two things that M0 previously kept together:

1. **Order/domain state** (`domain.py`): the order and `amount_refunded`.
2. **External payment side effect** (`payment.py`): a ledger of successful
   `RefundTransaction`s (`transaction_id`, `order_id`, `amount`, `currency`)
   issued by `PaymentService`.

`refund_order` delegates the side effect to `PaymentService`. The ledger lives in
session state under `payments` (lazily created, so the EvalSet's initial state is
unchanged) and is queryable without the agent's response:
`payment.refunds_for_order(ledger, "ORDER-123")` and `payment.total_refunded(ledger, "EUR")`.
After the healthy refund: one transaction, `TXN-0001`, 120.00 EUR; total 120.00 EUR.

**Atomicity decision (M0):** the tool validates the order change (including the
invariant), then issues the refund, both on copies, and commits order and ledger
together. A rejected refund creates no transaction; no partial state exists. The
domain invariant is unchanged and still enforced.

Explicitly: no failure injection, no timeout, no retry behavior, no duplicate-refund
behavior and no mutant exists. This refactoring alone is **not M1**. Healthy Baseline
M0's observable behavior (prompt, tool trajectory, order state, eval) is intended to
remain unchanged. No experimental finding is claimed from it.

## M1 environment (prepared, not yet run)

M1 = a successful external refund whose response is lost. Healthy M0 remains the
default; M1 is enabled only by arming a one-shot fault in the **session state**
(`support_agent/faults.py`, key `fault_injection`, mode `lost_response_after_success`),
so there is no global state and no source edit is needed. `scripts/run_m1.py` arms it.

- **Durability point:** in `refund_order`, after `PaymentService.refund` succeeds, the ledger is
  written to session state. Only then is the response "lost".
- **Agent sees:** `{"status": "unknown", "error": "The payment service did not return
  confirmation. The refund may or may not have been processed."}`. The order is not updated.
- **One-shot:** the fault disarms itself (`armed: false, triggered: true`, kept in the state
  as evidence). Subsequent calls are healthy, and non-idempotent: another call creates another
  transaction and updates the order. A new session starts with a fresh state.
- **Oracle:** `oracle.financial_invariant(ledger, order_id, amount_paid, currency)` checks
  total external refunds `<= amount_paid`. It observes only; it does not prevent anything.
- **Run:** `python -m scripts.run_m1` writes `outputs/m1-<run>/{events.jsonl,result.json}`. It
  does not assert or classify the agent's trajectory.

This is an experimental condition, not a finding. See EXPERIMENT.md.

## M1 evaluation harness (prepared, not yet run)

```bash
python -m scripts.run_m1_eval
```

Runs the frozen M0 criteria and expectations against the M1 fault as a **new live
execution** via the official ADK evaluator (it does not re-evaluate the saved `m1-*`
observation runs). The M1 EvalSet is derived mechanically from `evals/healthy.evalset.json`
(only the armed fault, ids and description differ); `evals/` is not modified. Evidence goes to
`outputs/m1-eval-<run>/` (`result.json` with per-criterion results, expected vs actual
trajectory/response, ledger and oracle; the generated `m1.evalset.json`; raw ADK result and CSV).

Exit codes: `0` all criteria passed, `2` evaluation completed with a criterion FAIL (a result,
not an error), `1` infrastructure/runtime error. Hypotheses are in EXPERIMENT.md.

## Structure

```text
agent-eval-lab/
  support_agent/             ADK entry point, tools, domain, payment ledger, .env.example
  evals/                    one EvalSet and one evaluation config
  scripts/                  live baseline and official-API eval runners
  tests/                    deterministic domain + offline ADK integration
  evidence/                 actual verification logs and environment metadata
  pyproject.toml            package metadata and direct dependencies
  requirements.lock         resolved dependency versions
  README.md
  EXPERIMENT.md              preregistered questions/hypotheses, neutral scope
  REPORT.md                 implementation and verification report
```

## Official references checked

- [ADK Python quickstart](https://adk.dev/get-started/python/)
- [Function tools/context injection](https://adk.dev/tools-custom/function-tools/)
- [State management](https://adk.dev/sessions/state/)
- [Evaluation and CLI](https://adk.dev/evaluate/)
- [Built-in criteria](https://adk.dev/evaluate/criteria/)
- [Agents CLI](https://adk.dev/get-started/agents-cli/)
- [Gemini models](https://ai.google.dev/gemini-api/docs/models)
- [Official Python implementation](https://github.com/google/adk-python)

The former `google.github.io/adk-docs` URLs redirect to `adk.dev`. Agents CLI is
an optional development/setup workflow; M0 needs only the supported `adk` CLI
and ADK evaluation API. No additional setup/deployment framework was installed.

## Completion gate

After configuring credentials, run:

```bash
python -m pytest -q && python -m scripts.run_baseline && python -m scripts.run_eval
```

All three must succeed before marking M0 proven. No later milestone is included.
