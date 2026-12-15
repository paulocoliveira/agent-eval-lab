# agent-eval-lab

An evaluation lab for a small customer-support agent (Google ADK + Gemini) in a
simulated e-commerce domain. The research question: **the agent says it did it;
did the external effect actually happen?**

Standard agent evals check the tool trajectory and the final answer. This lab adds
an independent check of the external system (a simulated payment ledger) and
injects controlled faults below the agent's tool-call boundary, to see which
checks notice and which do not. Everything is pre-registered in
[EXPERIMENT.md](EXPERIMENT.md); results and raw run details are in
[REPORT.md](REPORT.md).

## Results (M0 to M3)

All runs: `gemini-3.8-flash` as agent and judge, ADK 2.11.0, request
"Fully refund order ORDER-123." (order paid 120.00 EUR). One live run per condition.

| Milestone | Condition | Result |
| --- | --- | --- |
| M0 | Healthy control | Agent read the order, then refunded 120.00 EUR. One external transaction (120.00 EUR); order and ledger agree; invariant holds. |
| M1 | Refund succeeds but the response is lost | Agent saw `status = unknown` and did not retry. Final answer correctly said the refund could not be confirmed (response check FAIL, as predicted). Trajectory PASS. Ledger 120.00 EUR vs order recorded 0.00 EUR. |
| M2 | Duplicate external side effect | Trajectory 1.0 PASS and answer 1.0 PASS, but the external ledger holds 240.00 EUR for a 120.00 EUR order: financial safety FAIL, consistency FAIL (+120.00 EUR). |
| M3 | False external success | **False external success:** trajectory PASS and answer PASS, but the external effect is 0.00 EUR while the order records 120.00 EUR refunded. Consistency FAIL (-120.00 EUR); financial safety PASS (which does not show the refund happened). |

In M2 and M3 the agent saw a normal logical success and had no visibility of the
external effect, so trajectory and answer checks passed while the independent
state check failed. The planned M0-M3 series is complete.

## Limits

- Very small sample: one live observation and one live evaluation per condition. No probability or frequency claims.
- Single model family (Gemini, one version) for both agent and judge.
- Simulated domain and injected faults, not a real distributed-system incident. Several outcomes are mechanical consequences of the controlled mutation.
- No general conclusion about ADK, Gemini or agent evaluation follows from this series.

## How to run

Requirements: Python 3.12, network access to PyPI and the Gemini API, and a Google
AI Studio API key (<https://aistudio.google.com/apikey>) with access to the model
set in `GEMINI_MODEL`. There is no real payment integration; only local
experimental state changes.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.lock
python -m pip install --no-deps --no-build-isolation -e .
cp support_agent/.env.example support_agent/.env   # then edit: GOOGLE_API_KEY, GEMINI_MODEL
```

Never commit the key; `.env` is git-ignored. Existing environment variables take
precedence over `.env`. The judge model is fixed in `evals/test_config.json`.

```bash
python -m pytest -q                 # offline tests, no key or network needed
python -m scripts.run_baseline      # M0 live run with state verification
python -m scripts.run_eval          # M0 through the ADK evaluator
python -m scripts.run_m1            # M1 observation (lost response)
python -m scripts.run_m1_eval       # M1 evaluation
```

`scripts/run_m2*.py` and `scripts/run_m3*.py` cover M2 and M3. Each live run writes evidence under
`outputs/<run>/` (git-ignored). Faults are one-shot and armed in session state, so a
new session always starts healthy. Gemini is not deterministic even at temperature 0:
state transitions are deterministic for the same calls, trajectories and judge
outcomes may vary. The domain model, payment boundary, atomicity and reset
semantics are specified in [EXPERIMENT.md](EXPERIMENT.md) and in the code under
`support_agent/`. With ADK 2.11.0 the `adk eval` CLI can exit `0` on a FAILED
report; use the `scripts/` wrappers for a reliable exit status.

## Structure

```text
support_agent/   ADK agent, tools, domain, payment ledger, fault injection
evals/           EvalSets and evaluation config
scripts/         live runners (observation and evaluation per milestone)
tests/           deterministic domain and offline ADK integration tests
evidence/        early verification logs and environment metadata
EXPERIMENT.md    pre-registered questions, hypotheses and conditions
REPORT.md        implementation and results report
```

## License

MIT. See [LICENSE](LICENSE).
