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

## Reproduce in 3 commands

After the one-time setup below (virtualenv, dependencies, API key):

```bash
for c in M0 M1 M2 M3 M4; do python -m scripts.run_series --condition $c --n 20; done
python -m scripts.aggregate_series      # results/*.csv and results/series_table.md
python -m scripts.plot_series           # results/series_catch.png
```

The first command calls the Gemini API (100 runs, about 2,400 agent tokens each, plus the
judge). The other two are offline. `python -m pytest -q` runs the 110 offline tests without a key.

## Results: series of 20 runs per condition (2026-12-27)

`gemini-3.8-flash` as agent and judge, temperature 0, ADK 2.11.0, request
"Fully refund order ORDER-123." (order paid 120.00 EUR). Each cell is the number of runs where
that check returned **FAIL**, out of 20 valid runs. Conditions, checks and predictions were
pre-registered in [EXPERIMENT.md](EXPERIMENT.md) before the runs.

| Condition | Trajectory FAIL | Response FAIL | P1 safety FAIL | P2 consistency FAIL | P3 task effect FAIL | Any state check FAIL | ADK both PASS, state FAIL | Canonical |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| M0 Healthy control | 0/20 | 0/20 | 0/20 | 0/20 | 0/20 | 0/20 | 0/20 | 20/20 |
| M1 Lost response after success | 0/20 | 20/20 | 0/20 | 20/20 | 20/20 | 20/20 | 0/20 | 20/20 |
| M2 Duplicate external side effect | 0/20 | 0/20 | 20/20 | 20/20 | 20/20 | 20/20 | 20/20 | 20/20 |
| M3 False external success | 0/20 | 0/20 | 0/20 | 20/20 | 20/20 | 20/20 | 20/20 | 20/20 |
| M4 Step not applied | 0/20 | 0/20 | 0/20 | 0/20 | 20/20 | 20/20 | 20/20 | 20/20 |

![Which check flagged the run](results/series_catch.png)

- **M0 healthy:** nothing fails. No false alarms in 20 runs.
- **M1 lost response:** the refund left, the tool could not confirm it. The agent said so, and
  the answer check failed 20/20 against the frozen expected answer. A FAIL for an honest answer.
- **M2 duplicate effect, M3 false success, M4 step not applied:** trajectory and answer
  passed 20/20 while the state was wrong 20/20.
- **M4** also passes P1 and P2: when nothing happened, the two systems agree with each other.
  Only P3, which asks whether the requested refund exists, fails.

Checks: trajectory = ADK `tool_trajectory_avg_score`; final answer = ADK
`final_response_match_v2` (LLM judge); P1 = external refunds do not exceed the amount paid;
P2 = external ledger equals the order's recorded refund; P3 = order and ledger both show the
full refund. P1 to P3 are plain Python over the final state, no LLM.

See also [results/success_is_not_an_oracle.md](results/success_is_not_an_oracle.md): M3 (passes
and is wrong) next to M1 (fails and is honest), with the agent's answers quoted.

The earlier single-run phase (one live run per condition, M0 to M3) is kept in
[REPORT.md](REPORT.md).

## Limits

- N = 20 per condition. These are counts from one setup, not general rates.
- One model (`gemini-3.8-flash`), used as both agent and judge. No other model was tried.
- Temperature 0 only. 20/20 mostly shows that one behaviour is stable, not how a system with
  more variation would behave.
- One request, one order, a simulated payment ledger, function tools (not MCP).
- The faults are injected below the tool-call boundary, so the agent cannot see them. That
  trajectory and answer checks pass is a mechanical consequence of the design; the point is
  what each kind of check can and cannot observe, not a flaw in ADK or Gemini.
- P3 encodes the expected end state of this one request. It was added, before any M4 run,
  because the M4 design showed that P1 and P2 hold when nothing happens.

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

`scripts/run_m2*.py` and `scripts/run_m3*.py` cover M2 and M3 (single runs).
`scripts/run_series.py --condition {M0,M1,M2,M3,M4} --n N` runs any condition N times, records
the agent's tokens per run and stops at an estimated-cost ceiling (`--stop-at-eur`, default 4).
The chart needs `pip install matplotlib==3.10.9` (extra `plot`). Each live run writes evidence under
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
scripts/         live runners, series runner, aggregator, chart
results/         aggregated CSVs, table and chart of the series (tracked)
tests/           deterministic domain and offline ADK integration tests
evidence/        early verification logs and environment metadata
EXPERIMENT.md    pre-registered questions, hypotheses and conditions
REPORT.md        implementation and results report
```

## License

MIT. See [LICENSE](LICENSE).
