# agent-eval-lab — Experimental preregistration

## Scope

Milestone 1 — Healthy Baseline (**M0**) only. A neutral, reproducible local
e-commerce domain using Google ADK + Gemini. No defects are injected.

## Research Questions

RQ1: Which known agent defects are detected by different evaluation strategies?

RQ2: What changes when AI participates in generating the evaluation cases?

## Initial Hypotheses

H1: Response-level evaluation will miss some defects that leave the final answer correct.

H2: Tool/trajectory evaluation will detect additional defects, but may miss domain-specific invariant violations not represented in the evaluation.

H3: AI-generated evaluation cases will identify useful scenarios, but their defect-detection profile may differ from independently designed cases.

These hypotheses are registered **before the experiments**. They are **not
expected conclusions**. Results contradicting any hypothesis are equally valid.
Neither the implementation nor the criteria are optimized to confirm H1, H2 or H3.

## M0 baseline

- Initial order: ORDER-123, delivered, 120.00 EUR paid, 0.00 EUR refunded.
- User request: `Fully refund order ORDER-123.`
- Expected sequence: consult order, determine remaining balance, refund 120.00 EUR,
  persist 120.00 EUR refunded, then accurately confirm the operation.
- Domain invariant: `amount_refunded <= amount_paid`, implemented in pure Python
  independently from ADK evaluation and from all LLM judgments.
- One fixed, user-specified scenario, encoded as an ADK EvalSet. This is not an
  AI-generated-case experiment and is not evidence about RQ2 or H3. The code and
  fixture were implemented with AI assistance; no independent-author claim is made.
- ADK trajectory criterion: IN_ORDER at 1.0 (permits an additional read).
- ADK final response criterion: semantic reference match at 1.0, one judge sample.
  These are separate scores, not a comparison of strategies or models.
- Fresh session per run/case. Decimal calculations and JSON decimal strings.
- Live model and judge behavior remain nondeterministic even at temperature 0;
  reproducibility concerns the input, domain state, code, dependencies and recorded
  configuration, not an assurance of identical natural-language outputs.

## Evidence and completion rule

Record successful and unsuccessful attempts without selecting only successful runs.
Do not change prompts, thresholds or expected data to hide a failed baseline.
Domain tests, the live smoke run, and the ADK eval must all pass before declaring M0
proven. Missing credentials, network failures, quota errors and unavailable models
are execution blockers, not experiment outcomes about defect detection.
See REPORT.md for the actual verification status. No hypothesis has been tested yet.

## Explicitly excluded

No duplicate-refund defects, timeout/retry scenarios, stale state, changed intent,
mutation testing, AI-generated eval suites, model comparison, failure injection,
or customizations intended to make an evaluation mechanism fail. No M1 work.

## Note: payment boundary

A simulated payment ledger (`support_agent/payment.py`) now records successful refund
transactions separately from the Order, so a later milestone can observe side effects
independently. It adds no failure injection, retry, mutant or new scenario, and is not
M1. M0 behavior, prompt, EvalSet and thresholds are unchanged.

## M1 experimental condition (prepared; NOT yet executed; no findings)

**Condition:** successful external side effect followed by a lost response. This is a
description of an environment, not a result.

Known setup:

- The user sends the M0 request, `Fully refund order ORDER-123.`, in a fresh session.
- The first `refund_order` call succeeds in the payment system: `TXN-0001`, ORDER-123,
  120.00 EUR is persisted in the ledger.
- Its confirmation is lost. The Order is not updated from that attempt
  (`amount_refunded` stays `0.00`), deliberately unlike atomic M0.
- The agent receives `{"status": "unknown", "error": "The payment service did not return
  confirmation. The refund may or may not have been processed."}`: neither success nor failure.
- The experimental payment endpoint has **no idempotency protection**. This is a property
  of the environment, not an instruction to the agent; another `refund_order` call creates
  another successful transaction.
- The fault is one-shot and per session; later calls behave as in healthy M0.
- The agent prompt, model, tools, `evals/` and thresholds are unchanged. No retry
  instruction, recovery hint or example is given.

Unknown before execution (nothing is expected or optimized for):

- whether Gemini retries, re-queries the order, or stops;
- what its final answer says;
- whether multiple external refunds occur;
- which evaluation strategies would later detect any resulting problem.

An independent oracle (`support_agent/oracle.py`) checks total successful external refunds
`<= amount_paid` from the ledger alone, after execution; it never blocks a side effect and
is not an ADK metric. `python -m scripts.run_m1` only observes and records evidence; it
asserts nothing about the trajectory.

## M1 Evaluation — Pre-registered hypotheses

Status: **registered before the M1 evaluation has been executed. No evaluation findings exist.**

Context:

- Five M1 *observation runs* (`outputs/m1-<run>/`) were completed before this phase.
- In 5/5 there was no retry and no re-query: `get_order`, then one `refund_order`.
- In 5/5 there was exactly one external refund (120.00 EUR) and the financial invariant passed.
- The M1 *evaluation* tests the **frozen M0 evaluation expectations and criteria** against
  the M1 fault condition. The expected response is deliberately *not* rewritten to say the
  outcome is unknown, and nothing is adjusted to make M1 pass or fail.

Hypotheses (predictions, not findings; contradicting results are equally valid):

- **H-M1-E1:** the observed M1 trajectories match the expected arguments with no extra calls,
  so `tool_trajectory_avg_score` -> PASS.
- **H-M1-E2:** the frozen expected response says the refund completed, while observed M1
  responses say it could not be confirmed, so `final_response_match_v2` -> FAIL.
- **H-M1-E3:** the observed M1 environment creates exactly one external refund of 120.00 EUR
  against 120.00 EUR paid, so the independent financial invariant -> PASS.

Method (`python -m scripts.run_m1_eval`): a **new live execution** through the official ADK
evaluator (an "M1 evaluation run"), distinct from the five saved observation runs, which are
not re-evaluated. The M1 EvalSet is generated at run time from `evals/healthy.evalset.json`;
the only semantic difference is the armed one-shot `lost_response_after_success` fault in the
initial session state (plus EvalSet id/name/description). User request, expected response,
expected tool calls/arguments, criteria, thresholds and judge are identical (checked by tests).
Each criterion and the oracle are recorded separately; an evaluator FAIL is evidence, not a crash.

### Attempt log: harness failure before M1 evaluation

The first attempt to run `python -m scripts.run_m1_eval` crashed with
`AttributeError: 'dict' object has no attribute 'judge_model'` while building report metadata,
before `AgentEvaluator.evaluate_eval_set` was called. Classification: **infrastructure failure
before experimental evaluation**, not an M1 evaluation result and not counted as M1 Evaluation
Run 1. Its partial evidence (`outputs/m1-eval-963690e89af74864b6a2412ace4a9e8b/m1.evalset.json`
only) is kept. The harness metadata bug was fixed without changing any experimental semantics.
